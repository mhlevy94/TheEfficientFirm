import urllib.parse

import pandas as pd
import pydeck as pdk
import streamlit as st

from lib import db, ui

f, touches, settings = ui.load()
app = settings["app"]
today = ui.today()

st.title("Drop-in map")
st.caption("Plan a drop-in route: pick a town and see who is due a visit.")

STAGE_COLORS = {
    "Prospect": [120, 144, 156], "Contacted": [31, 56, 100], "Conversation": [255, 160, 0],
    "Discovery": [230, 81, 0], "Proposal": [142, 36, 170], "Won": [46, 125, 50],
    "Lost": [189, 189, 189], "Nurture": [96, 125, 139],
}

c1, c2, c3 = st.columns([2, 2, 2])
mode = c1.radio("Show", ["Due a drop-in", "Due in the next 7 days", "Everything open"], horizontal=False, help="Due a drop-in = firms whose next sequence step is the Day 8 drop-in, due within a week.")
towns = c2.multiselect("Towns", sorted(f["town"].dropna().unique()), help="Plan one town per afternoon, as in the weekly rhythm.")
stages = c3.multiselect("Stages", db.options("stage"), default=[s for s in db.options("stage") if s not in ("Lost",)])

m = f[f["lat"].notna() & f["stage"].isin(stages)].copy()
if towns:
    m = m[m["town"].isin(towns)]
if mode == "Due a drop-in":
    m = m[(m["next_channel"] == "Drop-in") & m["due"].apply(lambda d: d is not None and pd.notna(d) and d <= today + pd.Timedelta(days=7))]
elif mode == "Due in the next 7 days":
    m = m[m["due"].apply(lambda d: d is not None and pd.notna(d) and d <= today + pd.Timedelta(days=7))]

m["color"] = m["stage"].map(STAGE_COLORS).apply(lambda c: c if isinstance(c, list) else [120, 120, 120])
m["due_s"] = m["due"].map(ui.date_str)
m["value_s"] = m["weighted_value"].map(ui.money)
m["radius"] = 60 + m["weighted_value"].fillna(1500) / 60

h = ui.home(settings)
home = pd.DataFrame([{"lat": h[0], "lon": h[1], "name": "Home"}] if h else [], columns=["lat", "lon", "name"])
layers = [
    pdk.Layer("ScatterplotLayer", m, get_position="[lon, lat]", get_fill_color="color",
              get_radius="radius", pickable=True, opacity=0.85, stroked=True,
              get_line_color=[255, 255, 255], line_width_min_pixels=1),
    pdk.Layer("ScatterplotLayer", home, get_position="[lon, lat]", get_fill_color=[220, 38, 38],
              get_radius=140, pickable=True),
]
center_lat = m["lat"].mean() if len(m) else (h[0] if h else 26.27)
center_lon = m["lon"].mean() if len(m) else (h[1] if h else -80.2)
st.pydeck_chart(pdk.Deck(
    layers=layers,
    initial_view_state=pdk.ViewState(latitude=center_lat, longitude=center_lon, zoom=11),
    tooltip={"html": "<b>{name}</b><br/>{stage} · {town}<br/>Due {due_s}<br/>{value_s}"},
    map_style=None,
))
st.caption(" · ".join(f"{s}" for s in STAGE_COLORS) + " · red dot = home · bigger dot = bigger opportunity")

if len(m):
    route = m.sort_values("miles_from_home")
    st.subheader(f"{len(route)} stops, nearest first")
    st.dataframe(
        route[["name", "town", "stage", "do_next", "due", "miles_from_home", "address"]].rename(columns={
            "name": "Firm", "town": "Town", "stage": "Stage", "do_next": "Do next", "due": "Due",
            "miles_from_home": "Miles", "address": "Address"}),
        hide_index=True, width="stretch",
        column_config={"Due": st.column_config.DateColumn(format="ddd M/D")},
    )
    stops = route["address"].dropna().tolist()[:9]  # Google Maps allows 9 waypoints in a link
    if stops and app.get("home_address"):
        origin = urllib.parse.quote(app.get("home_address", ""))
        url = (
            "https://www.google.com/maps/dir/?api=1&origin=" + origin
            + "&destination=" + origin
            + "&waypoints=" + urllib.parse.quote("|".join(stops))
            + "&travelmode=driving"
        )
        st.link_button(f"Open a route for the first {len(stops)} stops in Google Maps", url)
else:
    st.info("Nothing matches. Try another filter.")
