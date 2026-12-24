#!/usr/bin/env python3
"""Fetch EOIR's two disciplined-practitioner lists and write data/disciplined.json.

Being accredited and being disciplined are not mutually exclusive, and the
roster does not mention discipline at all. Someone searching a name needs both
answers at once, so this pulls the discipline lists into the same search.

The lists are mostly attorneys, who never appear on the accreditation roster.
That is exactly why they matter here: without them, searching a disbarred
lawyer's name returns "not found", which reads as neutral when it should read
as a warning.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "disciplined.json"

SOURCES = [
    ("current", "https://www.justice.gov/eoir/list-of-currently-disciplined-practitioners"),
    ("previous", "https://www.justice.gov/eoir/list-of-previously-disciplined-practitioners"),
]

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

TAG = re.compile(r"<[^>]+>")
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
# "(NEW)" is an editorial marker on the page, not part of anyone's name.
NEW_MARKER = re.compile(r"\(\s*new\s*\)", re.I)
# A trailing asterisk means "expelled before 2012", explained in a footnote.
STAR = re.compile(r"\*+\s*$")
# "Jane Doe see John Smith above" — a cross-reference to another row.
ALIAS = re.compile(r"\s+see\s+(.+?)\s+(?:above|below)\s*$", re.I)
PENDING = "Immediate suspension — final discipline pending"


def text(fragment: str) -> str:
    s = TAG.sub(" ", fragment)
    s = html.unescape(s)
    s = s.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


TRANSIENT = {401, 403, 408, 429, 500, 502, 503, 504}


def fetch(url: str, attempts: int = 4) -> str:
    """Retry the filter's intermittent 401/403 rather than lose the day."""
    for i in range(attempts):
        if i:
            time.sleep(5 * 2 ** (i - 1))
        try:
            return _fetch_once(url)
        except urllib.error.HTTPError as e:
            if e.code not in TRANSIENT or i == attempts - 1:
                raise
            print(f"  HTTP {e.code} from {url} (attempt {i + 1}/{attempts})",
                  file=sys.stderr)
        except urllib.error.URLError as e:
            if i == attempts - 1:
                raise
            print(f"  {e.reason} from {url} (attempt {i + 1}/{attempts})",
                  file=sys.stderr)
    raise RuntimeError("unreachable")


def _fetch_once(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def norm_name(name: str) -> str:
    """A comparable key: lowercased given+family words, initials dropped.

    The roster writes "Abbas, Issam A." and the discipline list writes
    "Issam A. Abbas". Dropping single-letter initials and sorting the rest
    makes those two meet, without inventing a match between different people.
    """
    s = name.casefold()
    s = re.sub(r"[.,]", " ", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv|esq)\b", " ", s)
    words = [w for w in re.split(r"[^a-z\u00c0-\u024f'-]+", s) if len(w) > 1]
    return " ".join(sorted(words))


def parse(page: str, status: str, url: str) -> list[dict]:
    body = page[page.find("<table"):]
    body = body[:body.find("</table>")]

    out = []
    for raw in ROW.findall(body):
        cells = [text(c) for c in CELL.findall(raw)]
        if len(cells) < 6 or cells[0].lower() == "name":
            continue
        name = STAR.sub("", NEW_MARKER.sub("", cells[0])).strip()
        if not name:
            continue

        # Some rows are cross-references: "Anita Chinatu Ogbuji see Anita C.
        # Kanu above". Both names belong to one person, and someone may search
        # either, so keep the row under the name searched and record the other.
        alias_of = None
        m = ALIAS.search(name)
        if m:
            name, alias_of = name[:m.start()].strip(), m.group(1).strip()

        # The date cells carry "(PDF)" from the link label; strip it.
        clean = lambda s: re.sub(r"\s*\(PDF\)\s*", "", s).strip(" -")
        discipline = clean(cells[3])
        suspended = clean(cells[2])
        out.append({
            "name": name,
            "key": norm_name(name),
            "location": cells[1].strip(" -") or None,
            # No final discipline yet means immediate suspension pending a
            # final order. That is still a bar on practising, so it must not
            # read as a blank.
            "discipline": discipline or (PENDING if suspended else None),
            "suspended": suspended or None,
            "effective": clean(cells[4]) or None,
            "reinstated": clean(cells[5]) or None,
            "alias_of": alias_of,
            "status": status,
        })
    return out


def main() -> int:
    records: list[dict] = []
    for status, url in SOURCES:
        page = fetch(url)
        rows = parse(page, status, url)
        if len(rows) < 50:
            print(f"Only {len(rows)} rows parsed from {url} — refusing to "
                  f"publish a list this short.", file=sys.stderr)
            return 1
        print(f"{status}: {len(rows)} practitioners")
        records.extend(rows)

    # Someone can appear on both lists (disciplined twice). Keep both rows but
    # let the page group them by name at render time.
    records.sort(key=lambda r: (r["key"], r["status"]))

    # Every visitor downloads this, so drop empty fields rather than shipping
    # thousands of nulls, and write it compactly.
    slim = [{k: v for k, v in r.items() if v} for r in records]

    OUT.write_text(json.dumps({
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": {s: u for s, u in SOURCES},
        "count": len(slim),
        "practitioners": slim,
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    print(f"Wrote {len(records)} records to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
