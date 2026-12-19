"""Custodian-only delivery for the raw-observations-only update protocol.

Use separate, independently pinned source and first-stage packages. An audit
also needs a declared list of additional inputs. This checks bytes and scope,
not an identity, a system access boundary, research quality or product release.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research_trace import require, table

CARD = "case\trole\tstage\tfile\tsha256"
READ_SET = "case\trole\tstage\tfile\tsha256\tfirst_sha256"
RAW = {"later.md", "observations.tsv", "measurement-notes.md"}
DIGEST = re.compile("[a-f0-9]{64}")


def checked_file(path):
    require(path.is_file() and not path.is_symlink(), "NEED_PLAIN_FILE")
    data = path.read_bytes()
    require(data.strip(), "EMPTY_FILE")
    return data


def pinned(path, digest):
    require(DIGEST.fullmatch(digest), "INVALID_PIN")
    data = checked_file(path)
    require(sha256(data).hexdigest() == digest, "CONTENT_DRIFT " + path.name)
    return data


def inventory(folder, expected):
    require(folder.is_dir() and not folder.is_symlink(), "NEED_PLAIN_DIRECTORY")
    require({p.name for p in folder.iterdir()} == set(expected), "EXTRA_OR_MISSING_FILES")
    return {k: pinned(folder / k, v) for k, v in expected.items()}


def verify_first(folder, digest):
    """The receipt pins the complete first submission, including first.tsv."""
    contents = pinned(folder / "archive.sha256", digest).decode("utf-8")
    expected = {"archive.sha256": digest}
    for row in contents.splitlines():
        pin, sep, name = row.partition("  ")
        require(sep and name and name == Path(name).name and name not in expected
                and name not in (".", "..") and "\\" not in name, "BAD_FIRST_RECEIPT")
        expected[name] = pin
    require("first.tsv" in expected and not RAW.intersection(expected), "INVALID_FIRST_STAGE")
    inventory(folder, expected)


def authorized(data, case):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", case), "BAD_CASE")
    expected = {}
    for key, role, stage, name, pin in table(data.decode("utf-8"), CARD):
        require((key, role, stage) == (case, "author", "update"), "WRONG_AUDIENCE_OR_STAGE")
        require(name in RAW and name not in expected and DIGEST.fullmatch(pin), "NOT_RAW_INPUT")
        expected[name] = pin
    return expected


def checked_read_set(path, case, initial):
    entries = []
    for row in table(checked_file(path).decode("utf-8"), READ_SET):
        require(row[-1] == initial, "WRONG_INITIAL_SUBMISSION")
        entries.append("\t".join(row[:-1]))
    return authorized((CARD + "\n" + "\n".join(entries)).encode("utf-8"), case)


def deliver(args):
    # No late content is inspected until the complete first submission is verified.
    verify_first(args.first, args.first_pin)
    expected = authorized(pinned(args.card, args.card_pin), args.case)
    src, dest = args.source, args.packet
    for path in (args.first, src, args.card):
        a, b = path.resolve(), dest.resolve()
        require(not a.is_relative_to(b) and not b.is_relative_to(a), "PACKET_NOT_SEPARATE")
    data = inventory(src, expected)
    if args.action == "issue":
        require(args.read_set is None, "UNEXPECTED_READ_SET")
        dest.mkdir(mode=0o700, parents=False, exist_ok=False)
        for name, content in data.items():
            with (dest / name).open("xb") as f:
                f.write(content)
    else:
        require(args.read_set is not None, "MISSING_READ_SET")
        require(checked_read_set(args.read_set, args.case, args.first_pin) == expected,
                "READ_SET_MISMATCH")
    inventory(dest, expected)
    print(args.action.upper(), args.case, "FILES", len(expected), "CARD", args.card_pin,
          "FIRST", args.first_pin, "RAW_SCOPE_ONLY NO_TRANSFER")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["issue", "audit"])
    p.add_argument("--case", required=True)
    for k in ("first", "card", "source", "packet"):
        p.add_argument("--" + k, type=Path, required=True)
    for k in ("first", "card"):
        p.add_argument("--" + k + "-pin", required=True)
    p.add_argument("--read-set", type=Path)
    args = p.parse_args()
    try:
        deliver(args)
    except (OSError, ValueError) as e:
        print("BLOCKED", e, "NO_TRANSFER", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
