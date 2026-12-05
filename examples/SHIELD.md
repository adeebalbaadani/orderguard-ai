# OrderGuard AI: bot shield and recovery experiments

> SIMULATION. Traffic, bots and customer behaviour are synthetic. Bot share, bot retry behaviour, trap hit rates,
> message lift and the recency decay are ASSUMPTIONS. These numbers test the method; they are not evidence about any real store.

## 1. Risk model (trained on seeds 101-102, checked on unseen seed 103)
AUC 0.989. At the block threshold (0.95): precision 100%, recall 72%, false-positive rate 0.07% of human attempts.
Inputs: honeypot trap hit, click speed, any pointer/touch input, retry speed. The model is a pure-Python logistic regression.

## 2. Shield vs no shield (same arrivals, 6 seeds, bots = 15% of sessions)
| Measure (median) | No shield | Shield |
|---|---|---|
| Real customers dropped (rejected, never bought) | 9,816 | 5,002 |
| Real customers who bought | 44,102 | 48,771 |
| Revenue from real customers | $3,752,531 | $4,158,807 |
| Lost cart value (dropped) | $833,686 | $423,331 |
| Bots' share of served checkout attempts | 18% | 4% |
| Real customers wrongly blocked (false positives) | 0 | 59 |

Drops fell by 49% (range 47% to 50%); the shield helped in 6 of 6 seeds.

## 3. Where the shield helps: it depends on how many bots there are
| Bot share | Dropped, no shield | Dropped, shield | Reduction | Wrongly blocked |
|---|---|---|---|---|
| 0% | 10,016 | 9,544 | 3% | 0 |
| 2% | 9,672 | 9,106 | 6% | 10 |
| 5% | 9,800 | 8,369 | 16% | 31 |
| 15% | 9,790 | 5,024 | 49% | 57 |
| 30% | 9,585 | 1,301 | 86% | 86 |

With few bots there is little to gain. The benefit is large only if bots really take a big share of capacity.

## 4. Automatic retries for real shoppers ("we saved your cart, retrying for you")
With 2 extra spaced-out retries (shield on): dropped 5,002 -> 3,718, buyers 48,771 -> 50,090 (median of seeds). This assumes shoppers accept the offer.

## 5. Recovery speed (expected incremental revenue from messaging, ASSUMED 60-minute recency half-life)
| Time from drop to message | Expected incremental revenue |
|---|---|
| 1 min | $36,493 |
| 5 min | $34,845 |
| 15 min | $31,043 |
| 30 min | $26,104 |
| 60 min | $18,458 |
| 780 min | $5 |

Do not flag a shopper as dropped too early. Share of real shoppers who were rejected, paused, and then bought on their own after the pause:
| Idle threshold | Wrongly flagged |
|---|---|
| 10 s | 11.5% |
| 20 s | 4.3% |
| 30 s | 0.0% |
| 60 s | 0.0% |
| 120 s | 0.0% |

## 6. All layers together (seed 7, 2 auto-retries, idle threshold 30 s)
| | Do nothing | Shield + auto-retry + messaging |
|---|---|---|
| Real customers dropped | 9,873 | 3,691 |
| Revenue from real customers | $3,718,559 | $4,241,879 |
| Lost cart value | $843,352 | $318,437 |
| Expected extra revenue from messages to the dropped | $37,175 (if messaged) | $21,978 |
| Real customers wrongly blocked | 0 | 27 |

In this simulation, preventing drops is worth far more than messaging the ones who still get dropped.
