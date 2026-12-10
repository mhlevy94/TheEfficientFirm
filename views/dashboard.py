import datetime as dt

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib import db, ui
from lib.pipeline import CLOSED_STAGES, funnel, week_start

f, touches, settings = ui.load()
ui.require_firms(f, "the dashboard")
history = db.stage_history()
stages = db.options("stage")
today = ui.today()

st.title("Conversion dashboard")
st.caption("From first touch to paid work. Funnel counts every firm that ever reached a stage.")

# ---------- headline numbers ----------
contacted = f[f["touch_count"] > 0]
won = f[f["stage"] == "Won"]
open_f = f[~f["stage"].isin(CLOSED_STAGES)]
won_rev = f["won_value"].fillna(0).sum()
ytd = f[pd.to_datetime(f["won_date"], errors="coerce").dt.year == today.year]["won_value"].fillna(0).sum()
quoted_open = open_f["quoted_value"].fillna(0).sum()

fu = funnel(f, history, stages)
won_from_outreach = len(won[won["touch_count"] > 0])

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Firms contacted", len(contacted), help="Firms with at least one logged touch")
c2.metric("Clients won", len(won), help=f"{won_from_outreach} of them came through logged outreach")
c3.metric("Win rate (of contacted)", f"{won_from_outreach / len(contacted):.0%}" if len(contacted) else "—",
          help="Won firms with logged touches / firms with logged touches")
c4.metric("Revenue won", ui.money(won_rev) or "$0", help=f"This year: {ui.money(ytd) or '$0'}")
c5.metric("Open quotes", ui.money(quoted_open) or "$0", help="Sum of quoted value on open firms")

# ---------- funnel ----------
left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("Funnel")
    fig = go.Figure(go.Funnel(
        y=fu["stage"], x=fu["firms"], textinfo="value+percent initial",
        marker={"color": "#1F3864"},
    ))
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10))
    st.plotly_chart(fig, width="stretch")
with right:
    st.subheader("Stage-to-stage conversion")
    show = fu.copy()
    show["conversion_from_previous"] = show["conversion_from_previous"].map(lambda v: f"{v:.0%}" if pd.notna(v) else "")
    show["conversion_from_start"] = show["conversion_from_start"].map(lambda v: f"{v:.0%}" if pd.notna(v) else "")
    st.dataframe(show.rename(columns={
        "stage": "Stage", "firms": "Firms reached", "conversion_from_previous": "From previous",
        "conversion_from_start": "From first stage"}), hide_index=True, width="stretch")
    lost = f[f["stage"] == "Lost"]
    if len(lost):
        st.caption("Top lost reasons: " + ", ".join(lost["lost_reason"].fillna("not given").value_counts().head(3).index))

# ---------- activity over time ----------
st.subheader("Activity and results by week")
weeks_back = st.slider("Weeks", 4, 26, 12, help="How many weeks the charts below cover.")
start = week_start(today) - dt.timedelta(weeks=weeks_back - 1)
weeks = [start + dt.timedelta(weeks=i) for i in range(weeks_back)]
t = touches.copy()
if len(t):
    t["week"] = pd.to_datetime(t["touch_date"]).dt.date.map(week_start)
tl = pd.DataFrame({"week": weeks})
tl["Touches"] = tl["week"].map(t.groupby("week").size() if len(t) else {}).fillna(0)
tl["Free hours held"] = tl["week"].map(
    t[t["outcome"] == "Free hour held"].groupby("week").size() if len(t) else {}).fillna(0)
wins = f[f["won_date"].notna()].copy()
wins["week"] = pd.to_datetime(wins["won_date"]).dt.date.map(week_start)
tl["Wins"] = tl["week"].map(wins.groupby("week").size()).fillna(0)
tl["Revenue won"] = tl["week"].map(wins.groupby("week")["won_value"].sum()).fillna(0)
a, b, c = st.columns(3)
layout = dict(height=300, margin=dict(l=10, r=10, t=40, b=10), legend_title=None)
fig2 = px.bar(tl, x="week", y="Touches", title="Touches", labels={"week": ""}, color_discrete_sequence=["#1F3864"])
fig2.update_layout(**layout)
a.plotly_chart(fig2, width="stretch")
fig3 = px.bar(tl, x="week", y=["Free hours held", "Wins"], barmode="group", title="Free hours and wins",
              labels={"week": "", "value": ""}, color_discrete_sequence=["#5A6B8C", "#2E7D32"])
fig3.update_layout(**layout)
b.plotly_chart(fig3, width="stretch")
fig4 = px.bar(tl, x="week", y="Revenue won", title="Revenue won", labels={"week": ""},
              color_discrete_sequence=["#2E7D32"])
fig4.update_layout(**layout, yaxis_tickprefix="$")
c.plotly_chart(fig4, width="stretch")

# ---------- by segment and source ----------
st.subheader("What's working")


def breakdown(col: str) -> pd.DataFrame:
    g = f.groupby(col, dropna=False)
    out = pd.DataFrame({
        "Firms": g.size(),
        "Contacted": g.apply(lambda x: (x["touch_count"] > 0).sum()),
        "Reached Discovery+": g.apply(lambda x: x["stage"].isin(["Discovery", "Proposal", "Won"]).sum()),
        "Won": g.apply(lambda x: (x["stage"] == "Won").sum()),
        "Revenue won": g["won_value"].sum(min_count=1).fillna(0),
        "Open weighted value": g.apply(lambda x: x.loc[~x["stage"].isin(CLOSED_STAGES), "weighted_value"].sum()),
    })
    out["Win rate"] = (out["Won"] / out["Contacted"]).where(out["Contacted"] > 0)
    return out.sort_values(["Revenue won", "Open weighted value"], ascending=False)


fmt = {
    "Revenue won": st.column_config.NumberColumn(format="$%d"),
    "Open weighted value": st.column_config.NumberColumn(format="$%d"),
    "Win rate": st.column_config.NumberColumn(format="percent"),
}
s1, s2 = st.tabs(["By segment", "By source"])
s1.dataframe(breakdown("segment"), width="stretch", column_config=fmt)
s2.dataframe(breakdown("source"), width="stretch", column_config=fmt)

# ---------- speed ----------
if len(history):
    h = history.copy()
    h["changed_on"] = pd.to_datetime(h["changed_on"])
    first_touch = t.groupby("firm_id")["touch_date"].min() if len(t) else pd.Series(dtype=object)
    won_on = h[h["to_stage"] == "Won"].groupby("firm_id")["changed_on"].min()
    if len(won_on) and len(first_touch):
        days = [(won_on[i].date() - first_touch[i]).days for i in won_on.index if i in first_touch.index]
        if days:
            st.metric("Average days from first touch to Won", f"{sum(days) / len(days):.0f}", help="Across firms won through logged outreach.")
