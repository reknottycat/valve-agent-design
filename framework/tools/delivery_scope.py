"""Cross-check a review delivery against its BOM, native assets and process evidence.

Scope only. No engineering approval is issued. Optional evidence modules are
required when declared by the independent plan. All paths are relative to the pack.
"""
import csv
import hashlib
from collections import Counter
from pathlib import Path


def need(test, reason):
    if not test:
        raise ValueError("DELIVERY_SCOPE " + str(reason))


def path_at(base, rel):
    path = (base / rel).resolve()
    need(not Path(rel).is_absolute() and base in path.parents and path.is_file()
         and path.stat().st_size > 0, f"missing or external file {rel}")
    return path


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(f.read()).hexdigest()


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f, delimiter="\t")
        items = list(r)
        need(items and len(r.fieldnames) == len(set(r.fieldnames))
             and all(None not in x and None not in x.values() for x in items), f"invalid table {path.name}")
        return items


def keyed(rows, name):
    out = {x[name]: x for x in rows}
    need(len(out) == len(rows) and all(k.strip() and k == k.strip() for k in out), f"duplicate or blank {name}")
    return out


def reconcile(bom, routes, drawings, assets, refs, cards, revision):
    """Join independent inventories. Missing parts may not disappear with their operations."""
    need(bom.keys() == routes.keys() == refs.keys(), "BOM_ROUTE_MISMATCH")
    need(drawings.keys() == assets.keys() and bom.keys() <= drawings.keys(), "DRAWING_MISMATCH")
    need(revision.strip(), "EMPTY_VERSION")
    for code, d in drawings.items():
        a = assets[code]
        need(d["版本"] == revision and d["原模引用"] == a["直接引用"]
             and d["图样文件"] == a["工程图"] and d["单页PDF_SHA256"] == a["预览SHA256"],
             f"{code} DRAWING_VERSION")
    counts = Counter()
    for code, part in bom.items():
        route, d, a, ref = routes[code], drawings[code], assets[code], refs[code]
        need(all(part[f] == route[f] and part[f].strip() for f in
                 ("名称", "单台件数", "闭位引用", "开位引用")) and int(part["单台件数"]) > 0, f"{code} BOM")
        need(d["原模引用"] in (part["闭位引用"], part["开位引用"])
             and (route["图号"], route["版本"], route["模型SHA256"], route["图纸SHA256"]) ==
             (d["图号"], revision, a["模型SHA256"], a["工程图SHA256"]), f"{code} STALE_MODEL")
        for label, src in (("来源版本", "版本"), ("来源STEP_SHA256", "STEP_SHA256"),
                           ("工序或到货次序", "工序或到货次序"), ("卡号", "卡号"), ("分工候选", "分工候选")):
            need(route[label] == ref[src] and route[label].strip(), f"{code} REFERENCE {label}")
        need(all(route[f].strip() for f in ("本版工序与复核", "交检与退回", "变更与复用", "证据", "最少补证")),
             f"{code} OPEN_ACTION_MISSING")
        need(route["状态"] == part["签审"] == "HOLD" and route["传值"] == "NO_TRANSFER",
             f"{code} REVIEW_ONLY")
        kind, status = route["路线类别"], route["CAM状态"]
        need(status in {"自制": ("未覆盖", "局部回放"), "外购": ("外购待核",),
                        "未决": ("路线未定",)}.get(kind, ()), f"{code} UNPROVEN_CLAIM")
        counts[kind] += 1
        counts["工件"] += int(part["单台件数"])
        counts["回放"] += int(status == "局部回放")
        for key in route["卡号"].split("/"):
            need(key in cards and cards[key]["版本"] == ref["版本"]
                 and cards[key]["传值"] == "NO_TRANSFER", f"{code} CARD {key}")
            counts["关联"] += 1
    return counts


def audit(root, plan, revision):
    root = root.resolve()
    def index(rel, name):
        return keyed(read(path_at(root, rel)), name)
    # Require an independently retained input list. Do not rebuild it from the proposed pack.
    inputs = keyed(read(plan), "文件")
    for rel, binding in inputs.items():
        need(len(binding["SHA256"]) == 64 and digest(path_at(root, rel)) == binding["SHA256"],
             f"EVIDENCE_CHANGED {rel}")
    for rel in ("整机明细.tsv", "图纸目录.tsv", "复核/图模对照.tsv",
                "审查/历史工艺/逐件工艺路线.tsv", "审查/历史工艺/工序卡.tsv"):
        need(rel in inputs, "UNBOUND " + rel)
    bom = index("整机明细.tsv", "位号")
    routes = index("审查/逐件工艺与CAM.tsv", "位号")
    ds = index("图纸目录.tsv", "简号")
    assets = index("复核/图模对照.tsv", "图纸代号")
    previous = index("审查/历史工艺/逐件工艺路线.tsv", "件号")
    cards = index("审查/历史工艺/工序卡.tsv", "卡号")
    stats = reconcile(bom, routes, ds, assets, previous, cards, revision)
    import revision_links as links
    # Preserve the one frozen pre-link inventory as a historical replay only.
    if (digest(plan) == "0a225334eeff128ac915a0713ad74e2c3a9e163efdf043fa0de194f160f8075d"
            and not any((root/k).exists() for k in (links.PLAN, links.REFS, "functional-plan.tsv", "functional-reviews.tsv"))):
        print("LEGACY_INVENTORY_ONLY NO_REFERENCE_PROOF HOLD NO_TRANSFER")
    else:
        links.audit(root, revision, bom=bom, assets=assets, pins=inputs)
        import functional_links as fl
        need(fl.PLAN in inputs, "MISSING_INDEPENDENT_FUNCTIONAL_PLAN")
        fl.check(root, revision, pins=inputs, bom=bom)
    for d, row in assets.items():
        for prefix, key in (("CAD/", "直接引用"), ("CAD/", "工程图"), ("图纸/", "预览")):
            file = path_at(root, prefix + row[key])
            need(digest(file) == row[("模型" if key == "直接引用" else key) + "SHA256"], f"{d} FILE {key}")
        path_at(root, "交换/" + d + ".dwg")
    for part in bom.values():
        for k in ("开位引用", "闭位引用"):
            path_at(root, "CAD/" + part[k])
    partial = {code for code, row in routes.items() if row["CAM状态"] == "局部回放"}
    witnessed = {x["局部回放件号"] for x in inputs.values() if x["局部回放件号"]}
    need(partial == witnessed, "REPLAY_BINDING")
    need("审查/逐件工艺与CAM.tsv" in inputs, "ROUTE_SCOPE_UNBOUND")
    joint = ("复核/联合判据.tsv", "复核/特征界限.tsv")
    if any(rel in inputs or (root / rel).exists() for rel in joint):
        need(all(rel in inputs for rel in joint), "FIT_SCOPE_UNBOUND")
        check_fits(root / joint[0], root / joint[1], revision)
    print("INVENTORY_ONLY", revision, len(bom), "codes", len(ds), "sheets", dict(stats),
          "HOLD NO_TRANSFER")
    return 0


def fit_limits(requirements, features, revision):
    """Bound independent linear stacks on the finished sizes. Never certify a product."""
    from fractions import Fraction
    import re

    def value(s):
        need(re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,12})?", s), "BAD_FIT_VALUE")
        return Fraction(s)

    def bounds(row):
        lo, hi = value(row["下限"]), value(row["上限"])
        need(lo <= hi, "FIT_RANGE")
        return lo, hi

    need(revision.strip() and features and requirements, "MISSING_FIT_SCOPE")
    measured = keyed(features, "特征")
    for f, row in measured.items():
        need(row["批版"] == revision and row["单位"] in {"mm", "μm"}
             and row["定位"].strip() not in {"", "-", "待定"}, f"FIT_SOURCE {f}")
        bounds(row)
    results = {}
    for code, limit in keyed(requirements, "问题").items():
        target = bounds(limit)
        need(limit["依据"].strip() not in {"", "-", "待定"}, "FIT_BASIS")
        lo = hi = 0
        seen = set()
        for term in limit["线性组合"].split():
            parts = term.split("*")
            need(len(parts) == 2, "BAD_FIT_TERM")
            coef, name = value(parts[0]), parts[1]
            need(coef and name in measured and name not in seen, f"FIT_TERM {code} {name}")
            seen.add(name)
            row = measured[name]
            need(row["单位"] == limit["单位"], f"FIT_UNIT {name}")
            a, b = bounds(row)
            lo += coef * (a if coef > 0 else b)
            hi += coef * (b if coef > 0 else a)
        need(len(seen) >= 2, f"FIT_TERMS {code}")
        results[code] = lo, hi, target[0] <= lo and hi <= target[1]
    return results


def check_fits(requirements, features, revision):
    results = fit_limits(read(requirements), read(features), revision)
    for key, (a, b, ok) in results.items():
        print(key, a, b, "IN_RANGE" if ok else "OUT_OF_RANGE")
    need(all(ok for _, _, ok in results.values()), "FIT_REWORK HOLD NO_TRANSFER")
    print("LINEAR_DIMENSIONS_ONLY", revision, len(results), "HOLD NO_TRANSFER")
    return 0
