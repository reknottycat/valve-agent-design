"""Seal a study stage without overwriting prior files; this is not independent custody."""
import argparse
import hashlib
from pathlib import Path
import re
import sys

FILES = {
    'first': ('main.md', 'first.tsv', 'tasks.tsv'),
    'impact': ('main.md', 'first.tsv', 'tasks.tsv', 'later.md', 'challenge.tsv'),
    'update': ('main.md', 'first.tsv', 'tasks.tsv', 'later.md', 'challenge.tsv', 'update.tsv'),
}
PRIOR = {'impact': 'first', 'update': 'impact'}


def names(case, stage):
    # Optional extensions belong to exactly one stage and every descendant.
    # The previous receipt also rules out late additions/removals.
    extra = ('trials.tsv',) if stage == 'first' else ('trials.tsv', 'readings.tsv')
    extra += ('quantities.tsv','assumptions.sha256','conditions.tsv','design.tsv','delivery-goals.tsv')
    if stage != 'first':
        extra += ('observations.tsv', 'measurement-notes.md', 'quantities-later.tsv','assessment.tsv','usage.tsv','design-results.tsv','standards.tsv','tolerance.tsv')
    if stage == 'update':
        extra += ('options.tsv','delivery-sources.tsv')
    return FILES[stage] + tuple(n for n in extra if (case / n).exists())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def seal(case, stage, pin):
    if stage == 'first' and pin is not None:
        raise ValueError('FIRST_HAS_NO_PRIOR')
    if stage in PRIOR:
        prev = PRIOR[stage]
        if pin is None or not re.fullmatch('[0-9a-f]{64}', pin):
            raise ValueError('MISSING_PRIOR_PIN')
        manifest = (case / (prev + '.sha256')).read_bytes()
        if digest(manifest) != pin:
            raise ValueError('PRIOR_PIN_MISMATCH')
        expected = ''.join(digest((case / n).read_bytes()) + '  ' + n + '\n' for n in names(case, prev)).encode()
        if manifest != expected:
            raise ValueError('PRIOR_CONTENT_CHANGED')
    entries = ''.join(digest((case / n).read_bytes()) + '  ' + n + '\n' for n in names(case, stage)).encode()
    output = case / (stage + '.sha256')
    with output.open('xb') as f:
        f.write(entries)
    return digest(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--stage', choices=FILES, required=True)
    parser.add_argument('--prior-sha256')
    args = parser.parse_args()
    try:
        print(seal(args.case, args.stage, args.prior_sha256))
    except (OSError, ValueError) as exc:
        print('BLOCKED', exc, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
