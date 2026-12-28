"""Location warnings or exact, versioned field differences. Always read-only."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate import names, read, require
from field_impact import compare_fields
from replay_contract import inspect_graph


def trace(packet, sources, pin, subjects, changed):
    require(names(subjects) and names(changed), 'unique, nonempty subject and change lists required')
    result = inspect_graph(packet, sources, pin, subjects, changed)
    for entry in result['changes'].values():
        if not entry['observed']:
            entry['state'] = 'UNOBSERVED'
        elif entry['needs_attribute']:
            entry['state'] = 'ATTRIBUTE_REQUIRED'
        else:
            entry['state'] = 'REVIEW' if entry['paths'] else 'NO_DECLARED_PATH'
    result['status'] = 'RESEARCH_ONLY'
    result['requires_review'] = any(v['needs_attribute'] or not v['observed']
                                    for v in result['changes'].values())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', type=Path)
    parser.add_argument('proposal', type=Path)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--subjects', nargs='+', required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--changed', nargs='+')
    choice.add_argument('--compare', nargs=2, type=Path, metavar=('NEW_RECORDS','NEW_GRAPH'))
    parser.add_argument('--new-pin')
    args = parser.parse_args()
    if bool(args.compare) != bool(args.new_pin):
        parser.error('--compare and --new-pin are required together')
    old, graph = read(args.records), read(args.proposal)
    if args.compare:
        output = compare_fields(old, graph, args.pin, read(args.compare[0]),
                                read(args.compare[1]), args.new_pin, args.subjects)
    else:
        output = trace(graph,old,args.pin,args.subjects,args.changed)
    print(json.dumps(output,indent=2,ensure_ascii=False,sort_keys=True))
    return 2 if output['requires_review'] else 0


if __name__ == '__main__':
    sys.exit(main())
