import csv
import ipaddress
import os
import re
import shutil
import tempfile
import time
from typing import Any, Iterator, List
from urllib.parse import urlparse

import requests

MAX_NAME_LENGTH = 80
RESOURCE_ID_LENGTH = 8
REQUEST_TIMEOUT = 7  # seconds to wait for the platform on each try
RETRY_PAUSES = (1, 2)  # seconds before the second and third try

TURNED_AWAY = "The platform turned this request away. Wait a few minutes and try again."
NO_ANSWER = "The platform did not answer. Wait a few minutes and try again."
NO_CONNECTION = "Could not connect to the platform. Check your internet connection, then try again in a few minutes."
UNREADABLE = "The platform sent an answer that could not be read. Wait a few minutes and try again."
_PLAIN_LINES = {
    "the platform refused the request (Request Rejected)": TURNED_AWAY,
    "HTTP 403": TURNED_AWAY,
    "HTTP 429": TURNED_AWAY,
    "the platform did not answer in time": NO_ANSWER,
    "the download was cut off": NO_ANSWER,
    "could not connect to the platform": NO_CONNECTION,
    "the platform sent an unreadable answer": UNREADABLE,
    "the platform did not return the organization": UNREADABLE,
    "the platform did not return a file list": UNREADABLE,
}


def response_problem(response) -> str:
    """Why the platform's answer is an error, or an empty string if it is not one."""
    status = getattr(response, "status_code", None)
    if isinstance(status, int) and status >= 400:
        return f"HTTP {status}"
    content = getattr(response, "content", None)
    if isinstance(content, bytes) and content.startswith(b"<html") and b"<title>Request Rejected</title>" in content[:500]:
        return "the platform refused the request (Request Rejected)"
    return ""


def dataset_problem(response, payload) -> str:
    """Why a metadata answer has no file list, or an empty string if it has one."""
    if getattr(response, "status_code", None) == 404:
        return "no dataset with this ID on the platform"
    problem = response_problem(response)
    if problem:
        return problem
    if payload is None:
        return "the platform sent an unreadable answer"
    if "resources" not in payload:
        return "the platform did not return a file list"
    return ""


def error_reason(exc: Exception) -> str:
    """A request error in plain words."""
    if isinstance(exc, requests.Timeout):
        return "the platform did not answer in time"
    if isinstance(exc, requests.ConnectionError):
        return "could not connect to the platform"
    if isinstance(exc, requests.exceptions.ChunkedEncodingError):
        return "the download was cut off"
    return str(exc)


def plain_line(reason: str) -> str:
    """What to tell the user about a failed request, or an empty string if there is no advice for it."""
    if re.fullmatch(r"HTTP 5\d\d", reason):
        return NO_ANSWER
    return _PLAIN_LINES.get(reason, "")


def _is_transient(response) -> bool:
    status = getattr(response, "status_code", None)
    if isinstance(status, int) and (status == 429 or status >= 500):
        return True
    return "Request Rejected" in response_problem(response)


def get_with_retry(get, url: str, **kwargs):
    """Call `get`, trying again after failures that usually pass: no connection, timeout, 429, 5xx, refusal."""
    for pause in RETRY_PAUSES:
        try:
            response = get(url, timeout=REQUEST_TIMEOUT, **kwargs)
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            pass
        else:
            if not _is_transient(response):
                return response
        time.sleep(pause)
    return get(url, timeout=REQUEST_TIMEOUT, **kwargs)


def resource_format(url: str, declared: str) -> str:
    """File type of a resource: the suffix in its link, else the type the platform declares."""
    suffix = os.path.splitext(urlparse(url).path)[1].lstrip(".")
    return (suffix or declared or "").strip().lower()


def _safe_for_file_name(value: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value)


def resource_file_name(url: str, name: str, declared: str, resource_id: str) -> str:
    """Local file name. The platform's links end in /download, so name and type come from its metadata.

    The start of the resource ID keeps files apart when a dataset repeats a name.
    """
    link_name = os.path.basename(urlparse(url).path)
    if os.path.splitext(link_name)[1]:
        return link_name
    safe_name = _safe_for_file_name(name or "").strip(" .")[:MAX_NAME_LENGTH]
    extension = _safe_for_file_name(resource_format(url, declared)) or "bin"
    return f"{safe_name or 'resource'}_{resource_id[:RESOURCE_ID_LENGTH]}.{extension}"


def is_public_url(url: str) -> bool:
    """False for the platform's internal addresses, which nobody outside its network can reach."""
    host = urlparse(url).hostname
    if not host:
        return False
    try:
        return not ipaddress.ip_address(host).is_private
    except ValueError:
        return True


def atomic_write_bytes(target_path: str, chunk_iterator: Iterator[bytes]) -> int:
    """Write bytes from chunk_iterator to a temp file and atomically replace target_path.

    Returns total bytes written.
    """
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(target_path))
    total = 0
    with os.fdopen(fd, "wb") as fh:
        for chunk in chunk_iterator:
            fh.write(chunk)
            total += len(chunk)
        fh.flush()
        os.fsync(fh.fileno())
    # atomic replace
    shutil.move(tmp_path, target_path)
    return total


def save_stream_to_file(
    session, url: str, headers: dict, target_path: str, chunk_size: int = 8192
) -> int:
    """Stream a remote resource to disk atomically; returns total bytes written."""
    resp = session.get(url, headers=headers, stream=True)
    resp.raise_for_status()

    def chunks():
        for chunk in resp.iter_content(chunk_size):
            if chunk:
                yield chunk

    return atomic_write_bytes(target_path, chunks())


def stream_csv_sample(session, url: str, headers: dict, nrows: int) -> List[List[Any]]:
    """Stream CSV lines from URL and return up to nrows (not including header).

    Returns list of rows (including header as first row).
    """
    resp = session.get(url, headers=headers, stream=True)
    resp.raise_for_status()
    rows: List[List[Any]] = []
    reader = None
    count = 0
    for raw in resp.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        line = raw
        if reader is None:
            # build initial reader with header
            reader = csv.reader([line])
            header = next(reader)
            rows.append(header)
            continue
        # parse regular row
        row_reader = csv.reader([line])
        row = next(row_reader)
        rows.append(row)
        count += 1
        if count >= nrows:
            break
    return rows
