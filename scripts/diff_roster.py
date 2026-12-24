#!/usr/bin/env python3
"""Compare the freshly parsed roster against the last committed one.

Run after fetch_and_parse.py. Reads the previous data/*.json out of git HEAD,
compares it with the working tree, and records what changed.

Removals matter more than additions here: a representative dropping off the
roster means they are no longer authorized to represent anyone, which is
exactly what a published PDF with no history makes impossible to notice.

Writes:
  data/changes.json   the latest change set
  data/history.json   every change set so far, newest first
  CHANGELOG.md        the same thing, readable
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Fields whose change is worth reporting, and how to label them.
REP_WATCHED = {
    "organization": "organization",
    "scope": "accreditation scope",
    "status": "status",
    "accreditation_expires": "accreditation expiry",
    "accreditation_pending_renewal": "pending renewal",
}
ORG_WATCHED = {
    "status": "status",
    "expires": "recognition expiry",
    "pending_renewal": "pending renewal",
    "city": "city",
    "state": "state",
}


def git_show(path: str) -> list | dict | None:
    """Read a file as it exists in git HEAD, or None on the first run."""
    try:
        out = subprocess.run(
            ["git", "show", f"HEAD:{path}"],
            cwd=ROOT, capture_output=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def load(name: str):
    return json.loads((DATA / name).read_text())


def key_rep(r: dict) -> str:
    return f"{r['name']}|{r['organization']}"


def diff(previous: list, current: list, keyfn, watched: dict, label: str) -> dict:
    prev = {keyfn(x): x for x in previous}
    curr = {keyfn(x): x for x in current}
    added = [curr[k] for k in curr.keys() - prev.keys()]
    removed = [prev[k] for k in prev.keys() - curr.keys()]
    changed = []
    for k in prev.keys() & curr.keys():
        deltas = [
            {"field": field, "label": lbl,
             "from": prev[k].get(field), "to": curr[k].get(field)}
            for field, lbl in watched.items()
            if prev[k].get(field) != curr[k].get(field)
        ]
        if deltas:
            entry = {"name": curr[k]["name"], "changes": deltas}
            if label == "representatives":
                entry["organization"] = curr[k]["organization"]
            changed.append(entry)
    sort_key = lambda x: x["name"].lower()
    return {
        "added": sorted(added, key=sort_key),
        "removed": sorted(removed, key=sort_key),
        "changed": sorted(changed, key=sort_key),
    }


def render_markdown(entry: dict) -> str:
    out = [f"## {entry['report_date']} roster"]
    prev = entry.get("previous_report_date")
    out.append("")
    out.append(
        f"Compared with the {prev} roster. "
        f"{entry['representative_count']} representatives, "
        f"{entry['organization_count']} organizations."
        if prev else
        f"First recorded roster. {entry['representative_count']} representatives, "
        f"{entry['organization_count']} organizations."
    )
    out.append("")
    for section, title in (("representatives", "Representatives"),
                           ("organizations", "Organizations")):
        d = entry[section]
        if not (d["added"] or d["removed"] or d["changed"]):
            continue
        out.append(f"### {title}")
        out.append("")
        if d["removed"]:
            out.append(f"**Removed ({len(d['removed'])})** — no longer on the roster:")
            out.append("")
            for r in d["removed"]:
                org = f" — {r.get('organization')}" if r.get("organization") else ""
                out.append(f"- {r['name']}{org}")
            out.append("")
        if d["added"]:
            out.append(f"**Added ({len(d['added'])})**")
            out.append("")
            for r in d["added"]:
                org = f" — {r.get('organization')}" if r.get("organization") else ""
                out.append(f"- {r['name']}{org}")
            out.append("")
        if d["changed"]:
            out.append(f"**Changed ({len(d['changed'])})**")
            out.append("")
            for r in d["changed"]:
                bits = ", ".join(
                    f"{c['label']} {c['from']!r} to {c['to']!r}" for c in r["changes"]
                )
                out.append(f"- {r['name']}: {bits}")
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def main() -> int:
    meta = load("meta.json")
    reps = load("representatives.json")
    orgs = load("organizations.json")

    prev_meta = git_show("data/meta.json") or {}
    prev_reps = git_show("data/representatives.json")
    prev_orgs = git_show("data/organizations.json")
    first_run = prev_reps is None

    if not first_run and prev_meta.get("report_date") == meta["report_date"]:
        print(f"Roster still dated {meta['report_date']}; no new report.")
        # Still refresh changes.json's checked-at stamp so the site can show it.
        changes_path = DATA / "changes.json"
        if changes_path.exists():
            current = json.loads(changes_path.read_text())
            current["last_checked"] = meta["fetched_at"]
            changes_path.write_text(json.dumps(current, indent=1) + "\n")
        return 0

    entry = {
        "report_date": meta["report_date"],
        "previous_report_date": prev_meta.get("report_date"),
        "last_checked": meta["fetched_at"],
        "representative_count": meta["representative_count"],
        "organization_count": meta["organization_count"],
        "representatives": diff(prev_reps or [], reps, key_rep,
                                REP_WATCHED, "representatives"),
        "organizations": diff(prev_orgs or [], orgs, lambda o: o["name"],
                              ORG_WATCHED, "organizations"),
    }
    if first_run:
        # Everything would otherwise read as "added" on the very first import.
        for section in ("representatives", "organizations"):
            entry[section] = {"added": [], "removed": [], "changed": []}
        entry["note"] = "Baseline import; change tracking starts from here."

    (DATA / "changes.json").write_text(json.dumps(entry, indent=1) + "\n")

    history = git_show("data/history.json") or []
    history = [h for h in history if h.get("report_date") != entry["report_date"]]
    history.insert(0, entry)
    (DATA / "history.json").write_text(json.dumps(history, indent=1) + "\n")

    header = (
        "# Changelog\n\n"
        "Every change to the DOJ EOIR Recognition & Accreditation roster that "
        "this mirror has seen. Generated by `scripts/diff_roster.py`.\n\n"
    )
    body = "\n".join(render_markdown(h) for h in history)
    (ROOT / "CHANGELOG.md").write_text(header + body)

    r, o = entry["representatives"], entry["organizations"]
    print(f"Roster {entry['report_date']} (was {entry['previous_report_date']})")
    print(f"  representatives: +{len(r['added'])} -{len(r['removed'])} "
          f"~{len(r['changed'])}")
    print(f"  organizations:   +{len(o['added'])} -{len(o['removed'])} "
          f"~{len(o['changed'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
