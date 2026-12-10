"""Outlook drafts for one mailbox: yours.

Two ways in:
1. compose_link(): opens a pre-filled Outlook on the web compose window. No setup or permissions;
   Outlook keeps it in Drafts if you close it without sending.
2. "Connect Outlook": you sign in with Microsoft once and approve "Read and write access to your
   mail" (delegated Mail.ReadWrite). The app then creates drafts in YOUR mailbox only, through
   Microsoft Graph, using a refresh token stored in the database. There is no send call anywhere.

Secrets:
    [microsoft]
    tenant_id = "..."
    client_id = "..."
    client_secret = "..."
    redirect_uri = "https://your-app.streamlit.app/"   # must match the app registration exactly
"""
from __future__ import annotations

import html
import secrets
import time
from urllib.parse import quote, urlencode

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = "offline_access User.Read Mail.ReadWrite"
PROVIDER = "outlook"
_cache: dict = {}


class OutlookError(RuntimeError):
    pass


# ---------------------------------------------------------------- no-setup option

def compose_link(subject: str, body: str, to: str | None = None) -> str:
    """Outlook on the web, compose window pre-filled. Works for any Microsoft 365 account."""
    q = f"subject={quote(subject)}&body={quote(body)}"
    if to:
        q = f"to={quote(to)}&" + q
    return "https://outlook.office.com/mail/deeplink/compose?" + q


# ---------------------------------------------------------------- sign-in

def configured(cfg: dict | None) -> bool:
    return bool(cfg) and all(cfg.get(k) for k in ("tenant_id", "client_id", "client_secret", "redirect_uri"))


def _authority(cfg: dict) -> str:
    return f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0"


def new_state() -> str:
    return secrets.token_urlsafe(24)


def sign_in_url(cfg: dict, state: str) -> str:
    return _authority(cfg) + "/authorize?" + urlencode({
        "client_id": cfg["client_id"], "response_type": "code", "redirect_uri": cfg["redirect_uri"],
        "response_mode": "query", "scope": SCOPES, "state": state, "prompt": "select_account",
    })


def _token_request(cfg: dict, data: dict) -> dict:
    r = requests.post(_authority(cfg) + "/token", timeout=20, data={
        "client_id": cfg["client_id"], "client_secret": cfg["client_secret"], "scope": SCOPES, **data})
    if r.status_code != 200:
        try:
            j = r.json()
            msg = j.get("error_description", r.text).split("\r\n")[0]
            code = j.get("error", "")
        except ValueError:
            msg, code = r.text[:300], ""
        if code == "invalid_grant":
            raise OutlookError("Your Outlook connection expired or was revoked. Click Connect Outlook again.")
        raise OutlookError(f"Microsoft sign-in failed: {msg}")
    return r.json()


def finish_sign_in(cfg: dict, code: str) -> tuple[str, str]:
    """Trade the sign-in code for tokens. Returns (refresh_token, mailbox address)."""
    tok = _token_request(cfg, {"grant_type": "authorization_code", "code": code,
                               "redirect_uri": cfg["redirect_uri"]})
    if "refresh_token" not in tok:
        raise OutlookError("Microsoft didn't return a long-lived token (offline_access missing).")
    me = requests.get(f"{GRAPH}/me?$select=mail,userPrincipalName", timeout=20,
                      headers={"Authorization": f"Bearer {tok['access_token']}"})
    who = me.json() if me.ok else {}
    _cache["access"] = {"value": tok["access_token"], "exp": time.time() + int(tok.get("expires_in", 3600))}
    return tok["refresh_token"], who.get("mail") or who.get("userPrincipalName") or ""


def access_token(cfg: dict, refresh_token: str) -> tuple[str, str | None]:
    """Returns (access_token, new_refresh_token or None)."""
    a = _cache.get("access")
    if a and a["exp"] > time.time() + 60:
        return a["value"], None
    tok = _token_request(cfg, {"grant_type": "refresh_token", "refresh_token": refresh_token})
    _cache["access"] = {"value": tok["access_token"], "exp": time.time() + int(tok.get("expires_in", 3600))}
    return tok["access_token"], tok.get("refresh_token")


def forget() -> None:
    _cache.clear()


# ---------------------------------------------------------------- drafts

def to_html(body: str) -> str:
    """Plain text to simple HTML paragraphs, so the draft looks like a normal typed email."""
    out = []
    for p in body.replace("\r\n", "\n").split("\n\n"):
        out.append("<p>" + "<br>".join(html.escape(line) for line in p.split("\n")) + "</p>")
    return '<div style="font-family: Calibri, Arial, sans-serif; font-size: 11pt;">' + "".join(out) + "</div>"


def save_draft(token: str, subject: str, body: str, to: str | None = None) -> dict:
    """Create a draft in the signed-in user's Drafts folder. Returns {"id", "web_link"}."""
    payload = {"subject": subject, "body": {"contentType": "HTML", "content": to_html(body)}}
    if to and "@" in to:
        payload["toRecipients"] = [{"emailAddress": {"address": a.strip()}}
                                   for a in to.replace(";", ",").split(",") if "@" in a]
    r = requests.post(f"{GRAPH}/me/messages", json=payload, timeout=20,
                      headers={"Authorization": f"Bearer {token}"})
    if r.status_code not in (200, 201):
        try:
            err = r.json().get("error", {})
            msg = f"{err.get('code')}: {err.get('message')}"
        except ValueError:
            msg = r.text[:300]
        raise OutlookError(f"Outlook didn't accept the draft: {msg}")
    data = r.json()
    return {"id": data.get("id"), "web_link": data.get("webLink")}
