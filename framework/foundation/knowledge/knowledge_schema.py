"""Structure, evidence and promotion-policy checks for knowledge deltas."""
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from foundation_schema import load_json
import relation_contract as relations

DELTA_SCHEMA_ID = "rd-foundation-knowledge-delta/0.1"
STORE_SCHEMA_ID = "rd-foundation-knowledge-store/0.1"
POLICY_SCHEMA_ID = "rd-foundation-promotion-policy/0.1"
POLICY_PATH = Path(__file__).with_name("promotion_policy.json")

LAYERS = ("SOURCE", "FACT", "METHOD", "ADAPTER", "FAILURE")
AUTHORITIES = ("STUDY", "INTERNAL", "STANDARD", "CONTRACT")
EVIDENCE_STATUSES = ("VERIFIED", "CANDIDATE", "HOLD", "CONFLICT", "STALE")
SOURCE_TYPES = (
    "LOCAL_ORIGINAL",
    "OFFICIAL_TEXT",
    "OFFICIAL_CATALOG",
    "VENDOR_MANUAL",
    "PUBLIC_REPO",
    "SECONDARY",
    "TEST_MEASUREMENT",
    "INTERNAL_VERIFIED",
    "SYNTHETIC_TEST",
)
PROPOSED_ACTIONS = ("ADD", "SUPERSEDE")

DELTA_REQUIRED = {
    "schema",
    "delta_id",
    "project_id",
    "iteration_id",
    "source_task",
    "source_run",
    "created_at",
    "usage",
    "items",
}
DELTA_OPTIONAL = {"test_only"}
ITEM_REQUIRED = {
    "id",
    "canonical_key",
    "layer",
    "claim",
    "scope",
    "sources",
    "search_rounds",
    "confidence",
    "confidence_basis",
    "evidence_status",
    "authority",
    "recheck_trigger",
    "last_checked",
    "proposed_action",
}
ITEM_OPTIONAL = {"recheck_after"}
SOURCE_REQUIRED = {
    "source_id",
    "source_type",
    "locator",
    "version",
    "evidence_path",
    "sha256",
    "retrieved_at",
}

DELTA_ID_RE = re.compile(r"^KD-[A-Z0-9][A-Z0-9._-]{2,}$")
ITEM_ID_RE = re.compile(r"^KN-[A-Z0-9][A-Z0-9._-]{1,}$")
PROJECT_RE = re.compile(r"^[A-Z][A-Z0-9]{1,7}$")
ITERATION_RE = re.compile(r"^IT-([A-Z][A-Z0-9]{1,7})-(\d{8})-(\d{2,})$")
TASK_RE = re.compile(r"^([A-Z][A-Z0-9]{1,7})-(E[0-3])-([A-Z]{2,8})-(\d{3})$")
RUN_RE = re.compile(r"^(.+)#R([1-9]\d*)$")
CANONICAL_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z0-9][a-z0-9_-]*)+$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _is_int(value):
    return type(value) is int


def _valid_date(value):
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _valid_datetime(value):
    if not _is_text(value):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _safe_relative_path(value):
    if not _is_text(value) or "\\" in value or "\x00" in value:
        return False
    path = Path(value)
    return not path.is_absolute() and ".." not in path.parts


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _norm_source(source):
    return {key: source[key].strip() for key in sorted(SOURCE_REQUIRED)}


def normalize_item_for_digest(item):
    normalized = {
        "canonical_key": item["canonical_key"].strip(),
        "layer": item["layer"],
        "claim": item["claim"].strip(),
        "scope": item["scope"].strip(),
        "sources": sorted(
            (_norm_source(source) for source in item["sources"]),
            key=lambda source: (
                source["source_id"],
                source["locator"],
                source["sha256"],
                source["evidence_path"],
            ),
        ),
        "search_rounds": item["search_rounds"],
        "confidence": item["confidence"],
        "confidence_basis": item["confidence_basis"].strip(),
        "evidence_status": item["evidence_status"],
        "authority": item["authority"],
        "recheck_trigger": item["recheck_trigger"].strip(),
        "last_checked": item["last_checked"],
        "recheck_after": item.get("recheck_after", ""),
    }
    if "ontology" in item:
        normalized["ontology"] = item["ontology"]
    return normalized


def item_digest(item):
    return sha256_text(canonical_json(normalize_item_for_digest(item)))


def delta_sha256(delta):
    return sha256_text(canonical_json(delta))


def item_is_synthetic(delta, item):
    if isinstance(delta, dict) and delta.get("test_only") is True:
        return True
    if not isinstance(item, dict):
        return False
    sources = item.get("sources")
    if not isinstance(sources, list):
        return False
    return any(
        isinstance(source, dict) and source.get("source_type") == "SYNTHETIC_TEST"
        for source in sources
    )


def validate_structure(delta):
    errors = []
    if not isinstance(delta, dict):
        return ["TOP_NOT_OBJECT"]
    allowed = DELTA_REQUIRED | DELTA_OPTIONAL
    for field in sorted(allowed - set(delta)):
        errors.append(f"MISSING_FIELD: {field}")
    for field in sorted(set(delta) - allowed):
        errors.append(f"UNKNOWN_FIELD: {field}")

    typed = delta.get("schema") == relations.DELTA
    if not typed and delta.get("schema") != DELTA_SCHEMA_ID:
        errors.append(f"BAD_SCHEMA: {delta.get('schema')!r}")
    delta_id = delta.get("delta_id")
    if not isinstance(delta_id, str) or not DELTA_ID_RE.fullmatch(delta_id):
        errors.append("BAD_DELTA_ID")
    project_id = delta.get("project_id")
    if not isinstance(project_id, str) or not PROJECT_RE.fullmatch(project_id):
        errors.append("BAD_PROJECT_ID")
    iteration_id = delta.get("iteration_id")
    iteration_match = ITERATION_RE.fullmatch(iteration_id) if isinstance(iteration_id, str) else None
    if not iteration_match or iteration_match.group(1) != project_id:
        errors.append("BAD_ITERATION_ID")
    source_task = delta.get("source_task")
    task_match = TASK_RE.fullmatch(source_task) if isinstance(source_task, str) else None
    if not task_match or task_match.group(1) != project_id:
        errors.append("BAD_SOURCE_TASK")
    source_run = delta.get("source_run")
    run_match = RUN_RE.fullmatch(source_run) if isinstance(source_run, str) else None
    if not run_match or run_match.group(1) != source_task:
        errors.append("BAD_SOURCE_RUN")
    if not _valid_datetime(delta.get("created_at")):
        errors.append("BAD_CREATED_AT")
    if not _is_text(delta.get("usage")):
        errors.append("BAD_USAGE")
    if "test_only" in delta and not isinstance(delta.get("test_only"), bool):
        errors.append("BAD_TEST_ONLY")

    items = delta.get("items")
    if not isinstance(items, list) or not items:
        errors.append("ITEMS_MUST_BE_NONEMPTY_LIST")
        return errors
    seen_ids = set()
    seen_keys = set()
    synthetic_flags = []
    for index, item in enumerate(items):
        prefix = f"items[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: NOT_OBJECT")
            continue
        allowed_item = ITEM_REQUIRED | ITEM_OPTIONAL
        if typed:
            allowed_item = allowed_item | {"ontology"}
            try:
                relations.validate_term(item.get("canonical_key"), item.get("ontology"), CANONICAL_KEY_RE)
            except ValueError as exc:
                errors.append(f"{prefix}: {exc}")
        for field in sorted(ITEM_REQUIRED - set(item)):
            errors.append(f"{prefix}: MISSING_ITEM_FIELD {field}")
        for field in sorted(set(item) - allowed_item):
            errors.append(f"{prefix}: UNKNOWN_ITEM_FIELD {field}")
        item_id = item.get("id")
        if not isinstance(item_id, str) or not ITEM_ID_RE.fullmatch(item_id):
            errors.append(f"{prefix}: BAD_ITEM_ID")
        elif item_id in seen_ids:
            errors.append(f"{prefix}: DUPLICATE_ITEM_ID {item_id}")
        else:
            seen_ids.add(item_id)
        canonical_key = item.get("canonical_key")
        if not isinstance(canonical_key, str) or not CANONICAL_KEY_RE.fullmatch(canonical_key):
            errors.append(f"{prefix}: BAD_CANONICAL_KEY")
        elif canonical_key in seen_keys:
            errors.append(f"{prefix}: DUPLICATE_CANONICAL_KEY {canonical_key}")
        else:
            seen_keys.add(canonical_key)
        if item.get("layer") not in LAYERS:
            errors.append(f"{prefix}: BAD_LAYER")
        if not _is_text(item.get("claim")):
            errors.append(f"{prefix}: BAD_CLAIM")
        if not _is_text(item.get("scope")):
            errors.append(f"{prefix}: BAD_SCOPE")
        if item.get("authority") not in AUTHORITIES:
            errors.append(f"{prefix}: BAD_AUTHORITY")
        if item.get("evidence_status") not in EVIDENCE_STATUSES:
            errors.append(f"{prefix}: BAD_EVIDENCE_STATUS")
        if item.get("proposed_action") not in PROPOSED_ACTIONS:
            errors.append(f"{prefix}: BAD_PROPOSED_ACTION")
        search_rounds = item.get("search_rounds")
        if not _is_int(search_rounds) or search_rounds < 2:
            errors.append(f"{prefix}: BAD_SEARCH_ROUNDS")
        confidence = item.get("confidence")
        if not _is_int(confidence) or not 0 <= confidence <= 100:
            errors.append(f"{prefix}: BAD_CONFIDENCE")
        if not _is_text(item.get("confidence_basis")):
            errors.append(f"{prefix}: BAD_CONFIDENCE_BASIS")
        if not _is_text(item.get("recheck_trigger")):
            errors.append(f"{prefix}: BAD_RECHECK_TRIGGER")
        last_checked = item.get("last_checked")
        if not _valid_date(last_checked):
            errors.append(f"{prefix}: BAD_LAST_CHECKED")
        if "recheck_after" in item:
            recheck_after = item.get("recheck_after")
            if not _valid_date(recheck_after):
                errors.append(f"{prefix}: BAD_RECHECK_AFTER")
            elif _valid_date(last_checked) and recheck_after < last_checked:
                errors.append(f"{prefix}: RECHECK_BEFORE_LAST_CHECKED")

        sources = item.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{prefix}: SOURCES_MUST_BE_NONEMPTY_LIST")
            synthetic_flags.append(item_is_synthetic(delta, item))
            continue
        for source_index, source in enumerate(sources):
            source_prefix = f"{prefix}.sources[{source_index}]"
            if not isinstance(source, dict):
                errors.append(f"{source_prefix}: NOT_OBJECT")
                continue
            for field in sorted(SOURCE_REQUIRED - set(source)):
                errors.append(f"{source_prefix}: MISSING_SOURCE_FIELD {field}")
            for field in sorted(set(source) - SOURCE_REQUIRED):
                errors.append(f"{source_prefix}: UNKNOWN_SOURCE_FIELD {field}")
            for field in ("source_id", "locator", "version"):
                if not _is_text(source.get(field)):
                    errors.append(f"{source_prefix}: BAD_{field.upper()}")
            if source.get("source_type") not in SOURCE_TYPES:
                errors.append(f"{source_prefix}: BAD_SOURCE_TYPE")
            if not _safe_relative_path(source.get("evidence_path")):
                errors.append(f"{source_prefix}: BAD_EVIDENCE_PATH")
            sha = source.get("sha256")
            if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
                errors.append(f"{source_prefix}: BAD_SHA256")
            if not _valid_date(source.get("retrieved_at")):
                errors.append(f"{source_prefix}: BAD_RETRIEVED_AT")
        synthetic_flags.append(item_is_synthetic(delta, item))
    if any(synthetic_flags) and not all(synthetic_flags):
        errors.append("MIXED_SYNTHETIC_AND_NONSYNTHETIC_ITEMS")
    return errors


def verify_sources(items, root):
    errors = []
    root = Path(root).resolve()
    if not root.is_dir():
        return [f"ROOT_NOT_DIR {root}"]
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        label = item.get("id") or item.get("canonical_key") or f"items[{index}]"
        sources = item.get("sources")
        if not isinstance(sources, list):
            continue
        for source in sources:
            if not isinstance(source, dict):
                continue
            source_id = source.get("source_id", "?")
            rel = source.get("evidence_path")
            expected = source.get("sha256")
            if not isinstance(rel, str) or not _safe_relative_path(rel):
                errors.append(f"EVIDENCE_PATH_UNSAFE {label}/{source_id}")
                continue
            full = (root / rel).resolve()
            try:
                inside = full.is_relative_to(root)
            except AttributeError:
                inside = str(full).startswith(str(root) + "/")
            if not inside:
                errors.append(f"EVIDENCE_PATH_OUTSIDE_ROOT {label}/{source_id}")
                continue
            if not full.is_file():
                errors.append(f"EVIDENCE_MISSING {label}/{source_id} {rel}")
                continue
            try:
                actual = sha256_file(full)
            except OSError as exc:
                errors.append(f"EVIDENCE_UNREADABLE {label}/{source_id} {rel}: {exc.strerror or exc}")
                continue
            if actual != expected:
                errors.append(
                    f"EVIDENCE_SHA256 {label}/{source_id} expected={str(expected)[:12]} actual={actual[:12]}"
                )
    return errors


def check_evidence(delta, root):
    return verify_sources(delta.get("items", []), root)


def validate_policy(policy):
    errors = []
    if not isinstance(policy, dict):
        return ["POLICY_NOT_OBJECT"]
    if policy.get("schema") != POLICY_SCHEMA_ID:
        errors.append("BAD_POLICY_SCHEMA")
    thresholds = policy.get("min_confidence_by_authority")
    if not isinstance(thresholds, dict):
        errors.append("BAD_MIN_CONFIDENCE_MAP")
    else:
        for authority in AUTHORITIES:
            value = thresholds.get(authority)
            if not _is_int(value) or not 0 <= value <= 100:
                errors.append(f"BAD_THRESHOLD_{authority}")
    human_authorities = policy.get("human_approver_authorities")
    if not isinstance(human_authorities, list) or any(item not in AUTHORITIES for item in human_authorities):
        errors.append("BAD_HUMAN_APPROVER_AUTHORITIES")
    if not isinstance(policy.get("require_independent_review"), bool):
        errors.append("BAD_REQUIRE_INDEPENDENT_REVIEW")
    if policy.get("require_evidence_status") not in EVIDENCE_STATUSES:
        errors.append("BAD_REQUIRE_EVIDENCE_STATUS")
    if not _is_int(policy.get("min_search_rounds")) or policy.get("min_search_rounds") < 1:
        errors.append("BAD_MIN_SEARCH_ROUNDS")
    if not isinstance(policy.get("synthetic_requires_flag"), bool):
        errors.append("BAD_SYNTHETIC_REQUIRES_FLAG")
    return errors


def normalize_policy(policy):
    errors = validate_policy(policy)
    if errors:
        raise ValueError("BAD_POLICY " + "; ".join(errors))
    human_set = set(policy["human_approver_authorities"])
    return {
        "schema": policy["schema"],
        "min_confidence_by_authority": {
            authority: policy["min_confidence_by_authority"][authority]
            for authority in AUTHORITIES
        },
        "human_approver_authorities": [
            authority for authority in AUTHORITIES if authority in human_set
        ],
        "require_independent_review": policy["require_independent_review"],
        "require_evidence_status": policy["require_evidence_status"],
        "min_search_rounds": policy["min_search_rounds"],
        "synthetic_requires_flag": policy["synthetic_requires_flag"],
    }


def baseline_policy():
    return normalize_policy(load_json(POLICY_PATH))


def policy_floor_errors(policy, baseline=None):
    baseline = baseline or baseline_policy()
    errors = []
    if not isinstance(policy, dict):
        return ["POLICY_NOT_OBJECT"]
    thresholds = policy.get("min_confidence_by_authority")
    if isinstance(thresholds, dict):
        for authority in AUTHORITIES:
            value = thresholds.get(authority)
            floor = baseline["min_confidence_by_authority"][authority]
            if _is_int(value) and value < floor:
                errors.append(f"CONFIDENCE_THRESHOLD_BELOW_BASELINE {authority} {value}<{floor}")
    if baseline["require_independent_review"] and policy.get("require_independent_review") is not True:
        errors.append("INDEPENDENT_REVIEW_DISABLED")
    human = policy.get("human_approver_authorities")
    if isinstance(human, list):
        missing = [
            authority for authority in baseline["human_approver_authorities"]
            if authority not in human
        ]
        if missing:
            errors.append("HUMAN_APPROVER_AUTHORITIES_MISSING " + ",".join(missing))
    if policy.get("require_evidence_status") != baseline["require_evidence_status"]:
        errors.append("EVIDENCE_STATUS_BELOW_BASELINE")
    rounds = policy.get("min_search_rounds")
    if _is_int(rounds) and rounds < baseline["min_search_rounds"]:
        errors.append(f"MIN_SEARCH_ROUNDS_BELOW_BASELINE {rounds}<{baseline['min_search_rounds']}")
    if baseline["synthetic_requires_flag"] and policy.get("synthetic_requires_flag") is not True:
        errors.append("SYNTHETIC_FLAG_GATE_DISABLED")
    return errors


def require_policy(policy, baseline=None):
    normalized = normalize_policy(policy)
    floor_errors = policy_floor_errors(normalized, baseline)
    if floor_errors:
        raise ValueError("POLICY_BELOW_BASELINE " + "; ".join(floor_errors))
    return normalized


def load_policy(path=None):
    if path is None:
        return baseline_policy()
    policy = normalize_policy(load_json(path))
    floor_errors = policy_floor_errors(policy)
    if floor_errors:
        raise ValueError("POLICY_BELOW_BASELINE " + "; ".join(floor_errors))
    return policy


def combine_strictest_policy(first, second, baseline=None):
    """Merge a pinned proposal policy with the current policy, tighten only.

    The pinned policy only needs a valid structure so historical proposals
    remain readable after the repository baseline is tightened. The current
    policy must satisfy the current baseline; the result is the element-wise
    stricter of the two.
    """
    baseline = baseline or baseline_policy()
    second = require_policy(second, baseline)
    if first is None:
        return second
    first = normalize_policy(first)
    human_set = set(first["human_approver_authorities"]) | set(second["human_approver_authorities"])
    return normalize_policy({
        "schema": POLICY_SCHEMA_ID,
        "min_confidence_by_authority": {
            authority: max(
                first["min_confidence_by_authority"][authority],
                second["min_confidence_by_authority"][authority],
            )
            for authority in AUTHORITIES
        },
        "human_approver_authorities": [
            authority for authority in AUTHORITIES if authority in human_set
        ],
        "require_independent_review": bool(
            first["require_independent_review"] or second["require_independent_review"]
        ),
        "require_evidence_status": baseline["require_evidence_status"],
        "min_search_rounds": max(first["min_search_rounds"], second["min_search_rounds"]),
        "synthetic_requires_flag": bool(
            first["synthetic_requires_flag"] or second["synthetic_requires_flag"]
        ),
    })


def promotion_eligibility(delta, item, policy, allow_synthetic=False, today=None):
    reasons = []
    warnings = []
    if item.get("evidence_status") != policy["require_evidence_status"]:
        reasons.append(f"EVIDENCE_STATUS:{item.get('evidence_status')}")
    minimum = policy["min_confidence_by_authority"][item["authority"]]
    if item["confidence"] < minimum:
        reasons.append(f"CONFIDENCE_BELOW_{item['authority']}_{minimum}:{item['confidence']}")
    if item["search_rounds"] < policy["min_search_rounds"]:
        reasons.append(f"SEARCH_ROUNDS_BELOW_{policy['min_search_rounds']}:{item['search_rounds']}")
    synthetic = item_is_synthetic(delta, item)
    if synthetic:
        if "ontology" in item:
            reasons.append("TYPED_PATCH_REQUIRES_REVIEW")
        if item["authority"] in {"STANDARD", "CONTRACT"}:
            reasons.append("SYNTHETIC_AUTHORITY_FORBIDDEN")
        if policy.get("synthetic_requires_flag", True) and not allow_synthetic:
            reasons.append("SYNTHETIC_REQUIRES_ALLOW_FLAG")
    if item.get("recheck_after"):
        reference = today or datetime.now(timezone.utc).date()
        if date.fromisoformat(item["recheck_after"]) <= reference:
            reasons.append(f"RECHECK_OVERDUE:{item['recheck_after']}")
    sources = item.get("sources")
    if not isinstance(sources, list):
        sources = []
    if any(
        isinstance(source, dict)
        and isinstance(source.get("version"), str)
        and source["version"].strip().upper() == "UNKNOWN"
        for source in sources
    ):
        warnings.append("SOURCE_VERSION_UNKNOWN")
    return reasons, warnings


def validate_delta(delta, root, policy=None, allow_synthetic=False, today=None):
    policy = policy if policy is not None else load_policy()
    policy_errors = validate_policy(policy)
    if policy_errors:
        return [f"POLICY_INVALID: {error}" for error in policy_errors], []
    floor_errors = policy_floor_errors(policy)
    if floor_errors:
        return [f"POLICY_BELOW_BASELINE: {error}" for error in floor_errors], []
    errors = validate_structure(delta)
    if errors:
        return errors, []
    errors.extend(check_evidence(delta, root))
    warnings = []
    if any(item_is_synthetic(delta, item) for item in delta["items"]) and not allow_synthetic:
        warnings.append("SYNTHETIC_EVIDENCE requires --allow-synthetic for promotion")
    for item in delta["items"]:
        reasons, item_warnings = promotion_eligibility(delta, item, policy, allow_synthetic, today)
        for warning in item_warnings:
            warnings.append(f"{item['id']}: {warning}")
        for reason in reasons:
            warnings.append(f"{item['id']}: NOT_PROMOTABLE {reason}")
    return errors, list(dict.fromkeys(warnings))


def summary(delta):
    raw_items = delta.get("items", []) if isinstance(delta, dict) else []
    items = raw_items if isinstance(raw_items, list) else []
    layers = Counter(
        item.get("layer")
        for item in items
        if isinstance(item, dict) and isinstance(item.get("layer"), str)
    )
    statuses = Counter(
        item.get("evidence_status")
        for item in items
        if isinstance(item, dict) and isinstance(item.get("evidence_status"), str)
    )
    return {
        "items": len(items),
        "layers": dict(sorted(layers.items())),
        "evidence_statuses": dict(sorted(statuses.items())),
        "synthetic_items": sum(1 for item in items if isinstance(item, dict) and item_is_synthetic(delta, item)),
    }
