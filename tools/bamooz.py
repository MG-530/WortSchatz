"""Shared helpers for the dic.b-amooz.com scrapers in this folder.

Pages are cached on disk, so a re-run resumes where it stopped instead of
hammering the site. Requests are throttled and retried on transient
errors (429 / 5xx). See ``scrape_b1_examples.py`` and
``scrape_b1_conjugations.py`` for the two data sets.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
import urllib.parse
from pathlib import Path

import requests

BASE = "https://dic.b-amooz.com"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
CACHE_DIR = Path(os.environ.get("TMPDIR", "/tmp")) / "opencode" / "scrape" / "cache"

_thread = threading.local()
_print_lock = threading.Lock()


def log(*args) -> None:
    with _print_lock:
        print(*args, flush=True)


def _session() -> requests.Session:
    if not hasattr(_thread, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "fa,de;q=0.8"})
        _thread.session = s
    return _thread.session


def word_url(word: str) -> str:
    return f"{BASE}/de/dictionary/w?word={urllib.parse.quote(word)}"


def conjugation_url(verb: str) -> str:
    return f"{BASE}/de/dictionary/conjugation/v?verb={urllib.parse.quote(verb)}"


def _cache_file(url: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".html")


def fetch(url: str, *, use_cache: bool = True, retries: int = 4) -> str | None:
    """Return the page HTML, or None when the site answers 404."""
    cf = _cache_file(url)
    if use_cache and cf.exists():
        return cf.read_text(encoding="utf-8")

    delay = 1.0
    for attempt in range(retries):
        try:
            r = _session().get(url, timeout=40)
            if r.status_code == 404:
                return None
            if r.status_code == 429 or r.status_code >= 500:
                wait = float(r.headers.get("Retry-After", delay))
                log(f"  HTTP {r.status_code}, retry in {wait:.0f}s: {url}")
                time.sleep(wait)
                delay *= 2
                continue
            r.raise_for_status()
            text = r.text
            cf.write_text(text, encoding="utf-8")
            # be polite: small jitter between requests
            time.sleep(random.uniform(0.15, 0.45))
            return text
        except requests.RequestException as e:
            if attempt == retries - 1:
                log(f"  giving up: {url} ({e})")
                return None
            wait = delay + random.uniform(0, 1)
            log(f"  {type(e).__name__}, retry in {wait:.0f}s: {url}")
            time.sleep(wait)
            delay *= 2
    return None


def clean(text: str) -> str:
    """Collapse the site's line breaks / nbsp indentation into one line."""
    return " ".join(text.replace("\xa0", " ").split())


def split_bilingual(title: str) -> tuple[str, str]:
    """"Präsens / حال ساده" -> ("Präsens", "حال ساده")."""
    parts = [p.strip() for p in title.split("/", 1)]
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def write_json(path: Path, data) -> None:
    """Minified JSON, written atomically so an interrupted run can't truncate
    a checked-in asset (the project stores these files without whitespace)."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp.replace(path)
