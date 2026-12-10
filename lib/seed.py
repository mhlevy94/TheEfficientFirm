"""Create the schema and load the seed data. Used by scripts/import_seed.py and the app's first-run setup."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
NUMERIC = {"lat", "lon", "miles_from_home", "quoted_value", "won_value"}


def is_set_up(eng: sa.Engine) -> bool:
    with eng.connect() as conn:
        return conn.execute(sa.text("select to_regclass('public.firms') is not null")).scalar_one()


FIRM_COLUMNS = {
    "name", "segment", "town", "staff_size", "owner_name", "email", "phone", "website",
    "personal_detail", "source", "date_added", "stage", "next_action", "next_action_date", "notes",
    "research_notes", "address", "lat", "lon", "miles_from_home", "place_id", "quoted_value",
    "won_value", "won_date", "lost_reason",
}


def seed(eng: sa.Engine, reset: bool = False, firms_csv: str | None = None,
         app_settings: dict | None = None) -> int:
    """Create tables (idempotent) and load default settings.

    firms_csv: text of a firms CSV to import (the private export kept outside the repo).
    app_settings: values that override the defaults, e.g. home address.
    Returns the number of firms added.
    """
    with eng.begin() as conn:
        if reset:
            conn.execute(sa.text(
                "drop table if exists email_drafts, stage_history, touches, firms, sequence_steps, "
                "targets, segments, size_bands, list_values, weekly_inputs, app_settings, ads_daily, "
                "lead_searches cascade"))
        conn.execute(sa.text((ROOT / "db" / "schema.sql").read_text()))

        s = json.loads((ROOT / "db" / "seed" / "settings.json").read_text())
        for r in s["sequence_steps"]:
            conn.execute(sa.text(
                "insert into sequence_steps values (:step, :day_offset, :channel, :action) "
                "on conflict (step) do nothing"), r)
        for r in s["targets"]:
            conn.execute(sa.text(
                "insert into targets values (:measure, :label, :weekly_target, :sort) "
                "on conflict (measure) do nothing"), r)
        for i, (name, fit) in enumerate(s["segments"]):
            conn.execute(sa.text(
                "insert into segments values (:n, :f, :s) on conflict (name) do nothing"),
                {"n": name, "f": fit, "s": i})
        for i, (band, val, basis) in enumerate(s["size_bands"]):
            conn.execute(sa.text(
                "insert into size_bands values (:b, :v, :basis, :s) on conflict (band) do nothing"),
                {"b": band, "v": val, "basis": basis, "s": i})
        for i, (q, seg) in enumerate(s.get("lead_searches", [])):
            conn.execute(sa.text(
                "insert into lead_searches (query, segment, sort) values (:q, :g, :s) on conflict (query) do nothing"),
                {"q": q, "g": seg, "s": i})
        for kind, values in s["lists"].items():
            for i, v in enumerate(values):
                conn.execute(sa.text(
                    "insert into list_values values (:k, :v, :s) on conflict do nothing"),
                    {"k": kind, "v": v, "s": i})
        for k, v in s["app_settings"].items():
            conn.execute(sa.text(
                "insert into app_settings values (:k, :v) on conflict (key) do nothing"),
                {"k": k, "v": v})
        for k, v in (app_settings or {}).items():
            if v:
                conn.execute(sa.text(
                    "insert into app_settings values (:k, :v) "
                    "on conflict (key) do update set value = excluded.value"), {"k": k, "v": str(v)})

        existing = {r[0] for r in conn.execute(sa.text("select lower(name) from firms"))}
        added = 0
        if firms_csv is None:
            local = ROOT / "db" / "seed" / "firms.csv"   # git-ignored; present only on your machine
            firms_csv = local.read_text() if local.exists() else ""
        if firms_csv:
            for row in csv.DictReader(io.StringIO(firms_csv)):
                row = {k: v for k, v in row.items() if k in FIRM_COLUMNS}
                if not row.get("name"):
                    continue
                if row["name"].lower() in existing:
                    continue
                existing.add(row["name"].lower())
                vals = {k: (v if v != "" else None) for k, v in row.items()}
                vals["stage"] = vals.get("stage") or "Prospect"
                for k in NUMERIC:
                    if vals.get(k) is not None:
                        vals[k] = float(vals[k])
                cols = ", ".join(vals)
                fid = conn.execute(sa.text(
                    f"insert into firms ({cols}) values ({', '.join(':' + c for c in vals)}) returning id"),
                    vals).scalar_one()
                conn.execute(sa.text(
                    "insert into stage_history (firm_id, from_stage, to_stage, changed_on) "
                    "values (:f, null, :s, :d)"),
                    {"f": fid, "s": vals.get("stage") or "Prospect", "d": vals.get("date_added")})
                added += 1
    return added
