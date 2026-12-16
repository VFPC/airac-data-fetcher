# AIRAC Data Fetcher — Next Session Prompt

_Last updated: 2026-12-16_

---

## Read First — Every Session

This repo is part of the vFPC ecosystem. Start every session at the hub:
`vFPC-Hub/Documentation/butler/next_session_prompt.md`

The ecosystem map is at `vFPC-Hub/Documentation/ecosystem.md`.

---

## Current State

**Branch:** `main` — no open work; VFP-455 and VFP-456 closed 2026-12-16
(Irish ENR 4.4 now fetched from the cycle URL when discovery fails; only the
current cycle is online, so a future-cycle fetch skips it)
**Tests:** 324 passing, 0 skipped
**Config:** `workspace_base` (must equal `VFPC_CYCLES_ROOT`) and `archive_repo` (required)
**Status:** Production-ready and in active use

---

## What This Tool Does

Downloads and prepares all input files for each AIRAC cycle:

1. Creates the cycle working directory (`vFPC YYNN/`)
2. Copies `in.json` from the newest archived cycle in `archive_repo` (`--skip-sct` also carries the archived `.sct`)
3. Fetches eAIP ENR-3.2, ENR-3.3, ENR-4.1, ENR-4.2, and all AD 2.2 HTML (NATS AIP page)
4. Fetches and extracts the NATS SRD Excel file
5. Converts SRD Excel → `Routes.csv` + `Notes.csv`
6. Fetches the VATSIM UK sector file from uk-controller-pack releases
7. Writes a `fetcher_log_{timestamp}.txt` into the cycle directory

Run: `python -m src fetch --cycle YYNN`

Archiving is handled by the separate **airac-archiver** tool:
https://github.com/VFPC/airac-archiver

---

## Key Implementation Notes

- **Atomic extraction:** `_extract_all()` stages all files (ENR required + AD 2.2 optional)
  into one shared temp dir, then commits in a single loop. On failure, committed files are
  rolled back and any freshly-created `ad2/` directory is removed. `dest_dir` is always
  left in its original state on failure.
- **AD 2.2 extraction:** all `EG-AD-2.XXXX-en-GB.html` files land in `dest_dir/ad2/`.
  Missing AD 2.2 files log a warning but do not raise. ENR 4.1/4.2 are required.
- **Logging:** `_setup_logging(work_dir)` in cli.py attaches a `FileHandler` to the
  `src` logger hierarchy. Clears existing handlers on repeated calls.
- **Rules DB:** `test_rules_db.py` finds `vFPC-Hub/Documentation/rules_reference.md`
  via sibling repo path. Set `VFPC_RULES_DB` env var to override.
- **config.local.yaml:** always required on each machine — set `workspace_base` at minimum.

---

## Rules

- `RULE:AIRAC-CYCLE-DAYS` — 28-day cycle (`src/airac.py`)
- `RULE:EAIP-PAGE-STRUCTURE` — NATS AIP heading/link format (`src/sources/eaip_html.py`)
- `RULE:SRD-DOWNLOAD-URL` — deterministic SRD zip URL (`src/sources/nats_srd.py`)
- `RULE:SRD-EXCEL-STRUCTURE` — sheet names, "What's New" header format (`src/processing/excel_to_csv.py`, `config.yaml`)
- `RULE:SCT-RELEASE-TAG` — GitHub release tag pattern (`src/sources/vatsim_sct.py`)
- `RULE:SCT-FILE-PATH` — SCT file location inside source zip is `UK/Data/Sector/UK_YYYY_MM.sct`
  (capital `Data`, nested `Sector/` folder) — matched case-insensitively since NATS has
  changed the casing/nesting before without notice (`src/sources/vatsim_sct.py`, fixed
  2026-10-01, PR #28 / fly-fix #29)

All 6 rules registered in `vFPC-Hub/Documentation/rules_reference.md` and verified
by `tests/test_rules_db.py`.

---

## If NATS Changes a URL or Structure

- **eAIP URL changes:** update `sources.eaip.page_url` in `config.yaml` and `_AIP_INDEX_URL` in `eaip_html.py`
- **SRD URL pattern changes:** update `_SRD_BASE` / `_srd_zip_url()` in `nats_srd.py` and the `RULE:SRD-DOWNLOAD-URL` comment
- **eAIP heading or link text changes:** update `_HEADING_PREFIX` / `_LINK_TEXT` in `eaip_html.py` and the `RULE:EAIP-PAGE-STRUCTURE` comment
- **SRD sheet names change:** update `config.yaml` and `_WHATS_NEW_SHEET` / `_ROUTES_SHEET` / `_NOTES_SHEET` in `excel_to_csv.py`

All changes require updating the corresponding `[RULE:...]` tag source and re-running
the rules DB tests.
