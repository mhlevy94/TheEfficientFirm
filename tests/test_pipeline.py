import datetime as dt
import json
from pathlib import Path

import pandas as pd

from lib.pipeline import due_items, enrich, funnel, haversine_miles, scorecard, week_start

SEED = json.loads((Path(__file__).resolve().parents[1] / "db/seed/settings.json").read_text())
SETTINGS = {
    "sequence": pd.DataFrame(SEED["sequence_steps"]),
    "segments": pd.DataFrame(SEED["segments"], columns=["name", "fit"]),
    "size_bands": pd.DataFrame(SEED["size_bands"], columns=["band", "est_value", "basis"]),
    "targets": pd.DataFrame(SEED["targets"]),
    "lists": SEED["lists"],
    "app": SEED["app_settings"],
}
D = dt.date


def firms():
    return pd.DataFrame([
        # contacted twice: next is step 3 (call), due start + 5 - 1
        dict(id=1, name="A", segment="Title and escrow", staff_size="4-10", stage="Contacted",
             date_added=D(2026, 12, 9), next_action=None, next_action_date=None, won_date=None, won_value=None),
        # not started, typed start date in January
        dict(id=2, name="B", segment="Insurance agency", staff_size="11-25", stage="Prospect",
             date_added=D(2026, 12, 10), next_action=None, next_action_date=D(2027, 1, 5), won_date=None, won_value=None),
        # typed action overrides sequence
        dict(id=3, name="C", segment="Real estate law", staff_size=None, stage="Won",
             date_added=D(2026, 12, 8), next_action="Ask for intros", next_action_date=D(2026, 12, 11),
             won_date=D(2026, 12, 8), won_value=3500.0),
    ])


def touches():
    return pd.DataFrame([
        dict(id=1, firm_id=1, touch_date=D(2026, 12, 9), channel="Email", sequence_step=1, outcome="Sent"),
        dict(id=2, firm_id=1, touch_date=D(2026, 12, 10), channel="LinkedIn", sequence_step=2, outcome="Sent"),
        dict(id=3, firm_id=1, touch_date=D(2026, 12, 10), channel="Meeting", sequence_step=None, outcome="Free hour held"),
    ])


def test_sequence_matches_sheet():
    f = enrich(firms(), touches(), SETTINGS).set_index("id")
    assert f.at[1, "steps_done"] == 2
    assert f.at[1, "sequence_start"] == D(2026, 12, 9)
    assert f.at[1, "last_touch"] == D(2026, 12, 10)
    assert f.at[1, "next_sequence_step"].startswith("Day 5")
    assert f.at[1, "due"] == D(2026, 12, 14)  # day 5 is Sunday 12/13 -> Monday
    assert f.at[1, "next_channel"] == "Call"


def test_typed_start_date_before_sequence():
    f = enrich(firms(), touches(), SETTINGS).set_index("id")
    assert f.at[2, "steps_done"] == 0
    assert f.at[2, "due"] == D(2027, 1, 5)
    assert f.at[2, "do_next"].startswith("Day 1")


def test_typed_action_overrides():
    f = enrich(firms(), touches(), SETTINGS).set_index("id")
    assert f.at[3, "do_next"] == "Ask for intros"
    assert f.at[3, "due"] == D(2026, 12, 11)


def test_opportunity_sizing():
    f = enrich(firms(), touches(), SETTINGS).set_index("id")
    assert f.at[1, "weighted_value"] == 6000  # fit 3
    assert round(f.at[2, "weighted_value"]) == 6667  # 10000 * 2 / 3
    assert pd.isna(f.at[3, "rank"])  # won firms are not ranked
    assert f.at[2, "rank"] == 1


def test_due_items():
    f = enrich(firms(), touches(), SETTINGS)
    due = due_items(f, D(2026, 12, 14))
    assert list(due["name"]) == ["C", "A"]


def test_scorecard_counts():
    f = enrich(firms(), touches(), SETTINGS)
    sc = scorecard(f, touches(), SETTINGS, [week_start(D(2026, 12, 10))]).iloc[0]
    assert sc["touches"] == 2  # meeting is not a touch channel
    assert sc["free_hours"] == 1
    assert sc["new_prospects"] == 3


def test_funnel_uses_history():
    f = enrich(firms(), touches(), SETTINGS)
    hist = pd.DataFrame([dict(firm_id=2, to_stage="Discovery")])
    fu = funnel(f, hist, SEED["lists"]["stage"]).set_index("stage")
    assert fu.at["Prospect", "firms"] == 3
    assert fu.at["Discovery", "firms"] == 2  # B via history, C because Won is past Discovery
    assert fu.at["Won", "firms"] == 1


def test_haversine():
    assert haversine_miles(26.1224, -80.1373, 26.3683, -80.1289) == 17.0  # Fort Lauderdale to Boca Raton


def test_empty_pipeline():
    empty_f = firms().iloc[0:0]
    empty_t = touches().iloc[0:0]
    f = enrich(empty_f, empty_t, SETTINGS)
    assert len(f) == 0 and "due" in f and "do_next" in f
    assert len(due_items(f, D(2026, 12, 10))) == 0
    sc = scorecard(f, empty_t, SETTINGS, [week_start(D(2026, 12, 10))])
    assert sc.iloc[0]["touches"] == 0
    fu = funnel(f, pd.DataFrame(columns=["firm_id", "to_stage"]), SEED["lists"]["stage"])
    assert fu["firms"].sum() == 0
