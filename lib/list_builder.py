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
        # Searches already run this session are reused, so a re-run after hitting Google's
        # daily limit only spends quota on the searches that didn't finish.
        cache=st.session_state.setdefault("places_cache", {}),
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


CSV_NUMERIC = ("lat", "lon", "miles_from_home", "quoted_value", "won_value")


def import_csv(settings: dict, data: bytes, start: dt.date, per_week: int, today: dt.date) -> tuple[int, int]:
    """Import firms from a CSV. Rows that already have a start date or a stage other than Prospect
    keep them; the rest are scheduled like Google Maps results. Returns (added, skipped as duplicates)."""
    import io

    from lib.pipeline import haversine_miles
    from lib.seed import FIRM_COLUMNS

    df = pd.read_csv(io.BytesIO(data), dtype=str, encoding="utf-8-sig").fillna("")
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    if "name" not in df.columns:
        raise ValueError("The CSV needs a 'name' column (the firm name).")
    df = df[[c for c in df.columns if c in FIRM_COLUMNS]].copy()
    df = df[df["name"].str.strip() != ""]
    for c in CSV_NUMERIC:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("date_added", "next_action_date", "won_date"):
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    for c in ("segment", "staff_size", "stage", "source", "next_action_date", "miles_from_home"):
        if c not in df:
            df[c] = None
    df["stage"] = df["stage"].replace("", None).fillna("Prospect")
    df["source"] = df["source"].replace("", None).fillna("Other")
    df["date_added"] = df["date_added"] if "date_added" in df else today
    df["date_added"] = df["date_added"].fillna(today) if hasattr(df["date_added"], "fillna") else today

    # Fill distance from home where the CSV has coordinates but no miles
    app = settings["app"]
    try:
        home = (float(app["home_lat"]), float(app["home_lon"]))
    except (KeyError, TypeError, ValueError):
        home = None
    if home and "lat" in df and "lon" in df:
        missing = df["miles_from_home"].isna() & df["lat"].notna() & df["lon"].notna()
        df.loc[missing, "miles_from_home"] = [
            haversine_miles(home[0], home[1], a, b) for a, b in zip(df.loc[missing, "lat"], df.loc[missing, "lon"])]

    keep = df["next_action_date"].notna() | (df["stage"] != "Prospect")
    to_schedule = df[~keep].copy()
    if len(to_schedule):
        fit = dict(zip(settings["segments"]["name"], settings["segments"]["fit"]))
        value = dict(zip(settings["size_bands"]["band"], settings["size_bands"]["est_value"].astype(float)))
        to_schedule["miles_from_home"] = to_schedule["miles_from_home"].fillna(99)
        to_schedule = schedule(to_schedule, fit, value, start, per_week)
    rows = pd.concat([df[keep], to_schedule], ignore_index=True)
    rows = rows.astype(object).where(rows.notna(), None)
    added = db.add_firms(rows.to_dict("records"))
    return added, len(rows) - added
