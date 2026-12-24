#!/usr/bin/env python3
"""Check that every attorney-lookup link still resolves.

Bar associations move these pages often. A dead link here is worse than no
link: someone trying to check whether their lawyer is real hits a 404 and has
no way to tell whether that means "not found" or "page moved". So this runs on
a schedule and fails loudly.

Exit 0 if every link is reachable, 1 otherwise.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "attorney_lookups.json"

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# Several state sites sit behind bot protection and answer a scripted request
# with 401/403/406 while serving the page normally to a browser. That is not a
# broken link, so it is not a failure. A 404 or a dead host is.
BOT_BLOCKED = {401, 403, 406, 429}
TIMEOUT = 30


def check(entry: dict) -> tuple[dict, int | str]:
    req = urllib.request.Request(entry["url"], headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return entry, r.status
    except urllib.error.HTTPError as e:
        return entry, e.code
    except Exception as e:                      # DNS, TLS, timeout, reset
        return entry, type(e).__name__


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    entries = data["jurisdictions"]

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(check, entries))

    broken, blocked = [], []
    for entry, status in results:
        # Any 2xx is a live page. Tennessee answers 202 to a scripted request
        # and 200 to a browser, so checking for 200 alone cried wolf.
        if isinstance(status, int) and 200 <= status < 300:
            continue
        if status in BOT_BLOCKED:
            blocked.append((entry, status))
        else:
            broken.append((entry, status))

    print(f"Checked {len(entries)} attorney lookups: "
          f"{len(entries) - len(broken) - len(blocked)} OK, "
          f"{len(blocked)} bot-blocked (fine), {len(broken)} broken.")

    for entry, status in blocked:
        print(f"  note {entry['code']} {status} {entry['url']}")

    if broken:
        print("\nBroken links — fix data/attorney_lookups.json:", file=sys.stderr)
        for entry, status in broken:
            print(f"  {entry['code']} ({entry['name']}): {status}  {entry['url']}",
                  file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
