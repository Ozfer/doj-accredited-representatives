#!/usr/bin/env python3
"""Refuse to publish a parse that collapsed.

The rosters are PDFs with no stable contract, so a DOJ layout change would
otherwise quietly replace a working dataset with an empty one. Exits non-zero
when the numbers do not look like a real roster.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

MIN_REPRESENTATIVES = 1000
MIN_ORGANIZATIONS = 400


def main() -> int:
    meta = json.loads((DATA / "meta.json").read_text())
    reps = meta["representative_count"]
    orgs = meta["organization_count"]
    stated = meta.get("representative_count_stated_by_doj")

    print(f"Parsed {reps} representatives "
          f"(DOJ states {stated}) and {orgs} organizations.")

    if reps < MIN_REPRESENTATIVES or orgs < MIN_ORGANIZATIONS:
        print(f"FAIL: only {reps} representatives / {orgs} organizations parsed; "
              "the PDF layout has probably changed.", file=sys.stderr)
        return 1

    # The representatives roster states its own count, so this is exact.
    if stated and abs(stated - reps) > max(5, stated * 0.01):
        print(f"FAIL: parsed {reps} representatives but the PDF header states "
              f"{stated}.", file=sys.stderr)
        return 1

    print("OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
