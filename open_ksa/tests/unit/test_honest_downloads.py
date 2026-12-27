"""Failed downloads are reported, transient failures are retried, and nothing fails silently."""
import importlib

import pytest
import requests

helpers = importlib.import_module("open_ksa.download_helpers")
files = importlib.import_module("open_ksa.download_file")
resource_module = importlib.import_module("open_ksa.get_dataset_resource")
many_module = importlib.import_module("open_ksa.get_dataset_resources")
org_module = importlib.import_module("open_ksa.organizations")
downloader = importlib.import_module("open_ksa.downloader")
notebook = importlib.import_module("open_ksa.notebook")
cli = importlib.import_module("open_ksa.cli")

# The platform's real refusal page, saved 2026-12-27 with the support ID blanked. It arrives as HTTP 200.
REJECTED = (
    b"<html><head><title>Request Rejected</title></head><body>The requested URL was rejected. "
    b"Please consult with your administrator.<br><br>Your support ID is: 00000000000000000000<br><br>"
    b"<a href='javascript:history.back();'>[Go Back]</a></body></html>"
)
DATA = b"year,visitors\n" * 40


class Response:
    encoding = "utf-8"

    def __init__(self, content=b"", status=200, payload=None):
        self.content = content
        self.status_code = status
        self.payload = payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if self.payload is None:
            raise requests.exceptions.JSONDecodeError("Expecting value", "", 0)
        return self.payload


def metadata(*names, fmt="csv"):
    resources = [
        {"id": f"{name}-id", "name": name, "format": fmt, "downloadUrl": f"http://10.0.0.1/{name}-id/download"}
        for name in names
    ]
    return Response(payload={"datasetId": "ds-1", "resources": resources})


class Session:
    """Metadata answers come from `meta`, download answers from `download`, by file id."""

    def __init__(self, meta, download=None):
        self.meta = meta
        self.download = download or {}
        self.calls = []
        self.timeouts = []

    def get(self, url, timeout=None, **kwargs):
        self.calls.append(url)
        self.timeouts.append(timeout)
        if url.endswith("/datasets/resources"):
            answer = self.meta
        else:
            answer = self.download[url.split("/")[-2]]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def slept(monkeypatch):
    pauses = []
    monkeypatch.setattr("time.sleep", pauses.append)
    return pauses


@pytest.fixture
def use(monkeypatch):
    def install(session):
        for module in (resource_module, downloader):
            monkeypatch.setattr(module.SingletonSession, "get_instance", lambda: session)
        return session

    return install


def run_download(tmp_path):
    return cli.main(["download", "--dataset-id", "ds-1", "--dest", str(tmp_path)])


def test_command_counts_only_saved_files_and_names_failures(use, tmp_path, capsys):
    use(Session(metadata("good", "bad"), {"good-id": Response(DATA), "bad-id": Response(b"NO DATA FOUND")}))
    assert run_download(tmp_path) == 1
    out = capsys.readouterr().out
    assert "Downloaded 1 resource(s)" in out
    assert "Failed: bad_bad-id.csv: the platform has no data for this file" in out


def test_command_succeeds_when_files_are_already_present(use, tmp_path, capsys):
    use(Session(metadata("good"), {"good-id": Response(DATA)}))
    assert run_download(tmp_path) == 0
    assert run_download(tmp_path) == 0
    assert capsys.readouterr().out.count("Downloaded 1 resource(s)") == 2


def test_command_fails_when_there_is_nothing_to_save(use, tmp_path, capsys):
    use(Session(metadata()))
    assert run_download(tmp_path) == 1
    assert "Nothing was saved" in capsys.readouterr().out


def test_command_reports_refused_download(use, tmp_path, capsys, slept):
    session = use(Session(metadata("bad"), {"bad-id": Response(REJECTED)}))
    assert run_download(tmp_path) == 1
    out = capsys.readouterr().out
    assert "Failed: bad_bad-id.csv: the platform refused the request" in out
    assert "Nothing was saved" in out
    assert "Downloaded" not in out
    assert len(session.calls) == 4 and slept == [1, 2]


@pytest.mark.parametrize(
    "answer, message",
    [
        (Response(REJECTED), "the platform refused the request"),
        (Response(b"not json"), "unreadable answer"),
        (requests.ConnectionError("x"), "could not connect"),
        (requests.Timeout("x"), "did not answer in time"),
    ],
)
def test_command_gives_plain_message_for_bad_metadata(use, tmp_path, capsys, answer, message):
    use(Session(answer))
    assert run_download(tmp_path) == 1
    out = capsys.readouterr().out
    assert "Download failed" in out and message in out


def test_browse_gives_plain_message_when_organization_list_is_refused(monkeypatch, capsys):
    refused = Response(REJECTED)
    refused.text = REJECTED.decode()
    monkeypatch.setattr(org_module.requests, "get", lambda *a, **k: refused)
    assert cli.main(["browse"]) == 1
    assert "Download failed: the platform did not return the organization list" in capsys.readouterr().out


@pytest.mark.parametrize(
    "first",
    [requests.ConnectionError("x"), requests.Timeout("x"), Response(status=429), Response(status=503), Response(REJECTED)],
)
def test_transient_failures_are_retried(tmp_path, slept, first):
    session = Session(None, {"a-id": [first, Response(DATA)]})
    assert files.download_file(session, "u/a-id/download", {}, str(tmp_path / "a.csv")) == len(DATA)
    assert slept == [1]
    assert session.timeouts == [helpers.REQUEST_TIMEOUT] * 2


def test_retries_stop_after_three_tries(tmp_path, slept):
    session = Session(None, {"a-id": Response(status=503)})
    assert files.download_file(session, "u/a-id/download", {}, str(tmp_path / "a.csv")) == 0
    assert len(session.calls) == 3 and slept == [1, 2]


@pytest.mark.parametrize("answer", [Response(b"NO DATA FOUND"), Response(b"  "), Response(status=404)])
def test_permanent_failures_are_not_retried(tmp_path, slept, answer):
    session = Session(None, {"a-id": answer})
    assert files.download_file(session, "u/a-id/download", {}, str(tmp_path / "a.csv")) == 0
    assert len(session.calls) == 1 and slept == []


@pytest.mark.parametrize("via_command", [True, False])
def test_metadata_is_retried(use, tmp_path, slept, via_command):
    session = use(Session([Response(REJECTED), metadata("good")], {"good-id": Response(DATA)}))
    if via_command:
        assert run_download(tmp_path) == 0
    else:
        assert resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))["downloaded"] == 1
    assert slept == [1] and len(session.calls) == 3


def test_python_call_says_why_nothing_was_saved(use, tmp_path, capsys):
    use(Session(metadata("bad"), {"bad-id": Response(REJECTED)}))
    stats = resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
    assert stats["failed"] == 1 and stats["downloaded"] == 0
    assert capsys.readouterr().out == (
        "Nothing saved for dataset ds-1: bad_bad-id.csv: the platform refused the request (Request Rejected)\n"
    )


def test_python_call_says_when_metadata_is_refused(use, tmp_path, capsys):
    use(Session(Response(REJECTED)))
    assert resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path)) is None
    assert capsys.readouterr().out == (
        "Nothing saved for dataset ds-1: the platform refused the request (Request Rejected)\n"
    )


def test_python_call_lists_the_formats_a_dataset_does_have(use, tmp_path, capsys):
    use(Session(metadata("doc", fmt="pdf")))
    resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
    assert capsys.readouterr().out == (
        "Nothing saved for dataset ds-1: no files in csv, xlsx, xls. It has: pdf\n"
    )


@pytest.mark.parametrize("show_progress", [True, False])
def test_one_broken_dataset_is_reported_and_the_rest_continue(monkeypatch, tmp_path, capsys, show_progress):
    done = []

    def fake(dataset_id, **kwargs):
        if dataset_id == "broken":
            raise requests.ConnectionError("x")
        done.append(dataset_id)

    monkeypatch.setattr(many_module, "get_dataset_resource", fake)
    many_module.get_dataset_resources(["broken", "fine"], output_dir=str(tmp_path), show_progress=show_progress)
    assert done == ["fine"]
    assert "Download failed for dataset broken: could not connect" in capsys.readouterr().out


@pytest.mark.parametrize("asked, used", [(None, 4), (2, 2)])
def test_at_most_four_datasets_at_once_by_default(monkeypatch, tmp_path, asked, used):
    seen = []
    real = many_module.concurrent.futures.ThreadPoolExecutor

    def spy(max_workers=None):
        seen.append(max_workers)
        return real(max_workers=max_workers)

    monkeypatch.setattr(many_module.concurrent.futures, "ThreadPoolExecutor", spy)
    monkeypatch.setattr(many_module, "get_dataset_resource", lambda **kwargs: None)
    many_module.get_dataset_resources(["a"], output_dir=str(tmp_path), max_workers=asked)
    assert seen == [used]
