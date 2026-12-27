"""Notebook-facing helpers for interactive exploration.

Provide simple NLTK-like textual traversal helpers for organizations -> datasets -> resources.
These implementations are intentionally lightweight and call existing package helpers where available.
"""
import re
from typing import Optional, List, Dict, Union

import requests

from .organizations import organizations
from .get_org_resources import get_org_resources

SEARCH_PROMPT = "Type a number, a word to search, or q to quit: "
PICK_PROMPT = "Type a number, or q to quit: "


def _print_menu(title: str, items: List[Dict[str, str]]) -> None:
    print(title)
    print("-" * len(title))
    for i, item in enumerate(items, start=1):
        # Show index, short title and counts if available
        label = item.get("title") or item.get("name") or item.get("dataset_id") or item.get("id")
        count = item.get("dataset_count") or item.get("resource_count") or ""
        if count:
            print(f" {i}) {label} ({count} dataset{'' if count == 1 else 's'})")
        else:
            print(f" {i}) {label}")


def _ask(prompt: str, count: int, words: bool = True) -> Union[int, str, None]:
    """Prompt until the answer is usable.

    Returns a list index, the typed words (only if `words`), or None to quit.
    """
    while True:
        choice = input(prompt).strip()
        if choice.lower() in ("q", "quit"):
            return None
        if re.fullmatch(r"-?[0-9]+", choice):
            if 1 <= int(choice) <= count:
                return int(choice) - 1
        elif choice and words:
            return choice
        if choice:
            print(f"{choice} is not on the list")


def _organization_items(query: Optional[str], limit: int, **options) -> List[Dict]:
    res = organizations(search=query, size=limit, **options)
    if res is None:
        error = requests.RequestException("the platform did not return the organization list")
        error.reported = True  # organizations() has already said why
        raise error
    items = []
    for o in res.get("content", []):
        items.append({"organization_id": o.get("publisherID") or o.get("id"), "title": o.get("nameEn") or o.get("name"), "dataset_count": o.get("numberOfDatasets") or o.get("datasetsCount")})
    return items


def _no_organizations(query: Optional[str]) -> str:
    if not query:
        return "The platform listed no organizations."
    return f"No organizations match '{query}'. Try a broader word."


def _pick_organization(query: Optional[str], limit: int) -> Optional[str]:
    """Show organizations until one is picked by number; words search again."""
    items = _organization_items(query, limit, show_table=False)
    if not items:
        print(_no_organizations(query))
        return None
    _print_menu("Organizations", items)
    while True:
        answer = _ask(SEARCH_PROMPT, len(items))
        if answer is None:
            return None
        if isinstance(answer, int):
            return items[answer]["organization_id"]
        found = _organization_items(answer, limit, show_table=False)
        if found:
            items = found
            _print_menu("Organizations", items)
        else:
            print(_no_organizations(answer))


def browse_organizations(query: Optional[str] = None, limit: int = 20, interactive: bool = True) -> List[Dict]:
    """List organizations. In interactive mode prompt the user to select one and return the UUID.

    Returns list of org dicts when interactive=False; returns selected organization_id (str),
    or None on quit or no result, when interactive=True.
    """
    if not interactive:
        return _organization_items(query, limit)

    return _pick_organization(query, limit)


def _show_datasets(items: List[Dict], limit: int, matching: str = "") -> List[Dict]:
    """Print the total and the first `limit` datasets; return the ones shown."""
    total = len(items)
    line = f"{total} dataset{'' if total == 1 else 's'}"
    if matching:
        line += f" {'matches' if total == 1 else 'match'} '{matching}'"
    if total > limit:
        line += f", showing the first {limit}"
    print(line)
    _print_menu("Datasets", items[:limit])
    return items[:limit]


def _pick_dataset(items: List[Dict], limit: int) -> Optional[str]:
    """Show datasets until one is picked by number; words narrow the full list by title."""
    if not items:
        print("This organization has no datasets.")
        return None
    # The portal returns a different order on every call, and titles with stray spaces.
    items = [dict(item, title=" ".join(item["title"].split())) for item in items]
    items.sort(key=lambda item: (item["title"].lower(), item["dataset_id"]))
    shown = _show_datasets(items, limit)
    while True:
        answer = _ask(SEARCH_PROMPT, len(shown))
        if answer is None:
            return None
        if isinstance(answer, int):
            return shown[answer]["dataset_id"]
        wanted = answer.lower().split()
        matches = [item for item in items if all(word in item["title"].lower() for word in wanted)]
        if matches:
            shown = _show_datasets(matches, limit, answer)
        else:
            print(f"No datasets match '{answer}'. Try a broader word.")


def browse_datasets(organization_id: str, query: Optional[str] = None, limit: int = 20, interactive: bool = True) -> List[Dict]:
    """List datasets for an organization. Interactive mode returns selected dataset_id, or None."""
    data = get_org_resources(org_id=organization_id)
    if not data:
        return None if interactive else []
    titles = data.get("dataset_titles", {})
    items = [{"dataset_id": did, "title": titles.get(did, did), "resource_count": None} for did in data.get("dataset_ids", [])]

    if not interactive:
        return items[:limit]

    return _pick_dataset(items, limit)


def list_resources(dataset_id: str) -> List[Dict]:
    """Return resource metadata for the dataset. Placeholder implementation returns resource UUIDs derived from dataset_id."""
    # Placeholder: return synthetic resources until API mapping implemented
    return [{"resource_id": f"{dataset_id}-r1", "name": "resource1.csv", "url": "", "format": "csv"}, {"resource_id": f"{dataset_id}-r2", "name": "resource2.csv", "url": "", "format": "csv"}]


def select_and_sample(organization_id: Optional[str] = None, dataset_id: Optional[str] = None, resource_id: Optional[str] = None, sample_size: int = 100, interactive: bool = True):
    """Guide selection from org -> dataset -> resource and return resource metadata and a sample placeholder.

    Currently returns resource metadata and None for sample (sampling implemented in downloader.sample_and_load).
    """
    # Determine organization
    if organization_id is None and interactive:
        organization_id = browse_organizations(interactive=True)
        if organization_id is None:
            return None, None
    if dataset_id is None and interactive:
        dataset_id = browse_datasets(organization_id, interactive=True)
        if dataset_id is None:
            return None, None
    if resource_id is None and interactive:
        resources = list_resources(dataset_id)
        _print_menu("Resources", resources)
        index = _ask(PICK_PROMPT, len(resources), words=False)
        if index is None:
            return None, None
        resource_id = resources[index]["resource_id"]

    # Return metadata
    resource_meta = {"resource_id": resource_id}
    # Sample loading delegated to downloader.sample_and_load; return None here
    return resource_meta, None


def download_ui(organization_id: Optional[str] = None, dataset_id: Optional[str] = None, dest: str = '.', sample_size: int = 0, interactive: bool = True):
    """Notebook convenience wrapper that currently delegates to downloader.fetch_and_load.

    Returns (manifest, previews) where previews is a dict mapping resource_id -> None/placeholder.
    """
    # Delegate to downloader.fetch_and_load; keep simple for now
    from . import downloader

    manifest, data_map = downloader.fetch_and_load(organization_id=organization_id, dataset_id=dataset_id, dest=dest, sample_size=sample_size, interactive=interactive)
    # For notebook display return small previews map (data_map)
    return manifest, data_map
