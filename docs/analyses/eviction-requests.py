"""Are eviction requests rising in Saudi Arabia?

From the repository root:  pip install .
Then, from any folder:     python path/to/docs/analyses/eviction-requests.py
Downloads seven quarterly Ministry of Justice files (one row per request) and writes
eviction-requests.html next to this script.
"""

import datetime as dt

from common import read_dataset, require, slow_down, source_links, write_page

TITLE = "Total number of incoming enforcing request for eviction in "
# (year, quarter): (dataset id, title on the platform)
QUARTERS = {
    (2025, 1): ("a2337556-ba2b-4cab-ad4e-be40bb78c441",
                "Total number of incoming enforcing requests for eviction in 2025 Q1"),
    (2025, 2): ("b0cd18f5-9b32-42ce-af31-712ea8412b55", TITLE + "Q2 2025"),
    (2025, 3): ("46220089-571c-4ad3-970a-7a1b2e964fea", TITLE + "Q3 2025"),
    (2025, 4): ("8f078689-3721-4e0b-a85b-7411e56f0028", TITLE + "Q4 2025"),
    (2026, 1): ("f553239d-e837-4410-8197-434f0c5075e0", TITLE + "Q1 2026"),
    (2026, 2): ("b14506e3-7fc8-4026-ae36-ebf37abc89a6", TITLE + "Q2 2026"),
    (2026, 3): ("dcf125e6-aabe-4ecc-8c3d-4ddc28bf1c0a", TITLE + "Q3 2026"),
}
REGION, CITY, KIND = "المنطقة", "المدينة", "نوع السند التنفيذي"
DATE, HIJRI, REFERENCE = "تاريخ الطلب ميلادي", "تاريخ الطلب هجري", "الرقم المرجعي"
EVICTION = {"اخلاء", "الاخلاء"}  # spelled both ways across the files
REGIONS = {
    "منطقة الرياض": "Riyadh",
    "منطقة مكة المكرمه": "Makkah",
    "منطقة الشرقية": "Eastern Province",
    "منطقة المدينة المنوره": "Madinah",
    "منطقة القصيم": "Qassim",
    "منطقة عسير": "Asir",
    "منطقة جازان": "Jazan",
    "منطقة تبوك": "Tabuk",
    "منطقة حائل": "Hail",
    "منطقة الجوف": "Al Jawf",
    "منطقة نجران": "Najran",
    "منطقة الحدود الشمالية": "Northern Borders",
    "منطقة الباحة": "Al Bahah",
}


def load():
    """Read every quarter; return the region of each request and the date of each request."""
    quarters, dates, seen, downloaded = {}, [], set(), []
    for (year, quarter), (dataset_id, _) in QUARTERS.items():
        rows, day = read_dataset(dataset_id, [REGION, CITY, KIND, DATE, HIJRI, REFERENCE])
        downloaded.append(day)
        for row in rows:
            date = dt.datetime.strptime(row[DATE], "%Y/%m/%d").date()
            inside = date.year == year and (date.month - 1) // 3 + 1 == quarter
            require(inside, f"{date} is outside Q{quarter} {year}")
            require(row[KIND] in EVICTION, f"not an eviction request: {row[KIND]}")
            require(row[REFERENCE] not in seen, f"request listed twice: {row[REFERENCE]}")
            seen.add(row[REFERENCE])
            dates.append(date)
        months = {date.month for date in dates[-len(rows):]}
        expected = set(range(3 * quarter - 2, 3 * quarter + 1))
        require(months == expected, f"Q{quarter} {year} has requests for months {sorted(months)}, "
                                    f"not all of {sorted(expected)}")
        quarters[(year, quarter)] = [REGIONS[row[REGION]] for row in rows]
    return quarters, dates, max(downloaded)


def per_working_day(dates, year, quarter):
    """Requests per Sunday-to-Thursday date that has at least one request."""
    days = [d for d in dates if (d.year, (d.month - 1) // 3 + 1) == (year, quarter)]
    working = [d for d in days if d.weekday() not in (4, 5)]
    return len(working) / len(set(working))


def view(counts, place):
    """One bar per quarter for one region (or the whole country)."""
    items = []
    for (year, quarter), count in counts.items():
        detail = [f"{count:,} requests filed"]
        before = counts.get((year - 1, quarter))
        if before:
            change = 100 * (count - before) / before
            word = "more" if change >= 0 else "fewer"
            detail.append(f"{abs(change):.1f}% {word} than Q{quarter} {year - 1}")
        label = f"Q{quarter} {year}"
        text = f"{count / 1000:.1f}k" if count >= 1000 else str(count)
        items.append({"label": label, "value": count, "text": text, "detail": detail,
                      "short": f"Q{quarter} ’{year % 100}"})
    return {"unit": f"Eviction enforcement requests per quarter, {place}", "items": items}


def main():
    slow_down()
    quarters, dates, downloaded = load()
    first, last = min(dates), max(dates)
    weekend = 100 * sum(date.weekday() in (4, 5) for date in dates) / len(dates)
    everything = [region for rows in quarters.values() for region in rows]
    per_day = len(everything) / ((last - first).days + 1)
    national = {key: len(rows) for key, rows in quarters.items()}
    changes = [national[(2026, q)] / national[(2025, q)] - 1 for q in (1, 2, 3)]
    require(min(changes) < 0 < max(changes), "there is now a steady trend: rewrite the headline")
    names = sorted(REGIONS.values(), key=lambda name: -everything.count(name))
    views = {"0": view(national, "all of Saudi Arabia")}
    for i, name in enumerate(names, start=1):
        views[str(i)] = view({key: rows.count(name) for key, rows in quarters.items()}, name)
    before, after = [per_working_day(dates, year, 2) for year in (2025, 2026)]
    require(abs(after / before - 1) < 0.02, "Q2 per working day has moved: rewrite the note")
    top_two = 100 * sum(everything.count(name) for name in names[:2]) / len(everything)
    write_page("eviction-requests", {
        "question": "Are eviction requests rising in Saudi Arabia?",
        "headline": f"About {per_day:.0f} eviction requests a day, with no steady rise",
        "summary": "Compared with the same months of 2025, 2026 was "
                   + ", ".join(f"{abs(c):.0%} {'higher' if c > 0 else 'lower'} in Q{q}"
                               for q, c in enumerate(changes, start=1))
                   + f". {names[0]} and {names[1]} regions account for {top_two:.0f}% of requests.",
        "layout": "columns",
        "controls": [{"label": "Region", "options": ["All regions"] + names, "menu": True}],
        "views": views,
        "source": "Ministry of Justice: " + source_links(dict(QUARTERS.values())),
        "period": f"{first.day} {first:%B %Y} to {last.day} {last:%B %Y}",
        "downloaded": downloaded.isoformat(),
        "limit": "These are requests to enforce an eviction, not evictions carried out, and the "
                 f"files do not say why. Eid holidays have days with no requests and move each year, "
                 f"so part of the Q1 and Q2 changes is timing. Per working day, Q2 was about the same "
                 f"in both years: {before:.0f} requests in 2025 and {after:.0f} in 2026 (Sunday to "
                 f"Thursday dates with requests). The daily figure in the headline counts every day; "
                 f"{weekend:.0f}% of requests are dated on a Friday or Saturday.",
    })


if __name__ == "__main__":
    main()
