"""Email drafter: researches the firm and asks Claude for a short, human-sounding email.

Drafts only. Nothing here sends email.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

DEFAULT_MODEL = "claude-sonnet-5-5"

DEFAULT_ABOUT = (
    "I help small professional-services firms (law, accounting, insurance, real estate, medical and "
    "dental offices) get real hours back from AI tools they already pay for, like Microsoft 365 Copilot "
    "and ChatGPT. I work on-site with the team, set up the workflows for their actual paperwork, and "
    "train people until it sticks. Local, hands-on, no software to buy."
)
DEFAULT_OFFER = "a free first hour at their office, working on one real task with their team"

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
ABOUT_HINTS = ("about", "team", "attorney", "our-firm", "people", "staff", "who-we-are", "lawyers", "professionals")


class DraftError(RuntimeError):
    pass


# ---------------------------------------------------------------- research

def _fetch(url: str) -> str:
    r = requests.get(url, timeout=12, headers={"User-Agent": UA, "Accept-Language": "en-US,en"},
                     allow_redirects=True)
    r.raise_for_status()
    return r.text


def _clean(html: str) -> tuple[str, BeautifulSoup]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "form", "iframe"]):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip(), soup


def website_text(url: str | None, limit: int = 8000) -> str:
    """Homepage text plus one About/Team page, if the site answers."""
    if not url or not str(url).strip():
        return ""
    url = str(url).strip()
    host = re.sub(r"^https?://", "", url).strip("/")
    tries = [url] if url.startswith("http") else [f"https://{host}", f"https://www.{host}", f"http://{host}"]
    for base in tries:
        try:
            home, soup = _clean(_fetch(base))
        except (requests.RequestException, ValueError):
            continue
        extra = ""
        domain = urlparse(base).netloc.replace("www.", "")
        for a in soup.find_all("a", href=True):
            href = a["href"].lower()
            if any(h in href for h in ABOUT_HINTS):
                link = urljoin(base, a["href"])
                if domain in urlparse(link).netloc:
                    try:
                        extra, _ = _clean(_fetch(link))
                    except requests.RequestException:
                        pass
                    break
        text = f"HOMEPAGE: {home[:limit // 2]}"
        if extra:
            text += f"\n\nABOUT/TEAM PAGE: {extra[:limit // 2]}"
        return text
    return ""


# ---------------------------------------------------------------- prompt

BANNED = [
    "i hope this", "hope this email", "hope you're", "hope you are", "i came across", "came across your",
    "reaching out", "reach out", "wanted to connect", "i wanted to", "leverage", "streamline", "unlock",
    "empower", "game-changer", "game changer", "cutting-edge", "cutting edge", "seamless", "robust",
    "elevate", "transform", "revolutioniz", "fast-paced", "harness", "delve", "landscape", "journey",
    "synergy", "boost productivity", "next level", "touch base", "circle back", "hop on a call",
    "quick call", "i'd love to", "i would love to", "feel free", "looking forward to hearing",
    "don't hesitate", "best regards", "kind regards", "warm regards", "in today's", "ever-evolving",
    "it's not just", "not only", "supercharge", "ai-powered", "innovative", "solutions",
    "impressed", "impressive", "stood out", "caught my eye", "exciting", "valuable insights",
    "pain points", "efficiency gains", "at the end of the day", "rest assured", "i understand that",
    "as a busy", "i know you're busy", "just following up", "just checking in",
]

SYSTEM = """You ghostwrite short sales emails for {sender}, who runs {business}, a one-person consultancy.

What {business} does, in the sender's words:
{about}

Proof the sender can point to: {proof}
Standard offer: {offer}

Your job: write the one email described in the request. It must read like the sender typed it himself
in two minutes to someone local he'd like to help: plain, specific, a little informal, warm without
flattery. A recipient should never suspect software wrote it.

Length (body, excluding greeting and sign-off):
- First email to a new prospect: 50 to 100 words.
- Follow-ups: 25 to 60 words. Refer back to the earlier note in a few words, add one new reason, ask again.
- "Close the file" email: 20 to 45 words, polite, no guilt.

Shape of a first email (never label the parts):
1. Greeting: "Hi <first name>," if a contact name is known, otherwise "Hi," on its own.
2. One sentence on why you're writing to THEM: a concrete, true detail from the research (practice area,
   what they handle, their town, size, a recent change). State it plainly. Never compliment it.
3. One or two sentences on what the sender does, in everyday words, tied to work this firm actually does
   (e.g. intake, closings, demand letters, client letters, tax-season paperwork). Use the proof once.
4. The offer and ONE call to action phrased as an easy question with a concrete option,
   e.g. "Would a Tuesday or Thursday morning work for a free hour at your office?"
5. Sign-off: "Thanks," or "Best," then the sender's first name on the next line. Nothing after it:
   the app adds the signature, address and opt-out line.

Voice rules (these matter most):
- Contractions. Short sentences mixed with one longer one. Write the way people talk.
- No em dashes or en dashes at all. No exclamation marks. No bullet points, bold, emoji or headings.
- No lists of three, no "not only/but also", no "it's not X, it's Y", no rhetorical question openers.
- Never use these words or phrases: {banned}.
- No buzzwords. Say "save your paralegals a few hours a week on intake" instead of "improve efficiency".
- Don't mention AI more than twice. Never say "AI-powered" or name a vendor partnership.
- Never invent facts, names, numbers or events. If the research is thin, keep the personal line short
  and true (their town and practice area is enough).
- If the firm is past the Prospect stage (meeting held, proposal out, client), write as someone who
  already knows them: no introduction or pitch, pick up from the notes and touch history.

Subject line: 2 to 5 words, mostly lowercase, like an internal note between colleagues
(e.g. "intake at Smith Law", "quick idea for your office"). No colons, no clickbait, no "free".

Return the email by calling the save_email tool."""

TOOL = {
    "name": "save_email",
    "description": "Save the finished email.",
    "input_schema": {
        "type": "object",
        "properties": {
            "subject": {"type": "string"},
            "body": {"type": "string", "description": "Greeting through sign-off name. Plain text, blank line between paragraphs."},
        },
        "required": ["subject", "body"],
    },
}


def system_prompt(app: dict) -> str:
    return SYSTEM.format(
        sender=app.get("sender_name") or "the sender",
        business=app.get("business_name") or "The Efficient Firm",
        about=app.get("business_about") or DEFAULT_ABOUT,
        proof=app.get("proof_line") or "(none yet: don't claim any results)",
        offer=app.get("offer") or DEFAULT_OFFER,
        banned=", ".join(f'"{b}"' for b in BANNED if len(b) > 4),
    )


def build_prompt(firm: dict, app: dict, site_text: str, step_action: str | None,
                 history: list[dict] | None = None) -> str:
    def v(k):
        x = firm.get(k)
        return "" if x is None or str(x).lower() in ("nan", "none") else str(x).strip()

    hist = "\n".join(
        f"- {h.get('date')}: {h.get('channel')} ({h.get('outcome') or 'no outcome'}) {h.get('notes') or ''}".rstrip()
        for h in (history or [])[-6:]
    ) or "(none: this is the first contact)"
    return "\n".join([
        f"Write this email: {step_action or 'Day 1: first personal email'}",
        "",
        f"Firm: {v('name')}",
        f"Type of firm: {v('segment') or 'professional services'}",
        f"Town: {v('town') or 'South Florida'}",
        f"Size: {v('staff_size') or 'unknown'} staff",
        f"Contact name: {v('owner_name') or 'unknown'}",
        f"Stage in my pipeline: {v('stage') or 'Prospect'}",
        f"Personal detail I know: {v('personal_detail') or 'none'}",
        f"My research notes: {v('research_notes') or 'none'}",
        f"My notes: {v('notes') or 'none'}",
        "",
        "Earlier touches with this firm:",
        hist,
        "",
        "Text from their website (may be empty or messy):",
        site_text or "(not available)",
    ])


# ---------------------------------------------------------------- checks

def lint(subject: str, body: str, step_action: str | None = None) -> list[str]:
    problems = []
    low = f"{subject}\n{body}".lower()
    hits = [b for b in BANNED if b in low]
    if hits:
        problems.append("uses these phrases: " + ", ".join(f'"{h}"' for h in hits[:8]))
    if "—" in body or "–" in body or "—" in subject:
        problems.append("contains an em or en dash")
    if "!" in body or "!" in subject:
        problems.append("contains an exclamation mark")
    if re.search(r"^\s*([-*•]|\d+\.)\s", body, re.M):
        problems.append("contains a bulleted or numbered list")
    words = len(body.split())
    first = not step_action or "day 1" in step_action.lower() or "first" in step_action.lower()
    if words > (135 if first else 90):
        problems.append(f"is {words} words long; cut it down")
    if len(subject.split()) > 6:
        problems.append("subject line is too long")
    return problems


def _ask(client, model: str, system: str, messages: list[dict]) -> dict:
    import anthropic

    try:
        msg = client.messages.create(model=model, max_tokens=2000, system=system, messages=messages,
                                     tools=[TOOL], tool_choice={"type": "tool", "name": "save_email"})
    except anthropic.BadRequestError:
        # Fallback for models/settings that refuse a forced tool call: ask for JSON instead.
        msg = client.messages.create(
            model=model, max_tokens=2000,
            system=system + '\n\nReply with JSON only: {"subject": "...", "body": "..."}',
            messages=messages)
    for b in msg.content:
        if getattr(b, "type", "") == "tool_use" and isinstance(b.input, dict):
            return b.input
    text = "".join(getattr(b, "text", "") for b in msg.content).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    raise DraftError(f"Claude didn't return an email (stop reason: {msg.stop_reason}). Try again.")


def tidy(text: str) -> str:
    text = re.sub(r"\s*[—–]\s*", ", ", text)
    text = text.replace("!", ".")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def signature(app: dict) -> str:
    lines = ["--", app.get("sender_name") or "", app.get("business_name") or "The Efficient Firm"]
    if app.get("website"):
        lines[-1] += f" | {app['website']}"
    lines.append(app.get("business_address") or "[ADD YOUR BUSINESS ADDRESS IN SETTINGS]")
    lines.append("If you'd rather not hear from me, just reply \"no thanks\" and I won't follow up.")
    return "\n".join(x for x in lines if x)


def draft_email(api_key: str, firm: dict, app: dict, step_action: str | None = None,
                model: str | None = None, history: list[dict] | None = None) -> dict:
    import anthropic

    model = model or DEFAULT_MODEL
    site = website_text(firm.get("website"))
    client = anthropic.Anthropic(api_key=api_key)
    system = system_prompt(app)
    messages = [{"role": "user", "content": build_prompt(firm, app, site, step_action, history)}]
    out = _ask(client, model, system, messages)
    subject, body = str(out.get("subject", "")).strip(), str(out.get("body", "")).strip()
    if not body:
        raise DraftError("Claude returned an empty body. Try again.")

    # One revision pass if it slipped into AI-sounding habits.
    problems = lint(subject, body, step_action)
    if problems:
        messages += [
            {"role": "assistant", "content": json.dumps({"subject": subject, "body": body})},
            {"role": "user", "content": "Revise it. It " + "; it ".join(problems)
             + ". Keep everything else the same and keep it sounding like a real person."},
        ]
        try:
            out2 = _ask(client, model, system, messages)
            if str(out2.get("body", "")).strip():
                subject, body = str(out2.get("subject", subject)).strip(), str(out2["body"]).strip()
        except DraftError:
            pass

    subject, body = tidy(subject), tidy(body)
    return {
        "subject": subject,
        "body": body + "\n\n" + signature(app),
        "used_website": bool(site),
        "warnings": lint(subject, body, step_action),
    }
