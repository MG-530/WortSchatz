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
_ZERO_WIDTH = "\u200b\u200c\u200d\u200e\u200f\ufeff"
# German sentence terminators; fragments (collocations) lack them.
_TERMINATORS = tuple('.!?"…')
# Two markups serve the same purpose on the site: older pages use
# .example-box, newer ones put the sentence in .prepositioned-form.
DE_SELECTORS = [".example-box", ".prepositioned-form"]
FA_SELECTORS = [".translation-example-box", ".prepositioned-form-translation"]


def _sentence(text: str) -> str:
    return _NUMBER.sub("", clean(text)).strip().strip(_ZERO_WIDTH).strip()


def parse_examples(html: str) -> list[dict[str, str]]:
    """Up to three {de, fa} pairs, in page order, de-duplicated by sentence.

    Both markup variants are read: ``example-box`` pairs and the inline
    ``prepositioned-form`` sentences used for collocations/idioms. Full
    sentences are preferred over noun/verb phrases, which the site also
    lists as usage examples.
    """
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for de_sel, fa_sel in zip(DE_SELECTORS, FA_SELECTORS):
        de_boxes = soup.select(de_sel)
        fa_boxes = soup.select(fa_sel)
        for de_box, fa_box in zip(de_boxes, fa_boxes):
            de = _sentence(de_box.get_text(" ", strip=True))
            fa = _sentence(fa_box.get_text(" ", strip=True))
            if not de or de in seen:
                continue
            seen.add(de)
            out.append({"de": de, "fa": fa})
    full = [e for e in out if e["de"].endswith(_TERMINATORS)]
    fragments = [e for e in out if e not in full]
    return (full + fragments)[:MAX_EXAMPLES]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only first N words")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument(
        "--only-missing",
        action="store_true",
        help="skip words that already have any example sentence",
    )
    args = ap.parse_args()

    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    data = json.loads(OUT.read_text(encoding="utf-8"))

    words = [w["german"] for w in vocab if w.get("level") == "B1"]
    todo = [w for w in words if not (args.only_missing and w in data)]
    if args.limit:
        todo = todo[: args.limit]

    log(f"B1 words: {len(words)}, to check: {len(todo)}")

    def work(word: str):
        html = fetch(word_url(word))
        if html is None:
            return word, []
        return word, parse_examples(html)

    new_words = 0
    enriched = 0
    added_sentences = 0
    misses: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, w): w for w in todo}
        for fut in as_completed(futures):
            word, examples = fut.result()
            if word not in data:
                if examples:
                    data[word] = examples
                    new_words += 1
                    added_sentences += len(examples)
                    log(f"  new  {word} ({len(examples)})")
                else:
                    misses.append(word)
                continue
            current = data[word]
            seen = {e["de"] for e in current}
            grew = 0
            for e in examples:
                if len(current) >= MAX_EXAMPLES:
                    break
                if e["de"] in seen:
                    continue
                current.append(e)
                seen.add(e["de"])
                grew += 1
            if grew:
                enriched += 1
                added_sentences += grew
                log(f"  more {word} (+{grew}, now {len(current)})")

    write_json(OUT, data)
    log(
        f"new words: {new_words}, enriched words: {enriched}, "
        f"added sentences: {added_sentences}, total words: {len(data)}; "
        f"without examples: {len(misses)}"
    )
    if misses:
        log("misses (first 80):", ", ".join(sorted(misses)[:80]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
