"""The `open-ksa browse` walk: pick by number or word, then see the first rows."""
import importlib
from types import SimpleNamespace

import pytest
import requests

from open_ksa import notebook
from open_ksa.models import ManifestEntry

# `open_ksa.cli` and `open_ksa.organizations` are shadowed by package attributes.
cli = importlib.import_module("open_ksa.cli")
org_module = importlib.import_module("open_ksa.organizations")
resources_module = importlib.import_module("open_ksa.get_org_resources")
downloader = importlib.import_module("open_ksa.downloader")

TOURISM = {"publisherID": "org-uuid-1", "slug": "tourism", "nameEn": "ministry of tourism", "numberOfDatasets": 267}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("this test tried to reach the network")

    monkeypatch.setattr("socket.socket.connect", refuse)


def answers(monkeypatch, *typed):
    """Feed input() and record the prompts it was given."""
    left, prompts = list(typed), []

    def fake_input(prompt=""):
        prompts.append(prompt)
        if not left:
            raise EOFError
        return left.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)
    return prompts


def portal_organizations(monkeypatch, results):
    """Fake the organization search; `results` maps a search word to its hits."""
    searches = []

    class Response:
        status_code = 200

        def __init__(self, content):
            self.content_list = content

        def json(self):
            return {"content": self.content_list}

    def fake_get(url, params=None, **kwargs):
        searches.append(params.get("term"))
        return Response(results.get(params.get("term"), []))

    monkeypatch.setattr(org_module.requests, "get", fake_get)
    return searches


def portal_datasets(monkeypatch, titles):
    """Fake one organization whose datasets have these titles; count the fetches."""
    calls = []

    def fake_resources(**kwargs):
        calls.append(kwargs)
        ids = [f"id-{title}" for title in titles]
        return {"dataset_ids": ids, "dataset_titles": dict(zip(ids, titles))}

    monkeypatch.setattr(notebook, "get_org_resources", fake_resources)
    return calls


def test_organizations_are_listed_once_with_counts_and_no_ids(monkeypatch, capsys):
    portal_organizations(monkeypatch, {None: [TOURISM]})
    prompts = answers(monkeypatch, "1")
    assert notebook.browse_organizations(interactive=True) == "org-uuid-1"
    out = capsys.readouterr().out
    assert out.count("ministry of tourism") == 1
    assert " 1) ministry of tourism (267 datasets)" in out
    assert "publisherID" not in out and "org-uuid-1" not in out
    assert prompts == ["Type a number, a word to search, or q to quit: "]


def test_python_callers_still_get_the_table_and_list(monkeypatch, capsys):
    portal_organizations(monkeypatch, {None: [TOURISM]})
    assert notebook.browse_organizations(interactive=False)[0]["organization_id"] == "org-uuid-1"
    assert "publisherID" in capsys.readouterr().out


def test_a_word_searches_organizations_again(monkeypatch, capsys):
    water = dict(TOURISM, publisherID="org-water", nameEn="water authority", numberOfDatasets=1)
    searches = portal_organizations(monkeypatch, {None: [TOURISM], "water": [water]})
    answers(monkeypatch, "nothing", "water", "1")
    assert notebook.browse_organizations(interactive=True) == "org-water"
    out = capsys.readouterr().out
    assert searches == [None, "nothing", "water"]
    assert "No organizations match 'nothing'. Try a broader word." in out
    assert " 1) water authority (1 dataset)" in out


def test_first_search_with_no_result_says_one_line_and_ends(monkeypatch, capsys):
    portal_organizations(monkeypatch, {})
    assert cli.main(["browse", "--query", "zzz"]) == 1
    assert capsys.readouterr().out == "No organizations match 'zzz'. Try a broader word.\n"


@pytest.mark.parametrize("typed", ["0", "-1", "999", "\u00b2"])
def test_a_choice_that_is_not_listed_asks_again(monkeypatch, capsys, typed):
    portal_organizations(monkeypatch, {None: [TOURISM]})
    answers(monkeypatch, "", typed, "q")
    assert notebook.browse_organizations(interactive=True) is None
    out = capsys.readouterr().out
    if typed == "\u00b2":  # not a number, so it is searched for
        assert "No organizations match" in out
    else:
        assert f"{typed} is not on the list" in out


def test_words_narrow_datasets_over_the_whole_list(monkeypatch, capsys):
    titles = [f"Visitors {n:02}" for n in range(30)] + ["Zoo expenditure total", "Hotel Expenditure by total"]
    calls = portal_datasets(monkeypatch, titles)
    answers(monkeypatch, "total EXPENDITURE", "1")
    assert notebook.browse_datasets("o-1", interactive=True) == "id-Hotel Expenditure by total"
    out = capsys.readouterr().out
    assert "32 datasets, showing the first 20\n" in out
    assert "2 datasets match 'total EXPENDITURE'\n" in out
    assert " 1) Hotel Expenditure by total\n 2) Zoo expenditure total\n" in out
    assert " 20) Visitors 18\n" in out and "Visitors 19" not in out  # sorted by title
    assert len(calls) == 1


def test_narrowed_list_totals_and_no_match(monkeypatch, capsys):
    portal_datasets(monkeypatch, [f"Visitors {n:02}" for n in range(30)])
    answers(monkeypatch, "visitors", "moon", "21", "2")
    assert notebook.browse_datasets("o-1", interactive=True) == "id-Visitors 01"
    out = capsys.readouterr().out
    assert "30 datasets match 'visitors', showing the first 20\n" in out
    assert "No datasets match 'moon'. Try a broader word.\n" in out
    assert "21 is not on the list" in out


def test_organization_without_datasets_says_so_once(monkeypatch, capsys):
    portal_datasets(monkeypatch, [])
    assert notebook.browse_datasets("o-1", interactive=True) is None
    assert capsys.readouterr().out == "This organization has no datasets.\n"


def test_resource_prompt_offers_only_numbers_and_quit(monkeypatch, capsys):
    prompts = answers(monkeypatch, "abc", "3", "q")
    assert notebook.select_and_sample(organization_id="o", dataset_id="d") == (None, None)
    assert prompts == ["Type a number, or q to quit: "] * 3
    out = capsys.readouterr().out
    assert "abc is not on the list" in out and "3 is not on the list" in out


def test_select_and_sample_stops_when_the_user_quits(monkeypatch):
    portal_organizations(monkeypatch, {None: [TOURISM]})
    calls = portal_datasets(monkeypatch, ["a"])
    answers(monkeypatch, "q")
    assert notebook.select_and_sample() == (None, None)
    assert calls == []


def run_browse(monkeypatch, *files, status="downloaded"):
    """Run `main()` as if browse had saved these paths."""
    entries = [ManifestEntry(dataset_id="d", resource_id=str(n), local_path=str(path), download_status=status)
               for n, path in enumerate(files)]
    monkeypatch.setattr(cli, "browse_cli", lambda **kwargs: SimpleNamespace(entries=entries))
    return cli.main(["browse"])


def test_first_rows_prefer_the_csv_including_files_saved_earlier(monkeypatch, tmp_path, capsys):
    csv_file = tmp_path / "data.csv"
    body = "\ufeffname,spend\r\n" + "".join(f'"\u0631\u064a\u0627\u0636 {n}","1,257,69{n}"\r\n' for n in range(9))
    csv_file.write_bytes(body.encode("utf-8"))
    assert run_browse(monkeypatch, tmp_path / "other.xlsx", csv_file, status="skipped") == 0
    out = capsys.readouterr().out
    assert "First rows of data.csv\nname | spend\n\u0631\u064a\u0627\u0636 0 | 1,257,690\n" in out
    assert "1,257,694" in out and "1,257,695" not in out


def test_first_rows_read_older_arabic_files_and_clean_cells(monkeypatch, tmp_path, capsys):
    csv_file = tmp_path / "old.csv"
    csv_file.write_bytes(('h,\r\n\u0631\u064a\u0627\u0636\x1b[2J,\r\n"two\nlines ' + "x" * 80 + '",\r\n').encode("cp1256"))
    assert run_browse(monkeypatch, csv_file) == 0
    out = capsys.readouterr().out
    assert "First rows of old.csv\nh\n\u0631\u064a\u0627\u0636[2J\ntwo lines " in out
    assert "\x1b" not in out and "x" * 40 not in out and "..." in out


def test_first_rows_from_excel_when_the_csv_cannot_be_read(monkeypatch, tmp_path, capsys):
    openpyxl = importlib.import_module("openpyxl")
    book = openpyxl.Workbook()
    for row in [["year", "spend", None], [2020, 5, None]] + [[n, n, None] for n in range(9)]:
        book.active.append(row)
    book.save(tmp_path / "data.xlsx")
    assert run_browse(monkeypatch, tmp_path / "missing.csv", tmp_path / "data.xlsx") == 0
    out = capsys.readouterr().out
    assert "First rows of data.xlsx\nyear | spend\n2020 | 5\n0 | 0\n" in out
    assert "3 | 3\n" in out and "4 | 4" not in out


@pytest.mark.parametrize("name, body", [("a.xls", b"old"), ("a.xlsx", b"not a zip"), ("a.csv", b""), ("a.json", b"{}")])
def test_a_file_that_cannot_be_shown_is_one_line_and_same_exit_code(monkeypatch, tmp_path, capsys, name, body):
    (tmp_path / name).write_bytes(body)
    assert run_browse(monkeypatch, tmp_path / name) == 0
    out = capsys.readouterr().out
    assert "First rows" not in out
    assert out.endswith("No saved file can be shown here. Open it from the folder above.\n")


def test_nothing_saved_prints_no_preview_line(monkeypatch, tmp_path, capsys):
    assert run_browse(monkeypatch, tmp_path / "a.csv", status="failed") == 1
    assert "can be shown" not in capsys.readouterr().out


def test_stray_spaces_in_titles_do_not_upset_the_order(monkeypatch, capsys):
    portal_datasets(monkeypatch, ["  Zoo   visits ", "Accommodation"])
    answers(monkeypatch, "2")
    assert notebook.browse_datasets("o-1", interactive=True) == "id-  Zoo   visits "
    assert " 1) Accommodation\n 2) Zoo visits\n" in capsys.readouterr().out


TURNED_AWAY = "The platform turned this request away. Wait a few minutes and try again.\n"
NO_ANSWER = "The platform did not answer. Wait a few minutes and try again.\n"
UNREADABLE = "The platform sent an answer that could not be read. Wait a few minutes and try again.\n"


class Refused:
    """The platform's refusal page, which arrives as HTTP 200."""

    status_code = 200
    content = b"<html><head><title>Request Rejected</title></head></html>"

    def json(self):
        raise requests.exceptions.JSONDecodeError("Expecting value", "", 0)


def browse_with_failure(monkeypatch, tmp_path, step, answer):
    """Run `browse` with the platform failing at one step."""
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    def fail(*args, **kwargs):
        if isinstance(answer, Exception):
            raise answer
        return answer

    if step == "list":
        monkeypatch.setattr(org_module.requests, "get", fail)
    else:
        portal_organizations(monkeypatch, {None: [TOURISM]})
        session = SimpleNamespace(get=fail)
        for module in (resources_module, downloader):
            monkeypatch.setattr(module.SingletonSession, "get_instance", lambda: session)
    if step == "files":
        portal_datasets(monkeypatch, ["Visitors"])
    answers(monkeypatch, "1", "1")
    return cli.main(["browse", "--dest", str(tmp_path)])


LAST_MENU_LINE = {"organization": " 1) ministry of tourism (267 datasets)\n", "files": " 1) Visitors\n"}


@pytest.mark.parametrize("step", ["list", "organization", "files"])
@pytest.mark.parametrize(
    "answer, line",
    [
        (Refused(), TURNED_AWAY),
        (SimpleNamespace(status_code=429, json=lambda: {}), TURNED_AWAY),
        (requests.Timeout("x"), NO_ANSWER),
        (SimpleNamespace(status_code=503, json=lambda: {}), NO_ANSWER),
        (requests.ConnectionError("x"), "Could not connect to the platform. Check your internet connection, "
                                        "then try again in a few minutes.\n"),
        (SimpleNamespace(status_code=200, json=lambda: {"message": "odd"}), UNREADABLE),
    ],
    ids=["refused", "429", "timeout", "503", "no-connection", "odd"],
)
def test_platform_failure_in_browse_is_one_line(monkeypatch, tmp_path, capsys, step, answer, line):
    assert browse_with_failure(monkeypatch, tmp_path, step, answer) == 1
    out = capsys.readouterr().out
    if step == "list":
        assert out == line
    else:
        assert out.split(LAST_MENU_LINE[step])[-1] == line
