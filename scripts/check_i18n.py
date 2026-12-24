#!/usr/bin/env python3
"""Check every translation against English.

A missing key renders as an empty string, which would silently blank part of
the page for exactly the people least able to work around it. This fails the
build instead.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "i18n"
# Languages the page offers, as listed in index.html.
EXPECTED = ["en", "es", "zh-Hans", "vi", "ht", "ar", "pt", "ru", "km"]


def placeholders(value) -> set[str]:
    import re
    text = json.dumps(value, ensure_ascii=False)
    return set(re.findall(r"\{(\w+)\}", text))


def main() -> int:
    base = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    problems: list[str] = []

    for code in EXPECTED:
        path = I18N / f"{code}.json"
        if not path.exists():
            problems.append(f"{code}: file missing")
            continue
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{code}: invalid JSON ({e})")
            continue

        missing = base.keys() - d.keys()
        extra = d.keys() - base.keys()
        if missing:
            problems.append(f"{code}: missing keys {sorted(missing)}")
        if extra:
            problems.append(f"{code}: unknown keys {sorted(extra)}")

        if len(d.get("guidance", [])) != len(base["guidance"]):
            problems.append(
                f"{code}: {len(d.get('guidance', []))} guidance sections, "
                f"English has {len(base['guidance'])}")

        for key, value in base.items():
            if key not in d:
                continue
            want, got = placeholders(value), placeholders(d[key])
            if want != got:
                problems.append(
                    f"{code}.{key}: placeholders {sorted(got)} should be {sorted(want)}")

        for key, value in d.items():
            if isinstance(value, str) and not value.strip():
                problems.append(f"{code}.{key}: empty string")

    if problems:
        print("Translation problems:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    print(f"All {len(EXPECTED)} translations complete "
          f"({len(base)} keys each, placeholders consistent).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
