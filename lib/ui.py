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
        )
        step_opts = ["None"] + [str(s) for s in seq["step"]]
        step = c2.selectbox(
            "Sequence step", step_opts,
            index=step_opts.index(str(next_step)) if next_step else 0, key=f"st_{key}",
        )
        outcome = c3.selectbox("Outcome", outcomes, key=f"oc_{key}")
        c4, c5 = st.columns([1, 2])
        when = c4.date_input("Date", value=today(), key=f"dt_{key}", format="MM/DD/YYYY")
        notes = c5.text_input("Notes", key=f"nt_{key}")
        c6, c7 = st.columns([1, 1])
        stage_choice = c6.selectbox(
            "Move stage to", ["(keep " + firm["stage"] + ")"] + stages, key=f"sg_{key}",
            help="Defaults to keeping the stage. Booked or held free hours usually move the firm forward.",
        )
        clear_action = c7.checkbox(
            "Clear the typed next action", value=bool(firm.get("next_action")),
            key=f"ca_{key}", help="Tick when this touch completed the action you typed on the firm.",
        )
        if st.form_submit_button("Log touch", type="primary"):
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
