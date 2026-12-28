"""Small handoff interface for an unseen domain. No answer key or model-specific adapter."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate import check, digest, names, read, require


def prepare(graph, records, frozen):
    require(digest(records)==frozen, 'source index not the frozen version')
    bound=deepcopy(graph)
    for k,item in bound['claims'].items():
        locators=item['evidence']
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
