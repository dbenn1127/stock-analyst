"""The panel: every price field as a date x ticker table, plus macro series by date.

Wide tables make indicators one line of vectorized pandas across all stocks at once.
The consolidated panel is cached and rebuilt only when raw files change.
"""
from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store

FIELDS = ("open", "high", "low", "close", "volume")
NOT_SHARES = "not shares"  # asset type for warrants, units, rights and baby bonds: never in the universe


class Panel:
    def __init__(self, settings: dict, fields: dict[str, pd.DataFrame], macro: pd.DataFrame, version: str,
                 assets: pd.DataFrame | None = None):
        self.settings = settings
        # tables can be passed as loaders (zero-argument functions) so the ones a run never
        # touches, like high and low for a returns-only screen, never take up memory
        self._fields = dict(fields)
        self.macro = macro
        self.version = version
        self.assets = _align_assets(assets, self.close.columns)

    # --- price tables, loaded on first use -------------------------------------------
    def _field(self, name: str):
        value = self._fields.get(name)
        if callable(value):
            value = value()
            self._fields[name] = value
        return value

    @property
    def open(self) -> pd.DataFrame:
        return self._field("open")

    @property
    def high(self) -> pd.DataFrame:
        return self._field("high")

    @property
    def low(self) -> pd.DataFrame:
        return self._field("low")

    @property
    def close(self) -> pd.DataFrame:
        return self._field("close")

    @property
    def volume(self) -> pd.DataFrame:
        return self._field("volume")

    @property
    def close_raw(self) -> pd.DataFrame | None:
        """Unadjusted close, when the source has it."""
        return self._field("close_raw")

    @property
    def volume_basis(self) -> pd.DataFrame | None:
        """One line per ticker: which reading of dollar volume it's on (documented, as traded or
        missing) and the level tests behind that. None without a raw close."""
        return self._field("volume_basis")

    @property
    def pinned(self) -> pd.DataFrame | None:
        """The bars removed because the vendor's adjusted close was pinned at its cap
        (analyst/data/clean.py, rule 5): date, ticker, and the close and volume that were there."""
        return self._field("pinned")

    @property
    def breaks(self) -> pd.DataFrame | None:
        """True where the close jumped 10x or more in a day and stayed: a likely data error."""
        return self._field("breaks")

    # --- basics -----------------------------------------------------------------
    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.close.index

    @property
    def tickers(self) -> pd.Index:
        return self.close.columns

    @cached_property
    def ret(self) -> pd.DataFrame:
        """Close-to-close daily return. NaN where either day is missing, and on flagged data
        breaks (a 10x jump is a data error, not a return)."""
        r = self.close / self.close.shift(1) - 1
        if self.breaks is not None:
            r = r.mask(self.breaks.reindex_like(r).fillna(False))
        return r

    @property
    def dollar_volume(self) -> pd.DataFrame:
        """Dollars that changed hands that day, unmoved by later dividends (analyst/data/dollarvolume.py):
        adjusted close x volume with the dividend drift taken out; raw close x volume for the few
        tickers where that number is impossible; missing where both are. Without a raw close
        (synthetic data has no splits or dividends) it's close x volume."""
        stored = self._field("dollar_volume")
        if stored is not None:
            return stored
        return self.close * self.volume  # not cached: cheap to redo, expensive to keep

    def dollar_volume_of(self, ticker: str) -> pd.Series:
        stored = self._field("dollar_volume")
        return stored[ticker] if stored is not None else self.close[ticker] * self.volume[ticker]

    @cached_property
    def avg_dollar_volume(self) -> pd.DataFrame:
        w = self.settings["universe"]["dollar_volume_window"]
        # 75% of the window is enough, so a one-day trading halt doesn't drop a stock for a month
        return self.dollar_volume.rolling(w, min_periods=max(1, int(w * 0.75))).mean().astype("float32")

    # --- universe, as it stood on each date -------------------------------------------
    @cached_property
    def eligible(self) -> pd.Series:
        """Which tickers may ever be in the universe, from their asset labels."""
        u = self.settings["universe"]
        a = self.assets
        ok = a["type"].isin(u.get("include_types", ["stock", "etf"]))
        if not u.get("include_leveraged", True):
            ok &= ~a["leveraged"]
        if not u.get("include_inverse", True):
            ok &= ~a["inverse"]
        return ok

    @cached_property
    def universe(self) -> pd.DataFrame:
        u = self.settings["universe"]
        history = np.cumsum(self.close.notna().to_numpy(), axis=0, dtype=np.int32)
        price = self.close_raw if self.close_raw is not None else self.close  # the price as it traded then
        live = (
            self.close.notna()
            & (price > u["min_price"])
            & (self.avg_dollar_volume > u["min_dollar_volume"])
            & (history >= u["min_history_days"])
        )
        return live & self.eligible.reindex(self.close.columns).to_numpy()[None, :]

    @cached_property
    def benchmark_members(self) -> pd.DataFrame:
        """Universe minus leveraged and inverse funds, which would distort the market average."""
        plain = ~(self.assets["leveraged"] | self.assets["inverse"]).to_numpy()
        return self.universe & plain[None, :]

    @cached_property
    def market_ret(self) -> pd.Series:
        """Equal-weight daily return of yesterday's universe (leveraged and inverse funds excluded),
        with each day's most extreme 0.5% of moves pulled in so a bad print can't move it."""
        from analyst.data.clean import winsorized_row_mean

        members = self.benchmark_members.shift(1, fill_value=False)
        tail = float(self.settings["labels"].get("winsorize", 0.005))
        return winsorized_row_mean(self.ret, members, tail).fillna(0.0).astype("float64")

    @cached_property
    def market_index(self) -> pd.Series:
        return (1 + self.market_ret).cumprod()

    @cached_property
    def regime(self) -> pd.Series:
        """rising / falling / sideways, from the market's trailing 120-day return."""
        r120 = self.market_index / self.market_index.shift(120) - 1
        out = pd.Series("sideways", index=self.dates, dtype=object)
        out[r120 > 0.05] = "rising"
        out[r120 < -0.05] = "falling"
        out[r120.isna()] = None
        return out

    @cached_property
    def delisting(self) -> pd.DataFrame:
        """Per ticker: last trading day position, whether it is gone, and whether it left in distress."""
        cfg = self.settings["delisting"]
        n = len(self.dates)
        valid = self.close.notna().to_numpy()
        last = np.where(valid.any(0), n - 1 - np.argmax(valid[::-1], axis=0), -1)
        gone = (last >= 0) & (last < n - 1 - int(cfg["gone_after"]))
        price = (self.close_raw if self.close_raw is not None else self.close).to_numpy()
        adj = self.close.to_numpy()
        cols = np.arange(len(self.tickers))
        last_raw = np.where(last >= 0, price[np.clip(last, 0, None), cols], np.nan)
        back = np.clip(last - int(cfg["lookback"]), 0, None)
        drop = np.where(last >= 0, adj[np.clip(last, 0, None), cols] / adj[back, cols] - 1, np.nan)
        with np.errstate(invalid="ignore"):
            distress = gone & ((last_raw < cfg["distress_price"]) | (drop < -cfg["distress_drop"]))
        return pd.DataFrame({"last": last, "gone": gone, "distress": distress}, index=self.tickers)

    def exit_prices(self) -> pd.DataFrame:
        """Close carried forward after a stock stops trading, cut by the penalty when it left in distress.
        Used wherever a holding has to be valued after its last trade."""
        px = self.close.ffill()
        d = self.delisting
        hit = d.index[d["distress"]]
        if len(hit):
            keep = 1 - float(self.settings["delisting"]["penalty"])
            after = np.arange(len(self.dates))[:, None] > d.loc[hit, "last"].to_numpy()[None, :]
            px[hit] = px[hit].where(~after, px[hit] * keep)
        return px

    def truncate(self, end) -> "Panel":
        """The panel as it would have looked on `end` (used by the lookahead test)."""
        end = pd.Timestamp(end)
        fields = {f: getattr(self, f).loc[:end] for f in FIELDS}
        for extra in ("close_raw", "dollar_volume", "breaks"):
            if self._field(extra) is not None:
                fields[extra] = self._field(extra).loc[:end]
        if self._field("volume_basis") is not None:
            fields["volume_basis"] = self._field("volume_basis")
        return Panel(self.settings, fields, self.macro.loc[:end], f"{self.version}-to-{end.date()}", self.assets)


# --- asset labels -------------------------------------------------------------------------
ASSET_COLUMNS = ["name", "type", "sector", "leveraged", "inverse"]


def _align_assets(assets: pd.DataFrame | None, tickers: pd.Index) -> pd.DataFrame:
    """One row per ticker. With no reference file every ticker counts as a stock;
    with one, tickers missing from it are 'unknown' (warrants, units and the like)."""
    if assets is None or assets.empty:
        out = pd.DataFrame({"name": "", "type": "stock", "sector": None, "leveraged": False,
                            "inverse": False}, index=tickers)
    else:
        out = (assets.set_index("ticker") if "ticker" in assets.columns else assets).reindex(tickers)
        out["type"] = out["type"].fillna("unknown")
        out["name"] = out["name"].fillna("")
        for col in ("leveraged", "inverse"):
            out[col] = out[col].astype("boolean").fillna(False).astype(bool)
    out["sector"] = out["sector"].astype(object).where(out["sector"].notna(), None)
    return out[ASSET_COLUMNS]


def _load_assets(settings: dict) -> pd.DataFrame | None:
    ref = Path(settings["data_dir"]) / "raw" / "reference"
    assets = store.load(ref / "assets")
    if assets is not None:
        from analyst.data.sectors import ETF_SECTORS

        assets = assets.copy()
        sectors = store.load(ref / "sectors")
        fill = dict(ETF_SECTORS)
        if sectors is not None:
            fill.update(dict(zip(sectors["ticker"].astype(str), sectors["sector"])))
        mapped = assets["ticker"].astype(str).map(fill)
        assets["sector"] = assets["sector"].where(assets["sector"].notna(), mapped)
        # warrants, units, rights and baby bonds aren't a company's shares; the vendor files them as common
        # stock (rule approved by the testing lead 2026-12-04). An override below can put one back.
        from analyst.data.listingcheck import looks_like_not_shares

        odd = looks_like_not_shares(assets["ticker"].astype(str), assets["name"]).to_numpy()
        assets.loc[odd & assets["type"].isin(["stock", "etf"]).to_numpy(), "type"] = NOT_SHARES
    overrides = Path(settings["root"]) / "config" / "asset_overrides.yaml"
    if overrides.exists():
        import yaml

        fixes = yaml.safe_load(overrides.read_text()) or {}
        assets = assets.copy() if assets is not None else pd.DataFrame(columns=["ticker"] + ASSET_COLUMNS)
        for ticker, fields in fixes.items():
            ticker = str(ticker)
            if ticker not in set(assets["ticker"]):
                assets = pd.concat([assets, pd.DataFrame([{"ticker": ticker, "type": "stock", "name": "",
                                                           "sector": None, "leveraged": False,
                                                           "inverse": False}])], ignore_index=True)
            for k, v in (fields or {}).items():
                assets.loc[assets["ticker"] == ticker, k] = v
    gone = universe_exclusions(settings)
    if gone and assets is not None:
        assets = assets.copy()
        assets.loc[assets["ticker"].astype(str).isin(gone), "type"] = "excluded"  # never in the universe
    return assets


def data_stamp(panel) -> str:
    """One line saying which data a result was computed on: the panel's version and end date, and
    the tickers excluded from the universe. Printed with every noise run so runs can be told apart."""
    gone = sorted(universe_exclusions(panel.settings))
    return (f"Data version {panel.version}, prices to {panel.dates[-1].date()}; excluded from the universe: "
            + (", ".join(gone) if gone else "none") + ".")


def _exclusions_path(settings: dict) -> Path:
    return Path(settings["root"]) / "config" / "universe_exclusions.yaml"


def universe_exclusions(settings: dict) -> dict[str, str]:
    """Tickers kept out of the universe, with the reason (config/universe_exclusions.yaml): series
    that aren't what their label says, such as a foreign listing priced in another currency that
    the data vendor files under a US exchange. Found by `python -m analyst listing-check`."""
    path = _exclusions_path(settings)
    if not path.exists():
        return {}
    import yaml

    return {str(k): str(v or "") for k, v in (yaml.safe_load(path.read_text()) or {}).items()}


# --- building -------------------------------------------------------------------------
def _raw_dirs(settings: dict) -> tuple[Path, Path]:
    raw = Path(settings["data_dir"]) / "raw"
    return raw / "prices", raw / "macro"


def _build_macro(settings: dict, macro_dir: Path, dates: pd.DatetimeIndex) -> pd.DataFrame:
    lags = settings["fred"].get("series", {}) or {}
    cols = {}
    for path in store.data_files(macro_dir):
        df = store.load(path.with_suffix(""))
        sid = path.stem
        s = df.set_index("date")["value"].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        lag = int(lags.get(sid, 1))
        s.index = s.index + pd.Timedelta(days=lag)  # first day it could have been known
        s = s.reindex(s.index.union(dates)).ffill().reindex(dates)
        cols[sid] = s
    return pd.DataFrame(cols, index=dates)


def _price_source(settings: dict, announce: bool = False) -> tuple[list[Path], callable]:
    """Raw price files and a function that returns them as one long table. Uses the source in
    settings; if that has nothing downloaded yet, falls back to whatever prices are on disk."""
    from analyst.data import eodhd

    prices_dir, _ = _raw_dirs(settings)
    generic = store.data_files(prices_dir)
    eod = eodhd.price_files(settings)
    use_eodhd = bool(eod) and (settings.get("source") == "eodhd" or not generic)
    if not use_eodhd and settings.get("source") == "eodhd" and generic and announce:
        kind = "synthetic" if all(p.stem.startswith("synthetic-") for p in generic) else "previously downloaded"
        print(f"No EODHD prices yet, so using the {kind} prices on disk.")
    if use_eodhd:
        allowed = _allowed_tickers(settings)
        return eod, lambda: eodhd.load_long(settings, allowed)

    def read():
        long = pd.concat([store.load(p.with_suffix("")) for p in generic], ignore_index=True)
        long["date"] = pd.to_datetime(long["date"])
        return long
    return generic, read


def _allowed_tickers(settings: dict) -> set | None:
    """Tickers whose type could ever be in the universe; others aren't worth loading."""
    assets = store.load(Path(settings["data_dir"]) / "raw" / "reference" / "assets")
    if assets is None:
        return None
    types = set(settings["universe"].get("include_types", ["stock", "etf"]))
    return set(assets.loc[assets["type"].isin(types), "ticker"].astype(str))


def _drop_thin_days(fields: dict, verbose: bool) -> dict:
    """Drop days where only a few tickers have a complete bar. These are market holidays where a
    handful of tickers carry stray prices (one such day leaves a gap in every other stock and
    knocks it out of the universe for weeks), or a day downloaded before it was finished."""
    if "volume" in fields:
        valid = fields["close"].notna() & fields["volume"].fillna(0).gt(0)
    else:
        valid = fields["close"].notna()
    counts = valid.sum(axis=1)
    typical = counts.rolling(21, center=True, min_periods=5).median()
    thin = counts < 0.5 * typical
    if thin.any():
        if verbose:
            days = [str(d.date()) for d in counts.index[thin]]
            shown = ", ".join(days[:6]) + (f" and {len(days) - 6} more" if len(days) > 6 else "")
            print(f"Left out {len(days)} thin day(s) (holidays with stray prices, or unfinished days): {shown}")
        fields = {f: w.loc[~thin.to_numpy()] for f, w in fields.items()}
    return fields


def load_panel(settings: dict, rebuild: bool = False, verbose: bool = True) -> Panel:
    _, macro_dir = _raw_dirs(settings)
    price_files, read_prices = _price_source(settings, announce=verbose)
    if not price_files:
        raise SystemExit("No price data yet. Run `python -m analyst fetch` first.")
    ref = Path(settings["data_dir"]) / "raw" / "reference"
    asset_files = [f for f in store.data_files(ref) if f.stem == "assets"]
    label_files = [f for f in store.data_files(ref) if f.stem != "assets"]
    overrides = Path(settings["root"]) / "config" / "asset_overrides.yaml"
    # prices only depend on price files, macro, the ticker list and the universe rules;
    # sector labels and overrides are applied at load time, so changing them needs no rebuild
    price_version = store.stable_hash(store.fingerprint(price_files + store.data_files(macro_dir) + asset_files),
                                      settings.get("source"), settings["universe"],
                                      settings.get("panel", {}).get("start_date"), "clean-v2", "dollars-v3")[:12]
    exclusions = _exclusions_path(settings)
    version = store.stable_hash(price_version, store.fingerprint(label_files + ([overrides] if overrides.exists() else [])
                                                                 + ([exclusions] if exclusions.exists() else [])),
                                settings["delisting"], "not-shares-v1")[:12]
    assets = _load_assets(settings)

    out = Path(settings["data_dir"]) / "panel"
    manifest = out / "manifest.json"
    if not rebuild and manifest.exists() and json.loads(manifest.read_text()).get("version") == price_version:
        names = json.loads(manifest.read_text()).get("fields", list(FIELDS))

        def loader(name):
            def load():
                df = store.load(out / name)
                if name not in ("volume_basis", "pinned"):  # those aren't one line per day
                    df.index = pd.DatetimeIndex(df.index)
                return df
            return load

        fields = {f: loader(f) for f in names}
        fields["close"] = fields["close"]()  # always needed: it defines the dates and tickers
        macro = store.load(out / "macro")
        macro.index = pd.DatetimeIndex(macro.index)
        return Panel(settings, fields, macro, version, assets)

    if verbose:
        print(f"Building panel from {len(price_files):,} price files...")
    long = read_prices()
    first = settings.get("panel", {}).get("start_date")
    if first:  # a later start makes every table smaller
        long = long[long["date"] >= pd.Timestamp(first)]
    long = long.drop_duplicates(["date", "ticker"], keep="last")
    names = list(FIELDS) + [f for f in ("close_raw",) if f in long.columns]
    fields = {}
    for f in names:
        # float32 halves memory; prices don't need more precision than that
        wide = long.pivot(index="date", columns="ticker", values=f).sort_index().astype("float32")
        wide.columns = wide.columns.astype(str)
        wide.columns.name = None
        fields[f] = wide
    del long
    fields = _drop_thin_days(fields, verbose)
    from analyst.data.clean import blank_pinned, clean_fields

    pinned = blank_pinned(fields, verbose=verbose) if "close_raw" in fields else None
    fields = clean_fields(fields, verbose=verbose)
    if "close_raw" in fields:
        from analyst.data import dollarvolume

        fields["pinned"] = pinned
        fields["dollar_volume"], fields["volume_basis"] = dollarvolume.build(fields, assets, settings["universe"])
        if verbose:
            kinds = fields["volume_basis"]["dollar volume"].value_counts()
            print(f"Dollar volume: {int(kinds.get('as traded', 0)):,} tickers read as traded, "
                  f"{int(kinds.get('missing', 0)):,} left missing, the rest on the documented reading.")
    names = list(fields)
    dates = fields["close"].index
    macro = _build_macro(settings, macro_dir, dates)

    for f in names:
        store.save(fields[f], out / f)
    store.save(macro, out / "macro")
    manifest.write_text(json.dumps({"version": price_version, "fields": names,
                                    "dates": [str(dates[0].date()), str(dates[-1].date())],
                                    "tickers": int(fields["close"].shape[1])}))
    if verbose:
        print(f"Panel: {fields['close'].shape[1]:,} tickers x {len(dates):,} days, "
              f"{macro.shape[1]} macro series.")
        if assets is None:
            print("No asset labels yet, so every ticker counts as a stock. "
                  "Run `python -m analyst fetch-reference` to label ETFs.")
    return Panel(settings, fields, macro, version, assets)


def trading_offset(dates: pd.DatetimeIndex, date, n: int) -> pd.Timestamp | None:
    """The trading date n days after `date`, or None past the end."""
    i = dates.searchsorted(pd.Timestamp(date))
    j = i + n
    return dates[j] if 0 <= j < len(dates) else None


def as_array(x: pd.DataFrame | pd.Series, shape: tuple[int, int]) -> np.ndarray:
    """A date x ticker array; market-wide Series are broadcast across tickers."""
    if isinstance(x, pd.Series):
        return np.broadcast_to(x.to_numpy(dtype="float32")[:, None], shape)
    return x.to_numpy()  # stays float32: no full-size float64 copy
