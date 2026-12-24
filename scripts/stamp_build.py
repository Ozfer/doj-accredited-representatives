#!/usr/bin/env python3
"""Stamp index.html with a token derived from the content it serves.

GitHub Pages sends `cache-control: max-age=600` on everything and offers no
way to change it. That alone is survivable, but the HTML and the JSON expire
independently, so a reader can end up running the new page against ten-minute
old translations — new wording simply does not appear, and the deploy looks
broken when it was fine.

Appending `?v=<token>` to every fetch ties the data to the page that asked for
it. The token is a hash of the content, not a timestamp, so a daily run that
changes nothing leaves every cache intact; only a real change invalidates it.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
# Everything index.html fetches at runtime, plus the page itself.
WATCHED = sorted((ROOT / "i18n").glob("*.json")) + sorted((ROOT / "data").glob("*.json"))
LINE = re.compile(r'^const BUILD = "([^"]*)";$', re.M)


def token(html_without_stamp: str) -> str:
    h = hashlib.sha256()
    h.update(html_without_stamp.encode("utf-8"))
    for path in WATCHED:
        # The name matters as well as the bytes: a renamed file is a change.
        h.update(path.name.encode("utf-8"))
        h.update(path.read_bytes())
    return h.hexdigest()[:10]


def main() -> int:
    html = INDEX.read_text(encoding="utf-8")
    if not LINE.search(html):
        print("index.html has no BUILD line to stamp", file=sys.stderr)
        return 1

    # Hash the page with the stamp neutralised, so stamping is idempotent:
    # running this twice on unchanged content yields the same token.
    neutral = LINE.sub('const BUILD = "";', html)
    new = token(neutral)
    current = LINE.search(html).group(1)

    if current == new:
        print(f"Build token unchanged ({new}); caches stay warm.")
        return 0

    INDEX.write_text(LINE.sub(f'const BUILD = "{new}";', html), encoding="utf-8")
    print(f"Build token {current or '(unset)'} -> {new} "
          f"({len(WATCHED)} data and translation files hashed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
