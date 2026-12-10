"""Shared Streamlit pieces used by several pages."""
from __future__ import annotations

import datetime as dt
import hmac
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from lib import db
from lib.pipeline import OUTCOME_STAGE, enrich

TZ = ZoneInfo("America/New_York")


def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def secret(section: str, key: str, default=None):
    try:
        return st.secrets[section][key]
    except Exception:
        return default


def secret_section(section: str) -> dict:
    try:
        return dict(st.secrets[section])
    except Exception:
        return {}


def require_login() -> None:
    """Simple password gate. Skipped when no password is set in secrets."""
    pw = secret("app", "password")
    if not pw or st.session_state.get("authed"):
        return
    st.title("The Efficient Firm")
    with st.form("login"):
        entered = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if hmac.compare_digest(entered, str(pw)):
                st.session_state["authed"] = True
                st.rerun()
            st.error("Wrong password.")
    st.stop()


def load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    settings = db.settings()
    firms = db.firms()
    touches = db.touches()
    f = enrich(firms, touches, settings)
    text_cols = ["name", "segment", "town", "staff_size", "owner_name", "email", "phone", "website",
                 "personal_detail", "source", "stage", "next_action", "notes", "research_notes",
                 "address", "lost_reason", "place_id"]
    f[text_cols] = f[text_cols].astype(object).where(f[text_cols].notna(), "")
    if len(touches):
        for c in ("outcome", "notes"):
            touches[c] = touches[c].astype(object).where(touches[c].notna(), "")
    return f, touches, settings


def require_firms(f: pd.DataFrame, what: str = "this page") -> None:
    """Friendly stop for pages that need at least one firm."""
    if len(f):
        return
    st.info(f"No firms in your pipeline yet, so there's nothing for {what} to show. "
            "Build your list on the Lead finder page (Find new firms), or add one on Pipeline > Add a firm.")
    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("Go to Lead finder", type="primary"):
        st.switch_page("views/lead_finder.py")
    if c2.button("Go to Pipeline"):
        st.switch_page("views/pipeline.py")
    st.stop()


def home(settings: dict) -> tuple[float, float] | None:
    app = settings["app"]
    try:
        return float(app.get("home_lat")), float(app.get("home_lon"))
    except (TypeError, ValueError):
        return None


def money(v) -> str:
    return "" if v is None or pd.isna(v) else f"${v:,.0f}"


def date_str(d) -> str:
    if d is None or (isinstance(d, float) and pd.isna(d)) or pd.isna(d):
        return ""
    return pd.to_datetime(d).strftime("%a %-m/%-d")


def open_firm(firm_id: int) -> None:
    st.session_state["firm_id"] = int(firm_id)
    st.switch_page("views/firm.py")


def touch_form(firm: pd.Series, settings: dict, key: str, compact: bool = False) -> None:
    """Log a touch. Prefills the next sequence step and suggests a stage change."""
    seq = settings["sequence"]
    channels = db.options("channel")
    outcomes = [""] + db.options("outcome")
    stages = db.options("stage")

    next_step = None
    if firm["stage"] in ("Prospect", "Contacted") and firm["steps_done"] < len(seq):
        next_step = int(firm["steps_done"]) + 1
    default_channel = (
        seq.set_index("step").loc[next_step, "channel"] if next_step else "Email"
    )

    with st.form(f"touch_{key}", clear_on_submit=True, border=not compact):
        c1, c2, c3 = st.columns([1, 1, 1])
        channel = c1.selectbox(
            "Channel", channels,
            index=channels.index(default_channel) if default_channel in channels else 0,
            key=f"ch_{key}",
            help="How you reached them. Email, LinkedIn, Call and Drop-in count as touches on the scorecard; "
                 "'Warm intro ask' counts toward introductions.",
        )
        step_opts = ["None"] + [str(s) for s in seq["step"]]
        step = c2.selectbox(
            "Sequence step", step_opts,
            index=step_opts.index(str(next_step)) if next_step else 0, key=f"st_{key}",
            help="Which of the 6 sequence steps this touch completes; pre-filled with the next one. Choose None "
                 "for touches outside the sequence (meetings, follow-ups). This is what moves the firm along.",
        )
        outcome = c3.selectbox("Outcome", outcomes, key=f"oc_{key}",
                               help="What happened. Replied or Booked free hour moves a firm to Conversation, "
                                    "Free hour held to Discovery, Paid next step agreed to Proposal, Not interested "
                                    "to Nurture, unless you pick a stage yourself.")
        c4, c5 = st.columns([1, 2])
        when = c4.date_input("Date", value=today(), key=f"dt_{key}", format="MM/DD/YYYY",
                             help="When the touch happened. Back-date it if you forgot to log yesterday's.")
        notes = c5.text_input("Notes", key=f"nt_{key}", help="Anything worth remembering: who answered, what they said.")
        c6, c7 = st.columns([1, 1])
        stage_choice = c6.selectbox(
            "Move stage to", ["(keep " + firm["stage"] + ")"] + stages, key=f"sg_{key}",
            help="Leave as keep and the app moves the stage for you based on the outcome (and logging step 1 "
                 "moves a Prospect to Contacted). Pick a stage to override.",
        )
        clear_action = c7.checkbox(
            "Clear the typed next action", value=bool(firm.get("next_action")),
            key=f"ca_{key}", help="Tick when this touch completed the action you typed on the firm.",
        )
        if st.form_submit_button("Log touch", type="primary",
                                 help="Saves the touch; the firm's next step and due date update right away."):
            new_stage = None if stage_choice.startswith("(keep") else stage_choice
            if new_stage is None and outcome in OUTCOME_STAGE and firm["stage"] in ("Prospect", "Contacted"):
                new_stage = OUTCOME_STAGE[outcome]
            if new_stage is None and step == "1" and firm["stage"] == "Prospect":
                new_stage = "Contacted"
            db.log_touch(
                int(firm["id"]), channel, when,
                None if step == "None" else int(step), outcome or None, notes,
                new_stage=new_stage, clear_next_action=clear_action,
            )
            st.toast(f"Logged {channel.lower()} for {firm['name']}" + (f" · moved to {new_stage}" if new_stage else ""))
            st.rerun()
