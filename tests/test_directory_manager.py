"""Tests for src/workspace/directory_manager.py."""

from datetime import date
from pathlib import Path

import pytest

from src.airac import cycle_for_date
from src.workspace.directory_manager import (
    archived_cycle_dirs_before,
    carry_forward_sct,
    copy_in_json_forward,
    cycle_dir,
    ensure_cycle_dir,
)

# Two consecutive real cycles used throughout.
CYCLE_2602 = cycle_for_date(date(2026, 2, 19))  # effective 2026-02-19
CYCLE_2601 = cycle_for_date(date(2026, 1, 22))  # effective 2026-01-22  (prev of 2602)


# ---------------------------------------------------------------------------
# cycle_dir
# ---------------------------------------------------------------------------

class TestCycleDir:
    def test_returns_path(self, tmp_path):
        assert isinstance(cycle_dir(tmp_path, CYCLE_2602), Path)

    def test_naming_convention(self, tmp_path):
        assert cycle_dir(tmp_path, CYCLE_2602).name == "vFPC 2602"

    def test_parent_is_workspace_base(self, tmp_path):
        assert cycle_dir(tmp_path, CYCLE_2602).parent == tmp_path

    def test_different_cycles_different_dirs(self, tmp_path):
        assert cycle_dir(tmp_path, CYCLE_2602) != cycle_dir(tmp_path, CYCLE_2601)

    def test_does_not_create_directory(self, tmp_path):
        path = cycle_dir(tmp_path, CYCLE_2602)
        assert not path.exists()


# ---------------------------------------------------------------------------
# ensure_cycle_dir
# ---------------------------------------------------------------------------

class TestEnsureCycleDir:
    def test_creates_directory(self, tmp_path):
        path = ensure_cycle_dir(tmp_path, CYCLE_2602)
        assert path.exists()
        assert path.is_dir()

    def test_returns_correct_path(self, tmp_path):
        path = ensure_cycle_dir(tmp_path, CYCLE_2602)
        assert path == cycle_dir(tmp_path, CYCLE_2602)

    def test_idempotent(self, tmp_path):
        ensure_cycle_dir(tmp_path, CYCLE_2602)
        ensure_cycle_dir(tmp_path, CYCLE_2602)  # second call must not raise
        assert cycle_dir(tmp_path, CYCLE_2602).is_dir()

    def test_creates_intermediate_directories(self, tmp_path):
        nested_base = tmp_path / "a" / "b"
        path = ensure_cycle_dir(nested_base, CYCLE_2602)
        assert path.is_dir()

    def test_does_not_disturb_existing_files(self, tmp_path):
        path = ensure_cycle_dir(tmp_path, CYCLE_2602)
        sentinel = path / "sentinel.txt"
        sentinel.write_text("keep me", encoding="utf-8")
        ensure_cycle_dir(tmp_path, CYCLE_2602)
        assert sentinel.read_text(encoding="utf-8") == "keep me"


# ---------------------------------------------------------------------------
# archive helpers
# ---------------------------------------------------------------------------

def _archive_cycle(archive: Path, ident: str, files: dict[str, str]) -> Path:
    """Create ``archive/vFPC <ident>`` holding *files* (name -> text)."""
    folder = archive / f"vFPC {ident}"
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


class TestArchivedCycleDirsBefore:
    def test_newest_first_and_only_older_cycles(self, tmp_path):
        archive = tmp_path / "airac-data"
        for ident in ("2512", "2601", "2602", "2603"):
            _archive_cycle(archive, ident, {})
        (archive / "scripts").mkdir()
        names = [p.name for p in archived_cycle_dirs_before(archive, CYCLE_2602)]
        assert names == ["vFPC 2601", "vFPC 2512"]

    def test_missing_archive_repo_gives_nothing(self, tmp_path):
        assert archived_cycle_dirs_before(tmp_path / "nope", CYCLE_2602) == []


# ---------------------------------------------------------------------------
# copy_in_json_forward
# ---------------------------------------------------------------------------

class TestCopyInJsonForward:
    def test_copies_from_the_newest_archived_cycle(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2512", {"in.json": '{"from": "2512"}'})
        src = _archive_cycle(archive, "2601", {"in.json": '{"from": "2601"}'}) / "in.json"
        result = copy_in_json_forward(tmp_path / "work", archive, CYCLE_2602)
        assert result == src
        dest = cycle_dir(tmp_path / "work", CYCLE_2602) / "in.json"
        assert dest.read_text(encoding="utf-8") == '{"from": "2601"}'

    def test_skipped_calendar_cycle_uses_last_archived(self, tmp_path):
        """No 2601 archive (skipped cycle): 2602 still gets 2512's in.json."""
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2512", {"in.json": '{"from": "2512"}'})
        assert copy_in_json_forward(tmp_path / "work", archive, CYCLE_2602) is not None
        dest = cycle_dir(tmp_path / "work", CYCLE_2602) / "in.json"
        assert "2512" in dest.read_text(encoding="utf-8")

    def test_ignores_the_working_folder_of_the_previous_cycle(self, tmp_path):
        work = tmp_path / "work"
        prev = cycle_dir(work, CYCLE_2601)
        prev.mkdir(parents=True)
        (prev / "in.json").write_text('{"from": "sandbox"}', encoding="utf-8")
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2601", {"in.json": '{"from": "archive"}'})
        copy_in_json_forward(work, archive, CYCLE_2602)
        assert "archive" in (cycle_dir(work, CYCLE_2602) / "in.json").read_text(encoding="utf-8")

    def test_does_not_overwrite_existing_in_json(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2601", {"in.json": '{"from": "archive"}'})
        existing = ensure_cycle_dir(tmp_path / "work", CYCLE_2602) / "in.json"
        existing.write_text('{"from": "current"}', encoding="utf-8")
        assert copy_in_json_forward(tmp_path / "work", archive, CYCLE_2602) is None
        assert existing.read_text(encoding="utf-8") == '{"from": "current"}'

    def test_returns_none_when_no_archive_has_in_json(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2601", {"Routes.csv": ""})
        assert copy_in_json_forward(tmp_path / "work", archive, CYCLE_2602) is None
        assert not (cycle_dir(tmp_path / "work", CYCLE_2602) / "in.json").exists()

    def test_never_copies_from_a_later_cycle(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2603", {"in.json": "{}"})
        assert copy_in_json_forward(tmp_path / "work", archive, CYCLE_2602) is None

    def test_year_boundary(self, tmp_path):
        """2401's last archived cycle is 2313."""
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2313", {"in.json": '{"year_boundary": true}'})
        cycle_2401 = cycle_for_date(date(2024, 1, 25))
        result = copy_in_json_forward(tmp_path / "work", archive, cycle_2401)
        assert result == archive / "vFPC 2313" / "in.json"


# ---------------------------------------------------------------------------
# carry_forward_sct
# ---------------------------------------------------------------------------

class TestCarryForwardSct:
    def test_copies_newest_archived_sct_keeping_its_name(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2512", {"UK_2025_13.sct": "old"})
        _archive_cycle(archive, "2601", {"UK_2026_01.sct": "jan"})
        result = carry_forward_sct(tmp_path / "work", archive, CYCLE_2602)
        assert result == cycle_dir(tmp_path / "work", CYCLE_2602) / "UK_2026_01.sct"
        assert result.read_text(encoding="utf-8") == "jan"

    def test_does_nothing_when_a_sector_file_is_present(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2601", {"UK_2026_01.sct": "jan"})
        work_dir = ensure_cycle_dir(tmp_path / "work", CYCLE_2602)
        (work_dir / "UK_2026_02.sct").write_text("feb", encoding="utf-8")
        assert carry_forward_sct(tmp_path / "work", archive, CYCLE_2602) is None
        assert not (work_dir / "UK_2026_01.sct").exists()

    def test_skips_archived_cycles_without_a_sector_file(self, tmp_path):
        archive = tmp_path / "airac-data"
        _archive_cycle(archive, "2512", {"UK_2025_13.sct": "dec"})
        _archive_cycle(archive, "2601", {"in.json": "{}"})
        result = carry_forward_sct(tmp_path / "work", archive, CYCLE_2602)
        assert result is not None and result.name == "UK_2025_13.sct"

    def test_returns_none_when_nothing_archived(self, tmp_path):
        assert carry_forward_sct(tmp_path / "work", tmp_path / "airac-data", CYCLE_2602) is None

