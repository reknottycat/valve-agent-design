"""Read-only cross-check of operation cards and native CAM exports.

audit reads a pack, not a CAD session. Pass the independently retained manifest_sha
to detect a replaced pack. Without it only internal consistency is checked.
check_run is the reusable generation/replay adapter for the current single-target
export format. Unsupported formats fail closed. Neither entry grants clearance.
"""
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

import operation_scope
from delivery_scope import digest, keyed, need, path_at, read


REPORT = "CAM/报告/"
CARDS = "工艺/工序卡.tsv"
JOIN = "检验/工序汇合.tsv"
TOOL = "class station type diameter_raw protrusion_raw ineffective_raw description".split()
MACHINE = "version service_pack config type machine machine_id stock".split()
IDENTITY = "set setup index name interface suppressed".split()
NO = "NO_TRANSFER"


def _manifest(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        sha, _, name = line.partition("  ")
        need(operation_scope.SHA.fullmatch(sha) and name and name not in values and
             not Path(name).is_absolute() and ".." not in Path(name).parts and name == Path(name).as_posix(),
             f"CAM_MANIFEST {name}")
        values[name] = sha
    need(values, f"CAM_MANIFEST_EMPTY {path}")
    return values


class _Pack:
    def __init__(self, root, manifest_sha, *, with_report=True):
        self.root = root.resolve()
        top = path_at(self.root, "SHA256SUMS")
        need(manifest_sha is None or digest(top) == manifest_sha, "CAM_MANIFEST_CHANGED")
        self.hashes = _manifest(top)
        if not with_report:
            return
        report = _manifest(self.file(REPORT + "SHA256SUMS"))
        for name, sha in report.items():
            self.file(REPORT + name, sha)
        need({REPORT + name for name in report} ==
             {n for n in self.hashes if n.startswith(REPORT) and n != REPORT + "SHA256SUMS"},
             "CAM_REPORT_INVENTORY")
        originals = keyed(self.table(REPORT + "原件摘要.tsv"), "源目录相对位置")
        prefixes = [n[:-len(CARDS)] for n in originals if n.endswith("/" + CARDS)]
        need(len(prefixes) == 1, "CAM_SOURCE_REVISION")
        prefix = prefixes[0]
        self.revision = prefix.rstrip("/")
        locked = {n[len(prefix):]: v["SHA256"] for n, v in originals.items() if n.startswith(prefix)}
        # Failed WIP exports are retained under the outer lock only, never used as evidence.
        raw = {n for n in self.hashes if n.startswith("CAM/raw/")}
        for extra in raw - locked.keys():
            folder, file = extra.rsplit("/", 1)
            need(file == "as_simulated_mm.stl", f"CAM_RAW_INVENTORY {extra}")
            stl = self.file(extra)
            failure = f"WIP_RESULT False 7 {stl.stat().st_size} {self.hashes[extra]}"
            need(any(r["窗口"] == folder.split("/")[-1] + "/events.tsv" and
                     r["原始记录或状态"] == failure for r in self.table(REPORT + "异常与排除.tsv"))
                 and failure.replace(" ", "\t") in self.file(folder + "/events.tsv").read_text(),
                 f"CAM_WIP_UNBOUND {extra}")
        for name, sha in locked.items():
            self.file(name, sha)

    def file(self, name, expected=None):
        path = path_at(self.root, name)
        need(path == self.root / name and name in self.hashes and
             (expected is None or self.hashes[name] == expected) and digest(path) == self.hashes[name],
             f"CAM_HASH {name}")
        return path

    def table(self, name):
        return read(self.file(name))


def _number(value, label, zero=False):
    try:
        val = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"CAM_NUMBER {label} {value!r}") from exc
    need(math.isfinite(val) and (val >= 0 if zero else val > 0), f"CAM_NUMBER {label} {value!r}")
    return val


def _values(row, names):
    return tuple(row[n] for n in names)


def _raw_operations(plan, operations, tools, features, targets, unmatched, *, isolated):
    """Rebuild actual order, tool identity and uncovered features from raw values."""
    need(len(plan) == len(operations) == len(targets) > 0, "CAM_OPERATION_COUNT")
    stations = {}
    for i, tool in enumerate(tools):
        station = _number(tool["station"], "station")
        need(tool["id"] == str(i) and station.is_integer() and station not in stations and
             all(tool[k].strip() not in ("", "UNREAD", "UNKNOWN") for k in TOOL), "CAM_TOOL_ID")
        for name in ("type", "diameter_raw", "protrusion_raw", "ineffective_raw"):
            _number(tool[name], name, zero=name == "ineffective_raw")
        stations[station] = _values(tool, TOOL)
    by_feature = {(f["setup"], f["feature"]): f for f in features}
    need(len(by_feature) == len(features) and all(f["feature"].strip() and f["suppressed"] == "False"
                                                  for f in features), "CAM_FEATURE_KEY")
    seen, covered, used = set(), set(), set()
    rows = []
    group, index = "-1", 0
    for planned, op, target in zip(plan, operations, targets):
        if not rows or op["set"] != group:
            group, index = str(int(group) + 1), 0
        key = group, str(index)
        need((op["set"], op["index"]) == key and _values(op, IDENTITY) == _values(planned, IDENTITY)
             and op["suppressed"] == "False" and all(op[k].strip() for k in IDENTITY),
             f"CAM_OPERATION_ORDER {key}")
        index += 1
        station = _number(op["station"], "station")
        need(stations.get(station) == _values(op, TOOL), f"CAM_TOOL_MISMATCH {key}")
        used.add(station)
        feature = group, target["feature"]
        attrs = "interface kind suppressed".split()
        need((target["set"], target["operation"]) == key and op["name"] == target["op_name"]
             and target["target_index"] == "0" and op["targets"] == "1" and feature in by_feature
             and _values(target, attrs) == _values(by_feature[feature], attrs), f"CAM_TARGET {key}")
        seen.add(feature)
        length = _number(op["length_raw"], f"{key} length_raw", zero=isolated)
        _number(op["time_raw"], f"{key} time_raw", zero=not length)
        need(op["state"] == ("POSITIVE" if length else "NO_PATH"), f"CAM_PATH_STATE {key}")
        if length:
            covered.add(feature)
        rows.append(dict(op, 关联特征=feature[1]))
    need(used == stations.keys() and seen == by_feature.keys(), "CAM_UNBOUND_TOOL_OR_FEATURE")
    need([f for k, f in by_feature.items() if k not in covered] == unmatched and
         (isolated or not unmatched), "CAM_UNMATCHED")
    return rows


def _one(rows, name):
    need(len(rows) == 1, f"CAM_SINGLE_ROW {name}")
    return rows[0]


def _shape(values):
    need(len(values) == 3, "CAM_SHAPE_COLUMNS")
    result = tuple(_number(v, "shape") for v in values)
    need(result[2].is_integer(), "CAM_FACE_COUNT")
    return result


def _same_readback(before, after):
    # Existing exporter's save guard, not a design tolerance.
    return max(abs(x - y) for x, y in zip(before, after)) < 1e-4


def _events(pack, folder, result, machine, counts, before_shape):
    with pack.file(folder + "events.tsv").open(encoding="utf-8-sig", newline="") as stream:
        events = list(csv.reader(stream, delimiter="\t"))
    need(all(len(e) >= 2 for e in events), f"CAM_EVENTS {folder}")
    times = [_number(e[0], "event time") for e in events]
    required = ["COPY", "MACHINE"]
    if result["mode"] == "generate":
        required += ["ActiveDocGOP", "ActiveDocGTP"]
    required += ["OP_READBACK", "PATH_COUNTS"]
    if result["mode"] == "play":
        required += ["ActiveDocLaunchSimulation", "FRAME", "ActiveDocPlaySimulation",
                     "FRAME", "FRAME", "FRAME", "ActiveDocCloseSimulation"]
    elif result["saved"] == "1":
        required += ["SAVED"]
    log = {e[1]: e[2:] for e in events}
    need(times == sorted(times) and [e[1] for e in events if e[1] in required] == required
         and log["COPY"] == [result["part"], result["source_sha"]]
         and log["MACHINE"][:3] == [machine[k] for k in ("config", "machine", "machine_id")]
         and _same_readback(before_shape, _shape(log["MACHINE"][3:]))
         and log["PATH_COUNTS"] == [counts[k] for k in ("operations", "positive", "tools", "unknown_tool", "uncovered")]
         and ("SAVED" not in required or log["SAVED"] == ["True", "0", "0", result["saved_sha"]]),
         f"CAM_EVENT_SEQUENCE {folder}")
    if result["mode"] == "play":
        frames = pack.table(folder + "frames.tsv")
        need([r["key"] for r in frames] == ["before", "after", "after2", "diff"] and
             [[r[k] for k in ("key", "width", "height", "pixel_sha256")] for r in frames]
             == [e[2:] for e in events if e[1] == "FRAME"], "CAM_FRAME_ORDER")
        for frame in frames:
            need(frame["file"] == frame["key"] + ".bmp", "CAM_FRAME_NAME")
            pack.file(folder + frame["file"], frame["sha256"])
        before, after, repeat, diff = [f["sha256"] for f in frames]
        need(before != after == repeat != diff, "CAM_FRAME_CHANGE")
    return log.get("WIP_RESULT", [])


def _check_pair(pack, base, generate, play, code, part, source_sha, copy_sha, *, isolated=False):
    need(source_sha != copy_sha and operation_scope.SHA.fullmatch(source_sha or "") and
         operation_scope.SHA.fullmatch(copy_sha or ""), "CAM_MODEL_PIN")
    need(generate != play and all(n and Path(n).name == n and n not in (".", "..")
                                  for n in (generate, play, part)), "CAM_DIRECTORY")
    pack.file("CAD/" + part, source_sha)
    gen, replay = [base + "/" + n + "/" for n in (generate, play)]
    for name in ("generated", "tools", "targets", "features", "unmatched", "machine"):
        filename = name + ".tsv"
        pack.file(replay + filename, digest(pack.file(gen + filename)))
    machine = _one(pack.table(gen + "machine.tsv"), "machine")
    need(all(machine[k].strip() and machine[k] not in ("UNREAD", "UNKNOWN") for k in MACHINE),
         "CAM_MACHINE")
    shape = pack.table(gen + "shape.tsv")
    need([r["point"] for r in shape] == ["source_copy", "after"], "CAM_SHAPE_ORDER")
    before, after = [_shape(_values(r, ("mm3", "mm2", "faces"))) for r in shape]
    need(_same_readback(before, after) != isolated, f"CAM_SHAPE_DRIFT {gen}")
    features, tools = (pack.table(gen + name + ".tsv") for name in ("features", "tools"))
    with pack.file(gen + "unmatched.tsv").open(encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream, delimiter="\t")
        unmatched = list(table)
        need(table.fieldnames == list(features[0]), "CAM_UNMATCHED_COLUMNS")
    rows = _raw_operations(pack.table(gen + "plan.tsv"), pack.table(gen + "generated.tsv"), tools,
                           features, pack.table(gen + "targets.tsv"), unmatched, isolated=isolated)
    positive = sum(r["state"] == "POSITIVE" for r in rows)
    counts = dict(operations=str(len(rows)), features=str(len(features)), tools=str(len(tools)),
                  positive=str(positive), missing_path=str(len(rows) - positive), unknown_tool="0",
                  uncovered=str(len(unmatched)))
    for folder, mode in ((gen, "generate"), (replay, "play")):
        pack.file(folder + part, copy_sha)
        result = _one(pack.table(folder + "result.tsv"), folder)
        save = mode == "generate" and not isolated
        expected = dict(counts, code=code, mode=mode, part=part, release=NO, issues="0",
                        source_sha=source_sha if mode == "generate" else copy_sha,
                        saved_sha=copy_sha if save else "", saved=str(int(save)),
                        planned=counts["operations"] if mode == "generate" else "0",
                        closed="0" if isolated and mode == "generate" else "1",
                        status=("PLAY_CHANGED_STABLE_DIFF_CAPTURE_ONLY" if mode == "play" else
                                "PRESERVE_OR_CHECK" if isolated else "OBSERVED_PATHS_ONLY"))
        need(expected.items() <= result.items(), f"CAM_RESULT {folder}")
        wip = _events(pack, folder, result, machine, counts, before)
    return rows, counts, machine, wip


def check_run(root: Path, *, manifest_sha, generate, play, code, part, source_sha, copy_sha,
              expected_machine, expected_tools_sha):
    """Validate a future same-format pack against separately supplied execution inputs.

    The caller provides the approved source, expected saved copy, machine.tsv row
    and tools.tsv digest. A matching export only establishes readback consistency.
    """
    need(operation_scope.SHA.fullmatch(manifest_sha or "") and
         operation_scope.SHA.fullmatch(expected_tools_sha or ""), "CAM_RUN_PIN")
    pack = _Pack(root, manifest_sha, with_report=False)
    rows, _, machine, wip = _check_pair(pack, "CAM/raw", generate, play, code, part, source_sha, copy_sha)
    need(machine == expected_machine, "CAM_MACHINE_REVISION")
    pack.file(f"CAM/raw/{generate}/tools.tsv", expected_tools_sha)
    note = "WIP_RESULT " + " ".join(wip) if wip else "WIP_UNVERIFIED"
    return [dict(r, boundary=NO, status="HOLD", issues=note) for r in rows]


def _quarantine(pack, cards, review):
    """Adapter for the isolated slot diagnostic. Its tokens never enter the candidate pool."""
    base = "CAM/隔离"
    files = [n for n in pack.hashes if n.startswith(base + "/") and n.endswith("/result.tsv")]
    results = [_one(pack.table(n), n) for n in files]
    if not results:
        need(not any("隔离" in r["同件证据"] for r in review.values()), "CAM_QUARANTINE_MISSING")
        return {}, {}
    modes = {r["mode"]: n.split("/")[2] for r, n in zip(results, files)}
    need(len(results) == 2 and modes.keys() == {"generate", "play"}, "CAM_QUARANTINE_PAIR")
    gen, replay = modes["generate"], modes["play"]
    code = results[0]["code"]
    related = [r for r in review.values() if r["位号"] == code]
    need(related and all("隔离" in r["同件证据"] and not r["候选操作键"] for r in related),
         "CAM_QUARANTINE_REUSED")
    card = cards[related[0]["工序键"]]
    copy = related[0]["CAM副本SHA256"]
    rows, counts, machine, _ = _check_pair(pack, base, gen, replay, code, card["模型"], card["模型SHA256"],
                                            copy, isolated=True)
    table = pack.table(f"{REPORT}隔离{code}逐操作.tsv")
    fields = "setup index name 关联特征 state length_raw time_raw station class diameter_raw protrusion_raw".split()
    names = "组 组内原始索引 操作 目标特征 读回判定 长度原值 时间原值 站号 工具类 直径原值 伸出原值".split()
    need([dict(zip(names, _values(r, fields)), 刀具匹配="唯一", 状态="隔离", 传值=NO)
          for r in rows] == table, "CAM_QUARANTINE_REPORT")
    slots = keyed(pack.table(base + "/六槽对照.tsv"), "特征")
    query = keyed([q for q in pack.table(f"{base}/query2/{code.lower()}_features.tsv")
                   if q["scope"] == "UNMATCHED"], "feature")
    need(slots.keys() == query.keys() == {r["feature"] for r in pack.table(f"{base}/{gen}/unmatched.tsv")},
         "CAM_SLOT_INVENTORY")
    diagnostics = defaultdict(list)
    for feature, s in slots.items():
        q, key = query[feature], s["工序"]
        subset = [r for r in rows if r["关联特征"] == feature and r["set"] == s["组号"]]
        need(key in review and review[key]["位号"] == code and review[key]["核销类别"] == "隔离不计"
             and base + "/六槽对照.tsv" in review[key]["证据路径"]
             and q["part_sha"] == copy and q["release"] == s["传值"] == NO and q["setup"] == s["组号"]
             and [r["index"] for r in subset] == s["空操作索引"].split(",")
             and all(r["state"] == "NO_PATH" and float(r["diameter_raw"]) == _number(s["刀径原值"], feature)
                     for r in subset), f"CAM_SLOT_MISMATCH {feature}")
        diagnostics[key].extend(f"{gen}/{r['set']}/{r['index']}" for r in subset)
    label = f"隔离诊断 {counts['operations']} 项，{counts['missing_path']} 条零长度，{counts['uncovered']} 项未匹配"
    return {code: (machine, label)}, diagnostics


def _pairs(pack, cards, review):
    summaries = keyed(pack.table(REPORT + "逐件汇总.tsv"), "位号")
    need(summaries.keys() == {r["位号"] for r in review.values() if r["同件证据"] == "同件配对回放"},
         "CAM_PAIR_INVENTORY")
    report, pairs, raw = [], {}, set()
    checks = keyed(pack.table(REPORT + "读回核查.tsv"), "folder")
    pending = Counter(c["位号"] for c in cards.values() if c["CAM要求"] in {"需核刀路", "专项验证"})
    for code, s in summaries.items():
        gen, replay = s["生成目录"], s["回放目录"]
        need(not raw.intersection((gen, replay)) and s["传值"] == NO, f"CAM_DIRECTORY_OWNER {code}")
        raw.update((gen, replay))
        ops, counts, machine, wip = _check_pair(pack, "CAM/raw", gen, replay, code, s["源文件"],
                                                s["源SHA256"], s["CAM副本SHA256"])
        expected = _values(counts, ("features", "operations", "positive", "tools", "uncovered"))
        for folder, mode, link in ((gen, "generate", replay), (replay, "play", gen)):
            r = checks[folder]
            need(_values(r, ("code", "mode", "link")) == (code, mode, link)
                 and _values(r, ("features", "operations", "positive", "tools")) == expected[:4],
                 f"CAM_READBACK {folder}")
        need(s["待核工序数"] == str(pending[code]) and
             _values(s, ("特征", "操作", "正长度", "刀具", "未匹配")) == expected and
             s["生成状态"] == "OBSERVED_PATHS_ONLY" and s["回放状态"] == "PLAY_CHANGED_STABLE_DIFF_CAPTURE_ONLY"
             and s["在制件导出"] == (" ".join(wip[:2]) + "，不采信" if wip else "未取证"),
             f"CAM_SUMMARY {code}")
        for key, card in cards.items():
            if card["位号"] == code:
                need((card["模型"], card["模型SHA256"], card["图号"], review[key]["CAM副本SHA256"]) ==
                     _values(s, ("源文件", "源SHA256", "图号", "CAM副本SHA256"))
                     and review[key]["同件证据"] == "同件配对回放", f"CAM_PART_IDENTITY {key}")
                if review[key]["候选操作键"]:
                    prefix = pack.revision + "/CAM/raw/"
                    evidence = {p.strip() for p in review[key]["证据路径"].split("|")}
                    for rel in (gen + "/generated.tsv", gen + "/targets.tsv", replay + "/result.tsv"):
                        need(any(p == "CAM/raw/" + rel or p == prefix + rel or p.endswith("/" + prefix + rel)
                                 for p in evidence), f"CAM_WRONG_REVISION {key} {rel}")
        report.extend(dict(op, 位号=code, 生成目录=gen, 回放目录=replay, 传值=NO) for op in ops)
        pairs[code] = ({f"{gen}/{o['set']}/{o['index']}": o for o in ops}, machine, s["在制件导出"])
    need(checks.keys() == raw == {n.split("/")[2] for n in pack.hashes if n.startswith("CAM/raw/")},
         "CAM_EXTRA_RUN")
    need(report == pack.table(REPORT + "逐操作与刀具.tsv"), "CAM_REPORT_ORDER_OR_CONTENT")
    return pairs


def _plan(pack, cards, review):
    pending = [c for c in cards.values() if c["CAM要求"] in {"需核刀路", "专项验证"}]
    need(pending == pack.table("工艺/待核CAM.tsv"), "CAM_PENDING_ORDER")
    report = pack.table(REPORT + "工序对照.tsv")
    need(len(pending) == len(report), "CAM_CARD_SCOPE")
    for card, item in zip(pending, report):
        name = card["工序键"]
        source = review[name]["同件证据"]
        category = ("同件回放" if source == "同件配对回放" else "隔离拒绝" if "隔离" in source
                    else "历史件" if "旧件" in source else "无本轮记录")
        need(all(item[k] == card[k] for k in ("工序键", "位号", "工序", "CAM要求", "余料与目标", "验证要求"))
             and item["源模型SHA256"] == card["模型SHA256"] and item["同件证据"] == category
             and item["处置"] == "HOLD" and item["传值"] == NO, f"CAM_CARD_COMPARE {name}")
    seen = {}
    for name, card in cards.items():
        pack.file("CAD/" + card["模型"], card["模型SHA256"])
        if card["前序"] != "起点":
            need(all(seen.get(k) == card["位号"] for k in card["前序"].split(" 或 ")),
                 f"CAM_PREDECESSOR {name}")
        seen[name] = card["位号"]


def _bind(action, row, pairs, shared, quarantine, diagnostics):
    key, part = action["id"], action["part"]
    tokens = row["候选操作键"].split("|") if row["候选操作键"] else []
    conflicts = [t for t in tokens if shared[t] > 1]
    issues = [row["未覆盖或冲突"]]
    actual, machine = [], {}
    if tokens:
        need(part in pairs, f"CAM_NO_RUN {key}")
        ops, machine, wip = pairs[part]
        ordered = [t for t in ops if t in tokens]
        need(len(ordered) == len(tokens), f"CAM_BORROWED_OR_MISSING {key}")
        need({ops[t]["关联特征"] for t in tokens} == {s.strip() for s in row["特征线索"].split("|")},
             f"CAM_WRONG_FEATURE {key}")
        if conflicts:
            issues.append("同件共享候选，不能重复核销")
        if tokens != ordered:
            issues.append("候选列序与生成顺序不同，待核工艺次序")
        for token in ordered:
            op = ops[token]
            actual.append(f"{token} {op['name']}→{op['关联特征']} {op['class']} 站{op['station']} "
                          f"刀径{op['diameter_raw']} 伸出{op['protrusion_raw']} 路径{op['length_raw']}（原值）")
        issues.append(f"毛坯 {machine['stock']}，在制件导出{wip}。未证明装夹、余料或全程防碰撞")
    elif part in quarantine:
        machine, label = quarantine[part]
        actual.append(label)
        if key in diagnostics:
            actual.append(f"{len(diagnostics[key])} 条零长度 " + "、".join(diagnostics[key]))
    return dict(action, issues=" ".join(issues), candidates=row["候选操作键"], actual=" | ".join(actual),
                machine=" / ".join(machine[k] for k in MACHINE) if machine else "",
                source_sha=row["模型SHA256"], copy_sha=row["CAM副本SHA256"],
                shared="|".join(conflicts), evidence=row["证据路径"])


def audit(root: Path, *, manifest_sha=None) -> list[dict]:
    """One unresolved row per card. Structural contradictions abort the audit."""
    try:
        pack = _Pack(root, manifest_sha)
        actions = operation_scope.audit(pack.file(CARDS), pack.file(JOIN), pack.hashes[CARDS], pack.hashes[JOIN])
        cards, review = (keyed(pack.table(name), "工序键") for name in (CARDS, JOIN))
        _plan(pack, cards, review)
        pairs = _pairs(pack, cards, review)
        quarantine, diagnostics = _quarantine(pack, cards, review)
        refs = Counter(t for r in review.values() for t in r["候选操作键"].split("|") if t)
        return [_bind(a, review[a["id"]], pairs, refs, quarantine, diagnostics) for a in actions]
    except (KeyError, OSError, csv.Error, IndexError) as exc:
        raise ValueError(f"CAM_EVIDENCE {exc}") from exc


def read_turn_setup(path, *, code, part, copy_sha, techdb_sha, machine, log_sha):
    """Validate the isolated saved turning setup reader, never a generated path.

    The native log's exit marker alone is insufficient. Verify the saved
    part identity, configuration, active database on both sides of the read,
    continuous feature index, and every station that was actually returned.
    """
    import ast

    need(all(operation_scope.SHA.fullmatch(h or "") for h in (copy_sha,techdb_sha,log_sha))
         and not path.is_symlink() and digest(path)==log_sha, "CAM_SETUP_PIN")
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    need(lines[-2:]==["UNIT_END CAM","END"] and
         not any(x.startswith(("TOOL_UNREAD","Traceback","UNRESOLVED","OP_ABNORMAL",
                               "RESOURCE STOP","ERROR","APPLICATION_ERROR")) for x in lines),
         "CAM_SETUP_INCOMPLETE")

    def one(tag):
        return _one([x for x in lines if x.startswith(tag+" ")],tag)

    pins=[i for i,x in enumerate(lines) if x.startswith("DB_PIN ")]
    need(len(pins)==2 and all(lines[i]=="DB_PIN "+techdb_sha for i in pins), "CAM_TECHDB_CHANGED")
    need(one("COPY")==f"COPY {code} {part} {copy_sha}" and one("OPEN")==f"OPEN {part} 0 0"
         and one("RECHECK")==f"RECHECK {code} {copy_sha} experimental {copy_sha}"
         and one("REOPEN_MACHINE")==f"REOPEN_MACHINE 3 ICWTurnMachine {machine}", "CAM_SAVED_IDENTITY")
    need(pins[0] < lines.index(one("OPEN")) < lines.index(one("REOPEN_MACHINE"))
         < lines.index(one("RECHECK")) < pins[1], "CAM_SETUP_SEQUENCE")
    first=lines.index(one("REOPEN_MACHINE"))
    last=lines.index(one("RECHECK"))
    count=int(one("STATIONS").split()[1])
    tools, sizes, segments, features = {}, {}, {}, {}
    for i,line in enumerate(lines):
        tag=line.split(" ",1)[0]
        if tag not in {"FEATURE","SEGS","SEGMENT","TOOL"}:
            continue
        need(first < i < last, "CAM_UNBOUND_SETUP")
        if tag=="TOOL":
            fields=line.split(maxsplit=6)
            need(len(fields)==7 and int(fields[1])==len(tools),"CAM_BAD_STATION")
            station=float(fields[3])
            need(station.is_integer() and 1<=station<=count and station not in tools and
                 math.isfinite(float(fields[5])) and float(fields[5])>=0, "CAM_BAD_STATION")
            tools[int(station)]=line
            continue
        _,setup,feature,payload=line.split(maxsplit=3)
        key=(int(setup),int(feature))
        if tag=="FEATURE":
            need(key not in features and payload.startswith("ICWTurnFeature ")
                 and payload.endswith(" False"), "CAM_TURN_FEATURE")
            features[key]=payload
        elif tag=="SEGS":
            need(key in features and key not in sizes, "CAM_SEGMENT_ORDER")
            sizes[key]=int(payload.split()[0])
            segments[key]=[]
        else:
            index,pair=payload.split(" ",1)
            need(key in sizes and int(index)==len(segments[key]), "CAM_SEGMENT_INDEX")
            endpoints=ast.literal_eval("["+pair.replace(") (","),(")+"]")
            need(len(endpoints)==2 and all(isinstance(p,tuple) and len(p)==3 and
                 all(type(v) in (float,int) and math.isfinite(v) for v in p) for p in endpoints),
                 "CAM_COORDINATES")
            segments[key].append(tuple(endpoints))
    need(features and tools and features.keys()==sizes.keys() and
         all(n==len(segments[k]) and n>0 for k,n in sizes.items()), "CAM_SETUP_COVERAGE")
    return dict(features=features,segments=segments,tools=tools,status="SETUP_ONLY",boundary=NO)
