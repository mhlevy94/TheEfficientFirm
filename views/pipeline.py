import pandas as pd
import streamlit as st

from lib import db, ui
from lib.pipeline import CLOSED_STAGES

f, touches, settings = ui.load()
stages = db.options("stage")

st.title("Pipeline")

# ---------- filters ----------
with st.container(border=True):
    c1, c2, c3, c4 = st.columns([2, 2, 2, 2])
    q = c1.text_input("Search", placeholder="Firm, owner, notes", help="Matches firm name, owner, notes and research notes.")
    seg = c2.multiselect("Segment", sorted(f["segment"].dropna().unique()))
    town = c3.multiselect("Town", sorted(f["town"].dropna().unique()))
    show = c4.multiselect("Stage", stages, default=[s for s in stages if s not in CLOSED_STAGES],
                          help="Won and Lost are hidden by default; add them to see closed firms.")

view = f.copy()
if q:
    hay = view[["name", "owner_name", "notes", "research_notes"]].fillna("").agg(" ".join, axis=1)
    view = view[hay.str.contains(q, case=False)]
if seg:
    view = view[view["segment"].isin(seg)]
if town:
    view = view[view["town"].isin(town)]
if show:
    view = view[view["stage"].isin(show)]

open_value = view.loc[~view["stage"].isin(CLOSED_STAGES), "weighted_value"].sum()
m1, m2, m3 = st.columns(3)
m1.metric("Firms shown", len(view), help="Firms matching the filters above.")
m2.metric("Weighted pipeline value", ui.money(open_value) or "$0", help="Sum of weighted value for open firms shown: estimated first-year value x segment fit / 3. See How To.")
m3.metric("Won to date", ui.money(f["won_value"].fillna(0).sum()) or "$0", help="Sum of Won value across all firms. Enter it on the Firm page when you win.")

board, table, add = st.tabs(["Board", "Table (edit in place)", "Add a firm"])

# ---------- board ----------
with board:
    board_stages = [s for s in stages if s in show] or stages
    cols = st.columns(len(board_stages))
    for col, stage in zip(cols, board_stages):
        items = view[view["stage"] == stage].sort_values("weighted_value", ascending=False)
        col.markdown(f"**{stage}** · {len(items)}")
        col.caption(ui.money(items["weighted_value"].sum()) or "$0")
        for _, r in items.head(40).iterrows():
            with col.container(border=True):
                st.markdown(f"**{r['name']}**")
                due = ui.date_str(r["due"])
                st.caption(
                    f"{r['town'] or ''} · {ui.money(r['weighted_value']) or 'no size'}"
                    + (f" · due {due}" if due else "")
                )
                if st.button("Open", key=f"b_{r['id']}", width="stretch"):
                    ui.open_firm(r["id"])
        if len(items) > 40:
            col.caption(f"+{len(items) - 40} more: use the table or filters")

# ---------- table ----------
EDITABLE = ["name", "segment", "town", "staff_size", "owner_name", "email", "phone", "website",
            "stage", "next_action", "next_action_date", "notes"]
with table:
    shown = view.sort_values(["rank", "name"], na_position="last")[
        ["id", *EDITABLE, "do_next", "due", "steps_done", "miles_from_home", "weighted_value", "rank"]
    ].reset_index(drop=True)
    shown["next_action_date"] = pd.to_datetime(shown["next_action_date"])
    edited = st.data_editor(
        shown,
        hide_index=True,
        width="stretch",
        disabled=["id", "do_next", "due", "steps_done", "miles_from_home", "weighted_value", "rank"],
        column_config={
            "id": None,
            "name": st.column_config.TextColumn("Firm", width="medium", required=True),
            "segment": st.column_config.SelectboxColumn("Segment", options=settings["segments"]["name"].tolist()),
            "town": st.column_config.SelectboxColumn("Town", options=db.options("town")),
            "staff_size": st.column_config.SelectboxColumn("Staff", options=settings["size_bands"]["band"].tolist(),
                help="Staff size band; drives the opportunity estimate."),
            "owner_name": "Owner",
            "email": "Email",
            "phone": "Phone",
            "website": st.column_config.LinkColumn("Website"),
            "stage": st.column_config.SelectboxColumn("Stage", options=stages, required=True),
            "next_action": st.column_config.TextColumn("Next action", help="A one-off step that overrides the sequence until cleared."),
            "next_action_date": st.column_config.DateColumn("Next action date", format="M/D/YY",
                help="When the typed action is due; before the sequence starts, the start date."),
            "notes": "Notes",
            "do_next": st.column_config.TextColumn("Do next", help="Your typed next action, or the next sequence step."),
            "due": st.column_config.DateColumn("Due", format="ddd M/D", help="When the next step is due."),
            "steps_done": st.column_config.NumberColumn("Steps", format="%d", help="Sequence steps completed (of 6)."),
            "miles_from_home": st.column_config.NumberColumn("Miles", format="%.1f", help="Straight-line miles from home."),
            "weighted_value": st.column_config.NumberColumn("Weighted value", format="$%d",
                help="Estimated first-year value (from staff size) x segment fit / 3."),
            "rank": st.column_config.NumberColumn("Rank", format="%d", help="1 = biggest open opportunity."),
        },
        key="pipeline_editor",
    )
    if st.button("Save changes", type="primary", help="Saves every cell you edited in the table. Grey columns are calculated and can't be edited."):
        before = shown.set_index("id")[EDITABLE]
        after = edited.set_index("id")[EDITABLE]
        n = 0
        for fid in after.index:
            diff = {}
            for c in EDITABLE:
                a, b = before.at[fid, c], after.at[fid, c]
                if (pd.isna(a) and pd.isna(b)) or a == b:
                    continue
                diff[c] = b
            if diff:
                db.update_firm(int(fid), diff)
                n += 1
        st.toast(f"Saved {n} firm{'s' if n != 1 else ''}")
        st.rerun()

# ---------- add ----------
with add:
    with st.form("add_firm", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Firm name *")
        segment = c2.selectbox("Segment", settings["segments"]["name"].tolist())
        town_v = c3.selectbox("Town", db.options("town"))
        c4, c5, c6 = st.columns(3)
        owner = c4.text_input("Owner name")
        email = c5.text_input("Email")
        phone = c6.text_input("Phone")
        c7, c8, c9 = st.columns(3)
        website = c7.text_input("Website")
        size = c8.selectbox("Staff size", [""] + settings["size_bands"]["band"].tolist(), help="Drives the opportunity estimate. Guess if unsure; change it later.")
        source = c9.selectbox("Source", db.options("source"), help="Where the lead came from. Used on the dashboard (By source) and the Google Ads page.")
        detail = st.text_input("Personal detail for the first email", help="One specific thing (a recent case, a review, a shared connection). The email drafter opens with it.")
        start = st.date_input("Start the sequence on", value=ui.today(), format="MM/DD/YYYY", help="The day the Day 1 email is due. It shows up on Today from that date.")
        if st.form_submit_button("Add firm", type="primary"):
            if not name.strip():
                st.error("Firm name is required.")
            elif name.strip().lower() in f["name"].str.lower().tolist():
                st.error("That firm is already in the pipeline.")
            else:
                db.add_firm({
                    "name": name.strip(), "segment": segment, "town": town_v, "owner_name": owner,
                    "email": email, "phone": phone, "website": website, "staff_size": size or None,
                    "source": source, "personal_detail": detail, "date_added": ui.today(),
                    "next_action_date": start if start != ui.today() else None,
                })
                st.toast(f"Added {name}")
                st.rerun()
