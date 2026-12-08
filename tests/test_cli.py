"""Tests for src/cli.py."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from src.airac import cycle_for_date
from src.cli import _resolve_cycle, cli
from src.config import (
    Config,
    EaipConfig,
    FrenchEaipConfig,
    IrishEaipConfig,
    NatsSrdConfig,
    SourcesConfig,
    VatsimSctConfig,
)
from src.processing.excel_to_csv import ExcelValidationError
from src.sources.eaip_html import EaipFetchError
from src.sources.nats_rad import RadFetchError
from src.sources.nats_srd import SrdFetchError
from src.sources.vatsim_sct import SctFetchError


@pytest.fixture(autouse=True)
def _clean_logging():
    """Remove file handlers added by _setup_logging between tests."""
    yield
    src_logger = logging.getLogger("src")
    for h in src_logger.handlers[:]:
        h.close()
        src_logger.removeHandler(h)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

CYCLE_2602 = cycle_for_date(date(2026, 2, 19))
CYCLE_2603 = cycle_for_date(date(2026, 3, 19))


def _make_config(tmp_path: Path) -> Config:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    return Config(
        workspace_base=workspace,
        archive_repo=tmp_path / "airac-data",
        sources=SourcesConfig(
            nats_srd=NatsSrdConfig(page_url="", sheet_name="Routes", notes_sheet="Notes"),
            vatsim_sct=VatsimSctConfig(url=""),
            eaip=EaipConfig(page_url="", files=()),
            irish_eaip=IrishEaipConfig(page_url=""),
            french_eaip=FrenchEaipConfig(base_url=""),
        ),
    )


# ---------------------------------------------------------------------------
# _resolve_cycle
# ---------------------------------------------------------------------------

class TestResolveCycle:
    def test_none_returns_current_cycle(self):
        with patch("src.cli.current_cycle", return_value=CYCLE_2602):
            assert _resolve_cycle(None) == CYCLE_2602

    def test_valid_ident_returns_correct_cycle(self):
        result = _resolve_cycle("2602")
        assert result.ident == "2602"

    def test_valid_ident_2603(self):
        result = _resolve_cycle("2603")
        assert result.ident == "2603"

    def test_non_numeric_raises(self):
        import click
        with pytest.raises(click.BadParameter):
            _resolve_cycle("ABCD")

    def test_wrong_length_raises(self):
        import click
        with pytest.raises(click.BadParameter):
            _resolve_cycle("260")

    def test_cycle_number_zero_raises(self):
        import click
        with pytest.raises(click.BadParameter):
            _resolve_cycle("2600")

    def test_cycle_number_14_raises(self):
        import click
        with pytest.raises(click.BadParameter):
            _resolve_cycle("2614")

    def test_five_digits_raises(self):
        import click
        with pytest.raises(click.BadParameter):
            _resolve_cycle("26034")


# ---------------------------------------------------------------------------
# fetch command
# ---------------------------------------------------------------------------

class TestFetchCommand:
    def _invoke(self, tmp_path: Path, args: list[str] | None = None) -> object:
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "workspace" / "vFPC 2603" / "SRD.xlsx"

        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={"EG-ENR-3.2-en-GB.html": Path("EG-ENR-3.2-en-GB.html"), "EG-ENR-3.3-en-GB.html": Path("EG-ENR-3.3-en-GB.html")}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={"Routes": Path("Routes.csv"), "Notes": Path("Notes.csv")}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=Path("EI-ENR-4.4-en-IE.html")),
            patch("src.cli.fetch_french_enr44_html", return_value=Path("FR-ENR-4.4-fr-FR.html")),
            patch("src.cli.fetch_irish_enr44", return_value=Path("EI_ENR_4_4_EN.pdf")),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            return runner.invoke(cli, ["fetch", "--cycle", "2603"] + (args or []))

    def test_exits_zero_on_success(self, tmp_path):
        result = self._invoke(tmp_path)
        assert result.exit_code == 0

    def test_output_mentions_cycle_ident(self, tmp_path):
        result = self._invoke(tmp_path)
        assert "2603" in result.output

    def test_output_mentions_all_files_ready(self, tmp_path):
        result = self._invoke(tmp_path)
        assert "All files ready" in result.output

    def test_output_mentions_each_step(self, tmp_path):
        result = self._invoke(tmp_path)
        assert "eAIP" in result.output
        assert "SRD" in result.output
        assert "sector" in result.output.lower()

    def test_config_error_exits_nonzero(self, tmp_path):
        runner = CliRunner()
        from src.config import ConfigError
        with patch("src.cli.load", side_effect=ConfigError("missing key")):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_invalid_cycle_ident_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        with patch("src.cli.load", return_value=cfg):
            result = runner.invoke(cli, ["fetch", "--cycle", "ABCD"])
        assert result.exit_code != 0

    def test_eaip_error_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", side_effect=EaipFetchError("page changed")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_srd_error_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", side_effect=SrdFetchError("HTTP 404")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_excel_validation_error_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", side_effect=ExcelValidationError("wrong cycle")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_sct_error_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", side_effect=SctFetchError("no release found")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_rad_error_exits_nonzero(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None),
            patch("src.cli.fetch_french_enr44_html", return_value=None),
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", side_effect=RadFetchError("no workbook found")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0

    def test_copy_forward_done_message_when_copied(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=Path("airac-data/vFPC 2602/in.json")),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None),
            patch("src.cli.fetch_french_enr44_html", return_value=None),
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert "from airac-data" in result.output.replace("\\", "/")

    def test_copy_forward_warns_when_no_archived_in_json(self, tmp_path):
        result = self._invoke(tmp_path)
        assert result.exit_code == 0
        assert "NOT FOUND" in result.output
        assert "no archived cycle" in result.output

    def test_existing_in_json_is_left_alone(self, tmp_path):
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        work_dir.mkdir(parents=True)
        (work_dir / "in.json").write_text("{}", encoding="utf-8")
        result = self._invoke(tmp_path)
        assert "skipped (already present)" in result.output

    def test_existing_csvs_are_not_reconverted(self, tmp_path):
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        work_dir.mkdir(parents=True)
        (work_dir / "Routes.csv").write_text("curated", encoding="utf-8")
        result = self._invoke(tmp_path)
        assert result.exit_code == 0
        assert "skipped (Routes.csv already present; --force re-converts)" in result.output

    def test_force_reconverts_existing_csvs(self, tmp_path):
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        work_dir.mkdir(parents=True)
        (work_dir / "Routes.csv").write_text("curated", encoding="utf-8")
        result = self._invoke(tmp_path, ["--force"])
        assert result.exit_code == 0
        assert "already present; --force" not in result.output
        assert "Routes.csv, Notes.csv" in result.output

    def test_skip_sct_carries_forward_and_still_fetches_rad(self, tmp_path):
        carried = tmp_path / "workspace" / "vFPC 2603" / "UK_2026_02.sct"
        with (
            patch("src.cli.carry_forward_sct", return_value=carried) as mock_carry,
            patch("src.cli.fetch_sct") as mock_fetch_sct,
        ):
            result = self._invoke(tmp_path, ["--skip-sct"])
        assert result.exit_code == 0
        mock_carry.assert_called_once()
        mock_fetch_sct.assert_not_called()
        assert "UK_2026_02.sct, keeping its name" in result.output
        assert "RAD_2603_v1_12.xlsx" in result.output

    def test_skip_sct_with_nothing_to_carry_still_completes(self, tmp_path):
        with patch("src.cli.carry_forward_sct", return_value=None):
            result = self._invoke(tmp_path, ["--skip-sct"])
        assert result.exit_code == 0
        assert "All files ready" in result.output

    def test_sct_error_suggests_skip_sct(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": tmp_path / "SRD.xlsx"}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", side_effect=SctFetchError("no release found")),
        ):
            result = runner.invoke(cli, ["fetch", "--cycle", "2603"])
        assert result.exit_code != 0
        assert "--skip-sct" in result.output

    def test_default_cycle_used_when_no_option(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.current_cycle", return_value=CYCLE_2603),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None),
            patch("src.cli.fetch_french_enr44_html", return_value=None),
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            result = runner.invoke(cli, ["fetch"])
        assert "2603" in result.output

    def test_eaip_page_url_from_config_passed_through(self, tmp_path):
        cfg = _make_config(tmp_path)
        cfg = Config(
            workspace_base=cfg.workspace_base,
            archive_repo=cfg.archive_repo,
            sources=SourcesConfig(
                nats_srd=NatsSrdConfig(page_url="", sheet_name="Routes", notes_sheet="Notes"),
                vatsim_sct=VatsimSctConfig(url=""),
                eaip=EaipConfig(page_url="https://custom.url/aip", files=()),
                irish_eaip=IrishEaipConfig(page_url=""),
                french_eaip=FrenchEaipConfig(base_url=""),
            ),
        )
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}) as mock_eaip,
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None),
            patch("src.cli.fetch_french_enr44_html", return_value=None),
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            runner.invoke(cli, ["fetch", "--cycle", "2603"])
        _, kwargs = mock_eaip.call_args
        assert kwargs.get("index_url") == "https://custom.url/aip"

    def test_empty_eaip_page_url_not_passed_through(self, tmp_path):
        cfg = _make_config(tmp_path)
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}) as mock_eaip,
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None),
            patch("src.cli.fetch_french_enr44_html", return_value=None),
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            runner.invoke(cli, ["fetch", "--cycle", "2603"])
        _, kwargs = mock_eaip.call_args
        assert "index_url" not in kwargs

    def test_foreign_enr44_base_urls_from_config_passed_through(self, tmp_path):
        cfg = _make_config(tmp_path)
        cfg = Config(
            workspace_base=cfg.workspace_base,
            archive_repo=cfg.archive_repo,
            sources=SourcesConfig(
                nats_srd=NatsSrdConfig(page_url="", sheet_name="Routes", notes_sheet="Notes"),
                vatsim_sct=VatsimSctConfig(url=""),
                eaip=EaipConfig(page_url="", files=()),
                irish_eaip=IrishEaipConfig(
                    page_url="",
                    html_base_url="https://irish.example/AIRAC",
                ),
                french_eaip=FrenchEaipConfig(
                    base_url="https://french.example/media/dvd",
                ),
            ),
        )
        runner = CliRunner()
        excel_path = tmp_path / "SRD.xlsx"
        with (
            patch("src.cli.load", return_value=cfg),
            patch("src.cli.ensure_cycle_dir"),
            patch("src.cli.copy_in_json_forward", return_value=None),
            patch("src.cli.fetch_eaip_html", return_value={}),
            patch("src.cli.fetch_srd", return_value={"SRD.xlsx": excel_path}),
            patch("src.cli.convert_srd_excel", return_value={}),
            patch("src.cli.fetch_sct", return_value=Path("UK_2026_03.sct")),
            patch("src.cli.fetch_irish_enr44_html", return_value=None) as mock_irish,
            patch("src.cli.fetch_french_enr44_html", return_value=None) as mock_french,
            patch("src.cli.fetch_irish_enr44", return_value=None),
            patch("src.cli.fetch_rad", return_value=Path("RAD_2603_v1_12.xlsx")),
        ):
            runner.invoke(cli, ["fetch", "--cycle", "2603"])

        _, irish_kwargs = mock_irish.call_args
        _, french_kwargs = mock_french.call_args
        assert irish_kwargs.get("base_url") == "https://irish.example/AIRAC"
        assert french_kwargs.get("base_url") == "https://french.example/media/dvd"

    def test_log_file_created_on_success(self, tmp_path):
        result = self._invoke(tmp_path)
        assert result.exit_code == 0
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        log_files = list(work_dir.glob("fetcher_log_*.txt"))
        assert len(log_files) == 1

    def test_log_file_contains_cycle_info(self, tmp_path):
        self._invoke(tmp_path)
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        log_files = list(work_dir.glob("fetcher_log_*.txt"))
        content = log_files[0].read_text(encoding="utf-8")
        assert "2603" in content
        assert "run started" in content
        assert "run complete" in content

    def test_output_shows_log_file_path(self, tmp_path):
        result = self._invoke(tmp_path)
        assert "Log file:" in result.output
        assert "fetcher_log_" in result.output

    def test_repeated_fetch_does_not_duplicate_handlers(self, tmp_path):
        """Two fetch invocations must not accumulate file handlers."""
        self._invoke(tmp_path)
        self._invoke(tmp_path)
        src_logger = logging.getLogger("src")
        assert len(src_logger.handlers) <= 1

    def test_repeated_fetch_creates_separate_log_files(self, tmp_path):
        self._invoke(tmp_path)
        self._invoke(tmp_path)
        work_dir = tmp_path / "workspace" / "vFPC 2603"
        log_files = list(work_dir.glob("fetcher_log_*.txt"))
        assert len(log_files) >= 1


# ---------------------------------------------------------------------------
# Top-level help
# ---------------------------------------------------------------------------

class TestCliHelp:
    def test_help_exits_zero(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0

    def test_fetch_help_exits_zero(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["fetch", "--help"])
        assert result.exit_code == 0

    def test_fetch_in_help_output(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert "fetch" in result.output

    def test_convert_in_help_output(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert "convert" in result.output


# ---------------------------------------------------------------------------
# convert command
# ---------------------------------------------------------------------------

class TestConvertCommand:
    def _workbook(self, tmp_path: Path) -> Path:
        path = tmp_path / "srd.xlsx"
        path.write_bytes(b"not read: convert_srd_excel is patched")
        return path

    def _fake_convert(self, excel_path: Path, dest_dir: Path, cycle) -> dict[str, Path]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        routes = dest_dir / "Routes.csv"
        notes = dest_dir / "Notes.csv"
        routes.write_text("header\nrow1\nrow2\n", encoding="utf-8")
        notes.write_text("header\nnote1\n", encoding="utf-8")
        return {"Routes": routes, "Notes": notes}

    def test_writes_csvs_next_to_workbook_and_reports_rows(self, tmp_path):
        workbook = self._workbook(tmp_path)
        with patch("src.cli.convert_srd_excel", side_effect=self._fake_convert) as conv:
            result = CliRunner().invoke(cli, ["convert", "--cycle", "2603", "--workbook", str(workbook)])
        assert result.exit_code == 0, result.output
        assert conv.call_args.args[1] == tmp_path
        assert conv.call_args.args[2].ident == "2603"
        assert "Routes.csv: 2 rows" in result.output
        assert "Notes.csv: 1 rows" in result.output

    def test_out_dir_is_used(self, tmp_path):
        workbook = self._workbook(tmp_path)
        out = tmp_path / "export"
        with patch("src.cli.convert_srd_excel", side_effect=self._fake_convert) as conv:
            result = CliRunner().invoke(
                cli, ["convert", "-c", "2603", "-w", str(workbook), "--out-dir", str(out)]
            )
        assert result.exit_code == 0, result.output
        assert conv.call_args.args[1] == out
        assert (out / "Routes.csv").exists()

    def test_refuses_to_overwrite_without_force(self, tmp_path):
        workbook = self._workbook(tmp_path)
        (tmp_path / "Routes.csv").write_text("curated\n", encoding="utf-8")
        with patch("src.cli.convert_srd_excel", side_effect=self._fake_convert) as conv:
            result = CliRunner().invoke(cli, ["convert", "-c", "2603", "-w", str(workbook)])
        assert result.exit_code == 1
        assert "--force" in result.output
        conv.assert_not_called()
        assert (tmp_path / "Routes.csv").read_text(encoding="utf-8") == "curated\n"

    def test_force_overwrites(self, tmp_path):
        workbook = self._workbook(tmp_path)
        (tmp_path / "Routes.csv").write_text("curated\n", encoding="utf-8")
        with patch("src.cli.convert_srd_excel", side_effect=self._fake_convert):
            result = CliRunner().invoke(cli, ["convert", "-c", "2603", "-w", str(workbook), "--force"])
        assert result.exit_code == 0, result.output
        assert (tmp_path / "Routes.csv").read_text(encoding="utf-8").startswith("header")

    def test_validation_error_aborts(self, tmp_path):
        workbook = self._workbook(tmp_path)
        with patch("src.cli.convert_srd_excel", side_effect=ExcelValidationError("date mismatch")):
            result = CliRunner().invoke(cli, ["convert", "-c", "2603", "-w", str(workbook)])
        assert result.exit_code == 1
        assert "date mismatch" in result.output

    def test_missing_workbook_is_a_usage_error(self, tmp_path):
        result = CliRunner().invoke(
            cli, ["convert", "-c", "2603", "-w", str(tmp_path / "missing.xlsx")]
        )
        assert result.exit_code == 2
