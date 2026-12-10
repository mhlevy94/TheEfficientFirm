"""Build and refresh the prospect list from Google Places.

Pure functions (no Streamlit, no database) so they can be tested with recorded search results.
`search` is injected: in the app it is lib.places.search with the API key bound.
"""
from __future__ import annotations

import datetime as dt
from typing import Callable, Iterable

import pandas as pd

from lib.pipeline import haversine_miles
from lib.places import QuotaExceeded, normalize_phone, normalize_site

SearchFn = Callable[[str, float, float, float], list[dict]]

# Review volume is the only size signal Places gives; these bands are a rough first pass.
SIZE_THRESHOLDS = [(30, "1-3"), (150, "4-10"), (500, "11-25")]
LARGEST_BAND = "26-50"


def size_band(review_count: int | None) -> str:
    n = int(review_count or 0)
    for limit, band in SIZE_THRESHOLDS:
        if n < limit:
            return band
    return LARGEST_BAND


def default_start(today: dt.date) -> dt.date:
    """Next Tuesday; if that lands in the holiday lull (Dec 15 - Jan 2), the first Tuesday of January."""
    d = today + dt.timedelta(days=(1 - today.weekday()) % 7 or 7)
    if (d.month == 12 and d.day >= 15) or (d.month == 1 and d.day <= 2):
        jan = dt.date(d.year + (1 if d.month == 12 else 0), 1, 3)
        d = jan + dt.timedelta(days=(1 - jan.weekday()) % 7)
    return d


def find_candidates(
    search: SearchFn,
    searches: Iterable[tuple[str, str]],
    towns: Iterable[str],
    home: tuple[float, float],
    radius_mi: float,
    exclude_keywords: Iterable[str] = (),
    known: dict | None = None,
    progress: Callable[[float, str], None] | None = None,
    cache: dict | None = None,
) -> pd.DataFrame:
    """Run every saved search in every town, keep firms within the radius, drop chains and duplicates.

    searches: (query, segment) pairs in priority order; a firm found by several keeps the first segment.
    known: {"place_ids": set, "names": set, "phones": set, "sites": set} already in the pipeline.
    cache: search text -> results from earlier runs, reused instead of calling Google again.

    If Google's request quota runs out partway, the firms found so far are returned and
    df.attrs["stopped"] = {"done": n, "total": N, "at": search text} says where it stopped.
    """
    searches, towns = list(searches), [t for t in towns if t] or [""]
    excl = [k.strip().lower() for k in exclude_keywords if k and k.strip()]
    known = known or {}
    k_ids, k_names = set(known.get("place_ids", ())), {n.lower() for n in known.get("names", ())}
    k_phones, k_sites = set(known.get("phones", ())) - {""}, set(known.get("sites", ())) - {""}

    found: dict[str, dict] = {}
    seen_phones: set[str] = set()
    seen_sites: set[str] = set()
    total = max(len(searches) * len(towns), 1)
    step = 0
    stopped = None
    cache = cache if cache is not None else {}
    jobs = [(q, seg, t) for q, seg in searches for t in towns]
    for query, segment, town in jobs:
        step += 1
        text = f"{query} in {town}, FL" if town else query
        if progress:
            progress(step / total, text)
        if text in cache:
            results = cache[text]
        else:
            try:
                results = search(text, home[0], home[1], radius_mi * 1609)
            except QuotaExceeded:
                stopped = {"done": step - 1, "total": total, "at": text}
                break
            cache[text] = results
        for p in results:
            pid, name = p.get("place_id"), (p.get("name") or "").strip()
            if not pid or not name or pid in found or pid in k_ids or name.lower() in k_names:
                continue
            if p.get("lat") is None or p.get("lon") is None:
                continue
            miles = haversine_miles(home[0], home[1], p["lat"], p["lon"])
            if miles > radius_mi:
                continue
            if any(k in name.lower() for k in excl):
                continue
            ph, site = normalize_phone(p.get("phone")), normalize_site(p.get("website"))
            if (ph and (ph in k_phones or ph in seen_phones)) or (site and (site in k_sites or site in seen_sites)):
                continue
            if ph:
                seen_phones.add(ph)
            if site:
                seen_sites.add(site)
            found[pid] = {
                "name": name, "segment": segment, "town": p.get("town"), "address": p.get("address"),
                "lat": p["lat"], "lon": p["lon"], "miles_from_home": miles, "phone": p.get("phone"),
                "website": p.get("website"), "place_id": pid,
                "staff_size": size_band(p.get("review_count")), "source": "Google Maps",
                "research_notes": "Staff size is a first-pass estimate from public client volume.",
            }
    cols = ["name", "segment", "town", "address", "lat", "lon", "miles_from_home", "phone", "website",
            "place_id", "staff_size", "source", "research_notes"]
    df = pd.DataFrame(list(found.values()), columns=cols)
    df.attrs["stopped"] = stopped
    return df


def schedule(
    df: pd.DataFrame,
    fit: dict[str, int],
    band_value: dict[str, float],
    start: dt.date,
    per_week: int = 25,
    hold_segments: Iterable[str] = ("CPA and bookkeeping",),
    existing_clients: Iterable[str] = (),
) -> pd.DataFrame:
    """Order firms by opportunity and give each a sequence start date, `per_week` per week.

    Held segments (CPAs) whose start would fall in tax season (Jan 1 - Apr 15) move to the
    Tuesday after April 15. Firms whose name contains an existing client's name are marked Won.
    """
    out = df.copy()
    if out.empty:
        out["stage"] = []
        out["next_action_date"] = []
        return out
    clients = [c.strip().lower() for c in existing_clients if c and c.strip()]
    is_client = out["name"].str.lower().apply(lambda n: any(c in n for c in clients))
    out["stage"] = "Prospect"
    out.loc[is_client, ["stage", "source"]] = ["Won", "Existing client"]

    out["_fit"] = out["segment"].map(fit).fillna(1)
    out["_value"] = out["staff_size"].map(band_value).fillna(0) * out["_fit"] / 3
    held = out["segment"].isin(list(hold_segments))
    out = out.sort_values(["_fit", "_value", "miles_from_home"], ascending=[False, False, True])

    dates: list = []
    n = 0
    for idx, r in out.iterrows():
        if r["stage"] == "Won":
            dates.append(None)
            continue
        d = start + dt.timedelta(weeks=n // max(per_week, 1))
        n += 1
        if held.loc[idx]:
            d = tax_season_hold(d) or d
        dates.append(d)
    out["next_action_date"] = dates
    return out.drop(columns=["_fit", "_value"]).reset_index(drop=True)


def tax_season_hold(d: dt.date) -> dt.date | None:
    """If d falls in tax season (Jan 1 - Apr 15), the Tuesday after April 15; otherwise None."""
    apr15 = dt.date(d.year, 4, 15)
    if d > apr15:
        return None
    d = apr15 + dt.timedelta(days=1)
    return d + dt.timedelta(days=(1 - d.weekday()) % 7)
