#!/usr/bin/env python3
"""Scrape B1 verb conjugations from dic.b-amooz.com and merge them into
``assets/conjugations.json``.

Only verbs that are missing from the asset are fetched; existing tables are
never overwritten. Verbs whose page has no conjugation card are reported and
left out (add an alias instead when a compound is conjugated on another
lemma, e.g. ``dagegen sein`` -> ``sein``).

Run from the repository root:

    python3 tools/scrape_b1_conjugations.py [--limit N] [--workers N]
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bamooz import clean, conjugation_url, fetch, log, split_bilingual, write_json  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "assets" / "vocab_merged.json"
OUT = ROOT / "assets" / "conjugations.json"

# Compound verbs conjugated on the page of their base verb.
ALIASES = {
    "dagegen sein": "sein",
}


def parse_conjugation(html: str, url: str):
    """Parse one page into the schema used by assets/conjugations.json."""
    soup = BeautifulSoup(html, "html.parser")
    card = soup.select_one(".conjugation-card")
    if card is None:
        return None

    moods = []
    mood = None
    pending = None
    for el in card.find_all(["h3", "h6", "table"]):
        classes = el.get("class") or []
        if el.name == "h3" and "conjugation-original-title" in classes:
            en, fa = split_bilingual(clean(el.get_text(" ", strip=True)))
            mood = {"mood": en, "mood_fa": fa, "tenses": []}
            moods.append(mood)
            pending = None
        elif el.name == "h6" and "conjugation-title" in classes:
            pending = split_bilingual(clean(el.get_text(" ", strip=True)))
        elif el.name == "table" and "conjugation-table" in classes and mood:
            if pending is None:
                if mood["mood"] != "Imperativ":
                    continue
                pending = ("Imperativ", "وجه امری")
            forms = []
            for tr in el.select("tr"):
                tds = tr.select("td")
                if len(tds) < 2:
                    continue
                p = clean(tds[0].get_text(" ", strip=True))
                cell = tds[1]
                span = cell.select_one("span")
                f = clean(cell.get_text(" ", strip=True))
                irr = span is not None and "irregular" in (span.get("class") or [])
                if p and f:
                    forms.append({"p": p, "f": f, "irr": irr})
            if forms:
                mood["tenses"].append(
                    {"tense": pending[0], "tense_fa": pending[1], "forms": forms}
                )
            pending = None

    moods = [m for m in moods if m["tenses"]]
    if not moods:
        return None
    return {"url": url, "moods": moods}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only first N verbs")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    data = json.loads(OUT.read_text(encoding="utf-8"))
    aliases = data.pop("_aliases", {})

    verbs = [w["german"] for w in vocab if w.get("level") == "B1" and w.get("word_type") == "verb"]
    todo = [v for v in verbs if v not in data and v not in aliases]
    if args.limit:
        todo = todo[: args.limit]

    log(f"B1 verbs: {len(verbs)}, already present: {len(verbs) - len(todo)}, to fetch: {len(todo)}")

    def work(verb: str):
        url = conjugation_url(verb)
        html = fetch(url)
        if html is None:
            return verb, None, None
        return verb, parse_conjugation(html, url), url

    added = 0
    misses: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, v): v for v in todo}
        for fut in as_completed(futures):
            verb, parsed, url = fut.result()
            if parsed:
                data[verb] = parsed
                added += 1
                log(f"  ok   {verb}")
            else:
                misses.append(verb)
                log(f"  MISS {verb}")

    for compound, base in ALIASES.items():
        if compound in verbs and base in data:
            aliases[compound] = base

    data["_aliases"] = dict(sorted(aliases.items()))
    write_json(OUT, data)
    log(f"added {added} tables, total {len(data) - 1}; misses: {len(misses)}")
    if misses:
        log("misses:", ", ".join(sorted(misses)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
