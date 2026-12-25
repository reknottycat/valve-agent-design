"""Make a task-specific tool & responsibility list from WF-001. Never starts providers."""
import argparse
import csv
import hashlib
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "framework/tools"))
import delivery_plan as plan

RULE = "规则号 文档ID 工作用途 交件号 允许后缀 所需能力 首选软件 接口方式 MCP条件 MCP名称 必查方法 执行岗 交回依据".split()
HEADER = "字段号 交件号 文档ID 交付版本 工作用途 允许后缀 责任 前置字段 计划状态".split()
RESULT = HEADER + ["规则号"] + RULE[5:] + ["接口清点", "分工检查", "处置"]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def validate(rules):
    for k, rule in rules.items():
        mode = rule["MCP条件"]
        plan.require(mode in ("必需", "备选", "不适用"), "MODE " + k)
        plan.require((mode == "不适用") == (rule["MCP名称"] == "不适用"), "SERVER " + k)
        plan.require(mode != "必需" or rule["必查方法"] != "不适用", "METHODS " + k)
        plan.require(mode != "不适用" or rule["必查方法"] == "不适用", "NO_MCP " + k)
        plan.require("*" not in (rule["文档ID"], rule["工作用途"], rule["允许后缀"]), "UNSCOPED " + k)
        plan.require(set(rule["工作用途"].split("|")) <= plan.KINDS, "KIND " + k)


def check_tools(rule, tools):
    mode = rule["MCP条件"]
    if mode == "不适用":
        return "不查 MCP，另核所列依据", False
    if tools is None:
        return "未清点", mode == "必需"
    prefix = "mcp__" + rule["MCP名称"] + "__"
    actual = {name[len(prefix):] for name in tools if name.startswith(prefix)}
    missing = set(rule["必查方法"].split(",")) - actual
    if not actual:
        return "当前清单未见该服务", mode == "必需"
    if rule["必查方法"] == "不适用":
        return "有服务名，具体方法未核", False
    if missing:
        return "缺方法 " + ",".join(sorted(missing)), mode == "必需"
    return "清单含指定方法，未判运行", False


def route(row, suffix, rules, tools, role=None):
    data = {**row, "允许后缀": suffix}
    matches = [r for r in rules.values()
               if r["交件号"] in ("*", row["交件号"])
               and all(data[c] in r[c].split("|") for c in ("文档ID", "工作用途", "允许后缀"))]
    values = [data[k] for k in HEADER]
    if len(matches) != 1:
        reason = "缺对应规则" if not matches else "规则冲突 " + ",".join(r["规则号"] for r in matches)
        return values + ["未确定"] * (len(RESULT)-len(HEADER)-3) + ["未清点","未确定",reason], True
    rule = matches[0]
    check, missing = check_tools(rule, tools)
    wrong = role is not None and role != rule["执行岗"]
    owner = "仅列归属" if role is None else ("交回指定岗位" if wrong else "岗位相符，未授权")
    reasons = []
    if row["计划状态"] != "计划待执行":
        reasons.append(row["计划状态"])
    if wrong:
        reasons.append("非本岗")
    if missing:
        reasons.append("必需接口待补")
    result = values + [rule["规则号"]] + [rule[k] for k in RULE[5:]]
    return result + [check, owner, "、".join(reasons) or "只作计划，待实核"], bool(reasons)


def run(args):
    paths = args.inputs + [args.profile]
    if args.inventory:
        paths.append(args.inventory)
    if args.recorded:
        paths.extend(args.recorded / file for file in ("反推任务.tsv", "输入.sha256"))
    pins = [(p, digest(p)) for p in paths]
    rules = plan.checked(args.profile, RULE)
    validate(rules)
    tools = set(args.inventory.read_text(encoding="utf-8-sig").splitlines()) if args.inventory else None
    items = plan.checked(args.inputs[1], plan.ITEM)
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "compiled"
        plan.compile_plan(ROOT, *args.inputs, fresh)
        if args.recorded:
            for name in ("反推任务.tsv", "输入.sha256"):
                plan.require(digest(fresh / name) == digest(args.recorded / name), "PLAN_MISMATCH " + name)
        tasks = plan.read(fresh / "反推任务.tsv")
    selected, fields = set(args.item or []), set(args.field or [])
    plan.require(selected <= items.keys(), "ITEM_NOT_FOUND")
    plan.require(fields <= {r["字段号"] for r in tasks}, "FIELD_NOT_FOUND")
    results = [route(r, items[r["交件号"]]["允许后缀"], rules, tools, args.role)
               for r in tasks if (not selected or r["交件号"] in selected)
               and (not fields or r["字段号"] in fields)]
    plan.require(results and all(digest(p) == h for p,h in pins), "EMPTY_OR_DRIFT")
    args.out.mkdir(exist_ok=False, parents=True)
    with (args.out / "工具要求.tsv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(RESULT)
        writer.writerows(row for row, _ in results)
    (args.out / "配置.sha256").write_text("".join(h + "  " + p.name + "\n" for p,h in pins)
        + digest(Path(__file__)) + "  task_requirements.py\n"
        + digest(Path(plan.__file__)) + "  delivery_plan.py\n", encoding="utf-8")
    blocked = sum(b for _,b in results)
    print("PLANNING_ONLY", len(results), "fields", blocked, "to resolve. NO_EXECUTION NO_TRANSFER")
    return 2 if blocked else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs=5, type=Path, metavar="TSV", help="目标 分件 来源 字段 工作")
    parser.add_argument("--recorded", type=Path, help="接续时指定原编排目录，两份记录均须匹配")
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--inventory", type=Path, help="每行一个本次可见的 MCP 方法全名")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--item", action="append", help="限指定交件号，可重复")
    choice.add_argument("--field", action="append", help="限单独工作字段，可重复")
    parser.add_argument("--role", help="核对受派岗位，不签发执行权限")
    parser.add_argument("--out", required=True, type=Path)
    try:
        sys.exit(run(parser.parse_args()))
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        sys.exit("BLOCKED " + str(exc))
