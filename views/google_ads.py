import calendar
import datetime as dt

import pandas as pd
import plotly.express as px
import streamlit as st

from lib import db, ui

f, touches, settings = ui.load()
app = settings["app"]
today = ui.today()

st.title("Google Ads")

ads = db.read_sql("select * from ads_daily order by day")
if ads.empty:
    st.info(
        "No Google Ads data yet. Paste scripts/google_ads_sync.js into Google Ads "
        "(Tools > Bulk actions > Scripts), fill in your Supabase URL and anon key, and schedule it daily. "
        "The README has the steps."
    )
    st.stop()

ads["day"] = pd.to_datetime(ads["day"]).dt.date
last_sync = pd.to_datetime(ads["synced_at"]).max()
st.caption(f"Last synced {last_sync.tz_convert('America/New_York').strftime('%b %-d, %-I:%M %p')} · "
           f"data through {ads['day'].max().strftime('%b %-d')}")

# ---------- filters ----------
c1, c2 = st.columns([2, 3])
period = c1.selectbox("Period", ["This month", "Last 7 days", "Last 30 days", "Last month"], help="Date range for the numbers and charts below (budget pacing always uses this month).")
camps = c2.multiselect("Campaigns", sorted(ads["campaign"].dropna().unique()), help="Leave empty for all campaigns.")
if period == "This month":
    start, end = today.replace(day=1), today
elif period == "Last 7 days":
    start, end = today - dt.timedelta(days=7), today
elif period == "Last 30 days":
    start, end = today - dt.timedelta(days=30), today
else:
    end = today.replace(day=1) - dt.timedelta(days=1)
    start = end.replace(day=1)
a = ads[(ads["day"] >= start) & (ads["day"] <= end)]
if camps:
    a = a[a["campaign"].isin(camps)]

# ---------- KPIs ----------
spend, clicks, impr, conv = a["cost"].sum(), a["clicks"].sum(), a["impressions"].sum(), a["conversions"].sum()
k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Spend", f"${spend:,.2f}", help="What Google charged in the period.")
k2.metric("Clicks", f"{clicks:,.0f}", help="Clicks on your ads.")
k3.metric("CTR", f"{clicks / impr:.1%}" if impr else "—", help="Click-through rate: clicks / times the ad was shown. Low CTR usually means the ad text or keywords need work.")
k4.metric("Avg. CPC", f"${spend / clicks:,.2f}" if clicks else "—", help="Average cost per click.")
k5.metric("Conversions", f"{conv:,.1f}", help="Actions you track in Google Ads as conversions (e.g. form fills, calls).")
k6.metric("Cost per conversion", f"${spend / conv:,.2f}" if conv else "—", help="Spend / conversions.")

# ---------- budget pacing ----------
st.subheader("Budget pacing this month")
budget_s = app.get("ads_monthly_budget") or ""
mtd = ads[(ads["day"] >= today.replace(day=1)) & (ads["day"] <= today)]
if camps:
    mtd = mtd[mtd["campaign"].isin(camps)]
mtd_spend = mtd["cost"].sum()
days_in_month = calendar.monthrange(today.year, today.month)[1]
days_elapsed = max((min(ads["day"].max(), today) - today.replace(day=1)).days + 1, 1)
projected = mtd_spend / days_elapsed * days_in_month
p1, p2, p3 = st.columns(3)
p1.metric("Spent this month", f"${mtd_spend:,.2f}", help="Month-to-date spend from the latest sync.")
p2.metric("Projected month-end", f"${projected:,.0f}", help="Month-to-date spend per day x days in month")
if budget_s:
    budget = float(budget_s)
    p3.metric("Monthly budget", f"${budget:,.0f}",
              delta=f"{(projected - budget) / budget:+.0%} projected vs budget", delta_color="inverse")
    st.progress(min(mtd_spend / budget, 1.0), text=f"{mtd_spend / budget:.0%} of budget used, "
                                                   f"{days_elapsed / days_in_month:.0%} of the month gone")
else:
    p3.caption("Set a monthly ad budget on the Settings page to see pacing.")

# ---------- trend ----------
daily = a.groupby("day", as_index=False).agg(cost=("cost", "sum"), clicks=("clicks", "sum"),
                                              conversions=("conversions", "sum"), daily_budget=("daily_budget", "sum"))
t1, t2 = st.columns(2)
fig = px.bar(daily, x="day", y="cost", title="Daily spend", labels={"day": "", "cost": ""},
             color_discrete_sequence=["#1F3864"])
fig.add_scatter(x=daily["day"], y=daily["daily_budget"], name="Daily budget", mode="lines",
                line={"dash": "dot", "color": "#B3261E"})
fig.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10), yaxis_tickprefix="$")
t1.plotly_chart(fig, width="stretch")
fig2 = px.bar(daily, x="day", y=["clicks", "conversions"], barmode="group", title="Clicks and conversions",
              labels={"day": "", "value": ""}, color_discrete_sequence=["#5A6B8C", "#2E7D32"])
fig2.update_layout(height=320, margin=dict(l=10, r=10, t=40, b=10), legend_title=None)
t2.plotly_chart(fig2, width="stretch")

# ---------- by campaign ----------
st.subheader("By campaign")
bc = a.groupby("campaign", as_index=False).agg(
    status=("status", "last"), spend=("cost", "sum"), impressions=("impressions", "sum"),
    clicks=("clicks", "sum"), conversions=("conversions", "sum"))
bc["ctr"] = bc["clicks"] / bc["impressions"].where(bc["impressions"] > 0)
bc["cpc"] = bc["spend"] / bc["clicks"].where(bc["clicks"] > 0)
bc["cost_per_conv"] = bc["spend"] / bc["conversions"].where(bc["conversions"] > 0)
st.dataframe(bc.sort_values("spend", ascending=False), hide_index=True, width="stretch", column_config={
    "campaign": "Campaign", "status": "Status",
    "spend": st.column_config.NumberColumn("Spend", format="$%.2f"),
    "impressions": st.column_config.NumberColumn("Impr.", format="%d"),
    "clicks": st.column_config.NumberColumn("Clicks", format="%d"),
    "conversions": st.column_config.NumberColumn("Conv.", format="%.1f"),
    "ctr": st.column_config.NumberColumn("CTR", format="percent"),
    "cpc": st.column_config.NumberColumn("Avg. CPC", format="$%.2f"),
    "cost_per_conv": st.column_config.NumberColumn("Cost / conv.", format="$%.2f"),
})

# ---------- did ads turn into clients? ----------
st.subheader("From ad spend to clients")
st.caption("Counts firms whose Source is \"Google Ads\". Set that when an ad lead goes into the pipeline.")
leads = f[f["source"] == "Google Ads"]
all_spend = ads["cost"].sum()
won = leads[leads["stage"] == "Won"]
rev = won["won_value"].fillna(0).sum()
r1, r2, r3, r4, r5 = st.columns(5)
r1.metric("Total ad spend (synced)", f"${all_spend:,.0f}", help="All spend the sync has collected (it keeps the last 30 days fresh, older days stay stored).")
r2.metric("Leads from ads", len(leads), help="Firms in the pipeline whose Source is Google Ads.")
r3.metric("Cost per lead", f"${all_spend / len(leads):,.0f}" if len(leads) else "—", help="Total ad spend / leads from ads.")
r4.metric("Clients from ads", len(won), help=f"Cost per client: ${all_spend / len(won):,.0f}" if len(won) else None)
r5.metric("Return on ad spend", f"{rev / all_spend:.1f}x" if all_spend else "—", help=f"Revenue won from ad leads: {ui.money(rev) or '$0'}")
