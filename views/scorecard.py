import datetime as dt

import pandas as pd
import streamlit as st

from lib import db, ui
from lib.pipeline import scorecard, week_start

f, touches, settings = ui.load()
today = ui.today()

st.title("Weekly scorecard")
st.caption("Counts come from the pipeline and the touch log. Weeks start on Monday.")

n = st.slider("Weeks to show", 4, 26, 8, help="Weeks in the table below, newest last.")
this_week = week_start(today)
weeks = [this_week - dt.timedelta(weeks=i) for i in range(n)][::-1]
sc = scorecard(f, touches, settings, weeks, manual=db.weekly_inputs())

targets = settings["targets"].set_index("measure")
labels = targets["label"].to_dict()

# This week vs target
st.subheader(f"This week (from {this_week.strftime('%b %-d')})")
cur = sc[sc["week"] == this_week].iloc[0]
cols = st.columns(len(targets))
for col, (measure, row) in zip(cols, targets.iterrows()):
    val = int(cur.get(measure, 0))
    tgt = row["weekly_target"]
    delta = None if pd.isna(tgt) else val - int(tgt)
    col.metric(row["label"], val, delta=None if delta is None else f"{delta:+d} vs {int(tgt)}",
               delta_color="normal",
               help=("Counted automatically from logged touches and new firms." if measure != "reels"
                     else "Entered by you below.") + (f" Weekly target: {int(tgt)}." if not pd.isna(tgt) else ""))

with st.form("reels"):
    reels = st.number_input("Reels posted this week", min_value=0, step=1, value=int(cur.get("reels", 0)), help="The one number the app can't count for you. Enter it each Friday.")
    if st.form_submit_button("Save"):
        db.set_reels(this_week, reels)
        st.rerun()

# History table, green when target met
st.subheader("By week")
table = sc.set_index("week")[[m for m in targets.index if m in sc.columns]].rename(columns=labels)
target_row = {labels[m]: targets.at[m, "weekly_target"] for m in targets.index}


def color(col):
    tgt = target_row.get(col.name)
    if tgt is None or pd.isna(tgt):
        return [""] * len(col)
    return ["background-color: #E3F1E1" if v >= tgt else "background-color: #FBE3E1" for v in col]


table.index = [w.strftime("%b %-d") for w in table.index]
st.dataframe(table.style.apply(color), width="stretch")
st.caption("Targets: " + " · ".join(f"{labels[m]} {int(t)}" for m, t in targets["weekly_target"].dropna().items()))
