# OrderGuard AI

**Protect and recover customers lost during peak-traffic events.**

During Black Friday, servers throttle or block real shoppers. OrderGuard works in three layers, all without buying a
bigger system: a **bot shield** (honeypot traps plus a risk model) keeps capacity for real customers, a **canary**
warns before customers feel the slowdown, and **recovery** detects the shoppers who were still dropped, ranks them
by the extra revenue a message would actually win back, and sends safe, consent-based follow-ups.

> **Status: working prototype validated on a simulator.** All numbers below come from a synthetic Black Friday
> run (`python -m orderguard run`). The pipeline, the safety controls and the measurement design are real; the
> *size* of the messaging effect is an assumption (see `orderguard/outcomes.py`) and must be measured in a pilot.

## How it works (recovery pipeline)

```
shop traffic ──► event stream ──► SessionTracker ──► dropped shoppers
                     ▲                 (bots + canary excluded)
   canary sessions ──┘                         │
   (synthetic checkouts every 5s)              ▼
        │                          priority = cart x (1 - P(return)) x lift
        ▼                                      │
 CanaryMonitor: early warning                  ▼
 (latency rises before errors)     ConsentGate: consent per channel, quiet hours,
                                   48h frequency cap, STOP list, 10% holdout
                                               │
                                               ▼
                              messaging: LLM draft (optional) ─► guardrails ─► template fallback
                                               │
                                               ▼
                           outbox (masked contacts) ─► holdout experiment ─► report
```

## Quick start
```bash
python -m orderguard run            # simulate a peak event, write out/REPORT.md + out/report.html
python -m orderguard shield         # bot shield + recovery experiments, write out/SHIELD.md (about 2 minutes)
python -m orderguard canary-sweep   # canary lead time across 12 seeds
python -m orderguard bench          # detector throughput
python -m unittest discover -s tests -v
```
Python 3.10+, no third-party packages. Optional: `OPENAI_API_KEY` for LLM-drafted messages, and set
`ORDERGUARD_SECRET` (signs resume-cart links). Docker: `docker build -t orderguard . && docker run --rm -v $PWD/out:/out orderguard`.

## Results from the included simulation (seed 7)
| Measure | Result |
|---|---|
| Shopper sessions / dropped by the system | 63,301 / 9,881 (about $844k of carts) |
| Reachable after consent, quiet hours, frequency cap | 5,989 (about $509k) |
| Contacted vs holdout conversion (**assumed effect**) | 18.2% vs 13.9%, +4.3 pp, 95% CI +1.3 to +7.3, p = 0.010 |
| Ranking under a 30% message budget, incremental revenue vs random | cart value only 2.01x, cart x P(return) 1.83x, **incremental priority 2.02x** |
| Canary early warning, 12 seeds | median 49 s before the first customer was rejected (range 36 to 62 s), 0 missed, 0 false alarms |
| Detector throughput (single thread, pure Python, one sandbox) | about 636k events/s (range 561k to 692k) |

Read these honestly:
* The conversion lift is **built from assumed effect sizes**, so it checks the measurement machinery, not the market.
* Ranking by incremental value beats expected-revenue ranking, but is only about 1% better than "biggest cart first" in this
  simulation. Most of the win comes from cart value; the probability model needs real data to earn more.
* Canary thresholds (2x / 6x baseline latency) were chosen from this same simulation. Recalibrate on real traffic.
* The 10% holdout (584 customers) is small; about 2,263 per arm are needed to reliably detect a 3 pp lift. The report prints this.

## Bot shield and recovery results (simulation; `python -m orderguard shield`, full tables in `examples/SHIELD.md`)
Scenario: bots are 15% of sessions (an assumption), same arrivals with and without the shield, 6 seeds.
| Measure (median) | No shield | Shield |
|---|---|---|
| Real customers dropped | 9,816 | 5,002 (**49% fewer**, range 47% to 50%) |
| Real customers who bought | 44,102 | 48,771 |
| Bots' share of served attempts | 18% | 4% |
| Real customers wrongly blocked | 0 | 59 (about 0.1%) |

* Risk model: AUC 0.989 on an unseen seed, precision 100% and recall 72% at the block threshold.
* **It depends on how many bots there are:** 3% fewer drops at 0% bots, 16% at 5%, 49% at 15%, 86% at 30%.
* Automatic spaced-out retries for real shoppers (assumes they accept): about 5,000 -> 3,700 drops.
* All layers together (seed 7): drops 9,873 -> 3,691 and revenue from real customers $3.72M -> $4.24M; messaging the
  rest adds only about $22k expected. Prevention matters far more than messaging.
* Flagging a shopper as dropped after 10 s wrongly flags 11.5% of real shoppers; after 30 s, none. See `RECOVERY.md`.

Honest limits: the traffic, the bots' retry behaviour (12 retries a few seconds apart), trap hit rates and the message
lift are assumptions, so these numbers test the method, not any real store. Large retailers already use bot management
and waiting rooms; this is a prototype of one combined, measurable pipeline, not a claim of novelty.

## Design decisions worth discussing
* **Bot shield:** serve the lowest-risk sessions first and block at the edge only at 0.95 risk, because wrongly
  blocking a real customer is the worst failure. The model is trained on simulated seeds the evaluation never uses.
* **Canary sessions as a honeypot-style control.** A known-good synthetic shopper never changes behaviour, so any
  change in its latency or errors is a clean degradation signal. Latency rises before errors begin, which is why the
  canary can warn first. Canary traffic is tagged synthetic, never counted as customers, never contacted.
* **Rank by incremental revenue.** Someone who would return anyway does not need a nudge. My first version ranked by
  `cart x P(return)` and lost to a cart-value baseline in the simulation; fixing it led to `cart x (1 - P) x lift`.
* **Holdout randomised before ranking** so the lift is a fair comparison (ranked treatment vs unranked holdout would be biased).
* **Bots are excluded** (8+ checkout attempts in 60 s), since blocking them is correct, not a failure to recover.
* **The LLM never writes a URL.** It writes `{resume_link}`; code substitutes an HMAC-signed link after validation.
* **LLM output is untrusted.** Schema, length, opt-out, banned phrases, no links/PII, and every number must appear in the input
  (so no invented prices or discounts). Failure falls back to a deterministic template, so sending never depends on the model.
* **Prompt-injection defence** for visitor-controlled text; contact details are never sent to the LLM; outbox contacts are masked.

## Threat model (short)
| Risk | Control |
|---|---|
| Visitor text tries to steer the LLM | sanitise, cap, drop injection patterns, treat as data in the prompt |
| LLM invents offers or urgency | grounding check on numbers, banned phrases, template fallback |
| Phishing-style links | LLM cannot emit URLs; links are HMAC-signed and verified |
| Spam / consent violations | per-channel consent, quiet hours, frequency cap, STOP suppression |
| Bots distort metrics | bot filter, canary excluded |
| PII leakage | redaction before LLM, masked contacts in logs/outbox |

## Not built yet (be upfront about it)
Real honeypot trap endpoints on a live site and a model trained on production traffic (the shield uses simulated signals),
Real email/SMS sending (the outbox is a file), a trained P(return) model, a live event collector (Kafka/Kinesis),
a persistent store, a real dashboard, and a pilot with a real retailer. See `INTERVIEW.md` for the roadmap.

## Layout
`orderguard/` simulator, shield, canary, detector, scoring, consent, messaging, safety, links, stats, experiments, pipeline, report, CLI.
`tests/` 34 unit and end-to-end tests. `examples/` a sample report, outbox and shield results. `RECOVERY.md` the recovery playbook.
