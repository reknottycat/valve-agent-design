"""Tests for role-based model routing and escalation."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "routing"))

import model_router as mr


class ModelRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = mr.load_policy()

    def test_economy_worker_for_low_risk_environment(self):
        result = mr.select_profile(self.policy, workstream="ENV", risk="low", novelty="low")
        self.assertEqual(result["status"], "SELECTED")
        self.assertEqual(result["role"], "ENV_WORKER")
        self.assertEqual(result["tier"], "economy")
        self.assertEqual(result["profile_id"], "economy_default")
        self.assertFalse(result["can_approve"])
        self.assertEqual(result["approval_authority"], "HUMAN_ONLY")

    def test_design_workstream_requires_strong(self):
        result = mr.select_profile(self.policy, workstream="CAD", risk="medium")
        self.assertEqual(result["status"], "SELECTED")
        self.assertEqual(result["role"], "DESIGN_WORKER")
        self.assertEqual(result["tier"], "strong")
        self.assertEqual(result["profile_id"], "strong_default")

    def test_risk_novelty_failures_confidence_escalate(self):
        high_risk = mr.select_profile(self.policy, role="ENV_WORKER", risk="high")
        self.assertEqual(high_risk["tier"], "strong")
        self.assertIn("risk:high", high_risk["reasons"])
        low_conf = mr.select_profile(self.policy, role="KNOWLEDGE_WORKER", confidence=40)
        self.assertEqual(low_conf["tier"], "strong")
        self.assertIn("confidence:40", low_conf["reasons"])
        retry = mr.select_profile(self.policy, role="CHECK_WORKER", failures=2)
        self.assertEqual(retry["tier"], "strong")
        self.assertIn("failures:2", retry["reasons"])

    def test_missing_capability_or_profile_blocks(self):
        no_cap = mr.select_profile(self.policy, role="ENV_WORKER", requires=["native_unavailable"])
        self.assertEqual(no_cap["status"], "BLOCKED")
        only_economy = mr.select_profile(
            self.policy, workstream="CAD", available_profiles=["economy_default"]
        )
        self.assertEqual(only_economy["status"], "BLOCKED")

    def test_human_required_is_not_a_model_profile(self):
        human = mr.select_profile(self.policy, role="HUMAN")
        self.assertEqual(human["status"], "HUMAN_REQUIRED")
        self.assertFalse(human["can_approve"])
        self.assertEqual(human["approval_authority"], "HUMAN_ONLY")
        self.assertEqual(mr.role_for(self.policy, workstream="VER"), "REVIEWER")


if __name__ == "__main__":
    unittest.main()
