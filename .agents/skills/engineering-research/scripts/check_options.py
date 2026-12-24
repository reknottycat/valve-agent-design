#!/usr/bin/env python3
"""Validate the form of a research-options TSV. No engineering approval."""
import csv
import re
import sys
from pathlib import Path

COLUMNS = (
    "id",
    "option",
    "principle",
    "evidence",
    "assumptions",
    "unknowns",
    "cost_risk",
    "verification",
    "decision",
    "flip_evidence",
    "search_rounds",
    "confidence",
    "confidence_basis",
)
DECISIONS = {"PRIMARY", "ALTERNATE", "REJECT"}


def normalize(text):
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE).casefold()


def load(path):
    if not path.is_file():
        return None, ["INPUT_NOT_FILE"]
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            if reader.fieldnames != list(COLUMNS):
                return None, ["BAD_HEADER"]
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error):
        return None, ["READ_ERROR"]
    return rows, []


def check(rows):
    problems = []
    if len(rows) < 3:
        problems.append(f"NEED_AT_LEAST_3_OPTIONS: {len(rows)}")
    for index, row in enumerate(rows, start=1):
        if None in row:
            problems.append(f"EXTRA_CELLS: row {index}")
            continue
        for column in COLUMNS:
            value = row.get(column)
            if value is None or not value.strip():
                problems.append(f"EMPTY_{column.upper()}: row {index}")
    ids = [row.get("id", "").strip() for row in rows]
    if any(not item for item in ids):
        problems.append("EMPTY_ID")
    if len(set(ids)) != len(ids):
        problems.append("DUPLICATE_ID")
    principles = [
        normalize(row.get("principle", ""))
        for row in rows
        if row.get("principle", "").strip()
    ]
    if len(set(principles)) != len(principles):
        problems.append("DUPLICATE_PRINCIPLE")
    decisions = [row.get("decision", "").strip().upper() for row in rows]
    invalid = sorted(set(decisions) - DECISIONS)
    if invalid:
        problems.append("BAD_DECISION: " + ",".join(invalid))
    if decisions.count("PRIMARY") != 1:
        problems.append(f"NEED_EXACTLY_ONE_PRIMARY: {decisions.count('PRIMARY')}")
    for index, row in enumerate(rows, start=1):
        try:
            rounds = int(row.get("search_rounds", "").strip())
            if rounds < 2:
                problems.append(f"SEARCH_ROUNDS_BELOW_2: row {index}")
        except ValueError:
            problems.append(f"BAD_SEARCH_ROUNDS: row {index}")
        try:
            confidence = int(row.get("confidence", "").strip())
            if not 0 <= confidence <= 100:
                problems.append(f"CONFIDENCE_OUT_OF_RANGE: row {index}")
        except ValueError:
            problems.append(f"BAD_CONFIDENCE: row {index}")
    return problems


def main(argv):
    args = argv[1:]
    min_primary = 60
    if args and args[0] == "--min-primary":
        if len(args) < 2:
            print("usage: check_options.py [--min-primary 0-100] <research-options.tsv>", file=sys.stderr)
            return 2
        try:
            min_primary = int(args[1])
            if not 0 <= min_primary <= 100:
                raise ValueError
        except ValueError:
            print("min-primary must be an integer from 0 to 100", file=sys.stderr)
            return 2
        args = args[2:]
    if len(args) != 1:
        print("usage: check_options.py [--min-primary 0-100] <research-options.tsv>", file=sys.stderr)
        return 2
    rows, errors = load(Path(args[0]))
    if errors:
        print("OPTIONS INPUT ERROR: " + ", ".join(errors), file=sys.stderr)
        return 2
    problems = check(rows)
    if not problems:
        primary_row = next(r for r in rows if r["decision"].strip().upper() == "PRIMARY")
        if int(primary_row["confidence"].strip()) < min_primary:
            problems.append(
                f"PRIMARY_CONFIDENCE_BELOW_THRESHOLD: {primary_row['confidence'].strip()} < {min_primary}"
            )
    if problems:
        print("OPTIONS BLOCKED: " + "; ".join(problems))
        return 1
    primary_row = next(r for r in rows if r["decision"].strip().upper() == "PRIMARY")
    primary = primary_row["id"].strip()
    print(f"OPTIONS OK: {len(rows)} options, PRIMARY={primary}, confidence={primary_row['confidence'].strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
