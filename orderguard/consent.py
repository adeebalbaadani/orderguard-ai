"""Consent, quiet hours, frequency caps, STOP handling and a deterministic holdout group."""
import hashlib
from dataclasses import dataclass, field


@dataclass
class Policy:
    holdout_pct: int = 10          # % of otherwise-eligible customers deliberately NOT contacted
    cap_hours: float = 48.0        # at most one contact per customer in this window
    quiet_start: int = 21          # no messages from 21:00 ...
    quiet_end: int = 8             # ... until 08:00 local time
    salt: str = "og-v1"


@dataclass(slots=True)
class Decision:
    eligible: bool                 # passed every legal/consent check
    treat: bool                    # eligible and not in the holdout
    reason: str
    channel: str = ""


@dataclass
class ConsentGate:
    policy: Policy = field(default_factory=Policy)
    suppressed: set = field(default_factory=set)       # replied STOP
    last_contact: dict = field(default_factory=dict)   # session_id -> ts (seconds)

    def in_quiet_hours(self, local_hour):
        s, e = self.policy.quiet_start, self.policy.quiet_end
        return local_hour >= s or local_hour < e if s > e else s <= local_hour < e

    def in_holdout(self, session_id):
        h = int(hashlib.sha256(f"{self.policy.salt}:{session_id}".encode()).hexdigest()[:8], 16)
        return h % 100 < self.policy.holdout_pct

    def channels(self, shopper):
        ordered = [shopper.preferred] + [c for c in ("Email", "SMS") if c != shopper.preferred]
        ok = {"Email": shopper.consent_email, "SMS": shopper.consent_sms}
        return [c for c in ordered if ok.get(c)]

    def decide(self, shopper, now_s, local_hour):
        sid = shopper.session_id
        if sid in self.suppressed:
            return Decision(False, False, "suppressed_stop")
        chans = self.channels(shopper)
        if not chans:
            return Decision(False, False, "no_consent")
        if self.in_quiet_hours(local_hour):
            return Decision(False, False, "quiet_hours")
        if shopper.contacted_recently or now_s - self.last_contact.get(sid, -1e12) < self.policy.cap_hours * 3600:
            return Decision(False, False, "frequency_cap")
        if self.in_holdout(sid):
            return Decision(True, False, "holdout", chans[0])
        return Decision(True, True, "ok", chans[0])

    def record_contact(self, session_id, now_s):
        self.last_contact[session_id] = now_s

    def register_stop(self, session_id):
        self.suppressed.add(session_id)
