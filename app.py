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
    st.title("Set up the database")
    st.write("This database is empty. Setup creates the tables and security settings, loads the default "
             "settings, and imports your firm list. Your firm list and home address are not in the code "
             "repository; they go straight into your database from here.")
    dflt = db.secret_defaults()
    with st.form("setup"):
        firms_file = st.file_uploader("Firm list (firms.csv)", type="csv")
        c1, c2, c3 = st.columns([3, 1, 1])
        home = c1.text_input("Home address (for distances and drop-in routes)", dflt.get("home_address", ""))
        lat = c2.text_input("Home latitude", dflt.get("home_lat", ""))
        lon = c3.text_input("Home longitude", dflt.get("home_lon", ""))
        sender = st.text_input("Your name (signs drafted emails)", dflt.get("sender_name", ""))
        if st.form_submit_button("Set up now", type="primary"):
            with st.spinner("Creating tables and loading firms..."):
                added = seed(db.engine(),
                             firms_csv=firms_file.getvalue().decode("utf-8-sig") if firms_file else "",
                             app_settings={"home_address": home, "home_lat": lat, "home_lon": lon,
                                           "sender_name": sender})
            st.cache_data.clear()
            st.success(f"Done. Loaded {added} firms.")
            st.rerun()
    st.stop()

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
    ],
}
st.navigation(pages).run()
