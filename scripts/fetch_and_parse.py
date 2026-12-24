#!/usr/bin/env python3
"""Fetch the DOJ EOIR Recognition & Accreditation rosters and parse them to JSON/CSV.

Source: https://www.justice.gov/eoir/recognition-accreditation-roster-reports
The three roster reports are published only as PDFs. This script resolves their
URLs by anchor text (so it survives DOJ changing the numeric media IDs),
downloads them, and extracts structured records.

Outputs (under data/):
  meta.json              report date, counts, source URLs, fetch timestamp
  representatives.json   one record per accredited representative
  organizations.json     one record per recognized organization
  representatives.csv    same, flat
  organizations.csv      same, flat
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import pdfplumber

ROSTER_PAGE = "https://www.justice.gov/eoir/recognition-accreditation-roster-reports"
BASE = "https://www.justice.gov"
UA = "eoir-roster-mirror/1.0 (+https://github.com/topics/open-government-data)"

# Anchor text on the roster page -> short name used throughout
WANTED = {
    "Recognized Organizations List": "organizations",
    "Accredited Representatives List": "representatives",
    "Organizations and Representatives, Listed by State": "by_state",
}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = ROOT / ".cache"


# justice.gov sits behind a filter that intermittently answers an automated
# request with 401 or 403 even when the same request succeeded minutes before.
# One blip should not cost a day's update, so transient answers are retried
# with a widening pause rather than failing the run.
TRANSIENT = {401, 403, 408, 429, 500, 502, 503, 504}


def get(url: str, attempts: int = 4) -> bytes:
    last: Exception | None = None
    for i in range(attempts):
        if i:
            time.sleep(5 * 2 ** (i - 1))   # 5s, 10s, 20s
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in TRANSIENT:
                raise
            print(f"  HTTP {e.code} from {url} (attempt {i + 1}/{attempts})",
                  file=sys.stderr)
        except urllib.error.URLError as e:
            last = e
            print(f"  {e.reason} from {url} (attempt {i + 1}/{attempts})",
                  file=sys.stderr)
    raise last  # type: ignore[misc]


def resolve_pdf_urls() -> dict[str, str]:
    """Find the three roster PDFs on the DOJ page by their link text."""
    page = get(ROSTER_PAGE).decode("utf-8", "replace")
    found: dict[str, str] = {}
    for m in re.finditer(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        href = html.unescape(m.group(1))
        text = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        text = re.sub(r"\s+", " ", text)
        for label, key in WANTED.items():
            if text.startswith(label) and key not in found:
                found[key] = href if href.startswith("http") else BASE + href
    missing = set(WANTED.values()) - set(found)
    if missing:
        raise SystemExit(
            f"Could not find roster links on {ROSTER_PAGE} for: {sorted(missing)}. "
            "The page layout probably changed; update WANTED."
        )
    return found


def download(urls: dict[str, str], use_cache: bool = False) -> dict[str, Path]:
    CACHE.mkdir(exist_ok=True)
    paths = {}
    for key, url in urls.items():
        p = CACHE / f"{key}.pdf"
        if use_cache and p.exists():
            print(f"  (cached) {p.name}")
        else:
            p.write_bytes(get(url))
        paths[key] = p
    return paths


# ---------------------------------------------------------------- text helpers

def clean(cell: str | None) -> str:
    if not cell:
        return ""
    return re.sub(r"\s+", " ", cell.replace("\n", " ")).strip()


def split_scope(name: str) -> tuple[str, str]:
    """'Doe, Jane (DHS only)' -> ('Doe, Jane', 'DHS only').

    Full accreditation (DHS + immigration courts and the BIA) is the absence of
    the marker, which is why it has to be recorded explicitly.
    """
    m = re.search(r"\(\s*DHS\s+only\s*\)", name, re.I)
    if m:
        return clean(name[: m.start()] + name[m.end():]), "DHS only"
    return clean(name), "full"


def split_expiry(value: str) -> tuple[str, bool]:
    """'04/17/26* (Pending Renewal)' -> ('2026-04-17', True)."""
    pending = "*" in value or "pending renewal" in value.lower()
    m = re.search(r"(\d{2})/(\d{2})/(\d{2,4})", value)
    if not m:
        return "", pending
    mm, dd, yy = m.groups()
    if len(yy) == 4:
        year = int(yy)
    else:
        # Recognition dates reach back to the 1990s ("02/23/96" = 1996) while
        # expirations run at most a few years out, so pivot at 50.
        year = 2000 + int(yy) if int(yy) <= 50 else 1900 + int(yy)
    try:
        return dt.date(year, int(mm), int(dd)).isoformat(), pending
    except ValueError:
        return "", pending


def parse_date(value: str) -> str:
    iso, _ = split_expiry(value)
    return iso


STREET_SUFFIX = (
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Court|Ct|"
    r"Place|Pl|Parkway|Pkwy|Highway|Hwy|Circle|Cir|Terrace|Trail|Square|Plaza|"
    r"Suite|Ste|Floor|Fl|#\d+)\.?"
)
STREET_THEN_CITY_RE = re.compile(rf"^(\d+\s+.*?{STREET_SUFFIX})\s+(.+)$", re.I)


def split_street_city(value: str) -> tuple[str, str]:
    """Some address lines run street and city together before the state.

    '1819 Gull Road Kalamazoo' -> ('1819 Gull Road', 'Kalamazoo')
    """
    if not value or not value[0].isdigit():
        return "", value
    m = STREET_THEN_CITY_RE.match(value)
    return (m.group(1), m.group(2)) if m else ("", value)


def report_date(pdf) -> str:
    text = pdf.pages[0].extract_text() or ""
    m = re.search(r"Report Last Updated on:\s*(\d{2}/\d{2}/\d{2,4})", text)
    return parse_date(m.group(1)) if m else ""


def header_count(pdf, label: str) -> int | None:
    text = pdf.pages[0].extract_text() or ""
    m = re.search(rf"Number of {label}:\s*([\d,]+)", text)
    return int(m.group(1).replace(",", "")) if m else None


def is_section_letter(row: list) -> bool:
    """Rows like ['A', None, None, ...] are alphabet dividers."""
    filled = [c for c in row if clean(c)]
    return len(filled) == 1 and len(clean(filled[0])) <= 2


def is_header_row(row: list) -> bool:
    first = clean(row[0]).lower()
    return first in {"accredited representative", "recognized organization"}


def norm_org(name: str) -> str:
    """Join key for organization names.

    Names wrap differently in each roster, and a name broken at a hyphen comes
    back as 'Galveston- Houston' in one PDF and 'Galveston-Houston' in another.
    """
    s = re.sub(r"\s+", " ", name).strip().casefold()
    s = re.sub(r"\s*-\s*", "-", s)
    s = re.sub(r"[.,]", "", s)
    return s


# ------------------------------------------------------------------- the reps

def parse_representatives(path: Path) -> tuple[list[dict], str, int | None]:
    """Parse the Accredited Representatives Roster (alphabetical by person).

    Columns: Representative | Accreditation Expiration | Rep Status |
             Organization | Date Recognized | Recognition Expiration | Org Status
    """
    records: list[dict] = []
    with pdfplumber.open(path) as pdf:
        stated = header_count(pdf, "Accredited Representatives")
        as_of = report_date(pdf)
        carry: dict[str, str] = {}
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    if len(row) < 7 or is_section_letter(row) or is_header_row(row):
                        continue
                    name_raw = clean(row[0])
                    # A row with no name continues the previous person's org block.
                    if not name_raw:
                        continue
                    org = clean(row[3]) or carry.get("organization", "")
                    org_recognized = parse_date(clean(row[4])) or carry.get("org_recognized", "")
                    org_exp_raw = clean(row[5])
                    org_status = clean(row[6]) or carry.get("org_status", "")
                    if clean(row[3]):
                        carry = {
                            "organization": org,
                            "org_recognized": org_recognized,
                            "org_status": org_status,
                        }
                    name, scope = split_scope(name_raw)
                    accred_exp, accred_pending = split_expiry(clean(row[1]))
                    org_exp, org_pending = split_expiry(org_exp_raw)
                    records.append(
                        {
                            "name": name,
                            "scope": scope,
                            "status": clean(row[2]),
                            "accreditation_expires": accred_exp,
                            "accreditation_pending_renewal": accred_pending,
                            "organization": org,
                            "organization_recognized": org_recognized,
                            "organization_expires": org_exp,
                            "organization_pending_renewal": org_pending,
                            "organization_status": org_status,
                        }
                    )
    return records, as_of, stated


# --------------------------------------------------- organizations + locations

ADDRESS_HEADING = "Recognized Organization Address"
# Any office heading, however it is worded. The roster contains both
# "Extension Office" and the misspelling "Extention Office", plus
# "Satellite Office", so match on the trailing word rather than a fixed list.
OFFICE_RE = re.compile(r"\boffices?\s*$", re.I)
# Phone numbers in the roster are not always well formed, e.g. "(208) 73-4870".
PHONE_RE = re.compile(r"^\(?\d{3}\)?[\s.-]?\d{2,4}[\s.-]?\d{4}$")
# ZIPs appear as 12345, 12345-6789 and (unhyphenated) 123456789.
CITY_STATE_ZIP_RE = re.compile(r"^(.*),\s*([A-Z]{2})\.?\s+(\d{5})(?:-?\d{4})?$")


def parse_org_addresses(path: Path, known: set[str]) -> dict[str, list[dict]]:
    """Pull the per-organization address blocks out of the Organizations roster.

    pdfplumber sometimes merges several organizations' blocks into one table
    cell, so this reads the page text as a line stream instead.

    Telling an organization's name from an office heading cannot be done on
    wording alone: headings end in "Office" ("Principal Office", "101 N. Avenue
    N - Lubbock Extension Office") but so do some organizations ("BPSOS,
    Inc-Houston Office"). `known` holds the organization names taken from the
    other two rosters, which settles it; the "Office" rule is only the fallback.
    """
    offices: dict[str, list[dict]] = {}
    org: str | None = None
    current: dict | None = None
    seen_city = False

    with pdfplumber.open(path) as pdf:
        in_section = False
        for page in pdf.pages:
            text = page.extract_text() or ""
            if ADDRESS_HEADING in text:
                in_section = True
            if not in_section:
                continue
            for raw in text.split("\n"):
                line = raw.strip()
                if not line or line.startswith(ADDRESS_HEADING) or len(line) <= 2:
                    continue
                if norm_org(line) in known:
                    org, current, seen_city = line, None, False
                    offices.setdefault(org, [])
                    continue
                if OFFICE_RE.search(line):
                    if org is None:
                        continue
                    current = {"office": line, "street": [], "city": "",
                               "state": "", "zip": "", "phone": ""}
                    offices.setdefault(org, []).append(current)
                    seen_city = False
                    continue
                if current is None:
                    continue
                if not seen_city:
                    m = CITY_STATE_ZIP_RE.match(line)
                    if m:
                        city, current["state"], current["zip"] = m.groups()
                        inline_street, city = split_street_city(city.strip())
                        if inline_street:
                            current["street"].append(inline_street)
                        current["city"] = city
                        seen_city = True
                    elif PHONE_RE.match(line):
                        current["phone"] = line
                    else:
                        current["street"].append(line)
                elif PHONE_RE.match(line) and not current["phone"]:
                    current["phone"] = line

    for entries in offices.values():
        for e in entries:
            if isinstance(e["street"], list):
                e["street"] = ", ".join(e["street"])
    return offices


def parse_by_state(path: Path) -> dict[str, dict]:
    """Parse the by-State-and-City roster to learn each organization's location."""
    located: dict[str, dict] = {}
    state = city = ""
    with pdfplumber.open(path) as pdf:
        as_of = report_date(pdf)
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cell = clean(row[0]) if row else ""
                    if not cell:
                        continue
                    others = [clean(c) for c in row[1:] if clean(c)]
                    # A lone all-caps cell is a state heading; a lone mixed-case
                    # cell is a city heading.
                    if not others:
                        if cell.isupper():
                            state, city = cell.title(), ""
                        else:
                            city = cell
                        continue
                    if is_header_row(row) or cell.lower() == "recognized organization":
                        continue
                    lines = [ln.strip() for ln in (row[0] or "").split("\n") if ln.strip()]
                    if not lines:
                        continue
                    org = lines[0]
                    located.setdefault(org, {"state": state, "city": city})
    return located, as_of


def canonicalize_org_names(reps: list[dict], addresses: dict) -> list[str]:
    """Rewrite each representative's organization to the roster's full name.

    A table row split across a page break leaves the organization cell holding
    only the first line of the name ('YMCA of Greater'), so those are matched
    back by unique prefix against the names in the address roster.
    """
    canonical = {norm_org(name): name for name in addresses}
    unresolved: list[str] = []
    for r in reps:
        raw = r["organization"]
        if not raw:
            continue
        key = norm_org(raw)
        if key in canonical:
            r["organization"] = canonical[key]
            continue
        matches = [full for k, full in canonical.items() if k.startswith(key)]
        if len(matches) == 1:
            r["organization"] = matches[0]
        else:
            unresolved.append(raw)
    return sorted(set(unresolved))


def build_organizations(reps, addresses, located) -> list[dict]:
    orgs: dict[str, dict] = {}
    located_by_norm = {norm_org(k): v for k, v in located.items()}
    for r in reps:
        name = r["organization"]
        if not name:
            continue
        o = orgs.setdefault(
            name,
            {
                "name": name,
                "recognized": r["organization_recognized"],
                "expires": r["organization_expires"],
                "pending_renewal": r["organization_pending_renewal"],
                "status": r["organization_status"],
                "representative_count": 0,
                "state": "",
                "city": "",
                "offices": [],
            },
        )
        o["representative_count"] += 1
    # Organizations with no representatives still appear in the address roster.
    for name in addresses:
        orgs.setdefault(
            name,
            {
                "name": name, "recognized": "", "expires": "", "pending_renewal": False,
                "status": "", "representative_count": 0, "state": "", "city": "",
                "offices": [],
            },
        )
    for name, o in orgs.items():
        o["offices"] = addresses.get(name, [])
        # The address block is the structured source; the by-state roster only
        # fills in organizations whose address block is missing.
        if o["offices"] and o["offices"][0]["state"]:
            o["state"] = o["offices"][0]["state"]
            o["city"] = o["offices"][0]["city"]
        else:
            loc = located_by_norm.get(norm_org(name))
            if loc:
                o["state"], o["city"] = loc["state"], loc["city"]
    return sorted(orgs.values(), key=lambda o: o["name"].lower())


# ------------------------------------------------------------------- outputting

def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def main() -> int:
    DATA.mkdir(exist_ok=True)
    print(f"Resolving roster links on {ROSTER_PAGE} ...")
    urls = resolve_pdf_urls()
    for k, v in urls.items():
        print(f"  {k}: {v}")
    paths = download(urls, use_cache="--use-cache" in sys.argv)
    digests = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in paths.items()}

    print("Parsing representatives ...")
    reps, as_of, stated_reps = parse_representatives(paths["representatives"])
    print(f"  {len(reps)} representatives (PDF header says {stated_reps})")

    print("Parsing by-state roster ...")
    located, _ = parse_by_state(paths["by_state"])
    print(f"  {len(located)} organizations located")

    # The by-state roster and the representative roster between them name every
    # organization, which is what lets the address parser tell a name from an
    # office heading.
    known = {norm_org(name) for name in located}
    known |= {norm_org(r["organization"]) for r in reps if r["organization"]}

    print("Parsing organization addresses ...")
    addresses = parse_org_addresses(paths["organizations"], known)
    print(f"  {len(addresses)} organizations with addresses")

    with pdfplumber.open(paths["organizations"]) as pdf:
        stated_orgs = header_count(pdf, "Recognized Organizations")

    unresolved = canonicalize_org_names(reps, addresses)
    if unresolved:
        print(f"  {len(unresolved)} organization name(s) not matched to an address block:")
        for name in unresolved:
            print(f"    - {name}")

    orgs = build_organizations(reps, addresses, located)
    reps.sort(key=lambda r: (r["name"].lower(), r["organization"].lower()))

    meta = {
        "report_date": as_of,
        "fetched_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "representative_count": len(reps),
        "organization_count": len(orgs),
        "representative_count_stated_by_doj": stated_reps,
        "organization_count_stated_by_doj": stated_orgs,
        "source_page": ROSTER_PAGE,
        "source_pdfs": urls,
        "pdf_sha256": digests,
    }

    (DATA / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    (DATA / "representatives.json").write_text(json.dumps(reps, indent=1) + "\n")
    (DATA / "organizations.json").write_text(json.dumps(orgs, indent=1) + "\n")
    write_csv(
        DATA / "representatives.csv", reps,
        ["name", "scope", "status", "accreditation_expires",
         "accreditation_pending_renewal", "organization", "organization_status",
         "organization_expires"],
    )
    write_csv(
        DATA / "organizations.csv",
        [{**o, "offices": len(o["offices"])} for o in orgs],
        ["name", "status", "recognized", "expires", "pending_renewal",
         "representative_count", "city", "state", "offices"],
    )

    print(f"\nReport date: {as_of}")
    print(f"Wrote {len(reps)} representatives and {len(orgs)} organizations to {DATA}")
    if stated_reps and abs(stated_reps - len(reps)) > max(5, stated_reps * 0.01):
        print(
            f"WARNING: parsed {len(reps)} representatives but the PDF header says "
            f"{stated_reps}. The table layout may have changed.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
