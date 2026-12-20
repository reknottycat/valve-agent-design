"""Read back the public aggregates. Does not authenticate or regrade private answers."""
import csv
import hashlib
import itertools
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]


def check(ok, why):
    if not ok:
        raise ValueError(why)


def table(name):
    with (HERE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t", strict=True))


def check_limits():
    records = table("limits.tsv")
    check(len(records) == 8, "expected two revisions of four candidates")
    seen = set()
    count = 0
    for row in records:
        key = (row["版次"], row["候选"])
        check(key not in seen, "duplicate limit")
        seen.add(key)
        n = int(key[1][1:]) * 10
        travel = {"R1": [0], "R2": [0, 50]}[key[0]]
        values = []
        for plane, shim, nose, switch, plug, cover, dx in itertools.product(
            [50000, 50040], [n - 10, n + 10], [4960, 5000],
            [44560, 44600], [2080, 2100], [47000, 47030], travel
        ):
            touch = plane - shim - nose
            values.append((touch + dx, touch - switch, cover - touch - dx - plug))
        x, margin, gap = zip(*values)
        cost = {250: 1, 300: 3, 350: 4, 400: 2}[n]
        expected = [len(values), min(x), max(x), min(margin), min(gap),
                    "YES" if min(margin) >= 0 and min(gap) >= 100 else "NO", cost]
        check(list(row.values())[2:] == list(map(str, expected)), key)
        count += len(values)
    check(count == 768, "corner combinations")


def main():
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        check(hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name)
    short = b"\0".join((BASE / file).read_bytes() for file in ("cases.tsv", "reference.tsv", "bench.py"))
    check(hashlib.sha256(short).hexdigest() ==
          "3621d395ac9d9466dfe7ae936b4af079d35bbbca479f74b0e67fdce63b3a74ca", "short suite changed")
    assembly = b"".join(name.encode() + b"\0" + hashlib.sha256((BASE / "assembly" / name).read_bytes()).digest()
                        for name in ("grade.py", "order.md", "rubric.tsv", "update.md"))
    check(hashlib.sha256(assembly).hexdigest() ==
          "8b8c4ac4d2f69dea3412773371aa01a89e96c4245b669a0da1b1a5f95ee0018a", "assembly suite changed")
    summary, usage, scores, checks = [table(f + ".tsv") for f in ("summary", "usage", "short", "assembly")]
    check(list(map(len, (summary, usage, scores, checks))) == [9, 29, 56, 144], "row counts")
    check(len({(r["group"], r["model"]) for r in summary}) == 9, "duplicate run")
    for r in summary:
        key = (r["group"], r["model"])
        calls = [a for a in usage if (a["group"], a["requested"]) == key]
        check(len(calls) == int(r["calls"]) == len({a["stage"] for a in calls}), key)
        check(all(a["returned"] == r["model"] and a["slot"] == r["slot"] for a in calls), key)
        check(sum(int(a["tokens"]) for a in calls) == int(r["tokens"]), key)
        check(abs(sum(Decimal(a["seconds"]) for a in calls) - Decimal(r["seconds"]))
              <= Decimal("0.005"), key)
        items = [s for s in scores if (s["group"], s["model"]) == key]
        if not items:
            check(r["full"] == "-" and len(calls) == 1 and calls[0]["finish"] == "length", key)
        else:
            check(len(items) == len({s["id"] for s in items}) == 8, key)
            for field in ("probe", "value", "decision", "scope", "full", "unsafe"):
                check(sum(int(s[field]) for s in items) == int(r[field]), (key, field))
            check((",".join(s["id"] for s in items if s["full"] == "0") or "-") == r["misses"], key)
        for rev in ["R1", "R2"]:
            tests = [a for a in checks if (a["group"], a["model"]) == key and a["revision"] == rev]
            if tests:
                check(len(tests) == len({a["check"] for a in tests}) == 12, (key, rev))
                expected = "通过" if all(a["status"] == "PASS" for a in tests) else "未过"
            else:
                expected = "未封存" if any(a["stage"] == rev for a in calls) else "无"
            check(r[rev] == expected, (key, rev))
    check_limits()
    print("9 groups, 29 calls, 56 short results, 144 checks, 768 corners. PUBLIC_SUMMARY_ONLY NO_TRANSFER")


if __name__ == "__main__":
    main()
