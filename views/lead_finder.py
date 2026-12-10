import pandas as pd
import streamlit as st

from lib import db, places, ui
from lib.pipeline import haversine_miles

f, touches, settings = ui.load()
app = settings["app"]

st.title("Lead finder")
st.caption("Search Google Maps by category and town, then add the firms you want. Duplicates are flagged.")

api_key = ui.secret("google", "places_api_key")
if not api_key:
    st.info("Add a Google Places API key to secrets ([google] places_api_key) to search. See the README.")
    st.stop()

if not ui.home(settings):
    st.info("Add your home latitude and longitude on the Settings page first; searches are centered there.")
    st.stop()
home_lat, home_lon = ui.home(settings)

with st.form("search"):
    c1, c2, c3 = st.columns([3, 2, 1])
    category = c1.text_input("What", placeholder="title company, estate planning attorney, insurance agency")
    town = c2.selectbox("Near", ["Home"] + [t for t in db.options("town") if t != "Other"])
    radius = c3.number_input("Radius (mi)", 1, 25, 10)
    go = st.form_submit_button("Search", type="primary")

if go and category:
    q = category if town == "Home" else f"{category} in {town}, FL"
    with st.spinner("Searching Google Maps..."):
        try:
            res = places.search(api_key, q, home_lat, home_lon, radius_m=radius * 1609)
        except places.PlacesError as e:
            st.error(str(e))
            res = []
    st.session_state["lf_results"] = res

res = st.session_state.get("lf_results")
if res:
    df = pd.DataFrame(res).drop_duplicates("place_id")
    df["miles"] = df.apply(lambda r: haversine_miles(home_lat, home_lon, r["lat"], r["lon"]), axis=1)
    df = df[df["miles"] <= radius + 1]
    known_ids = set(f["place_id"].dropna())
    known_phones = {places.normalize_phone(p) for p in f["phone"].dropna()}
    known_sites = {places.normalize_site(s) for s in f["website"].dropna()} - {""}
    known_names = set(f["name"].str.lower())

    def dup(r):
        if r["place_id"] in known_ids or r["name"].lower() in known_names:
            return "In pipeline"
        if places.normalize_phone(r["phone"]) and places.normalize_phone(r["phone"]) in known_phones:
            return "Same phone"
        if places.normalize_site(r["website"]) and places.normalize_site(r["website"]) in known_sites:
            return "Same website"
        return ""

    df["duplicate"] = df.apply(dup, axis=1)
    df.insert(0, "add", False)
    st.caption(f"{len(df)} results within {radius} miles · {int((df['duplicate'] != '').sum())} already known")
    seg_opts = settings["segments"]["name"].tolist()
    segment = st.selectbox("Segment for the firms you add", seg_opts)
    edited = st.data_editor(
        df.sort_values("miles")[["add", "name", "town", "miles", "phone", "website", "type", "duplicate",
                                 "address", "lat", "lon", "place_id"]],
        hide_index=True, width="stretch",
        disabled=["name", "town", "miles", "phone", "website", "type", "duplicate", "address"],
        column_config={
            "add": st.column_config.CheckboxColumn("Add"),
            "website": st.column_config.LinkColumn("Website"),
            "miles": st.column_config.NumberColumn("Miles", format="%.1f"),
            "lat": None, "lon": None, "place_id": None,
        },
        key="lf_editor",
    )
    picked = edited[edited["add"] & (edited["duplicate"] == "")]
    if st.button(f"Add {len(picked)} firm{'s' if len(picked) != 1 else ''} to the pipeline",
                 type="primary", disabled=picked.empty):
        towns = set(db.options("town"))
        for _, r in picked.iterrows():
            db.add_firm({
                "name": r["name"], "segment": segment,
                "town": r["town"] if r["town"] in towns else "Other",
                "phone": r["phone"], "website": r["website"], "address": r["address"],
                "lat": r["lat"], "lon": r["lon"], "miles_from_home": r["miles"],
                "place_id": r["place_id"], "source": "Google Maps", "date_added": ui.today(),
            })
        st.toast(f"Added {len(picked)} firms. They show up on Today right away; set a start date on the Pipeline table to space them out.")
        st.session_state.pop("lf_results", None)
        st.rerun()
