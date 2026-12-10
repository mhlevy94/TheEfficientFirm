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


def test_outlook_html_and_draft_payload(monkeypatch):
    assert outlook.to_html("Hi <Jane>,\n\nLine one\nLine two").count("<p>") == 2
    assert "&lt;Jane&gt;" in outlook.to_html("Hi <Jane>,")
    cfg = {"tenant_id": "t", "client_id": "c", "client_secret": "s", "mailbox": "me@x.com"}
    assert outlook.configured(cfg) and not outlook.configured({**cfg, "client_secret": ""})
    sent = {}

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        if "oauth2" in url:
            return SimpleNamespace(status_code=200, json=lambda: {"access_token": "tok", "expires_in": 3600})
        sent.update(url=url, json=json, headers=headers)
        return SimpleNamespace(status_code=201, json=lambda: {"id": "1", "webLink": "https://outlook/x"})

    monkeypatch.setattr(outlook.requests, "post", fake_post)
    outlook._token.clear()
    res = outlook.save_draft(cfg, "closings", "Hi Jane", "jane@smith.com")
    assert res["web_link"] == "https://outlook/x"
    assert sent["url"].endswith("/users/me@x.com/messages")
    assert sent["json"]["toRecipients"][0]["emailAddress"]["address"] == "jane@smith.com"
    assert "send" not in sent["url"]
