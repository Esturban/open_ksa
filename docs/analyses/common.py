"""Shared by the two analyses: download politely, read one CSV, write one HTML page."""

import csv
import datetime as dt
import json
import time
from pathlib import Path

import open_ksa as ok

HERE = Path(__file__).parent
PAUSE_SECONDS = 3  # the platform refuses rapid requests


def slow_down():
    """Make open_ksa wait between requests."""
    session = ok.SingletonSession.get_instance()
    send = session.request

    def wait_then_send(*args, **kwargs):
        time.sleep(PAUSE_SECONDS)
        return send(*args, **kwargs)

    session.request = wait_then_send


def read_dataset(dataset_id, columns):
    """Download a dataset's CSV into ./opendata (once) and return (rows, download date)."""
    folder = Path("opendata") / dataset_id
    if not list(folder.glob("*.csv")):
        ok.get_dataset_resource(dataset_id, allowed_exts=["csv"], output_dir=str(folder))
    files = list(folder.glob("*.csv"))
    if len(files) != 1:
        raise SystemExit(
            f"Expected one CSV for dataset {dataset_id}, found {len(files)}. "
            "If the platform refused the request, wait 5 minutes and run again."
        )
    with files[0].open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != columns:
            raise SystemExit(f"Columns changed in {files[0]}: {reader.fieldnames}")
        rows = [row for row in reader if any(row.values())]  # drop fully blank lines
    return rows, dt.date.fromtimestamp(files[0].stat().st_mtime)


def require(condition, message):
    """Stop with a message when the data no longer looks the way this script expects."""
    if not condition:
        raise SystemExit(f"Check failed: {message}")


def source_links(datasets):
    """HTML links to the dataset pages; `datasets` maps id to the platform's title."""
    url = "https://open.data.gov.sa/en/datasets/view/"
    return "; ".join(f'<a href="{url}{key}">{title}</a>' for key, title in datasets.items())


def write_page(name, page):
    """Put the page's data inside chart.html.in and save it next to this script."""
    data = json.dumps(page, ensure_ascii=False).replace("</", "<\\/")
    html = (HERE / "chart.html.in").read_text(encoding="utf-8")
    html = html.replace("__TITLE__", page["question"]).replace("__DATA__", data)
    target = HERE / f"{name}.html"
    target.write_text(html, encoding="utf-8")
    print(f"Wrote {target}")
