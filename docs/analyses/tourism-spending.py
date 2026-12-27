"""Which Saudi region is the main destination for tourist spending?

From the repository root:  pip install .
Then, from any folder:     python path/to/docs/analyses/tourism-spending.py
Downloads two Ministry of Tourism files and writes tourism-spending.html next to this script.
"""

from common import read_dataset, require, slow_down, source_links, write_page

# dataset id: (title on the platform, value of the "type of tourism" column)
DATASETS = {
    "8b0dd655-2f5b-449c-a9d6-4d279e16e54e": (
        "Visitors expenditure and nights for Tourism by main destination regionsdestinations 2025",
        "الوافدة",  # inbound
    ),
    "5d3ebe4b-c759-4a09-a81b-22732d69308b": (
        "Visitors expenditure and nights for Tourism by main destination regions destinations 2025",
        "المحلية",  # domestic
    ),
}
YEAR, KIND, REGION, CITY = "العام", "نوع السياحة", "المنطقة", "المدينة"
TOURISTS, SPEND, NIGHTS = "عدد سياح المبيت", "الإنفاق السياحي بالريال", "عدد الليالي"
TOTAL = "الإجمالي"
REGIONS = {
    "المنطقة الشرقية": "Eastern Province",
    "منطقة الباحة": "Al Bahah",
    "منطقة الجوف": "Al Jawf",
    "منطقة الحدود الشمالية": "Northern Borders",
    "منطقة الرياض": "Riyadh",
    "منطقة القصيم": "Qassim",
    "منطقة المدينة المنوره": "Madinah",
    "منطقة تبوك": "Tabuk",
    "منطقة جازان": "Jazan",
    "منطقة حائل": "Hail",
    "منطقة عسير": "Asir",
    "منطقة مكة المكرمة": "Makkah",
    "منطقة نجران": "Najran",
}


def number(text):
    return float(text.replace(",", ""))


def by_region(dataset_id, kind):
    """Add up the city rows of one file for each region, and compare with its total row."""
    rows, downloaded = read_dataset(dataset_id, [YEAR, KIND, REGION, CITY, TOURISTS, SPEND, NIGHTS])
    totals = [row for row in rows if row[REGION] == TOTAL]
    parts = [row for row in rows if row[REGION] != TOTAL]
    require(len(totals) == 1, "expected one total row")
    require({(row[YEAR], row[KIND]) for row in parts} == {("2025", kind)}, "year or tourism type")
    require(len({(row[REGION], row[CITY]) for row in parts}) == len(parts), "duplicated city rows")
    regions = {}
    for row in parts:
        sums = regions.setdefault(REGIONS[row[REGION]], {SPEND: 0, NIGHTS: 0, TOURISTS: 0})
        for column in sums:
            sums[column] += number(row[column])
    for column, tolerance in ((TOURISTS, 0), (NIGHTS, 0), (SPEND, 0.0001)):
        added = sum(sums[column] for sums in regions.values())
        stated = number(totals[0][column])
        require(abs(added - stated) <= tolerance * stated, f"{column}: rows do not match the total")
    return regions, downloaded


def view(regions, measure, who):
    """Bars for one choice of visitors and measure, largest first."""
    total = sum(sums[SPEND] for sums in regions.values())
    items = []
    for name, sums in regions.items():
        share = 100 * sums[SPEND] / total
        per_night = sums[SPEND] / sums[NIGHTS]
        value = sums[SPEND] if measure == 0 else per_night
        billions = f"{value / 1e9:.2f}bn" if value < 1e9 else f"{value / 1e9:.1f}bn"
        text = billions if measure == 0 else f"{value:,.0f}"
        detail = [
            f"SAR {sums[SPEND] / 1e9:,.2f} billion on trips mainly here ({share:.1f}% of all)",
            f"{sums[NIGHTS] / 1e6:,.1f} million nights on those trips",
            f"SAR {per_night:,.0f} per night",
        ]
        items.append({"label": name, "value": value, "text": text, "detail": detail})
    items.sort(key=lambda item: -item["value"])
    what = "Total spending, SAR" if measure == 0 else "Spending per night, SAR"
    unit = f"{what}: {who}, by main destination region"
    return {"unit": unit, "items": items}


def main():
    slow_down()
    (inbound, date_a), (domestic, date_b) = [
        by_region(key, kind) for key, (_, kind) in DATASETS.items()
    ]
    total = sum(sums[SPEND] for sums in inbound.values())
    share = round(100 * inbound["Makkah"][SPEND] / total)
    require(share > 50, "Makkah no longer leads inbound spending: rewrite the headline")
    home = sum(sums[SPEND] for sums in domestic.values())
    top = sorted(domestic, key=lambda name: -domestic[name][SPEND])[:2]
    first, second = [(name, 100 * domestic[name][SPEND] / home) for name in top]
    views = {}
    for i, (regions, who) in enumerate(((inbound, "visitors from abroad"), (domestic, "residents"))):
        for measure in (0, 1):
            views[f"{i},{measure}"] = view(regions, measure, who)
    write_page("tourism-spending", {
        "question": "Which Saudi region is the main destination for tourist spending?",
        "headline": f"Of every 100 riyals visitors from abroad spend, {share} are on trips "
                    "mainly to Makkah region",
        "summary": f"Residents are more spread out: of every 100 riyals they spend on trips inside "
                   f"the country, {first[1]:.0f} are on trips with {first[0]} region as the main "
                   f"destination and {second[1]:.0f} with {second[0]} region. Overnight trips, 2025.",
        "layout": "rows",
        "controls": [
            {"label": "Visitors", "options": ["From abroad", "Residents"]},
            {"label": "Measure", "options": ["Total spending", "Per night"]},
        ],
        "views": views,
        "source": "Ministry of Tourism: " + source_links(
            {key: f"{title} ({who})" for (key, (title, _)), who in
             zip(DATASETS.items(), ("from abroad", "residents"))}),
        "period": "Calendar year 2025",
        "downloaded": max(date_a, date_b).isoformat(),
        "limit": "The files give totals by destination, not why people came or what they bought, "
                 "and they cover overnight tourists only, not day trips. Each tourist appears to be "
                 "counted once, at their main destination, so spending in Madinah on a Makkah trip "
                 "may appear under Makkah.",
    })


if __name__ == "__main__":
    main()
