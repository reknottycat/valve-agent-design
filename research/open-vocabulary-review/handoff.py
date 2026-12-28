"""Small handoff interface for an unseen domain. No answer key or model-specific adapter."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate import check, digest, fields, names, present, read, require


def apply_delta(graph, delta):
    """Expand a three-table delta without mutating the frozen proposal.

    Entries are complete replacements. Validate the resulting graph against
    its own records and pin in prepare(), exactly as for a full submission.
    """
    for packet in (graph, delta):
        fields(packet, 'entities predicates claims')
        require(all(type(table) is dict for table in packet.values()), 'expected table objects')
    result = deepcopy(graph)
    for table, edits in delta.items():
        for key, value in edits.items():
            require(present(key), 'invalid delta key')
            if value is None:
                require(key in result[table], 'deleting missing entry '+key)
                del result[table][key]
            else:
                result[table][key] = deepcopy(value)
    return result


def prepare(graph, records, frozen):
    require(digest(records)==frozen, 'source index not the frozen version')
    fields(graph, 'entities predicates claims')
    require(type(graph['claims']) is dict, 'expected claims table')
    bound=deepcopy(graph)
    for k,item in bound['claims'].items():
        require(type(item) is dict, 'expected claim object '+k)
        locators=item.get('evidence')
        require(names(locators) and set(locators)<=records.keys(),'bad locator '+k)
        item['evidence']={ref:digest(records[ref]) for ref in locators}
    check(bound,records)
    return bound


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records',type=Path)
    parser.add_argument('--bind',type=Path,metavar='MODEL_JSON')
    parser.add_argument('--expected',metavar='SOURCE_SHA256')
    args=parser.parse_args()
    records=read(args.records)
    if not args.bind:
        print(digest(records))
        return
    print(json.dumps(prepare(read(args.bind),records,args.expected),indent=2,ensure_ascii=False))


if __name__=='__main__':
    main()
