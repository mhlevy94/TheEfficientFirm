"""Streamlit wrapper that builds or refreshes the prospect list from Google Places."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from lib import db, places
from lib.prospecting import default_start, find_candidates, schedule


def places_key() -> str | None:
    try:
        return st.secrets["google"]["places_api_key"]
    except Exception:
        return None


def next_open_week(today: dt.date) -> dt.date:
    """For refreshes: start new firms the week after the latest scheduled first email."""
    f = db.read_sql(
        "select max(f.next_action_date) as d from firms f "
        "where f.stage = 'Prospect' and not exists (select 1 from touches t where t.firm_id = f.id)"
    )
    latest = f["d"].iloc[0] if len(f) else None
    start = default_start(today)
    if latest is not None and not pd.isna(latest):
        latest = pd.to_datetime(latest).date()
        if latest >= start:
            start = latest + dt.timedelta(weeks=1)
    return start


def find(settings: dict, radius_mi: float, pages: int) -> pd.DataFrame:
    """Run the saved searches in each search town and return new candidates (not yet saved)."""
    key = places_key()
    app = settings["app"]
    home = (float(app["home_lat"]), float(app["home_lon"]))
    s = settings["lead_searches"]
    s = s[s["active"]] if "active" in s else s
    searches = list(zip(s["query"], s["segment"]))
    towns = settings["lists"].get("search_town", [])
    exclude = settings["lists"].get("exclude_keyword", [])

    bar = st.progress(0.0, text="Searching Google Maps...")

    def run(text, lat, lon, radius_m):
        return places.search(key, text, lat, lon, radius_m=radius_m, max_pages=pages)

    df = find_candidates(
        run, searches, towns, home, radius_mi, exclude, known=db.known_firms(),
        progress=lambda frac, text: bar.progress(min(frac, 1.0), text=f"Searching: {text}"),
    )
    bar.empty()
    return df


def save(settings: dict, df: pd.DataFrame, start: dt.date, per_week: int,
         existing_clients: list[str], today: dt.date) -> int:
    fit = dict(zip(settings["segments"]["name"], settings["segments"]["fit"]))
    value = dict(zip(settings["size_bands"]["band"], settings["size_bands"]["est_value"].astype(float)))
    sched = schedule(df, fit, value, start, per_week, existing_clients=existing_clients)
    sched["date_added"] = today
    return db.add_firms(sched.to_dict("records"))
