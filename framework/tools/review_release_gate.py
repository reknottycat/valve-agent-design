"""Offline drawing-review readiness gate and external-signoff placeholder.

This module evaluates whether a frozen drawing package has completed the
required two review rounds and is ready for an external human sign-off. It has
no approve, sign, or release path: its highest automated result is
READY_FOR_HUMAN_SIGNOFF and release_authorized is always false.
"""
import argparse
import copy
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
from collections import Counter, OrderedDict
from pathlib import Path


ROUNDS_REQUIRED = 2
AUTO_STATES = ("DRAFT", "REVIEW_ROUND_1", "REVIEW_ROUND_2", "READY_FOR_HUMAN_SIGNOFF")
HIGHEST_AUTO_STATE = "READY_FOR_HUMAN_SIGNOFF"
EXTERNAL_ONLY_STATES = ("HUMAN_SIGNOFF", "RELEASED")
FORBIDDEN_AUTOMATED_TARGETS = frozenset(("APPROVED", *EXTERNAL_ONLY_STATES))
MANIFEST_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
PLACEHOLDERS = frozenset(("", "-", "?", "tbd", "unknown", "none", "null",
                          "待定", "待核", "未知", "未核"))
UNRESOLVED_COLLECTIONS = (
    ("hold", "UNRESOLVED_HOLD"),
    ("conflicts", "UNRESOLVED_CONFLICT"),
    ("unknowns", "UNRESOLVED_UNKNOWN"),
    ("stale", "UNRESOLVED_STALE"),
    ("old_drawing_references", "OLD_DRAWING_REFERENCE"),
    ("open_issues", "OPEN_ISSUES"),
    ("blocked", "OBJECTS_BLOCKED"),
    ("no_transfer", "NO_TRANSFER"),
)
CLAIM_KEYS = ("state", "status", "review_state", "gate_status", "requested_state",
              "target_state", "requested_transition", "transition")


def _norm(value):
    return unicodedata.normalize("NFKC", str(value)).strip().casefold()


def _text(value):
    return "" if value is None else str(value).strip()


def _is_placeholder(value):
    return _text(value) == "" or _norm(value) in PLACEHOLDERS


def _is_zero(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value == 0
    return isinstance(value, str) and value.strip() == "0"


def _display_path(path, root):
    path = Path(path).resolve()
    if root is not None:
        try:
            return path.relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return path.as_posix()


def find_project_root(start=None):
    """Locate the workspace containing the R05Q export without using cwd order."""
    cursor = Path(start or __file__).resolve()
    if cursor.is_file() or cursor.suffix:
        cursor = cursor.parent
    for candidate in (cursor, *cursor.parents):
        if (candidate / "outputs/r05q-config-20261223/当前/configuration-graph.json").is_file():
            return candidate
    return None


def default_r05q_paths(root=None):
    """Default real-data paths for the R05Q gate evaluation."""
    root = Path(root).resolve() if root is not None else find_project_root()
    if root is None:
        raise ValueError("PROJECT_ROOT_NOT_FOUND: pass explicit input paths")
    return {
        "root": root,
        "graph": root / "outputs/r05q-config-20261223/当前/configuration-graph.json",
        "status": root / "outputs/r05q-config-20261223/同版核对/status.tsv",
        "issues": root / "outputs/r05q-config-20261223/同版核对/issues.tsv",
        "blocked": root / "outputs/r05q-config-20261223/同版核对/blocked.tsv",
        "hold_ledger": root / "outputs/rd-r05-er-b01-20261222/05_27项关闭台账/27项父项总表.tsv",
    }


def _read_input(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"INPUT_NOT_FOUND {path}")
    data = path.read_bytes()
    return data, hashlib.sha256(data).hexdigest()


def _parse_tsv(data, path, required=()):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"INVALID_UTF8 {path}: {exc}") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t", strict=True)
    fields = tuple(reader.fieldnames or ())
    missing = [field for field in required if field not in fields]
    if missing:
        raise ValueError(f"MISSING_COLUMNS {path}: {','.join(missing)}")
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"INVALID_TSV_ROW {path}:{reader.line_num}")
        rows.append(row)
    return fields, rows


def _parse_json(data, path):
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"INVALID_JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON_OBJECT_REQUIRED {path}")
    return value


def _reject_external_claims(state):
    if not isinstance(state, dict):
        raise ValueError("STATE_OBJECT_REQUIRED")
    for key in CLAIM_KEYS:
        value = state.get(key)
        if isinstance(value, str) and value.strip().upper() in FORBIDDEN_AUTOMATED_TARGETS:
            raise ValueError(
                f"EXTERNAL_HUMAN_ACTION_REQUIRED {key}={value.strip().upper()}: "
                "automated review gate cannot sign off, approve, or release"
            )
    request = state.get("request")
    if isinstance(request, dict):
        for key in CLAIM_KEYS:
            value = request.get(key)
            if isinstance(value, str) and value.strip().upper() in FORBIDDEN_AUTOMATED_TARGETS:
                raise ValueError(
                    f"EXTERNAL_HUMAN_ACTION_REQUIRED request.{key}={value.strip().upper()}: "
                    "automated review gate cannot sign off, approve, or release"
                )
    human = state.get("human_signoff")
    if human is not None:
        if isinstance(human, str) and human.strip().upper() in FORBIDDEN_AUTOMATED_TARGETS:
            raise ValueError("HUMAN_SIGNOFF_EXTERNAL_ONLY: automated input cannot encode human sign-off")
        if isinstance(human, dict):
            if any(human.get(flag) is True for flag in ("signed", "approved", "released")):
                raise ValueError("HUMAN_SIGNOFF_EXTERNAL_ONLY: automated input cannot encode human sign-off")
            for key in ("state", "status"):
                value = human.get(key)
                if isinstance(value, str) and value.strip().upper() in FORBIDDEN_AUTOMATED_TARGETS:
                    raise ValueError(
                        f"HUMAN_SIGNOFF_EXTERNAL_ONLY: automated input cannot encode {value.strip().upper()}"
                    )


def _items(value):
    if value is None or value is False:
        return []
    if value is True:
        return [{"id": "UNSPECIFIED", "detail": "boolean true"}]
    if isinstance(value, int):
        return [{"id": f"COUNT_{value}", "count": value}] if value > 0 else []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        if not value:
            return []
        if any(key in value for key in ("id", "object", "issue", "code", "subject", "count")):
            return [value]
        return [{"id": str(key), "detail": str(item)} for key, item in value.items()]
    if isinstance(value, (list, tuple, set)):
        result = []
        for item in value:
            if item is None or item is False:
                continue
            if isinstance(item, str) and not item.strip():
                continue
            if isinstance(item, dict) and not item:
                continue
            result.append(item)
        return result
    return [value]


def _item_id(item):
    if isinstance(item, dict):
        for key in ("id", "object", "issue", "code", "subject"):
            value = item.get(key)
            if value not in (None, ""):
                return str(value)
        if "count" in item:
            return f"COUNT_{item['count']}"
        return json.dumps(item, ensure_ascii=False, sort_keys=True)
    return str(item)


def _unique(values):
    return list(OrderedDict.fromkeys(str(value) for value in values))


def _short_list(values, limit=30):
    values = _unique(values)
    if len(values) > limit:
        return ", ".join(values[:limit]) + f" ... (+{len(values) - limit})"
    return ", ".join(values) if values else "-"


def _group_counts(items, key, default=None):
    counts = Counter()
    for item in items:
        if isinstance(item, dict) and item.get(key) not in (None, ""):
            value = str(item[key])
        elif default is not None:
            value = default
        else:
            continue
        counts[value] += 1
    return dict(sorted(counts.items()))


def _reason(reasons, code, subject, detail, count=1):
    reasons.append({
        "code": code,
        "subject": str(subject),
        "count": int(count),
        "detail": detail,
    })


def _freeze_check(state, reasons):
    revision = _text(state.get("revision"))
    subject = revision or "UNSPECIFIED"
    freeze = state.get("freeze")
    if not isinstance(freeze, dict):
        _reason(reasons, "UNFROZEN", subject,
                "缺少 freeze 对象；必须提供 frozen=true、冻结版本与 64 位 manifest_sha256")
        return False, "", revision
    flag = freeze.get("frozen") is True
    manifest = _text(freeze.get("manifest_sha256") or freeze.get("manifest"))
    manifest_valid = bool(MANIFEST_SHA256.fullmatch(manifest))
    freeze_revision = _text(freeze.get("revision"))
    revision_mismatch = bool(
        revision and freeze_revision and _norm(revision) != _norm(freeze_revision)
    )
    if revision_mismatch:
        _reason(reasons, "REVISION_MISMATCH", subject,
                f"冻结版本 {freeze_revision} 与当前评估版本 {revision} 不一致", 1)
    if not flag:
        _reason(reasons, "UNFROZEN", subject,
                "freeze.frozen=false；图纸/模型尚未冻结，不能进入审图完成判定", 1)
    elif not manifest_valid:
        _reason(reasons, "UNFROZEN", subject,
                "freeze.frozen=true 但 manifest_sha256 缺失或不是 64 位十六进制摘要", 1)
    valid = flag and manifest_valid and not revision_mismatch
    return valid, manifest.lower() if manifest_valid else "", revision


def _round_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    key = _norm(value).replace("-", "_").replace(" ", "_")
    aliases = {
        "first": 1, "first_round": 1, "round_one": 1,
        "second": 2, "second_round": 2, "round_two": 2,
    }
    if key in aliases:
        return aliases[key]
    match = re.fullmatch(r"(?:round_?|r)?0*([0-9]+)", key)
    return int(match.group(1)) if match else None


def _rounds_check(state, freeze_manifest, reasons):
    raw = state.get("rounds")
    entries = []
    if raw is None:
        pass
    elif isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(value, dict):
                entry = dict(value)
                entry.setdefault("round", key)
            else:
                entry = {"round": key, "status": value}
            entries.append(entry)
    elif isinstance(raw, (list, tuple)):
        entries = list(raw)
    else:
        _reason(reasons, "ROUND_SEQUENCE_INVALID", "rounds",
                "rounds 必须为数组或以轮次为键的对象", 1)

    seen = {}
    completed = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            _reason(reasons, "ROUND_SEQUENCE_INVALID", "rounds",
                    f"rounds[{index}] 不是对象", 1)
            continue
        number = _round_number(entry.get("round", entry.get("round_id", entry.get("id"))))
        if number not in (1, 2):
            _reason(reasons, "ROUND_SEQUENCE_INVALID", "rounds",
                    f"rounds[{index}] 轮次无效：{entry.get('round', entry.get('id'))!r}", 1)
            continue
        if number in seen:
            _reason(reasons, "ROUND_SEQUENCE_INVALID", "rounds",
                    f"round {number} 重复登记", 1)
            continue
        seen[number] = entry
        if _text(entry.get("status")).upper() in {"COMPLETE", "COMPLETED"}:
            completed[number] = entry

    if 2 in completed and 1 not in completed:
        _reason(reasons, "ROUND_SEQUENCE_INVALID", "rounds",
                "跳轮：round 2 标记完成，但 round 1 未完成", 1)
    missing = [number for number in (1, 2) if number not in completed]
    if missing:
        _reason(reasons, "ROUNDS_INCOMPLETE", "rounds",
                f"{ROUNDS_REQUIRED - len(missing)}/{ROUNDS_REQUIRED} 轮完成；缺少 "
                + ", ".join(f"round {number}" for number in missing),
                len(missing))

    for number in sorted(completed):
        entry = completed[number]
        if not _is_zero(entry.get("unresolved")):
            _reason(reasons, f"ROUND_{number}_UNRESOLVED", f"round_{number}",
                    f"round {number} unresolved={entry.get('unresolved')!r}；必须为 0", 1)
        manifest = _text(entry.get("manifest_sha256") or entry.get("manifest"))
        if not MANIFEST_SHA256.fullmatch(manifest):
            _reason(reasons, f"ROUND_{number}_MANIFEST_MISSING", f"round_{number}",
                    f"round {number} 缺少与冻结清单绑定的 64 位 manifest_sha256", 1)
        elif freeze_manifest and manifest.lower() != freeze_manifest:
            _reason(reasons, f"ROUND_{number}_MANIFEST_MISMATCH", f"round_{number}",
                    f"round {number} manifest 与冻结清单不一致", 1)
    return completed


def _people_index(people):
    if not isinstance(people, dict):
        return []
    result = []
    for key, value in people.items():
        aliases = {_norm(key)} if not _is_placeholder(key) else set()
        if isinstance(value, dict):
            for field in ("id", "name", "public_key"):
                field_value = value.get(field)
                if not _is_placeholder(field_value):
                    aliases.add(_norm(field_value))
        elif not _is_placeholder(value):
            aliases.add(_norm(value))
        aliases.discard("")
        if aliases:
            result.append(aliases)
    return result


def _actor_aliases(value, people_index):
    raw = []
    if isinstance(value, dict):
        raw = [value.get(key) for key in ("id", "name", "public_key", "reviewer")]
    else:
        raw = [value]
    aliases = {_norm(item) for item in raw if not _is_placeholder(item)}
    aliases.discard("")
    result = set(aliases)
    for entry in people_index:
        if aliases & entry:
            result |= entry
    return result


def _actor_label(value):
    if isinstance(value, dict):
        for key in ("id", "name", "reviewer"):
            if not _is_placeholder(value.get(key)):
                return _text(value.get(key))
    return _text(value)


def _actor_values(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if item is not None and not _is_placeholder(item)]
    if isinstance(value, dict):
        return [value] if not _is_placeholder(_actor_label(value)) else []
    return [value] if not _is_placeholder(value) else []


def _reviewer_info(value):
    if value is None:
        return None, None
    if isinstance(value, dict):
        identifier = value.get("id", value.get("reviewer", value.get("name")))
        independent = value.get("independent") if "independent" in value else None
        return identifier, independent
    return value, None


def _reviewer_map(value):
    records = {}
    if value is None:
        return records
    if isinstance(value, dict):
        for key, raw in value.items():
            number = _round_number(key)
            if number not in (1, 2):
                continue
            records[number] = _reviewer_info(raw)
    elif isinstance(value, (list, tuple)):
        for entry in value:
            if not isinstance(entry, dict):
                continue
            number = _round_number(entry.get("round", entry.get("round_id")))
            if number in (1, 2):
                records[number] = _reviewer_info(entry)
    return records


def _reviewers_check(state, completed, reasons):
    people_index = _people_index(state.get("people"))
    reviewer_map = _reviewer_map(state.get("reviewers"))
    resolved = {}
    for number in (1, 2):
        entry = completed.get(number)
        if entry is None:
            continue
        round_id, round_independent = _reviewer_info(entry.get("reviewer"))
        if round_independent is None and entry.get("independent") is not None:
            round_independent = entry.get("independent")
        top_id, top_independent = reviewer_map.get(number, (None, None))
        if top_id is not None and round_id is not None:
            if not (_actor_aliases(top_id, people_index) & _actor_aliases(round_id, people_index)):
                _reason(reasons, "REVIEWER_CONFLICT", f"round_{number}",
                        f"reviewers.round_{number} 与 round {number} reviewer 指向不同身份", 1)
        reviewer_id = top_id if top_id is not None else round_id
        flags = [flag for flag in (top_independent, round_independent) if flag is not None]
        if any(flag is False for flag in flags):
            independent = False
        elif flags and all(flag is True for flag in flags):
            independent = True
        else:
            independent = None
        resolved[number] = {
            "id": reviewer_id,
            "independent": independent,
            "aliases": _actor_aliases(reviewer_id, people_index),
        }

    for number in (1, 2):
        if number not in completed:
            continue
        reviewer_id = resolved.get(number, {}).get("id")
        if _is_placeholder(reviewer_id):
            _reason(reasons, f"ROUND_{number}_REVIEWER_MISSING", f"round_{number}",
                    f"round {number} 已完成但缺少实际 reviewer", 1)

    if 2 not in completed:
        return resolved, False

    second = resolved.get(2, {})
    second_id = second.get("id")
    second_aliases = second.get("aliases", set())
    independent_ok = False
    if not _is_placeholder(second_id):
        author_raw = state.get("drawing_author")
        if author_raw in (None, "", [], {}):
            author_raw = state.get("authors", state.get("author"))
        authors = _actor_values(author_raw)
        if not authors:
            _reason(reasons, "SECOND_ROUND_INDEPENDENCE_UNVERIFIED", "round_2",
                    "缺少 drawing_author，无法核对第二轮审查者是否与出图人同人", 1)
        for author in authors:
            if _actor_aliases(author, people_index) & second_aliases:
                _reason(reasons, "SECOND_ROUND_NOT_INDEPENDENT", "round_2",
                        f"第二轮审查者 {second_id} 与出图人 {_actor_label(author)} 为同一身份", 1)

        rectifier_raw = state.get("rectifiers")
        if rectifier_raw is None:
            rectifier_raw = state.get("rectifier")
        for rectifier in _actor_values(rectifier_raw):
            if _actor_aliases(rectifier, people_index) & second_aliases:
                _reason(reasons, "SECOND_ROUND_NOT_INDEPENDENT", "round_2",
                        f"第二轮审查者 {second_id} 与整改人 {_actor_label(rectifier)} 为同一身份", 1)

        first = resolved.get(1, {})
        if first.get("aliases") and first.get("aliases", set()) & second_aliases:
            _reason(reasons, "SECOND_ROUND_NOT_INDEPENDENT", "round_2",
                    f"第二轮审查者 {second_id} 与首轮审查者 {first.get('id')} 为同一身份", 1)

        if second.get("independent") is False:
            _reason(reasons, "SECOND_ROUND_NOT_INDEPENDENT", "round_2",
                    "reviewers.round_2.independent=false", 1)
        elif second.get("independent") is not True:
            _reason(reasons, "SECOND_ROUND_INDEPENDENCE_UNVERIFIED", "round_2",
                    "第二轮审查者未显式确认 independent=true（reviewers.round_2.independent）", 1)

        independent_ok = (
            second.get("independent") is True
            and bool(authors)
            and not any(reason["code"] in {
                "SECOND_ROUND_NOT_INDEPENDENT",
                "SECOND_ROUND_INDEPENDENCE_UNVERIFIED",
                "ROUND_2_REVIEWER_MISSING",
            } for reason in reasons)
        )
    return resolved, independent_ok


def _parse_reference_detail(detail):
    match = re.fullmatch(
        r"(?P<part>[A-Za-z0-9_.-]+)\s+(?P<ref>[A-Za-z]+[0-9]+)\s+expected\s+(?P<expected>[A-Za-z]+[0-9]+)",
        detail.strip(),
    )
    if match:
        return f"{match.group('part')}_{match.group('ref')}", f"{match.group('part')}_{match.group('expected')}"
    return detail, ""


def _collection_detail(name, items):
    if name == "hold":
        scopes = OrderedDict()
        for item in items:
            if isinstance(item, dict):
                scope = _text(item.get("scope")) or "unspecified"
            else:
                scope = "unspecified"
            scopes.setdefault(scope, []).append(item)
        parts = []
        for scope, group in scopes.items():
            label = {
                "legacy_release_parent": "原放行父项",
                "configuration_node": "配置图节点",
            }.get(scope, scope)
            suffix = ""
            if scope == "legacy_release_parent":
                suffix = "（HOLD/NO_TRANSFER）"
            parts.append(f"{label} {len(group)} 项{suffix}：{_short_list(_item_id(item) for item in group)}")
        return f"未清 HOLD 记录 {len(items)} 条：" + "；".join(parts)
    if name == "conflicts":
        codes = _group_counts(items, "code")
        label = "、".join(f"{code}={count}" for code, count in codes.items())
        prefix = f"（{label}）" if label else ""
        return f"未清 CONFLICT {len(items)} 条{prefix}：{_short_list(_item_id(item) for item in items)}"
    if name == "unknowns":
        codes = _group_counts(items, "code")
        label = "、".join(f"{code}={count}" for code, count in codes.items())
        if label:
            return f"未清 UNKNOWN/UNRESOLVED 诊断 {len(items)} 条：{label}"
        ids = _short_list(_item_id(item) for item in items)
        return f"未清 UNKNOWN/UNRESOLVED {len(items)} 条：{ids}"
    if name == "stale":
        return f"未清 STALE {len(items)} 个对象：{_short_list(_item_id(item) for item in items)}"
    if name == "old_drawing_references":
        refs = []
        for item in items:
            if isinstance(item, dict):
                obj = item.get("object", item.get("id", "UNSPECIFIED"))
                reference = _text(item.get("reference"))
                expected = _text(item.get("expected"))
                if reference or expected:
                    refs.append(f"{obj}（{reference or '?'} → {expected or '?'}）")
                else:
                    refs.append(f"{obj}（{_text(item.get('detail')) or 'unresolved reference'}）")
            else:
                refs.append(str(item))
        return f"旧图号引用 {len(items)} 处：" + "；".join(refs)
    if name == "open_issues":
        codes = _group_counts(items, "code")
        label = "、".join(f"{code}={count}" for code, count in codes.items())
        prefix = f"（{label}）" if label else ""
        return f"未清 open issues {len(items)} 条{prefix}：{_short_list(_item_id(item) for item in items)}"
    if name == "blocked":
        return f"{len(items)} 个配置对象有效状态为 BLOCKED（派生阻断，不等于独立缺陷数）"
    if name == "no_transfer":
        return f"{len(items)} 个配置对象仍标记为 NO_TRANSFER"
    return f"未清 {name} {len(items)} 条：{_short_list(_item_id(item) for item in items)}"


def evaluate_gate(state):
    """Return the gate result without ever emitting an approval or release state."""
    _reject_external_claims(state)
    reasons = []
    state_revision = _text(state.get("revision")) or "UNSPECIFIED"

    freeze_valid, freeze_manifest, freeze_revision = _freeze_check(state, reasons)
    revision = freeze_revision or state_revision
    completed = _rounds_check(state, freeze_manifest, reasons)
    resolved_reviewers, second_ok = _reviewers_check(state, completed, reasons)

    for field, code in UNRESOLVED_COLLECTIONS:
        items = _items(state.get(field))
        if items:
            _reason(reasons, code, field, _collection_detail(field, items), len(items))

    rounds_completed = sum(number in completed for number in (1, 2))
    if not freeze_valid:
        review_state = "DRAFT"
    elif 1 not in completed:
        review_state = "REVIEW_ROUND_1"
    elif 2 not in completed:
        review_state = "REVIEW_ROUND_2"
    else:
        review_state = HIGHEST_AUTO_STATE if not reasons else "REVIEW_ROUND_2"

    blocked = bool(reasons)
    status = "BLOCKED" if blocked else HIGHEST_AUTO_STATE
    if not freeze_valid:
        next_action = "RECTIFY_AND_FREEZE"
    elif 1 not in completed:
        next_action = "COMPLETE_ROUND_1"
    elif 2 not in completed:
        next_action = "COMPLETE_INDEPENDENT_ROUND_2"
    elif blocked:
        next_action = "RECTIFY_AND_REFREEZE_OR_REVIEW"
    else:
        next_action = "SUBMIT_FOR_EXTERNAL_HUMAN_SIGNOFF"

    hold_items = _items(state.get("hold"))
    conflict_items = _items(state.get("conflicts"))
    unknown_items = _items(state.get("unknowns"))
    stale_items = _items(state.get("stale"))
    old_ref_items = _items(state.get("old_drawing_references"))
    open_issue_items = _items(state.get("open_issues"))
    blocked_items = _items(state.get("blocked"))
    no_transfer_items = _items(state.get("no_transfer"))
    hold_by_scope = _group_counts(hold_items, "scope", default="unspecified")
    summary = {
        "rounds_required": ROUNDS_REQUIRED,
        "rounds_completed": rounds_completed,
        "missing_rounds": [number for number in (1, 2) if number not in completed],
        "freeze_valid": freeze_valid,
        "review_state": review_state,
        "second_round_reviewer": resolved_reviewers.get(2, {}).get("id"),
        "second_round_independent": second_ok,
        "open_issue_count": len(open_issue_items),
        "hold_count": len(hold_items),
        "parent_hold_count": hold_by_scope.get("legacy_release_parent", 0),
        "configuration_hold_count": hold_by_scope.get("configuration_node", 0),
        "hold_by_scope": hold_by_scope,
        "conflict_count": len(conflict_items),
        "unknown_count": len(unknown_items),
        "unknown_by_code": _group_counts(unknown_items, "code"),
        "stale_count": len(stale_items),
        "old_drawing_reference_count": len(old_ref_items),
        "blocked_object_count": len(blocked_items),
        "no_transfer_count": len(no_transfer_items),
    }
    result = {
        "revision": revision,
        "status": status,
        "blocked": blocked,
        "review_state": review_state,
        "max_automated_state": HIGHEST_AUTO_STATE,
        "human_signoff": {
            "required": True,
            "state": "PENDING_EXTERNAL",
            "automated": False,
        },
        "release_authorized": False,
        "transfer": "NO_TRANSFER",
        "next_action": next_action,
        "reasons": reasons,
        "summary": summary,
    }
    if "provenance" in state:
        result["provenance"] = copy.deepcopy(state["provenance"])
    return result


def request_transition(state, target_state):
    """Reject external human actions and blocked state advances with an error."""
    token = _text(target_state).upper()
    if token in FORBIDDEN_AUTOMATED_TARGETS:
        raise ValueError(
            f"EXTERNAL_HUMAN_ACTION_REQUIRED {token}: "
            "human sign-off, approval, and release are external-only records"
        )
    if token not in AUTO_STATES:
        raise ValueError(f"UNKNOWN_REVIEW_STATE {target_state!r}")
    result = evaluate_gate(state)
    if result["blocked"]:
        codes = ",".join(OrderedDict.fromkeys(reason["code"] for reason in result["reasons"]))
        raise ValueError(f"REVIEW_GATE_BLOCKED {codes}")
    if token != result["review_state"]:
        raise ValueError(f"STATE_NOT_REACHED requested={token} actual={result['review_state']}")
    return result


def state_from_r05q(graph_path, status_path, issues_path, blocked_path=None, *,
                    hold_ledger_path=None, project_root=None):
    """Export the initial review state from real R05Q configuration/check files."""
    graph_path = Path(graph_path).resolve()
    status_path = Path(status_path).resolve()
    issues_path = Path(issues_path).resolve()
    blocked_path = Path(blocked_path).resolve() if blocked_path is not None else None
    hold_ledger_path = Path(hold_ledger_path).resolve() if hold_ledger_path is not None else None
    root = Path(project_root).resolve() if project_root is not None else find_project_root(graph_path)

    graph_bytes, graph_sha = _read_input(graph_path)
    graph = _parse_json(graph_bytes, graph_path)
    nodes = graph.get("nodes")
    revision = _text(graph.get("revision"))
    if not isinstance(nodes, list) or not nodes:
        raise ValueError(f"INVALID_CONFIGURATION_GRAPH_NODES {graph_path}")
    if _is_placeholder(revision):
        raise ValueError(f"UNKNOWN_CONFIGURATION_REVISION {graph_path}")

    graph_ids = set()
    graph_status_counts = Counter()
    hold_kind_counts = Counter()
    hold_records = []
    graph_stale = []
    graph_unknowns = []
    graph_conflicts = []
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError(f"INVALID_CONFIGURATION_NODE {graph_path}")
        node_id = _text(node.get("id"))
        if not node_id or node_id in graph_ids:
            raise ValueError(f"INVALID_OR_DUPLICATE_NODE_ID {node_id!r}")
        graph_ids.add(node_id)
        status = _text(node.get("status")).upper()
        graph_status_counts[status or "UNKNOWN"] += 1
        if status in {"CONFIRMED", "DERIVED"}:
            continue
        if status == "STALE":
            graph_stale.append(node_id)
        elif status == "UNKNOWN":
            graph_unknowns.append({
                "id": node_id,
                "code": "GRAPH_STATUS_UNKNOWN",
                "detail": f"configuration node status={node.get('status')!r}",
                "source": "configuration-graph.json",
            })
        elif status == "CONFLICT":
            graph_conflicts.append({
                "id": node_id,
                "code": "GRAPH_STATUS_CONFLICT",
                "detail": f"configuration node status={node.get('status')!r}",
                "source": "configuration-graph.json",
            })
        else:
            kind = _text(node.get("kind"))
            hold_records.append({
                "id": node_id,
                "status": status or "UNKNOWN",
                "kind": kind,
                "scope": "configuration_node",
                "source": "configuration-graph.json",
            })
            hold_kind_counts[kind or "UNKNOWN"] += 1

    parent_hold_records = []
    parent_info = None
    if hold_ledger_path is not None:
        ledger_bytes, ledger_sha = _read_input(hold_ledger_path)
        _, parent_rows = _parse_tsv(
            ledger_bytes, hold_ledger_path, required=("问题号", "父项状态", "传值")
        )
        for row in parent_rows:
            question_id = _text(row.get("问题号"))
            if not question_id:
                raise ValueError(f"EMPTY_PARENT_HOLD_ID {hold_ledger_path}")
            status = _text(row.get("父项状态")).upper()
            transfer = _text(row.get("传值")).upper()
            closed = status in {"CLOSED", "RESOLVED", "PASS", "PASSED"}
            if closed and transfer != "NO_TRANSFER":
                continue
            parent_hold_records.append({
                "id": question_id,
                "status": status or "UNKNOWN",
                "transfer": transfer or "UNKNOWN",
                "scope": "legacy_release_parent",
                "source": hold_ledger_path.name,
            })
        parent_info = {
            "path": _display_path(hold_ledger_path, root),
            "sha256": ledger_sha,
            "row_count": len(parent_rows),
            "hold_count": len(parent_hold_records),
            "all_hold_no_transfer": all(
                row["status"] == "HOLD" and row["transfer"] == "NO_TRANSFER"
                for row in parent_hold_records
            ),
        }
        hold_records = parent_hold_records + hold_records

    status_bytes, status_sha = _read_input(status_path)
    _, status_rows = _parse_tsv(
        status_bytes, status_path, required=("id", "effective", "transfer")
    )
    status_by_id = {}
    for row in status_rows:
        row_id = _text(row.get("id"))
        if not row_id or row_id in status_by_id:
            raise ValueError(f"INVALID_OR_DUPLICATE_STATUS_ID {row_id!r}")
        status_by_id[row_id] = row
    if set(status_by_id) != graph_ids:
        missing = sorted(graph_ids - set(status_by_id))
        extra = sorted(set(status_by_id) - graph_ids)
        raise ValueError(
            f"STATUS_GRAPH_MISMATCH missing={missing[:5]} extra={extra[:5]}"
        )

    effective_counts = Counter()
    transfer_counts = Counter()
    stale_values = list(graph_stale)
    blocked_values = []
    no_transfer_values = []
    known_hold_ids = {record["id"] for record in hold_records}
    for row in status_rows:
        row_id = row["id"]
        effective = _text(row.get("effective")).upper() or "UNKNOWN"
        transfer = _text(row.get("transfer")).upper() or "UNKNOWN"
        effective_counts[effective] += 1
        transfer_counts[transfer] += 1
        if effective == "STALE":
            stale_values.append(row_id)
        elif effective == "BLOCKED":
            blocked_values.append(row_id)
        elif effective not in {"CONFIRMED", "DERIVED"} and row_id not in known_hold_ids:
            hold_records.append({
                "id": row_id,
                "status": effective,
                "scope": "same_version_status",
                "source": "同版核对/status.tsv",
            })
            known_hold_ids.add(row_id)
        if transfer == "NO_TRANSFER":
            no_transfer_values.append(row_id)

    issues_bytes, issues_sha = _read_input(issues_path)
    _, issue_rows = _parse_tsv(issues_bytes, issues_path, required=("code", "id", "detail"))
    issue_code_counts = Counter()
    conflicts = list(graph_conflicts)
    unknowns = list(graph_unknowns)
    old_references = []
    open_issues = []
    stale_issue_ids = []
    for row in issue_rows:
        code = _text(row.get("code")).upper()
        row_id = _text(row.get("id"))
        detail = _text(row.get("detail"))
        if not code or not row_id:
            raise ValueError(f"INVALID_ISSUE_ROW {issues_path}")
        if row_id not in graph_ids:
            raise ValueError(f"ISSUE_UNKNOWN_OBJECT {row_id}")
        issue_code_counts[code] += 1
        base = {
            "id": row_id,
            "code": code,
            "detail": detail,
            "source": "同版核对/issues.tsv",
        }
        if code in {"MASS_UNKNOWN", "MASS_BASIS_UNKNOWN", "UNRESOLVED_FIELD"} \
                or "UNKNOWN" in code or "UNRESOLVED" in code:
            unknowns.append(base)
        elif code == "PLAN_DRIFT" or "CONFLICT" in code:
            conflicts.append(base)
        elif code == "DRAWING_REFERENCE_REVISION":
            reference, expected = _parse_reference_detail(detail)
            entry = {
                "object": row_id,
                "reference": reference,
                "expected": expected,
                "detail": detail,
                "code": code,
                "source": "同版核对/issues.tsv",
            }
            if row_id.startswith("view:"):
                parts = row_id.split(":")
                if len(parts) >= 3:
                    entry["drawing"] = parts[1]
            old_references.append(entry)
        elif code == "SOURCE_BLOCKED":
            if row_id not in known_hold_ids:
                hold_records.append({
                    "id": row_id,
                    "status": "HOLD",
                    "scope": "configuration_node",
                    "source": "同版核对/issues.tsv",
                })
                known_hold_ids.add(row_id)
        elif "STALE" in code:
            stale_issue_ids.append(row_id)
        else:
            open_issues.append(base)

    for row_id in stale_issue_ids:
        if row_id not in stale_values:
            stale_values.append(row_id)

    blocked_rows = []
    blocked_table_matches = False
    if blocked_path is not None:
        blocked_bytes, blocked_sha = _read_input(blocked_path)
        _, blocked_rows = _parse_tsv(blocked_bytes, blocked_path, required=("id",))
        blocked_ids_from_table = []
        seen_blocked = set()
        for row in blocked_rows:
            row_id = _text(row.get("id"))
            if not row_id or row_id in seen_blocked:
                raise ValueError(f"INVALID_OR_DUPLICATE_BLOCKED_ID {row_id!r}")
            if row_id not in graph_ids:
                raise ValueError(f"BLOCKED_UNKNOWN_OBJECT {row_id}")
            seen_blocked.add(row_id)
            blocked_ids_from_table.append(row_id)
        expected_blocked = set(blocked_values) | set(stale_values)
        if set(blocked_ids_from_table) != expected_blocked:
            raise ValueError(
                "BLOCKED_TABLE_MISMATCH "
                f"table={len(blocked_ids_from_table)} expected={len(expected_blocked)}"
            )
        blocked_table_matches = True
    else:
        blocked_sha = None

    inputs = {
        "configuration_graph": {
            "path": _display_path(graph_path, root),
            "sha256": graph_sha,
        },
        "status_tsv": {
            "path": _display_path(status_path, root),
            "sha256": status_sha,
        },
        "issues_tsv": {
            "path": _display_path(issues_path, root),
            "sha256": issues_sha,
        },
    }
    if blocked_path is not None:
        inputs["blocked_tsv"] = {
            "path": _display_path(blocked_path, root),
            "sha256": blocked_sha,
        }
    if hold_ledger_path is not None:
        inputs["parent_hold_ledger"] = {
            "path": _display_path(hold_ledger_path, root),
            "sha256": parent_info["sha256"],
        }

    provenance = {
        "exporter": "review_release_gate.state_from_r05q",
        "freeze_basis": "所查 R05Q 数据中没有冻结审图包或 R1/R2 完成记录，初始轮次为 0/2。",
        "inputs": inputs,
        "configuration_graph": {
            "revision": revision,
            "version": graph.get("version"),
            "node_count": len(nodes),
            "status_counts": dict(sorted(graph_status_counts.items())),
            "hold_kind_counts": dict(sorted(hold_kind_counts.items())),
        },
        "same_version_check": {
            "status_rows": len(status_rows),
            "status_effective_counts": dict(sorted(effective_counts.items())),
            "status_transfer_counts": dict(sorted(transfer_counts.items())),
            "issue_rows": len(issue_rows),
            "issue_code_counts": dict(sorted(issue_code_counts.items())),
            "blocked_rows": len(blocked_rows),
            "blocked_rows_match_effective_blocked_plus_stale": blocked_table_matches,
        },
        "parent_hold_ledger": parent_info,
        "review_rounds": {
            "required": ROUNDS_REQUIRED,
            "completed": 0,
            "source": "现有 R05Q 配置与同版核对数据未提供冻结包或两轮完成凭据。",
        },
    }

    return {
        "revision": revision,
        "state": "DRAFT",
        "freeze": {
            "frozen": False,
            "revision": revision,
            "manifest_sha256": "",
        },
        "drawing_author": "",
        "rectifiers": [],
        "rounds": [],
        "reviewers": {},
        "open_issues": open_issues,
        "hold": hold_records,
        "conflicts": conflicts,
        "unknowns": unknowns,
        "stale": stale_values,
        "old_drawing_references": old_references,
        "blocked": blocked_values,
        "no_transfer": no_transfer_values,
        "provenance": provenance,
    }


def _summary_line(summary):
    holds = summary["hold_by_scope"]
    labels = {"legacy_release_parent": "parent", "configuration_node": "config"}
    order = [scope for scope in ("legacy_release_parent", "configuration_node") if scope in holds]
    order.extend(scope for scope in holds if scope not in order)
    hold_parts = ", ".join(
        f"{labels.get(scope, scope)}={holds[scope]}" for scope in order
    )
    hold_text = f"{summary['hold_count']}({hold_parts})" if hold_parts else "0"
    return (
        f"rounds={summary['rounds_completed']}/{summary['rounds_required']}\t"
        f"freeze={'true' if summary['freeze_valid'] else 'false'}\t"
        f"holds={hold_text}\t"
        f"conflicts={summary['conflict_count']}\t"
        f"unknowns={summary['unknown_count']}\t"
        f"stale={summary['stale_count']}\t"
        f"old_refs={summary['old_drawing_reference_count']}\t"
        f"blocked_objects={summary['blocked_object_count']}\t"
        f"no_transfer={summary['no_transfer_count']}"
    )


def render_text(result):
    lines = [
        f"REVIEW_RELEASE_GATE\t{result['revision']}\t{result['status']}",
        f"STATE\treview={result['review_state']}\tmax_automated={result['max_automated_state']}\t"
        f"human_signoff={result['human_signoff']['state']}\t"
        f"release_authorized={'true' if result['release_authorized'] else 'false'}\t"
        f"transfer={result['transfer']}",
        "SUMMARY\t" + _summary_line(result["summary"]),
    ]
    if result["reasons"]:
        for reason in result["reasons"]:
            lines.append(
                f"REASON\t{reason['code']}\t{reason['subject']}\t{reason['detail']}"
            )
    else:
        lines.append("NO_REASONS\tREADY_FOR_EXTERNAL_HUMAN_SIGNOFF")
    lines.append(f"NEXT\t{result['next_action']}")
    return "\n".join(lines)


def _md_cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(result):
    summary = result["summary"]
    lines = [
        f"# 审图-发布门禁评估：{result['revision']}",
        "",
        f"**门禁判定：`{result['status']}`**",
        "",
        "本评估只判定是否具备提交外部人工签审的条件，不代签、不批准、不发布。"
        "`READY_FOR_HUMAN_SIGNOFF` 是自动路径可达到的最高状态，仍为待人工；"
        "`release_authorized=false`，传值状态保持 `NO_TRANSFER`。",
        "",
        "## 判定摘要",
        "",
        "| 项目 | 结果 |",
        "|---|---|",
        f"| 当前状态 | `{result['review_state']}` |",
        f"| 自动最高状态 | `{result['max_automated_state']}` |",
        f"| 人工签审 | `{result['human_signoff']['state']}`（`automated=false`） |",
        f"| 发布授权 | `false` |",
        f"| 传值 | `{result['transfer']}` |",
        f"| 下一动作 | `{result['next_action']}` |",
        f"| 审图轮次 | `{summary['rounds_completed']}/{summary['rounds_required']}` |",
        f"| 冻结有效 | `{'true' if summary['freeze_valid'] else 'false'}` |",
        f"| 未清 HOLD | `{summary['hold_count']}`（原放行父项 "
        f"`{summary.get('parent_hold_count', 0)}`，配置图节点 "
        f"`{summary.get('configuration_hold_count', 0)}`） |",
        f"| 未清 CONFLICT | `{summary['conflict_count']}` |",
        f"| 未清 UNKNOWN/UNRESOLVED | `{summary['unknown_count']}` |",
        f"| 未清 STALE | `{summary['stale_count']}` |",
        f"| 旧图号引用 | `{summary['old_drawing_reference_count']}` |",
        f"| 有效 BLOCKED 对象 | `{summary['blocked_object_count']}` |",
        f"| NO_TRANSFER 对象 | `{summary['no_transfer_count']}` |",
        "",
        "## 阻断理由",
        "",
    ]
    if result["reasons"]:
        lines.extend([
            "| 代码 | 对象 | 数量 | 理由 |",
            "|---|---|---:|---|",
        ])
        for reason in result["reasons"]:
            lines.append(
                f"| `{reason['code']}` | {_md_cell(reason['subject'])} | "
                f"{reason['count']} | {_md_cell(reason['detail'])} |"
            )
    else:
        lines.append("无阻断理由。该结果仍只到 `READY_FOR_HUMAN_SIGNOFF`，不代表批准或发布。")

    provenance = result.get("provenance") or {}
    inputs = provenance.get("inputs") if isinstance(provenance, dict) else None
    if inputs:
        lines.extend([
            "",
            "## 数据来源",
            "",
            "| 输入 | 路径 | SHA-256 |",
            "|---|---|---|",
        ])
        for name, info in inputs.items():
            lines.append(
                f"| `{name}` | `{_md_cell(info.get('path', ''))}` | "
                f"`{_md_cell(info.get('sha256', ''))}` |"
            )
        graph_info = provenance.get("configuration_graph") or {}
        check_info = provenance.get("same_version_check") or {}
        parent_info = provenance.get("parent_hold_ledger") or {}
        if graph_info or check_info or parent_info:
            lines.extend(["", "核对摘要："])
            if graph_info:
                lines.append(
                    f"- 配置图：`{graph_info.get('node_count')}` 个对象，"
                    f"状态计数 `{_md_cell(graph_info.get('status_counts', {}))}`，"
                    f"HOLD 类别 `{_md_cell(graph_info.get('hold_kind_counts', {}))}`。"
                )
            if check_info:
                lines.append(
                    f"- 同版核对：`{check_info.get('status_rows', 0)}` 行状态、"
                    f"`{check_info.get('issue_rows', 0)}` 条诊断、"
                    f"`{check_info.get('blocked_rows', 0)}` 条阻断路径；"
                    f"诊断代码计数 `{_md_cell(check_info.get('issue_code_counts', {}))}`。"
                )
            if parent_info:
                lines.append(
                    f"- 原放行父项台账：`{parent_info.get('row_count', 0)}` 行，"
                    f"未清 `{parent_info.get('hold_count', 0)}` 项，"
                    f"全部 HOLD/NO_TRANSFER=`{str(parent_info.get('all_hold_no_transfer', False)).lower()}`。"
                )
            lines.append(
                "- 计数按来源对象或诊断行分列；同一对象可能因字段、依赖或传播重复出现，"
                "不是独立设计缺陷数量，也不能叠加成新的缺陷总数。"
            )

    lines.extend([
        "",
        "## 边界与复核",
        "",
        "- 两轮审图只证明具备后续研究/审查输入条件，不是工程签审或生产批准。",
        "- 人工签审与发布只能由外部有权人员依项目流程记录；本工具不会生成、代填或推进到该状态。",
        "- 修改图纸、模型、装配引用、构型或清单后必须重新冻结并重审；旧证据只留档。",
        (
            "- 当前 R05Q 评估为初始状态导出：没有冻结审图包或 R1/R2 完成记录；"
            "原始图纸、基线、产品台账和同版核对文件均未修改。"
            if provenance.get("exporter") == "review_release_gate.state_from_r05q"
            else "- 本评估只读输入 state JSON，未修改任何图纸、基线或原件。"
        ),
        "",
        "## 文件",
        "",
        "- `state.json`：导出的门禁输入状态（含来源摘要与对象清单）。",
        "- `evaluation.json`：完整评估结果与阻断理由。",
        "- `reasons.tsv`：阻断理由表。",
        "",
    ])
    return "\n".join(lines)


def write_report(out_dir, state, result):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=False)
    (out / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "evaluation.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (out / "reasons.tsv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("code", "subject", "count", "detail"))
        for reason in result["reasons"]:
            writer.writerow((reason["code"], reason["subject"], reason["count"], reason["detail"]))
    (out / "README.md").write_text(render_markdown(result), encoding="utf-8")
    return out


def _parser():
    parser = argparse.ArgumentParser(
        description="审图-发布门禁与人工签审占位评估；不自动批准、不自动发布。"
    )
    parser.add_argument("--state", help="输入门禁 state JSON；省略时评估真实 R05Q 当前数据")
    parser.add_argument("--graph", help="configuration-graph.json 路径（仅 R05Q 输入）")
    parser.add_argument("--status", help="同版核对 status.tsv 路径（仅 R05Q 输入）")
    parser.add_argument("--issues", help="同版核对 issues.tsv 路径（仅 R05Q 输入）")
    parser.add_argument("--blocked", help="同版核对 blocked.tsv 路径（仅 R05Q 输入）")
    parser.add_argument("--hold-ledger", help="27 项父项总表.tsv 路径（仅 R05Q 输入）")
    parser.add_argument("--out-dir", help="写入 state/evaluation/reasons/README 的新目录")
    parser.add_argument("--json", action="store_true", help="向标准输出打印完整 JSON")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.state:
            if any((args.graph, args.status, args.issues, args.blocked, args.hold_ledger)):
                parser.error("--state 不能与 --graph/--status/--issues/--blocked/--hold-ledger 混用")
            state_path = Path(args.state)
            state_bytes, _ = _read_input(state_path)
            state = _parse_json(state_bytes, state_path)
        else:
            defaults = default_r05q_paths()
            state = state_from_r05q(
                Path(args.graph) if args.graph else defaults["graph"],
                Path(args.status) if args.status else defaults["status"],
                Path(args.issues) if args.issues else defaults["issues"],
                Path(args.blocked) if args.blocked else defaults["blocked"],
                hold_ledger_path=(
                    Path(args.hold_ledger) if args.hold_ledger else defaults["hold_ledger"]
                ),
                project_root=defaults["root"],
            )
        result = evaluate_gate(state)
        if args.out_dir:
            write_report(args.out_dir, state, result)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(render_text(result))
        return 2 if result["blocked"] else 0
    except (OSError, ValueError) as exc:
        message = f"{type(exc).__name__.upper()} {exc}"
        if args.json:
            print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"ERROR\t{message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
