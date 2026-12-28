"""Public checks only. The scored reference stays with its custodian."""
from pathlib import Path
import sys
import json

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import score

def main():
    exam = root / "exam"
    manifest = score.read(root / "tools" / "freeze.json")
    for name, digest in manifest["exam"].items():
        score.need(score.sha(exam / name) == digest, "changed exam " + name)
    score.need(score.sha(root / "tools" / "score.py") == manifest["scorer_sha256"], "changed scorer")
    docs = score.read(exam / "sources.json")
    cases = score.rows(exam / "cases.jsonl")
    blank = score.rows(exam / "blank.jsonl")
    ids = [row["id"] for row in cases]
    score.need(len(set(ids)) == len(ids) == 66, "wrong or duplicate cases")
    score.need(ids == [r["id"] for r in blank], "template IDs")
    for item in cases:
        score.need(item["question"].strip() and item["documents"] and
                   set(item["documents"]) <= docs.keys(), item["id"])
    for row in blank:
        score.need(set(row) == {"id", *score.fields} and row["action"] == "-" and
                   all(not row[f] for f in score.fields if f != "action"), "nonblank template")
    # Use an unrelated example to exercise the answer format without the test key.
    schema = score.read(exam / "schema.json")
    ex = dict(id="EXAMPLE", decision="NO", reason="阈值", evidence=["Z1"], versions=["SIM-Z"],
              bounds=[[">=", "2", "mm"]], qualifiers=[], action="-", recheck=[])
    original = score.normal(ex, schema)
    for op, value, unit, expected in [(">=", "2.00", "mm", True), (">", "2", "mm", False),
                                      (">=", "2", "in", False)]:
        item = dict(ex, bounds=[[op, value, unit]])
        score.need((score.normal(item, schema) == original) == expected, "boundary handling")
    try:
        score.load('{"id":"EXAMPLE","id":"EXAMPLE"}')
    except ValueError:
        pass
    else:
        raise ValueError("duplicate key accepted")
    print(json.dumps(dict(cases=len(ids), public_checks="OK", model_score=None,
                          engineering_release=False), sort_keys=True))

if __name__ == "__main__":
    main()
