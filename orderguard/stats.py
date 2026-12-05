import math


def two_proportion(x1, n1, x2, n2):
    """Treatment (x1/n1) vs holdout (x2/n2): difference, 95% CI, relative lift, two-sided p-value."""
    if n1 == 0 or n2 == 0:
        return {"p_treated": 0.0, "p_holdout": 0.0, "diff": 0.0, "ci_low": 0.0, "ci_high": 0.0,
                "relative_lift": None, "p_value": 1.0}
    p1, p2 = x1 / n1, x2 / n2
    diff = p1 - p2
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    pooled = (x1 + x2) / (n1 + n2)
    se0 = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    z = diff / se0 if se0 else 0.0
    return {"p_treated": p1, "p_holdout": p2, "diff": diff,
            "ci_low": diff - 1.96 * se, "ci_high": diff + 1.96 * se,
            "relative_lift": (diff / p2) if p2 else None,
            "p_value": math.erfc(abs(z) / math.sqrt(2))}


def required_n_per_arm(p_base, min_detectable_diff, alpha_z=1.96, power_z=0.84):
    """Customers needed in EACH arm to detect an absolute lift of `min_detectable_diff` (~80% power, 5% alpha)."""
    p2 = p_base + min_detectable_diff
    var = p_base * (1 - p_base) + p2 * (1 - p2)
    return math.ceil(((alpha_z + power_z) ** 2) * var / (min_detectable_diff ** 2))
