"""CLI entrypoints for open_ksa."""

import argparse
import csv
import os
import re
import unicodedata
from itertools import islice
from typing import List, Optional

import requests

from . import downloader
from . import manifest as manifest_module
from . import notebook
from .download_helpers import error_reason, plain_line
from .models import DownloadManifest


def browse_cli(query: Optional[str] = None, dest: str = ".") -> Optional[DownloadManifest]:
    """Search organizations, pick a dataset, and download it -- no prior org ID needed.

    Prompts interactively at each step (organization, then dataset) using the
    existing notebook browse helpers, then downloads the pick via `download_cli`.
    Returns the resulting manifest, or None if the user quits at either step.
    """
    organization_id = notebook.browse_organizations(query=query, interactive=True)
    if not organization_id:
        return None
    dataset_id = notebook.browse_datasets(organization_id, interactive=True)
    if not dataset_id:
        return None

    return download_cli(dataset_id=dataset_id, organization_id=organization_id, dest=dest)


def download_cli(dataset_id: Optional[str] = None, organization_id: Optional[str] = None, dest: str = '.', sample_size: int = 0, formats: Optional[list] = None, interactive: bool = False):
    """Execute a download via the canonical downloader and write a manifest to disk."""
    manifest, _ = downloader.fetch_and_load(
        organization_id=organization_id,
        dataset_id=dataset_id,
        dest=dest,
        sample_size=sample_size,
        formats=formats,
        interactive=interactive,
    )

    manifest_path = f"{dest.rstrip('/')}/manifest.json"
    manifest_module.write_manifest(manifest, manifest_path)
    return manifest


MAX_LISTED_FILES = 10


def _report(manifest: DownloadManifest, dest: str) -> int:
    """Say what is on disk and what failed. Returns 1 if anything failed or nothing was saved."""
    saved = 0
    for entry in manifest.entries:
        if entry.download_status in {"downloaded", "skipped"}:
            saved += 1
            if saved <= MAX_LISTED_FILES:
                print(f"Saved: {entry.local_path}")
        else:
            name = os.path.basename(entry.local_path) or entry.resource_id or f"dataset {entry.dataset_id}"
            print(f"Failed: {name}: {entry.reason}")
    if saved > MAX_LISTED_FILES:
        print(f"and {saved - MAX_LISTED_FILES} more")
    if not saved:
        why = "" if manifest.entries else " No files were found for that ID, or the platform did not answer."
        print(f"Nothing was saved to {dest}.{why}")
        return 1
    print(f"Downloaded {saved} resource(s) to {dest}")
    return 0 if saved == len(manifest.entries) else 1


PREVIEW_ROWS = 5
PREVIEW_CELL = 40


def _read_rows(path: str) -> list:
    """Header and first rows of a saved .csv or .xlsx file."""
    wanted = PREVIEW_ROWS + 1
    if path.lower().endswith(".xlsx"):
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return list(islice(book.worksheets[0].iter_rows(values_only=True), wanted))
        finally:
            book.close()
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            return list(islice(csv.reader(handle), wanted))
    except UnicodeDecodeError:  # older files use the Arabic Windows encoding
        with open(path, newline="", encoding="cp1256") as handle:
            return list(islice(csv.reader(handle), wanted))


def _cell(value) -> str:
    text = " ".join(("" if value is None else str(value)).split())
    text = "".join(char for char in text if unicodedata.category(char) != "Cc")
    return text if len(text) <= PREVIEW_CELL else text[: PREVIEW_CELL - 3] + "..."


def _table(rows: list) -> list:
    """Lines to print, without the columns that are empty in every row."""
    width = max((len(row) for row in rows), default=0)
    cells = [[_cell(row[i] if i < len(row) else None) for i in range(width)] for row in rows]
    used = [i for i in range(width) if any(row[i] for row in cells)]
    return [" | ".join(row[i] for i in used) for row in cells] if used else []


def _preview(manifest: DownloadManifest) -> None:
    """Print the first rows of one saved file, CSV before Excel. Never raises."""
    saved = [e.local_path for e in manifest.entries if e.download_status in {"downloaded", "skipped"}]
    if not saved:
        return
    for suffix in (".csv", ".xlsx"):
        for path in (p for p in saved if p.lower().endswith(suffix)):
            try:
                lines = _table(_read_rows(path))
                if lines:
                    print("\n".join([f"First rows of {os.path.basename(path)}"] + lines))
                    return
            except Exception:  # a preview must never fail a finished download
                continue
    print("No saved file can be shown here. Open it from the folder above.")


def _failure_line(exc: requests.RequestException, command: str) -> str:
    reason = error_reason(exc)
    advice = plain_line(re.sub(r"^dataset \S+: ", "", reason)) if command == "browse" else ""
    return advice or f"Download failed: {reason}"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="open-ksa",
        description="Browse and download datasets from the KSA Open Data portal.",
    )
    subparsers = parser.add_subparsers(dest="command")

    browse_parser = subparsers.add_parser(
        "browse", help="Search organizations, pick a dataset, and download it. Default command."
    )
    browse_parser.add_argument("--query", default=None, help="Search term for organizations.")
    browse_parser.add_argument("--dest", default=".", help="Directory to download into.")

    download_parser = subparsers.add_parser(
        "download", help="Download a dataset or organization directly, given a known ID."
    )
    download_parser.add_argument("--dataset-id", default=None)
    download_parser.add_argument("--organization-id", default=None)
    download_parser.add_argument("--dest", default=".")
    download_parser.add_argument("--sample-size", type=int, default=0)
    download_parser.add_argument("--formats", nargs="*", default=None, help="Restrict to these formats, e.g. csv json.")

    # `browse` is the default when no subcommand is given, so give the top-level
    # parser the same defaults as the browse subparser (argparse only populates
    # subparser-only args when that subcommand is actually selected).
    parser.set_defaults(command="browse", query=None, dest=".")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Console-script entry point for `open-ksa`. Browses by default; `download` for a known ID."""
    args = _build_parser().parse_args(argv)

    try:
        if args.command == "download":
            manifest = download_cli(
                dataset_id=args.dataset_id,
                organization_id=args.organization_id,
                dest=args.dest,
                sample_size=args.sample_size,
                formats=args.formats,
            )
            return _report(manifest, args.dest)

        # No subcommand, or explicit `browse`, both land here.
        manifest = browse_cli(query=args.query, dest=args.dest)
        if manifest is None:
            return 1
        status = _report(manifest, args.dest)
        _preview(manifest)
        return status
    except requests.RequestException as exc:
        if not getattr(exc, "reported", False):
            print(_failure_line(exc, args.command))
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 1
