# Interview guide for OrderGuard AI

## The 10-second pitch
"During Black Friday, servers throttle real shoppers, and part of the traffic is bots using capacity customers needed.
OrderGuard has three layers: a bot shield that uses honeypot traps and a risk model to serve real customers first, a
canary shopper that warns before customers feel the slowdown, and a recovery step that follows up with the real
customers who were still dropped, using consent-based messages. It is a simulation, and in it the shield roughly
halved real customers dropped when bots were 15% of traffic."

## Resume bullet
Right now (simulation only, say so):
> Built OrderGuard AI, a peak-traffic recovery system: streaming drop detection, canary-based early warning,
> incremental-revenue ranking, consent-gated outreach and validated LLM messaging. In a simulated Black Friday (63k
> sessions) the canary warned a median 49 s before the first customer rejection across 12 seeds, and the detector
> processed about 600k events/s on one thread.

After a real pilot, replace with the measured holdout lift. Do not quote the simulated 4.3 pp as a result.

## Added: shield and recovery talking points
* Resume bullet addition (simulation only): "Added a honeypot-trap bot shield with a pure-Python logistic-regression risk model
  (AUC 0.99 on an unseen simulated seed); in a simulated sale with 15% bots it cut real customers dropped by about half."
* Be ready to say that the benefit depends on bot share (3% fewer drops at 0% bots, 86% at 30%) and that bot share and bot
  behaviour are assumptions.
* The shield wrongly blocked about 0.1% of real shoppers in the simulation. Say how you would reduce it: a light challenge in
  the middle risk band instead of a block.
* Recovery order: prevent, keep the cart alive in the session, then message. In the simulation messaging was the smallest slice.

## Questions you should expect (with honest answers)
**Why not just scale the servers?** Autoscaling takes minutes and costs money for a spike that lasts an hour; some
requests are lost before capacity arrives. This recovers what is lost. It complements scaling.

**How do you know the messages cause the extra purchases?** A holdout group randomised before ranking. In the
simulation the effect is assumed, so it only validates the method. A pilot would measure it.

**Your first ranking lost to a simple baseline. What happened?** I ranked by cart x P(return). People likely to return
anyway got priority, wasting messages. The right quantity is incremental: cart x (1 - P) x lift. That is a causal
framing, and the holdout is what lets you estimate the lift per channel.

**Is the canary really a honeypot?** It is honeypot-style: a decoy user whose normal behaviour is known, so deviations
are high-signal. It is not deception of attackers. Latency rises as utilisation approaches 100%, so it leads errors.

**How would it scale to 100x?** Put the tracker behind a stream (Kafka/Kinesis), shard by session id, keep state in
Redis, make the tracker's idle check a timer instead of a scan, run message generation in workers with a queue, cache
templates, and rate-limit LLM calls.

**Where does it break?** Thresholds tuned on a simulator. The P(return) priors are not trained. Consent data quality in
real CRMs. Delivery (carrier and email reputation). Measuring lift needs enough holdout (the report prints the size).

**What are the ethics risks?** Spamming people the system itself failed. Hence consent, quiet hours, frequency cap,
STOP handling, no fake urgency or discounts, a sincere apology, and human-reviewable outbox.

**What would you do next?** (1) pilot with one retailer and a 20% holdout, (2) train P(return) on logged events,
(3) real sender with bounce/STOP webhooks, (4) calibrate canary thresholds from real traffic, (5) dashboard.

**Doesn't Amazon already do bot management?** Yes, large retailers use bot management, rate limiting and waiting rooms. This
is a small prototype that combines honeypot signals, risk-ordered load shedding, a canary and recovery in one pipeline with
measurement. I would not claim it is new, and I would not claim it beats what they have.

**What about real customers you block by mistake?** About 0.1% in the simulation. Blocking only happens above 0.95 risk,
and the lower-risk band is just served last. A real system should add a light challenge for the middle band and track the
wrongly-blocked rate as a main metric.

**How fast should you contact a dropped customer?** As soon as you are sure they are gone. In the simulation, flagging after
10 s wrongly flags 11.5% of real shoppers and 30 s flags none, so I would set it from real retry-gap data. How much faster
messages help depends on an assumed recency decay, so I would measure it in a pilot.

## Demo script (3 minutes)
1. `python -m orderguard run` and open `out/report.html`: load vs capacity, canary line before the first drop.
2. Open `out/outbox.jsonl`: one message, point out the apology, masked contact, signed link, "Reply STOP".
3. Show `messaging.check` rejecting an LLM draft that invents "20% off" (the unit test does this).
4. Run `python -m orderguard canary-sweep` to show it is not one lucky seed.
5. Run `python -m orderguard shield` (about 2 minutes) or open `examples/SHIELD.md` to show shield vs no shield and the bot-share table.
6. Say what is simulated and what is not.

## Selling it beyond one company
Same problem hits ticketing, travel booking, food delivery and banks on payroll days. Offer a one-event pilot: you
integrate an event feed, run with a holdout, and report incremental revenue. Package as an event API + rules + report.
