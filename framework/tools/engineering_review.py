"""Optional WF-001 engineering-review prompts and version checks, without a second solver."""
import csv
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(0,str(Path(__file__).resolve().parent))
import review_cycle as rc

DATA = Path(__file__).resolve().parents[1] / "review"
FILES = ("engineering-checks.tsv","engineering-sources.tsv","engineering-review.md")
CHECKS = "id area object requirement source applicability input operation criterion counterexample evidence return_to close_when"
SOURCES = "id title edition locator url access_date scope limit"


def assets():
    return "".join(f"{rc.digest(p)}  {p.name}\n" for p in
                   (Path(__file__), Path(rc.__file__), *(DATA/n for n in FILES)))


def checklist():
    rows = rc.table(DATA/FILES[0], CHECKS)
    refs = rc.table(DATA/FILES[1], SOURCES)
    for r in rows.values():
        rc.require(set(r["source"].split(";"))<=refs.keys(),"unbound review reference "+r["id"])
    return rows


def plan(triggers):
    # Scope is advisory. No expected answer, case history or assignment of a rating.
    focus={"REQ","STD","FIX","PKG","ASM"}
    if "图样" in triggers:
        focus.update({"INT","GEO","DRW","MFG","MAT","TOL","INS"})
    if "选材" in triggers:
        focus.update({"MAT","SEA","STR","MFG","TOL","MOT","INS"})
    if "精度" in triggers:
        focus.update({"TOL","INT","GEO","MFG","DRW","INS","MOT"})
    body=["id\tarea\tobject\tpriority\treturn_to\n"]
    for r in checklist().values():
        choice="先核" if r["id"].split("-")[0] in focus or "交付" in triggers else "核适用性"
        body.append("\t".join([r["id"],r["area"],r["object"],choice,r["return_to"]])+"\n")
    return "".join(body), (DATA/FILES[2]).read_text()


def inspect(folder,stage):
    """A dated comparison. OPEN allows research; it makes no engineering acceptance claim."""
    now=datetime.now(timezone(timedelta(hours=8)))
    import design_questions as dq
    def read(name, schema):
        path = folder / name
        rc.require(not path.is_symlink(), "REDIRECTED_FILE " + name)
        return rc.table(path, schema) if path.exists() else {}
    questions = read("design.tsv", dq.QUESTIONS)
    limits = read(dq.TOL_FILE, dq.TOLERANCE)
    main = folder / "main.md"
    rc.require(not main.is_symlink(), "REDIRECTED_FILE main.md")
    raw = main.read_text() if main.exists() else ""
    records = read("standards.tsv",rc.NORMS)
    checks = dq.tolerance_checks(raw, questions, limits, records, now.date(), handoff=stage=="handoff")
    rc.require(records or checks, "MISSING_STANDARDS")
    issues=0
    for item in records.values():
        currency,gaps=rc.standard(item,on=now.date())
        label = "CONTEXT_ONLY" if item["use"] == "CONTEXT" else "CHECKED_FOR_REVIEW"
        print(item["id"],currency,",".join(gaps) or label,item["affected"],sep="\t")
        issues+=bool(gaps)
    for key, flags in checks.items():
        print("PRECISION_BASIS",key,",".join(flags) or "FOR_REVIEW",sep="\t")
        issues += bool(flags)
    if checks:
        for name in ("main.md","design.tsv",dq.TOL_FILE):
            path = folder / name
            print("PRECISION_INPUT",name,rc.digest(path) if path.exists() else "-",sep="\t")
    print("STANDARD_REVIEW",stage,now.isoformat(timespec="seconds"),"SOURCES",len(records),
          "OPEN",issues,"NO_TRANSFER",rc.digest(folder/"standards.tsv") if records else "-")
    return 2 if issues else 0
