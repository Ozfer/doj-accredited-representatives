#!/usr/bin/env python3
"""Print a short Markdown summary of the current data, for the Actions run page."""

from __future__ import annotations

import datetime as dt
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

    # The discipline fetch is continue-on-error, so a failing EOIR page leaves
    # the previous file in place and the run still goes green. Say how old the
    # file is, so "quietly stale for weeks" cannot pass for "nothing changed".
    disc_path = DATA / "disciplined.json"
    if disc_path.exists():
        disc = json.loads(disc_path.read_text())
        fetched = (disc.get("fetched_at") or "")[:10]
        age = None
        if fetched:
            try:
                age = (dt.date.today() - dt.date.fromisoformat(fetched)).days
            except ValueError:
                pass
        line = f"- Discipline list: {disc.get('count', 0)} practitioners, fetched {fetched or 'unknown'}"
        if age is not None and age > 2:
            line += f" — **{age} days old, the fetch may be failing**"
        print(line)
    else:
        print("- Discipline list: **missing** — the warnings on the site are disabled")

    # Same reasoning as the discipline list: the roster fetch can now fail
    # without failing the run, so its age has to be visible somewhere.
    meta_path = DATA / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        got = (meta.get("fetched_at") or "")[:10]
        age = None
        if got:
            try:
                age = (dt.date.today() - dt.date.fromisoformat(got)).days
            except ValueError:
                pass
        line = f"- Roster: report dated {meta.get('report_date', '?')}, fetched {got or 'unknown'}"
        if age is not None and age > 2:
            line += f" — **{age} days old, the fetch may be failing**"
        print(line)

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
