#!/usr/bin/env python3
"""Deterministic role/tier routing for model workers.

It selects a configured logical profile; it does not call a provider, store
credentials or grant approval authority. A model never replaces human signoff.
"""
import argparse
import json
import sys
from pathlib import Path

POLICY_PATH = Path(__file__).with_name("model_policy.json")


def load_policy(path=None):
    path = Path(path) if path else POLICY_PATH
    policy = json.loads(path.read_text(encoding="utf-8"))
    if policy.get("schema") != "rd-foundation-model-policy/0.1":
        raise ValueError("BAD_POLICY_SCHEMA")
    return policy


def role_for(policy, role=None, workstream=None):
    if role:
        return role.upper()
    if workstream:
        return policy["workstream_roles"].get(workstream.upper())
    return None


def _requires_strong(policy, role, risk, novelty, failures, confidence):
    reasons = []
    role_info = policy["roles"][role]
    if role_info["min_tier"] == "strong":
        reasons.append(f"role:{role}")
    escalate = policy.get("escalate_on", {})
    if risk in escalate.get("risk", []):
        reasons.append("risk:" + risk)
    if novelty in escalate.get("novelty", []):
        reasons.append("novelty:" + novelty)
    if failures >= escalate.get("failures", 2):
        reasons.append(f"failures:{failures}")
    if confidence is not None and confidence < escalate.get("confidence_below", 60):
        reasons.append(f"confidence:{confidence}")
    return reasons


def select_profile(policy, *, role=None, workstream=None, risk="medium", novelty="medium",
                   requires=(), failures=0, confidence=None, available_profiles=None):
    role = role_for(policy, role=role, workstream=workstream)
    if not role or role not in policy["roles"]:
        raise ValueError("UNKNOWN_ROLE_OR_WORKSTREAM")
    role_info = policy["roles"][role]
    result = {
        "role": role,
        "status": "BLOCKED",
        "profile_id": None,
        "tier": None,
        "model_ref": "",
        "provider_profile": "",
        "required_capabilities": sorted(set(requires)),
        "reasons": [],
        "can_approve": False,
        "approval_authority": "HUMAN_ONLY",
        "requires_human_review": True,
    }
    if role == "HUMAN":
        result.update({"status": "HUMAN_REQUIRED", "tier": "human", "reasons": ["human_only"]})
        return result

    reasons = _requires_strong(policy, role, risk, novelty, failures, confidence)
    minimum_tier = "strong" if reasons else role_info["min_tier"]
    result["reasons"] = reasons
    tiers = policy["tiers"]
    profiles = policy["profiles"]
    available = set(available_profiles) if available_profiles else set(profiles)
    required = set(requires)
    candidates = []
    for pid, profile in profiles.items():
        if pid not in available:
            continue
        if tiers.get(profile["tier"], 0) < tiers.get(minimum_tier, 0):
            continue
        if not required.issubset(set(profile.get("capabilities", []))):
            continue
        candidates.append((tiers.get(profile["tier"], 0), pid, profile))
    if not candidates:
        result["reasons"].append("no_profile_with_required_tier_and_capabilities")
        return result
    _, pid, profile = sorted(candidates, key=lambda item: (item[0], item[1]))[0]
    result.update(
        {
            "status": "SELECTED",
            "profile_id": pid,
            "tier": profile["tier"],
            "model_ref": profile.get("model_ref", ""),
            "provider_profile": profile.get("provider_profile", ""),
            "can_approve": False,
        }
    )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--role")
    group.add_argument("--workstream")
    parser.add_argument("--risk", default="medium", choices=["low", "medium", "high", "critical"])
    parser.add_argument("--novelty", default="medium", choices=["low", "medium", "high"])
    parser.add_argument("--requires", default="", help="comma-separated capability names")
    parser.add_argument("--failures", type=int, default=0)
    parser.add_argument("--confidence", type=int)
    parser.add_argument("--available-profile", action="append", default=[])
    parser.add_argument("--policy")
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
        requires = [x.strip() for x in args.requires.split(",") if x.strip()]
        result = select_profile(
            policy, role=args.role, workstream=args.workstream, risk=args.risk, novelty=args.novelty,
            requires=requires, failures=args.failures, confidence=args.confidence,
            available_profiles=args.available_profile or None,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "SELECTED" else 1
    except (OSError, ValueError, KeyError) as exc:
        print(f"MODEL_ROUTER_ERROR {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
