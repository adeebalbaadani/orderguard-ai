"""Recovery priority = expected INCREMENTAL revenue, not expected revenue.

A customer who would come back anyway does not need a message. The value of contacting someone is
    cart_value x (P(return | contacted) - P(return | not contacted)) = cart_value x (1 - p) x lift
so we rank by cart_value x (1 - p_return) x LIFT_PRIOR. LIFT_PRIOR is one global prior; with real data it is
estimated per channel from the holdout group (which is exactly what the holdout is for).

The p_return coefficients are transparent priors, not a trained model. Swap in a model trained on past peak
events later; the interface stays the same.
"""
import math
from dataclasses import dataclass

LIFT_PRIOR = 0.10


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


@dataclass(slots=True)
class Scored:
    session_id: str
    p_return: float            # estimated chance they come back on their own
    expected_value: float      # cart_value x p_return (what they are "worth" if they return)
    priority: float            # expected incremental revenue from contacting them: the ranking key


def p_return(dropped, returning):
    logit = -2.9 + 0.45 * bool(returning) + 0.30 * min(dropped.rejects, 3) + 0.5 * (dropped.minutes_in_session >= 3)
    return sigmoid(logit)


def score(dropped, shopper):
    p = p_return(dropped, shopper.returning)
    return Scored(dropped.session_id, p, dropped.cart_value * p, dropped.cart_value * (1 - p) * LIFT_PRIOR)
