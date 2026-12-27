# open-ksa

## Overview

`open-ksa` is a Python package designed to facilitate downloading and managing datasets from the Kingdom of Saudi Arabia's Open Data portal. It provides a set of utilities to fetch organization information, retrieve dataset resources, and download data files efficiently. This package is ideal for developers and data engineers looking to programmatically access and work with KSA open data.

![A terminal installs open-ksa, downloads a Ministry of Tourism file and the result becomes a chart of spending by region](https://raw.githubusercontent.com/Esturban/open_ksa/master/docs/demo.gif)

## Installation

Install the package via pip:

```bash
pip install open-ksa
```

## Why use open data

Public data lets you check a question yourself instead of relying on a guess or a headline. Each
analysis below is a short Python script that downloads the files and builds one interactive page.

- Which Saudi region is the main destination for tourist spending?
  [page](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/tourism-spending.html), [script](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/tourism-spending.py)

![Bar chart of 2025 spending by visitors from abroad by main destination region: 85 of every 100 riyals are on trips mainly to Makkah region](https://raw.githubusercontent.com/Esturban/open_ksa/master/docs/analyses/tourism-spending.png)

- Are eviction requests rising in Saudi Arabia?
  [page](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/eviction-requests.html), [script](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/eviction-requests.py)

![Column chart of eviction enforcement requests per quarter from Q1 2025 to Q3 2026, between 8,300 and 11,700, with no steady rise](https://raw.githubusercontent.com/Esturban/open_ksa/master/docs/analyses/eviction-requests.png)

GitHub shows a page as source code. To see it, clone the repository and open the `.html` file in a
browser. To rebuild it from the latest files, run these from the repository root:

```bash
pip install .
python docs/analyses/tourism-spending.py
```

## Command Line Usage

`pip install open-ksa` gives you an `open-ksa` command. You do not need to know an
organization ID up front. `browse` searches and lets you pick:

```bash
open-ksa browse --query tourism
```

Type a number to pick, or a word to search. Part of a session (lines left out are shown as `...`):

```text
Organizations
-------------
 1) ministry of tourism (267 datasets)
 2) saudi red sea authority (30 datasets)
...
Type a number, a word to search, or q to quit: 1
267 datasets, showing the first 20
...
Type a number, a word to search, or q to quit: expenditure
22 datasets match 'expenditure', showing the first 20
Datasets
--------
 1) Inbound Visitors expenditure and nights for Tourism by age gender 2025
 2) Inbound Visitors expenditure and nights for Tourism by purpose of trip 2025
...
Type a number, a word to search, or q to quit: 1
Saved: ...
Downloaded 2 resource(s) to .
First rows of Visitors expend nights Tourism age gender2025csv_d86cb405.csv
العام | نوع السياحة | الجنس | الفئة العمرية | عدد سياح المبيت | الإنفاق السياحي بالريال | عدد الليالي
2025 | الوافدة | أنثى | 0-15 | 1,628,774 | 8,222,125,987 | 33179940
...
```

Words narrow the datasets by title, and every word must be in the title. After the download, the first
rows of one saved file are shown (CSV first, then `.xlsx`; `.xls` files are not shown). Files go into
the current directory (`--dest` to choose another). Once you already know an ID, `download` skips
straight to it:

```bash
open-ksa download --dataset-id 8b0dd655-2f5b-449c-a9d6-4d279e16e54e
```

The files land in `<dest>/<organization or unknown-org>/<dataset id>/`.

If the platform refuses a file, wait a few minutes: it turns away repeated requests. It may also not
answer from outside Saudi Arabia. It did not answer from a cloud server in Canada in December 2026.

## Key Features

- Fetch organization details and metadata.
- Retrieve dataset IDs and resources for specific organizations.
- Download dataset resources with support for common file formats (CSV, XLSX, XLS).
- Manage SSL connections with a custom adapter for reliable HTTPS requests.
- Concurrent downloading with progress indication.

## Package Structure

- `organizations()`: Fetches organization information from the KSA Open Data API. Supports saving results to JSON or CSV.
- `get_org_resources(org_id=...)`: Retrieves organization name, ID, and dataset IDs for a given organization.
- `get_dataset_resource(dataset_id, ...)`: Downloads all resources for a single dataset matching allowed file extensions.
- `get_dataset_resources(dataset_ids, ...)`: Concurrently downloads resources for multiple datasets.
- `download_file(session, url, headers, file_path, resource_id, ...)`: Low-level utility to download a file with error handling.
- `SSLAdapter` and `SingletonSession`: Custom SSL adapter and singleton session for consistent HTTPS requests.

## Usage Examples

### 1. List Organizations

```python
from open_ksa import organizations

orgs = organizations()
for org in orgs['content'][:10]:
    print(org['nameEn'], org['numberOfDatasets'])
```

### 2. Download Resources for a Single Dataset

```python
from open_ksa import get_dataset_resource

dataset_id = '8b0dd655-2f5b-449c-a9d6-4d279e16e54e'  # Tourism spending by region, 2025
get_dataset_resource(dataset_id, verbose=True)
```

### 3. Download Resources for Multiple Datasets of an Organization

```python
from open_ksa import get_org_resources, get_dataset_resources

org_id = 'a9e617ff-d918-4f4d-8be1-c42b733b1143'  # King Saud University
resources = get_org_resources(org_id=org_id)
dataset_ids = resources['dataset_ids']

get_dataset_resources(dataset_ids=dataset_ids[:10],
                      output_dir=f"opendata/{resources['organization_name'].strip().replace(' ', '_').lower()}",
                      allowed_exts=['csv'],
                      verbose=False,
                      show_progress=True)
```

### 4. Full Workflow: Download All Datasets for an Organization

```python
import open_ksa as ok

def main():
    orgs = ok.organizations(search='central bank')  # 35 datasets; some publishers have over 1,000
    org_id = orgs['content'][0]['publisherID']
    resources = ok.get_org_resources(org_id=org_id)
    dataset_ids = resources['dataset_ids']

    ok.get_dataset_resources(dataset_ids=dataset_ids,
                             output_dir=f"opendata/{resources['organization_name'].strip().replace(' ', '_').lower()}")

if __name__ == "__main__":
    main()
```

## Process Flow Diagram

```mermaid
graph TD
    A[Start] --> B[Create SSL Adapter and Session]
    B --> C[Fetch Organization List]
    C --> D[Select Organization ID]
    D --> E[Fetch Dataset IDs for Organization]
    E --> F[Download Dataset Resources]
    F --> G[Save Files Locally]
    G --> H[End]
```

## Running Tests

Tests are located in the `open_ksa/tests` directory. From a fresh clone:

```bash
git clone https://github.com/Esturban/open_ksa.git && cd open_ksa
git checkout dev  # the latest changes land here first
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest open_ksa/tests
```

If you already have the repo and a virtual environment active:

```bash
pip install -e ".[dev]"
pytest open_ksa/tests
```

## Examples

See the `examples/scripts` directory for practical usage scripts:

- `1_organizations.py`: List organizations.
- `2_get_dataset_resource.py`: Download resources for a single dataset.
- `3_get_dataset_resources.py`: Download resources for multiple datasets.
- `4_org_and_resources.py`: Full workflow to download all datasets for an organization.

## Contribution

Please follow the contribution guidelines:

1. Fork the repository and create a new branch.
2. Make your changes following the coding style.
3. Submit a pull request with a detailed description.
4. Discuss changes via issues or email before implementation.
5. Follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

This project is licensed under the terms of the MIT License. See the [LICENSE](LICENSE) file for details.