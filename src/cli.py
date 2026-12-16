"""CLI entry point for the AIRAC Data Fetcher.

Usage
-----
Run via the module entry point::

    python -m src fetch [--cycle YYNN]

Commands
--------
fetch
    Download all source files for a cycle and convert the SRD Excel to CSV.
    Steps run in order:

    1. Create the cycle working directory under workspace_base.
    2. Copy in.json from the newest archived cycle in archive_repo (skipped if already present).
    3. Fetch eAIP ENR-2.1, ENR-2.2, ENR-3.2, ENR-3.3, ENR-4.1, ENR-4.2, ENR-4.4 HTML files from the NATS AIP page.
    4. Fetch the SRD Excel zip from NATS and extract the .xlsx file.
    5. Validate and convert the SRD Excel to Routes.csv and Notes.csv.
    6. Fetch the VATSIM UK sector file (.sct) from the uk-controller-pack release,
       or with --skip-sct copy the newest archived one forward under its own name.
    7. Fetch Irish and French ENR 4.4 HTML support files (non-fatal).
    8. Fetch EI_ENR_4_4_EN.pdf from the AirNav Ireland IAIP package page (non-fatal).
    9. Fetch the EUROCONTROL RAD Excel workbook from nm.eurocontrol.int.

convert
    Step 5 on its own: validate an SRD workbook already on disk and export
    Routes.csv and Notes.csv. Use it to re-create the untouched NATS export
    from an archived workbook.

After fetching, run the SRD Parser (it writes out.<cycle>_rc<n>.json candidates),
promote the accepted one to out.json, then use the
airac-archiver tool to package and stage the files: https://github.com/VFPC/airac-archiver
"""

from __future__ import annotations

import logging
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import click

from src.airac import AiracCycle, current_cycle, cycle_for_date
from src.config import ConfigError, load
from src.processing.excel_to_csv import ExcelValidationError, convert_srd_excel
from src.sources.eaip_html import EaipFetchError, fetch_eaip_html
from src.sources.foreign_enr44_html import (
    fetch_french_enr44_html,
    fetch_irish_enr44_html,
)
from src.sources.irish_eaip_pdf import fetch_irish_enr44
from src.sources.nats_rad import RadFetchError, fetch_rad
from src.sources.nats_srd import SrdFetchError, fetch_srd
from src.sources.vatsim_sct import SctFetchError, fetch_sct
from src.workspace.directory_manager import (
    carry_forward_sct,
    copy_in_json_forward,
    cycle_dir,
    ensure_cycle_dir,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_IDENT_RE = re.compile(r"^\d{4}$")


def _resolve_cycle(ident: str | None) -> AiracCycle:
    """Return the AiracCycle for *ident* (YYNN), or the current cycle if None."""
    if ident is None:
        return current_cycle()

    if not _IDENT_RE.match(ident):
        raise click.BadParameter(
            f"'{ident}' is not a valid cycle ident — expected 4 digits, e.g. '2603'.",
            param_hint="'--cycle'",
        )

    year = 2000 + int(ident[:2])
    number = int(ident[2:])

    if number < 1 or number > 13:
        raise click.BadParameter(
            f"Cycle number {number} is out of range (1–13).",
            param_hint="'--cycle'",
        )

    # Walk from cycle 1 of that year to the target cycle number
    c = cycle_for_date(date(year, 1, 1))
    if c.year < year:
        c = c.next
    target = cycle_for_date(c.effective_date + timedelta(days=(number - 1) * 28))

    if target.ident != ident:
        raise click.BadParameter(
            f"Could not resolve cycle ident '{ident}'. "
            "Check that the year and number are correct.",
            param_hint="'--cycle'",
        )
    return target


def _step(n: int, total: int, description: str) -> None:
    click.echo(f"  [{n}/{total}] {description}...", nl=False)


def _ok(detail: str = "") -> None:
    suffix = f"  ({detail})" if detail else ""
    click.echo(f" done{suffix}")


def _abort(message: str) -> None:
    click.echo(f"\nError: {message}", err=True)
    sys.exit(1)


_LOG_FORMAT = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s"
_LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"


def _setup_logging(log_dir: Path) -> Path:
    """Configure logging to a timestamped file in *log_dir*.

    Returns the log file path.  The ``src`` logger hierarchy is set to INFO;
    all messages flow to a single file handler.

    Any existing file handlers on the ``src`` logger are closed and removed
    first so that repeated calls (e.g. two ``fetch`` invocations in the same
    process) do not accumulate handlers or duplicate log lines.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"fetcher_log_{timestamp}.txt"

    src_logger = logging.getLogger("src")
    for existing in src_logger.handlers[:]:
        existing.close()
        src_logger.removeHandler(existing)

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATEFMT))

    src_logger.setLevel(logging.INFO)
    src_logger.addHandler(handler)

    return log_path


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group()
def cli() -> None:
    """AIRAC Data Fetcher — download and prepare files for the SRD and AIP parsers."""


# ---------------------------------------------------------------------------
# fetch command
# ---------------------------------------------------------------------------

@cli.command()
@click.option(
    "--cycle", "-c",
    default=None,
    metavar="YYNN",
    help="AIRAC cycle ident to fetch (e.g. 2603). Defaults to the current cycle.",
)
@click.option(
    "--skip-sct",
    is_flag=True,
    default=False,
    help="VATSIM-UK has no sector file release for this cycle: copy the newest "
    "archived UK_*.sct forward instead of downloading, so the later steps still run.",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Re-convert the SRD workbook even if Routes.csv or Notes.csv is already in "
    "the cycle folder. Without it a re-run keeps them, so curation is not lost.",
)
def fetch(cycle: str | None, skip_sct: bool, force: bool) -> None:
    """Download all source files for a cycle and convert the SRD Excel to CSV."""
    try:
        cfg = load()
    except ConfigError as exc:
        _abort(str(exc))

    try:
        target = _resolve_cycle(cycle)
    except click.BadParameter as exc:
        _abort(str(exc))

    work_dir = cycle_dir(cfg.workspace_base, target)

    click.echo(f"\nCycle:     {target}")
    click.echo(f"Directory: {work_dir}\n")

    total = 9

    # Step 1 — working directory
    _step(1, total, "Creating working directory")
    ensure_cycle_dir(cfg.workspace_base, target)
    _ok()

    # Set up file logging into the cycle directory
    log_path = _setup_logging(work_dir)
    cli_logger = logging.getLogger("src.cli")
    cli_logger.info("=== airac-data-fetcher run started ===")
    cli_logger.info("Cycle: %s", target)
    cli_logger.info("Directory: %s", work_dir)

    # Step 2 — in.json from the archive
    _step(2, total, "Copying in.json from the last archived cycle")
    in_json = work_dir / "in.json"
    if in_json.exists():
        click.echo(" skipped (already present)")
        cli_logger.info("in.json already present in %s; not replaced", work_dir)
    else:
        source = copy_in_json_forward(cfg.workspace_base, cfg.archive_repo, target)
        if source:
            _ok(f"from {source}")
            cli_logger.info("in.json copied from %s", source)
        else:
            click.echo(" NOT FOUND")
            click.secho(
                f"  WARNING: no archived cycle in {cfg.archive_repo} has in.json. "
                f"Copy the last released in.json to {in_json} before parsing.",
                fg="yellow",
                err=True,
            )
            cli_logger.warning("No archived in.json found in %s", cfg.archive_repo)

    # Step 3 — eAIP HTML
    _step(3, total, "Fetching eAIP HTML (ENR-2.1, ENR-2.2, ENR-3.2, ENR-3.3, ENR-4.1, ENR-4.2, ENR-4.4)")
    try:
        kwargs: dict = {}
        if cfg.sources.eaip.page_url:
            kwargs["index_url"] = cfg.sources.eaip.page_url
        eaip_files = fetch_eaip_html(target, work_dir, **kwargs)
        _ok(", ".join(eaip_files.keys()))
    except EaipFetchError as exc:
        _abort(str(exc))

    # Step 4 — SRD Excel download
    _step(4, total, "Fetching SRD Excel")
    try:
        srd_files = fetch_srd(target, work_dir)
        excel_path = next(iter(srd_files.values()))
        _ok(excel_path.name)
    except SrdFetchError as exc:
        _abort(str(exc))

    # Step 5 — Excel → CSV conversion
    _step(5, total, "Converting SRD Excel to CSV")
    existing = [name for name in ("Routes.csv", "Notes.csv") if (work_dir / name).exists()]
    if existing and not force:
        click.echo(f" skipped ({', '.join(existing)} already present; --force re-converts)")
        cli_logger.info("%s already present in %s; not replaced", ", ".join(existing), work_dir)
    else:
        try:
            csv_files = convert_srd_excel(excel_path, work_dir, target)
            _ok(", ".join(p.name for p in csv_files.values()))
        except ExcelValidationError as exc:
            _abort(str(exc))

    # Step 6 — VATSIM SCT, or the archived one carried forward
    if skip_sct:
        _step(6, total, "Carrying the last archived sector file forward (--skip-sct)")
        carried = carry_forward_sct(cfg.workspace_base, cfg.archive_repo, target)
        if carried:
            _ok(f"{carried.name}, keeping its name")
            cli_logger.info("Sector file carried forward: %s", carried)
        else:
            click.echo(" skipped (a sector file is already present, or none is archived)")
            cli_logger.warning("--skip-sct: no sector file carried forward into %s", work_dir)
    else:
        _step(6, total, "Fetching VATSIM UK sector file")
        try:
            sct_path = fetch_sct(target, work_dir)
            _ok(sct_path.name)
        except SctFetchError as exc:
            _abort(f"{exc}\nIf VATSIM-UK has no release for this cycle, re-run with --skip-sct.")

    # Step 7 — foreign ENR 4.4 HTML (non-fatal: warns and continues if unavailable)
    _step(7, total, "Fetching Irish/French ENR 4.4 HTML")
    kwargs_irish_html: dict = {}
    if cfg.sources.irish_eaip.html_base_url:
        kwargs_irish_html["base_url"] = cfg.sources.irish_eaip.html_base_url
    kwargs_french_html: dict = {}
    if cfg.sources.french_eaip.base_url:
        kwargs_french_html["base_url"] = cfg.sources.french_eaip.base_url

    irish_html = fetch_irish_enr44_html(target, work_dir, **kwargs_irish_html)
    french_html = fetch_french_enr44_html(target, work_dir, **kwargs_french_html)
    html_names = [p.name for p in (irish_html, french_html) if p]
    if html_names:
        _ok(", ".join(html_names))
        cli_logger.info("Foreign ENR 4.4 HTML files written: %s", ", ".join(html_names))
    else:
        click.echo(" skipped (unavailable - see log for details)")
        cli_logger.warning("Foreign ENR 4.4 HTML fetches skipped - check log for details")

    # Step 8 — Irish ENR 4.4 PDF (non-fatal: warns and continues if unavailable)
    _step(8, total, "Fetching Irish eAIP ENR 4.4 PDF (EI_ENR_4_4_EN.pdf)")
    kwargs_ie: dict = {}
    if cfg.sources.irish_eaip.page_url:
        kwargs_ie["page_url"] = cfg.sources.irish_eaip.page_url
    if cfg.sources.irish_eaip.html_base_url:
        kwargs_ie["cycle_base_url"] = cfg.sources.irish_eaip.html_base_url
    ie_path = fetch_irish_enr44(work_dir, cycle=target, **kwargs_ie)
    if ie_path:
        _ok(ie_path.name)
        cli_logger.info("EI_ENR_4_4_EN.pdf written to %s", ie_path)
    else:
        click.echo(" skipped (unavailable — see log for details)")
        cli_logger.warning("EI_ENR_4_4_EN.pdf fetch skipped — check log for details")

    # Step 9 — EUROCONTROL RAD workbook
    _step(9, total, "Fetching EUROCONTROL RAD workbook")
    try:
        rad_path = fetch_rad(target, work_dir)
        _ok(rad_path.name)
        cli_logger.info("RAD workbook written to %s", rad_path)
    except RadFetchError as exc:
        _abort(str(exc))

    cli_logger.info("=== All files ready — run complete ===")

    click.echo(f"\nAll files ready in: {work_dir}")
    click.echo(f"Log file: {log_path}")
    click.echo("Run the SRD Parser (CYCLE=<cycle>); archive with airac-archiver after promoting out.json.")
    click.echo("  https://github.com/VFPC/airac-archiver")


# ---------------------------------------------------------------------------
# convert command
# ---------------------------------------------------------------------------

@cli.command()
@click.option(
    "--cycle", "-c",
    required=True,
    metavar="YYNN",
    help="AIRAC cycle the workbook belongs to; its \"What's New\" date is checked against it.",
)
@click.option(
    "--workbook", "-w",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="The NATS SRD workbook (.xlsx), for example from an airac-data cycle folder.",
)
@click.option(
    "--out-dir", "-o",
    default=None,
    type=click.Path(file_okay=False, path_type=Path),
    help="Folder for Routes.csv and Notes.csv. Defaults to the workbook's folder.",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite an existing Routes.csv or Notes.csv in the output folder.",
)
def convert(cycle: str, workbook: Path, out_dir: Path | None, force: bool) -> None:
    """Convert an SRD workbook on disk to Routes.csv and Notes.csv (fetch step 5 alone)."""
    try:
        target = _resolve_cycle(cycle)
    except click.BadParameter as exc:
        _abort(str(exc))

    dest = out_dir or workbook.parent
    existing = [dest / name for name in ("Routes.csv", "Notes.csv") if (dest / name).exists()]
    if existing and not force:
        _abort(
            f"{', '.join(p.name for p in existing)} already in {dest}. A curated Routes.csv "
            "would be lost: choose another --out-dir, or pass --force to overwrite."
        )

    try:
        csv_files = convert_srd_excel(workbook, dest, target)
    except ExcelValidationError as exc:
        _abort(str(exc))

    for name, path in csv_files.items():
        with path.open(encoding="utf-8") as fh:
            rows = sum(1 for _ in fh) - 1
        click.echo(f"{name}.csv: {rows} rows  ({path})")


# ---------------------------------------------------------------------------
# Module entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cli()
