"""First-email drafter: reads the firm's website and asks Claude for a short personal email.

Drafts only. Nothing here sends email.
"""
from __future__ import annotations

import json
import re

import requests
from bs4 import BeautifulSoup

DEFAULT_MODEL = "claude-sonnet-5-5"


def website_text(url: str | None, limit: int = 6000) -> str:
    if not url:
        return ""
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0 (EfficientFirm research)"})
        r.raise_for_status()
    except requests.RequestException:
        return ""
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    return text[:limit]


SYSTEM = """You write short, personal first-touch sales emails for a local AI consultant.
Rules:
- 90 to 140 words in the body. Plain text, no bullet lists, no emoji, no exclamation marks.
- Open with something specific to this firm (from the research or personal detail). Never invent facts.
- One proof line, then one offer: a free first hands-on hour in their office making the AI tools they already pay for work.
- One call to action: a reply to pick a time.
- Never claim an affiliation with OpenAI or any vendor.
- Close with the sender's name, business name, business address and an opt-out line
  ("If you'd rather not hear from me, reply 'no thanks' and I won't follow up.").
Return JSON only: {"subject": "...", "body": "..."}"""


def build_prompt(firm: dict, app: dict, site_text: str, step_action: str | None) -> str:
    parts = [
        f"Firm: {firm.get('name')}",
        f"Segment: {firm.get('segment')}",
        f"Town: {firm.get('town')}",
        f"Owner or contact: {firm.get('owner_name') or 'unknown'}",
        f"Personal detail: {firm.get('personal_detail') or 'none'}",
        f"Research notes: {firm.get('research_notes') or 'none'}",
        f"Sequence step: {step_action or 'Day 1 first email'}",
        "",
        f"Sender: {app.get('sender_name', '')}, {app.get('business_name', '')}",
        f"Business address: {app.get('business_address') or '[ADD BUSINESS ADDRESS]'}",
        f"Website: {app.get('website', '')}",
        f"Proof line to adapt: {app.get('proof_line', '')}",
        "",
        "Website text (may be empty):",
        site_text or "(none)",
    ]
    return "\n".join(parts)


def draft_email(api_key: str, firm: dict, app: dict, step_action: str | None = None,
                model: str | None = None) -> dict:
    import anthropic

    site = website_text(firm.get("website"))
    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model or DEFAULT_MODEL,
        max_tokens=800,
        system=SYSTEM,
        messages=[{"role": "user", "content": build_prompt(firm, app, site, step_action)}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0) if m else text)
    except json.JSONDecodeError:
        data = {"subject": f"A free hour for {firm.get('name')}", "body": text}
    data["used_website"] = bool(site)
    return data
