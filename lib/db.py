"""Database access. Every read returns a pandas DataFrame; every write clears the read cache."""
from __future__ import annotations

import datetime as dt
import os
from typing import Any

import pandas as pd
import sqlalchemy as sa
import streamlit as st

FIRM_FIELDS = [
    "name", "segment", "town", "staff_size", "owner_name", "email", "phone", "website",
    "personal_detail", "source", "date_added", "stage", "next_action", "next_action_date",
    "notes", "research_notes", "address", "lat", "lon", "miles_from_home", "place_id",
    "quoted_value", "won_value", "won_date", "lost_reason",
]


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            url = st.secrets["database"]["url"]
        except Exception as exc:  # pragma: no cover - shown in the UI
            raise RuntimeError(
                "No database configured. Add [database] url = \"postgresql://...\" to "
                ".streamlit/secrets.toml (see README)."
            ) from exc
    # Supabase hands out postgres:// URLs; SQLAlchemy wants postgresql://
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    return url


@st.cache_resource(show_spinner=False)
def engine() -> sa.Engine:
    return sa.create_engine(_database_url(), pool_pre_ping=True, pool_size=3, max_overflow=2)


def _clear() -> None:
    st.cache_data.clear()


# ---------- reads ----------

@st.cache_data(ttl=60, show_spinner=False)
def read_sql(sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql(sa.text(sql), conn, params=params or {})


def firms() -> pd.DataFrame:
    return read_sql("select * from firms order by name")


def touches() -> pd.DataFrame:
    return read_sql(
        "select t.*, f.name as firm from touches t join firms f on f.id = t.firm_id "
        "order by t.touch_date desc, t.id desc"
    )


def stage_history() -> pd.DataFrame:
    return read_sql("select * from stage_history order by changed_on, id")


def drafts(firm_id: int) -> pd.DataFrame:
    return read_sql(
        "select * from email_drafts where firm_id = :f order by created_at desc", {"f": firm_id}
    )


PERSONAL_DEFAULT_KEYS = ("home_address", "home_lat", "home_lon", "sender_name", "sender_email",
                         "business_address")


def secret_defaults() -> dict[str, str]:
    """Personal defaults kept in Streamlit secrets ([defaults]), never in the public repo."""
    try:
        d = st.secrets["defaults"]
    except Exception:
        return {}
    return {k: str(d[k]) for k in PERSONAL_DEFAULT_KEYS if k in d and str(d[k]).strip()}


def with_defaults(app: dict) -> dict:
    """Values saved on the Settings page win; empty ones fall back to the secrets defaults."""
    out = dict(app)
    for k, v in secret_defaults().items():
        if not (out.get(k) or "").strip():
            out[k] = v
    return out


@st.cache_data(ttl=300, show_spinner=False)
def settings() -> dict[str, Any]:
    """All settings tables in one dict."""
    with engine().connect() as conn:
        seq = pd.read_sql(sa.text("select * from sequence_steps order by step"), conn)
        targets = pd.read_sql(sa.text("select * from targets order by sort"), conn)
        segs = pd.read_sql(sa.text("select * from segments order by sort, name"), conn)
        bands = pd.read_sql(sa.text("select * from size_bands order by sort"), conn)
        lists = pd.read_sql(sa.text("select * from list_values order by kind, sort, value"), conn)
        app = pd.read_sql(sa.text("select * from app_settings"), conn)
        searches = pd.read_sql(sa.text("select * from lead_searches order by sort, query"), conn)
    return {
        "sequence": seq,
        "targets": targets,
        "segments": segs,
        "size_bands": bands,
        "lists": {k: g["value"].tolist() for k, g in lists.groupby("kind")},
        "app": with_defaults(dict(zip(app["key"], app["value"]))),
        "lead_searches": searches,
    }


def options(kind: str) -> list[str]:
    return settings()["lists"].get(kind, [])


# ---------- writes ----------

def _clean(values: dict) -> dict:
    out = {}
    for k, v in values.items():
        if isinstance(v, float) and pd.isna(v):
            v = None
        if v == "":
            v = None
        if isinstance(v, pd.Timestamp):
            v = v.date()
        out[k] = v
    return out


def add_firm(values: dict) -> int:
    values = _clean({k: v for k, v in values.items() if k in FIRM_FIELDS})
    values.setdefault("stage", "Prospect")
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    with engine().begin() as conn:
        fid = conn.execute(
            sa.text(f"insert into firms ({cols}) values ({params}) returning id"), values
        ).scalar_one()
        conn.execute(
            sa.text("insert into stage_history (firm_id, from_stage, to_stage) values (:f, null, :s)"),
            {"f": fid, "s": values["stage"]},
        )
    _clear()
    return fid


def add_firms(rows: list[dict]) -> int:
    """Insert many firms in one transaction, skipping names already present. Returns the count added."""
    added = 0
    with engine().begin() as conn:
        existing = {r[0] for r in conn.execute(sa.text("select lower(name) from firms"))}
        for row in rows:
            values = _clean({k: v for k, v in row.items() if k in FIRM_FIELDS})
            if not values.get("name") or values["name"].lower() in existing:
                continue
            values.setdefault("stage", "Prospect")
            cols = ", ".join(values)
            fid = conn.execute(
                sa.text(f"insert into firms ({cols}) values ({', '.join(':' + c for c in values)}) returning id"),
                values,
            ).scalar_one()
            conn.execute(
                sa.text("insert into stage_history (firm_id, from_stage, to_stage) values (:f, null, :s)"),
                {"f": fid, "s": values["stage"]},
            )
            existing.add(values["name"].lower())
            added += 1
    _clear()
    return added


def known_firms() -> dict:
    """Identifiers of firms already in the pipeline, for de-duplicating new search results."""
    from lib.places import normalize_phone, normalize_site
    f = read_sql("select name, place_id, phone, website from firms")
    return {
        "names": set(f["name"].dropna()),
        "place_ids": set(f["place_id"].dropna()),
        "phones": {normalize_phone(p) for p in f["phone"].dropna()},
        "sites": {normalize_site(w) for w in f["website"].dropna()},
    }


def update_firm(firm_id: int, values: dict) -> None:
    values = _clean({k: v for k, v in values.items() if k in FIRM_FIELDS})
    if not values:
        return
    with engine().begin() as conn:
        old_stage = conn.execute(
            sa.text("select stage from firms where id = :id"), {"id": firm_id}
        ).scalar_one()
        sets = ", ".join(f"{k} = :{k}" for k in values)
        conn.execute(
            sa.text(f"update firms set {sets}, updated_at = now() where id = :id"),
            {**values, "id": firm_id},
        )
        new_stage = values.get("stage")
        if new_stage and new_stage != old_stage:
            conn.execute(
                sa.text(
                    "insert into stage_history (firm_id, from_stage, to_stage) values (:f, :a, :b)"
                ),
                {"f": firm_id, "a": old_stage, "b": new_stage},
            )
    _clear()


def delete_firm(firm_id: int) -> None:
    with engine().begin() as conn:
        conn.execute(sa.text("delete from firms where id = :id"), {"id": firm_id})
    _clear()


def log_touch(
    firm_id: int,
    channel: str,
    touch_date: dt.date | None = None,
    sequence_step: int | None = None,
    outcome: str | None = None,
    notes: str | None = None,
    new_stage: str | None = None,
    clear_next_action: bool = False,
) -> None:
    with engine().begin() as conn:
        conn.execute(
            sa.text(
                "insert into touches (firm_id, touch_date, channel, sequence_step, outcome, notes) "
                "values (:f, :d, :c, :s, :o, :n)"
            ),
            {
                "f": firm_id, "d": touch_date or dt.date.today(), "c": channel,
                "s": sequence_step, "o": outcome or None, "n": notes or None,
            },
        )
    changes: dict[str, Any] = {}
    if new_stage:
        changes["stage"] = new_stage
    if clear_next_action:
        changes.update(next_action=None, next_action_date=None)
    if changes:
        update_firm(firm_id, changes)  # also records stage history
    _clear()


def delete_touch(touch_id: int) -> None:
    with engine().begin() as conn:
        conn.execute(sa.text("delete from touches where id = :id"), {"id": touch_id})
    _clear()


def save_draft(firm_id: int, subject: str, body: str, status: str = "Draft") -> None:
    with engine().begin() as conn:
        conn.execute(
            sa.text(
                "insert into email_drafts (firm_id, subject, body, status) values (:f, :s, :b, :st)"
            ),
            {"f": firm_id, "s": subject, "b": body, "st": status},
        )
    _clear()


def replace_table(table: str, df: pd.DataFrame, key_cols: list[str]) -> None:
    """Replace a small settings table with the edited DataFrame."""
    allowed = {"sequence_steps", "targets", "segments", "size_bands", "list_values", "lead_searches"}
    if table not in allowed:
        raise ValueError(table)
    df = df.dropna(subset=key_cols)
    with engine().begin() as conn:
        conn.execute(sa.text(f"delete from {table}"))
        if len(df):
            cols = list(df.columns)
            conn.execute(
                sa.text(
                    f"insert into {table} ({', '.join(cols)}) values ({', '.join(':' + c for c in cols)})"
                ),
                [_clean(r) for r in df.to_dict("records")],
            )
    _clear()


def weekly_inputs() -> dict[str, int]:
    df = read_sql("select week, reels from weekly_inputs")
    return {str(pd.to_datetime(w).date()): int(r) for w, r in zip(df["week"], df["reels"])}


def set_reels(week: dt.date, reels: int) -> None:
    with engine().begin() as conn:
        conn.execute(
            sa.text(
                "insert into weekly_inputs (week, reels) values (:w, :r) "
                "on conflict (week) do update set reels = excluded.reels"
            ),
            {"w": week, "r": int(reels)},
        )
    _clear()


def set_app_settings(values: dict[str, str]) -> None:
    with engine().begin() as conn:
        for k, v in values.items():
            conn.execute(
                sa.text(
                    "insert into app_settings (key, value) values (:k, :v) "
                    "on conflict (key) do update set value = excluded.value"
                ),
                {"k": k, "v": v},
            )
    _clear()


# ---------- connected-service tokens (not cached) ----------

def get_token(provider: str) -> dict | None:
    with engine().connect() as conn:
        row = conn.execute(sa.text("select account, secret, updated_at from oauth_tokens where provider = :p"),
                           {"p": provider}).mappings().first()
    return dict(row) if row else None


def set_token(provider: str, secret: str, account: str | None = None) -> None:
    with engine().begin() as conn:
        conn.execute(sa.text(
            "insert into oauth_tokens (provider, account, secret, updated_at) values (:p, :a, :s, now()) "
            "on conflict (provider) do update set secret = excluded.secret, "
            "account = coalesce(excluded.account, oauth_tokens.account), updated_at = now()"),
            {"p": provider, "a": account, "s": secret})


def delete_token(provider: str) -> None:
    with engine().begin() as conn:
        conn.execute(sa.text("delete from oauth_tokens where provider = :p"), {"p": provider})
