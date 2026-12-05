import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["ORDERGUARD_SECRET"] = "test-secret"

from orderguard import experiments, shield  # noqa: E402
from orderguard.pipeline import run  # noqa: E402
from orderguard.simulator import SimConfig, simulate  # noqa: E402


class ShieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = shield.default_model(0.15)

    def test_model_generalises_to_unseen_seed(self):
        m = shield.validation_metrics(0.15)
        self.assertGreater(m["auc"], 0.95)
        self.assertGreater(m["precision"], 0.95)          # blocking should almost never hit a human
        self.assertLess(m["false_positive_rate"], 0.005)

    def test_risk_ordering_makes_sense(self):
        bot = shield.features(True, 150, False, 2.0)
        human = shield.features(False, 1800, True, 60.0)
        self.assertGreater(self.model.score(bot), 0.95)
        self.assertLess(self.model.score(human), 0.05)

    def test_shield_reduces_real_drops_without_blocking_many_humans(self):
        base = SimConfig(seed=3, bot_share=0.15)
        a = experiments.outcome_metrics(simulate(base))
        b = experiments.outcome_metrics(simulate(replace(base, shield=True), risk_model=self.model))
        self.assertLess(b["real_dropped"], 0.7 * a["real_dropped"])
        self.assertGreater(b["real_buyers"], a["real_buyers"])
        self.assertLess(b["wrongly_blocked"], 0.005 * b["real_sessions"])

    def test_same_arrivals_with_and_without_shield(self):
        base = SimConfig(seed=5, bot_share=0.15, duration_s=300)
        a, b = simulate(base), simulate(replace(base, shield=True), risk_model=self.model)
        self.assertEqual(set(a.shoppers), set(b.shoppers))
        self.assertEqual(a.is_bot, b.is_bot)

    def test_default_run_is_unchanged_by_the_new_code(self):
        r = run(llm_limit=0)
        self.assertEqual(r["funnel"]["real_sessions"], 63301)
        self.assertEqual(r["funnel"]["dropped"], 9881)

    def test_canary_and_synthetic_traffic_never_blocked_or_counted(self):
        sim = simulate(SimConfig(seed=2, bot_share=0.15, duration_s=300, shield=True), risk_model=self.model)
        self.assertTrue(all(e.status != 403 for e in sim.events if e.synthetic))

    def test_flagging_too_early_hits_real_shoppers(self):
        sim = simulate(SimConfig(seed=7))
        self.assertGreater(experiments.premature_flag_rate(sim, 10), 0.02)
        self.assertEqual(experiments.premature_flag_rate(sim, 30), 0.0)

    def test_message_value_decays_with_delay(self):
        v = [run(SimConfig(seed=7, duration_s=900, capacity=40.0), idle_s=d, half_life_min=60, llm_limit=0)["money"]["expected_incremental_revenue"]
             for d in (60, 900, 3600)]
        self.assertGreater(v[0], v[1])
        self.assertGreater(v[1], v[2])

    def test_auc_known_values(self):
        self.assertEqual(shield.auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]), 1.0)
        self.assertEqual(shield.auc([0.5, 0.5], [0, 1]), 0.5)


if __name__ == "__main__":
    unittest.main()
