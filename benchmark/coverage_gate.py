#!/usr/bin/env python3
"""Freeze the declared review scope and score verified task coverage.

Keep the printed plan digest in an independently controlled record before
scoring. Status 0 indicates a valid freeze or a score at or above 80%, 2
indicates a valid score below 80%, and 1 indicates an invalid run.
"""
import argparse
import csv
from datetime import datetime
import hashlib
from html import escape
import io
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "framework/tools"))
import review_board as rb
import review_cycle as rc


PLAN_HEADER = ("kind", "id", "field", "value")
ISSUE_SCOPE = ("title", "level", "task", "returnTo", "impact", "accept")
RESULT_HEADER = ("id", "title", "declared", "verified", "counted", "depends",
                 "unverified_dependencies", "accept", "evidence", "blocker")
VERIFIED_EVIDENCE = "执行与独立复核来源已核，仅限本项"


def requirements(records):
    project, = rc.table(records / "overview.tsv", rb.CONFIG).values()
    tasks = rc.table(records / "tasks.tsv", rc.TASKS)
    issues = rc.table(records / "issues.tsv", rc.ISSUES, empty=True)
    rc.require(project["focus"] in tasks, "台账焦点任务不存在")
    seen = set()
    for task in tasks.values():
        rc.require(set(rc.ids(task["depends"])) <= seen, "前置缺失或顺序错误 " + task["id"])
        seen.add(task["id"])
    for issue in issues.values():
        rc.require(issue["task"] in tasks and issue["returnTo"] in tasks
                   and issue["level"] in {"P0", "P1", "P2"}, "问题级别或任务关系无效 " + issue["id"])
    scope = {}
    for kind, items, fields in (
        ("project", [project], ("product", "revision", "control")),
        ("task", tasks.values(), rb.TASK_REQUIREMENTS[1:]),
        ("issue", issues.values(), ISSUE_SCOPE),
    ):
        scope.update({(kind, item["id"], field): item[field] for item in items for field in fields})
    return project, tasks, scope


def tsv(header, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue()


def freeze(records, out):
    _, tasks, scope = requirements(records)
    data = tsv(PLAN_HEADER, ((*key, value) for key, value in scope.items())).encode("utf-8")
    with out.open("xb") as stream:
        stream.write(data)
    print("FROZEN", len(tasks), "TASKS", "SHA256", hashlib.sha256(data).hexdigest())


def load_plan(path, expected_sha):
    rc.require(bool(re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha)), "预期 SHA-256 格式无效")
    data = path.read_bytes()
    rc.require(hashlib.sha256(data).hexdigest() == expected_sha.lower(), "冻结计划 SHA-256 不符")
    rows = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), delimiter="\t", strict=True)
    rc.require(tuple(next(rows, ())) == PLAN_HEADER, "冻结计划表头无效")
    scope = {}
    for row in rows:
        rc.require(len(row) == len(PLAN_HEADER), "冻结计划行无效")
        kind, code, field, value = row
        key = (kind, code, field)
        rc.require(key not in scope, "冻结计划行重复 " + code)
        scope[key] = value
    return scope


def check_scope(frozen, current):
    required = {key for key in current if key[0] != "issue"}
    locked = {key for key in frozen if key[0] != "issue"}
    rc.require(required == locked, "项目或任务分母变化，疑有漏项、增项或换项")
    for key, value in frozen.items():
        rc.require(current.get(key) == value, "冻结口径变更或遗漏 " + "/".join(key))


def station_status(project, tasks):
    try:
        from execution_evidence import ACTIVE, IDENTITY, policy

        policy("people.tsv", IDENTITY)
        registrations = policy("active.tsv", ACTIVE)
    except FileNotFoundError:
        return "未接通，缺站点授权表"
    except (ImportError, OSError, ValueError, csv.Error) as error:
        return "站点授权表不可核验（" + str(error) + "）"
    registered = {row["subject"] for row in registrations.values()
                  if row["project"] == project and row["kind"] == "TASK"}
    return f"站点表可读，本工作包覆盖 {len(registered & tasks.keys())}/{len(tasks)} 项任务登记"


def score(records, workspace, plan, expected_sha, out):
    frozen = load_plan(plan, expected_sha)
    project, tasks, current = requirements(records)
    check_scope(frozen, current)
    now = datetime.now(rb.ZONE)
    report = rb.assemble(workspace, records, out / "report.md", now)
    rc.require(requirements(records)[2] == current, "评分中项目范围发生变化，请重读稳定台账")
    verified = {row["id"]: row for row in report["tasks"]}
    rc.require(len(report["tasks"]) == len(tasks) and verified.keys() == tasks.keys(),
               "实时评审任务与冻结分母不一致")
    passed, rows = set(), []
    for key, task in tasks.items():
        row = verified[key]
        missing = [parent for parent in rc.ids(task["depends"]) if parent not in passed]
        if task["status"] == row["status"] == "通过" and row["evidenceStatus"] == VERIFIED_EVIDENCE and not missing:
            passed.add(key)
        rows.append((key, task["title"], task["status"], row["status"], "YES" if key in passed else "NO",
                     task["depends"], ",".join(missing) or "-", task["accept"], row["evidenceStatus"], row["blocker"]))
    total, count = len(tasks), len(passed)
    minimum = (4 * total + 4) // 5
    meets = count >= minimum
    p0 = [f'{row["id"]}（{row["status"]}）' for row in report["issues"]
          if row["level"] == "P0" and row["status"] != "通过"]
    hold = report["holdCount"]
    declared = sum(row["status"] == "通过" for row in tasks.values())
    basis = station_status(project["id"], tasks)
    no_claim = "本轮没有可进入逐项来源签认核验的通过申报。\n" if not declared else ""
    summary = (
        "# 选定工作包当前已核通过覆盖\n\n"
        f"- 项目 {escape(project['product'])}（{project['id']}），版次 {escape(project['revision'])}。\n"
        f"- 数据核对时点 {now.isoformat(timespec='seconds')}。\n"
        f"- 已核通过 **{count}/{total} = {100 * count / total:.2f}%**。"
        f"80% 至少需要 {minimum} 项，{'已达到' if meets else '未达到'}。\n"
        f"- 原台账申报通过 {declared} 项。{no_claim.rstrip()}\n"
        f"- 未通过的 P0 问题 {len(p0)} 项。{'、'.join(p0) or '无'}。\n"
        f"- 主控 HOLD {'未知，核对原件' if hold < 0 else str(hold) + ' 项'}。\n"
        f"- 站点授权来源  {escape(basis)}。\n"
        "- 放行 **NO_TRANSFER**。\n\n"
        f"冻结计划 SHA-256 `{expected_sha.lower()}`。评分直接重放现有评审台账，"
        "仅计入执行与独立复核来源已核且前置通过的任务。逐项原因见 per_task.tsv。\n\n"
        "分母是冻结时所选台账的全部任务，读数仅反映当前已核通过的覆盖范围。"
        "0/N 表示当前没有可计入的已核通过任务。已有工作如在事后冻结，"
        "摘要只固定本次对照口径，无法证明工作开始前已经封存。产品正式完成度、"
        "放行与模型成绩须各自评估。站点表可读仅代表可读取登记，逐任务仍须核验真实凭据。\n"
    )
    out.mkdir()
    with (out / "per_task.tsv").open("x", encoding="utf-8", newline="") as stream:
        stream.write(tsv(RESULT_HEADER, rows))
    with (out / "report.md").open("x", encoding="utf-8", newline="") as stream:
        stream.write(summary)
    print(f"VERIFIED {count}/{total} MINIMUM {minimum} P0_OPEN {len(p0)} "
          f"HOLD {hold if hold >= 0 else 'UNKNOWN'} NO_TRANSFER")
    return 0 if meets else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_cmd = commands.add_parser("freeze", help="freeze the complete review scope")
    score_cmd = commands.add_parser("score", help="replay current verified task coverage")
    for command in (freeze_cmd, score_cmd):
        command.add_argument("records", type=Path)
        command.add_argument("--out", required=True, type=Path)
    score_cmd.add_argument("--workspace", required=True, type=Path)
    score_cmd.add_argument("--plan", required=True, type=Path)
    score_cmd.add_argument("--expect-sha", required=True, help="digest saved independently at freeze time")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            freeze(args.records, args.out)
            return 0
        return score(args.records, args.workspace, args.plan, args.expect_sha, args.out)
    except (OSError, ValueError, csv.Error, KeyError, TypeError) as error:
        print("COVERAGE_ERROR", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
