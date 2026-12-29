"""Location warnings or exact, versioned field differences. Always read-only."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate import names, read, require
from field_impact import compare_fields
from handoff import apply_delta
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
    choice.add_argument('--delta', nargs=2, type=Path, metavar=('NEW_RECORDS','PATCH'))
    parser.add_argument('--new-pin')
    parser.add_argument('--semantics', nargs=2, type=Path, metavar=('OLD_TYPES', 'NEW_TYPES'))
    parser.add_argument('--semantic-pins', nargs=2, metavar=('OLD_SHA', 'NEW_SHA'))
    args = parser.parse_args()
    comparison = args.compare or args.delta
    if bool(comparison) != bool(args.new_pin):
        parser.error('supply --new-pin only and always with --compare or --delta')
    if bool(args.semantics) != bool(args.semantic_pins) or (args.semantics and not comparison):
        parser.error('supply --semantics with --semantic-pins for comparison only')
    old, graph = read(args.records), read(args.proposal)
    if comparison:
        new_records, proposal = map(read, comparison)
        if args.delta:
            proposal = apply_delta(graph, proposal)
        semantics = None
        if args.semantics:
            semantics = [(read(p), sha) for p, sha in zip(args.semantics, args.semantic_pins)]
        output = compare_fields(old, graph, args.pin, new_records, proposal,
                                args.new_pin, args.subjects, semantics=semantics)
    else:
        output = trace(graph,old,args.pin,args.subjects,args.changed)
    print(json.dumps(output,indent=2,ensure_ascii=False,sort_keys=True))
    return 2 if output['requires_review'] else 0


if __name__ == '__main__':
    sys.exit(main())
