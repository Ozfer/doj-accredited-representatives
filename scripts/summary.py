#!/usr/bin/env python3
"""Print a short Markdown summary of the current data, for the Actions run page."""

from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def main() -> int:
    meta_path = DATA / "meta.json"
    if not meta_path.exists():
        print("No data was produced.")
        return 0
    meta = json.loads(meta_path.read_text())
    print("### Roster check\n")
    print(f"- DOJ report date: **{meta['report_date']}**")
    print(f"- Representatives: {meta['representative_count']} "
          f"(DOJ states {meta['representative_count_stated_by_doj']})")
    print(f"- Organizations: {meta['organization_count']} "
          f"(DOJ states {meta['organization_count_stated_by_doj']})")

    changes_path = DATA / "changes.json"
    if not changes_path.exists():
        return 0
    ch = json.loads(changes_path.read_text())
    for section in ("representatives", "organizations"):
        d = ch.get(section) or {}
        if not d:
            continue
        added, removed, changed = (len(d.get(k, [])) for k in ("added", "removed", "changed"))
        if added or removed or changed:
            print(f"- {section.capitalize()}: "
                  f"{added} added, **{removed} removed**, {changed} changed")
    removed = (ch.get("representatives") or {}).get("removed") or []
    if removed:
        print("\n**No longer accredited:**\n")
        for r in removed[:20]:
            print(f"- {r['name']} — {r.get('organization', '')}")
        if len(removed) > 20:
            print(f"- …and {len(removed) - 20} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
