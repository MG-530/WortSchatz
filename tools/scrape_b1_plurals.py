#!/usr/bin/env python3
"""Scrape noun plurals for B1 words from dic.b-amooz.com and merge them into
``assets/plurals.json``.

The headword row of a word page shows ``[جمع: …]`` next to the article and
pronunciation, e.g. ``[اسم] der Apfel /ˈapfl/ … [جمع: Äpfel]``. Nouns whose
page has no such marker (or no plural) are reported and left untouched.

Most B1 pages are already in the scraper cache, so a normal run makes few
requests. Run from the repository root:

    python3 tools/scrape_b1_plurals.py [--limit N] [--workers N]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bamooz import CACHE_DIR, clean, fetch, log, word_url  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "assets" / "vocab_merged.json"
OUT = ROOT / "assets" / "plurals.json"

_PLURAL = re.compile(r"\[جمع:\s*([^\]]+)\]")
_EMPTY = {"", "-", "—", "–"}
# The site itself has a few broken rows: a plural that is really the
# genitive, and a dropped letter in Berufscoach. Correct those explicitly.
_FIXUPS = {
    "berufscoach": "Berufscoachs/Berufscoaches",
    "lieblingswort": "Lieblingswörter",
}


def parse_plural(html: str, noun: str = "") -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    row = soup.select_one(".word-row")
    if row is None:
        return None
    text = clean(row.get_text(" ", strip=True))
    m = _PLURAL.search(text)
    if not m:
        return None
    value = clean(m.group(1))
    if value in _EMPTY:
        return None
    if noun in _FIXUPS:
        return _FIXUPS[noun]
    # German nouns are capitalised; the site occasionally emits lowercase.
    return value[:1].upper() + value[1:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()

    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    data = json.loads(OUT.read_text(encoding="utf-8"))
    nouns = [w["german"] for w in vocab if w.get("level") == "B1" and w.get("word_type") == "noun"]
    todo = [w for w in nouns if w not in data]
    if args.limit:
        todo = todo[: args.limit]

    cached = sum(
        1
        for w in todo
        if (CACHE_DIR / (hashlib.sha1(word_url(w).encode()).hexdigest() + ".html")).exists()
    )
    log(f"B1 nouns: {len(nouns)}, with plural: {len(nouns) - len(todo)}, to check: {len(todo)} ({cached} cached)")

    def work(noun: str):
        html = fetch(word_url(noun))
        return noun, (parse_plural(html, noun) if html else None)

    added = 0
    misses: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, n): n for n in todo}
        for fut in as_completed(futures):
            noun, plural = fut.result()
            if plural:
                data[noun] = plural
                added += 1
                log(f"  ok   {noun} -> {plural}")
            else:
                misses.append(noun)
                log(f"  MISS {noun}")

    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    tmp.replace(OUT)
    log(f"added {added} plurals, total {len(data)}; misses: {len(misses)}")
    if misses:
        log("misses (first 80):", ", ".join(sorted(misses)[:80]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
