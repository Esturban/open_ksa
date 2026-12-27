"""The platform sends an internal download address with no file name (seen live 2026-12-27)."""
from unittest.mock import MagicMock

import pytest

from open_ksa import download_helpers, downloader
from open_ksa import get_dataset_resource as _func  # noqa: F401  (package exports the function)
import sys

resource_module = sys.modules["open_ksa.get_dataset_resource"]

INTERNAL = "http://10.20.195.44:30088/data/api/v1/datasets/ds-1/resources/{}/download"


def _live_resource(resource_id, name, fmt):
    return {"id": resource_id, "name": name, "format": fmt, "downloadUrl": INTERNAL.format(resource_id)}


PAYLOAD = {
    "datasetId": "ds-1",
    "resources": [
        _live_resource("aaaaaaaa-1", "House prices 2024", "CSV"),
        _live_resource("bbbbbbbb-2", "House prices 2024", "CSV"),
        _live_resource("cccccccc-3", "Notes", "PDF"),
    ],
}


@pytest.fixture
def live_session(monkeypatch):
    session = MagicMock()
    session.get.return_value.json.return_value = PAYLOAD
    for module in (resource_module, downloader):
        monkeypatch.setattr(module.SingletonSession, "get_instance", lambda: session)
    return session


@pytest.fixture
def saved(monkeypatch):
    calls = []

    def fake(session, url, headers, file_path, **kwargs):
        calls.append((url, file_path))
        return 1024

    monkeypatch.setattr(resource_module, "download_file", fake)
    monkeypatch.setattr(downloader, "download_file", fake)
    return calls


def test_python_call_downloads_live_links_with_distinct_names(live_session, saved, tmp_path):
    stats = resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))

    assert stats["downloaded"] == 2 and stats["skipped"] == 1
    paths = [path for _, path in saved]
    assert len(set(paths)) == 2
    assert all(path.endswith(".csv") and "House prices 2024" in path for path in paths)
    assert all(url.startswith("https://open.data.gov.sa/") for url, _ in saved)


def test_command_saves_live_links_with_distinct_names(live_session, saved, tmp_path):
    downloader.fetch_and_load(dataset_id="ds-1", dest=str(tmp_path), formats=["csv"])

    paths = [path for _, path in saved]
    assert len(set(paths)) == 2
    assert all(path.endswith(".csv") for path in paths)


def test_internal_address_is_never_tried(live_session, monkeypatch, tmp_path):
    tried = []
    monkeypatch.setattr(resource_module, "download_file", lambda s, url, h, p, **k: tried.append(url) or 0)

    stats = resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))

    assert stats["failed"] == 2
    assert not [url for url in tried if "10.20.195.44" in url]


@pytest.mark.parametrize(
    "name, fmt, url, expected",
    [
        ("ignored", "CSV", "https://example.com/a/file.csv", "file.csv"),
        ("a/b: c", "XLSX", INTERNAL.format("r"), "a_b_ c_12345678.xlsx"),
        ("عدد السكان", "csv", INTERNAL.format("r"), "عدد السكان_12345678.csv"),
        ("", "csv", INTERNAL.format("r"), "resource_12345678.csv"),
        ("../../etc/x", "csv", INTERNAL.format("r"), "_.._etc_x_12345678.csv"),
    ],
)
def test_file_name(name, fmt, url, expected):
    assert download_helpers.resource_file_name(url, name, fmt, "12345678-9") == expected
