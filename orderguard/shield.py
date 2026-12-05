"""Bot shield: honeypot traps plus a small risk model decide who is served first when the system is overloaded.

Why: every bot request that reaches checkout uses capacity a real shopper needed. If bots are spotted quickly,
the same servers can serve more real customers, so fewer real customers are dropped in the first place.

Signals (see simulator.session_signals): trap hit (hidden field or invisible link), click speed, any pointer or
touch input, and how quickly it retries after a rejection.
The model is a logistic regression written in pure Python (no dependencies) and trained on LABELLED SIMULATED
traffic from seeds that are never used for the evaluation. It is a demonstration of the method: a real
deployment would train on labelled production traffic and be retrained as bots adapt.
"""
import math
import random
from dataclasses import dataclass

FEATURES = ["trap_hit", "log_click_ms", "no_pointer_input", "fast_retry"]
TRAIN_SEEDS = (101, 102)
VALIDATION_SEED = 103


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(min(x, 35.0), -35.0)))


def features(trap_hit, click_ms, has_pointer, gap_s):
    return (1.0 if trap_hit else 0.0, math.log(max(click_ms, 1.0)), 0.0 if has_pointer else 1.0,
            1.0 / (1.0 + max(gap_s, 0.0)))


@dataclass
class RiskModel:
    w: list = None
    b: float = 0.0
    mu: list = None
    sd: list = None

    def score(self, x):
        z = sum(w * (a - m) / s for w, a, m, s in zip(self.w, x, self.mu, self.sd))
        return sigmoid(self.b + z)

    def fit(self, X, y, epochs=8, lr=0.05, l2=1e-4, seed=0):
        n, d = len(X), len(X[0])
        self.mu = [sum(r[j] for r in X) / n for j in range(d)]
        self.sd = [max(math.sqrt(sum((r[j] - self.mu[j]) ** 2 for r in X) / n), 1e-6) for j in range(d)]
        self.w, self.b = [0.0] * d, 0.0
        order, rng = list(range(n)), random.Random(seed)
        for ep in range(epochs):
            rng.shuffle(order)
            step = lr / (1 + ep)
            for i in order:
                z = [(X[i][j] - self.mu[j]) / self.sd[j] for j in range(d)]
                g = sigmoid(self.b + sum(w * a for w, a in zip(self.w, z))) - y[i]
                for j in range(d):
                    self.w[j] -= step * (g * z[j] + l2 * self.w[j])
                self.b -= step * g
        return self


def auc(scores, labels):
    """Probability that a random bot scores higher than a random human (rank-sum formulation)."""
    pairs = sorted(zip(scores, labels))
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return float("nan")
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2.0
        rank_sum += avg_rank * sum(1 for k in range(i, j) if pairs[k][1])
        i = j
    return (rank_sum - pos * (pos + 1) / 2.0) / (pos * neg)


def evaluate(model, samples, threshold=0.95):
    X, y = [s[0] for s in samples], [1 if s[1] else 0 for s in samples]
    sc = [model.score(x) for x in X]
    tp = sum(1 for p, t in zip(sc, y) if p >= threshold and t)
    fp = sum(1 for p, t in zip(sc, y) if p >= threshold and not t)
    return {"samples": len(y), "bot_share": sum(y) / len(y), "auc": auc(sc, y), "threshold": threshold,
            "recall": tp / max(sum(y), 1), "false_positive_rate": fp / max(len(y) - sum(y), 1),
            "precision": tp / max(tp + fp, 1)}


def collect(seed, bot_share, max_samples=30000):
    from .simulator import SimConfig, simulate
    log = simulate(SimConfig(seed=seed, bot_share=bot_share), collect_features=True).attempt_log
    rng = random.Random(seed)
    return rng.sample(log, max_samples) if len(log) > max_samples else log


_CACHE = {}


def default_model(bot_share=0.15):
    """Train once per process on simulated seeds that the evaluation never uses; returns (model)."""
    key = bot_share
    if key not in _CACHE:
        train = [s for seed in TRAIN_SEEDS for s in collect(seed, bot_share, 20000)]
        model = RiskModel().fit([s[0] for s in train], [1 if s[1] else 0 for s in train])
        _CACHE[key] = (model, evaluate(model, collect(VALIDATION_SEED, bot_share)))
    return _CACHE[key][0]


def validation_metrics(bot_share=0.15):
    default_model(bot_share)
    return _CACHE[bot_share][1]
