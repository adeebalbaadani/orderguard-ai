"""Signed resume-cart links. The LLM never writes a URL: it writes {resume_link} and code fills it in."""
import hashlib
import hmac
import logging
import os

log = logging.getLogger("orderguard.links")
_DEV_SECRET = "dev-secret-change-me"
_warned = False


def _secret():
    global _warned
    s = os.environ.get("ORDERGUARD_SECRET")
    if not s and not _warned:
        _warned = True
        log.warning("ORDERGUARD_SECRET not set; using an insecure development secret")
    return (s or _DEV_SECRET).encode()


def _sig(session_id):
    return hmac.new(_secret(), session_id.encode(), hashlib.sha256).hexdigest()[:12]


def sign(session_id, base=None):
    base = base or os.environ.get("ORDERGUARD_LINK_BASE", "https://shop.example/resume/")
    return f"{base}{session_id}.{_sig(session_id)}"


def verify(token):
    """Return the session_id if the token is authentic, else None."""
    sid, _, sig = token.rpartition(".")
    return sid if sid and hmac.compare_digest(sig, _sig(sid)) else None
