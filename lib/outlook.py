"""Save drafts into an Outlook (Microsoft 365) mailbox through Microsoft Graph.

Uses an Entra ID app registration with the application permission Mail.ReadWrite
(client-credentials flow), so it works from a server without anyone signing in.
It only ever creates drafts: there is no send call anywhere in this module.

Secrets:
    [microsoft]
    tenant_id = "..."
    client_id = "..."
    client_secret = "..."
    mailbox = "you@yourdomain.com"
"""
from __future__ import annotations

import html
import time

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
_token: dict = {}


class OutlookError(RuntimeError):
    pass


def configured(cfg: dict | None) -> bool:
    return bool(cfg) and all(cfg.get(k) for k in ("tenant_id", "client_id", "client_secret", "mailbox"))


def _access_token(cfg: dict) -> str:
    key = (cfg["tenant_id"], cfg["client_id"])
    tok = _token.get(key)
    if tok and tok["exp"] > time.time() + 60:
        return tok["value"]
    r = requests.post(
        f"https://login.microsoftonline.com/{cfg['tenant_id']}/oauth2/v2.0/token",
        data={"client_id": cfg["client_id"], "client_secret": cfg["client_secret"],
              "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"},
        timeout=20,
    )
    if r.status_code != 200:
        try:
            msg = r.json().get("error_description", r.text).split("\r\n")[0]
        except ValueError:
            msg = r.text[:300]
        raise OutlookError(f"Microsoft sign-in failed: {msg}")
    data = r.json()
    _token[key] = {"value": data["access_token"], "exp": time.time() + int(data.get("expires_in", 3600))}
    return data["access_token"]


def to_html(body: str) -> str:
    """Plain text to simple HTML paragraphs, so the draft looks like a normal typed email."""
    paras = [p for p in body.replace("\r\n", "\n").split("\n\n")]
    out = []
    for p in paras:
        out.append("<p>" + "<br>".join(html.escape(line) for line in p.split("\n")) + "</p>")
    return '<div style="font-family: Calibri, Arial, sans-serif; font-size: 11pt;">' + "".join(out) + "</div>"


def save_draft(cfg: dict, subject: str, body: str, to: str | None = None) -> dict:
    """Create a draft in the mailbox's Drafts folder. Returns {"id", "web_link"}."""
    token = _access_token(cfg)
    payload = {"subject": subject, "body": {"contentType": "HTML", "content": to_html(body)}}
    if to and "@" in to:
        payload["toRecipients"] = [{"emailAddress": {"address": a.strip()}}
                                   for a in to.replace(";", ",").split(",") if "@" in a]
    r = requests.post(f"{GRAPH}/users/{cfg['mailbox']}/messages", json=payload, timeout=20,
                      headers={"Authorization": f"Bearer {token}"})
    if r.status_code not in (200, 201):
        try:
            err = r.json().get("error", {})
            msg = f"{err.get('code')}: {err.get('message')}"
        except ValueError:
            msg = r.text[:300]
        if r.status_code in (401, 403):
            msg += (" (Check that the app has the Mail.ReadWrite application permission with admin "
                    "consent granted.)")
        raise OutlookError(f"Outlook didn't accept the draft: {msg}")
    data = r.json()
    return {"id": data.get("id"), "web_link": data.get("webLink")}
