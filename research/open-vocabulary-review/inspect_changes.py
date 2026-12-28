"""Report review paths for declared record changes. Never modifies the inputs."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate import names, read, require
from replay_contract import inspect_graph


def trace(packet, sources, pin, subjects, changed):
    require(names(subjects) and names(changed), 'unique, nonempty subject and change lists required')
    result = inspect_graph(packet, sources, pin, subjects, changed)
    for entry in result['changes'].values():
        entry['state'] = ('UNOBSERVED' if not entry['observed'] else
                          'REVIEW' if entry['paths'] else 'NO_DECLARED_PATH')
    result['status'] = 'RESEARCH_ONLY'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', type=Path)
    parser.add_argument('proposal', type=Path)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--subjects', nargs='+', required=True)
    parser.add_argument('--changed', nargs='+', required=True)
    args = parser.parse_args()
    output = trace(read(args.proposal),read(args.records),args.pin,args.subjects,args.changed)
    print(json.dumps(output,indent=2,ensure_ascii=False,sort_keys=True))
    if any(not entry['observed'] for entry in output['changes'].values()):
        sys.exit(2)
