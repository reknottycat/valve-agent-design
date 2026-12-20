"""Prepare author-masked review copies of an assembly trial and join two opinions.

Opaque IDs reduce bias. They do not authenticate a reviewer or confer sign-off.
The custodian retains the mapping and the external manifest digest.
"""
import argparse
import csv
import hashlib
from pathlib import Path
import secrets
import sys

from assembly import grade

FORM = ("entry", "revision_sha256", "criterion", "opinion", "evidence")
KEY = ("entry", "model", "first", "second")
PROMPTS = ("order.md", "update.md", "rubric.tsv")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter="\t", strict=True)
        require(tuple(next(reader, ())) == fields, "表头不符")
        data = list(reader)
        require(data and all(len(r) == len(fields) for r in data), "行缺失或列错位")
        return data


def save(path, fields, data):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(data)


def pairs(packet):
    criteria = rows(packet / "rubric.tsv", ("id", "必审内容", "确认条件", "不能接受"))
    for case in sorted(p for p in packet.iterdir() if p.is_dir()):
        digest = hashlib.sha256("".join(grade.manifest(case / rev)
                                         for rev in ("R1", "R2")).encode()).hexdigest()
        for criterion, *_ in criteria:
            yield (case.name, digest, criterion)


def seal(out):
    packet = out / "packet"
    expected = {r[0] for r in rows(out / "key.tsv", KEY)}
    require({p.name for p in packet.iterdir()} == expected | set(PROMPTS) | {"form.tsv"},
            "评审包目录变化")
    digest = hashlib.sha256((out / "key.tsv").read_bytes())
    for name in (*PROMPTS, "form.tsv"):
        digest.update(hashlib.sha256(grade.read(packet / name)).digest())
    for row in pairs(packet):
        digest.update("\t".join(row).encode())
    digest.update(grade.protocol().encode())
    return digest.hexdigest()


def prepare(submissions, out, protocol):
    require(protocol == grade.protocol(), "需使用原评测题组")
    require(submissions and len({s.name for s in submissions}) == len(submissions), "重复模型")
    order = list(submissions)
    secrets.SystemRandom().shuffle(order)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    packet = out / "packet"
    packet.mkdir()
    for name in PROMPTS:
        (packet / name).write_bytes(grade.read(grade.BASE / name))
    key = []
    for folder in order:
        code = secrets.token_hex(6)
        hashes = []
        for rev in ("R1", "R2"):
            source = folder / rev
            dest = packet / code / rev
            dest.mkdir(parents=True)
            before = grade.manifest(source)
            for name in grade.FILES:
                (dest / name).write_bytes(grade.read(source / name))
            require(grade.manifest(dest) == before, "拷贝过程中答卷变化")
            hashes.append(before)
        key.append((code, folder.name, *hashes))
    save(out / "key.tsv", KEY, key)
    save(packet / "form.tsv", FORM, [(*row, "", "") for row in pairs(packet)])
    return seal(out)


def tally(out, expected, reviewers, dest):
    require(seal(out) == expected, "评审包变化")
    require(len(reviewers) == 2 and not reviewers[0].samefile(reviewers[1]), "需两份独立意见")
    required = set(pairs(out / "packet"))
    opinions = []
    for path in reviewers:
        values = {}
        for entry, digest, criterion, vote, why in rows(path, FORM):
            k = (entry, digest, criterion)
            require(k in required and k not in values, "重行、未知项目或跨版意见")
            require(vote in ("YES", "NO", "UNKNOWN") and why.strip(), "缺意见或依据")
            values[k] = vote
        require(set(values) == required, "缺评审项")
        opinions.append(values)
    results = []
    for k in sorted(required):
        a, b = (op[k] for op in opinions)
        outcome = "AGREE" if a == b == "YES" else "RETURN" if a == b == "NO" else "UNRESOLVED"
        results.append((*k, a, b, outcome))
    save(dest, (*FORM[:3], "A", "B", "outcome"), results)
    return all(r[-1] == "AGREE" for r in results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("prepare")
    make.add_argument("submissions", nargs="+", type=Path)
    make.add_argument("--protocol", required=True)
    join = commands.add_parser("tally")
    join.add_argument("folder", type=Path)
    join.add_argument("reviews", nargs=2, type=Path)
    join.add_argument("--digest", required=True)
    for cmd in (make, join):
        cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            print(prepare(args.submissions, args.out, args.protocol))
            return 0
        unanimous = tally(args.folder, args.digest, args.reviews, args.out)
        print("OPINIONS_ONLY NO_TRANSFER")
        return 0 if unanimous else 2
    except (OSError, ValueError, csv.Error) as exc:
        print("INVALID", str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
