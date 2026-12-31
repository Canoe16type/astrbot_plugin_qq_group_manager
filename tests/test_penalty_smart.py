"""单元测试：智能分级处罚规则。"""
import unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from astrbot_plugin_qq_group_manager.qgm2.core.penalty import plan_penalty

BASE_GS = {"smart_penalty": True, "smart_tier_bump_at": 2, "smart_force_mute_priors": 5,
           "smart_max_multiplier": 3, "confidence_threshold": 0.75, "warn_confidence_threshold": 0.6,
           "max_mute_seconds": 604800, "default_mute_seconds": 600}
CFG = {"moderation_action": "recall_mute", "mute_minutes": 10}


class SmartPenaltyTests(unittest.TestCase):
    def test_off_uses_fixed_action(self):
        p = plan_penalty(CFG, {"result": "violation", "severity": "high", "confidence": 0.9}, 3, {"smart_penalty": False})
        self.assertEqual(p["action"], "recall_mute"); self.assertEqual(p["minutes"], 10); self.assertFalse(p["smart"])

    def test_tiers_and_priors(self):
        for sev, priors, exp_action, exp_eff in [
            ("low", 0, "notice", "low"), ("low", 2, "recall_warn", "medium"),
            ("medium", 0, "recall_warn", "medium"), ("high", 0, "mute", "high"),
            ("low", 5, "mute", "high"),
        ]:
            p = plan_penalty(CFG, {"result": "violation", "severity": sev, "confidence": 0.9}, priors, BASE_GS)
            self.assertEqual(p["action"], exp_action, (sev, priors, p))
            self.assertEqual(p["severity_effective"], exp_eff)
        p = plan_penalty(CFG, {"result": "violation", "severity": "high", "confidence": 0.9}, 4, BASE_GS)
        self.assertEqual(p["minutes"], 4320); self.assertNotIn("升档", p["reason"])

    def test_confidence_thresholds(self):
        self.assertEqual(plan_penalty(CFG, {"severity": "high", "confidence": 0.5, "source": "model"}, 0, BASE_GS)["action"], "todo")
        self.assertEqual(plan_penalty(CFG, {"severity": "medium", "confidence": 0.65, "source": "model"}, 0, BASE_GS)["action"], "recall_warn")
        self.assertEqual(plan_penalty(CFG, {"severity": "medium", "confidence": 0.3, "source": "model"}, 0, BASE_GS)["action"], "none")

    def test_bump_at_zero_disables_escalation(self):
        gs = dict(BASE_GS); gs["smart_tier_bump_at"] = 0; gs["smart_force_mute_priors"] = 0
        p = plan_penalty(CFG, {"result": "violation", "severity": "low", "confidence": 0.9}, 10, gs)
        self.assertEqual(p["severity_effective"], "low"); self.assertEqual(p["action"], "notice")


if __name__ == "__main__":
    unittest.main()
