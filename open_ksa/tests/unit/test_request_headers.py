"""The platform refuses requests without these headers. Any change to them must fail here."""
import importlib

import pytest
import requests

resource_module = importlib.import_module("open_ksa.get_dataset_resource")
org_module = importlib.import_module("open_ksa.organizations")
org_resources_module = importlib.import_module("open_ksa.get_org_resources")
downloader = importlib.import_module("open_ksa.downloader")
many_module = importlib.import_module("open_ksa.get_dataset_resources")
ssl_module = importlib.import_module("open_ksa.ssl_adapter")

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
HOME = "https://open.data.gov.sa/"
LANGUAGE = "en-US,en;q=0.9"
ORG_LIST = {
    "Accept": "application/json",
    "User-Agent": AGENT,
    "Referer": HOME,
    "Accept-Language": LANGUAGE,
    "Host": "open.data.gov.sa",
    "sec-gpc": "1",
    "Upgrade-Insecure-Requests": "1",
}
ORG_RESOURCES = {"Accept": "application/json", "User-Agent": AGENT, "Referer": HOME, "Accept-Language": LANGUAGE}
METADATA = {
    "Accept": "application/json",
    "User-Agent": AGENT,
    "Referer": HOME,
    "Accept-Language": LANGUAGE,
    "Host": "open.data.gov.sa",
    "Upgrade-Insecure-Requests": "1",
}
PRIMARY = {
    "User-Agent": AGENT,
    "Referer": "https://open.data.gov.sa/en/datasets/view/ds-1/resources",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": LANGUAGE,
    "Host": "open.data.gov.sa",
    "Upgrade-Insecure-Requests": "1",
    "X-Requested-With": "XMLHttpRequest",
    "Connection": "keep-alive",
}
FALLBACK = {"User-Agent": AGENT, "Referer": HOME, "Accept-Language": LANGUAGE}


class Response:
    status_code = 200
    encoding = "utf-8"

    def __init__(self, content=b"", payload=None):
        self.content = content
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class Recorder:
    """Records what is sent. The primary download has no data, so the fallback runs too."""

    def __init__(self):
        self.sent = []

    def get(self, url, headers=None, **kwargs):
        self.sent.append(dict(headers))
        if url.endswith("/datasets/resources"):
            link = "https://files.example.org/a.csv"
            return Response(payload={"datasetId": "ds-1", "resources": [{"id": "r-1", "downloadUrl": link}]})
        if url.endswith("/download"):
            return Response(b"NO DATA FOUND")
        if url.endswith("/a.csv"):
            return Response(b"a,b\n" * 100)
        if url.endswith("/api/organizations") and "/data/" in url:
            return Response(payload={"nameEn": "Org", "id": "o-1", "datasets": []})
        return Response(payload={"content": []})


@pytest.fixture
def recorder(monkeypatch):
    session = Recorder()
    for module in (resource_module, org_resources_module, downloader):
        monkeypatch.setattr(module.SingletonSession, "get_instance", lambda: session)
    monkeypatch.setattr(org_module.requests, "get", session.get)
    return session


def test_organizations_headers(recorder):
    org_module.organizations()
    assert recorder.sent == [ORG_LIST]


def test_get_org_resources_headers(recorder):
    org_resources_module.get_org_resources(org_id="o-1")
    assert recorder.sent == [ORG_RESOURCES]


def test_get_dataset_resource_headers(recorder, tmp_path):
    resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
    assert recorder.sent == [METADATA, PRIMARY, FALLBACK]


def test_downloader_headers(recorder, tmp_path):
    downloader.fetch_and_load(dataset_id="ds-1", dest=str(tmp_path))
    assert recorder.sent == [METADATA, PRIMARY, FALLBACK]


def test_get_dataset_resources_headers(recorder, tmp_path):
    many_module.get_dataset_resources(["ds-1"], output_dir=str(tmp_path))
    # Its own set for the file list happens to match the one for organization resources.
    assert recorder.sent == [ORG_RESOURCES, PRIMARY, FALLBACK]


def test_shared_session_adds_only_the_library_default_headers(monkeypatch):
    monkeypatch.setattr(ssl_module.SingletonSession, "_instance", None)
    session = ssl_module.SingletonSession.get_instance()
    assert dict(session.headers) == dict(requests.utils.default_headers())
