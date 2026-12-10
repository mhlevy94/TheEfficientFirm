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

# ---------- refresh the whole list from the saved searches ----------
with st.container(border=True):
    from lib import list_builder

    n_searches = int(settings["lead_searches"]["active"].sum()) if len(settings["lead_searches"]) else 0
    n_towns = len(settings["lists"].get("search_town", []))
    st.markdown(f"**Refresh from saved searches** · {n_searches} searches x {n_towns} towns "
                "(edit them on Settings > Lead sources)")
    r1, r2, r3 = st.columns(3)
    rr = r1.number_input("Radius (miles)", 1, 25, int(float(app.get("search_radius_mi") or 10)), key="rr", help="Only firms within this many straight-line miles of home are kept.")
    per_week = r2.number_input("New firms per week", 5, 100, int(float(app.get("weekly_new_starts") or 25)), key="pw", help="How many new firms start the sequence each week. Matches the weekly target of 25 by default.")
    start = r3.date_input("Start new firms on", list_builder.next_open_week(ui.today()), format="MM/DD/YYYY", help="First week for the new batch. Defaults to the week after your last scheduled start, so you never get two batches at once.")
    if st.button("Find new firms", type="primary", help="Runs every saved search in every search town on Google Maps and shows firms you don't have yet. Nothing is added until you confirm."):
        try:
            st.session_state["refresh"] = list_builder.find(settings, float(rr), int(app.get("places_pages_per_search") or 1))
        except places.PlacesError as e:
            st.error(str(e))
    new = st.session_state.get("refresh")
    if new is not None:
        if new.empty:
            st.success("No new firms: everything the saved searches find is already in your pipeline.")
        else:
            st.caption(f"{len(new)} firms not yet in your pipeline")
            st.dataframe(new[["name", "segment", "town", "miles_from_home", "staff_size", "phone", "website"]],
                         hide_index=True, width="stretch")
            if st.button(f"Add all {len(new)} and schedule them", help="Adds them as Prospects, best opportunities first, N per week from the start date. CPAs are held until after April 15."):
                n = list_builder.save(settings, new, start, int(per_week), [], ui.today())
                st.session_state.pop("refresh", None)
                st.toast(f"Added {n} firms")
                st.rerun()

st.subheader("One-off search")
with st.form("search"):
    c1, c2, c3 = st.columns([3, 2, 1])
    category = c1.text_input("What", placeholder="title company, estate planning attorney, insurance agency", help="Any kind of business, as you'd type it into Google Maps.")
    town = c2.selectbox("Near", ["Home"] + [t for t in db.options("town") if t != "Other"], help="Center of the search. Home uses your address from Settings.")
    radius = c3.number_input("Radius (mi)", 1, 25, 10, help="Results farther than this from home are dropped.")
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
    segment = st.selectbox("Segment for the firms you add", seg_opts, help="Sets their fit score and how the sequence talks to them.")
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
