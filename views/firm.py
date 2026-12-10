import urllib.parse

import pandas as pd
import streamlit as st

from lib import db, ui
from lib.drafter import DEFAULT_MODEL, draft_email

f, touches, settings = ui.load()
ui.require_firms(f, "the Firm page")
stages = db.options("stage")

names = f.sort_values("name")[["id", "name"]]
ids = names["id"].tolist()
current = st.session_state.get("firm_id", ids[0] if ids else None)
if current not in ids and ids:
    current = ids[0]
sel = st.selectbox(
    "Firm", ids, index=ids.index(current) if current in ids else 0,
    format_func=lambda i: names.set_index("id").at[i, "name"],
)
st.session_state["firm_id"] = sel
r = f.set_index("id").loc[sel]
r["id"] = sel

st.title(r["name"])
st.caption(
    f"{r['segment'] or '—'} · {r['town'] or '—'} · {r['miles_from_home'] or '—'} mi from home · "
    f"Stage: **{r['stage']}**"
)

m1, m2, m3, m4 = st.columns(4)
m1.markdown(f"**Do next**  \n{r['do_next'] or '—'}")
m2.metric("Due", ui.date_str(r["due"]) or "—", help="When the next step is due: your typed next action date if set, otherwise the sequence day.")
m3.metric("Steps done", f"{r['steps_done']} of {len(settings['sequence'])}", help="Highest sequence step logged for this firm.")
m4.metric("Weighted value", ui.money(r["weighted_value"]) or "—",
          help="Est. first-year value from staff size x segment fit / 3 (see Settings)")

left, right = st.columns([3, 2], gap="large")

# ---------- details ----------
with left:
    st.subheader("Details")
    with st.form("firm_edit"):
        c1, c2, c3 = st.columns(3)
        seg_opts = settings["segments"]["name"].tolist()
        segment = c1.selectbox("Segment", seg_opts, index=seg_opts.index(r["segment"]) if r["segment"] in seg_opts else len(seg_opts) - 1)
        towns = db.options("town")
        town = c2.selectbox("Town", towns, index=towns.index(r["town"]) if r["town"] in towns else len(towns) - 1)
        bands = [""] + settings["size_bands"]["band"].tolist()
        size = c3.selectbox("Staff size", bands, help="Drives the opportunity estimate. Correct it as you learn more", index=bands.index(r["staff_size"]) if r["staff_size"] in bands else 0)
        c4, c5, c6 = st.columns(3)
        owner = c4.text_input("Owner name", r["owner_name"] or "")
        email = c5.text_input("Email", r["email"] or "")
        phone = c6.text_input("Phone", r["phone"] or "")
        c7, c8 = st.columns(2)
        website = c7.text_input("Website", r["website"] or "")
        sources = db.options("source")
        source = c8.selectbox("Source", sources, index=sources.index(r["source"]) if r["source"] in sources else len(sources) - 1)
        detail = st.text_input("Personal detail", r["personal_detail"] or "", help="One specific thing about them; the email drafter opens with it.")
        st.markdown("**Next step**")
        c9, c10, c11 = st.columns([1, 2, 1])
        stage = c9.selectbox("Stage", stages, help="Where the firm is in the sale. See How To > Stages", index=stages.index(r["stage"]) if r["stage"] in stages else 0)
        next_action = c10.text_input("Next action (overrides the sequence)", r["next_action"] or "", help="Type a one-off step (e.g. 'Send Setup quote'). It replaces the sequence step until you clear it.")
        nad = c11.date_input("Next action date", help="When the typed next action is due. Before the sequence starts, this is the start date.", value=r["next_action_date"] if pd.notna(r["next_action_date"]) else None, format="MM/DD/YYYY")
        st.markdown("**Deal**")
        d1, d2, d3, d4 = st.columns(4)
        quoted = d1.number_input("Quoted value ($)", help="What you quoted. Shows as Open quotes on the dashboard.", min_value=0.0, step=100.0, value=float(r["quoted_value"]) if pd.notna(r["quoted_value"]) else 0.0)
        won = d2.number_input("Won value ($)", help="What they're paying in the first year. Counts as revenue on the dashboard.", min_value=0.0, step=100.0, value=float(r["won_value"]) if pd.notna(r["won_value"]) else 0.0)
        won_date = d3.date_input("Won date", value=pd.to_datetime(r["won_date"]).date() if pd.notna(r["won_date"]) else None, format="MM/DD/YYYY")
        lost_reason = d4.text_input("Lost reason", r["lost_reason"] or "")
        notes = st.text_area("Notes", r["notes"] or "", height=80)
        research = st.text_area("Research notes", r["research_notes"] or "", height=100, help="What you learned about the firm: services, staff, offices. The email drafter reads this.")
        if st.form_submit_button("Save", type="primary"):
            if stage == "Won" and not won:
                st.warning("Saved. Add the won value so the dashboard can count revenue.")
            db.update_firm(sel, {
                "segment": segment, "town": town, "staff_size": size or None, "owner_name": owner,
                "email": email, "phone": phone, "website": website, "source": source,
                "personal_detail": detail, "stage": stage, "next_action": next_action,
                "next_action_date": nad, "quoted_value": quoted or None, "won_value": won or None,
                "won_date": won_date or (ui.today() if stage == "Won" and won else None),
                "lost_reason": lost_reason, "notes": notes, "research_notes": research,
            })
            st.toast("Saved")
            st.rerun()
    if r["address"]:
        st.caption(f"📍 {r['address']} · [Directions](https://www.google.com/maps/dir/?api=1&destination={urllib.parse.quote(r['address'])})")

# ---------- activity ----------
with right:
    st.subheader("Log a touch")
    ui.touch_form(r, settings, key="firm")
    st.subheader("History")
    th = touches[touches["firm_id"] == sel] if len(touches) else touches
    if th.empty:
        st.caption("No touches yet.")
    else:
        st.dataframe(
            th[["touch_date", "channel", "sequence_step", "outcome", "notes"]].rename(columns={
                "touch_date": "Date", "channel": "Channel", "sequence_step": "Step",
                "outcome": "Outcome", "notes": "Notes"}),
            hide_index=True, width="stretch",
        )
    hist = db.stage_history()
    hist = hist[hist["firm_id"] == sel]
    if len(hist) > 1:
        st.caption("Stage changes: " + " → ".join(hist["to_stage"].tolist()))

# ---------- email drafter ----------
st.divider()
st.subheader("Draft an email")
api_key = ui.secret("anthropic", "api_key")
if not api_key:
    st.info("Add your Anthropic API key to secrets ([anthropic] api_key) to draft emails with Claude.")
else:
    app = settings["app"]
    if not app.get("business_address"):
        st.warning("Add your business address on the Settings page. Every cold email needs it (CAN-SPAM).")
    c1, c2 = st.columns([3, 1])
    step_text = c1.text_input("What this email is for", r["next_sequence_step"] or "Day 1: personal email", help="Tells Claude which step this is. Pre-filled with the firm's next sequence step.")
    if c2.button("Draft with Claude", type="primary", width="stretch", help="Reads their website and this record, then drafts a short personal email. Nothing is sent."):
        with st.spinner("Reading their website and drafting..."):
            try:
                out = draft_email(api_key, r.to_dict(), app, step_text,
                                  model=ui.secret("anthropic", "model", DEFAULT_MODEL))
                st.session_state[f"draft_{sel}"] = out
            except Exception as e:  # show the API error plainly
                st.error(f"Drafting failed: {e}")
    out = st.session_state.get(f"draft_{sel}")
    if out:
        if not out.get("used_website"):
            st.caption("No website text was available, so the draft uses only what's on this record.")
        subject = st.text_input("Subject", out.get("subject", ""), key=f"subj_{sel}")
        body = st.text_area("Body", out.get("body", ""), height=260, key=f"body_{sel}")
        b1, b2 = st.columns(2)
        if b1.button("Save draft", help="Keeps this version under Saved drafts on this page."):
            db.save_draft(sel, subject, body)
            st.toast("Draft saved")
        if r["email"]:
            link = f"mailto:{r['email']}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
            b2.link_button("Open in my email app", link)
        st.caption("Nothing is sent from here. Send it yourself, then log the touch above.")
    saved = db.drafts(sel)
    if len(saved):
        with st.expander(f"Saved drafts ({len(saved)})"):
            for _, d in saved.iterrows():
                st.markdown(f"**{d['subject']}** · {pd.to_datetime(d['created_at']).strftime('%b %-d')}")
                st.text(d["body"])

with st.expander("Danger zone"):
    if st.button("Delete this firm and its history"):
        db.delete_firm(sel)
        st.session_state.pop("firm_id", None)
        st.rerun()
