# Recovering real dropped customers: the playbook

Goal: win back as many REAL customers as possible after a peak-traffic drop, quickly, without spamming anyone and
without buying a bigger system. Numbers below come from the simulator (`examples/SHIELD.md`) and rest on stated
assumptions; they show the method, not real-world results.

## The order of work: prevent, keep, recover
1. **Prevent the drop (biggest lever).** Do not let bots use capacity real shoppers need (shield, below).
2. **Keep the cart alive in the session.** If a real shopper is rejected, do not leave them on an error page.
3. **Recover those who still leave**, quickly, with consent.

In the simulation (15% bots), the shield cut real drops by about half, auto-retry removed roughly another quarter of
what was left, and messages recovered the smallest slice. Prevention is worth far more than messaging.

## Tier 0: the shield (before anyone is dropped)
* **Honeypot traps:** a hidden form field and an invisible link that people never touch; a client that does is almost
  surely a bot. Imperfect on purpose in the simulation: 55% of bots hit a trap, 0.2% of humans do by accident.
* **Risk score per attempt** from trap hit, click speed, pointer/touch input and retry speed (logistic regression).
* **Serve the lowest-risk sessions first** when load exceeds capacity; **block at the edge** only at very high risk (0.95),
  because a wrongly blocked real customer is the worst outcome. In the simulation about 0.1% of real shoppers were
  wrongly blocked while about 4% of served attempts were still bots.
* **Fix for false positives (not built):** in the middle risk band (0.7 to 0.95) show a light challenge instead of a block.

## Tier 1: in the session (seconds, no consent needed because it is on-site)
* Show an honest message: "We are very busy. Your cart is saved and we will retry for you."
* Save the cart server-side and retry automatically with jittered spacing (15 to 45 s) so retries do not create a retry storm.
* Simulation (assumes shoppers accept the offer): 2 extra automatic retries cut real drops from about 5,000 to about 3,700 and added about 1,300 buyers.

## Tier 2: detect the ones who are really gone (about 30 seconds after the last activity)
* Mark a session dropped only after it was rejected, never bought, and has been quiet longer than normal retry gaps.
* Do not go below the longest normal retry gap: flagging at 10 s wrongly flags 11.5% of real shoppers, at 20 s 4.3%, at 30 s 0%.
  In a real system, set it from your own retry-gap data (for example the 99th percentile plus a margin).
* Exclude bots and canary traffic; they are not customers.

## Tier 3: win them back fast (minutes, not hours)
* **Who first:** rank by expected INCREMENTAL revenue = cart value x chance they would NOT come back alone x lift.
  Someone who returns anyway does not need a nudge. Ranking only matters when you have a message budget.
* **How:** the preferred channel they consented to (email or SMS), one short honest message with an apology and a
  signed link that restores the cart ("resume link"). No invented discounts, no fake urgency, no links written by the AI.
* **How fast:** under an ASSUMED 60-minute recency half-life, a message at 1 minute is worth about $36k in the
  simulation versus about $18k at 60 minutes and about $0 the next morning. The decay is an assumption: measure it.
* **Rules:** per-channel consent, quiet hours (21:00 to 08:00 local), one contact per 48 hours, STOP honoured at once.

## Tier 4: the ones you cannot message
* No consent means no outbound message. In the simulation about a third of dropped shoppers (3,353 of 9,881) were unreachable.
* Still help them on return: if they come back and sign in, restore the cart and give a priority checkout path.
  Do not try to track people who did not agree to it.

## Tier 5: measure and learn
* Keep a random 10% holdout (decided before ranking) so you can measure whether messages caused purchases.
* Log why each drop happened (429, 503 or 504), time to message, channel and outcome.
* Retrain the risk model and the return-probability model on real events; recalibrate canary thresholds on real traffic.

## What is still missing for production
Real trap endpoints on a live site, labelled production traffic, a real email/SMS sender with bounce and STOP
webhooks, a persistent store, a pilot with a real retailer, and legal review of the consent flows.
