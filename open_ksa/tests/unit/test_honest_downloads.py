"""Failed downloads are reported, transient failures are retried, and nothing fails silently."""
import importlib

import pytest
import requests

helpers = importlib.import_module("open_ksa.download_helpers")
files = importlib.import_module("open_ksa.download_file")
resource_module = importlib.import_module("open_ksa.get_dataset_resource")
many_module = importlib.import_module("open_ksa.get_dataset_resources")
org_module = importlib.import_module("open_ksa.organizations")
org_resources_module = importlib.import_module("open_ksa.get_org_resources")
downloader = importlib.import_module("open_ksa.downloader")
notebook = importlib.import_module("open_ksa.notebook")
cli = importlib.import_module("open_ksa.cli")

TURNED_AWAY = "The platform turned this request away. Wait a few minutes and try again."
NO_ANSWER = "The platform did not answer. Wait a few minutes and try again."
NO_CONNECTION = (
    "Could not connect to the platform. Check your internet connection, then try again in a few minutes."
)
UNREADABLE = "The platform sent an answer that could not be read. Wait a few minutes and try again."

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
    assert capsys.readouterr().out == f"{TURNED_AWAY}\n"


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


NOT_FOUND = "no dataset with this ID on the platform"


@pytest.mark.parametrize(
    "answer, message",
    [
        (Response(status=404, payload={"message": "Dataset Not Found"}), NOT_FOUND),
        (Response(status=403, payload={"message": "Forbidden"}), "HTTP 403"),
        (Response(payload={"message": "odd"}), "the platform did not return a file list"),
    ],
)
def test_metadata_without_a_file_list_gives_one_plain_line(use, tmp_path, capsys, answer, message):
    use(Session(answer))
    assert resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path)) is None
    assert capsys.readouterr().out == f"Nothing saved for dataset ds-1: {message}\n"
    assert run_download(tmp_path) == 1
    assert capsys.readouterr().out == f"Download failed: dataset ds-1: {message}\n"


def test_small_file_counts_as_saved_on_every_run(use, tmp_path, capsys):
    use(Session(metadata("tiny"), {"tiny-id": Response(b"a,b\n1,2\n")}))
    for _ in range(2):
        stats = resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
        assert (stats["downloaded"], stats["failed"]) == (1, 0)
        assert run_download(tmp_path) == 0
    assert "Failed" not in capsys.readouterr().out


def test_python_call_names_failures_when_other_files_save(use, tmp_path, capsys):
    answers = {"good-id": Response(DATA), "bad-id": Response(b"NO DATA FOUND"), "worse-id": Response(status=404)}
    use(Session(metadata("good", "bad", "worse"), answers))
    resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
    assert capsys.readouterr().out == (
        f"Saved 1 file to {tmp_path}\n"
        "Some files failed for dataset ds-1: bad_bad-id.csv: the platform has no data for this file; "
        "worse_worse-id.csv: HTTP 404\n"
    )


class OrgSession:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def get(self, url, **kwargs):
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def use_org(monkeypatch, *answers):
    session = OrgSession(*answers)
    monkeypatch.setattr(org_resources_module.SingletonSession, "get_instance", lambda: session)
    return session


ORG = {
    "nameEn": "Org",
    "id": "o-1",
    "datasets": [{"id": "d1", "titleEn": "Remittances", "titleAr": "x"}, {"id": "d2", "titleAr": "عنوان"}, {"id": "d3"}],
}


def test_org_resources_returns_titles(monkeypatch, slept):
    session = use_org(monkeypatch, Response(REJECTED), Response(payload=ORG))
    result = org_resources_module.get_org_resources(org_id="o-1")
    assert result["dataset_ids"] == ["d1", "d2", "d3"]
    assert result["dataset_titles"] == {"d1": "Remittances", "d2": "عنوان", "d3": "d3"}
    assert session.calls == 2 and slept == [1]


@pytest.mark.parametrize(
    "answer, message, tries",
    [
        (Response(REJECTED), TURNED_AWAY, 3),
        (requests.ConnectionError("x"), NO_CONNECTION, 3),
        (
            Response(status=404, payload={"message": "x"}),
            "Nothing found for organization o-1: no organization with this ID on the platform",
            1,
        ),
        (Response(b"junk"), UNREADABLE, 1),
        (Response(payload={"message": "x"}), UNREADABLE, 1),
    ],
)
def test_org_resources_failure_is_one_plain_line(monkeypatch, capsys, answer, message, tries):
    session = use_org(monkeypatch, answer)
    assert org_resources_module.get_org_resources(org_id="o-1") is None
    assert capsys.readouterr().out == f"{message}\n"
    assert session.calls == tries


@pytest.mark.parametrize("titles, shown", [({"d1": "Remittances"}, "Remittances"), (None, "d1")])
def test_browse_datasets_shows_titles_when_there_are_any(monkeypatch, titles, shown):
    data = {"dataset_ids": ["d1"]}
    if titles:
        data["dataset_titles"] = titles
    monkeypatch.setattr(notebook, "get_org_resources", lambda **kwargs: data)
    assert notebook.browse_datasets("o-1", interactive=False)[0]["title"] == shown


def test_cut_off_download_is_retried_and_worded_plainly(tmp_path, slept):
    cut = requests.exceptions.ChunkedEncodingError("('Connection broken: x', y)")
    session = Session(None, {"a-id": cut})
    size = files.download_file(session, "u/a-id/download", {}, str(tmp_path / "a.csv"))
    assert size == 0 and size.reason == "the download was cut off"
    assert len(session.calls) == 3 and slept == [1, 2]


def test_slash_in_declared_format_does_not_crash(use, tmp_path):
    use(Session(metadata("odd", fmt="csv/xlsx"), {"odd-id": Response(DATA)}))
    assert run_download(tmp_path) == 0
    assert [p.name for p in tmp_path.rglob("odd*")] == ["odd_odd-id.csv_xlsx"]


@pytest.mark.parametrize("name", ["a.csv", "a.xls", "a.XLSX"])
@pytest.mark.parametrize(
    "body",
    [b"<!DOCTYPE html><html><body>Error</body></html>", b"\xef\xbb\xbf \r\n<HTML lang='en'>Error</HTML>"],
)
def test_web_page_is_not_saved_as_a_spreadsheet(tmp_path, name, body):
    session = Session(None, {"a-id": Response(body)})
    size = files.download_file(session, "u/a-id/download", {}, str(tmp_path / name))
    assert size == 0 and size.reason == "the platform sent a web page instead of the file"
    assert not (tmp_path / name).exists()


@pytest.mark.parametrize(
    "name, body",
    [
        ("a.xls", b"<html><body><TABLE><tr><td>1</td></tr></TABLE></body></html>"),
        ("a.xls", b"<!DOCTYPE html><table><tr><td>1</td></tr></table>"),
        ("a.json", b'{"message": "error"}'),
    ],
)
def test_html_tables_and_json_are_still_saved(tmp_path, name, body):
    session = Session(None, {"a-id": Response(body)})
    assert files.download_file(session, "u/a-id/download", {}, str(tmp_path / name)) == len(body)


def test_a_platform_that_never_answers_fails_within_50_seconds_per_stage():
    one_request = 3 * helpers.REQUEST_TIMEOUT + sum(helpers.RETRY_PAUSES)
    assert 2 * one_request < 50  # the file and its fallback link


class OrgDownloadSession:
    """One organization; each dataset's metadata answer is given by dataset id."""

    def __init__(self, answers):
        self.answers = answers

    def get(self, url, params=None, **kwargs):
        if url.endswith("/data/api/organizations"):
            datasets = [{"id": key} for key in self.answers]
            return Response(payload={"nameEn": "Org", "id": "o-1", "datasets": datasets})
        if url.endswith("/datasets/resources"):
            answer = self.answers[params["dataset"]]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return Response(DATA)


def dataset(dataset_id):
    resource = {"id": "file-id", "name": "file", "format": "csv", "downloadUrl": "http://10.0.0.1/file-id/download"}
    return Response(payload={"datasetId": dataset_id, "resources": [resource]})


@pytest.fixture
def use_organization(monkeypatch, use):
    def install(answers):
        session = use(OrgDownloadSession(answers))
        monkeypatch.setattr(org_resources_module.SingletonSession, "get_instance", lambda: session)

    return install


@pytest.mark.parametrize(
    "bad, reason",
    [
        (Response(REJECTED), "the platform refused the request (Request Rejected)"),
        (Response(status=404, payload={"message": "x"}), NOT_FOUND),
        (requests.Timeout("x"), "the platform did not answer in time"),
        (Response(payload={"message": "x"}), "the platform did not return a file list"),
    ],
)
def test_one_bad_dataset_does_not_stop_the_organization(use_organization, tmp_path, capsys, bad, reason):
    use_organization({"bad-ds": bad, "good-ds": dataset("good-ds")})
    assert cli.main(["download", "--organization-id", "o-1", "--dest", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert f"Failed: dataset bad-ds: {reason}\n" in out
    assert "Downloaded 1 resource(s)" in out
    assert [p.name for p in tmp_path.rglob("*.csv")] == ["file_file-id.csv"]


def test_organization_summary_agrees_with_entries(use_organization, tmp_path):
    use_organization({"bad-ds": Response(REJECTED), "good-ds": dataset("good-ds")})
    manifest, _ = downloader.fetch_and_load(organization_id="o-1", dest=str(tmp_path))
    summary = manifest.completeness_summary
    assert [(e.dataset_id, e.download_status) for e in manifest.entries] == [
        ("bad-ds", "failed"),
        ("good-ds", "downloaded"),
    ]
    assert (summary.datasets_discovered, summary.resources_discovered) == (2, 2)
    assert (summary.resources_attempted, summary.resources_downloaded, summary.resources_failed) == (2, 1, 1)


def refused_page():
    response = Response(REJECTED)
    response.text = REJECTED.decode()
    return response


@pytest.mark.parametrize(
    "answer, reason, tries",
    [
        (refused_page(), TURNED_AWAY, 3),
        (Response(status=503), NO_ANSWER, 3),
        (Response(status=403), TURNED_AWAY, 1),
        (requests.Timeout("x"), NO_ANSWER, 3),
        (Response(b"junk"), UNREADABLE, 1),
    ],
)
def test_organization_list_failure_is_one_plain_line(monkeypatch, capsys, answer, reason, tries):
    calls = []

    def fake(url, **kwargs):
        calls.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(org_module.requests, "get", fake)
    assert org_module.organizations() is None
    assert capsys.readouterr().out == f"{reason}\n"
    assert len(calls) == tries
    with pytest.raises(requests.RequestException, match="did not return the organization list"):
        downloader.fetch_and_load(query="health")


def test_command_says_where_each_file_is(use, tmp_path, capsys):
    use(Session(metadata("good"), {"good-id": Response(DATA)}))
    assert run_download(tmp_path) == 0
    path = tmp_path / "unknown-org" / "ds-1" / "good_good-id.csv"
    assert capsys.readouterr().out == f"Saved: {path}\nDownloaded 1 resource(s) to {tmp_path}\n"


def test_command_lists_at_most_ten_saved_files(use, tmp_path, capsys):
    names = [f"f{number:02d}" for number in range(12)]
    use(Session(metadata(*names), {f"{name}-id": Response(DATA) for name in names}))
    assert run_download(tmp_path) == 0
    out = capsys.readouterr().out
    assert out.count("Saved: ") == 10
    assert "and 2 more\nDownloaded 12 resource(s)" in out


@pytest.mark.parametrize("names, count", [(("a",), "1 file"), (("a", "b"), "2 files")])
def test_python_call_says_where_files_are(use, tmp_path, capsys, names, count):
    use(Session(metadata(*names), {f"{name}-id": Response(DATA) for name in names}))
    stats = resource_module.get_dataset_resource("ds-1", output_dir=str(tmp_path))
    assert capsys.readouterr().out == f"Saved {count} to {tmp_path}\n"
    assert stats["downloaded"] == len(names)


def test_saved_line_goes_through_tqdm_so_the_progress_bar_survives(use, monkeypatch, tmp_path):
    use(Session(metadata("a"), {"a-id": Response(DATA)}))
    written = []
    monkeypatch.setattr(resource_module.tqdm, "write", written.append)
    many_module.get_dataset_resources(["ds-1"], output_dir=str(tmp_path), show_progress=True)
    assert written == [f"Saved 1 file to {tmp_path}"]
