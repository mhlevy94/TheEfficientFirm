"""Pure pipeline logic: the same rules the Google Sheet used, in pandas.

Kept free of Streamlit and the database so it can be unit-tested.
"""
from __future__ import annotations

import datetime as dt
import math

import pandas as pd

SEQUENCE_STAGES = ("Prospect", "Contacted")
CLOSED_STAGES = ("Won", "Lost")
OPEN_STAGES = ("Prospect", "Contacted", "Conversation", "Discovery", "Proposal", "Nurture")

# Outcome -> stage it usually moves a firm to (offered as a default, never forced)
OUTCOME_STAGE = {
    "Replied": "Conversation",
    "Booked free hour": "Conversation",
    "Free hour held": "Discovery",
    "Paid next step agreed": "Proposal",
    "Not interested": "Nurture",
}


def _to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.date


def enrich(firms: pd.DataFrame, touches: pd.DataFrame, settings: dict) -> pd.DataFrame:
    """Add sequence, due-date and opportunity columns to the firms table."""
    f = firms.copy()
    for col in ("date_added", "next_action_date", "won_date"):
        if col in f:
            f[col] = _to_date(f[col])

    seq = settings["sequence"].set_index("step")
    n_steps = int(seq.index.max()) if len(seq) else 6
    skip_weekends = str(settings.get("app", {}).get("skip_weekends", "yes")).lower() in ("yes", "true", "1")

    t = touches.copy()
    if len(t):
        t["touch_date"] = _to_date(t["touch_date"])
        g = t.groupby("firm_id")
        steps_done = g["sequence_step"].max()
        last_touch = g["touch_date"].max()
        start = t[t["sequence_step"] == 1].groupby("firm_id")["touch_date"].min()
        n_touches = g.size()
    else:
        steps_done = last_touch = start = n_touches = pd.Series(dtype=object)

    f["steps_done"] = f["id"].map(steps_done).fillna(0).astype(int)
    f["sequence_start"] = f["id"].map(start)
    f["last_touch"] = f["id"].map(last_touch)
    f["touch_count"] = f["id"].map(n_touches).fillna(0).astype(int)

    def next_step(r):
        if r["stage"] not in SEQUENCE_STAGES:
            return None
        if r["steps_done"] >= n_steps:
            return "Sequence done: move to Nurture"
        nxt = r["steps_done"] + 1
        return seq.loc[nxt, "action"] if nxt in seq.index else None

    def next_channel(r):
        if r["stage"] not in SEQUENCE_STAGES or r["steps_done"] >= n_steps:
            return None
        nxt = r["steps_done"] + 1
        return seq.loc[nxt, "channel"] if nxt in seq.index else None

    def seq_due(r):
        if r["next_sequence_step"] is None:
            return None
        if r["steps_done"] >= n_steps:
            return r["last_touch"]
        if r["steps_done"] == 0:
            return r["date_added"]
        start_d = r["sequence_start"]
        if start_d is None or (isinstance(start_d, float) and math.isnan(start_d)):
            return None
        offset = int(seq.loc[r["steps_done"] + 1, "day_offset"])
        due = start_d + dt.timedelta(days=offset - 1)
        if skip_weekends and due.weekday() >= 5:  # Saturday or Sunday -> Monday
            due += dt.timedelta(days=7 - due.weekday())
        return due

    def rowwise(fn):
        # DataFrame.apply returns a DataFrame (not a Series) when there are no rows
        return pd.Series([fn(r) for _, r in f.iterrows()], index=f.index, dtype=object)

    f["next_sequence_step"] = rowwise(next_step)
    f["next_channel"] = rowwise(next_channel)
    f["sequence_due"] = rowwise(seq_due)

    has_action = f["next_action"].fillna("").astype(str).str.strip() != ""
    has_date = f["next_action_date"].notna()
    f["do_next"] = f["next_action"].where(has_action, f["next_sequence_step"])
    # A typed date wins when there is a typed action, or before the sequence starts
    use_date = has_date & (has_action | (f["steps_done"] == 0))
    f["due"] = f["next_action_date"].where(use_date, f["sequence_due"])

    # Opportunity sizing
    fit = dict(zip(settings["segments"]["name"], settings["segments"]["fit"]))
    value = dict(zip(settings["size_bands"]["band"], settings["size_bands"]["est_value"].astype(float)))
    f["fit"] = f["segment"].map(fit).fillna(1).astype(int)
    f["est_value"] = f["staff_size"].map(value)
    f["weighted_value"] = f["est_value"] * f["fit"] / 3
    open_mask = ~f["stage"].isin(CLOSED_STAGES) & f["weighted_value"].notna()
    f["rank"] = f.loc[open_mask, "weighted_value"].rank(ascending=False, method="min")
    return f


def due_items(f: pd.DataFrame, today: dt.date, horizon_days: int = 0) -> pd.DataFrame:
    """Firms due on or before today + horizon, oldest first."""
    limit = today + dt.timedelta(days=horizon_days)
    d = f.loc[f["due"].notna()].copy()
    # Explicit boolean masks with .loc: an empty object Series used with [] selects columns, not rows
    in_window = pd.Series([x <= limit for x in d["due"]], index=d.index, dtype=bool)
    d = d.loc[in_window]
    still_open = ~d["stage"].isin(CLOSED_STAGES) | d["next_action"].fillna("").ne("")
    d = d.loc[still_open].copy()
    d["overdue_days"] = pd.Series([(today - x).days for x in d["due"]], index=d.index, dtype=int)
    return d.sort_values(["due", "rank"], na_position="last")


def week_start(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def scorecard(f: pd.DataFrame, touches: pd.DataFrame, settings: dict, weeks: list[dt.date],
              manual: dict | None = None) -> pd.DataFrame:
    """Weekly counts for the measures on the Targets table."""
    app = settings["app"]
    touch_channels = [c.strip() for c in app.get("touch_channels", "Email,LinkedIn,Call,Drop-in").split(",")]
    t = touches.copy()
    if len(t):
        t["touch_date"] = _to_date(t["touch_date"])
        t["week"] = t["touch_date"].apply(week_start)
    fa = f.copy()
    fa["week"] = fa["date_added"].apply(lambda x: week_start(x) if x else None)
    rows = []
    for w in weeks:
        tw = t[t["week"] == w] if len(t) else t
        row = {
            "week": w,
            "new_prospects": int((fa["week"] == w).sum()),
            "touches": int(tw["channel"].isin(touch_channels).sum()) if len(tw) else 0,
            "intro_asks": int((tw["channel"] == "Warm intro ask").sum()) if len(tw) else 0,
            "free_hours": int((tw["outcome"] == "Free hour held").sum()) if len(tw) else 0,
            "paid_steps": int((tw["outcome"] == "Paid next step agreed").sum()) if len(tw) else 0,
            "reviews": int((tw["outcome"] == "Review requested").sum()) if len(tw) else 0,
            "reels": (manual or {}).get(str(w), 0),
        }
        rows.append(row)
    return pd.DataFrame(rows)


def funnel(f: pd.DataFrame, history: pd.DataFrame, stages: list[str]) -> pd.DataFrame:
    """How many firms ever reached each stage (using stage history plus current stage)."""
    order = [s for s in stages if s not in ("Lost", "Nurture")]
    rank = {s: i for i, s in enumerate(order)}
    reached: dict[int, int] = {}
    for fid, stage in zip(f["id"], f["stage"]):
        reached[fid] = rank.get(stage, 0)
    if len(history):
        for fid, stage in zip(history["firm_id"], history["to_stage"]):
            if stage in rank and fid in reached:
                reached[fid] = max(reached[fid], rank[stage])
    counts = []
    for s in order:
        n = sum(1 for v in reached.values() if v >= rank[s])
        counts.append({"stage": s, "firms": n})
    out = pd.DataFrame(counts)
    out["conversion_from_previous"] = out["firms"] / out["firms"].shift(1)
    out["conversion_from_start"] = out["firms"] / out["firms"].iloc[0] if len(out) and out["firms"].iloc[0] else None
    return out


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)
