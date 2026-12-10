import streamlit as st

from lib import ui
from lib.pipeline import due_items

f, touches, settings = ui.load()
today = ui.today()

st.title("Today")
st.caption(today.strftime("%A, %B %-d, %Y"))

due_now = due_items(f, today)
week = due_items(f, today, horizon_days=7)
upcoming = week[~week["id"].isin(due_now["id"])]
logged_today = touches[touches["touch_date"].astype(str) == str(today)] if len(touches) else touches

c1, c2, c3, c4 = st.columns(4)
c1.metric("Due now", len(due_now), help="Firms whose next step is due today or earlier.")
c2.metric("Overdue", int((due_now["overdue_days"] > 0).sum()) if len(due_now) else 0,
          help="Due before today and not done yet. Clear these first.")
c3.metric("Next 7 days", len(upcoming), help="Coming due in the next week (listed at the bottom).")
c4.metric("Touches logged today", len(logged_today), help="Everything you logged today, any channel.")

if due_now.empty:
    st.success("Nothing due. Add prospects on the Pipeline or Lead finder pages.")
else:
    st.subheader("Do these now")
    for _, r in due_now.iterrows():
        d = r["overdue_days"]
        late = f" · {d} day{'s' if d != 1 else ''} late" if d > 0 else ""
        title = f"**{r['name']}** · {r['town'] or ''} · {r['stage']}{late}"
        with st.expander(title):
            a, b = st.columns([3, 2])
            a.markdown(f"**Do next:** {r['do_next'] or '—'}")
            a.markdown(
                f"Owner: {r['owner_name'] or '—'} · Phone: {r['phone'] or '—'} · "
                f"Email: {r['email'] or '—'}"
            )
            if r["personal_detail"]:
                a.markdown(f"Personal detail: {r['personal_detail']}")
            b.markdown(
                f"Steps done: {r['steps_done']} of {len(settings['sequence'])} · "
                f"Last touch: {ui.date_str(r['last_touch']) or 'never'}"
            )
            if r["weighted_value"] == r["weighted_value"] and r["weighted_value"]:
                b.markdown(f"Opportunity: {ui.money(r['weighted_value'])} (rank {int(r['rank']) if r['rank'] == r['rank'] else '—'})")
            if b.button("Open firm", key=f"open_{r['id']}", help="Full details, history and the email drafter."):
                ui.open_firm(r["id"])
            ui.touch_form(r, settings, key=f"today_{r['id']}", compact=True)

if not upcoming.empty:
    st.subheader("Coming up this week")
    st.dataframe(
        upcoming[["due", "name", "town", "stage", "do_next", "phone"]].rename(columns={
            "due": "Due", "name": "Firm", "town": "Town", "stage": "Stage",
            "do_next": "Do next", "phone": "Phone"}),
        hide_index=True, width="stretch",
        column_config={"Due": st.column_config.DateColumn(format="ddd M/D")},
    )
