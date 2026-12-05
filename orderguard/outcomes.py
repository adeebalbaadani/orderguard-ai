"""SIMULATION ONLY: the hidden 'ground truth' of who comes back. Production code never imports this.

Effect sizes below are ASSUMPTIONS used to exercise the pipeline and the measurement. They are not evidence
of real-world lift. The real lift must be measured in a pilot using the same holdout design.
"""
import random

from .scoring import sigmoid

MESSAGE_LIFT = {"Email": 0.08, "SMS": 0.12}   # assumed extra return probability when contacted
STOP_RATE = 0.02                               # assumed share of contacted customers who reply STOP


def draw(seed, shopper, dropped):
    """Deterministic per-customer draw so every strategy is compared on identical outcomes."""
    rng = random.Random(f"{seed}:{dropped.session_id}")
    noise, u, stop = rng.gauss(0, 0.6), rng.random(), rng.random()
    logit = (-3.0 + 0.6 * shopper.returning + 0.25 * min(dropped.rejects, 3)
             + 0.45 * (dropped.minutes_in_session >= 3) + noise)
    return sigmoid(logit), u, stop


def p_with_message(p_org, channel, delay_s=None, half_life_min=None):
    """Extra return probability from a message. If half_life_min is given, the lift halves for every half_life_min
    minutes between the drop and the message. That decay is an ASSUMPTION used only by the delay experiment."""
    lift = MESSAGE_LIFT[channel]
    if half_life_min and delay_s is not None:
        lift *= 0.5 ** (delay_s / 60.0 / half_life_min)
    return p_org + (1 - p_org) * lift
