import streamlit as st

from lib import db
from lib.seed import is_set_up, seed
from lib.ui import require_login

st.set_page_config(page_title="The Efficient Firm · Pipeline", page_icon="📈", layout="wide")
require_login()


@st.cache_data(ttl=600, show_spinner=False)
def _ready() -> bool:
    return is_set_up(db.engine())


try:
    ready = _ready()
except Exception as e:  # bad connection string, paused project, etc.
    st.title("Can't reach the database")
    st.error(f"{type(e).__name__}: {e}")
    st.caption("Check [database] url in the app's secrets (Supabase > Connect > Session pooler).")
    st.stop()

if not ready:
    import datetime as dt
    from zoneinfo import ZoneInfo

    from lib import list_builder
    from lib.prospecting import default_start

    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    st.title("Set up the database")
    st.write("Setup creates the tables and security settings, then builds your prospect list fresh from "
             "Google Maps: every saved search (law firms, title companies, insurance, CPAs and more) in each "
             "nearby town, within your radius, with national chains filtered out. Nothing comes from a file.")
    dflt = db.secret_defaults()
    if not list_builder.places_key():
        st.warning("Add your Google Places key to the app's secrets ([google] places_api_key) to build the list. "
                   "You can also set up now and build the list later from the Lead finder page.")
    with st.form("setup"):
        c1, c2, c3 = st.columns([3, 1, 1])
        home = c1.text_input("Home address (for distances and drop-in routes)", dflt.get("home_address", ""))
        lat = c2.text_input("Home latitude", dflt.get("home_lat", ""), help="Right-click your house in Google Maps; the first number shown.")
        lon = c3.text_input("Home longitude", dflt.get("home_lon", ""), help="The second number Google Maps shows (negative in Florida).")
        sender = st.text_input("Your name (signs drafted emails)", dflt.get("sender_name", ""))
        c4, c5, c6 = st.columns(3)
        radius = c4.number_input("Radius (miles)", 1, 25, 10, help="Firms farther than this from home are skipped.")
        per_week = c5.number_input("New firms to start each week", 5, 100, 25, help="The list is spread out so this many start the sequence each week.")
        start = c6.date_input("First sequence starts", default_start(today), format="MM/DD/YYYY", help="The first batch's Day 1 emails are due this day (defaults to the next Tuesday, skipping the holiday weeks).")
        clients = st.text_area("Existing clients (one name per line; marked Won instead of scheduled)", height=70)
        build = st.checkbox("Build the prospect list from Google Maps now", value=bool(list_builder.places_key()))
        if st.form_submit_button("Set up now", type="primary"):
            with st.spinner("Creating tables..."):
                seed(db.engine(), firms_csv="",
                     app_settings={"home_address": home, "home_lat": lat, "home_lon": lon,
                                   "sender_name": sender, "search_radius_mi": str(radius),
                                   "weekly_new_starts": str(per_week)})
            st.cache_data.clear()
            if build and list_builder.places_key():
                if not (lat and lon):
                    st.error("Home latitude and longitude are needed to search around you.")
                    st.stop()
                settings = db.settings()
                try:
                    found = list_builder.find(settings, float(radius),
                                              int(settings["app"].get("places_pages_per_search", 1)))
                except Exception as e:
                    st.error(f"Tables are ready, but the Google Maps search failed: {e}. "
                             "Try again from the Lead finder page.")
                    st.stop()
                added = list_builder.save(settings, found, start, int(per_week),
                                          [c for c in clients.splitlines() if c.strip()], today)
                st.success(f"Done. Added {added} firms from Google Maps.")
            else:
                st.success("Tables are ready. Build the list any time from the Lead finder page.")
            st.cache_data.clear()
            st.rerun()
    st.stop()

@st.cache_resource(show_spinner=False)
def _migrate() -> bool:
    """Bring an existing database up to date: new tables and default settings, no data changes."""
    seed(db.engine(), firms_csv="")
    st.cache_data.clear()
    return True


_migrate()

pages = {
    "Sell": [
        st.Page("views/today.py", title="Today", icon=":material/today:", default=True),
        st.Page("views/pipeline.py", title="Pipeline", icon=":material/view_kanban:"),
        st.Page("views/firm.py", title="Firm", icon=":material/apartment:"),
        st.Page("views/touch_log.py", title="Touch log", icon=":material/history:"),
    ],
    "Measure": [
        st.Page("views/dashboard.py", title="Conversion dashboard", icon=":material/monitoring:"),
        st.Page("views/scorecard.py", title="Weekly scorecard", icon=":material/scoreboard:"),
        st.Page("views/google_ads.py", title="Google Ads", icon=":material/ads_click:"),
    ],
    "Find": [
        st.Page("views/lead_finder.py", title="Lead finder", icon=":material/travel_explore:"),
        st.Page("views/map.py", title="Drop-in map", icon=":material/map:"),
    ],
    "Setup": [
        st.Page("views/settings.py", title="Settings", icon=":material/settings:"),
        st.Page("views/how_to.py", title="How To", icon=":material/help:"),
    ],
}

# ---- return from "Connect Outlook" (Microsoft sends the browser back here with ?code=&state=) ----
_qp = st.query_params
if "state" in _qp and ("code" in _qp or "error" in _qp):
    from lib import outlook
    try:
        _ms = dict(st.secrets["microsoft"])
    except Exception:
        _ms = {}
    _expected = db.get_token("outlook_state")
    if "error" in _qp:
        st.error("Outlook wasn't connected: " + _qp.get("error_description", _qp["error"]))
    elif not _expected or _expected["secret"] != _qp["state"]:
        st.error("That Outlook sign-in link was old or not started from this app. Click Connect Outlook again.")
    else:
        try:
            _refresh, _who = outlook.finish_sign_in(_ms, _qp["code"])
            db.set_token("outlook", _refresh, _who)
            st.toast(f"Outlook connected: {_who}")
        except Exception as e:
            st.error(str(e))
    db.delete_token("outlook_state")
    st.query_params.clear()

st.navigation(pages).run()
