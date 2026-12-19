"""Evidence for a *rejected* WF first draft. No CLI, approval or research path.

Compare exact decimal values in the same unit. Only the pinned quantity reviewer
performs arithmetic, on a private copy without the author's optional mappings.
"""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import quantity_review as q
from research_preflight import (row_revision, scope_issue, scoped_values, source_index,
                                subject, unsupported, warnings)

VERSION = "blocked-quantity-v1.1"
RECOVERY = {
    "TEXT_FORMAT": "回查原句中的数位、记号、单位和对象，核实是否只是格式差异。",
    "TABLE_CELL": "核对原表列名、读数行、版次、样件和单位。原表格值不证明作者的物理解释。",
    "DERIVED": "回查同组输入行、方法、基准和误差，另留独立复算。数值相等不证明推导成立。",
    "AMBIGUOUS": "逐个排除同值异义、不同组及不同运算，保留足以唯一定位的证据。",
    "UNRESOLVED": "补同版原始依据或经独立核对的计算过程。检查单位、符号、舍入和基准。",
}


def digest(raw):
    return sha256(raw).hexdigest()


def render(cols, rows):
    stream = StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(cols.split() + ["status", "boundary"])
    writer.writerows([*r, "BLOCKED", "NO_TRANSFER"] for r in rows)
    return stream.getvalue().encode()


def missing(source, draft):
    """Use exactly the existing gate. Never guess what a lexical warning refers to."""
    known = source_index(source)
    for line, text in enumerate(draft.splitlines()[1:], 2):
        node, _, _, anchor, claim = text.split("\t")
        start = len(text) - len(claim)
        for _, m, scope in unsupported(known, claim, anchor):
            yield line, node, start + m.start() + 1, start + m.end(), scope, m


def candidates(source, supplied, reports):
    for line, hit, scope in scoped_values(source, source=True):
        yield (*hit.groups(), scope, "TEXT_FORMAT", "main.md", line, hit.start()+1, "-", "-", "literal", "-")
    counts = Counter(q.label(path.name) for path, _ in supplied)
    for path, data in supplied:
        if path.suffix.lower() != ".tsv" or counts[q.label(path.name)] != 1:
            continue
        try:
            names, rows = q.read_table(data)
        except (ValueError, csv.Error):
            continue
        for col in names:
            unit = q.initial_unit(col)
            if not unit:
                continue
            for line, row in enumerate(rows, 2):
                group = " | ".join(k+"="+row[k] for k in names if q.label(k) in q.GROUP)
                axes = [row[k] for k in names if q.label(k) in q.AXIS]
                yield (row[col], unit, (row_revision(row.items()),subject(col)), "TABLE_CELL",
                       path.name, line, col, group or "-",
                       axes[0] if len(axes)==1 else "-", "raw", "HEADER_UNIT_ONLY")
    for name in ("quantity-auto-points.tsv", "quantity-auto-summary.tsv"):
        for n, row in enumerate(csv.DictReader(StringIO(reports.get(name, "")), delimiter="\t"), 2):
            op = row["operator"]
            fields_in_group = [s.partition("=")[::2] for s in row["series"].split(" | ")]
            rev = row_revision(fields_in_group)
            topic = "increment" if op == "difference" else subject(row["column"])
            if "row" in row:
                fields = ["deviation","min_abs","max_abs"]
                if op in {"difference","from_origin","segment_sum","accumulated"}:
                    fields.append("value")
                sample = row["sample"]
            else:
                if int(row["n"]) < 2 or op not in {"direct","interval","difference"}:
                    continue
                fields = ["mean"]
                sample = row["start"]+".."+row["end"]
                op += "."+row["segment"]
            for field in fields:
                if row[field] != "-":
                    yield (row[field], row["unit"], (rev, topic), "DERIVED", row["source"], row.get("row","-"),
                           row["column"], row["series"], sample, op+"."+field, f"{name}#{n}")


def compare(source, draft, originals, reports):
    claims = list(missing(source, draft))
    buckets = defaultdict(list)
    wanted = set()
    for *_, hit in claims:
        try:
            wanted.add(q.num(hit[1]).copy_abs())
        except ValueError:
            pass  # Retain the original lexical token even outside the arithmetic domain.
    for value, unit, *ref in candidates(source, originals, reports):
        try:
            number = q.num(value)
        except ValueError:
            continue
        if number.copy_abs() in wanted:
            buckets[number.copy_abs()].append((number, unit, value, *ref))
    issues, matches = [], []
    for i, (line, node, first, last, scope, hit) in enumerate(claims, 1):
        key = "Q"+str(i)
        try:
            number = q.num(hit[1])
            related = buckets[number.copy_abs()]
        except ValueError:
            related = ()
        found = []
        seen = Counter()
        for x, unit, value, actual, kind, *ref in related:
            state = ("DIFFERENT_UNIT" if q.unit(unit) != q.unit(hit[2]) else
                     "OPPOSITE_SIGN" if x != number else scope_issue(scope, actual) or "POSSIBLE")
            if state == "POSSIBLE":
                found.append(kind)
            seen[state] += 1
            if seen[state] <= 12:  # Count all hits, retain bounded examples of each class.
                matches.append((key, state, kind, value, unit, *ref, *actual))
        verdict = "UNRESOLVED" if not found else found[0] if len(found)==1 else "AMBIGUOUS"
        issues.append((key, node, line, 5, "claim", first, last, hit[0], verdict, len(found),
                       seen["OPPOSITE_SIGN"], seen["DIFFERENT_UNIT"], RECOVERY[verdict], *scope))
    return {
        "issues.tsv": render("id node line field_no field column_start column_end literal possible_source "
                             "match_count opposite_sign other_unit recovery claim_revision claim_quantity", issues),
        "matches.tsv": render("id relation kind value unit source row field group sample expression check "
                              "source_revision source_quantity", matches),
    }


def inspect(folder, parse, expected_draft, validate):
    case = folder/"case"
    raw, draft = (case/"main.md").read_bytes(), (case/"first.tsv").read_bytes()
    if digest(draft) != expected_draft or not any(
            line == digest(raw)+"  case/main.md" for line in (folder/"start.sha256").read_text().splitlines()):
        raise ValueError("PREFLIGHT_INPUT_DRIFT")
    source, text = raw.decode(), draft.decode()
    flags = warnings(source, text, True)
    if not flags or any(reason != "UNSOURCED_QUANTITY" for _, reason in flags):
        return
    validate(folder,"first")  # Invalid question or precommitted trial tables are not numeric-only failures.
    supplied = list(parse(source))
    base = folder/"preflight-blocked"
    if base.is_symlink():
        raise ValueError("REDIRECTED_PREFLIGHT_DIRECTORY")
    base.mkdir(exist_ok=True)
    path = base/expected_draft
    with TemporaryDirectory(dir=base) as tmp:
        staged = Path(tmp)/"snapshot"
        staged.mkdir()
        inputs = {"first.tsv": draft, "main.md": raw}
        for name in ("implementation.sha256","quantity.sha256","start.sha256"):
            inputs[name] = (folder/name).read_bytes()
        for name, data in inputs.items():
            (staged/name).write_bytes(data)
        reports = q.review(staged, "first", supplied)
        outputs = {name: data.encode() for name,data in reports.items()}
        outputs.update(compare(source, text, supplied, reports))
        outputs["status.txt"] = (
            f"{VERSION} UNSOURCED_QUANTITY BLOCKED NO_TRANSFER\n"
            "Only the original input and the rejected draft are compared. Candidate matches are not proof.\n"
            "No stage recorded, no consultation or new allocation. Preserve original restrictions.\n"
            "仅在允许修订时由作者另行提交可核实的定性首稿，并将有来源的独立计算另留待审。"
            "冻结评测不得改卷或重计。\n").encode()
        outputs["snapshot.sha256"] = "".join(
            f"{digest(data)}  {name}\n" for name,data in sorted({**inputs, **outputs}.items())).encode()
        for name, data in outputs.items():
            (staged/name).write_bytes(data)
        if path.is_symlink():
            raise ValueError("REDIRECTED_PREFLIGHT_SNAPSHOT")
        if path.exists():
            all_data = {**inputs, **outputs}
            if (not path.is_dir() or {p.name for p in path.iterdir()} != set(all_data)
                    or any((path/k).is_symlink() or not (path/k).is_file() or (path/k).read_bytes()!=data
                           for k,data in all_data.items())):
                raise ValueError("PREFLIGHT_SNAPSHOT_DRIFT")
            action = "RECHECKED"
        else:
            staged.rename(path)
            action = "SAVED"
    print("BLOCKED_QUANTITIES", action, path/"issues.tsv", "NO_TRANSFER")
