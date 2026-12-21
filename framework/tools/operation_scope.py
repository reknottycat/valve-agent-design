"""Reconcile process cards with a separately pinned review table. No operation is cleared.

Only references inside these two tables are compared. Physical files, machine travel,
replay results and independent sign-off require their own review.
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

from delivery_scope import digest, keyed, need, read


COMMON = set("工序键 位号 图号 图版 模型SHA256 工序 路线 CAM要求 状态 传值".split())
CARDS = COMMON | set("模型 前序 装夹与基准 设备 刀具或工装 进退与次序 余料与目标 切削条件 量具与交检 验证要求 备选与退回 证据键".split())
OBS = COMMON | set("关联图号 关联图版 同件证据 核销类别 未覆盖或冲突 最小复核 量测交检 证据路径 工序表SHA256 本轮已核销".split())
OPTIONAL_VALUES = {"候选操作键", "特征线索", "CAM副本SHA256", "图面联合索引"}
SHA = re.compile(r"[0-9a-f]{64}")
OP_KEY = re.compile(r"([^/\\|\s]+)/(?:0|[1-9][0-9]*)/(?:0|[1-9][0-9]*)")
CANDIDATE = "有操作未证匹配"
OPEN_CAM = {CANDIDATE, "明确未覆盖", "隔离不计", "历史不计"}
OPEN_BY_REQUIREMENT = {
    "需核刀路": OPEN_CAM,
    "专项验证": OPEN_CAM | {"非CAM专项"},
    "非切削": {"量测或试装", "非CAM专项"},
    "外购核收": {"外购核收"},
    "路线待选": {"路线待选"},
}
REQUIREMENTS_BY_ROUTE = {
    "自制": {"需核刀路", "专项验证", "非切削"},
    "外购": {"外购核收"},
    "未决": {"路线待选"},
    "自制分支": {"需核刀路", "专项验证", "非切削"},
    "外购分支": {"外购核收"},
    "合流": {"非切削"},
}


def _table(path, expected, required, optional=()):
    try:
        need(path.is_file() and digest(path) == expected, f"EVIDENCE_CHANGED {path}")
        rows = read(path)
    except (OSError, csv.Error) as exc:
        raise ValueError(f"OPERATION_TABLE {path}") from exc
    need(required.union(optional) == rows[0].keys(), f"OPERATION_COLUMNS {path}")
    index = keyed(rows, "工序键")
    for key, row in index.items():
        for name in required:
            value = row[name]
            need(value.strip() and value == value.strip(), f"{key} EMPTY_OR_PADDED {name}")
        need(row["状态"] == "HOLD" and row["传值"] == "NO_TRANSFER", f"{key} REVIEW_ONLY")
    return index


def _candidates(key, row):
    """A generated directory, setup and index name a clue, never a completed cut."""
    status, route = row["核销类别"], row["路线"]
    need(row["CAM要求"] in REQUIREMENTS_BY_ROUTE.get(route, ()), f"{key} ROUTE_MISMATCH")
    allowed = OPEN_BY_REQUIREMENT[row["CAM要求"]]
    if route in {"未决", "自制分支", "外购分支"}:
        allowed = {"路线待选"}
    need(status in allowed and row["本轮已核销"] == "否", f"{key} UNPROVEN_CLAIM")
    for name in ("证据路径", "未覆盖或冲突", "最小复核", "同件证据"):
        need(row[name] not in {"无", "-", "—", "/", "N/A", "通过", "已通过", "全覆盖", "PASS"},
             f"{key} OPEN_ACTION {name}")
    tokens = row["候选操作键"].split("|") if row["候选操作键"] else []
    need(bool(tokens) == (status == CANDIDATE) == bool(row["特征线索"].strip()),
         f"{key} CANDIDATE_MISMATCH")
    need(len(set(tokens)) == len(tokens), f"{key} DUPLICATE_CANDIDATE")
    cam, source = row["CAM副本SHA256"], row["同件证据"]
    if route == "外购":
        need(source == "进货核收" and not cam, f"{key} RECEIVING_ONLY")
    if route in {"未决", "自制分支", "外购分支", "合流"}:
        need(source == "路线未定" and not cam, f"{key} BRANCH_OPEN")
    if status == "隔离不计":
        need("隔离" in source, f"{key} QUARANTINE")
    if status == "历史不计":
        need("旧件" in source or "历史" in source, f"{key} HISTORY")
    if cam or source == "同件配对回放" or status == "隔离不计":
        need(SHA.fullmatch(cam), f"{key} INVALID_CAM_SHA")
    if tokens:
        need(source == "同件配对回放", f"{key} UNPAIRED")
        paths = {Path(p.strip()).parts[-2:] for p in row["证据路径"].split("|")}
        for token in tokens:
            match = OP_KEY.fullmatch(token)
            need(match and match[1] not in {".", ".."} and
                 {(match[1], "generated.tsv"), (match[1], "targets.tsv")} <= paths,
                 f"{key} UNBOUND_CANDIDATE {token}")
    return tokens


def audit(cards: Path, observations: Path, cards_sha: str, observations_sha: str) -> list[dict]:
    """Return one pending action per original card, in original order."""
    plan = _table(cards, cards_sha, CARDS)
    review = _table(observations, observations_sha, OBS, OPTIONAL_VALUES)
    need(plan.keys() == review.keys(), f"OPERATION_MISMATCH {sorted(plan.keys() ^ review.keys())}")
    versions, cam_owners, directory_owners = {}, {}, {}
    actions, references = {}, defaultdict(list)
    for key, card in plan.items():
        row = review[key]
        for name in COMMON:
            need(row[name] == card[name], f"{key} CARD_MISMATCH {name}")
        need(row["工序表SHA256"] == cards_sha and SHA.fullmatch(card["模型SHA256"]),
             f"{key} MODEL_OR_CARD_SHA")
        need(row["量测交检"] == card["量具与交检"], f"{key} INSPECTION_MISMATCH")
        # Related sheets may have been revised after the geometric basis of the card.
        parts = row["关联图号"].split()
        sheets = [s.split() for s in row["关联图版"].split("/")]
        need(card["位号"] in parts and len(set(parts)) == len(parts)
             and all(len(s) == 2 for s in sheets) and [s[0] for s in sheets] == parts,
             f"{key} SHEET_MISMATCH")
        for sheet, version in sheets:
            need(versions.setdefault(sheet, version) == version, f"{key} SHEET_REVISION {sheet}")
        owner = (card["位号"], card["模型SHA256"], card["图号"], card["图版"], card["路线"])
        cam = row["CAM副本SHA256"]
        if cam:
            need(cam_owners.setdefault(cam, owner) == owner, f"{key} BORROWED_CAM")
        for token in _candidates(key, row):
            directory = token.split("/", 1)[0]
            need(directory_owners.setdefault(directory, cam) == cam, f"{key} BORROWED_OPERATION {token}")
            references[token].append(key)
        actions[key] = dict(id=key, part=card["位号"], operation=card["工序"],
                            status=row["核销类别"], next=row["最小复核"], boundary="NO_TRANSFER")
    shared = defaultdict(list)
    for token, keys in references.items():
        if len(keys) > 1:
            shared[tuple(keys)].append(token)
    for keys, tokens in shared.items():
        for key in keys:
            actions[key]["next"] += f" 共享候选 {'、'.join(tokens)}（{'、'.join(keys)}），逐道核对，不得重复核销。"
    return list(actions.values())
