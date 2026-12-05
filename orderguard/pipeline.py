"""End-to-end run: simulate -> canary -> detect -> score -> consent gate -> messages -> measurement."""
import json
import os
import random
import time

from . import messaging
from .canary import CanaryMonitor
from .consent import ConsentGate, Policy
from .detector import SessionTracker
from .models import DROP_STATUSES
from .outcomes import STOP_RATE, draw, p_with_message
from .safety import mask_email, mask_phone
from .scoring import score
from .simulator import SimConfig, simulate
from .stats import required_n_per_arm, two_proportion


def run(cfg=None, policy=None, store="Northwind Outfitters", budget_share=0.3, llm_limit=25, out_dir=None,
        idle_s=120, half_life_min=None, risk_model=None):
    cfg, policy = cfg or SimConfig(), policy or Policy()
    sim = simulate(cfg, risk_model=risk_model)

    # 1) Canary: did it warn us before real customers were rejected?
    mon = CanaryMonitor()
    for t, lat, ok in sim.probes:
        mon.observe(t, lat, ok)
    first_drop = min((e.ts for e in sim.events if e.kind == "checkout" and e.status in DROP_STATUSES
                      and not e.synthetic), default=None)
    first_alert = next((t for t, s in mon.alerts if s != "OK"), None)
    canary = {"baseline_ms": mon.baseline_ms, "first_alert_s": first_alert, "first_customer_drop_s": first_drop,
              "lead_time_s": (first_drop - first_alert) if first_alert is not None and first_drop is not None else None,
              "alerts": mon.alerts, "probes": len(sim.probes)}

    # 2) Detect dropped shoppers (streaming tracker)
    tracker = SessionTracker(idle_s=idle_s)
    t0 = time.perf_counter()
    for e in sim.events:
        tracker.ingest(e)
    ingest_s = time.perf_counter() - t0
    now = sim.events[-1].ts + tracker.idle_s
    dropped = tracker.dropped(now)
    lost_value = sum(d.cart_value for d in dropped)

    # 3) Consent gate (incl. deterministic holdout)
    gate, reasons, eligible, holdout, treat = ConsentGate(policy), {}, [], [], []
    for d in sorted(dropped, key=lambda x: x.last_ts):
        s = sim.shoppers[d.session_id]
        send_ts = d.last_ts + tracker.idle_s
        dec = gate.decide(s, send_ts, (cfg.start_hour + send_ts / 3600) % 24)
        reasons[dec.reason] = reasons.get(dec.reason, 0) + 1
        if dec.eligible:
            eligible.append((d, s, dec))
            (treat if dec.treat else holdout).append((d, s, dec))

    # 4) Rank + message everyone in the treatment group (budget experiment is separate, below)
    scored = {d.session_id: score(d, s) for d, s, _ in eligible}
    treat.sort(key=lambda x: scored[x[0].session_id].priority, reverse=True)
    outbox, sources, opt_outs = [], {"LLM": 0, "template": 0}, 0
    for i, (d, s, dec) in enumerate(treat):
        msg, meta = messaging.generate(s, d, store, use_llm=i < llm_limit)
        sources[meta["source"]] += 1
        gate.record_contact(d.session_id, d.last_ts + tracker.idle_s)
        _, _, stop = draw(cfg.seed, s, d)
        if stop < STOP_RATE:
            gate.register_stop(d.session_id)
            opt_outs += 1
        outbox.append({"session_id": d.session_id, "channel": dec.channel,
                       "to": mask_email(s.email) if dec.channel == "Email" else mask_phone(s.phone),
                       "priority": round(scored[d.session_id].priority, 3), "source": meta["source"],
                       "subject": msg["email_subject"] if dec.channel == "Email" else None,
                       "text": msg["email_body"] if dec.channel == "Email" else msg["sms_text"]})

    # 5) Holdout experiment: treated vs not-contacted, randomised BEFORE ranking
    def outcome(d, s, channel=None):
        p_org, u, _ = draw(cfg.seed, s, d)
        p = p_with_message(p_org, channel, tracker.idle_s, half_life_min) if channel else p_org
        return u < p
    xt = sum(outcome(d, s, dec.channel) for d, s, dec in treat)
    xh = sum(outcome(d, s) for d, s, _ in holdout)
    rev_t = sum(d.cart_value for d, s, dec in treat if outcome(d, s, dec.channel))
    rev_h = sum(d.cart_value for d, s, _ in holdout if outcome(d, s))
    lift = two_proportion(xt, len(treat), xh, len(holdout))
    per_t, per_h = (rev_t / len(treat) if treat else 0), (rev_h / len(holdout) if holdout else 0)
    incremental_revenue = (per_t - per_h) * len(treat)
    need = required_n_per_arm(max(lift["p_holdout"], 0.01), 0.03)

    # 6) Does ranking matter when message budget is limited? Same outcomes, three strategies.
    pool = [(d, s, dec) for d, s, dec in treat]
    k = max(1, int(len(pool) * budget_share))

    def incr(d, s, dec):
        p_org, u, _ = draw(cfg.seed, s, d)
        return d.cart_value * ((u < p_with_message(p_org, dec.channel, tracker.idle_s, half_life_min)) - (u < p_org))
    rng = random.Random(cfg.seed)
    random_avg = sum(sum(incr(*x) for x in rng.sample(pool, k)) for _ in range(30)) / 30 if pool else 0
    by_value = sum(incr(*x) for x in sorted(pool, key=lambda x: x[0].cart_value, reverse=True)[:k])
    by_exp_rev = sum(incr(*x) for x in sorted(pool, key=lambda x: scored[x[0].session_id].expected_value, reverse=True)[:k])
    by_priority = sum(incr(*x) for x in pool[:k])        # pool is already sorted by incremental priority
    ranking = {"budget_messages": k, "random": random_avg, "cart_value_only": by_value,
               "expected_revenue_cart_x_p": by_exp_rev, "incremental_priority": by_priority}

    def expected_gain(d, s, dec):
        p_org = draw(cfg.seed, s, d)[0]
        return d.cart_value * (p_with_message(p_org, dec.channel, tracker.idle_s, half_life_min) - p_org)
    expected_incremental = sum(expected_gain(*x) for x in treat)   # smooth (no sampling noise)

    result = {
        "config": cfg.__dict__, "store": store,
        "funnel": {"real_sessions": tracker.sessions, "completed_checkout": tracker.completed,
                   "bots_excluded": tracker.bots, "canary_probes_ignored": tracker.ignored_synthetic,
                   "dropped": len(dropped), "eligible": len(eligible), "holdout": len(holdout),
                   "treated": len(treat), "gate_reasons": reasons},
        "money": {"lost_cart_value": lost_value,
                  "eligible_cart_value": sum(d.cart_value for d, _, _ in eligible),
                  "incremental_recovered_revenue": incremental_revenue,
                  "expected_incremental_revenue": expected_incremental},
        "holdout_test": {**lift, "treated_n": len(treat), "holdout_n": len(holdout),
                         "treated_conversions": xt, "holdout_conversions": xh,
                         "n_per_arm_needed_for_3pp_lift": need},
        "ranking_experiment": ranking, "canary": canary, "messages": {"sources": sources, "opt_outs": opt_outs},
        "performance": {"events": len(sim.events), "ingest_seconds": ingest_s,
                        "events_per_sec": len(sim.events) / ingest_s if ingest_s else None},
        "timeline": [(t, load, rho) for t, load, rho in sim.timeline[::5]],
    }
    if cfg.shield:
        from .experiments import outcome_metrics
        result["shield"] = outcome_metrics(sim)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "outbox.jsonl"), "w") as f:
            for row in outbox:
                f.write(json.dumps(row) + "\n")
        with open(os.path.join(out_dir, "results.json"), "w") as f:
            json.dump(result, f, indent=2, default=str)
    return result
