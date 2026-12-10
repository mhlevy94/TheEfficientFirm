import datetime as dt

import streamlit as st

from lib import db, ui

f, touches, settings = ui.load()
ui.require_firms(f, "the touch log")

st.title("Touch log")

with st.expander("Log a touch for any firm", expanded=True):
    ids = f.sort_values("name")["id"].tolist()
    name_of = f.set_index("id")["name"]
    fid = st.selectbox("Firm", ids, format_func=lambda i: name_of[i])
    row = f.set_index("id").loc[fid].copy()
    row["id"] = fid
    ui.touch_form(row, settings, key="log")

c1, c2, c3 = st.columns(3)
start = c1.date_input("From", value=ui.today() - dt.timedelta(days=30), format="MM/DD/YYYY")
end = c2.date_input("To", value=ui.today(), format="MM/DD/YYYY")
chan = c3.multiselect("Channel", db.options("channel"), help="Leave empty for all channels.")

t = touches.copy()
if len(t):
    t = t[(t["touch_date"] >= start) & (t["touch_date"] <= end)]
    if chan:
        t = t[t["channel"].isin(chan)]

st.caption(f"{len(t)} touches")
if len(t):
    st.dataframe(
        t[["id", "touch_date", "firm", "channel", "sequence_step", "outcome", "notes"]].rename(columns={
            "touch_date": "Date", "firm": "Firm", "channel": "Channel",
            "sequence_step": "Step", "outcome": "Outcome", "notes": "Notes"}),
        hide_index=True, width="stretch", column_config={"id": None},
    )
    with st.expander("Undo a touch"):
        tid = st.selectbox(
            "Touch", t["id"].tolist(),
            format_func=lambda i: " · ".join(str(x) for x in t.set_index("id").loc[i, ["touch_date", "firm", "channel"]]),
        )
        if st.button("Delete this touch", help="Removes it for good; the firm's sequence step and due date recalculate."):
            db.delete_touch(int(tid))
            st.rerun()
