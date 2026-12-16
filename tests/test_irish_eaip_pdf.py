"""Unit tests for src/sources/irish_eaip_pdf.py.

All tests are offline: HTTP is replaced via unittest.mock.patch.
All filesystem writes go through pytest's tmp_path fixture.
"""

from __future__ import annotations

import urllib.error
from datetime import date
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from src.airac import cycle_for_date
from src.sources.irish_eaip_pdf import (
    IrishEaipFetchError,
    PDF_FILENAME,
    _BASE_URL,
    _IAIP_PACKAGE_URL,
    _cycle_pdf_url,
    _find_enr44_url,
    _fetch_page,
    fetch_irish_enr44,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

FAKE_GUID = "e3c9008c-779a-425f-84c4-a88425528047"
FAKE_PDF_URL = f"{_BASE_URL}/getattachment/{FAKE_GUID}/EI_ENR_4_4_EN.pdf?lang=en-IE"
FAKE_PDF_BYTES = b"%PDF-1.4 fake Irish ENR 4.4 content"


def _make_iaip_page(guid: str = FAKE_GUID) -> str:
    """Return minimal IAIP package HTML containing an ENR 4.4 link."""
    return (
        "<html><body>"
        f'<a href="/getattachment/{guid}/EI_ENR_4_4_EN.pdf?lang=en-IE">ENR 4.4</a>'
        "</body></html>"
    )


def _patch_fetch_page(html: str):
    """Patch _fetch_page to return *html*."""
    return patch("src.sources.irish_eaip_pdf._fetch_page", return_value=html)


def _patch_download_pdf(content: bytes = FAKE_PDF_BYTES):
    """Patch _download_pdf to write *content* to the dest path."""
    def fake_download(url, dest, timeout=60):
        dest.write_bytes(content)
    return patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=fake_download)


# ---------------------------------------------------------------------------
# _find_enr44_url
# ---------------------------------------------------------------------------

class TestFindEnr44Url:
    def test_finds_link_in_realistic_html(self):
        html = _make_iaip_page(FAKE_GUID)
        url, guid = _find_enr44_url(html)
        assert guid == FAKE_GUID
        assert f"getattachment/{FAKE_GUID}/EI_ENR_4_4_EN.pdf" in url

    def test_url_is_absolute(self):
        html = _make_iaip_page(FAKE_GUID)
        url, _ = _find_enr44_url(html)
        assert url.startswith("https://")

    def test_custom_base_url(self):
        html = _make_iaip_page(FAKE_GUID)
        url, _ = _find_enr44_url(html, base_url="https://example.com")
        assert url.startswith("https://example.com")

    def test_different_guid_extracted(self):
        other_guid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        html = _make_iaip_page(other_guid)
        _, guid = _find_enr44_url(html)
        assert guid == other_guid

    def test_link_not_found_raises(self):
        html = "<html><body><p>No ENR 4.4 here</p></body></html>"
        with pytest.raises(IrishEaipFetchError, match="Could not find"):
            _find_enr44_url(html)

    def test_similar_enr_links_not_confused(self):
        """ENR 4.1, 4.3, 4.5 must not match the ENR 4.4 regex."""
        html = (
            "<html><body>"
            f'<a href="/getattachment/aaa/EI_ENR_4_1_EN.pdf">ENR 4.1</a>'
            f'<a href="/getattachment/bbb/EI_ENR_4_3_EN.pdf">ENR 4.3</a>'
            f'<a href="/getattachment/ccc/EI_ENR_4_5_EN.pdf">ENR 4.5</a>'
            "</body></html>"
        )
        with pytest.raises(IrishEaipFetchError):
            _find_enr44_url(html)

    def test_first_match_used_when_multiple(self):
        """If the page somehow contains two ENR 4.4 links, the first is used."""
        html = (
            "<html><body>"
            f'<a href="/getattachment/first-guid-aaa/EI_ENR_4_4_EN.pdf">ENR 4.4</a>'
            f'<a href="/getattachment/second-guid-bbb/EI_ENR_4_4_EN.pdf">ENR 4.4 (2)</a>'
            "</body></html>"
        )
        _, guid = _find_enr44_url(html)
        assert guid == "first-guid-aaa"


# ---------------------------------------------------------------------------
# fetch_irish_enr44 — success paths
# ---------------------------------------------------------------------------

class TestFetchIrishEnr44Success:
    def test_returns_path_on_success(self, tmp_path):
        html = _make_iaip_page()
        with _patch_fetch_page(html), _patch_download_pdf():
            result = fetch_irish_enr44(tmp_path)
        assert result is not None
        assert result.name == PDF_FILENAME

    def test_file_written_to_dest_dir(self, tmp_path):
        html = _make_iaip_page()
        with _patch_fetch_page(html), _patch_download_pdf():
            result = fetch_irish_enr44(tmp_path)
        assert result is not None
        assert result.parent == tmp_path
        assert result.exists()

    def test_dest_dir_created_if_missing(self, tmp_path):
        target = tmp_path / "new" / "subdir"
        assert not target.exists()
        html = _make_iaip_page()
        with _patch_fetch_page(html), _patch_download_pdf():
            fetch_irish_enr44(target)
        assert target.is_dir()

    def test_custom_page_url_passed_through(self, tmp_path):
        """page_url kwarg should be forwarded to _fetch_page."""
        captured = []
        def fake_fetch(url, timeout=30):
            captured.append(url)
            return _make_iaip_page()
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=fake_fetch):
            with _patch_download_pdf():
                fetch_irish_enr44(tmp_path, page_url="https://custom.example.com/page")
        assert captured == ["https://custom.example.com/page"]

    def test_default_page_url_is_airnav(self, tmp_path):
        captured = []
        def fake_fetch(url, timeout=30):
            captured.append(url)
            return _make_iaip_page()
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=fake_fetch):
            with _patch_download_pdf():
                fetch_irish_enr44(tmp_path)
        assert captured[0] == _IAIP_PACKAGE_URL

    def test_pdf_url_uses_same_origin_as_page_url(self, tmp_path):
        """PDF must be downloaded from the same origin as the overridden page_url.

        Regression test for the gap identified in PR review: _find_enr44_url()
        was called without a base derived from page_url, so the PDF always
        downloaded from _BASE_URL (airnav.ie) even when page_url was overridden.
        """
        captured_pdf_urls = []
        def fake_download(url, dest, timeout=60):
            captured_pdf_urls.append(url)
            dest.write_bytes(b"pdf")
        html = _make_iaip_page(FAKE_GUID)
        with _patch_fetch_page(html):
            with patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=fake_download):
                fetch_irish_enr44(tmp_path, page_url="https://mirror.example.com/some/path")
        assert len(captured_pdf_urls) == 1
        assert captured_pdf_urls[0].startswith("https://mirror.example.com")


# ---------------------------------------------------------------------------
# fetch_irish_enr44 — non-fatal failure paths (returns None, no raise)
# ---------------------------------------------------------------------------

class TestFetchIrishEnr44NonFatal:
    def test_http_error_on_page_returns_none(self, tmp_path):
        err = urllib.error.HTTPError("url", 503, "Service Unavailable", {}, None)
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=err):
            result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_network_error_on_page_returns_none(self, tmp_path):
        err = urllib.error.URLError("connection refused")
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=err):
            result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_link_not_found_returns_none(self, tmp_path):
        with _patch_fetch_page("<html><p>no link</p></html>"):
            result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_http_error_on_pdf_download_returns_none(self, tmp_path):
        err = urllib.error.HTTPError("url", 404, "Not Found", {}, None)
        html = _make_iaip_page()
        with _patch_fetch_page(html):
            with patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=err):
                result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_network_error_on_pdf_download_returns_none(self, tmp_path):
        err = urllib.error.URLError("timeout")
        html = _make_iaip_page()
        with _patch_fetch_page(html):
            with patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=err):
                result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_oserror_on_pdf_write_returns_none(self, tmp_path):
        html = _make_iaip_page()
        with _patch_fetch_page(html):
            with patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=OSError("disk full")):
                result = fetch_irish_enr44(tmp_path)
        assert result is None

    def test_no_partial_file_left_on_page_failure(self, tmp_path):
        err = urllib.error.URLError("offline")
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=err):
            fetch_irish_enr44(tmp_path)
        assert not (tmp_path / PDF_FILENAME).exists()

    def test_non_pdf_response_is_discarded(self, tmp_path):
        html = _make_iaip_page()
        with _patch_fetch_page(html), _patch_download_pdf(b"<html>error page</html>"):
            result = fetch_irish_enr44(tmp_path)
        assert result is None
        assert not (tmp_path / PDF_FILENAME).exists()


# ---------------------------------------------------------------------------
# fetch_irish_enr44 — cycle-folder fallback
# ---------------------------------------------------------------------------

CYCLE_2612 = cycle_for_date(date(2026, 11, 26))
CYCLE_2612_PDF_URL = "https://www.airnav.ie/AIRAC/2026-11-26-AIRAC/pdf/EI_ENR_4_4_EN.pdf"


def _capture_download(captured: list, content: bytes = FAKE_PDF_BYTES):
    def fake_download(url, dest, timeout=60):
        captured.append(url)
        dest.write_bytes(content)
    return patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=fake_download)


class TestFetchIrishEnr44CycleFallback:
    def test_cycle_pdf_url(self):
        assert _cycle_pdf_url(CYCLE_2612) == CYCLE_2612_PDF_URL

    def test_no_link_uses_cycle_url(self, tmp_path):
        captured = []
        with _patch_fetch_page("<html><p>no link</p></html>"), _capture_download(captured):
            result = fetch_irish_enr44(tmp_path, cycle=CYCLE_2612)
        assert result == tmp_path / PDF_FILENAME
        assert captured == [CYCLE_2612_PDF_URL]

    def test_page_error_uses_cycle_url(self, tmp_path):
        captured = []
        err = urllib.error.HTTPError("url", 503, "Service Unavailable", {}, None)
        with patch("src.sources.irish_eaip_pdf._fetch_page", side_effect=err), _capture_download(captured):
            result = fetch_irish_enr44(tmp_path, cycle=CYCLE_2612)
        assert result is not None
        assert captured == [CYCLE_2612_PDF_URL]

    def test_package_link_preferred_over_cycle_url(self, tmp_path):
        captured = []
        with _patch_fetch_page(_make_iaip_page()), _capture_download(captured):
            fetch_irish_enr44(tmp_path, cycle=CYCLE_2612)
        assert captured == [FAKE_PDF_URL]

    def test_cycle_base_url_override(self, tmp_path):
        captured = []
        with _patch_fetch_page("<html></html>"), _capture_download(captured):
            fetch_irish_enr44(tmp_path, cycle=CYCLE_2612, cycle_base_url="https://mirror.example/AIRAC/")
        assert captured == ["https://mirror.example/AIRAC/2026-11-26-AIRAC/pdf/EI_ENR_4_4_EN.pdf"]

    def test_future_cycle_404_returns_none(self, tmp_path):
        err = urllib.error.HTTPError("url", 404, "Not Found", {}, None)
        with _patch_fetch_page("<html></html>"), patch("src.sources.irish_eaip_pdf._download_pdf", side_effect=err):
            result = fetch_irish_enr44(tmp_path, cycle=CYCLE_2612)
        assert result is None
        assert not (tmp_path / PDF_FILENAME).exists()

    def test_cycle_url_non_pdf_is_discarded(self, tmp_path):
        with _patch_fetch_page("<html></html>"), _capture_download([], b"<html>not found</html>"):
            result = fetch_irish_enr44(tmp_path, cycle=CYCLE_2612)
        assert result is None
        assert not (tmp_path / PDF_FILENAME).exists()
