#!/usr/bin/env python3
"""Read-only audit of a registered engineering delivery manifest.

This checks files against the delivery register. It does not assess engineering
correctness, approval, manufacture readiness, or product acceptance.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import os
from pathlib import Path
import sys


RULES = "制发规则与适用字段.tsv"
PAGES = "逐页登记.tsv"
FILES = "文件与原件定位.tsv"
REQUIRED = {
    RULES: {"索引", "文件类别", "交卷边界", "验收动作"},
    PAGES: {"索引", "印件", "本册页数", "页序", "图号或文件号", "文件组状态", "签发", "印件SHA256"},
    FILES: {"相对根目录位置", "字节", "SHA256"},
}


class AuditError(Exception):
    pass


def read_tsv(path: Path, required: set[str]) -> list[dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="\t")
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                missing = sorted(required - set(reader.fieldnames or []))
                raise AuditError(f"表头缺字段 {path.name}: {', '.join(missing)}")
            rows = list(reader)
    except OSError as exc:
        raise AuditError(f"无法读取 {path.name}: {exc}") from exc
    if not rows:
        raise AuditError(f"表为空: {path.name}")
    if len(set(reader.fieldnames)) != len(reader.fieldnames) or any(None in row or None in row.values() for row in rows):
        raise AuditError(f"有列数不一致的行: {path.name}")
    return rows


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_child(root: Path, raw: str) -> Path:
    rel = Path(raw)
    if not raw or rel.is_absolute():
        raise AuditError(f"清单路径为空或绝对路径: {raw!r}")
    candidate = (root / rel).resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise AuditError(f"路径越出产品根目录: {raw}") from exc
    return candidate


def check_files(rows: list[dict[str, str]], root: Path) -> tuple[list[dict[str, str]], list[str]]:
    seen: set[str] = set()
    checked: list[dict[str, str]] = []
    problems: list[str] = []
    for number, row in enumerate(rows, 2):
        raw = row["相对根目录位置"].strip()
        key = os.path.normcase(os.path.normpath(raw))
        if key in seen:
            problems.append(f"文件清单第 {number} 行重复路径: {raw}")
            continue
        seen.add(key)
        try:
            path = safe_child(root, raw)
        except AuditError as exc:
            problems.append(f"文件清单第 {number} 行: {exc}")
            continue
        expected_size = row["字节"].strip()
        expected_hash = row["SHA256"].strip().lower()
        status = "OK"
        actual_size = ""
        actual_hash = ""
        if not path.is_file():
            status = "MISSING"
            problems.append(f"缺文件: {raw}")
        else:
            actual_size = str(path.stat().st_size)
            if not expected_size.isdigit():
                status = "BAD_SIZE_FIELD"
                problems.append(f"字节字段无效: {raw}")
            elif actual_size != expected_size:
                status = "SIZE_MISMATCH"
                problems.append(f"字节不符: {raw} expected={expected_size} actual={actual_size}")
            if len(expected_hash) != 64 or any(c not in "0123456789abcdef" for c in expected_hash):
                status = "BAD_HASH_FIELD"
                problems.append(f"SHA256 字段无效: {raw}")
            else:
                actual_hash = sha256_file(path)
                if actual_hash != expected_hash:
                    status = "HASH_MISMATCH"
                    problems.append(f"摘要不符: {raw}")
        checked.append({"path": raw, "expected_bytes": expected_size,
                        "actual_bytes": actual_size, "expected_sha256": expected_hash,
                        "actual_sha256": actual_hash, "status": status})
    return checked, problems


def class_summary(rule_rows: list[dict[str, str]], page_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rule_ids = [r["索引"].strip() for r in rule_rows]
    if len(set(rule_ids)) != len(rule_ids):
        raise AuditError("23 类规则表中索引重复")
    if set(rule_ids) != {f"D{i:02}" for i in range(1, 24)}:
        raise AuditError("类别索引须完整覆盖 D01 至 D23")
    page_ids = [r["索引"].strip() for r in page_rows]
    if len(set((r["索引"].strip(), r["印件"].strip(), r["页序"].strip()) for r in page_rows)) != len(page_rows):
        raise AuditError("逐页登记中存在重复的类别/印件/页序")
    unmatched = sorted(set(page_ids) - set(rule_ids))
    if unmatched:
        raise AuditError("逐页登记含未定义类别: " + ", ".join(unmatched))
    result = []
    for rule in rule_rows:
        ident = rule["索引"].strip()
        matching = [r for r in page_rows if r["索引"].strip() == ident]
        states: dict[str, int] = {}
        signatures: dict[str, int] = {}
        for row in matching:
            state = row["文件组状态"].strip() or "(空)"
            sign = row["签发"].strip() or "(空)"
            states[state] = states.get(state, 0) + 1
            signatures[sign] = signatures.get(sign, 0) + 1
        result.append({"class_id": ident, "class": rule["文件类别"],
                       "registered_boundary": rule["交卷边界"],
                       "page_rows": str(len(matching)),
                       "page_states": "、".join(f"{k}={v}" for k, v in sorted(states.items())),
                       "signatures": "、".join(f"{k}={v}" for k, v in sorted(signatures.items())),
                       "acceptance_action": rule["验收动作"]})
    return result


def check_pages(tables: dict[str, list[dict[str, str]]]) -> list[str]:
    inventory = {r["相对根目录位置"].strip(): r for r in tables[FILES]}
    boundary = {r["索引"].strip(): r["交卷边界"].strip() for r in tables[RULES]}
    counts = Counter(r["印件"].strip() for r in tables[PAGES])
    seen = set()
    problems = []
    for r in tables[PAGES]:
        name, page = r["印件"].strip(), r["页序"].strip()
        if name not in inventory:
            problems.append(f"印件未列入文件表 {name}")
            continue
        file = inventory[name]
        if r["印件SHA256"].strip().lower() != file["SHA256"].strip().lower():
            problems.append(f"页登记摘要与文件表不一致 {name} 第 {page} 页")
        if r["文件组状态"].strip() != boundary[r["索引"].strip()]:
            problems.append(f"页登记与组状态不一致 {name} 第 {page} 页")
        if not page.isdecimal() or len(page) > 9 or not 1 <= int(page) <= counts[name]:
            problems.append(f"页码越界 {name} 第 {page} 页")
        elif (name, int(page)) in seen:
            problems.append(f"重复页码 {name} 第 {page} 页")
        else:
            seen.add((name, int(page)))
        total = str(counts[name])
        if r["本册页数"].strip() != total or file.get("PDF页数", "").strip() not in ("", total):
            problems.append(f"登记页数不一致 {name} 第 {page} 页")
    for name, file in inventory.items():
        if file.get("PDF页数", "").strip().isdecimal() and int(file["PDF页数"]) > 0 and name not in counts:
            problems.append(f"整册缺页登记 {name}")
    return problems


def write_outputs(out: Path, classes: list[dict[str, str]], checked: list[dict[str, str]],
                  problems: list[str], page_count: int, state_counts: dict[str, int],
                  signed_counts: dict[str, int]) -> None:
    out.mkdir(parents=True, exist_ok=False)
    with (out / "classes.tsv").open("w", encoding="utf-8", newline="") as stream:
        fields = list(classes[0]) if classes else []
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(classes)
    bad_files = [row for row in checked if row["status"] != "OK"]
    with (out / "diagnostics.tsv").open("w", encoding="utf-8", newline="") as stream:
        fields = ["path", "expected_bytes", "actual_bytes", "expected_sha256", "actual_sha256", "status"]
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(bad_files)
    groups = Counter(r["registered_boundary"] for r in classes)
    native = [r["class_id"] for r in classes if r["page_rows"] == "0"]
    lines = ["# 登记交付只读核对", "", f"- 登记了 {len(classes)} 类交付物，共 {page_count} 页。",
             "- 各类资料的状态为 " + "、".join(f"{k}={v}" for k, v in sorted(groups.items())),
             "- 页级文件组状态为 " + "、".join(f"{k}={v}" for k, v in sorted(state_counts.items())),
             "- 页级签发记录为 " + "、".join(f"{k}={v}" for k, v in sorted(signed_counts.items())),
             f"- 核对了 {len(checked)} 个登记文件，发现 {len(problems)} 项异常。",
             "- 无单独页登记的组需查原生文件。" + "、".join(native),
             "- 仅核对登记关系、文件字节和摘要，未渲染页面或核实签名。",
             "- 本报告不证明工程正确、独立审查通过、制造可行、生产放行或产品验收。", "",
             "## 异常"]
    lines.extend([f"- {p}" for p in problems] or ["- 无登记一致性异常"])
    lines += ["", "类别明细见 `classes.tsv`。只有文件不一致时 `diagnostics.tsv` 才列异常文件路径。"]
    lines += ["", "退出码为 0 表示登记一致性检查无异常，2 表示发现登记或文件差异，1 表示输入表、路径或输出设置无效。",
              "输入为交付包自带的三张 TSV。结果只反映其登记范围和当时本机文件状态，不判断表外文件、设计充分性、适用标准、真实签审或工程/制造验收。"]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(table_dir: Path, out: Path, root_arg: Path | None = None) -> int:
    table_dir = table_dir.resolve(strict=True)
    root = (root_arg.resolve(strict=True) if root_arg else table_dir.parent.parent.resolve(strict=True))
    if not root.is_dir() or not table_dir.is_dir():
        raise AuditError("产品根与表目录必须是目录")
    try:
        table_dir.relative_to(root)
    except ValueError as exc:
        raise AuditError("表目录必须位于产品根目录内") from exc
    out_abs = out.resolve(strict=False)
    try:
        out_abs.relative_to(root)
    except ValueError:
        pass
    else:
        raise AuditError("输出目录不得位于只读产品根目录内")
    tables = {name: read_tsv(table_dir / name, REQUIRED[name]) for name in (RULES, PAGES, FILES)}
    if len(tables[RULES]) != 23:
        raise AuditError(f"规则表应为 23 类，实际 {len(tables[RULES])}")
    classes = class_summary(tables[RULES], tables[PAGES])
    signatures: dict[str, int] = {}
    states: dict[str, int] = {}
    for row in tables[PAGES]:
        page_state = row["文件组状态"].strip() or "(空)"
        states[page_state] = states.get(page_state, 0) + 1
        state = row["签发"].strip() or "(空)"
        signatures[state] = signatures.get(state, 0) + 1
    checked, problems = check_files(tables[FILES], root)
    problems.extend(check_pages(tables))
    write_outputs(out_abs, classes, checked, problems, len(tables[PAGES]), states, signatures)
    print(f"classes={len(classes)} pages={len(tables[PAGES])} files={len(checked)} issues={len(problems)} out={out_abs}")
    return 0 if not problems else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table_dir", type=Path, help="三张 TSV 所在目录")
    parser.add_argument("--root", type=Path, help="产品根目录，默认 table_dir 的 parent.parent")
    parser.add_argument("--out", required=True, type=Path, help="新输出目录，必须尚不存在且位于产品根之外")
    args = parser.parse_args(argv)
    try:
        return run(args.table_dir, args.out, args.root)
    except (AuditError, OSError) as exc:
        print(f"delivery audit failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
