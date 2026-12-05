"""Reproducible experiments that back every number quoted in the README."""
import statistics
import time
from dataclasses import replace

from .canary import CanaryMonitor
from .detector import SessionTracker
from .models import DROP_STATUSES
from .simulator import SimConfig, simulate


def canary_sweep(seeds=range(1, 13), calm_until_s=400):
    """Lead time (first customer rejection minus first canary alert) across seeds, plus false alarms."""
    leads, false_alarms, missed = [], 0, 0
    for seed in seeds:
        sim = simulate(SimConfig(seed=seed))
        mon = CanaryMonitor()
        for t, lat, ok in sim.probes:
            mon.observe(t, lat, ok)
        drop = min(e.ts for e in sim.events if e.kind == "checkout" and e.status in DROP_STATUSES and not e.synthetic)
        alert = next((t for t, s in mon.alerts if s != "OK"), None)
        false_alarms += sum(1 for t, s in mon.alerts if s != "OK" and t < calm_until_s)
        if alert is None:
            missed += 1
        else:
            leads.append(drop - alert)
    return {"seeds": len(list(seeds)), "median_lead_s": statistics.median(leads), "min_lead_s": min(leads),
            "max_lead_s": max(leads), "missed": missed, "false_alarms_in_calm_period": false_alarms}


def bench(repeats=5):
    """Single-threaded events/second for the streaming detector (ingest + drop extraction)."""
    sim = simulate(SimConfig())
    rates = []
    for _ in range(repeats):
        tr = SessionTracker()
        t0 = time.perf_counter()
        for e in sim.events:
            tr.ingest(e)
        tr.dropped(sim.events[-1].ts + tr.idle_s)
        rates.append(len(sim.events) / (time.perf_counter() - t0))
    return {"events": len(sim.events), "repeats": repeats, "median_events_per_sec": statistics.median(rates),
            "min_events_per_sec": min(rates), "max_events_per_sec": max(rates)}


def outcome_metrics(sim):
    """Ground-truth outcomes for REAL shoppers (bots are known to the simulator, never to production code)."""
    bought, rejected, blocked = set(), set(), set()
    for e in sim.events:
        if e.synthetic or e.kind != "checkout":
            continue
        if e.status == 200:
            bought.add(e.session_id)
        elif e.status in DROP_STATUSES:
            rejected.add(e.session_id)
        elif e.status == 403:
            blocked.add(e.session_id)
    humans = [sid for sid, bot in sim.is_bot.items() if not bot]
    buyers = [sid for sid in humans if sid in bought]
    dropped = [sid for sid in humans if sid in rejected and sid not in bought]
    wrongly_blocked = [sid for sid in humans if sid in blocked and sid not in bought]
    served = sim.bot_attempts_served + sim.human_attempts_served
    return {"real_sessions": len(humans), "real_buyers": len(buyers), "real_dropped": len(dropped),
            "wrongly_blocked": len(wrongly_blocked),
            "revenue": sum(sim.shoppers[s].cart_value for s in buyers),
            "lost_value": sum(sim.shoppers[s].cart_value for s in dropped),
            "bots_blocked": sim.blocked_bots, "bot_share_of_served": sim.bot_attempts_served / served if served else 0.0}


def shield_compare(seeds=range(1, 7), bot_share=0.15, model=None, rescue_extra=0):
    """Same arrivals, with and without the shield. Returns per-seed rows and a summary."""
    from .shield import default_model
    model = model or default_model(bot_share)
    rows = []
    for seed in seeds:
        base = SimConfig(seed=seed, bot_share=bot_share)
        a = outcome_metrics(simulate(base))
        b = outcome_metrics(simulate(replace(base, shield=True, rescue_extra=rescue_extra), risk_model=model))
        rows.append({"seed": seed, "baseline": a, "shield": b})

    def med(key, side):
        return statistics.median(r[side][key] for r in rows)
    d_drop = [1 - r["shield"]["real_dropped"] / r["baseline"]["real_dropped"] for r in rows if r["baseline"]["real_dropped"]]
    d_buy = [r["shield"]["real_buyers"] / r["baseline"]["real_buyers"] - 1 for r in rows]
    summary = {"seeds": len(rows), "bot_share": bot_share,
               "median_real_dropped": (med("real_dropped", "baseline"), med("real_dropped", "shield")),
               "median_real_buyers": (med("real_buyers", "baseline"), med("real_buyers", "shield")),
               "median_revenue": (med("revenue", "baseline"), med("revenue", "shield")),
               "median_lost_value": (med("lost_value", "baseline"), med("lost_value", "shield")),
               "median_wrongly_blocked": med("wrongly_blocked", "shield"),
               "median_drop_reduction": statistics.median(d_drop) if d_drop else 0.0,
               "min_drop_reduction": min(d_drop) if d_drop else 0.0,
               "max_drop_reduction": max(d_drop) if d_drop else 0.0,
               "median_buyer_gain": statistics.median(d_buy),
               "seeds_where_shield_helped": sum(1 for r in rows if r["shield"]["real_dropped"] < r["baseline"]["real_dropped"]),
               "bot_share_of_served": (med("bot_share_of_served", "baseline"), med("bot_share_of_served", "shield"))}
    return {"rows": rows, "summary": summary}


def bot_share_sweep(shares=(0.0, 0.02, 0.05, 0.15, 0.30), seeds=range(1, 4)):
    """Where does the shield help? With few bots it should do little, and the numbers should say so."""
    out = []
    for share in shares:
        res = shield_compare(seeds, bot_share=share)["summary"]
        out.append({"bot_share": share, "dropped_baseline": res["median_real_dropped"][0],
                    "dropped_shield": res["median_real_dropped"][1], "drop_reduction": res["median_drop_reduction"],
                    "wrongly_blocked": res["median_wrongly_blocked"]})
    return out


def rescue_compare(seeds=range(1, 7), bot_share=0.15, extra=2):
    """Does offering real shoppers automatic, spaced-out retries ('we saved your cart') help or cause a retry storm?"""
    from .shield import default_model
    model = default_model(bot_share)
    rows = []
    for seed in seeds:
        cfg = SimConfig(seed=seed, bot_share=bot_share, shield=True)
        a = outcome_metrics(simulate(cfg, risk_model=model))
        b = outcome_metrics(simulate(replace(cfg, rescue_extra=extra), risk_model=model))
        rows.append((a, b))
    return {"extra_retries": extra, "median_dropped_without": statistics.median(a["real_dropped"] for a, _ in rows),
            "median_dropped_with": statistics.median(b["real_dropped"] for _, b in rows),
            "median_buyers_without": statistics.median(a["real_buyers"] for a, _ in rows),
            "median_buyers_with": statistics.median(b["real_buyers"] for _, b in rows)}


def premature_flag_rate(sim, idle_s):
    """Share of real sessions that were rejected, went quiet for at least idle_s, and THEN bought on their own.
    Contacting these people would be a mistake, so idle_s must not be shorter than normal retry gaps."""
    last, rejected, flagged, bought = {}, set(), set(), set()
    for e in sim.events:
        if e.synthetic or e.kind != "checkout" or sim.is_bot.get(e.session_id, False):
            continue
        sid = e.session_id
        if e.status in DROP_STATUSES:
            rejected.add(sid)
        elif e.status == 200 and sid in rejected and e.ts - last.get(sid, e.ts) >= idle_s:
            flagged.add(sid)
        if e.status == 200:
            bought.add(sid)
        last[sid] = e.ts
    return len(flagged) / max(len([1 for sid, b in sim.is_bot.items() if not b]), 1)


def delay_sweep(delays_s=(60, 300, 900, 1800, 3600, 46800), seed=7, half_life_min=60.0):
    """How much does speed matter? Uses the ASSUMED recency decay in outcomes.py (an assumption, not a finding)."""
    from .pipeline import run
    out = []
    for d in delays_s:
        r = run(SimConfig(seed=seed), idle_s=int(d), half_life_min=half_life_min, llm_limit=0)
        out.append({"delay_s": d, "eligible": r["funnel"]["eligible"], "treated": r["funnel"]["treated"],
                    "expected_incremental_revenue": r["money"]["expected_incremental_revenue"]})
    return out


def full_stack(seed=7, bot_share=0.15, rescue_extra=2):
    """Prevent (shield) + keep carts alive (auto-retry) + recover (consent-based messages), against doing nothing."""
    from .pipeline import run
    from .shield import default_model
    model = default_model(bot_share)
    base_cfg = SimConfig(seed=seed, bot_share=bot_share)
    base = run(base_cfg, llm_limit=0)
    full_cfg = replace(base_cfg, shield=True, rescue_extra=rescue_extra)
    full = run(full_cfg, llm_limit=0, idle_s=30, risk_model=model)
    a, b = outcome_metrics(simulate(base_cfg)), full["shield"]
    return {"baseline": {**a, "expected_message_recovery": base["money"]["expected_incremental_revenue"],
                         "eligible": base["funnel"]["eligible"]},
            "full": {**b, "expected_message_recovery": full["money"]["expected_incremental_revenue"],
                     "eligible": full["funnel"]["eligible"]},
            "extra_retries": rescue_extra, "idle_s": 30}
