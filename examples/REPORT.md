# OrderGuard AI: simulated peak-event report

> SIMULATION. Traffic is synthetic. The messaging effect sizes are assumptions (see `outcomes.py`); this run
> validates the pipeline and the measurement design, not real-world lift.

## Funnel
| Step | Count |
|---|---|
| Real shopper sessions | 63,301 |
| Completed checkout | 53,418 |
| Bots excluded | 15 |
| Dropped by the system (rejected, never bought) | 9,881 ($844,058 of carts) |
| Eligible after consent, quiet hours and frequency cap | 5,989 ($508,658) |
| Holdout (deliberately not contacted) | 584 |
| Contacted | 5,405 |
| Gate reasons | {"ok": 5405, "no_consent": 3353, "holdout": 584, "frequency_cap": 539} |

## Holdout experiment (randomised before ranking)
| | Rate |
|---|---|
| Contacted | 18.2% (982/5,405) |
| Holdout | 13.9% (81/584) |
| Difference | +4.3 pp (95% CI +1.3 to +7.3), p = 0.010 |
| Relative lift | 31.0% |
| Incremental revenue (simulated) | $13,427 |

Holdout size check: about 2,263 customers per arm are needed to reliably detect a 3 pp lift.

## Does ranking matter when the message budget is limited? (budget: 1,621 messages)
| Strategy | Incremental revenue | vs random |
|---|---|---|
| Random | $11,241 | 1.00x |
| Cart value only | $22,544 | 2.01x |
| Cart value x P(return) | $20,598 | 1.83x |
| Incremental priority (OrderGuard) | $22,730 | 2.02x |

## Canary
Baseline latency 117 ms. First alert at t=745.0s, first real customer rejection at
t=794.0s: **49s of warning**.

## Performance
148,557 events ingested at 318,807 events/sec (single thread, pure Python).
