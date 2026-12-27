import requests
from .download_helpers import (
    UNREADABLE,
    error_reason,
    get_with_retry,
    plain_line,
    response_problem,
)
from .ssl_adapter import SingletonSession


def get_org_resources(
    org_url="https://open.data.gov.sa/data/api/organizations",
    org_id="d69f01cd-ef1b-47e4-ad23-8e58a8d5a468",
):
    session = SingletonSession.get_instance()

    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3",
        "Referer": "https://open.data.gov.sa/",
        "Accept-Language": "en-US,en;q=0.9",
    }

    # Parameters set for the organization -
    # Here, we have defined this for the saudi port authority
    # To select a different organization, please visit the following website and copy the organization ID:  https://open.data.gov.sa/en/publishers
    # By finding the organization, visiting their page and copying the organization ID from the URL
    #
    params = {"version": "-1", "organization": org_id}
    data = None
    not_found = False
    try:
        response = get_with_retry(session.get, org_url, params=params, headers=headers)
    except requests.RequestException as exc:
        problem = error_reason(exc)
    else:
        try:
            data = response.json()
        except ValueError:
            pass
        not_found = getattr(response, "status_code", None) == 404
        if not_found:
            problem = "no organization with this ID on the platform"
        else:
            problem = response_problem(response)
        if not problem and data is None:
            problem = "the platform sent an unreadable answer"
        elif not problem and not (isinstance(data, dict) and data.get("nameEn")):
            problem = "the platform did not return the organization"

    if problem:
        if not_found:
            print(f"Nothing found for organization {org_id}: {problem}")
        else:
            print(plain_line(problem) or UNREADABLE)
        return None

    return {
        "organization_name": data["nameEn"],
        "organization_id": data["id"],
        "dataset_ids": [dataset["id"] for dataset in data["datasets"]],
        "dataset_titles": {
            dataset["id"]: dataset.get("titleEn") or dataset.get("titleAr") or dataset["id"]
            for dataset in data["datasets"]
        },
    }
