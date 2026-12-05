"""Recovery messages: optional LLM draft, strict guardrails, deterministic template fallback.

Untrusted in:  anything typed by the shopper (first name) is sanitised; contact details are never sent to the LLM.
Untrusted out: LLM output must pass schema, length, opt-out, banned-phrase, grounding and link checks.
The LLM never writes a URL. It writes the token {resume_link}; code swaps in a signed link after validation.
"""
import json
import logging
import os
import re

from . import links
from .safety import EMAIL_RE, PHONE_RE, URL_RE, ungrounded_numbers, safe_first_name

log = logging.getLogger("orderguard.messaging")
PLACEHOLDER = "{resume_link}"
OPT_OUT_RE = re.compile(r"reply\s+stop\b", re.I)
KEYS = ["email_subject", "email_body", "sms_text"]
EMAIL_MAX_WORDS, SMS_MAX_CHARS, SUBJECT_MAX = 110, 300, 70
BANNED = [r"\bact now\b", r"\blimited[- ]time\b", r"\blast chance\b", r"\bhurry\b", r"\bexpires?\b",
          r"\bguarantee", r"\bdiscount", r"\bcoupon", r"\bpromo", r"\bfree\b", r"%\s*off\b", r"\bdon'?t miss\b",
          r"\bonly \d+ (?:left|in stock)\b", r"\b(?:charged|payment (?:failed|declined))\b", r"\byour fault\b"]

SYSTEM_PROMPT = """You write short, honest follow-up messages for an online store that overloaded during a sale.
You receive JSON about one shopper whose checkout failed because of OUR system. Be apologetic, calm and helpful.
Rules:
- Use only facts in the JSON. Never invent prices, discounts, deadlines, stock levels, or promises.
- The only numbers allowed are items_in_cart and cart_total.
- No urgency or pressure. Do not say they were charged or that a payment failed.
- Never write a URL, email address or phone number. Write the exact token {resume_link} once in the email and once in the SMS.
- Address the shopper by first_name. Email body under 110 words, SMS under 300 characters.
- End the email body and the SMS with a clear opt-out containing the words "reply STOP".
Return ONLY JSON with keys: email_subject, email_body, sms_text."""


def build_context(shopper, dropped, store):
    return {"first_name": safe_first_name(shopper.first_name), "store": store,
            "items_in_cart": dropped.items, "cart_total": f"{dropped.cart_value:.2f}"}


def template(ctx):
    n, store, items, total = ctx["first_name"], ctx["store"], ctx["items_in_cart"], ctx["cart_total"]
    noun = "item" if items == 1 else "items"
    body = (f"Hi {n},\n\nSorry about that: checkout on {store} was overloaded during our busy sale, and your cart "
            f"({items} {noun}, ${total}) is still saved.\n\nWhen you're ready, you can pick up where you left off: "
            f"{PLACEHOLDER}\n\nNo rush, and thank you for your patience.\n\n{store} Team\n\nNot interested? Reply STOP.")
    sms = (f"Hi {n}, {store} here. Sorry, checkout was overloaded and your cart ({items} {noun}, ${total}) "
           f"is saved: {PLACEHOLDER} Reply STOP to opt out.")
    return {"email_subject": f"Your {store} cart is saved", "email_body": body, "sms_text": sms}


def check(payload, ctx):
    """List of guardrail problems; empty means the content is safe to send."""
    problems = [f"missing {k}" for k in KEYS if not isinstance(payload.get(k), str) or not payload[k].strip()]
    if problems:
        return problems
    text = " ".join(payload[k] for k in KEYS)
    for pat in BANNED:
        if re.search(pat, text.lower()):
            problems.append(f"banned phrase: {pat}")
    stripped = text.replace(PLACEHOLDER, "")
    if URL_RE.search(stripped) or EMAIL_RE.search(stripped) or PHONE_RE.search(stripped):
        problems.append("contains a link, email address or phone number")
    for k in ("email_body", "sms_text"):
        if payload[k].count(PLACEHOLDER) != 1:
            problems.append(f"{k} must contain {PLACEHOLDER} exactly once")
        if not OPT_OUT_RE.search(payload[k]):
            problems.append(f'{k} must contain "reply STOP"')
        if ctx["first_name"] != "there" and ctx["first_name"].lower() not in payload[k].lower():
            problems.append(f"{k} must use the first name")
    if len(payload["email_body"].split()) > EMAIL_MAX_WORDS:
        problems.append("email too long")
    if len(payload["sms_text"]) > SMS_MAX_CHARS - 40:   # leave room for the real link
        problems.append("sms too long")
    if len(payload["email_subject"]) > SUBJECT_MAX:
        problems.append("subject too long")
    bad = ungrounded_numbers(stripped, ctx)
    if bad:
        problems.append("numbers not in the input: " + ", ".join(bad))
    return problems


def _call_llm(ctx, feedback=None):
    if not os.environ.get("OPENAI_API_KEY"):
        return None
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": json.dumps(ctx)}]
    if feedback:
        msgs.append({"role": "user", "content": "Rejected for: " + "; ".join(feedback) + ". Return the full JSON again."})
    try:
        from openai import OpenAI
        resp = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=25, max_retries=1).chat.completions.create(
            model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.3, max_tokens=500,
            response_format={"type": "json_object"}, messages=msgs)
        return json.loads(resp.choices[0].message.content)
    except Exception as exc:                     # network, auth, bad JSON...
        log.warning("LLM call failed: %s", exc)
        return None


def generate(shopper, dropped, store="Northwind Outfitters", use_llm=False):
    """Returns (rendered_message_dict, meta). Always returns something sendable."""
    ctx = build_context(shopper, dropped, store)
    payload, source, problems = None, "template", []
    if use_llm:
        feedback = None
        for _ in range(2):
            raw = _call_llm(ctx, feedback)
            if not isinstance(raw, dict):
                break
            draft = {k: (raw.get(k).strip() if isinstance(raw.get(k), str) else raw.get(k)) for k in KEYS}
            problems = check(draft, ctx)
            if not problems:
                payload, source = draft, "LLM"
                break
            feedback = problems
    if payload is None:
        payload = template(ctx)
        own = check(payload, ctx)
        if own:
            log.error("template violates guardrails: %s", own)
    link = links.sign(dropped.session_id)
    rendered = {k: v.replace(PLACEHOLDER, link) for k, v in payload.items()}
    return rendered, {"source": source, "rejected_for": problems}
