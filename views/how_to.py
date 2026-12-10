import streamlit as st

from lib import db

settings = db.settings()
app = settings["app"]
seq = settings["sequence"]
targets = settings["targets"]

st.title("How to use this app")
st.caption("The short version first, then each page in detail. Hover over the ? icons next to labels anywhere in the app for "
           "quick explanations.")

st.subheader("The idea in one paragraph")
st.write(
    "Every firm in your pipeline moves through a **6-step outreach sequence** (email, LinkedIn, call, drop-in, "
    "email, closing email). The app works out who is due today, you do the step and **log the touch**, and the "
    "app moves that firm to its next step. When someone responds, you move them through the **stages** "
    "(Conversation → Discovery → Proposal → Won). The dashboards show whether the weekly activity is turning "
    "into free first hours and paid work."
)

st.subheader("Your daily routine")
st.markdown(
    """
1. **Open Today.** Everything due today or overdue is listed, oldest first, with the step to do.
2. **Do the step** (send the email, make the call, drop in) and click **Log touch** on that firm. The sequence
   step is pre-selected, so most touches are one click.
3. **If they respond,** pick the outcome (*Replied*, *Booked free hour*, *Free hour held*...). The app moves the
   firm to the matching stage for you, or choose a stage yourself in **Move stage to**.
4. **Friday:** check the **Weekly scorecard**, enter Reels posted, and look at the **Conversion dashboard**.
"""
)

st.subheader("The sequence")
st.write("Day numbers count from the first email (day 1). Steps that land on a weekend move to Monday "
         f"(currently **{'on' if str(app.get('skip_weekends', 'yes')).lower() in ('yes', 'true', '1') else 'off'}**).")
st.dataframe(seq.rename(columns={"step": "Step", "day_offset": "Day", "channel": "Channel", "action": "What to do"}),
             hide_index=True, width="stretch")
st.caption("Change the steps or days on Settings > Sequence.")

with st.expander("How the due date is worked out", expanded=False):
    st.markdown(
        """
- **Before the sequence starts:** the firm is due on its **Next action date** (the start week it was scheduled
  for), or on the day it was added if there is no date.
- **During the sequence:** due on the next step's day, counted from the date you logged step 1.
- **Typed next action:** if you type a **Next action** with a date on a firm (for example "Send Setup quote" on
  Tuesday), that wins over the sequence until you clear it. The touch logger offers to clear it for you.
- **After step 6:** the firm shows "Sequence done: move to Nurture". Move it to Nurture so it joins the Office
  Hours invite list.
"""
    )

with st.expander("Stages and what they mean"):
    st.markdown(
        """
| Stage | Meaning |
|---|---|
| **Prospect** | On the list, not contacted yet |
| **Contacted** | At least one sequence touch (logging step 1 moves a Prospect here automatically) |
| **Conversation** | They replied or booked a free first hour |
| **Discovery** | The free first hour happened |
| **Proposal** | A paid next step is agreed or a quote is out |
| **Won** | Paying client. Enter the **Won value** on the Firm page so revenue counts |
| **Lost** | Said no. Add a **Lost reason** |
| **Nurture** | Not now: finished the sequence or asked to wait. Invite them to Office Hours |
"""
    )

st.subheader("Each page")
pages = {
    "Today": "Your work queue: who is due today or overdue, with a touch logger on each. Below it, what's coming "
             "in the next 7 days.",
    "Pipeline": "**Board** shows firms by stage with their weighted value. **Table** lets you edit many firms at "
                "once (click a cell, change it, then **Save changes**). **Add a firm** for someone you met.",
    "Firm": "Everything about one firm: details, next action, deal values (quoted, won), touch history, stage "
            "changes, and the **email drafter**. It reads their website, this record and the touch history, "
            "then writes a short email in your voice for whatever you type in *What this email is for* (a first "
            "email, a follow-up, a proposal nudge). **Open in Outlook** opens it pre-filled in Outlook on the "
            "web (close without sending to keep it in Drafts); once Outlook is connected, **Save to Outlook drafts** "
            "puts it straight into your Drafts folder, addressed to the firm's email if you have one. Nothing is ever sent from the app: you "
            "review and send it from Outlook, then log the touch. The better your Research notes and Personal "
            "detail, the more personal the opener.",
    "Touch log": "Every touch you've logged, with filters. Log a touch for any firm here, or undo one you logged "
                 "by mistake.",
    "Conversion dashboard": "The funnel (how many firms reached each stage), stage-to-stage conversion, weekly "
                            "touches, free hours, wins and revenue, and which segments and sources are working.",
    "Weekly scorecard": "This week's numbers against your targets (green = met, red = missed), and past weeks. "
                        "Type Reels posted here each Friday.",
    "Google Ads": "Spend, clicks, cost per click, conversions and budget pacing from your Google Ads account "
                  "(synced daily by a script in Google Ads). Set a firm's Source to *Google Ads* when an ad lead "
                  "joins the pipeline, and this page shows cost per lead and per client.",
    "Lead finder": "**Find new firms** re-runs your saved Google Maps searches around home and adds firms you "
                   "don't have yet, scheduled after your last planned week. **One-off search** finds a specific "
                   "kind of firm in a specific town.",
    "Drop-in map": "Firms due a visit, colored by stage, bigger dots for bigger opportunities. **Open a route** "
                   "builds a Google Maps route from home through up to 9 stops.",
    "Settings": "Sequence, weekly targets, opportunity sizing, lead sources (searches, towns, excluded chains), "
                "dropdown lists, your details, and CSV import.",
}
for name, text in pages.items():
    with st.expander(name):
        st.markdown(text)

st.subheader("Opportunity sizing")
st.write(
    "**Weighted value = estimated first-year value × segment fit ÷ 3.** The first-year value comes from the firm's "
    "staff size (Settings > Opportunity sizing); fit is 3 for law and title firms, 2 for insurance, financial, "
    "mortgage, property management, real estate and CPAs, 1 for others. **Rank 1** is the biggest open "
    "opportunity. Staff sizes from Google Maps are rough estimates: correct them on the Firm page as you learn more."
)

st.subheader("Weekly targets")
t = targets.dropna(subset=["weekly_target"])
st.markdown("\n".join(f"- {r['label']}: **{int(r['weekly_target'])}**" for _, r in t.iterrows()))
st.caption("Change them on Settings > Weekly targets.")

st.subheader("Rules that keep outreach clean")
st.markdown(
    """
- Every cold email needs your **business mailing address** and an easy opt-out (CAN-SPAM). Add the address on
  Settings > You and your business; the drafter includes it.
- **Dial calls by hand** and don't send automated texts (Florida's telemarketing law).
- Send a written recap within 24 hours of every meeting.
"""
)

st.subheader("Troubleshooting")
st.markdown(
    """
- **A page says there are no firms:** build the list on **Lead finder > Find new firms**, or upload a CSV there.
- **"Google's daily search limit ran out":** add the firms found so far, then click **Find new firms** again
  tomorrow; finished searches aren't repeated in the same session. You can raise the limit in Google Cloud >
  Places API (New) > Quotas.
- **Lead finder says to add a key:** the Google Places key goes in the app's secrets under `[google]`.
- **Google Ads page is empty:** the sync script in Google Ads has to be authorized and run once (Preview).
- **Something looks stale:** data refreshes within a minute; reload the page to force it.
"""
)
