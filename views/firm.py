import urllib.parse

import pandas as pd
import streamlit as st

from lib import db, outlook, ui
from lib.drafter import DEFAULT_MODEL, draft_email

OUTLOOK_SETUP = """
**Open in Outlook** already works with no setup: it opens a pre-filled email in Outlook on the web, and closing it
without sending keeps it in your Drafts folder.

For one click straight into Drafts, register an app in **entra.microsoft.com** (App registrations > New registration):

1. Platform **Web**, redirect URI = this app's address, e.g. `https://your-app.streamlit.app/`
2. API permissions: Microsoft Graph > **Delegated** > `Mail.ReadWrite`, `offline_access`, `User.Read`
3. Certificates & secrets > New client secret; copy its **Value**
4. In Streamlit Secrets add:

```toml
[microsoft]
tenant_id = "Directory (tenant) ID"
client_id = "Application (client) ID"
client_secret = "the secret Value"
redirect_uri = "https://your-app.streamlit.app/"
```

Then use **Connect Outlook** here. The app only ever reaches your own mailbox and can't send.
"""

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
try:
    ms = dict(st.secrets["microsoft"])
except Exception:
    ms = {}
if not api_key:
    st.info("Add your Anthropic API key to secrets ([anthropic] api_key) to draft emails with Claude.")
else:
    app = settings["app"]
    if not app.get("business_address"):
        st.warning("Add your business mailing address on Settings > You and your business. "
                   "Every cold email needs it (CAN-SPAM); the draft shows a placeholder until you do.")
    c1, c2 = st.columns([3, 1])
    step_text = c1.text_input(
        "What this email is for", r["do_next"] or r["next_sequence_step"] or "Day 1: personal email",
        key=f"step_{sel}",
        help="Tells Claude which email to write. Pre-filled with this firm's next step. You can type your own, "
             "e.g. 'follow up after our meeting, send the proposal' or 'thank them for the referral'.")
    if c2.button("Draft with Claude", type="primary", width="stretch",
                 help="Reads their website, this record and the touch history, then writes a short email "
                      "in your voice. Nothing is sent."):
        th = touches[touches["firm_id"] == sel] if len(touches) else touches
        history = [{"date": ui.date_str(t["touch_date"]), "channel": t["channel"], "outcome": t["outcome"],
                    "notes": t["notes"]} for _, t in th.sort_values("touch_date").iterrows()] if len(th) else []
        with st.spinner("Reading their website and drafting (about 15 seconds)..."):
            try:
                out = draft_email(api_key, r.to_dict(), app, step_text,
                                  model=ui.secret("anthropic", "model", DEFAULT_MODEL), history=history)
                st.session_state[f"draft_{sel}"] = out
                # Write straight into the widgets so a new draft always replaces the old text.
                st.session_state[f"subj_{sel}"] = out["subject"]
                st.session_state[f"body_{sel}"] = out["body"]
                st.session_state.pop(f"outlook_{sel}", None)
            except Exception as e:  # show the API error plainly
                st.error(f"Drafting failed: {e}")
    out = st.session_state.get(f"draft_{sel}")
    if out:
        notes_shown = []
        if not out.get("used_website"):
            notes_shown.append("their website couldn't be read, so it used only this record. Add a line to "
                               "Research notes or Personal detail for a more personal opener")
        if out.get("warnings"):
            notes_shown.append("check before sending: it " + "; ".join(out["warnings"]))
        for n in notes_shown:
            st.caption("Note: " + n + ".")
        subject = st.text_input("Subject", key=f"subj_{sel}")
        body = st.text_area("Body", key=f"body_{sel}", height=340,
                            help="Edit freely. The signature, address and opt-out line are added for you.")
        to = r["email"] or ""
        conn = db.get_token("outlook") if outlook.configured(ms) else None
        b1, b2, b3 = st.columns(3)
        if conn:
            if b1.button("Save to Outlook drafts", type="primary", width="stretch",
                         help=f"Creates a draft in {conn['account'] or 'your'} Drafts folder"
                              + (f", addressed to {to}" if to else " with no recipient (this firm has no email yet)")
                              + ". Nothing is sent."):
                try:
                    token, new_refresh = outlook.access_token(ms, conn["secret"])
                    if new_refresh:
                        db.set_token("outlook", new_refresh)
                    res = outlook.save_draft(token, subject, body, to)
                    db.save_draft(sel, subject, body, status="Outlook draft")
                    st.session_state[f"outlook_{sel}"] = res.get("web_link") or "saved"
                except Exception as e:
                    st.error(str(e))
        else:
            b1.link_button("Open in Outlook", outlook.compose_link(subject, body, to), type="primary",
                           width="stretch",
                           help="Opens a pre-filled email in Outlook on the web. Close it without sending and "
                                "Outlook keeps it in your Drafts folder.")
        if b2.button("Save in this app", width="stretch", help="Keeps this version under Saved drafts below."):
            db.save_draft(sel, subject, body)
            st.toast("Draft saved")
        if conn:
            b3.link_button("Open in Outlook", outlook.compose_link(subject, body, to), width="stretch",
                           help="Opens a pre-filled email in Outlook on the web instead.")
        saved_link = st.session_state.get(f"outlook_{sel}")
        if saved_link:
            msg = "Saved to your Outlook Drafts folder" + ("" if to else " (add the recipient there)") + "."
            if saved_link.startswith("http"):
                st.success(msg + f" [Open the draft]({saved_link})")
            else:
                st.success(msg)
        st.caption("Nothing is sent from here. Send it yourself from Outlook, then log the touch above.")
    if outlook.configured(ms):
        conn = db.get_token("outlook")
        with st.expander("Outlook connection: " + (f"connected as {conn['account']}" if conn else "not connected"),
                         expanded=not conn):
            if conn:
                st.caption("Drafts go straight into your Outlook Drafts folder. The app can't send email.")
                if st.button("Disconnect Outlook"):
                    db.delete_token("outlook")
                    outlook.forget()
                    st.rerun()
            else:
                st.caption("Sign in with Microsoft once and approve \"Read and write access to your mail\". "
                           "After that, Save to Outlook drafts puts drafts straight into your Drafts folder.")
                if st.button("Connect Outlook", type="primary"):
                    state = outlook.new_state()
                    db.set_token("outlook_state", state)
                    st.session_state["ms_url"] = outlook.sign_in_url(ms, state)
                if st.session_state.get("ms_url"):
                    st.link_button("Sign in with Microsoft", st.session_state["ms_url"])
    else:
        with st.expander("Set up one-click Outlook drafts (optional)"):
            st.markdown(OUTLOOK_SETUP)
    saved = db.drafts(sel)
    if len(saved):
        with st.expander(f"Saved drafts ({len(saved)})"):
            for _, d in saved.iterrows():
                st.markdown(f"**{d['subject']}** · {pd.to_datetime(d['created_at']).strftime('%b %-d')} · {d['status']}")
                st.text(d["body"])

with st.expander("Danger zone"):
    if st.button("Delete this firm and its history"):
        db.delete_firm(sel)
        st.session_state.pop("firm_id", None)
        st.rerun()
