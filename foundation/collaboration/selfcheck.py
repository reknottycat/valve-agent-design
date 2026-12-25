#!/usr/bin/env python3
"""Reproducible self-check for the collaboration contract deliverables."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
VALIDATOR = ROOT / "validate.py"
TEAMS_DIR = ROOT / "teams"


def run_validator(args: list[str]) -> tuple[int, dict[str, Any]]:
    command = [sys.executable, "-B", "validate.py", *args, "--json"]
    completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        # If JSON parsing fails, return stderr as message
        payload = {
            "status": "ERROR",
            "kind": "unknown",
            "file": args[-1] if args else "",
            "error_count": 1,
            "errors": [{"path": "$", "code": "VALIDATOR_ERROR", "message": completed.stderr.strip()}],
        }
    return completed.returncode, payload


def error_codes(payload: dict[str, Any]) -> set[str]:
    return {item.get("code", "") for item in payload.get("errors", []) if isinstance(item, dict)}


def check_case(
    *,
    label: str,
    args: list[str],
    expected_exit: int,
    expected_status: str,
    expected_codes: set[str] | None = None,
    lines: list[str],
    failures: list[str],
) -> None:
    code, payload = run_validator(args)
    actual_codes = error_codes(payload)
    missing_codes = sorted((expected_codes or set()) - actual_codes)
    ok = code == expected_exit and payload.get("status") == expected_status and not missing_codes
    file_label = payload.get("file", args[-1] if args else "")
    kind_label = payload.get("kind", "unknown")
    if ok:
        suffix = f" codes={','.join(sorted(actual_codes))}" if actual_codes else ""
        lines.append(
            f"PASS {label} exit={code} expect={expected_exit} status={expected_status} "
            f"kind={kind_label} file={file_label}{suffix}"
        )
    else:
        message = (
            f"FAIL {label} exit={code} expect={expected_exit} status={payload.get('status')} "
            f"expect_status={expected_status} kind={kind_label} file={file_label} "
            f"missing_codes={missing_codes} actual_codes={sorted(actual_codes)}"
        )
        lines.append(message)
        failures.append(message)


def check_schema_files(lines: list[str], failures: list[str]) -> None:
    schema_files = sorted((ROOT / "schema").glob("*.json"))
    for path in schema_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
            lines.append(f"PASS schema-json file={path.relative_to(ROOT)}")
        except Exception as exc:  # noqa: BLE001
            message = f"FAIL schema-json file={path.relative_to(ROOT)} error={exc}"
            lines.append(message)
            failures.append(message)

    machines_path = ROOT / "schema" / "state-machines.json"
    try:
        config = json.loads(machines_path.read_text(encoding="utf-8"))
        machines = config["machines"]
        for name in sorted(machines):
            machine = machines[name]
            states = set(machine["states"])
            if machine["initial"] not in states:
                raise ValueError(f"{name}: initial state missing")
            transitions = machine["transitions"]
            if set(transitions) != states:
                raise ValueError(f"{name}: transitions must define every state")
            for source, targets in transitions.items():
                for target in targets:
                    if target not in states:
                        raise ValueError(f"{name}: transition {source}->{target} targets unknown state")
                if source in machine.get("terminal", []) and targets:
                    raise ValueError(f"{name}: terminal state {source} has outgoing transitions")
            for target in machine.get("allowed_actors", {}):
                if target not in states:
                    raise ValueError(f"{name}: allowed_actors names unknown state {target}")
            for target in machine.get("gate_required_to", {}):
                if target not in states:
                    raise ValueError(f"{name}: gate_required_to names unknown state {target}")
        lines.append(f"PASS state-machines file=schema/state-machines.json machines={len(machines)}")
    except Exception as exc:  # noqa: BLE001
        message = f"FAIL state-machines error={exc}"
        lines.append(message)
        failures.append(message)


def check_team_structures(lines: list[str], failures: list[str]) -> None:
    mapping_path = TEAMS_DIR / "role-map.json"
    try:
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
        team_map = mapping["team_files"]
        actual_team_files = sorted(path.name for path in TEAMS_DIR.glob("*.team.json"))
        expected_team_files = sorted(team_map)
        if actual_team_files != expected_team_files:
            raise ValueError(f"team files {actual_team_files} != role-map {expected_team_files}")
    except Exception as exc:  # noqa: BLE001
        message = f"FAIL team-map error={exc}"
        lines.append(message)
        failures.append(message)
        return

    for filename in actual_team_files:
        path = TEAMS_DIR / filename
        try:
            team = json.loads(path.read_text(encoding="utf-8"))
            mapping_entry = team_map[filename]
            assert team["version"] == 1
            assert team["name"] == mapping_entry["current_name"]
            assert isinstance(team["goal"], str) and team["goal"].strip()
            assert team["mode"] in {"auto", "team", "delegation", "swarm"}
            assert team["autoApprove"] is False
            assert team["language"] in {"zh", "en", "zh-Hant"}
            assert isinstance(team["maxMembers"], int) and 1 <= team["maxMembers"] <= 16
            assert mapping_entry["lead"]["role_id"] == "research_manager"
            lead = team["lead"]
            assert all(isinstance(lead.get(key), str) and lead[key].strip() for key in ("agent", "model", "effort"))
            role_names = [role["name"] for role in team["roles"]]
            candidate_names = [candidate["name"] for candidate in team["candidates"]]
            assert len(role_names) == len(set(role_names))
            assert len(candidate_names) == len(set(candidate_names))
            assert set(role_names).isdisjoint(candidate_names)
            assert set(role_names) == set(mapping_entry["roles"])
            assert set(candidate_names) == set(mapping_entry["candidates"])
            for role in team["roles"]:
                assert role["agent"].strip()
                assert role["model"].strip()
                assert role["effort"].strip()
                assert isinstance(role["folders"], list)
                assert all(isinstance(folder, str) and folder.strip() for folder in role["folders"])
                assert role["instructions"].strip()
            for candidate in team["candidates"]:
                assert candidate["agent"].strip()
                assert candidate["model"].strip()
                assert candidate["effort"].strip()
                assert candidate["notes"].strip()
            lines.append(
                f"PASS team-structure file=teams/{filename} mode={team['mode']} "
                f"roles={len(team['roles'])} candidates={len(team['candidates'])}"
            )
        except Exception as exc:  # noqa: BLE001
            message = f"FAIL team-structure file=teams/{filename} error={exc}"
            lines.append(message)
            failures.append(message)


def main() -> int:
    lines: list[str] = []
    failures: list[str] = []

    check_schema_files(lines, failures)

    positive_cases = [
        ("handoff-valid", ["--kind", "handoff", "examples/valid/handoff.valid.json"], "OK", set()),
        (
            "handoff-qmap-valid",
            ["--kind", "handoff", "--q-map", "examples/q-map.fixture.tsv", "examples/valid/handoff.valid.json"],
            "OK",
            set(),
        ),
        ("receipt-valid", ["--kind", "receipt", "examples/valid/receipt.valid.json"], "OK", set()),
        (
            "state-transition-valid",
            ["--kind", "state_transition", "examples/valid/state-transition.valid.json"],
            "OK",
            set(),
        ),
        (
            "pr-gate-merge-valid",
            ["--kind", "pr_gate", "examples/valid/pr-gate.valid.merge.json"],
            "OK",
            set(),
        ),
        (
            "pr-gate-report-only-valid",
            ["--kind", "pr_gate", "examples/valid/pr-gate.valid.report-only.json"],
            "OK",
            set(),
        ),
        ("legacy-prose", ["--kind", "handoff", "examples/valid/legacy-prose.md"], "LEGACY_READ_ONLY", set()),
        (
            "legacy-json",
            ["--kind", "handoff", "examples/valid/legacy-record.json"],
            "LEGACY_READ_ONLY",
            set(),
        ),
        # Old name review_decision compatibility
        (
            "pr-gate-review-decision-alias",
            ["--kind", "review_decision", "examples/valid/pr-gate.valid.merge.json"],
            "OK",
            set(),
        ),
        (
            "pr-gate-auto-detect-review-decision",
            ["--kind", "auto", "examples/valid/pr-gate.valid.merge.json"],
            "OK",
            set(),
        ),
        # Old name review_decision compatibility - explicit pr_gate kind with old contract_type
        (
            "pr-gate-explicit-review-decision",
            ["--kind", "pr_gate", "examples/valid/review-decision.valid.merge.json"],
            "OK",
            set(),
        ),
    ]
    for label, args, expected_status, expected_codes in positive_cases:
        check_case(
            label=label,
            args=args,
            expected_exit=0,
            expected_status=expected_status,
            expected_codes=expected_codes,
            lines=lines,
            failures=failures,
        )

    check_case(
        label="legacy-strict-prose",
        args=["--kind", "handoff", "--strict-legacy", "examples/valid/legacy-prose.md"],
        expected_exit=1,
        expected_status="INVALID",
        expected_codes={"LEGACY_STRICT_MODE"},
        lines=lines,
        failures=failures,
    )

    invalid_cases = [
        (
            "handoff-missing-acceptance",
            ["--kind", "handoff", "examples/invalid/handoff.missing-acceptance.json"],
            {"REQUIRED"},
        ),
        (
            "handoff-authority-conflict",
            ["--kind", "handoff", "examples/invalid/handoff.authority-conflict.json"],
            {"AUTHORITY_CONFLICT", "MERGE_POLICY", "OWNER_APPROVAL_REQUIRED", "FORBIDDEN_INCOMPLETE"},
        ),
        (
            "handoff-unknown-q",
            [
                "--kind",
                "handoff",
                "--q-map",
                "examples/q-map.fixture.tsv",
                "examples/invalid/handoff.unknown-q.json",
            ],
            {"Q_REF_NOT_MAPPED"},
        ),
        (
            "receipt-delivered-without-evidence",
            ["--kind", "receipt", "examples/invalid/receipt.delivered-without-evidence.json"],
            {"DELIVERY_EVIDENCE", "DELIVERY_VERIFICATION", "DELIVERY_COUNTEREXAMPLE"},
        ),
        (
            "receipt-self-review-independent",
            ["--kind", "receipt", "examples/invalid/receipt.self-review-independent.json"],
            {"SELF_REVIEW_NOT_INDEPENDENT"},
        ),
        (
            "state-transition-skipped-review",
            ["--kind", "state_transition", "examples/invalid/state-transition.skipped-review.json"],
            {"ILLEGAL_TRANSITION"},
        ),
        (
            "state-transition-unauthorized-actor",
            ["--kind", "state_transition", "examples/invalid/state-transition.unauthorized-actor.json"],
            {"ACTOR_NOT_ALLOWED"},
        ),
        (
            "pr-gate-merge-with-failed-ci",
            ["--kind", "pr_gate", "examples/invalid/pr-gate.merge-with-failed-ci.json"],
            {"MERGE_GATE_CI"},
        ),
        (
            "pr-gate-merge-stale-head",
            ["--kind", "pr_gate", "examples/invalid/pr-gate.merge-stale-head.json"],
            {"MERGE_GATE_HEAD"},
        ),
        (
            "pr-gate-merge-draft",
            ["--kind", "pr_gate", "examples/invalid/pr-gate.merge-draft.json"],
            {"MERGE_GATE_DRAFT"},
        ),
        (
            "team-duplicate-role",
            ["--kind", "team", "examples/invalid/team.duplicate-role.json"],
            {"DUPLICATE_ROLE_NAME", "ROLE_INSTRUCTIONS_REQUIRED"},
        ),
        # Duplicate handoff_id with registry
        (
            "handoff-duplicate-id",
            ["--kind", "handoff", "--registry", "examples/registry.json", "examples/valid/handoff.valid.json"],
            {"DUPLICATE_HANDOFF_ID", "DUPLICATE_DISPATCH"},
        ),
    ]
    for label, args, expected_codes in invalid_cases:
        check_case(
            label=label,
            args=args,
            expected_exit=1,
            expected_status="INVALID",
            expected_codes=expected_codes,
            lines=lines,
            failures=failures,
        )

    # Registry validation errors - nonexistent path
    check_case(
        label="registry-nonexistent",
        args=["--kind", "handoff", "--registry", "examples/nonexistent.json", "examples/valid/handoff.valid.json"],
        expected_exit=2,
        expected_status="ERROR",
        expected_codes=set(),
        lines=lines,
        failures=failures,
    )

    # Registry validation errors - invalid JSON
    check_case(
        label="registry-invalid-json",
        args=["--kind", "handoff", "--registry", "examples/invalid-registry.json", "examples/valid/handoff.valid.json"],
        expected_exit=2,
        expected_status="ERROR",
        expected_codes=set(),
        lines=lines,
        failures=failures,
    )

    # Registry validation errors - null root
    check_case(
        label="registry-null-root",
        args=["--kind", "handoff", "--registry", "examples/registry-null.json", "examples/valid/handoff.valid.json"],
        expected_exit=2,
        expected_status="ERROR",
        expected_codes=set(),
        lines=lines,
        failures=failures,
    )

    # Registry validation errors - array handoff_id
    check_case(
        label="registry-array-id",
        args=["--kind", "handoff", "--registry", "examples/registry-array-id.json", "examples/valid/handoff.valid.json"],
        expected_exit=2,
        expected_status="ERROR",
        expected_codes=set(),
        lines=lines,
        failures=failures,
    )

    # Registry validation errors - JSONL array shell
    check_case(
        label="registry-jsonl-array",
        args=["--kind", "handoff", "--registry", "examples/registry-jsonl-array.jsonl", "examples/valid/handoff.valid.json"],
        expected_exit=1,
        expected_status="INVALID",
        expected_codes={"DUPLICATE_HANDOFF_ID"},
        lines=lines,
        failures=failures,
    )

    # Auto-detect review_decision
    check_case(
        label="auto-detect-review-decision",
        args=["--kind", "auto", "examples/valid/review-decision.valid.merge.json"],
        expected_exit=0,
        expected_status="OK",
        expected_codes=set(),
        lines=lines,
        failures=failures,
    )

    check_team_structures(lines, failures)
    for path in sorted(TEAMS_DIR.glob("*.team.json")):
        code, payload = run_validator(["--kind", "team", str(path.relative_to(ROOT))])
        ok = code == 0 and payload.get("status") == "OK"
        line = (
            f"{'PASS' if ok else 'FAIL'} team-validator exit={code} expect=0 status={payload.get('status')} "
            f"file={path.relative_to(ROOT)}"
        )
        lines.append(line)
        if not ok:
            failures.append(line)

    for step in lines:
        print(step)
    print(f"SUMMARY checks={len(lines)} failures={len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
