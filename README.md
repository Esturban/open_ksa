# open-ksa

Find, download and read Saudi Arabia's open data from your terminal or from Python. It is free, and you
do not need an account.

![A terminal installs open-ksa, downloads a Ministry of Tourism file and the result becomes a chart of spending by region](https://raw.githubusercontent.com/Esturban/open_ksa/master/docs/demo.gif)

## Start here

```bash
pip install open-ksa
open-ksa browse --query tourism
```

Then type `1` for the Ministry of Tourism, a word such as `occupancy` to find a dataset, and the number
of the one you want. The files are saved in a new folder where you ran the command, and the first rows
are shown.

You need Python 3.9.1 or newer. If the platform turns a request away, wait a few minutes and run it again.

It works from inside Saudi Arabia. From other countries, the platform may not answer.

## Questions you could answer

| Question | Dataset | Publisher |
|---|---|---|
| Which month are hotels emptiest? | `bb7ac0d6-845f-4090-954b-333cc64f5233` | Ministry of Tourism |
| Which airports get flights away on time? | `ac26d620-c9bb-423a-8de0-6a0cc3c35a5c` | General Authority of Civil Aviation |
| Which month do cinemas earn the most? | `31503a12-0dcf-41cb-a3d3-3a06d2ec0202` | Ministry of Culture |
| Which day of Ramadan has the fewest Umrah permits? | `b83df96a-a2aa-47ca-84d0-4563e159cd2e` | Ministry of Hajj and Umrah |

Get any of them with its ID:

```bash
open-ksa download --dataset-id bb7ac0d6-845f-4090-954b-333cc64f5233
```

Two questions already answered, as interactive charts:

- [Which Saudi region is the main destination for tourist spending?](https://esturban.github.io/open_ksa/analyses/tourism-spending.html) ([script](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/tourism-spending.py))
- [Are eviction requests rising in Saudi Arabia?](https://esturban.github.io/open_ksa/analyses/eviction-requests.html) ([script](https://github.com/Esturban/open_ksa/blob/master/docs/analyses/eviction-requests.py))

![Bar chart of 2025 spending by visitors from abroad by main destination region: 85 of every 100 riyals are on trips mainly to Makkah region](https://raw.githubusercontent.com/Esturban/open_ksa/master/docs/analyses/tourism-spending.png)

To rebuild a chart from the latest files, clone the repository and run these from its root:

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
5. Follow the [Code of Conduct](https://github.com/Esturban/open_ksa/blob/master/CODE_OF_CONDUCT.md).

## License

This project is licensed under the terms of the MIT License. See the [LICENSE](https://github.com/Esturban/open_ksa/blob/master/LICENSE) file for details.