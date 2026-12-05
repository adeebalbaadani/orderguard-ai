"""Writes REPORT.md and report.html (self-contained, inline SVG) from a pipeline result."""
import html
import json
import os


def _money(x):
    return f"${x:,.0f}"


def markdown(r):
    f, m, h, rk, c, p = r["funnel"], r["money"], r["holdout_test"], r["ranking_experiment"], r["canary"], r["performance"]
    rel = f"{h['relative_lift'] * 100:.1f}%" if h["relative_lift"] is not None else "n/a"
    base = rk["random"] or 1
    return f"""# OrderGuard AI: simulated peak-event report

> SIMULATION. Traffic is synthetic. The messaging effect sizes are assumptions (see `outcomes.py`); this run
> validates the pipeline and the measurement design, not real-world lift.

## Funnel
| Step | Count |
|---|---|
| Real shopper sessions | {f['real_sessions']:,} |
| Completed checkout | {f['completed_checkout']:,} |
| Bots excluded | {f['bots_excluded']:,} |
| Dropped by the system (rejected, never bought) | {f['dropped']:,} ({_money(m['lost_cart_value'])} of carts) |
| Eligible after consent, quiet hours and frequency cap | {f['eligible']:,} ({_money(m['eligible_cart_value'])}) |
| Holdout (deliberately not contacted) | {f['holdout']:,} |
| Contacted | {f['treated']:,} |
| Gate reasons | {json.dumps(f['gate_reasons'])} |

## Holdout experiment (randomised before ranking)
| | Rate |
|---|---|
| Contacted | {h['p_treated'] * 100:.1f}% ({h['treated_conversions']:,}/{h['treated_n']:,}) |
| Holdout | {h['p_holdout'] * 100:.1f}% ({h['holdout_conversions']:,}/{h['holdout_n']:,}) |
| Difference | {h['diff'] * 100:+.1f} pp (95% CI {h['ci_low'] * 100:+.1f} to {h['ci_high'] * 100:+.1f}), p = {h['p_value']:.3f} |
| Relative lift | {rel} |
| Incremental revenue (simulated) | {_money(m['incremental_recovered_revenue'])} |

Holdout size check: about {h['n_per_arm_needed_for_3pp_lift']:,} customers per arm are needed to reliably detect a 3 pp lift.

## Does ranking matter when the message budget is limited? (budget: {rk['budget_messages']:,} messages)
| Strategy | Incremental revenue | vs random |
|---|---|---|
| Random | {_money(rk['random'])} | 1.00x |
| Cart value only | {_money(rk['cart_value_only'])} | {rk['cart_value_only'] / base:.2f}x |
| Cart value x P(return) | {_money(rk['expected_revenue_cart_x_p'])} | {rk['expected_revenue_cart_x_p'] / base:.2f}x |
| Incremental priority (OrderGuard) | {_money(rk['incremental_priority'])} | {rk['incremental_priority'] / base:.2f}x |

## Canary
Baseline latency {c['baseline_ms']:.0f} ms. First alert at t={c['first_alert_s']}s, first real customer rejection at
t={c['first_customer_drop_s']}s: **{c['lead_time_s']:.0f}s of warning**.

## Performance
{p['events']:,} events ingested at {p['events_per_sec']:,.0f} events/sec (single thread, pure Python).
"""


def _svg(r):
    tl, cap = r["timeline"], r["config"]["capacity"]
    w, h, pad = 720, 220, 36
    tmax, lmax = max(t for t, _, _ in tl), max(max(l for _, l, _ in tl), cap * 1.1)
    x = lambda t: pad + (w - 2 * pad) * t / tmax
    y = lambda v: h - pad - (h - 2 * pad) * v / lmax
    pts = " ".join(f"{x(t):.1f},{y(l):.1f}" for t, l, _ in tl)
    c = r["canary"]
    marks = ""
    for t, col, label in ((c["first_alert_s"], "var(--blue)", "canary alert"), (c["first_customer_drop_s"], "var(--red)", "first customer drop")):
        if t is not None:
            marks += (f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{pad}" y2="{h - pad}" stroke="{col}" stroke-width="2"/>'
                      f'<text x="{x(t) + 4:.1f}" y="{pad + (12 if col == "var(--blue)" else 26)}" fill="{col}" font-size="11">{label}</text>')
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Checkout attempts per second versus capacity">'
            f'<line x1="{pad}" x2="{w - pad}" y1="{y(cap):.1f}" y2="{y(cap):.1f}" stroke="var(--muted)" stroke-dasharray="5 4"/>'
            f'<text x="{w - pad - 4}" y="{y(cap) - 5:.1f}" text-anchor="end" fill="var(--muted)" font-size="11">capacity {cap:.0f}/s</text>'
            f'<polyline points="{pts}" fill="none" stroke="var(--fg)" stroke-width="1.5"/>{marks}</svg>')


def html_page(r):
    f, m, h, c = r["funnel"], r["money"], r["holdout_test"], r["canary"]
    cards = [("Lost carts (dropped)", _money(m["lost_cart_value"])), ("Dropped shoppers", f"{f['dropped']:,}"),
             ("Canary warning", f"{c['lead_time_s']:.0f}s early" if c["lead_time_s"] is not None else "n/a"),
             ("Contacted vs holdout", f"{h['p_treated'] * 100:.1f}% vs {h['p_holdout'] * 100:.1f}%"),
             ("Incremental revenue (sim)", _money(m["incremental_recovered_revenue"]))]
    kpis = "".join(f'<div class="k"><b>{html.escape(v)}</b><span>{html.escape(k)}</span></div>' for k, v in cards)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>OrderGuard AI report</title><style>
:root{{--bg:#fff;--fg:#1a1a1a;--muted:#666;--card:#f4f4f2;--blue:#1d6fd6;--red:#c0392b}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161616;--fg:#eee;--muted:#9a9a9a;--card:#232323;--blue:#6aa8ff;--red:#ff7b6b}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:760px;margin:0 auto;padding:24px}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:16px 0}}
.k{{background:var(--card);border-radius:10px;padding:12px}}.k b{{display:block;font-size:20px}}.k span{{color:var(--muted);font-size:12px}}
.note{{color:var(--muted);font-size:13px}}</style></head><body>
<h1>OrderGuard AI</h1><p class="note">Simulated peak event. Synthetic traffic; effect sizes are assumptions.</p>
<div class="g">{kpis}</div><h2>Load vs capacity</h2>{_svg(r)}
<p class="note">Attempts per second. The canary fired before real shoppers were rejected.</p></body></html>"""


def write(r, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "REPORT.md"), "w") as fh:
        fh.write(markdown(r))
    with open(os.path.join(out_dir, "report.html"), "w") as fh:
        fh.write(html_page(r))


def shield_markdown(d):
    """d = dict with keys: validation, compare, sweep, rescue, delay, premature, full."""
    v, c = d["validation"], d["compare"]["summary"]
    pct = lambda x: f"{x * 100:.0f}%"
    sweep = "\n".join(f"| {r['bot_share'] * 100:.0f}% | {r['dropped_baseline']:,.0f} | {r['dropped_shield']:,.0f} | "
                      f"{pct(r['drop_reduction'])} | {r['wrongly_blocked']:.0f} |" for r in d["sweep"])
    delay = "\n".join(f"| {r['delay_s'] / 60:g} min | {_money(r['expected_incremental_revenue'])} |" for r in d["delay"])
    prem = "\n".join(f"| {k} s | {v_ * 100:.1f}% |" for k, v_ in d["premature"].items())
    fb, ff, rs = d["full"]["baseline"], d["full"]["full"], d["rescue"]
    return f"""# OrderGuard AI: bot shield and recovery experiments

> SIMULATION. Traffic, bots and customer behaviour are synthetic. Bot share, bot retry behaviour, trap hit rates,
> message lift and the recency decay are ASSUMPTIONS. These numbers test the method; they are not evidence about any real store.

## 1. Risk model (trained on seeds 101-102, checked on unseen seed 103)
AUC {v['auc']:.3f}. At the block threshold ({v['threshold']}): precision {pct(v['precision'])}, recall {pct(v['recall'])}, false-positive rate {v['false_positive_rate'] * 100:.2f}% of human attempts.
Inputs: honeypot trap hit, click speed, any pointer/touch input, retry speed. The model is a pure-Python logistic regression.

## 2. Shield vs no shield (same arrivals, {c['seeds']} seeds, bots = {c['bot_share'] * 100:.0f}% of sessions)
| Measure (median) | No shield | Shield |
|---|---|---|
| Real customers dropped (rejected, never bought) | {c['median_real_dropped'][0]:,.0f} | {c['median_real_dropped'][1]:,.0f} |
| Real customers who bought | {c['median_real_buyers'][0]:,.0f} | {c['median_real_buyers'][1]:,.0f} |
| Revenue from real customers | {_money(c['median_revenue'][0])} | {_money(c['median_revenue'][1])} |
| Lost cart value (dropped) | {_money(c['median_lost_value'][0])} | {_money(c['median_lost_value'][1])} |
| Bots' share of served checkout attempts | {pct(c['bot_share_of_served'][0])} | {pct(c['bot_share_of_served'][1])} |
| Real customers wrongly blocked (false positives) | 0 | {c['median_wrongly_blocked']:.0f} |

Drops fell by {pct(c['median_drop_reduction'])} (range {pct(c['min_drop_reduction'])} to {pct(c['max_drop_reduction'])}); the shield helped in {c['seeds_where_shield_helped']} of {c['seeds']} seeds.

## 3. Where the shield helps: it depends on how many bots there are
| Bot share | Dropped, no shield | Dropped, shield | Reduction | Wrongly blocked |
|---|---|---|---|---|
{sweep}

With few bots there is little to gain. The benefit is large only if bots really take a big share of capacity.

## 4. Automatic retries for real shoppers ("we saved your cart, retrying for you")
With {rs['extra_retries']} extra spaced-out retries (shield on): dropped {rs['median_dropped_without']:,.0f} -> {rs['median_dropped_with']:,.0f}, buyers {rs['median_buyers_without']:,.0f} -> {rs['median_buyers_with']:,.0f} (median of seeds). This assumes shoppers accept the offer.

## 5. Recovery speed (expected incremental revenue from messaging, ASSUMED 60-minute recency half-life)
| Time from drop to message | Expected incremental revenue |
|---|---|
{delay}

Do not flag a shopper as dropped too early. Share of real shoppers who were rejected, paused, and then bought on their own after the pause:
| Idle threshold | Wrongly flagged |
|---|---|
{prem}

## 6. All layers together (seed 7, {d['full']['extra_retries']} auto-retries, idle threshold {d['full']['idle_s']} s)
| | Do nothing | Shield + auto-retry + messaging |
|---|---|---|
| Real customers dropped | {fb['real_dropped']:,} | {ff['real_dropped']:,} |
| Revenue from real customers | {_money(fb['revenue'])} | {_money(ff['revenue'])} |
| Lost cart value | {_money(fb['lost_value'])} | {_money(ff['lost_value'])} |
| Expected extra revenue from messages to the dropped | {_money(fb['expected_message_recovery'])} (if messaged) | {_money(ff['expected_message_recovery'])} |
| Real customers wrongly blocked | 0 | {ff['wrongly_blocked']:,} |

In this simulation, preventing drops is worth far more than messaging the ones who still get dropped.
"""
