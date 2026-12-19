"""Audit an analyst-authored association study and emit review obligations.

No model inference, retrieval, engineering validation, or product release occurs.
Each run consumes only the requested stage and a separately pinned manifest.
"""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research_trace import read_files, replay

HEADER = ['id', 'priority', 'condition', 'observation', 'expected', 'opposite', 'decision']


def run(folder, manifest, pin, stage, arm):
    raw = manifest.read_bytes()
    if not re.fullmatch(r'[0-9a-f]{64}', pin) or hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('MANIFEST_PIN_MISMATCH')
    entries = {}
    for line in raw.decode('utf-8').splitlines():
        digest, sep, name = line.partition('  ')
        if not sep or not re.fullmatch(r'[0-9a-f]{64}', digest) or name in entries:
            raise ValueError('INVALID_MANIFEST')
        entries[name] = digest
    src = read_files(folder, manifest, stage)
    task_raw = (folder / 'tasks.tsv').read_bytes()
    if hashlib.sha256(task_raw).hexdigest() != entries.get('tasks.tsv'):
        raise ValueError('STALE_OR_MISSING tasks.tsv')
    reader = csv.reader(io.StringIO(task_raw.decode('utf-8')), delimiter='\t', strict=True)
    if next(reader, None) != HEADER:
        raise ValueError('BAD_TASK_HEADER')
    tasks = {}
    for row in reader:
        if len(row) != len(HEADER) or any(not c.strip() for c in row):
            raise ValueError('BAD_TASK_ROW')
        key, priority = row[:2]
        if key in tasks or priority not in {'P0', 'P1', 'P2'}:
            raise ValueError('BAD_TASK_ID_OR_PRIORITY')
        tasks[key] = row
    rows = replay(src, arm)
    expected = {r[0] for r in rows if r[1] in {'risk', 'link', 'check'}}
    if set(tasks) != expected:
        raise ValueError('TASK_COVERAGE_MISMATCH')
    report = []
    for key, kind, deps, roots, action, audit in rows:
        fields = tasks[key][1:] if key in tasks else ['-'] * (len(HEADER) - 1)
        report.append((key, kind, deps, roots, action, audit, *fields))
    return rows, report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder', type=Path, required=True)
    p.add_argument('--manifest', type=Path, required=True)
    p.add_argument('--manifest-sha256', required=True)
    p.add_argument('--stage', choices=('first', 'impact', 'update'), required=True)
    p.add_argument('--arm', required=True)
    a = p.parse_args()
    try:
        rows, report = run(a.folder, a.manifest, a.manifest_sha256, a.stage, a.arm)
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        print('BLOCKED', exc, file=sys.stderr)
        return 2
    w = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    w.writerow(['id', 'kind', 'needs', 'reopen_roots', 'action', 'audit', *HEADER[1:]])
    w.writerows(report)
    print('RESEARCH ONLY: analyst assertions and tasks; independent semantic review required; product HOLD.', file=sys.stderr)
    return int(any(row[-1] == 'STALE_KEEP' for row in rows))


if __name__ == '__main__':
    sys.exit(main())
