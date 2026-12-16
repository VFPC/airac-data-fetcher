# AIRAC Data Fetcher — Session Status Summary

_Last updated: 2026-12-16_

---

### Session 2026-12-16: Irish ENR 4.4 from the cycle URL (VFP-456, PR #36); VFP-455 verified

**Scope:** airac-data-fetcher, pre-2613 safety work (Hub VFP-473)

- Both Irish ENR 4.4 fetches (step 7 HTML, step 8 PDF) had been skipped every
  cycle since about 2611: AirNav's index is a frameset stub and the IAIP page
  links no PDFs. Discovery is still tried first; when it finds nothing, the
  fetcher builds the target cycle's URLs
  (`.../AIRAC/{effective}-AIRAC/html/eAIP/EI-ENR-4.4-en-IE.html` and
  `.../pdf/EI_ENR_4_4_EN.pdf`). AirNav keeps only the current cycle online,
  so a future-cycle fetch gets 404 and skips as before. A PDF is kept only if
  it starts with `%PDF-`. These files are FIR-boundary evidence only; no
  template step reads them.
- VFP-455 (future-cycle fetch aborts at the sector file) closed: a full
  `fetch --cycle 2613 --skip-sct` into a scratch folder ran every step.

**Validation:** 324 passed (10 new). Live 2612: HTML 64,930 bytes, PDF
93,068 bytes (168 points, 0 warnings in `parse_enr44_ie.py`); 2613: both 404,
skipped.

**Commit:** `d37b90a` (squash of #36).

### Session 2026-12-08: a fetch re-run keeps curated CSVs (PR #35)

**Scope:** airac-data-fetcher, from the Hub doc re-check (data-pipeline N1)

- Since one cycle folder, `fetch` writes into the folder the operator
  curates; a re-run (for example after a late VATSIM-UK release) re-converted
  the SRD workbook over the curated `Routes.csv` and `Notes.csv`. Now step 5
  is skipped when either exists ("already present; --force re-converts"), as
  for `in.json`; `--force` re-converts on purpose (Janet's choice).
- README: re-run behaviour, file table, `--skip-sct` example uses 2613 (the
  next cycle; 2701 is 2027-01-21).

**Validation:** 314 passed (two new tests).

**Commit:** `bc81d71` (squash of #35). README gaps still open: Hub Linear VFP-478.

### Session 2026-12-06: in.json from airac-data, --skip-sct (VFP-471)

**Scope:** airac-data-fetcher, part of the one-cycle-folder change (Hub VFP-471)

- `in.json` is copied from the newest archived cycle in `archive_repo`
  (`airac-data`), not the calendar-previous working folder; `archive_repo` is
  now a required config key. The source path is printed; a missing archive
  prints a warning. Fixes the three stand-in cases in audit data-pipeline F1.
- `--skip-sct`: when VATSIM-UK has no release, copy the newest archived
  `UK_*.sct` forward under its own name so the RAD step still runs.
- README/CLI text: the parser writes `out.<cycle>_rc<n>.json`; `out.json` is
  promoted in template Step 11.

**Validation:** 305 passed. Live `fetch --cycle 2612 --skip-sct` from a
worktree: in.json from `airac-data\vFPC 2611`, `UK_2026_11.sct` carried, RAD
workbook fetched. Also run as template Step 1 in the 2612 walk-through.

**Commits:** `b5ee7d9` (#31), `d0f2f09` (#32)

### Session 2026-10-01: fly-fix #29 — SCT zip casing/path mismatch (PR #28)

**Scope:** airac-data-fetcher only — discovered during the AIRAC 2610 fetch

**fly-fix #29 — SCT zip lookup used wrong casing/path (closed):**
- `vatsim_sct.py`'s `_TARGET_PATH` assumed `UK/data/UK_YYYY_MM.sct`. The real
  uk-controller-pack release layout (confirmed against the live 2026_10 zip)
  is `UK/Data/Sector/UK_2026_10.sct` — capital `Data`, nested under an extra
  `Sector/` folder. Pre-fix code raised `SctFetchError` against the real zip.
- Fix: case-insensitive matching for the `UK/Data/Sector/` path, plus an
  unambiguous-only fallback for a lagging basename directly under `UK/Data/`.
- This likely silently affected prior cycles too (manual workaround or lucky
  basename match) — flagged as a fly-fix rather than a plain bug since it was
  probably wrong for more than one cycle without being noticed.

**Validation:** 294 tests pass (up from 230)

**Commits pushed to main:**
- `5407b0c` — fix: handle UK/Data casing and Sector subfolder in SCT zip lookup (#28)

---

### Session 2026-03-28: Issue #12 — extract ENR 4.1, ENR 4.2, AD 2.2 from eAIP zip

**Scope:** airac-data-fetcher — issue #12 closed (PR #13 merged)

**Issue #12 — Fetch AD 2.2 aerodrome pages and ENR 4.1/4.2 navaid pages (closed):**
- `_TARGET_BASENAMES` expanded to include `EG-ENR-4.1-en-GB.html` and `EG-ENR-4.2-en-GB.html`
- New `_extract_ad2_pages()` helper matches all `EG-AD-2.XXXX-en-GB.html` files from the zip into `dest_dir/ad2/`
- New `_extract_all()` replaces two separate extraction passes with a single atomic operation:
  - One zip scan, one shared temp dir for all files (ENR required + AD 2.2 optional)
  - All files committed in one loop; if any move fails, already-committed files **and** the freshly-created `ad2/` directory are rolled back
  - Required ENR files still raise on absence; AD 2.2 absence is a warning only

**Two rounds of Ari review — all findings resolved:**
- Round 1 High: split-pass atomicity — ENR committed before AD2, mid-AD2 failure left partial state → fixed via `_extract_all()`
- Round 1 Medium: `ad2/` pre-created before confirming matches → fixed, `mkdir` only called after staged files confirmed non-empty
- Round 2 Medium: rollback removed files but left empty `ad2/` → fixed via `ad2_dir_created` flag + `rmdir()` on rollback

**Validation:** 43 tests pass (up from 222 → now 43 in `test_eaip_html.py`; total suite 230)

**Commits pushed to main:**
- `d28ae33` — feat: extract ENR 4.1, ENR 4.2, and AD 2.2 pages from eAIP zip (#12)
- `debeb09` — fix: restore whole-operation atomicity and tighten AD2 rollback (#12)
- `e176841` — fix: rollback ad2/ directory on move failure, add dir-rollback test (#12)
- `26c2ec2` — feat: extract ENR 4.1, ENR 4.2, and AD 2.2 pages; restore whole-operation atomicity (#12) (squash merge)

---

### Session 2026-03-23: Issues #2, #5, #6 + Ari review fixes + rules DB path fix

**Scope:** airac-data-fetcher only — all three open GitHub issues closed

**Issue #2 — Populate config.yaml source URLs (closed)**

Both `page_url` fields populated with the NATS URLs confirmed during the issue #1
live end-to-end test (2026-03-20). Comments clarified: eAIP `page_url` is the active
override path; SRD `page_url` is informational only (zip URL is computed from cycle ident).

**Issue #5 — Non-atomic extraction (closed)**

`_extract_targets` (eaip_html), `_extract_excel` (nats_srd), and `_extract_sct` (vatsim_sct)
all refactored: extract to temp dir → verify completeness → move to `dest_dir`. Three new
tests per module: no partial files on missing target, temp dir cleaned up on success,
temp dir cleaned up on failure.

After Ari's review: added rollback loop — if any `shutil.move` fails during the commit
phase, already-moved files are deleted from `dest_dir` before re-raising. Docstrings
updated to accurately describe the guarantee. Two new rollback tests added.

**Issue #6 — Run logging (closed)**

Python `logging` added to eaip_html, nats_srd, vatsim_sct, and excel_to_csv. Each module
uses `logging.getLogger(__name__)`. CLI `fetch` command calls `_setup_logging(work_dir)`
after creating the cycle directory; writes `fetcher_log_{timestamp}.txt` alongside
the data files. CLI output shows the log file path.

After Ari's review: `_setup_logging` now clears existing file handlers before adding
the new one — no handler accumulation or duplicate log lines on repeated calls.
Three new CLI tests: log file created, log contains cycle info + run markers,
output shows log path. Two more: no handler duplication, separate log per run.

**Fly-fix — rules_db path (no issue; fixed inline)**

`test_rules_db.py` was always skipping because it searched for a sibling repo named
`vFPC-Rules-Database`, which no longer exists — the rules database was consolidated into
`vFPC-Hub`. Fixed to check `vFPC-Hub` first, with `vFPC-Rules-Database` as a fallback.
Both rules DB tests now pass (were previously silently skipped on every run).

**README fixes**

- Removed stale "leave blank" guidance for `page_url` fields (values are now populated)
- Fixed NATS AIP URL in "How source files are located" (`Publication` → `Publications`)

**Validation:** 222 passed, 0 skipped (was 216 passed, 2 skipped before rules DB fix)

**Commits pushed:**
- `a0d4b5f` — fix: populate config.yaml with confirmed live source URLs (closes #2)
- `81a3fde` — fix: atomic extraction prevents partial files on interruption (closes #5)
- `f033b7b` — fix: address Ari review findings (rollback, handler dedup, README, rules DB path)

---

### Sessions 2026-03-10 – 2026-03-20: Initial implementation (archived summary)

Full session-by-session history is in the git log. Key milestones:

- **Sessions 1–9 (2026-03-10–11):** Repo created; all modules implemented (airac, config,
  directory_manager, eaip_html, nats_srd, vatsim_sct, excel_to_csv, cli); archiver
  extracted to separate `airac-archiver` repo; 265 tests passing
- **2026-03-20:** Issue #1 live end-to-end test passed; NATS URL fix (`/Publication/` →
  `/Publications/`) and Unicode apostrophe normalisation merged (PR #7); `first-try`
  branch merged to `main`; issues #1 and #3 closed
