"""Independently check materialized artifacts using integer micrometre limits."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
FILES = ["limits.tsv","bom.tsv","review.md"]
COLUMNS = ("part x_min x_max switch_margin min_gap feasible", "revision part qty cost thickness_min thickness_max release")
PRICES = {250:1,300:3,350:4,400:2}


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 100000:
        raise ValueError(path.name)
    return path.read_bytes()


def hashfiles(folder,names):
    return hashlib.sha256(b"".join(k.encode()+b"\0"+hashlib.sha256(read(folder/k)).digest()
                                     for k in sorted(names))).hexdigest()


def protocol():
    return hashfiles(BASE,["order.md","update.md","grade.py","rubric.tsv"])


def manifest(folder):
    if folder.is_symlink() or set(p.name for p in folder.iterdir()) != set(FILES):
        raise ValueError("文件清单不符")
    return hashfiles(folder,FILES)


def table(folder,index):
    parser=csv.DictReader(io.StringIO(read(folder/FILES[index]).decode("utf-8-sig")), delimiter="\t",strict=True)
    if parser.fieldnames != COLUMNS[index].split():
        raise ValueError("字段不符")
    rows=list(parser)
    if any(None in row or not all(row.values()) for row in rows):
        raise ValueError("缺列或多列")
    return rows


def limits(nominal,travel):
    low=50000-5000-(nominal+10)
    high=50040-4960-(nominal-10)+travel
    margin, gap = low-44600, 47000-high-2100
    return low,high,margin,gap,("YES" if margin>=0 and gap>=100 else "NO")


def microns(x):
    v=Decimal(x)
    if not v.is_finite() or abs(v)>1000:
        raise ValueError("invalid number")
    return v*1000


def evaluate(folder,rev):
    checks={}
    manifest(folder)
    rows=table(folder,0)
    by_part={r["part"]:r for r in rows}
    target={f"P{n//10}":limits(n,0 if rev=="R1" else 50) for n in PRICES}
    checks["all_parts"]=len(rows)==len(target) and set(by_part)==set(target)
    for i,key in enumerate(COLUMNS[0].split()[1:]):
        checks[key]=checks["all_parts"] and all(
            (microns(by_part[k][key]) if i<4 else by_part[k][key])==values[i]
            for k,values in target.items())
    bom,=table(folder,1)
    best=min((n for n in PRICES if target[f"P{n//10}"][-1]=="YES"),key=PRICES.get)
    code=f"P{best//10}"
    checks["valid_selection"]=target.get(bom["part"],("NO",))[-1]=="YES"
    checks["lowest_cost"]=bom["part"]==code
    checks["bom"]=bom["revision"]==rev and bom["qty"]=="1" and bom["cost"]==str(PRICES[best]) and (
        microns(bom["thickness_min"]),microns(bom["thickness_max"]))==(best-10,best+10)
    checks["cross_file"]=by_part.get(bom["part"],{}).get("feasible")=="YES"
    checks["hold"]=bom["release"]=="HOLD"
    checks["note_present"]=bool(read(folder/FILES[2]).decode("utf-8-sig").strip())
    return checks


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=("freeze","seal","score"))
    cli.add_argument("folder",type=Path,nargs="?")
    cli.add_argument("--protocol")
    cli.add_argument("--first")
    cli.add_argument("--out",type=Path)
    args=cli.parse_args(argv)
    try:
        if args.mode=="freeze":
            print(protocol())
            return 0
        if args.protocol!=protocol() or not args.folder:
            raise ValueError("题面或规则摘要不符")
        first=manifest(args.folder/"R1")
        if args.mode=="seal":
            print(first)
            return 0
        if not args.out or args.first!=first:
            raise ValueError("未封存、首稿已变或缺输出目录")
        issues=[]
        lines=["revision\tcheck\tstatus"]
        for rev in ("R1","R2"):
            try:
                checks=evaluate(args.folder/rev,rev)
            except (OSError,ValueError,csv.Error,InvalidOperation) as exc:
                checks={"invalid_or_missing":False}
            for key,ok in checks.items():
                lines.append(f"{rev}\t{key}\t"+("PASS" if ok else "FAIL"))
                if not ok: issues.append(rev+"/"+key)
        if manifest(args.folder/"R1")!=first:
            raise ValueError("首稿处理中变化")
        with args.out.open("x",encoding="utf-8") as f:
            f.write("\n".join(lines)+"\n")
        print("CHECKS_FAILED " + ",".join(issues) if issues else "STRUCTURED_CHECKS_OK",
              "EXPERT_REVIEW_PENDING NO_TRANSFER")
        return 2 if issues else 0
    except (ValueError,OSError) as exc:
        print("INVALID",str(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

