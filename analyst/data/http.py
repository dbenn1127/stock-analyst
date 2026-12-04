"""Shared HTTP helpers: patient retries and a simple rate limiter that works across threads."""
from __future__ import annotations

import os
import threading
import time
from urllib.parse import urlparse

import requests

KEY_ENVS = ("EODHD_API_KEY", "MASSIVE_API_KEY", "FRED_API_KEY")


def scrub(text) -> str:
    """Remove API keys from any text before it can reach the screen or a traceback."""
    text = str(text)
    for env in KEY_ENVS:
        key = os.environ.get(env)
        if key and len(key) >= 6:
            text = text.replace(key, "***")
    return text


class RequestFailed(Exception):
    """A request failed; the message names the site and status but never the key."""


def check(resp: requests.Response) -> None:
    """Like raise_for_status, but the error shows only host and path, never the query string."""
    if resp.status_code >= 400:
        u = urlparse(resp.url or "")
        raise RequestFailed(f"{resp.status_code} from {u.netloc}{u.path}: {scrub(resp.text[:200])}")


class RateLimiter:
    """At most `per_minute` requests per minute, shared by every thread that calls wait()."""

    def __init__(self, per_minute: float):
        self.interval = 60.0 / max(1e-9, per_minute)
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self.interval
        if start > now:
            time.sleep(start - now)


class DailyLimitReached(Exception):
    pass


def get(session: requests.Session, url: str, params: dict | None = None, tries: int = 6,
        timeout: float = 90, limiter: RateLimiter | None = None, quiet: bool = False,
        headers: dict | None = None) -> requests.Response:
    """GET with patience: slow responses, dropped connections, rate limits and server errors
    are retried with growing waits instead of stopping a long download."""
    resp = None
    for attempt in range(tries):
        if limiter is not None:
            limiter.wait()
        try:
            resp = session.get(url, params=params, timeout=timeout, headers=headers)
        except (requests.Timeout, requests.ConnectionError) as e:
            if attempt == tries - 1:
                # requests' own message includes the full address, key and all, so replace it
                raise RequestFailed(f"{type(e).__name__} contacting {urlparse(url).netloc} after "
                                    f"{tries} tries") from None
            wait = 30 * (attempt + 1)
            if not quiet:
                print(f"  network hiccup ({type(e).__name__}); retrying in {wait}s")
            time.sleep(wait)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == tries - 1:
                if resp.status_code == 429:
                    raise DailyLimitReached(scrub(resp.text[:200]))
                return resp
            wait = 60 if resp.status_code == 429 else 30 * (attempt + 1)
            if not quiet:
                print(f"  server said {resp.status_code}; retrying in {wait}s")
            time.sleep(wait)
            continue
        return resp
    return resp
