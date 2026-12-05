"""CLI:  python -m orderguard run|bench|canary-sweep"""
import argparse
import json
import logging

from . import experiments, report
from .pipeline import run
from .simulator import SimConfig


def main():
    ap = argparse.ArgumentParser(prog="orderguard", description="Recover customers lost during peak-traffic events.")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="simulate a peak event and run the full pipeline")
    r.add_argument("--seed", type=int, default=7)
    r.add_argument("--capacity", type=float, default=90.0, help="checkout attempts/sec the system can serve")
    r.add_argument("--peak", type=float, default=140.0, help="extra arrivals/sec at the top of the spike")
    r.add_argument("--out", default="out")
    r.add_argument("--llm-limit", type=int, default=25, help="max messages drafted by the LLM (needs OPENAI_API_KEY)")
    sh = sub.add_parser("shield", help="bot shield + recovery experiments; writes out/SHIELD.md (takes about 2 minutes)")
    sh.add_argument("--seeds", type=int, default=6)
    sh.add_argument("--out", default="out")
    sub.add_parser("bench", help="measure detector throughput")
    sub.add_parser("canary-sweep", help="canary lead time across seeds")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    if args.cmd == "shield":
        import os
        from . import shield as sh_mod
        seeds = range(1, args.seeds + 1)
        sim7 = experiments.simulate(SimConfig(seed=7))
        data = {"validation": sh_mod.validation_metrics(), "compare": experiments.shield_compare(seeds),
                "sweep": experiments.bot_share_sweep(seeds=range(1, min(args.seeds, 3) + 1)),
                "rescue": experiments.rescue_compare(seeds), "delay": experiments.delay_sweep(),
                "premature": {i: experiments.premature_flag_rate(sim7, i) for i in (10, 20, 30, 60, 120)},
                "full": experiments.full_stack()}
        os.makedirs(args.out, exist_ok=True)
        text = report.shield_markdown(data)
        with open(os.path.join(args.out, "SHIELD.md"), "w") as fh:
            fh.write(text)
        print(text)
    elif args.cmd == "bench":
        print(json.dumps(experiments.bench(), indent=2))
    elif args.cmd == "canary-sweep":
        print(json.dumps(experiments.canary_sweep(), indent=2))
    else:
        a = args if args.cmd == "run" else ap.parse_args(["run"])
        res = run(SimConfig(seed=a.seed, capacity=a.capacity, peak_rate=a.peak), llm_limit=a.llm_limit, out_dir=a.out)
        report.write(res, a.out)
        print(report.markdown(res))
        print(f"Wrote {a.out}/REPORT.md, report.html, results.json, outbox.jsonl")


if __name__ == "__main__":
    main()
