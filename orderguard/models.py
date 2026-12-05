from dataclasses import dataclass

DROP_STATUSES = frozenset({429, 503, 504})


@dataclass(slots=True)
class Event:
    session_id: str
    ts: float                 # seconds since the start of the window
    kind: str                 # "cart" | "checkout"
    status: int = 200         # HTTP-like status of the checkout attempt
    cart_value: float = 0.0
    items: int = 0
    synthetic: bool = False   # True for canary probes: never counted, never contacted


@dataclass(slots=True)
class Shopper:
    """CRM-side record. Contact details never leave the system (see safety.py)."""
    session_id: str
    first_name: str
    email: str
    phone: str
    cart_value: float
    items: int
    returning: bool
    consent_email: bool
    consent_sms: bool
    preferred: str            # "Email" | "SMS"
    contacted_recently: bool  # e.g. another campaign messaged them in the last 48h


@dataclass(slots=True)
class DroppedSession:
    session_id: str
    cart_value: float
    items: int
    rejects: int
    minutes_in_session: float
    last_ts: float
    last_status: int
