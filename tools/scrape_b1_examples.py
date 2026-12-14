#!/usr/bin/env python3
"""Scrape example sentences for B1 words from dic.b-amooz.com and merge them
into ``assets/examples.json``.

Each word page lists up to three numbered German sentences (``.example-box``)
next to their Persian translations (``.translation-example-box``). Words
already present in the asset are skipped, so re-runs are cheap.

Run from the repository root:

    python3 tools/scrape_b1_examples.py [--limit N] [--workers N]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bamooz import clean, fetch, log, word_url, write_json  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "assets" / "vocab_merged.json"
OUT = ROOT / "assets" / "examples.json"
MAX_EXAMPLES = 3
_NUMBER = re.compile(r"^\s*\d+\.\s*")


def _sentence(text: str) -> str:
    return _NUMBER.sub("", clean(text)).strip()


def parse_examples(html: str) -> list[dict[str, str]]:
    """Up to three {de, fa} pairs, in page order, de-duplicated by sentence."""
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in soup.select(".word-row"):
        de_boxes = row.select(".example-box")
        fa_boxes = row.select(".translation-example-box")
        for de_box, fa_box in zip(de_boxes, fa_boxes):
            de = _sentence(de_box.get_text(" ", strip=True))
            fa = _sentence(fa_box.get_text(" ", strip=True))
            if not de or de in seen:
                continue
            seen.add(de)
            out.append({"de": de, "fa": fa})
            if len(out) >= MAX_EXAMPLES:
                return out
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only first N words")
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()

    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    data = json.loads(OUT.read_text(encoding="utf-8"))

    words = [w["german"] for w in vocab if w.get("level") == "B1"]
    todo = [w for w in words if w not in data]
    if args.limit:
        todo = todo[: args.limit]

    log(f"B1 words: {len(words)}, already have examples: {len(words) - len(todo)}, to fetch: {len(todo)}")

    def work(word: str):
        html = fetch(word_url(word))
        if html is None:
            return word, []
        return word, parse_examples(html)

    added = 0
    misses: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, w): w for w in todo}
        for fut in as_completed(futures):
            word, examples = fut.result()
            if examples:
                data[word] = examples
                added += 1
                log(f"  ok   {word} ({len(examples)})")
            else:
                misses.append(word)
                log(f"  MISS {word}")

    write_json(OUT, data)
    log(f"added {added} words, total {len(data)}; misses: {len(misses)}")
    if misses:
        log("misses (first 80):", ", ".join(sorted(misses)[:80]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
