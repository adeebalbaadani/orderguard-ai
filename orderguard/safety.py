"""Shared safety helpers: PII redaction, prompt-injection defence, number grounding."""
import json
import logging
import re
from collections import Counter

log = logging.getLogger("orderguard.safety")
STATS = Counter()

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
INJECTION_RE = re.compile(
    r"ignore (?:all |any |the )?(?:previous|prior|above|earlier)|disregard .{0,30}instructions"
    r"|system prompt|developer message|you are now|pretend to be|new instructions"
    r"|</?(?:system|assistant|user)>|\bjailbreak\b|reveal .{0,20}(?:prompt|instructions)", re.I)


def redact(text):
    return PHONE_RE.sub("[phone]", EMAIL_RE.sub("[email]", text or ""))


def clean_text(text, max_len=80):
    """Make visitor-controlled text safe to embed in a prompt or message."""
    text = URL_RE.sub("[link]", redact(str(text or "")))
    text = re.sub(r"\s+", " ", CONTROL_RE.sub(" ", text)).strip().replace('"', "'")
    if INJECTION_RE.search(text):
        STATS["injection_flagged"] += 1
        log.warning("possible prompt injection in visitor text; value removed")
        return "[removed]"
    return text[:max_len]


def safe_first_name(name):
    parts = str(name or "").split()
    token = parts[0] if parts else ""
    if re.search(r"[<>{}\[\]@/\\$]", token):
        return "there"
    word = re.sub(r"[^\w'\-]|[\d_]", "", token)[:30]
    return word if len(word) >= 2 else "there"


def _norm(token):
    try:
        return format(float(token.replace(",", "")), "g")
    except ValueError:
        return token


def ungrounded_numbers(text, ctx, allowed=()):
    """Numbers present in generated text but absent from the input context."""
    ok = {_norm(t) for t in NUMBER_RE.findall(json.dumps(ctx))} | {_norm(a) for a in allowed}
    return sorted({n for n in map(_norm, NUMBER_RE.findall(text)) if n not in ok})


def mask_email(email):
    user, _, domain = email.partition("@")
    return (user[:1] + "***@" + domain) if domain else "***"


def mask_phone(phone):
    return "***" + phone[-4:] if len(phone) >= 4 else "***"
