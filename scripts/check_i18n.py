#!/usr/bin/env python3
"""Check every translation against English, string by string.

A missing key renders as an empty string, which would silently blank part of
the page for exactly the people least able to work around it. A string left in
English is worse than blank: it looks deliberate, so nobody reports it.

This walks the whole structure rather than the top-level keys, because the
guidance sections nest paragraphs and a dropped paragraph inside one used to
pass unnoticed.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "i18n"
# Languages the page offers, as listed in index.html.
EXPECTED = ["en", "es", "zh-Hans", "vi", "ht", "ar", "pt", "ru", "km"]

# Deliberate departures from the English structure.
#
# Spanish carries one paragraph English has no reason to: in much of Latin
# America a "notario publico" really is a lawyer, so the word reassures the
# people most often defrauded by it here. That asymmetry is the point, not drift.
ALLOWED_EXTRA = {"es": {"guidance[1].paragraphs[2]"}}

# Strings a translation may legitimately leave identical to English, such as
# bare proper nouns. Keyed by language, or "*" for all.
ALLOWED_IDENTICAL: dict[str, set[str]] = {}


def flatten(value, prefix: str = "") -> dict[str, str]:
    """Every translatable string in the file, by path."""
    out: dict[str, str] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            out.update(flatten(item, f"{prefix}[{i}]"))
    elif isinstance(value, str):
        out[prefix] = value
    return out


def placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", text))


def main() -> int:
    base = flatten(json.loads((I18N / "en.json").read_text(encoding="utf-8")))
    problems: list[str] = []

    for code in EXPECTED:
        path = I18N / f"{code}.json"
        if not path.exists():
            problems.append(f"{code}: file missing")
            continue
        try:
            d = flatten(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            problems.append(f"{code}: invalid JSON ({e})")
            continue

        allowed_extra = ALLOWED_EXTRA.get(code, set())
        allowed_same = ALLOWED_IDENTICAL.get(code, set()) | ALLOWED_IDENTICAL.get("*", set())

        for key in sorted(base.keys() - d.keys()):
            problems.append(f"{code}.{key}: missing")
        for key in sorted(d.keys() - base.keys() - allowed_extra):
            problems.append(f"{code}.{key}: not in English")

        for key, english in base.items():
            if key not in d:
                continue
            got = d[key]
            if not got.strip():
                problems.append(f"{code}.{key}: empty string")
                continue
            want_p, got_p = placeholders(english), placeholders(got)
            if want_p != got_p:
                problems.append(
                    f"{code}.{key}: placeholders {sorted(got_p)} should be {sorted(want_p)}")
            if code != "en" and key not in allowed_same \
                    and got.strip() == english.strip() and re.search(r"[A-Za-z]{4}", english):
                problems.append(f"{code}.{key}: still English ({english[:50]!r})")

    if problems:
        print("Translation problems:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    print(f"All {len(EXPECTED)} translations complete "
          f"({len(base)} strings each, nothing left in English).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
