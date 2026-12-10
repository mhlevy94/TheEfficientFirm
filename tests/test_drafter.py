"""Drafter and Outlook tests with fake API clients (no network)."""
from types import SimpleNamespace

import pytest

from lib import drafter, outlook

APP = {"sender_name": "Pat Doe", "business_name": "The Efficient Firm", "website": "example.com",
       "business_address": "1 Main St, Town, FL 00000", "proof_line": "Saved a firm 5 hours a week."}
FIRM = {"name": "Smith Law", "segment": "Law", "town": "Coral Springs", "owner_name": "Jane Smith",
        "stage": "Prospect", "website": "", "research_notes": "Handles real estate closings."}


def tool_msg(subject, body):
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", input={"subject": subject, "body": body})])


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.replies.pop(0)


def run(monkeypatch, replies):
    fake = FakeClient(replies)
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key: fake)
    monkeypatch.setattr(drafter, "website_text", lambda url: "")
    return drafter.draft_email("k", FIRM, APP, "Day 1: personal email"), fake


GOOD = ("Hi Jane,\n\nYou handle a lot of closings in Coral Springs, and that paperwork eats hours. "
        "I set up the tools your office already pays for so the routine drafts take minutes. "
        "Saved one firm 5 hours a week.\n\nWould a Tuesday morning work for a free hour at your office?"
        "\n\nThanks,\nPat")


def test_clean_draft_needs_one_call_and_gets_signature(monkeypatch):
    out, fake = run(monkeypatch, [tool_msg("closings at Smith Law", GOOD)])
    assert len(fake.calls) == 1
    assert fake.calls[0]["tool_choice"]["name"] == "save_email"
    assert out["body"].startswith("Hi Jane,")
    assert "1 Main St" in out["body"] and "no thanks" in out["body"]
    assert out["warnings"] == []


def test_ai_tells_trigger_one_revision(monkeypatch):
    bad = "Hi Jane,\n\nI hope this email finds you well! I wanted to reach out — we streamline work.\n\nBest,\nPat"
    out, fake = run(monkeypatch, [tool_msg("Unlock AI: transform your firm", bad),
                                  tool_msg("closings at Smith Law", GOOD)])
    assert len(fake.calls) == 2
    assert "hope this" in fake.calls[1]["messages"][-1]["content"]
    assert out["subject"] == "closings at Smith Law"


def test_dashes_and_exclamations_are_tidied_if_revision_still_has_them(monkeypatch):
    still = "Hi Jane,\n\nQuick note — about closings!\n\nThanks,\nPat"
    out, _ = run(monkeypatch, [tool_msg("closings", still), tool_msg("closings", still)])
    assert "—" not in out["body"] and "!" not in out["body"].split("--")[0]


def test_empty_reply_raises_instead_of_blank_body(monkeypatch):
    empty = SimpleNamespace(stop_reason="max_tokens", content=[])
    with pytest.raises(drafter.DraftError, match="max_tokens"):
        run(monkeypatch, [empty])


def test_json_text_fallback(monkeypatch):
    text = SimpleNamespace(stop_reason="end_turn", content=[
        SimpleNamespace(type="text", text='Here: {"subject": "closings", "body": "Hi Jane,\\n\\nShort note.\\n\\nThanks,\\nPat"}')])
    out, _ = run(monkeypatch, [text])
    assert out["body"].startswith("Hi Jane,")


def test_prompt_includes_stage_and_history():
    p = drafter.build_prompt({**FIRM, "stage": "Proposal"}, APP, "", "follow up on proposal",
                             [{"date": "Dec 1", "channel": "Call", "outcome": "Meeting booked", "notes": "liked it"}])
    assert "Proposal" in p and "Meeting booked" in p and "follow up on proposal" in p
    assert "nan" not in drafter.build_prompt({**FIRM, "owner_name": float("nan")}, APP, "", None)


def test_outlook_html_compose_link_and_sign_in_url():
    assert outlook.to_html("Hi <Jane>,\n\nLine one\nLine two").count("<p>") == 2
    assert "&lt;Jane&gt;" in outlook.to_html("Hi <Jane>,")
    link = outlook.compose_link("closings", "Hi Jane,\n\nThanks", "jane@smith.com")
    assert link.startswith("https://outlook.office.com/mail/deeplink/compose?to=jane%40smith.com")
    assert "Hi%20Jane%2C%0A%0AThanks" in link
    cfg = {"tenant_id": "t", "client_id": "c", "client_secret": "s", "redirect_uri": "https://app/"}
    assert outlook.configured(cfg) and not outlook.configured({**cfg, "redirect_uri": ""})
    url = outlook.sign_in_url(cfg, "st8")
    assert "Mail.ReadWrite" in url and "offline_access" in url and "state=st8" in url
    assert "/t/oauth2/v2.0/authorize" in url


def test_outlook_sign_in_refresh_and_draft(monkeypatch):
    cfg = {"tenant_id": "t", "client_id": "c", "client_secret": "s", "redirect_uri": "https://app/"}
    calls = []

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        calls.append((url, data, json, headers))
        if url.endswith("/token"):
            if data["grant_type"] == "authorization_code":
                return SimpleNamespace(status_code=200, json=lambda: {"access_token": "a1", "refresh_token": "r1", "expires_in": 3600})
            return SimpleNamespace(status_code=200, json=lambda: {"access_token": "a2", "refresh_token": "r2", "expires_in": 3600})
        return SimpleNamespace(status_code=201, json=lambda: {"id": "1", "webLink": "https://outlook/x"})

    monkeypatch.setattr(outlook.requests, "post", fake_post)
    monkeypatch.setattr(outlook.requests, "get", lambda *a, **k: SimpleNamespace(ok=True, json=lambda: {"mail": "me@x.com"}))
    outlook.forget()
    refresh, who = outlook.finish_sign_in(cfg, "code123")
    assert (refresh, who) == ("r1", "me@x.com")
    assert calls[0][1]["redirect_uri"] == "https://app/"
    outlook.forget()
    token, new_refresh = outlook.access_token(cfg, "r1")
    assert (token, new_refresh) == ("a2", "r2")
    res = outlook.save_draft(token, "closings", "Hi Jane", "jane@smith.com")
    url, _, payload, headers = calls[-1]
    assert url.endswith("/me/messages") and headers["Authorization"] == "Bearer a2"
    assert payload["toRecipients"][0]["emailAddress"]["address"] == "jane@smith.com"
    assert res["web_link"] == "https://outlook/x"


def test_outlook_expired_connection_message(monkeypatch):
    cfg = {"tenant_id": "t", "client_id": "c", "client_secret": "s", "redirect_uri": "https://app/"}
    monkeypatch.setattr(outlook.requests, "post", lambda *a, **k: SimpleNamespace(
        status_code=400, json=lambda: {"error": "invalid_grant", "error_description": "AADSTS70008: expired"}, text=""))
    outlook.forget()
    with pytest.raises(outlook.OutlookError, match="Connect Outlook again"):
        outlook.access_token(cfg, "old")
