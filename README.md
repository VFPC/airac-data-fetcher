# AIRAC Data Fetcher

Python CLI tool that prepares the working directory for each AIRAC cycle in the [VFPC](https://github.com/VFPC) ecosystem.

This tool fetches and prepares source files. It does **not** run `New-SRDParser`, and it does **not** archive cycle data into `airac-data`.

## What it does

For a given AIRAC cycle, the tool:

1. Creates the cycle working directory (`vFPC YYNN/`)
2. Copies `in.json` from the newest archived cycle in your `airac-data` clone
3. Downloads the UK eAIP HTML files needed by downstream tools
4. Downloads the NATS SRD workbook and converts it to `Routes.csv` and `Notes.csv`
5. Downloads the VATSIM UK sector file (`.sct`), or with `--skip-sct` copies the newest archived one forward
6. Attempts to fetch Irish and French ENR 4.4 HTML as non-fatal support inputs
7. Attempts to fetch the Irish ENR 4.4 PDF as a non-fatal support input
8. Downloads the EUROCONTROL RAD workbook

After `fetch` completes:

- run [VFPC/New-SRDParser](https://github.com/VFPC/New-SRDParser) (`CYCLE=<cycle>`): it writes candidates `out.<cycle>_rc<n>.json` into the cycle folder, and the accepted one is promoted to `out.json` (vFPC-Hub cycle template Step 11)
- if you want to archive the cycle, run [VFPC/airac-archiver](https://github.com/VFPC/airac-archiver)

## Related repos

| Repo | Purpose |
|------|---------|
| [VFPC/New-SRDParser](https://github.com/VFPC/New-SRDParser) | Reads `Routes.csv`, `.sct`, and `in.json` from the cycle folder and writes `out.<cycle>_rc<n>.json` candidates there |
| [VFPC/AIP-Parser](https://github.com/VFPC/AIP-Parser) | Reads the fetched eAIP HTML files |
| [VFPC/airac-archiver](https://github.com/VFPC/airac-archiver) | Copies allowlisted flat files into `airac-data` and stages them for review |
| [VFPC/airac-data](https://github.com/VFPC/airac-data) | Long-term archive of prepared cycle files |
| [VFPC/vFPC-Hub](https://github.com/VFPC/vFPC-Hub) | Shared project hub, rules reference, and Butler coordination |

---

## Prerequisites

- Python 3.11 or later

Install Python dependencies:

```
pip install -r requirements.txt
```

---

## Configuration

All configuration lives in `config.yaml` at the project root. Create a `config.local.yaml` alongside it (gitignored) for your machine-specific path overrides.

### Minimum config.local.yaml

```yaml
workspace_base: "C:\\path\\to\\your\\vFPC files"
archive_repo:   "C:\\path\\to\\your\\airac-data"
```

- `workspace_base` — directory where per-cycle working folders are created. Each cycle gets a subfolder named `vFPC YYNN` (for example `vFPC 2603`). It must be the same folder as `VFPC_CYCLES_ROOT` (see `vFPC-Hub/Documentation/test_data_layout.md`); the Hub pre-flight checks this.
- `archive_repo` — your local clone of [VFPC/airac-data](https://github.com/VFPC/airac-data). `in.json` is copied from the newest archived cycle older than the one being fetched (so a skipped cycle does not matter), and `--skip-sct` copies the sector file from there.

### Full config reference

```yaml
workspace_base: ""          # required — override in config.local.yaml
archive_repo: ""            # required — override in config.local.yaml

sources:
  nats_srd:
    page_url:    "https://..."  # informational only — SRD zip URL is computed
    sheet_name:  "Routes"       # [RULE:SRD-EXCEL-STRUCTURE] NATS sheet name
    notes_sheet: "Notes"        # [RULE:SRD-EXCEL-STRUCTURE] NATS sheet name
  vatsim_sct:
    url:         ""             # reserved — not currently used
  eaip:
    page_url:    "https://..."  # NATS AIP index page URL
    files:
      - "EG-ENR-3.2-en-GB.html"
      - "EG-ENR-3.3-en-GB.html"
      - "EG-ENR-4.1-en-GB.html"
      - "EG-ENR-4.2-en-GB.html"
      - "EG-ENR-4.4-en-GB.html"
  irish_eaip:
    html_base_url: "https://..."  # AirNav Ireland AIRAC portal base
    page_url:    "https://..."  # AirNav Ireland IAIP package page
  french_eaip:
    base_url:    "https://..."  # SIA France eAIP DVD base
```

---

## Usage

Run the tool as a Python module from the project root.

### Fetch all source files for a cycle

```
python -m src fetch --cycle YYNN
```

Examples:

```
python -m src fetch --cycle 2603
python -m src fetch --cycle 2604
```

Omit `--cycle` to use the current active AIRAC cycle:

```
python -m src fetch
```

When VATSIM-UK has published no sector file release for the cycle, the sector
step fails and stops the run before the RAD workbook. Re-run with `--skip-sct`:
the newest archived `UK_YYYY_NN.sct` is copied into the cycle folder under its
own name and the remaining steps run. The parser labels its output with the
cycle folder's cycle, and the archiver records the file as carried forward.

```
python -m src fetch --cycle 2613 --skip-sct
```

Re-running `fetch` for a cycle is safe for curated files: it downloads the
sources again but keeps an `in.json`, `Routes.csv` or `Notes.csv` already in the
cycle folder, and says "skipped". Pass `--force` only to re-convert the SRD
workbook on purpose; it overwrites `Routes.csv` and `Notes.csv`, losing any
curation.

### Convert a workbook you already have

`convert` runs step 4's conversion on its own: it checks the workbook's
"What's New" date against the cycle and writes `Routes.csv` and `Notes.csv`.
Use it to re-create the untouched NATS export from an archived workbook (the
2612 archive has no untouched `Routes.csv`). It refuses to overwrite an
existing `Routes.csv` or `Notes.csv` unless you pass `--force`, so a curated
file is not lost by accident.

```
python -m src convert --cycle 2612 --workbook "<airac-data>\vFPC 2612\UK and Ireland SRD 26 November 2026_Excel and Notes.xlsx" --out-dir "<folder>"
```

For 2612 this gives 32,544 routes, byte-identical to the export the 2612
curation started from.

### What gets written to the working directory

| File | Source |
|------|--------|
| `in.json` | Copied from `<archive_repo>\vFPC <newest archived cycle>\in.json`; the source path is printed. Never overwrites an existing `in.json`; if no archived cycle has one, a warning names the file to copy by hand |
| `EG-ENR-3.2-en-GB.html` | NATS AIP offline HTML download |
| `EG-ENR-3.3-en-GB.html` | NATS AIP offline HTML download |
| `EG-ENR-4.1-en-GB.html` | NATS AIP offline HTML download |
| `EG-ENR-4.2-en-GB.html` | NATS AIP offline HTML download |
| `EG-ENR-4.4-en-GB.html` | NATS AIP offline HTML download |
| `UK_YYYY_NN.sct` | VATSIM-UK uk-controller-pack release; with `--skip-sct`, the newest archived sector file under its own name |
| `Routes.csv` | Converted from the NATS SRD Excel workbook; an existing one is kept unless `--force` |
| `Notes.csv` | Converted from the NATS SRD Excel workbook; an existing one is kept unless `--force` |
| `EI-ENR-4.4-en-IE.html` | AirNav Ireland eAIP cycle HTML fetch, when available |
| `FR-ENR-4.4-fr-FR.html` | SIA France eAIP cycle HTML fetch, when available |
| `EI_ENR_4_4_EN.pdf` | Irish IAIP package page link, or the cycle's eAIP `pdf/` folder, when available |
| `RAD_YYNN_vM_N.xlsx` | EUROCONTROL RAD workbook discovered from the RAD index page |

---

## Typical workflow

```
# 1. Fetch source files into the cycle working directory
python -m src fetch --cycle 2603

# 2. Run New-SRDParser manually against that working directory
#    (this writes out.<cycle>_rc<n>.json into the cycle folder; promote the accepted one to out.json)

# 3. If you want to archive the cycle, run airac-archiver
#    in the separate airac-archiver repo
```

### About the out.json names in airac-data

The fetcher does **not** create any `out.*.json` file. `airac-archiver` names
the archived file from the `cycle` field inside it: `out.2612.json` for a first
upload, `out.2612.1.json` for a different file uploaded after `2612` was live.
The rule is in vFPC-Hub `Documentation/out_json_release_runbook.md`, "Cycle
versioning". The `airac-data` README, "Which file went live", records which
file was uploaded in each cycle.

---

## How source files are located

### eAIP HTML

The NATS AIP page ([nats-uk.ead-it.com](https://nats-uk.ead-it.com/cms-nats/opencms/en/Publications/AIP/)) lists each AIRAC cycle under a heading `AIRAC NN/YYYY`. The fetcher finds the heading matching the target cycle, follows the "Offline HTML Download" link, and extracts the required ENR HTML files from the downloaded archive. After extraction, the `EM.effectiveDateStart` meta tag in each file is checked against the cycle effective date. [`RULE:EAIP-PAGE-STRUCTURE`]

### NATS SRD

The SRD zip URL is fully deterministic: `AIRAC-{NN}-{YYYY}.zip` under the NATS Digital Datasets base path. No page scraping. The Excel file is identified by extension (`.xlsx` / `.xls`). [`RULE:SRD-DOWNLOAD-URL`]

After download, the "What's New" sheet header is read and the embedded date is validated against the cycle effective date. This catches wrong-cycle downloads before any CSV is written. [`RULE:SRD-EXCEL-STRUCTURE`]

### VATSIM UK sector file

The GitHub releases API for `VATSIM-UK/uk-controller-pack` is queried. The most recently published release whose tag matches `{YYYY}_{NN}[a-z]*` is selected (latest patch letter wins). The release tag is the cycle freshness check. The extracted local file is written as `UK_YYYY_NN.sct`; inside the source archive the fetcher prefers an exact basename match under `UK/Data`, but accepts one unambiguous lagging main sector file under `UK/Data/Sector` if the current release tag contains it. [`RULE:SCT-RELEASE-TAG`] [`RULE:SCT-FILE-PATH`]

### Foreign ENR 4.4 support files

Irish and French ENR 4.4 HTML files are fetched only after the provider's publication page exposes the target AIRAC cycle. AirNav Ireland is discovered from its AIRAC portal; SIA France is discovered from its eAIP product listing before the ENR 4.4 HTML path is derived. This prevents rehearsal runs for a future AIRAC from accidentally pulling the current cycle's foreign data. These fetches are non-fatal because the foreign AIP pages can lag during cycle turnover. [`RULE:IRISH-EAIP-ENR44-HTML-URL`] [`RULE:FRENCH-EAIP-ENR44-HTML-URL`]

Since 2026 the AirNav portal index is a frameset stub with no links, and the IAIP package page no longer links the PDFs. When either gives no link, the fetcher builds the target cycle's own URLs: `https://www.airnav.ie/AIRAC/{effective}-AIRAC/html/eAIP/EI-ENR-4.4-en-IE.html` and `.../{effective}-AIRAC/pdf/EI_ENR_4_4_EN.pdf`. Both contain the target cycle's effective date, so they cannot return another cycle's data. AirNav only keeps the current cycle online: a fetch made before the effective date gets a 404 and the step is skipped, so re-fetch these on or after the effective date. A PDF download that is not a PDF is discarded. [`RULE:IRISH-EAIP-ENR44-URL`]

### EUROCONTROL RAD workbook

The EUROCONTROL RAD index page lists workbook links such as `assets/AIRAC-RAD_DATA/CURRENT_AIRAC/RAD_2606_v1_12.xlsx`. The fetcher scrapes the index, selects the highest version for the requested cycle, and downloads the workbook directly into the cycle working directory. This step is fatal because the RAD workbook is a required AIRAC source artifact for RAD rollover work. [`RULE:RAD-DOWNLOAD-URL`]

---

## Error messages

All errors print a human-readable message and exit with a non-zero code. Common messages:

| Message | Cause |
|---------|-------|
| `Could not find heading 'AIRAC NN/YYYY' on AIP page` | NATS changed the page structure, or the cycle is not yet published |
| `HTTP 404 fetching SRD zip` | The SRD for this cycle is not yet available, or the URL pattern changed |
| `No GitHub release found for cycle YYNN` | VATSIM-UK has not yet published a release for this cycle |
| `SRD workbook date mismatch` | The downloaded Excel file is for a different cycle |

---

## Development

### Running tests

```
python -m pytest
```

The rules database validation test (`test_rules_db.py`) skips gracefully if neither `vFPC-Hub` nor the legacy `vFPC-Rules-Database` repo is cloned as a sibling of this repo.

### Project structure

```
src/
  airac.py                  AIRAC cycle date arithmetic
  config.py                 Config loader (config.yaml + config.local.yaml merge)
  cli.py                    Click entry point (`fetch` command)
  __main__.py               `python -m src` entry point
  sources/
    eaip_html.py            NATS AIP HTML fetcher
    foreign_enr44_html.py   Irish/French ENR 4.4 HTML support-file fetcher
    irish_eaip_pdf.py       Irish ENR 4.4 PDF fetcher
    nats_srd.py             NATS SRD Excel fetcher
    nats_rad.py             EUROCONTROL RAD workbook fetcher
    vatsim_sct.py           VATSIM UK SCT fetcher
  processing/
    excel_to_csv.py         SRD Excel to CSV converter and validator
    zip_handler.py          Shared HTTP zip downloader
  workspace/
    directory_manager.py    Cycle directory creation; in.json and --skip-sct carry-forward from airac-data
tests/
  test_airac.py
  test_config.py
  test_directory_manager.py
  test_eaip_html.py
  test_nats_srd.py
  test_vatsim_sct.py
  test_excel_to_csv.py
  test_cli.py
  test_rules_db.py
config.yaml                 Default configuration (safe to commit)
config.local.yaml           Machine-specific overrides (gitignored)
requirements.txt            Python dependencies
```
