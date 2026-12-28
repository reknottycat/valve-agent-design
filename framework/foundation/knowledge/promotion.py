#!/usr/bin/env python3
"""Append-only knowledge-delta promotion ledger with independent review gates.

This tool never edits a formal product database or grants engineering approval.
It promotes validated, reviewed knowledge items into a versioned store that is
projected from append-only events and can be exported under an explicit data root.
"""
import argparse
import copy
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import knowledge_schema as ks
import knowledge_acceptance as acceptance
import ontology_patch as ontology
import relation_contract as relations

EVENT_TYPES = {"PROPOSAL_CREATED", "PROPOSAL_REVIEWED", "PROMOTION_APPLIED"}
DECISIONS = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "HOLD": "HOLD"}
REVIEW_ROLES = {"INDEPENDENT_REVIEWER", "HUMAN_APPROVER"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    proposal_id TEXT,
    review_id TEXT,
    canonical_key TEXT,
    actor TEXT,
    payload_json TEXT NOT NULL,
    receipt_sha TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_proposal ON events(proposal_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_key ON events(canonical_key, seq);
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'EVENTS_APPEND_ONLY'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'EVENTS_APPEND_ONLY'); END;
"""

EVENT_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_single_proposal
ON events(proposal_id) WHERE event_type = 'PROPOSAL_CREATED';
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_single_apply
ON events(proposal_id) WHERE event_type = 'PROMOTION_APPLIED';
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_unique_review
ON events(review_id) WHERE review_id IS NOT NULL;
"""


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_today():
    return datetime.now(timezone.utc).date()


def connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000")
    conn.executescript(SCHEMA_SQL)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
    if "review_id" not in columns:
        conn.execute("ALTER TABLE events ADD COLUMN review_id TEXT")
    conn.executescript(EVENT_INDEX_SQL)
    return conn


@contextmanager
def write_transaction(conn):
    """Serialize read-decide-append on the write lock so concurrent writers cannot race."""
    if conn.in_transaction:
        yield
        return
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc).lower() or "busy" in str(exc).lower():
            raise ValueError("PROMOTION_DB_BUSY") from exc
        raise
    try:
        yield
    except BaseException:
        conn.rollback()
        raise
    else:
        try:
            conn.commit()
        except sqlite3.OperationalError as exc:
            conn.rollback()
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise ValueError("PROMOTION_DB_BUSY") from exc
            raise
        except BaseException:
            conn.rollback()
            raise


def _append_event(conn, event_type, payload, *, proposal_id=None, review_id=None,
                  canonical_key=None, actor=None, occurred_at=None):
    if event_type not in EVENT_TYPES:
        raise ValueError(f"UNKNOWN_EVENT_TYPE {event_type}")
    body = ks.canonical_json(payload or {})
    try:
        cur = conn.execute(
            """INSERT INTO events
            (occurred_at, event_type, proposal_id, review_id, canonical_key, actor,
             payload_json, receipt_sha)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                occurred_at or now_iso(),
                event_type,
                proposal_id,
                review_id,
                canonical_key,
                actor,
                body,
                ks.sha256_text(body),
            ),
        )
    except sqlite3.IntegrityError as exc:
        message = str(exc)
        if "review_id" in message:
            raise ValueError(f"REVIEW_ID_CONFLICT {review_id}") from exc
        if event_type == "PROMOTION_APPLIED":
            raise ValueError("ALREADY_APPLIED") from exc
        if event_type == "PROPOSAL_CREATED":
            raise ValueError(f"PROPOSAL_ID_CONFLICT {proposal_id}") from exc
        raise
    return cur.lastrowid


def load_events(conn, proposal_id=None):
    sql = "SELECT * FROM events"
    params = []
    if proposal_id:
        sql += " WHERE proposal_id = ?"
        params.append(proposal_id)
    sql += " ORDER BY seq"
    rows = conn.execute(sql, params).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        payload_json = item.pop("payload_json")
        if ks.sha256_text(payload_json) != item["receipt_sha"]:
            raise ValueError(f"EVENT_RECEIPT_MISMATCH seq={item['seq']}")
        try:
            item["payload"] = json.loads(payload_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"EVENT_PAYLOAD_NOT_JSON seq={item['seq']}") from exc
        events.append(item)
    return events


def _apply_commit(state, proposal, commit, applied_at):
    item = copy.deepcopy(commit["item"])
    key = item["canonical_key"]
    version = commit["version"]
    action = commit["action"]
    test_only = bool(commit["test_only"])
    for other in state["items"].values():
        if other["canonical_key"] == key:
            continue
        if bool(other.get("test_only", False)) != test_only:
            raise ValueError("LEDGER_MIXED_TEST_PRODUCTION_STORE")
    versions = state["versions"].setdefault(key, [])
    if action == "ADD":
        if state["items"].get(key) is not None:
            raise ValueError("LEDGER_DUPLICATE_ADD")
    elif action == "SUPERSEDE":
        previous_version = commit.get("previous_version")
        current = state["items"].get(key)
        if (current is None or current["version"] != previous_version
                or current["status"] not in {"ACTIVE", "STALE", "WITHDRAWN"}):
            raise ValueError("LEDGER_INVALID_SUPERSEDE")
        current["status"] = "SUPERSEDED"
        current["superseded_by"] = version
    else:
        raise ValueError("LEDGER_BAD_COMMIT_ACTION")
    review = proposal["review"] or {}
    record = {
        "canonical_key": key,
        "version": version,
        "status": "ACTIVE",
        "layer": item["layer"],
        "claim": item["claim"],
        "scope": item["scope"],
        "sources": copy.deepcopy(item["sources"]),
        "search_rounds": item["search_rounds"],
        "confidence": item["confidence"],
        "confidence_basis": item["confidence_basis"],
        "evidence_status": item["evidence_status"],
        "authority": item["authority"],
        "recheck_trigger": item["recheck_trigger"],
        "last_checked": item["last_checked"],
        "recheck_after": item.get("recheck_after", ""),
        "test_only": test_only,
        "digest": commit["digest"],
        "source_delta_id": proposal["delta_id"],
        "source_delta_sha256": proposal["delta_sha256"],
        "source_task": proposal["source_task"],
        "source_run": proposal["source_run"],
        "proposal_id": proposal["proposal_id"],
        "review_id": review.get("review_id"),
        "reviewer": review.get("reviewer"),
        "reviewer_role": review.get("reviewer_role"),
        "review_basis": review.get("basis"),
        "applied_at": applied_at,
        "supersedes_version": commit.get("previous_version") if action == "SUPERSEDE" else None,
    }
    if "ontology" in item:
        record["ontology"] = copy.deepcopy(item["ontology"])
    versions.append(record)
    state["items"][key] = record


def project_internal(conn):
    events = load_events(conn)
    state = {
        "items": {},
        "edges": {},
        "versions": {},
        "proposals": {},
        "events": events,
        "revision": 0,
    }
    for ev in events:
        event_type = ev["event_type"]
        payload = ev["payload"]
        if event_type == "PROPOSAL_CREATED":
            delta = copy.deepcopy(payload["delta"])
            if payload["delta_sha256"] != ks.delta_sha256(delta):
                raise ValueError(f"LEDGER_DELTA_SHA_MISMATCH {ev['proposal_id']}")
            stored_policy = payload.get("policy")
            policy_sha256 = payload.get("policy_sha256", "")
            if stored_policy is not None:
                policy_errors = ks.validate_policy(stored_policy)
                if policy_errors:
                    raise ValueError(
                        f"LEDGER_POLICY_INVALID {ev['proposal_id']} " + "; ".join(policy_errors)
                    )
                if ks.sha256_text(ks.canonical_json(stored_policy)) != policy_sha256:
                    raise ValueError(f"LEDGER_POLICY_SHA_MISMATCH {ev['proposal_id']}")
            proposal = {
                "proposal_id": ev["proposal_id"],
                "status": payload["status"],
                "proposed_by": payload["proposed_by"],
                "created_at": ev["occurred_at"],
                "delta_id": delta["delta_id"],
                "delta_sha256": payload["delta_sha256"],
                "project_id": delta["project_id"],
                "iteration_id": delta["iteration_id"],
                "source_task": delta["source_task"],
                "source_run": delta["source_run"],
                "test_only": payload["test_only"],
                "allowed_synthetic": payload["allowed_synthetic"],
                "required_review_role": payload["required_review_role"],
                "policy_sha256": policy_sha256,
                "policy": copy.deepcopy(stored_policy),
                "items": copy.deepcopy(payload["items"]),
                "blocked_reasons": list(payload.get("blocked_reasons", [])),
                "warnings": list(payload.get("warnings", [])),
                "delta": delta,
                "reviews": [],
                "review": None,
                "apply": None,
            }
            state["proposals"][ev["proposal_id"]] = proposal
        elif event_type == "PROPOSAL_REVIEWED":
            proposal = state["proposals"].get(ev["proposal_id"])
            if proposal is None:
                raise ValueError(f"LEDGER_REVIEW_UNKNOWN_PROPOSAL {ev['proposal_id']}")
            review = {
                "review_id": payload["review_id"],
                "reviewer": payload["reviewer"],
                "reviewer_role": payload["reviewer_role"],
                "decision": payload["decision"],
                "basis": payload["basis"],
                "review_ref": payload.get("review_ref", ""),
                "reviewed_delta_sha256": payload["reviewed_delta_sha256"],
                "policy_sha256": payload.get("policy_sha256", ""),
                "occurred_at": ev["occurred_at"],
            }
            proposal["reviews"].append(review)
            proposal["review"] = review
            proposal["status"] = payload["new_status"]
        elif event_type == "PROMOTION_APPLIED":
            proposal = state["proposals"].get(ev["proposal_id"])
            if proposal is None:
                raise ValueError(f"LEDGER_APPLY_UNKNOWN_PROPOSAL {ev['proposal_id']}")
            proposal["status"] = "APPLIED"
            proposal["apply"] = {
                "store_revision": payload["store_revision"],
                "review_id": payload["review_id"],
                "reviewer": payload["reviewer"],
                "delta_sha256": payload["delta_sha256"],
                "committed": copy.deepcopy(payload["committed"]),
                "skipped": copy.deepcopy(payload.get("skipped", [])),
                "policy_sha256": payload.get("policy_sha256", ""),
                "occurred_at": ev["occurred_at"],
            }
            state["revision"] = max(state["revision"], payload["store_revision"])
            for commit in payload["committed"]:
                _apply_commit(state, proposal, commit, ev["occurred_at"])
            if "acceptance" in payload:
                receipt = payload["acceptance"]
                proposal["apply"]["acceptance"] = receipt
                patch = receipt["patch"]
                for commit in payload["committed"]:
                    key = commit["canonical_key"]
                    edge = patch["changes"][commit["item"]["id"]]
                    state["edges"][key] = edge
                    if edge["op"] == "WITHDRAW":
                        state["items"][key]["status"] = "WITHDRAWN"
                for key in patch["reopen"]:
                    state["items"][key]["status"] = "STALE"
        else:
            raise ValueError(f"UNKNOWN_EVENT_TYPE {event_type}")
    return state


def _verify_task_ledger(ledger_path, delta):
    path = Path(ledger_path)
    if not path.is_file():
        raise ValueError("TASK_LEDGER_NOT_FOUND")
    conn = None
    try:
        conn = sqlite3.connect(str(path))
        row = conn.execute(
            """SELECT 1 FROM events
            WHERE project_id = ? AND iteration_id = ? AND task_id = ?
              AND run_id = ? AND event_type = 'RUN_STARTED'
            LIMIT 1""",
            (delta["project_id"], delta["iteration_id"], delta["source_task"], delta["source_run"]),
        ).fetchone()
    except sqlite3.Error as exc:
        raise ValueError(f"TASK_LEDGER_ERROR {exc}") from exc
    finally:
        if conn is not None:
            conn.close()
    if row is None:
        raise ValueError("TASK_LEDGER_RUN_NOT_FOUND")


def _as_date(value):
    return date.fromisoformat(value) if value else None


def _plan_item(delta, item, current_items, policy, allow_synthetic, today):
    reasons, warnings = ks.promotion_eligibility(delta, item, policy, allow_synthetic, today)
    digest = ks.item_digest(item)
    existing = current_items.get(item["canonical_key"])
    synthetic = ks.item_is_synthetic(delta, item)
    plan = {
        "id": item["id"],
        "canonical_key": item["canonical_key"],
        "proposed_action": item["proposed_action"],
        "computed_action": None,
        "digest": digest,
        "base_version": existing["version"] if existing else None,
        "base_digest": existing["digest"] if existing else None,
        "reasons": list(reasons),
        "warnings": list(warnings),
    }
    if reasons:
        plan["computed_action"] = "BLOCKED"
        return plan
    if item["proposed_action"] == "ADD":
        if existing is None:
            plan["computed_action"] = "ADD"
        elif existing["digest"] == digest:
            plan["computed_action"] = "NO_CHANGE"
        else:
            plan["computed_action"] = "CONFLICT"
            plan["reasons"].append("CANONICAL_KEY_EXISTS_DIFFERENT_DIGEST")
            if synthetic and not existing.get("test_only", False):
                plan["reasons"].append("SYNTHETIC_CANNOT_SUPERSEDE_PRODUCTION")
    else:
        if existing is None:
            plan["computed_action"] = "BLOCKED"
            plan["reasons"].append("NO_EXISTING_KEY_FOR_SUPERSEDE")
        # Revalidating a stale consumer can change only its versioned dependency.
        elif existing["digest"] == digest and existing["status"] != "STALE":
            plan["computed_action"] = "NO_CHANGE"
        elif synthetic and not existing.get("test_only", False):
            plan["computed_action"] = "BLOCKED"
            plan["reasons"].append("SYNTHETIC_CANNOT_SUPERSEDE_PRODUCTION")
        else:
            plan["computed_action"] = "SUPERSEDE"
    return plan


def _required_review_role(items, policy, current):
    # A withdrawal or lower-authority replacement must not evade the original approval.
    items = items + [current[i["canonical_key"]] for i in items if i["canonical_key"] in current]
    human_authorities = set(policy["human_approver_authorities"])
    if any(item["authority"] in human_authorities for item in items):
        return "HUMAN_APPROVER"
    return "INDEPENDENT_REVIEWER"


def _isolation_reasons(delta, current_items):
    flags = [ks.item_is_synthetic(delta, item) for item in delta["items"]]
    if any(flags) and not all(flags):
        return ["MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS"]
    if not current_items:
        return []
    delta_is_synthetic = any(flags)
    existing = list(current_items.values())
    store_has_production = any(not item.get("test_only", False) for item in existing)
    store_all_test = all(item.get("test_only", False) for item in existing)
    reasons = []
    if delta_is_synthetic and store_has_production:
        reasons.append("SYNTHETIC_MIX_WITH_PRODUCTION_STORE")
    if not delta_is_synthetic and store_all_test:
        reasons.append("TEST_STORE_REQUIRES_SYNTHETIC")
    return reasons


def _proposal_policy(proposal):
    policy = proposal.get("policy")
    if policy is None:
        return None
    problems = ks.validate_policy(policy)
    if problems:
        raise ValueError("PROPOSAL_POLICY_INVALID " + "; ".join(problems))
    if ks.sha256_text(ks.canonical_json(policy)) != proposal["policy_sha256"]:
        raise ValueError("PROPOSAL_POLICY_SHA_MISMATCH " + proposal["proposal_id"])
    return copy.deepcopy(policy)


def _effective_policy(proposal, policy=None):
    pinned = _proposal_policy(proposal)
    current = ks.require_policy(policy) if policy is not None else ks.baseline_policy()
    return ks.combine_strictest_policy(pinned, current)


def _policy_drift_reasons(proposal, policy, today):
    reasons = []
    for item in proposal["delta"]["items"]:
        item_reasons, _ = ks.promotion_eligibility(
            proposal["delta"], item, policy, proposal["allowed_synthetic"], today
        )
        reasons.extend(f"{item['id']}: {reason}" for reason in item_reasons)
    return reasons


def propose_delta(conn, delta, root, proposed_by, *, policy=None, allow_synthetic=False,
                  ledger_path=None, occurred_at=None, today=None):
    if not isinstance(proposed_by, str) or not proposed_by.strip():
        raise ValueError("PROPOSED_BY_REQUIRED")
    policy = ks.require_policy(policy if policy is not None else ks.load_policy())
    today = today or utc_today()
    errors, warnings = ks.validate_delta(delta, root, policy=policy, allow_synthetic=allow_synthetic, today=today)
    if errors:
        raise ValueError("DELTA_INVALID " + "; ".join(errors))
    if ledger_path:
        _verify_task_ledger(ledger_path, delta)
    any_synthetic = bool(delta.get("test_only")) or any(
        ks.item_is_synthetic(delta, item) for item in delta["items"]
    )
    policy_sha256 = ks.sha256_text(ks.canonical_json(policy))
    with write_transaction(conn):
        state = project_internal(conn)
        required_role = _required_review_role(delta["items"], policy, state["items"])
        plans = [
            _plan_item(delta, item, state["items"], policy, allow_synthetic, today)
            for item in delta["items"]
        ]
        blocked_reasons = []
        for plan in plans:
            if plan["computed_action"] in {"BLOCKED", "CONFLICT"}:
                for reason in plan["reasons"]:
                    blocked_reasons.append(f"{plan['id']}: {reason}")
        blocked_reasons.extend(_isolation_reasons(delta, state["items"]))
        if blocked_reasons:
            status = "BLOCKED"
        elif any(plan["computed_action"] in {"ADD", "SUPERSEDE"} for plan in plans):
            status = "PENDING_REVIEW"
        else:
            status = "NO_CHANGE"

        prefix = f"PR-{delta['delta_id']}-R"
        existing_numbers = []
        for proposal_id in state["proposals"]:
            if proposal_id.startswith(prefix):
                suffix = proposal_id[len(prefix):]
                if suffix.isdigit():
                    existing_numbers.append(int(suffix))
        proposal_id = f"{prefix}{max(existing_numbers, default=0) + 1}"
        payload = {
            "proposed_by": proposed_by,
            "delta_sha256": ks.delta_sha256(delta),
            "policy": copy.deepcopy(policy),
            "policy_sha256": policy_sha256,
            "delta": copy.deepcopy(delta),
            "items": plans,
            "status": status,
            "blocked_reasons": blocked_reasons,
            "test_only": any_synthetic,
            "allowed_synthetic": bool(allow_synthetic),
            "required_review_role": required_role,
            "warnings": list(dict.fromkeys(warnings)),
        }
        _append_event(
            conn, "PROPOSAL_CREATED", payload,
            proposal_id=proposal_id, actor=proposed_by, occurred_at=occurred_at,
        )
    return {
        "proposal_id": proposal_id,
        "status": status,
        "required_review_role": required_role,
        "test_only": any_synthetic,
        "policy_sha256": policy_sha256,
        "blocked_reasons": blocked_reasons,
        "items": plans,
        "warnings": payload["warnings"],
    }


def review_proposal(conn, proposal_id, reviewer, decision, basis, *, role="INDEPENDENT_REVIEWER",
                    review_ref="", policy=None, occurred_at=None, today=None):
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("REVIEWER_REQUIRED")
    if not isinstance(basis, str) or not basis.strip():
        raise ValueError("REVIEW_BASIS_REQUIRED")
    decision = decision.upper()
    role = role.upper()
    if decision not in DECISIONS:
        raise ValueError("BAD_REVIEW_DECISION")
    if role not in REVIEW_ROLES:
        raise ValueError("BAD_REVIEWER_ROLE")
    today = today or utc_today()
    with write_transaction(conn):
        state = project_internal(conn)
        proposal = state["proposals"].get(proposal_id)
        if proposal is None:
            raise ValueError("UNKNOWN_PROPOSAL")
        if proposal["status"] not in {"PENDING_REVIEW", "HOLD"}:
            raise ValueError(f"PROPOSAL_NOT_REVIEWABLE {proposal['status']}")
        effective_policy = _effective_policy(proposal, policy)
        if (
            effective_policy.get("require_independent_review")
            and reviewer.strip().casefold() == proposal["proposed_by"].strip().casefold()
        ):
            raise ValueError("SELF_REVIEW_FORBIDDEN")
        required_role = _required_review_role(proposal["delta"]["items"], effective_policy, state["items"])
        if required_role == "HUMAN_APPROVER" and role != "HUMAN_APPROVER":
            raise ValueError("HUMAN_APPROVER_REQUIRED")
        if decision == "APPROVE":
            drift_reasons = _policy_drift_reasons(proposal, effective_policy, today)
            if drift_reasons:
                raise ValueError("POLICY_DRIFT_ELIGIBILITY " + "; ".join(drift_reasons))
        review_number = sum(len(item.get("reviews", [])) for item in state["proposals"].values()) + 1
        review_id = f"REV-{review_number:04d}"
        payload = {
            "review_id": review_id,
            "reviewer": reviewer.strip(),
            "reviewer_role": role,
            "decision": decision,
            "basis": basis.strip(),
            "review_ref": review_ref.strip() if isinstance(review_ref, str) else "",
            "reviewed_delta_sha256": proposal["delta_sha256"],
            "policy_sha256": ks.sha256_text(ks.canonical_json(effective_policy)),
            "previous_status": proposal["status"],
            "new_status": DECISIONS[decision],
        }
        _append_event(
            conn, "PROPOSAL_REVIEWED", payload,
            proposal_id=proposal_id, review_id=review_id, actor=reviewer.strip(),
            occurred_at=occurred_at,
        )
    return {
        "proposal_id": proposal_id,
        "review_id": review_id,
        "decision": decision,
        "status": DECISIONS[decision],
        "reviewer": reviewer.strip(),
        "reviewer_role": role,
    }


def _store_path(conn):
    return conn.execute("PRAGMA database_list").fetchone()["file"]


def review_binding(conn, proposal_id, root):
    with ExitStack() as stack:
        state = project_internal(conn)
        proposal = state["proposals"].get(proposal_id)
        if not proposal or proposal["status"] != "APPROVED" or proposal["test_only"]:
            raise ValueError("APPROVED_PRODUCTION_PROPOSAL_REQUIRED")
        _, packet = acceptance.prepare(stack, root, _store_path(conn), proposal, state, utc_today())
        return {"binding": packet["binding"], "binding_sha": packet["binding_sha"]}


def apply_proposal(conn, proposal_id, root, *, policy=None, occurred_at=None, today=None):
    today = today or utc_today()
    if conn.in_transaction:
        raise ValueError("APPLY_REQUIRES_OWN_TRANSACTION")
    with ExitStack() as stack, write_transaction(conn):
        state = project_internal(conn)
        proposal = state["proposals"].get(proposal_id)
        if proposal is None:
            raise ValueError("UNKNOWN_PROPOSAL")
        if proposal["apply"] is not None:
            raise ValueError("ALREADY_APPLIED")
        if proposal["status"] != "APPROVED":
            raise ValueError(f"PROPOSAL_NOT_APPROVED {proposal['status']}")
        effective_policy = _effective_policy(proposal, policy)
        review = proposal.get("review") or {}
        required_role = _required_review_role(proposal["delta"]["items"], effective_policy, state["items"])
        if required_role == "HUMAN_APPROVER" and review.get("reviewer_role") != "HUMAN_APPROVER":
            raise ValueError("HUMAN_APPROVER_REQUIRED")
        if effective_policy.get("require_independent_review"):
            reviewer_name = (review.get("reviewer") or "").strip().casefold()
            proposer_name = (proposal.get("proposed_by") or "").strip().casefold()
            if not reviewer_name or reviewer_name == proposer_name:
                raise ValueError("INDEPENDENT_REVIEW_REQUIRED")
        if review.get("reviewed_delta_sha256") != proposal["delta_sha256"]:
            raise ValueError("REVIEW_DELTA_SHA_MISMATCH")
        allow_synthetic = proposal["allowed_synthetic"]
        errors, _ = ks.validate_delta(
            proposal["delta"], root, policy=effective_policy, allow_synthetic=allow_synthetic, today=today
        )
        if errors:
            raise ValueError("APPLY_VALIDATION_FAILED " + "; ".join(errors))
        isolation_reasons = _isolation_reasons(proposal["delta"], state["items"])
        if isolation_reasons:
            raise ValueError(isolation_reasons[0])

        plans_by_id = {item["id"]: item for item in proposal["items"]}
        committed = []
        skipped = []
        for item in proposal["delta"]["items"]:
            plan = plans_by_id.get(item["id"])
            if plan is None:
                raise ValueError("PROPOSAL_PLAN_MISSING_ITEM " + item["id"])
            reasons, _ = ks.promotion_eligibility(
                proposal["delta"], item, effective_policy, allow_synthetic, today
            )
            if reasons:
                raise ValueError("PROPOSAL_STALE_ELIGIBILITY " + item["id"] + ":" + ",".join(reasons))
            digest = ks.item_digest(item)
            key = item["canonical_key"]
            existing = state["items"].get(key)
            original_action = plan["computed_action"]
            if original_action == "NO_CHANGE":
                if existing is None or existing["digest"] != digest:
                    raise ValueError("PROPOSAL_STALE " + item["id"])
                skipped.append({"canonical_key": key, "reason": "NO_CHANGE"})
                continue
            if original_action == "ADD":
                if existing is None:
                    action, version, previous_version = "ADD", 1, None
                elif existing["digest"] == digest:
                    skipped.append({"canonical_key": key, "reason": "ALREADY_PRESENT"})
                    continue
                else:
                    raise ValueError("PROPOSAL_STALE " + item["id"])
            elif original_action == "SUPERSEDE":
                if (
                    existing is None
                    or existing["version"] != plan["base_version"]
                    or existing["digest"] != plan["base_digest"]
                ):
                    raise ValueError("PROPOSAL_STALE " + item["id"])
                if existing["digest"] == digest and existing["status"] != "STALE":
                    skipped.append({"canonical_key": key, "reason": "ALREADY_PRESENT"})
                    continue
                action, version, previous_version = "SUPERSEDE", existing["version"] + 1, existing["version"]
            else:
                raise ValueError("PROPOSAL_NOT_APPLICABLE " + item["id"])
            synthetic = ks.item_is_synthetic(proposal["delta"], item)
            if existing is not None and not existing.get("test_only", False) and synthetic:
                raise ValueError("SYNTHETIC_CANNOT_SUPERSEDE_PRODUCTION")
            if existing is not None and existing.get("test_only", False) and not synthetic:
                raise ValueError("TEST_ITEM_CANNOT_BECOME_PRODUCTION")
            committed.append(
                {
                    "canonical_key": key,
                    "action": action,
                    "version": version,
                    "previous_version": previous_version,
                    "digest": digest,
                    "test_only": synthetic,
                    "review_id": proposal["review"]["review_id"],
                    "item": copy.deepcopy(item),
                }
            )
        store_revision = state["revision"] + (1 if committed else 0)
        payload = {
            "review_id": proposal["review"]["review_id"],
            "reviewer": proposal["review"]["reviewer"],
            "delta_sha256": proposal["delta_sha256"],
            "policy_sha256": ks.sha256_text(ks.canonical_json(effective_policy)),
            "store_revision": store_revision,
            "committed": committed,
            "skipped": skipped,
        }
        if not all(ks.item_is_synthetic(proposal["delta"], item) for item in proposal["delta"]["items"]):
            if skipped:
                raise ValueError("PATCH_REQUIRES_CHANGED_ITEMS_ONLY")
            payload["acceptance"] = acceptance.accept(
                stack, root, _store_path(conn), proposal, state, today
            )
        _append_event(
            conn, "PROMOTION_APPLIED", payload,
            proposal_id=proposal_id,
            actor=proposal["review"]["reviewer"],
            occurred_at=occurred_at,
        )
    return {
        "proposal_id": proposal_id,
        "status": "APPLIED",
        "store_revision": store_revision,
        "committed": [
            {
                "canonical_key": item["canonical_key"],
                "action": item["action"],
                "version": item["version"],
                "previous_version": item["previous_version"],
                "digest": item["digest"],
            }
            for item in committed
        ],
        "skipped": skipped,
    }


def current_store(state):
    excluded = ontology.unavailable(state, utc_today())
    typed = any("ontology" in item for item in state["items"].values())
    return {
        "schema": relations.STORE if typed else ks.STORE_SCHEMA_ID,
        "revision": state["revision"],
        "generated_at": now_iso(),
        "items": [copy.deepcopy(state["items"][key]) for key in sorted(state["items"]) if key not in excluded],
    }


def proposal_summary(proposal):
    return {
        "proposal_id": proposal["proposal_id"],
        "status": proposal["status"],
        "proposed_by": proposal["proposed_by"],
        "created_at": proposal["created_at"],
        "delta_id": proposal["delta_id"],
        "delta_sha256": proposal["delta_sha256"],
        "project_id": proposal["project_id"],
        "iteration_id": proposal["iteration_id"],
        "source_task": proposal["source_task"],
        "source_run": proposal["source_run"],
        "test_only": proposal["test_only"],
        "allowed_synthetic": proposal["allowed_synthetic"],
        "required_review_role": proposal["required_review_role"],
        "policy_sha256": proposal["policy_sha256"],
        "items": copy.deepcopy(proposal["items"]),
        "blocked_reasons": list(proposal["blocked_reasons"]),
        "warnings": list(proposal["warnings"]),
        "reviews": copy.deepcopy(proposal["reviews"]),
        "review": copy.deepcopy(proposal["review"]),
        "apply": copy.deepcopy(proposal["apply"]),
    }


def build_report(state, today=None):
    today = today or utc_today()
    excluded = ontology.unavailable(state, today)
    items = [v for k, v in state["items"].items() if k not in excluded]
    proposals = list(state["proposals"].values())
    by_layer = Counter(item["layer"] for item in items)
    by_authority = Counter(item["authority"] for item in items)
    by_evidence = Counter(item["evidence_status"] for item in items)
    confidence_buckets = Counter()
    for item in items:
        value = item["confidence"]
        if value < 60:
            bucket = "0-59"
        elif value < 75:
            bucket = "60-74"
        elif value < 90:
            bucket = "75-89"
        else:
            bucket = "90-100"
        confidence_buckets[bucket] += 1
    proposal_statuses = Counter(proposal["status"] for proposal in proposals)
    recheck_due = []
    for key in sorted(state["items"]):
        item = state["items"][key]
        recheck_after = _as_date(item.get("recheck_after", ""))
        if recheck_after is not None and recheck_after <= today:
            recheck_due.append(
                {"canonical_key": key, "version": item["version"], "recheck_after": item["recheck_after"]}
            )
    conflicts = []
    for proposal in proposals:
        bad = [
            item for item in proposal["items"]
            if item["computed_action"] in {"BLOCKED", "CONFLICT"}
        ]
        if bad:
            conflicts.append(
                {"proposal_id": proposal["proposal_id"], "status": proposal["status"], "items": bad}
            )
    return {
        "generated_at": now_iso(),
        "revision": state["revision"],
        "active_items": len(items),
        "unavailable_keys": sorted(excluded),
        "versions_total": sum(len(versions) for versions in state["versions"].values()),
        "test_only_items": sum(1 for item in items if item.get("test_only")),
        "by_layer": dict(sorted(by_layer.items())),
        "by_authority": dict(sorted(by_authority.items())),
        "by_evidence_status": dict(sorted(by_evidence.items())),
        "by_confidence_bucket": dict(sorted(confidence_buckets.items())),
        "recheck_due": recheck_due,
        "proposal_count": len(proposals),
        "proposal_statuses": dict(sorted(proposal_statuses.items())),
        "blocked_or_conflict_proposals": conflicts,
        "open_proposals": [
            {"proposal_id": proposal["proposal_id"], "status": proposal["status"]}
            for proposal in proposals
            if proposal["status"] in {"PENDING_REVIEW", "HOLD", "APPROVED"}
        ],
    }


def verify_store(state, root, today=None):
    today = today or utc_today()
    items = list(state["items"].values())
    errors = ks.verify_sources(items, root)
    warnings = []
    for key in sorted(state["items"]):
        item = state["items"][key]
        if ks.item_digest(item) != item.get("digest"):
            errors.append(f"STORE_DIGEST_MISMATCH {key}")
        recheck_after = _as_date(item.get("recheck_after", ""))
        if recheck_after is not None and recheck_after <= today:
            warnings.append(f"RECHECK_DUE {key} {item['recheck_after']}")
    return {
        "ok": not errors,
        "checked_items": len(items),
        "checked_sources": sum(len(item.get("sources", [])) for item in items),
        "errors": errors,
        "warnings": warnings,
    }


def _write_output(obj, out_path):
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    if out_path:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text, end="")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    p = sub.add_parser("propose")
    p.add_argument("--delta", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--proposed-by", required=True)
    p.add_argument("--policy")
    p.add_argument("--ledger")
    p.add_argument("--allow-synthetic", action="store_true")
    p = sub.add_parser("review")
    p.add_argument("--proposal", required=True)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--role", default="INDEPENDENT_REVIEWER", choices=sorted(REVIEW_ROLES))
    p.add_argument("--decision", required=True, choices=["APPROVE", "REJECT", "HOLD"])
    p.add_argument("--basis", required=True)
    p.add_argument("--review-ref", default="")
    p.add_argument("--policy")
    p = sub.add_parser("binding")
    p.add_argument("--proposal", required=True)
    p.add_argument("--root", required=True)
    p = sub.add_parser("apply")
    p.add_argument("--proposal", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--policy")
    p = sub.add_parser("status")
    p.add_argument("--proposal", required=True)
    p.add_argument("--out")
    p = sub.add_parser("history")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--key")
    group.add_argument("--proposal")
    p.add_argument("--out")
    p = sub.add_parser("current")
    p.add_argument("--out")
    p = sub.add_parser("export")
    p.add_argument("--out", required=True)
    p = sub.add_parser("report")
    p.add_argument("--out")
    p = sub.add_parser("verify")
    p.add_argument("--root", required=True)
    p.add_argument("--out")
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            connect(args.db).close()
            print("PROMOTION_INIT", args.db)
            return 0
        if not Path(args.db).is_file():
            raise ValueError("DB_NOT_FOUND: run init first")
        conn = connect(args.db)
        try:
            if args.command == "propose":
                delta = ks.load_json(args.delta)
                policy = ks.load_policy(args.policy)
                result = propose_delta(
                    conn, delta, args.root, args.proposed_by,
                    policy=policy, allow_synthetic=args.allow_synthetic,
                    ledger_path=args.ledger,
                )
                _write_output(result, None)
                return 1 if result["status"] == "BLOCKED" else 0
            if args.command == "review":
                policy = ks.load_policy(args.policy)
                result = review_proposal(
                    conn, args.proposal, args.reviewer, args.decision, args.basis,
                    role=args.role, review_ref=args.review_ref, policy=policy,
                )
                _write_output(result, None)
                return 0
            if args.command == "binding":
                _write_output(review_binding(conn, args.proposal, args.root), None)
                return 0
            if args.command == "apply":
                policy = ks.load_policy(args.policy)
                result = apply_proposal(conn, args.proposal, args.root, policy=policy)
                _write_output(result, None)
                return 0
            if args.command == "status":
                state = project_internal(conn)
                proposal = state["proposals"].get(args.proposal)
                if proposal is None:
                    raise ValueError("UNKNOWN_PROPOSAL")
                _write_output(proposal_summary(proposal), args.out)
                return 0
            if args.command == "history":
                state = project_internal(conn)
                if args.key:
                    result = {
                        "canonical_key": args.key,
                        "found": args.key in state["versions"],
                        "versions": copy.deepcopy(state["versions"].get(args.key, [])),
                    }
                    _write_output(result, args.out)
                    return 0
                if args.proposal not in state["proposals"]:
                    raise ValueError("UNKNOWN_PROPOSAL")
                events = load_events(conn, proposal_id=args.proposal)
                _write_output({"proposal_id": args.proposal, "events": events}, args.out)
                return 0
            if args.command in {"current", "export"}:
                state = project_internal(conn)
                _write_output(current_store(state), args.out)
                return 0
            if args.command == "report":
                state = project_internal(conn)
                _write_output(build_report(state), args.out)
                return 0
            if args.command == "verify":
                state = project_internal(conn)
                result = verify_store(state, args.root)
                _write_output(result, args.out)
                return 0 if result["ok"] else 1
            raise ValueError("UNKNOWN_COMMAND")
        finally:
            conn.close()
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"PROMOTION_ERROR {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
