import streamlit as st

from lib import db, ui

settings = db.settings()
st.title("Settings")

seq_tab, tgt_tab, size_tab, src_tab, list_tab, me_tab, imp_tab = st.tabs(
    ["Sequence", "Weekly targets", "Opportunity sizing", "Lead sources", "Dropdown lists",
     "You and your business", "Import firms"]
)

with src_tab:
    st.caption("Google Maps searches that build and refresh the prospect list. Each runs once per search town "
               "(Dropdown lists > search_town). Firms whose name contains an exclude_keyword (national chains) "
               "are skipped. A firm found by several searches gets the segment of the first one.")
    srch = st.data_editor(settings["lead_searches"], num_rows="dynamic", hide_index=True, width="stretch",
                          key="src_ed", column_config={
                              "segment": st.column_config.SelectboxColumn(
                                  "Segment", options=settings["segments"]["name"].tolist())})
    if st.button("Save lead sources", help="Used by setup and by Lead finder > Find new firms."):
        db.replace_table("lead_searches", srch, ["query"])
        st.toast("Saved")

with seq_tab:
    st.caption("The six-step sequence. Day is counted from the first email (day 1).")
    seq = st.data_editor(settings["sequence"], num_rows="dynamic", hide_index=True,
                         width="stretch", key="seq_ed")
    if st.button("Save sequence", help="Due dates for every firm recalculate immediately."):
        db.replace_table("sequence_steps", seq, ["step"])
        st.toast("Saved")

with tgt_tab:
    tg = st.data_editor(settings["targets"], hide_index=True, width="stretch",
                        disabled=["measure"], key="tgt_ed")
    if st.button("Save targets"):
        db.replace_table("targets", tg, ["measure"])
        st.toast("Saved")

with size_tab:
    st.caption("Weighted value = estimated first-year value (from staff size) x segment fit / 3.")
    a, b = st.columns(2)
    segs = a.data_editor(settings["segments"], num_rows="dynamic", hide_index=True,
                         width="stretch", key="seg_ed",
                         column_config={"fit": st.column_config.NumberColumn("Fit (1-3)", min_value=1, max_value=3)})
    bands = b.data_editor(settings["size_bands"], num_rows="dynamic", hide_index=True,
                          width="stretch", key="band_ed",
                          column_config={"est_value": st.column_config.NumberColumn("Est. first-year value", format="$%d")})
    if st.button("Save sizing", help="Weighted values and ranks recalculate immediately."):
        db.replace_table("segments", segs, ["name"])
        db.replace_table("size_bands", bands, ["band"])
        st.toast("Saved")

with list_tab:
    lists = db.read_sql("select * from list_values order by kind, sort, value")
    kind = st.selectbox("List", sorted(lists["kind"].unique()), help="search_town and exclude_keyword control Lead finder; the rest feed the dropdowns across the app.")
    sub = lists[lists["kind"] == kind][["value", "sort"]]
    ed = st.data_editor(sub, num_rows="dynamic", hide_index=True, width="stretch", key=f"list_{kind}")
    if st.button("Save list"):
        ed = ed.assign(kind=kind)
        others = lists[lists["kind"] != kind]
        import pandas as pd
        db.replace_table("list_values", pd.concat([others, ed[["kind", "value", "sort"]]]), ["kind", "value"])
        st.toast("Saved")

with me_tab:
    app = settings["app"]
    with st.form("me"):
        vals = {}
        labels = {
            "sender_name": "Your name", "sender_email": "Your email", "business_name": "Business name",
            "business_address": "Business mailing address (required in every cold email)",
            "website": "Website", "home_address": "Home address (for distances and routes)",
            "home_lat": "Home latitude", "home_lon": "Home longitude",
            "proof_line": "Proof line the email drafter adapts (use your measured client result)",
            "business_about": "What you do, in your own words (the email drafter explains your business from this)",
            "offer": "Your standard offer (the email drafter's call to action)",
            "touch_channels": "Channels that count as touches (comma separated)",
            "ads_monthly_budget": "Google Ads monthly budget ($, for pacing)",
            "search_radius_mi": "Prospect search radius (miles)",
            "weekly_new_starts": "New firms to start each week",
            "places_pages_per_search": "Google Maps pages per search (1 = up to 20 results; more costs more)",
            "skip_weekends": "Move sequence steps that land on Saturday or Sunday to Monday (yes/no)",
        }
        from lib.drafter import DEFAULT_ABOUT, DEFAULT_OFFER
        long_defaults = {"business_about": DEFAULT_ABOUT, "offer": DEFAULT_OFFER}
        for k, label in labels.items():
            if k in long_defaults:
                vals[k] = st.text_area(label, app.get(k) or long_defaults[k], height=110)
            else:
                vals[k] = st.text_input(label, app.get(k, "") or "")
        st.caption("Blank fields fall back to the defaults in the app's secrets ([defaults] section).")
        if st.form_submit_button("Save", type="primary"):
            db.set_app_settings(vals)
            st.toast("Saved")

st.divider()
st.caption(f"Signed in to {'a password-protected' if ui.secret('app', 'password') else 'an open'} app. "
           "Data lives in your Supabase Postgres database.")

with imp_tab:
    st.caption("Import a CSV of firms. Columns match the Pipeline (name, segment, town, staff_size, owner_name, "
               "email, phone, website, source, stage, address, lat, lon, ...). Firms already in the pipeline "
               "(same name) are skipped.")
    up = st.file_uploader("CSV file", type="csv", key="import_csv")
    if up and st.button("Import", type="primary"):
        from lib.seed import seed
        n = seed(db.engine(), firms_csv=up.getvalue().decode("utf-8-sig"))
        st.cache_data.clear()
        st.success(f"Imported {n} new firms.")
