"""Manage per-AIRAC-cycle directory structure and carry files forward from the archive."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from src.airac import AiracCycle

_IN_JSON = "in.json"
_DIR_PREFIX = "vFPC "
_ARCHIVE_DIR_RE = re.compile(r"^vFPC (\d{4})$")
_SCT_GLOB = "UK_*.sct"


def cycle_dir(workspace_base: Path, cycle: AiracCycle) -> Path:
    """Return the path for *cycle*'s working directory.

    The directory is named ``vFPC {ident}`` (e.g. ``vFPC 2602``) to match
    the production naming convention. This function does not create it.
    """
    return workspace_base / f"{_DIR_PREFIX}{cycle.ident}"


def ensure_cycle_dir(workspace_base: Path, cycle: AiracCycle) -> Path:
    """Create *cycle*'s working directory if it doesn't already exist.

    Safe to call multiple times (idempotent). Returns the directory path.
    """
    path = cycle_dir(workspace_base, cycle)
    path.mkdir(parents=True, exist_ok=True)
    return path


def archived_cycle_dirs_before(archive_repo: Path, cycle: AiracCycle) -> list[Path]:
    """Return ``vFPC YYNN`` folders in *archive_repo* older than *cycle*, newest first.

    Skipped cycles simply have no folder, so this is the last archived cycle,
    not the calendar-previous one.
    """
    if not archive_repo.is_dir():
        return []
    found = [
        p for p in archive_repo.iterdir()
        if p.is_dir() and (m := _ARCHIVE_DIR_RE.match(p.name)) and m.group(1) < cycle.ident
    ]
    return sorted(found, key=lambda p: p.name, reverse=True)


def copy_in_json_forward(workspace_base: Path, archive_repo: Path, cycle: AiracCycle) -> Path | None:
    """Copy ``in.json`` from the newest archived cycle before *cycle* into *cycle*'s directory.

    The archive (``airac-data``) holds the ``in.json`` each released cycle was
    built from, so a stand-in starting from a fresh clone gets the same file.
    Returns the source path copied from, or ``None`` when the destination
    already has ``in.json`` (never overwritten) or no archived cycle has one.
    """
    dest = cycle_dir(workspace_base, cycle) / _IN_JSON
    if dest.exists():
        return None

    for folder in archived_cycle_dirs_before(archive_repo, cycle):
        src = folder / _IN_JSON
        if src.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            return src
    return None


def carry_forward_sct(workspace_base: Path, archive_repo: Path, cycle: AiracCycle) -> Path | None:
    """Copy the newest archived ``UK_*.sct`` into *cycle*'s directory, keeping its name.

    Used when VATSIM-UK has published no sector file for *cycle*. Returns the
    destination path, or ``None`` when the directory already has a sector file
    or no archived cycle has one.
    """
    dest_dir = cycle_dir(workspace_base, cycle)
    if dest_dir.is_dir() and any(dest_dir.glob(_SCT_GLOB)):
        return None

    for folder in archived_cycle_dirs_before(archive_repo, cycle):
        found = sorted(folder.glob(_SCT_GLOB))
        if found:
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / found[-1].name
            shutil.copy2(found[-1], dest)
            return dest
    return None
