"""单元测试：智能分级处罚 2.0。"""
import unittest
from _util import ROOT
import sys
sys.path.insert(0, str(ROOT.parent))
from astrbot_plugin_qq_group_manager.qgm2.core.penalty import plan_penalty


GS_SMART = {"smart_penalty": True, "smart_tier_bump_at": 2, "smart_force_mute_priors": 5,
            "smart_max_multiplier": 3, "confidence_threshold": 0.75, "warn_confidence_threshold": 0.6,
            "max_mute_seconds": 604800}
CFG = {"moderation_action": "notice", "mute_minutes": 10}


class SmartPenaltyV2Tests(unittest.TestCase):
    def test_switch_off_uses_fixed_group_action_and_minutes(self):
        plan = plan_penalty(CFG, {"severity": "high", "confidence": 0.1, "result": "violation"}, 50, {"smart_penalty": False})
        self.assertFalse(plan["smart"])
        self.assertEqual(plan["action"], "notice")
        self.assertEqual(plan["seconds"], 0)  # fixed notice has no mute
        cfg2 = {"moderation_action": "recall_mute", "mute_minutes": 15}
        plan2 = plan_penalty(cfg2, {"severity": "low", "confidence": 0.99}, 0, {"smart_penalty": False})
        self.assertEqual(plan2["action"], "recall_mute")
        self.assertEqual(plan2["minutes"], 15)
        self.assertTrue(plan2["recall"] and plan2["mute"])

    def test_smart_action_by_severity(self):
        low = plan_penalty(CFG, {"severity": "low", "confidence": 0.9}, 0, GS_SMART)
        self.assertEqual(low["action"], "notice"); self.assertFalse(low["recall"])
        med = plan_penalty(CFG, {"severity": "medium", "confidence": 0.9}, 0, GS_SMART)
        self.assertEqual(med["action"], "recall_warn"); self.assertTrue(med["recall"]); self.assertFalse(med["mute"])
        high = plan_penalty(CFG, {"severity": "high", "confidence": 0.9}, 0, GS_SMART)
        self.assertEqual(high["action"], "mute"); self.assertEqual(high["seconds"], 86400); self.assertFalse(high["recall"])

    def test_prior_tier_bump_and_multiplier(self):
        # low + 2 priors -> medium
        p1 = plan_penalty(CFG, {"severity": "low", "confidence": 0.9}, 2, GS_SMART)
        self.assertEqual(p1["action"], "recall_warn")
        self.assertEqual(p1["severity_effective"], "medium")
        # low + 4 priors -> high, base 600s * (1+4*0.5)=1800s
        p2 = plan_penalty(CFG, {"severity": "low", "confidence": 0.9}, 4, GS_SMART)
        self.assertEqual(p2["action"], "mute")
        self.assertEqual(p2["seconds"], 1800)
        self.assertEqual(p2["escalation"], 3.0)
        self.assertEqual(p2["severity_effective"], "high")
        # max multiplier cap
        p3 = plan_penalty(CFG, {"severity": "medium", "confidence": 0.9}, 20, dict(GS_SMART, smart_force_mute_priors=0))
        self.assertEqual(p3["action"], "mute")
        self.assertEqual(p3["escalation"], 3.0)
        self.assertEqual(p3["seconds"], 3600 * 3)

    def test_force_mute_priors_and_cap(self):
        gs = dict(GS_SMART, max_mute_seconds=100000, smart_max_multiplier=10)
        p = plan_penalty(CFG, {"severity": "low", "confidence": 0.9}, 5, gs)
        self.assertEqual(p["action"], "mute")
        self.assertEqual(p["severity_effective"], "high")
        # base high 86400 * min(1+2.5,10)=3.5 -> 302400 capped at 100000
        self.assertEqual(p["seconds"], 100000)

    def test_confidence_thresholds(self):
        # high severity low confidence -> manual review
        p1 = plan_penalty(CFG, {"severity": "high", "confidence": 0.5}, 0, GS_SMART)
        self.assertEqual(p1["action"], "todo"); self.assertTrue(p1["todo"]); self.assertTrue(p1["recall"])
        # medium severity between warn and main threshold -> warning only (recall)
        p2 = plan_penalty(CFG, {"severity": "medium", "confidence": 0.65}, 0, GS_SMART)
        self.assertEqual(p2["action"], "recall_warn"); self.assertTrue(p2["warn"])
        # low severity between thresholds -> warning without recall
        p3 = plan_penalty(CFG, {"severity": "low", "confidence": 0.65}, 0, GS_SMART)
        self.assertEqual(p3["action"], "notice"); self.assertFalse(p3["recall"])
        # below warn threshold -> none
        p4 = plan_penalty(CFG, {"severity": "medium", "confidence": 0.4}, 0, GS_SMART)
        self.assertEqual(p4["action"], "none")
        # keyword deterministic hit counts as confidence 1.0 even if confidence missing
        p5 = plan_penalty(CFG, {"severity": "medium", "confidence": 0, "matched": ["bad"], "source": "keyword"}, 0, GS_SMART)
        self.assertEqual(p5["action"], "recall_warn")
        self.assertEqual(p5["confidence"], 1.0)


if __name__ == "__main__":
    unittest.main()
