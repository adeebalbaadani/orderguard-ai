"""Black-Friday traffic simulator. Deterministic for a given seed.

Server model (deliberately simple, documented so it can be challenged):
  * capacity = checkout attempts per second the system can serve
  * latency grows as utilisation approaches 1 (queueing behaviour): base / (1 - rho)
  * when instantaneous load exceeds capacity, each attempt is rejected with probability 1 - cap/load
Shoppers retry a limited number of times (their "patience") and then give up: those are the dropped ones.
"""
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field


from .models import Event, Shopper

BASE_MS = 120.0
TIMEOUT_MS = 8000.0
FIRST = ["Dana", "Omar", "Mia", "Liam", "Aisha", "Noah", "Sofia", "Ethan", "Lina", "Yusuf",
         "Emma", "Jack", "Nora", "Ravi", "Chloe", "Adam", "Zoe", "Ali", "Ivy", "Leo"]


@dataclass
class SimConfig:
    duration_s: int = 1800
    base_rate: float = 6.0          # arrivals/sec outside the spike
    peak_rate: float = 140.0        # extra arrivals/sec at the top of the spike
    peak_center_s: int = 900
    peak_width_s: int = 150
    capacity: float = 90.0          # checkout attempts/sec the system can serve
    canary_every_s: int = 5
    bot_share: float = 0.02
    start_hour: float = 19.0        # local clock hour when the window starts
    seed: int = 7
    shield: bool = False            # serve lowest-risk sessions first and block trap-confirmed bots at the edge
    block_threshold: float = 0.95   # risk at or above this is blocked outright (cheap, no capacity used)
    rescue_extra: int = 0           # extra automatic retries offered to real shoppers ("we saved your cart, retrying")


@dataclass
class SimResult:
    cfg: SimConfig
    events: list
    shoppers: dict
    probes: list                    # (t, latency_ms, ok) from the canary
    timeline: list                  # (t, load, utilisation)
    purchased_first_try: int = 0
    purchased_after_retry: int = 0
    is_bot: dict = field(default_factory=dict)       # ground truth, for evaluation only
    blocked_bots: int = 0
    blocked_humans: int = 0                          # real shoppers wrongly blocked (false positives)
    bot_attempts_served: int = 0
    human_attempts_served: int = 0
    attempt_log: list = field(default_factory=list)  # (feature_tuple, is_bot) when collect_features=True


def poisson(rng, lam):
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(rng.gauss(lam, math.sqrt(lam)) + 0.5))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def latency_ms(rho, rng):
    return min(BASE_MS / max(1.0 - rho, 0.02), TIMEOUT_MS) * rng.uniform(0.9, 1.1)


def session_signals(seed, sid, bot):
    """Behaviour signals a real site could observe: did the client touch a honeypot trap (hidden form field or
    invisible link), how fast does it click, does it produce any pointer/touch input? Deliberately imperfect:
    some bots avoid the traps and mimic human speed, and a few real users touch a trap by accident."""
    r = random.Random(f"{seed}:feat:{sid}")
    if bot:
        trap = r.random() < 0.55
        click = r.lognormvariate(math.log(900 if r.random() < 0.3 else 180), 0.5)
        mouse = r.random() < 0.30
    else:
        trap = r.random() < 0.002
        click = r.lognormvariate(math.log(350 if r.random() < 0.08 else 1800), 0.6)
        mouse = r.random() < 0.94
    return trap, click, mouse


def simulate(cfg=None, risk_model=None, collect_features=False):
    cfg = cfg or SimConfig()
    use_shield = cfg.shield
    if use_shield and risk_model is None:
        from .shield import default_model
        risk_model = default_model()
    from .shield import features as make_features
    rng = random.Random(cfg.seed)
    shoppers, events, patience, is_bot = {}, [], {}, {}
    schedule = defaultdict(list)            # second -> [(session_id, attempt_no)]
    n = 0
    for t in range(cfg.duration_s):
        lam = cfg.base_rate + cfg.peak_rate * math.exp(-((t - cfg.peak_center_s) ** 2) / (2 * cfg.peak_width_s ** 2))
        for _ in range(poisson(rng, lam)):
            n += 1
            sid = f"s{n:06d}"
            name = rng.choice(FIRST)
            sms = rng.random() < 0.25
            shoppers[sid] = Shopper(
                session_id=sid, first_name=name, email=f"{name.lower()}{n}@example.com",
                phone=f"+1313555{n % 10000:04d}", cart_value=round(min(rng.lognormvariate(4.2, 0.7), 800), 2),
                items=min(1 + int(rng.expovariate(0.6)), 9), returning=rng.random() < 0.35,
                consent_email=rng.random() < 0.55, consent_sms=sms,
                preferred="SMS" if sms and rng.random() < 0.4 else "Email",
                contacted_recently=rng.random() < 0.08)
            is_bot[sid] = rng.random() < cfg.bot_share
            patience[sid] = 12 if is_bot[sid] else rng.choice([0, 1, 1, 2, 3]) + cfg.rescue_extra
            s = shoppers[sid]
            events.append(Event(sid, float(t), "cart", 200, s.cart_value, s.items))
            schedule[t + rng.randint(5, 120)].append((sid, 0))

    probes, timeline, ewma, t = [], [], 0.0, 0
    first_try = after_retry = 0
    sig, last_try, attempt_log = {}, {}, []
    blocked_bots = blocked_humans = bot_served = human_served = 0
    while t < cfg.duration_s or (schedule and t < cfg.duration_s + 600):
        attempts = schedule.pop(t, [])
        if use_shield or collect_features:
            scored = []
            for sid, k in attempts:
                if sid not in sig:
                    sig[sid] = session_signals(cfg.seed, sid, is_bot[sid])
                gap = t - last_try[sid] if sid in last_try else 60.0
                last_try[sid] = t
                x = make_features(*sig[sid], gap)
                if collect_features:
                    attempt_log.append((x, is_bot[sid]))
                scored.append((risk_model.score(x) if use_shield else 0.0, sid, k))
            if use_shield:
                keep = []
                for r, sid, k in scored:
                    if r >= cfg.block_threshold:           # edge block: costs (almost) no capacity
                        s = shoppers[sid]
                        events.append(Event(sid, float(t), "checkout", 403, s.cart_value, s.items))
                        if is_bot[sid]:
                            blocked_bots += 1
                        else:
                            blocked_humans += 1
                    else:
                        keep.append((r, sid, k))
                keep.sort(key=lambda x: x[0])              # lowest risk first
                attempts = [(sid, k) for _, sid, k in keep]
        load = len(attempts)
        ewma = 0.7 * ewma + 0.3 * load
        rho_inst, rho_smooth = load / cfg.capacity, ewma / cfg.capacity
        accept_p = 1.0 if rho_inst <= 1 else 1.0 / rho_inst
        n_serve = None
        if use_shield and load > cfg.capacity:                  # overloaded: serve the safest sessions first
            n_serve = int(cfg.capacity) + (1 if rng.random() < cfg.capacity - int(cfg.capacity) else 0)
        for idx, (sid, k) in enumerate(attempts):
            s = shoppers[sid]
            served = (idx < n_serve) if n_serve is not None else (rng.random() < accept_p)
            if served:
                if is_bot[sid]:
                    bot_served += 1
                else:
                    human_served += 1
                events.append(Event(sid, float(t), "checkout", 200, s.cart_value, s.items))
                first_try, after_retry = (first_try + 1, after_retry) if k == 0 else (first_try, after_retry + 1)
            else:
                events.append(Event(sid, float(t), "checkout", rng.choice([429, 503, 503, 504]), s.cart_value, s.items))
                if k < patience[sid]:
                    if is_bot[sid]:
                        delay = rng.randint(1, 3)
                    elif cfg.rescue_extra:               # automatic retries are spaced out (jittered) to avoid a retry storm
                        delay = rng.randint(15, 45)
                    else:
                        delay = rng.randint(5, 25)
                    schedule[t + delay].append((sid, k + 1))
        if t % cfg.canary_every_s == 0:     # synthetic shopper doing a checkout against the same system
            ok = rng.random() < accept_p
            lat = TIMEOUT_MS if not ok else latency_ms(min(rho_smooth, 0.99), rng)
            probes.append((float(t), lat, ok))
            events.append(Event(f"canary-{t}", float(t), "checkout", 200 if ok else 503, 0.0, 0, True))
        timeline.append((t, load, rho_smooth))
        t += 1
    events.sort(key=lambda e: e.ts)
    return SimResult(cfg, events, shoppers, probes, timeline, first_try, after_retry, is_bot,
                     blocked_bots, blocked_humans, bot_served, human_served, attempt_log)
