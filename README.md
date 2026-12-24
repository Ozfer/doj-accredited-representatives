# DOJ accredited representative lookup

A searchable mirror of the Justice Department's roster of **recognized organizations and accredited representatives** — the people who are legally allowed to represent you in a US immigration matter without being a lawyer.

**Live site:** https://ozfer.github.io/doj-accredited-representatives/

## Why this exists

If someone is charging you for immigration help, there are exactly three ways they can be doing it legally: they are a licensed attorney, they are a DOJ-accredited representative working through a recognized nonprofit, or they are breaking the law. *Notario público*, "immigration consultant" and "document preparer" are not categories that exist in US immigration law.

The accredited-representative roster is public. It is also [three PDFs](https://www.justice.gov/eoir/recognition-accreditation-roster-reports), one of them 218 pages, whose own instructions tell you to press Ctrl+F. There is no search, no API, no CSV, and no record of who was on the list last month.

This repository turns those PDFs into structured data, publishes a search page, and — because an accreditation that *ends* matters more than one that begins — records every addition, removal and change in [`CHANGELOG.md`](CHANGELOG.md).

## What's here

| Path | What it is |
|---|---|
| [`index.html`](index.html) | The search page (no build step, no dependencies) |
| [`data/representatives.json`](data/representatives.json) | Every accredited representative |
| [`data/organizations.json`](data/organizations.json) | Every recognized organization, with offices |
| `data/*.csv` | The same, flat, for spreadsheets |
| [`data/meta.json`](data/meta.json) | Report date, counts, source URLs, PDF checksums |
| [`data/history.json`](data/history.json) | Every change set, newest first |
| [`CHANGELOG.md`](CHANGELOG.md) | The same history, readable |

### A representative record

```json
{
  "name": "Abdelnabi, Elfatih",
  "scope": "DHS only",
  "status": "Active",
  "accreditation_expires": "2026-11-01",
  "accreditation_pending_renewal": true,
  "organization": "International Rescue Committee, Inc.",
  "organization_recognized": "1996-02-23",
  "organization_expires": "2032-01-13",
  "organization_pending_renewal": false,
  "organization_status": "Active"
}
```

`scope` is the field that matters most and the one the PDF buries in the name column. **`full`** means the representative may appear before DHS *and* in immigration court and before the Board of Immigration Appeals. **`DHS only`** means they may not go to court. Most accreditations are DHS only.

## How the data is kept current

[`.github/workflows/update-roster.yml`](.github/workflows/update-roster.yml) runs **every day at 12:00 UTC**, and on demand.

The DOJ regenerates these PDFs every few weeks with no announcement, no feed and no version number, so there is nothing to subscribe to — polling is the only option. Most days this re-downloads identical PDFs and commits nothing: the job compares the parsed result against what is already committed and only writes when something actually changed, so an unchanged day leaves no commit behind.

Daily is more often than the source changes. It is deliberate while the
pipeline is young, because a parse that breaks on a reformatted PDF shows up
within a day instead of sitting undetected for a week, and because the
discipline lists — unlike the roster PDFs — can gain an entry at any time, and
those entries are the warnings. Weekly would be defensible once this has run
clean for a while; the cost either way is a few minutes of CI.

Each run:

1. Reads the DOJ roster page and resolves the three PDF links **by their link text**, so the job survives DOJ changing the numeric media IDs in the URLs.
2. Parses them.
3. Refuses to publish if the parse collapsed — see below.
4. Diffs against the previous committed data and writes the change record.
5. Commits only if something actually moved.

The run summary on the Actions tab lists anyone who came off the roster.

### Guard against silent breakage

The rosters are PDFs with no stable contract, so a layout change could quietly replace good data with an empty file. [`scripts/sanity_check.py`](scripts/sanity_check.py) blocks the commit unless the parse looks like a real roster:

- at least 1,000 representatives and 400 organizations, and
- a representative count within 1% of the figure the PDF states about itself.

That second check is exact, because the representatives roster prints its own count on page 1. At the time of writing the parser reads **2,629 representatives and DOJ states 2,629**.

## Disciplined practitioners

EOIR separately publishes lists of practitioners suspended, disbarred or
otherwise barred from immigration practice. `scripts/fetch_discipline.py`
parses both into `data/disciplined.json` (1,360 records as of 2026-12-24) and
the site searches them alongside the roster, showing a warning above any
roster results.

### The two sets do not intersect

Cross-matching all 2,629 accredited representatives against all 1,360
discipline records finds **no overlap**: zero exact name matches. The three
loosest surname-plus-first-name candidates are plainly different people —
`Jose E. Mantal Garcia` (Maryland) against `Rosas-Garcia, Jose Cruz`, for
instance, which are not even the same surname.

**Why, and why the obvious explanation is wrong.** The tempting answer is that
discipline terminates accreditation, so the disciplined leave the roster. That
does not survive contact with the data: 216 records are on the *previously*
disciplined list and 228 are marked reinstated. If the roster were simply
shedding disciplined people, some of those reinstatements should have come
back by now. None did.

The real reason is that these are two different populations. The discipline
lists are overwhelmingly attorneys — EOIR's own Spanish titles call them
*Lista de Abogados*, "list of lawyers" — and most listings arrive by
reciprocal discipline after a state bar acts, which can only happen to someone
holding a state law licence. Accredited representatives are non-lawyers at
recognized nonprofits. Reinstatement puts an attorney back to practising law;
it does not place them on a roster they were never eligible for. An accredited
representative who was disciplined would need their organization to apply for
accreditation again.

Before trusting a zero, confirm the matcher is not simply broken. The check
takes a roster name, flips it into the format the discipline list uses
(`Abasto Revilla, Claudia Mabel` → `Claudia Mabel Abasto Revilla`) and
confirms both normalize to the same key. They do.

**The consequence is the point.** Almost everyone on the discipline lists is
an attorney who was never on the roster, so before this, searching a disbarred
lawyer's name returned "no one by that name is on the roster" — the same
neutral, faintly reassuring answer as a name nobody has ever heard of. Now it
returns a warning.

Matching is by name, with prefixes of three characters or more, so `Lam`
surfaces `Lambert`. Each hit shows the full name and state and says to confirm
identity against the official list: a false alarm the reader can dismiss beats
a missed warning.

The daily workflow refreshes this list with `continue-on-error`, so an EOIR
outage cannot block the roster. Because that also means a failed fetch leaves
stale data behind a green run, the job summary prints the list's size and
fetch date and flags it once it is more than two days old.

## Checking a lawyer instead

Licensed attorneys are **not** on this roster — they are admitted by each state,
not by the Justice Department. Most people arriving here are actually asking
about someone who claims to be a lawyer, so the page also carries a jurisdiction
picker linking to the official licensing lookup for all 50 states, DC, Puerto
Rico, Guam and the US Virgin Islands, in `data/attorney_lookups.json`.

Three jurisdictions (Delaware, New Hampshire, South Dakota) publish no public
online lookup at all; for those the page gives the official phone number rather
than a link that cannot answer the question.

Every URL was fetched and confirmed before being added, and
`.github/workflows/check-links.yml` re-checks them weekly. This matters more
than it sounds: when the list was first assembled, 31 of 54 plausible-looking
URLs were already dead. A broken link here is worse than no link, because
someone cannot tell a moved page from a lawyer who does not exist.

The page also links EOIR's lists of currently and previously disciplined
practitioners. Those cover attorneys too — someone can hold a valid state
licence and still be barred from immigration practice.

## Known limits

- **Organizations: 954 parsed, 949 stated by DOJ.** The difference is a handful of organizations that appear under slightly different names across the three PDFs. Representatives are exact.
- **Eight organizations have no address block** in DOJ's own Organizations PDF, so no address is shown for them. That is a gap in the source, not the parse.
- **One representative has a blank status**, where a table row split across a page break in the source.
- The roster's own disclaimer notes that contact details are supplied by the organizations, and may be out of date.
- **Translations are machine-assisted** and have not been reviewed by a professional translator. English is authoritative; corrections are welcome.
- **Attorney lookups link out only.** This project does not mirror or search state bar records — each state publishes its own, under its own terms.

## Running it yourself

```bash
pip install pdfplumber
python scripts/fetch_and_parse.py    # downloads and parses; --use-cache to reuse PDFs
python scripts/sanity_check.py
python scripts/diff_roster.py        # compares against git HEAD
python -m http.server 8000           # then open http://localhost:8000
```

## This is an unofficial mirror

The authoritative source is the Department of Justice. If anything here disagrees with the PDFs on the [DOJ roster page](https://www.justice.gov/eoir/recognition-accreditation-roster-reports), **the PDFs are correct**. This project is not affiliated with or endorsed by the Department of Justice or any government agency.

Being absent from this roster does not prove someone is acting illegally — licensed attorneys are authorized separately and are **not** listed here. Verify an attorney through the bar association of the state where they practise.

Accreditation also does not by itself make someone your representative. That happens when they file **Form G-28** (USCIS) or **Form EOIR-28** (immigration court). Ask for a copy.

### Reporting fraud

- EOIR fraud program — EOIR.Fraud.Program@usdoj.gov
- Federal Trade Commission — https://reportfraud.ftc.gov/
- Your state consumer protection office or attorney general

To find free or low-cost nonprofit immigration help, use the [National Immigration Legal Services Directory](https://www.immigrationadvocates.org/legaldirectory/).

## Licence

Code is MIT ([`LICENSE`](LICENSE)). The underlying roster is a US government work and is in the public domain.
