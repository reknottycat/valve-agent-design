import json,sys
from pathlib import Path
p=Path(__file__).resolve().parent
docs=json.loads((p/'sources.json').read_text(encoding='utf8'))
cases=[json.loads(line) for line in (p/'cases.jsonl').read_text(encoding='utf8').splitlines()]
if len(sys.argv)==1: print(' '.join(t['id'] for t in cases))
else:
    t=next((x for x in cases if x['id']==sys.argv[1]),None)
    if not t:sys.exit('unknown ID')
    print(json.dumps(dict(**t,cards=[docs[k] for k in t['documents']]),ensure_ascii=False,indent=2))
