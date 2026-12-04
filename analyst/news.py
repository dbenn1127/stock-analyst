"""Live news read by Claude (research R7-4): fetch each night, score in a batch, use only in shadow.

EODHD's archive is too thin before 2021 to backtest, so news is scored going forward only. On
articles published after the model's training data ends, it can't know what happened next,
so every score is clean. Nothing here trades: the features show in the brief as a shadow
column until the pre-registered trial (research/plans/r7-4-llm-news-scoring.md) is read.

    python -m analyst news fetch                 # today's articles for the liquid half (EODHD)
    python -m analyst news score                 # cost estimate only; nothing is sent
    python -m analyst news score --submit --max-usd 1.00    # send the batch (Derek approves spend)
    python -m analyst news collect               # store finished batches' scores
    python -m analyst news compare --submit --max-usd 2.00  # first week: 500 articles, Haiku and Sonnet
    python -m analyst news compare-report        # agreement and token counts

Steps:
1. fetch: one EODHD request per ticker (5 calls + 5 per ticker = 10 calls), for the liquid half.
   About 2,000 names x 10 = 20,000 calls a night, next to a few hundred for price updates, under
   the 100,000-a-day limit. If a night would pass `news.max_calls` (default 40,000), it fetches
   the 300 most traded names instead. Articles are stored append-only, one file per run.
2. de-duplicate: syndicated copies (same headline within 24 hours) keep the earliest.
3. score: Claude Haiku 5.5 through the Message Batches API (half price, results within hours),
   one fixed prompt (PROMPT_VERSION), JSON out: direction, surprise, type, horizon. The company's
   name and ticker are replaced by "Company A", so the score is about the news, not the name.
4. store: scores are append-only with the model id, prompt version, batch id and token counts.
5. features (indicators news_tone, news_material, news_long_horizon): knowable on the trading day
   of publication if before 4 pm New York time, else the next trading day. No news = missing.

Keys: the Anthropic key comes from ~/.bashrc (ANTHROPIC_API_KEY) or `ant auth login`, the EODHD
key from ~/.bashrc. Neither is ever written to a project file.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

PROMPT_VERSION = "r7-4-v1"
LIVE_MODEL = "claude-haiku-5-5"
COMPARE_MODEL = "claude-sonnet-5-5"
# Batch prices in $ per million tokens (half of standard; check https://platform.claude.com/docs/en/about-claude/pricing)
BATCH_PRICE = {"claude-haiku-5-5": (0.05, 0.25), "claude-sonnet-5-5": (1.00, 5.00)}
MAX_CHARS = 4000          # article text sent to the model (headline + start of the body)
MAX_TICKERS_PER_ARTICLE = 3
TYPES = ["earnings", "guidance", "product", "legal", "management", "m&a", "analyst", "macro/other"]

SYSTEM = """You read one news article about a publicly traded company, called "Company A" in the text.
Judge only what the article says. Do not guess which company it is.

Return:
- direction: what the article implies for Company A's future earnings: -1 worse, 0 no clear effect, 1 better
- surprise: 0 nothing new (a repeat, a recap, a routine notice), 1 some new information, 2 major new information
- type: the main topic: earnings, guidance, product, legal, management, m&a, analyst, macro/other
- horizon: whether the effect plays out over "days" or "months"
If the article is not really about Company A, use direction 0 and surprise 0."""

SCHEMA = {
    "type": "object",
    "properties": {
        "direction": {"type": "integer", "enum": [-1, 0, 1]},
        "surprise": {"type": "integer", "enum": [0, 1, 2]},
        "type": {"type": "string", "enum": TYPES},
        "horizon": {"type": "string", "enum": ["days", "months"]},
    },
    "required": ["direction", "surprise", "type", "horizon"],
    "additionalProperties": False,
}
SCORE_COLUMNS = ["article_id", "ticker", "published", "model", "prompt_version", "batch_id", "purpose",
                 "direction", "surprise", "type", "horizon", "input_tokens", "output_tokens", "scored_at"]


def _dir(settings: dict, *parts) -> Path:
    p = Path(settings["data_dir"]).joinpath("news", *parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- 1. fetch -------------------------------------------------------------------------------------
def tickers_tonight(settings: dict) -> tuple[list[str], pd.DataFrame]:
    """The liquid half on the latest day, or the 300 most traded if that would pass the call cap."""
    from analyst.data.panel import load_panel
    from analyst.indicators.library import _liquid_half

    panel = load_panel(settings, verbose=False)
    liquid = _liquid_half(panel).iloc[-1]
    adv = panel.avg_dollar_volume.iloc[-1]
    names = adv[liquid.to_numpy()].sort_values(ascending=False)
    names = names[[("_" not in str(t)) for t in names.index]]  # renamed old listings aren't EODHD codes
    cap = int((settings.get("news") or {}).get("max_calls", 40_000))
    if 10 * len(names) > cap:
        print(f"{len(names):,} names would take about {10 * len(names):,} EODHD calls (cap {cap:,}); "
              "fetching the 300 most traded instead.")
        names = names.head(300)
    assets = panel.assets.reindex(names.index) if panel.assets is not None else pd.DataFrame(index=names.index)
    return [str(t) for t in names.index], assets


def _article_id(a: dict) -> str:
    key = a.get("link") or f"{a.get('title', '')}|{a.get('date', '')}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def fetch(settings: dict, day: str | None = None, tickers: list[str] | None = None) -> pd.DataFrame:
    """Articles published from the day before `day` (default today, UTC) to `day`, one request per ticker."""
    import requests

    from analyst.data import http
    from analyst.data.eodhd import _call, _cfg

    cfg, key = _cfg(settings)
    end = pd.Timestamp(day or datetime.now(timezone.utc).date())
    start = end - pd.Timedelta(days=1 if end.dayofweek != 0 else 3)  # Monday also covers the weekend
    if tickers is None:
        tickers, _ = tickers_tonight(settings)
    session, limiter = requests.Session(), http.RateLimiter(min(cfg["requests_per_minute"], 600))
    rows, calls, failed = [], 0, []
    print(f"Fetching news {start.date()} to {end.date()} for {len(tickers):,} tickers...")
    for i, t in enumerate(tickers, 1):
        for page in range(5):
            try:
                data = _call(session, cfg, key, "/news", {"s": f"{t}.US", "from": str(start.date()),
                                                           "to": str(end.date()), "limit": 1000,
                                                           "offset": page * 1000}, limiter=limiter) or []
            except http.RequestFailed as e:
                failed.append(t)
                print(f"  {t}: skipped ({str(e)[:80]})")
                break
            calls += 10
            for a in data if isinstance(data, list) else []:
                rows.append({"article_id": _article_id(a), "published": a.get("date"), "title": a.get("title") or "",
                             "content": (a.get("content") or "")[:MAX_CHARS], "link": a.get("link") or "",
                             "symbols": ",".join(a.get("symbols") or []), "queried": t})
            if not isinstance(data, list) or len(data) < 1000:
                break
        if i % 250 == 0:
            print(f"  {i:,}/{len(tickers):,} tickers, {len(rows):,} articles, about {calls:,} calls")
    df = pd.DataFrame(rows, columns=["article_id", "published", "title", "content", "link", "symbols", "queried"])
    df["published"] = pd.to_datetime(df["published"], utc=True, errors="coerce")
    df["fetched_at"] = pd.Timestamp.now(tz="UTC")
    out = _dir(settings, "articles") / f"{end.date()}-{datetime.now(timezone.utc):%H%M%S}.parquet"
    df.to_parquet(out, index=False)  # append-only: a new file per run, never rewritten
    print(f"Stored {len(df):,} article-ticker rows ({df['article_id'].nunique():,} articles) in {out.name}; "
          f"about {calls:,} EODHD calls." + (f" Skipped {len(failed)} tickers EODHD refused." if failed else ""))
    return df


def load_articles(settings: dict) -> pd.DataFrame:
    files = sorted(_dir(settings, "articles").glob("*.parquet"))
    if not files:
        return pd.DataFrame(columns=["article_id", "published", "title", "content", "link", "symbols", "queried"])
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


# --- 2. de-duplicate ----------------------------------------------------------------------------
def dedupe(articles: pd.DataFrame) -> pd.DataFrame:
    """One row per (article, ticker): repeats of an article id, and syndicated copies (same headline
    within 24 hours), keep the earliest published."""
    if articles.empty:
        return articles.assign(ticker=pd.Series(dtype=str))
    a = articles.dropna(subset=["published"]).sort_values("published")
    a = a.drop_duplicates(["article_id", "queried"])
    a = a.assign(_head=a["title"].str.lower().str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip())
    keep, last_seen = [], {}
    for i, h, t in zip(a.index, a["_head"], a["published"]):
        prev = last_seen.get(h)
        if h and prev is not None and prev[0] != a.at[i, "article_id"] and t - prev[1] < pd.Timedelta(hours=24):
            continue  # a syndicated copy of an earlier headline
        last_seen.setdefault(h, (a.at[i, "article_id"], t))
        keep.append(i)
    a = a.loc[keep].drop(columns="_head").rename(columns={"queried": "ticker"})
    # an article tagged with many companies is scored for at most a few of them
    a = a.groupby("article_id", group_keys=False).head(MAX_TICKERS_PER_ARTICLE)
    return a.reset_index(drop=True)


# --- 3. score -------------------------------------------------------------------------------------
_SUFFIX = re.compile(r"[,.]?\s+(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|holdings?|group|"
                     r"class [a-c]|common stock|n\.?v|s\.?a|ag|se|lp|llc)\.?$", re.IGNORECASE)


def anonymise(text: str, ticker: str, name: str | None) -> str:
    """Replace the company's name and ticker with "Company A"."""
    names = set()
    if name:
        n = str(name).strip()
        names.add(n)
        while True:
            m = _SUFFIX.sub("", n).strip()
            if m == n or not m:
                break
            names.add(m)
            n = m
    for n in sorted(names, key=len, reverse=True):
        if len(n) >= 3:
            text = re.sub(re.escape(n), "Company A", text, flags=re.IGNORECASE)
    sym = re.escape(ticker.split("-")[0]) if "-" not in ticker else re.escape(ticker)
    text = re.sub(rf"(\$|\b)({sym})(\.US)?\b", "Company A", text)
    return text


def requests_for(pairs: pd.DataFrame, names: dict, model: str) -> list[dict]:
    """Batch requests, one per (article, ticker); custom_id = article id + ticker."""
    out = []
    for r in pairs.itertuples():
        body = f"Headline: {r.title}\n\n{r.content}"[:MAX_CHARS]
        out.append({"custom_id": f"{r.article_id}-{re.sub(r'[^A-Za-z0-9_-]', '_', r.ticker)}"[:64],
                    "params": {"model": model, "max_tokens": 256, "system": SYSTEM,
                               "thinking": {"type": "disabled"},
                               "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
                               "messages": [{"role": "user", "content": anonymise(body, r.ticker, names.get(r.ticker))}]}})
    return out


def estimate_usd(reqs: list[dict]) -> tuple[int, float]:
    """(input tokens, dollars): about 4 characters a token, 40 tokens out, batch prices."""
    if not reqs:
        return 0, 0.0
    tokens = sum((len(r["params"]["messages"][0]["content"]) + len(SYSTEM) + 400) // 4 for r in reqs)
    pin, pout = BATCH_PRICE[reqs[0]["params"]["model"]]
    return tokens, tokens / 1e6 * pin + 40 * len(reqs) / 1e6 * pout


def _ledger(settings: dict) -> Path:
    return _dir(settings) / "batches.csv"


def _scored_keys(settings: dict, model: str) -> set:
    s = load_scores(settings)
    s = s[(s["model"] == model) & (s["prompt_version"] == PROMPT_VERSION)]
    return set(zip(s["article_id"], s["ticker"]))


def _pending_keys(settings: dict, model: str) -> set:
    led = _ledger(settings)
    if not led.exists():
        return set()
    df = pd.read_csv(led)
    out = set()
    for r in df[(df["model"] == model) & (df["status"] == "submitted")].itertuples():
        f = _dir(settings, "requests") / f"{r.batch_id}.parquet"
        if f.exists():
            p = pd.read_parquet(f)
            out |= set(zip(p["article_id"], p["ticker"]))
    return out


def submit(settings: dict, pairs: pd.DataFrame, model: str, purpose: str, max_usd: float | None) -> str | None:
    """Send one batch if its estimated cost is within max_usd; with max_usd None, only estimate."""
    from analyst.data.panel import load_panel

    if pairs.empty:
        print("Nothing new to score.")
        return None
    panel = load_panel(settings, verbose=False)
    names = panel.assets["name"].to_dict() if panel.assets is not None and "name" in panel.assets else {}
    reqs = requests_for(pairs, names, model)
    tokens, usd = estimate_usd(reqs)
    print(f"{len(reqs):,} articles for {model} ({purpose}): about {tokens:,} input tokens, about ${usd:.2f} "
          "at batch prices.")
    if max_usd is None:
        print("Estimate only; nothing was sent. To send it: add --submit --max-usd <dollars>.")
        return None
    if usd > max_usd:
        raise SystemExit(f"Estimated ${usd:.2f} is above --max-usd {max_usd:.2f}; nothing was sent.")
    import anthropic

    client = anthropic.Anthropic()  # ANTHROPIC_API_KEY from ~/.bashrc, or an `ant auth login` profile
    batch = client.messages.batches.create(requests=reqs)
    keys = pairs[["article_id", "ticker", "published"]].assign(
        custom_id=[r["custom_id"] for r in reqs])
    keys.to_parquet(_dir(settings, "requests") / f"{batch.id}.parquet", index=False)
    row = pd.DataFrame([{"batch_id": batch.id, "model": model, "purpose": purpose, "prompt_version": PROMPT_VERSION,
                         "requests": len(reqs), "estimated_usd": round(usd, 4),
                         "submitted_at": pd.Timestamp.now(tz="UTC").isoformat(), "status": "submitted"}])
    led = _ledger(settings)
    row.to_csv(led, mode="a", header=not led.exists(), index=False)
    print(f"Sent batch {batch.id}. Run `python -m analyst news collect` in an hour or two.")
    return batch.id


def press_pairs(settings: dict) -> pd.DataFrame:
    """Earnings press releases (8-K Item 2.02, Exhibit 99) from `edgar-daily`, as articles to score (T2)."""
    from analyst.data.edgar_daily import load_press

    p = load_press(settings)
    if p is None or p.empty:
        return pd.DataFrame(columns=["article_id", "ticker", "title", "content", "published"])
    return pd.DataFrame({"article_id": "8k-" + p["accession"].astype(str), "ticker": p["ticker"].astype(str),
                         "title": "Earnings press release", "content": p["press"].astype(str),
                         "published": pd.to_datetime(p["accepted"]).dt.tz_localize("America/New_York",
                                                                                   ambiguous="NaT").dt.tz_convert("UTC")})


def score(settings: dict, max_usd: float | None = None, model: str = LIVE_MODEL) -> list[str | None]:
    """News articles (purpose "live") and earnings press releases (purpose "press"), same prompt."""
    done = _scored_keys(settings, model) | _pending_keys(settings, model)
    out = []
    for purpose, pairs in (("live", dedupe(load_articles(settings))), ("press", press_pairs(settings))):
        new = pairs[[k not in done for k in zip(pairs["article_id"], pairs["ticker"])]] if len(pairs) else pairs
        out.append(submit(settings, new, model, purpose, max_usd))
    return out


def compare(settings: dict, n: int = 500, max_usd: float | None = None) -> list[str | None]:
    """First week: the same n recent articles on Haiku and Sonnet, to check the cheap model agrees."""
    pairs = dedupe(load_articles(settings))
    sample = pairs.sort_values("published").tail(n)
    return [submit(settings, sample, m, "compare", max_usd) for m in (LIVE_MODEL, COMPARE_MODEL)]


# --- 4. collect -----------------------------------------------------------------------------------
def collect(settings: dict) -> int:
    import anthropic

    led = _ledger(settings)
    if not led.exists():
        print("No batches sent yet.")
        return 0
    df = pd.read_csv(led)
    client = anthropic.Anthropic()
    stored = 0
    for i, r in df[df["status"] == "submitted"].iterrows():
        b = client.messages.batches.retrieve(r["batch_id"])
        if b.processing_status != "ended":
            print(f"  {r['batch_id']}: {b.processing_status}, {b.request_counts.processing} still running")
            continue
        keys = pd.read_parquet(_dir(settings, "requests") / f"{r['batch_id']}.parquet").set_index("custom_id")
        rows, bad = [], 0
        for res in client.messages.batches.results(r["batch_id"]):  # results come in any order: key by id
            if res.result.type != "succeeded" or res.custom_id not in keys.index:
                bad += 1
                continue
            msg = res.result.message
            if msg.stop_reason == "refusal":
                bad += 1
                continue
            text = next((blk.text for blk in msg.content if blk.type == "text"), "")
            try:
                out = json.loads(text)
            except ValueError:
                bad += 1
                continue
            k = keys.loc[res.custom_id]
            rows.append({"article_id": k["article_id"], "ticker": k["ticker"], "published": k["published"],
                         "model": r["model"], "prompt_version": r["prompt_version"], "batch_id": r["batch_id"],
                         "purpose": r["purpose"], "direction": int(out["direction"]), "surprise": int(out["surprise"]),
                         "type": out["type"], "horizon": out["horizon"], "input_tokens": msg.usage.input_tokens,
                         "output_tokens": msg.usage.output_tokens, "scored_at": pd.Timestamp.now(tz="UTC")})
        pd.DataFrame(rows, columns=SCORE_COLUMNS).to_parquet(_dir(settings, "scores") / f"{r['batch_id']}.parquet",
                                                             index=False)  # append-only, one file per batch
        df.loc[i, "status"] = "collected"
        stored += len(rows)
        tin = sum(x["input_tokens"] for x in rows)
        tout = sum(x["output_tokens"] for x in rows)
        pin, pout = BATCH_PRICE.get(r["model"], (np.nan, np.nan))
        print(f"  {r['batch_id']}: {len(rows):,} scores stored, {bad} failed; {tin:,} tokens in, {tout:,} out, "
              f"about ${tin / 1e6 * pin + tout / 1e6 * pout:.2f}")
    df.to_csv(led, index=False)
    return stored


def load_scores(settings: dict) -> pd.DataFrame:
    files = sorted(_dir(settings, "scores").glob("*.parquet"))
    if not files:
        return pd.DataFrame(columns=SCORE_COLUMNS)
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def compare_report(settings: dict) -> pd.DataFrame:
    s = load_scores(settings)
    s = s[s["purpose"] == "compare"]
    a, b = s[s["model"] == LIVE_MODEL], s[s["model"] == COMPARE_MODEL]
    m = a.merge(b, on=["article_id", "ticker"], suffixes=("_h", "_s"))
    if m.empty:
        raise SystemExit("No comparison scores yet: run `news compare --submit`, then `news collect`.")

    def kappa(x, y):
        po = float((x == y).mean())
        cats = set(x) | set(y)
        pe = sum(float((x == c).mean()) * float((y == c).mean()) for c in cats)
        return (po - pe) / (1 - pe) if pe < 1 else np.nan

    rows = []
    for f in ("direction", "surprise", "type", "horizon"):
        x, y = m[f + "_h"].astype(str), m[f + "_s"].astype(str)
        rows.append({"field": f, "articles": len(m), "same answer": float((x == y).mean()), "kappa": kappa(x, y)})
    table = pd.DataFrame(rows).set_index("field")
    tok = s.groupby("model")[["input_tokens", "output_tokens"]].mean()
    print(f"Haiku vs Sonnet on {len(m)} articles:\n{table.to_string(float_format='{:.2f}'.format)}")
    print(f"\nAverage tokens per article:\n{tok.round(0).to_string()}")
    opp = int(((m["direction_h"] * m["direction_s"]) < 0).sum())
    print(f"Opposite directions (one says better, the other worse): {opp} of {len(m)}")
    return table


# --- 5. features ------------------------------------------------------------------------------------
def knowable_day(dates: pd.DatetimeIndex, published: pd.Series) -> np.ndarray:
    """Trading-day position each article can first be used: its New York date if published before
    4 pm New York time, else the next trading day."""
    ts = pd.to_datetime(published, utc=True).dt.tz_convert("America/New_York")
    day = ts.dt.tz_localize(None).dt.normalize()
    late = (ts.dt.hour >= 16).to_numpy()
    di = dates.searchsorted(day.to_numpy())
    return di + (late & (di < len(dates)) & (dates[np.minimum(di, len(dates) - 1)] == day.to_numpy())).astype(int)


def daily_table(panel, value: str) -> pd.DataFrame | None:
    """Per trading day and ticker: the sum of `value` over scored articles (NaN where none). value:
    "tone" (direction x surprise), "count", "material" (surprise >= 1) or "months"."""
    s = load_scores(panel.settings)
    s = s[(s["model"] == LIVE_MODEL) & (s["prompt_version"] == PROMPT_VERSION) & (s["purpose"] == "live")]
    if s.empty:
        return None
    s = s.drop_duplicates(["article_id", "ticker"])
    col = pd.Series(np.arange(len(panel.tickers)), index=panel.tickers.astype(str))
    s = s[s["ticker"].isin(col.index)]
    di = knowable_day(panel.dates, s["published"])
    ok = di < len(panel.dates)
    v = {"tone": s["direction"] * s["surprise"], "count": pd.Series(1, index=s.index),
         "material": (s["surprise"] >= 1).astype(int), "months": (s["horizon"] == "months").astype(int)}[value]
    out = np.full((len(panel.dates), len(panel.tickers)), np.nan, dtype="float32")
    tj = col[s["ticker"]].to_numpy()
    vals = v.to_numpy(dtype="float32")
    filled = np.zeros(out.shape, dtype=bool)
    for d, j, x in zip(di[ok], tj[ok], vals[ok]):
        out[d, j] = (out[d, j] if filled[d, j] else 0.0) + x
        filled[d, j] = True
    first = int(di[ok].min()) if ok.any() else len(panel.dates)
    frame = pd.DataFrame(out, index=panel.dates, columns=panel.tickers)
    frame.iloc[first:] = frame.iloc[first:].fillna(0)  # scored days with no article: zero, before: unknown
    return frame
