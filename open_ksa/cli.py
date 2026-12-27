"""CLI entrypoints for open_ksa."""

import argparse
import os
from typing import List, Optional

import requests

from . import downloader
from . import manifest as manifest_module
from . import notebook
from .download_helpers import error_reason
from .models import DownloadManifest


def browse_cli(query: Optional[str] = None, dest: str = ".") -> Optional[DownloadManifest]:
    """Search organizations, pick a dataset, and download it -- no prior org ID needed.

    Prompts interactively at each step (organization, then dataset) using the
    existing notebook browse helpers, then downloads the pick via `download_cli`.
    Returns the resulting manifest, or None if the user quits at either step.
    """
    try:
        organization_id = notebook.browse_organizations(query=query, interactive=True)
        if not organization_id:
            return None
        dataset_id = notebook.browse_datasets(organization_id, interactive=True)
        if not dataset_id:
            return None
    except ValueError as exc:
        print(f"Invalid selection: {exc}")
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
            print("No dataset selected.")
            return 1
        return _report(manifest, args.dest)
    except requests.RequestException as exc:
        print(f"Download failed: {error_reason(exc)}")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return 1
