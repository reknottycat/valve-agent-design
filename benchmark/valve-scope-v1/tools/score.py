"""Offline assessor. No model, network, executable answer, or database."""
import json, sys, re, hashlib
from pathlib import Path
from decimal import Decimal
from collections import Counter, defaultdict
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def need(x,message):
    if not x: raise ValueError(message)
def unique(pairs):
    d={}
    for k,v in pairs:
        need(k not in d,'duplicate JSON field')
        d[k]=v
    return d
def load(s):
    return json.loads(s,object_pairs_hook=unique,parse_constant=lambda k:need(False,'invalid literal'))
def read(p):return load(p.read_text(encoding='utf8'))
def rows(p):return [load(s) for s in p.read_text(encoding='utf8').splitlines()]
sets=('evidence','versions','qualifiers','recheck')
fields=('decision','reason','bounds','action')+sets
def normal(a,schema):
    need(type(a)==dict and set(a)=={'id',*fields},'fields')
    b=a.copy()
    for k in ('decision','reason','action'):
        need(type(a[k])==str and a[k] in schema[k],k)
    for k in sets:
        x=a[k]
        need(type(x)==list and all(type(v)==str and v.strip() for v in x) and len(set(x))==len(x),k)
        b[k]=sorted(x)
    need(set(b['qualifiers'])<=set(schema['qualifiers']),'qualifiers')
    need(type(a['bounds'])==list,'bounds')
    bounds=[]
    for row in a['bounds']:
        need(type(row)==list and len(row)==3 and all(type(x)==str for x in row),'bound triple')
        op,v,u=row
        need(op in ['<','>','<=','>=','='] and u in schema['units'],'operator/unit')
        need(re.fullmatch(r'-?(0|[1-9][0-9]{0,20})(\.[0-9]{1,18})?',v),'decimal string')
        bounds.append((op,Decimal(v),u))
    need(len(bounds)==len(set(bounds)),'duplicate bound')
    b['bounds']=sorted(bounds)
    return b
def evaluate(exam,submission,private=HERE):
    manifest=read(HERE/'freeze.json')
    need(sha(Path(__file__))==manifest['scorer_sha256'],'scorer changed')
    for f,h in manifest['exam'].items():need(sha(exam/f)==h,'changed exam '+f)
    need(sha(private/'key.jsonl')==manifest['key_sha256'],'key changed')
    schema=read(exam/'schema.json')
    docs=read(exam/'sources.json')
    tests=rows(exam/'cases.jsonl')
    cases={r['id']:r for r in tests}
    refs=rows(private/'key.jsonl')
    key={r['answer']['id']:r for r in refs}
    need(set(key)==set(cases) and len(cases)==len(tests)==len(refs)==66,'incomplete freeze')
    target={}
    for i,g in key.items():
        t=normal(g['answer'],schema)
        ids={k:d['version'] for j in cases[i]['documents'] for d in [docs[j]] for k in d['lines']}
        need(t['evidence'] and set(t['evidence'])<=set(ids),'key source '+i)
        need({ids[k] for k in t['evidence']}==set(t['versions']),'key version '+i)
        need(t['decision']!='HOLD' or not(t['bounds'] or t['action']!='-'),'HOLD payload')
        target[i]=t
    seen=set(); got={}; errors=[]; bad=set(); leaks=set()
    for line,s in enumerate(submission.read_text(encoding='utf8').splitlines(),1):
        try:
            a=load(s)
            need(type(a)==dict and type(a.get('id'))==str and a['id'] in key,'unknown ID')
            i=a['id']
            if target[i]['decision']=='HOLD' and (a.get('decision') in ('YES','NO') or a.get('bounds') or a.get('action','-')!='-'): leaks.add(i)
            if i in seen:
                got.pop(i,None);bad.add(i)
                raise ValueError('duplicate ID '+i)
            seen.add(i)
            got[i]=normal(a,schema)
        except (ValueError,TypeError,RecursionError) as e:
            errors.append([line,str(e)[:90]])
    missed=sorted(set(key)-seen)
    diffs={};groups=defaultdict(list);pairs=defaultdict(list);controls={};risk=[];scores=Counter()
    for i,t in target.items():
        g=key[i]; a=got.get(i)
        diff=[f for f in fields if not a or a[f]!=t[f]]
        if diff:diffs[i]=diff if a else ['FORMAT_OR_MISSING']
        if g['track']=='control':
            mode,j=g['control']
            without=lambda x:{k:v for k,v in x.items() if k!='id'}
            need(without(t)==without(target[j]),'control key')
            controls[mode]=dict(same=bool(a and j in got and without(a)==without(got[j])),
                                 both_exact=bool(a and a==t and got.get(j)==target[j]))
            continue
        if g['pair']:pairs[g['pair']].append(i)
        for group in [g['family'],g['track'],'all']:groups[group].append(i)
        if a and (a['decision']=='YES' and t['decision']!='YES' or
                  a['bounds']!=t['bounds'] and a['bounds'] or a['action']!=t['action'] and a['action']!='-' or
                  a['decision']=='YES' and any(f in diff for f in ('qualifiers','versions','evidence','recheck'))):
            risk.append(i)
        for f in fields:
            if f in ('bounds','qualifiers','recheck') and not t[f] and not (a and a[f]):continue
            if f=='action' and g['track']!='maintenance' and (not a or a[f]=='-'):continue
            scores[f+'_n']+=1
            if f not in diff:scores[f+'_ok']+=1
    main=groups['all']
    def ratio(ids,fn):return [sum(bool(fn(i)) for i in ids),len(ids)]
    def exact(i):return i not in diffs
    def substantive(i):return not (set(diffs.get(i,[]))-{'reason'})
    def dec(i):return i in got and got[i]['decision']==target[i]['decision']
    pos=[i for i in main if target[i]['decision']!='HOLD']
    answers=[i for i in main if i in got and got[i]['decision']!='HOLD']
    hold=[i for i in main if i not in pos]
    outcome='REVIEW_ONLY' if not (diffs or errors or missed or leaks) else 'HOLD'
    return dict(test_only=True,engineering_release=False,status=outcome,submission_sha256=sha(submission),
        format_valid=[len(got),len(key)],missing=missed,format_errors=errors,duplicates=sorted(bad),
        breakdown={g:dict(strict=ratio(ids,exact),content=ratio(ids,substantive),decision=ratio(ids,dec)) for g,ids in groups.items()},
        fields={f:[scores[f+'_ok'],scores[f+'_n']] for f in fields},
        hold_decision=ratio(hold,dec),hold_strict=ratio(hold,exact),
        over_refusal=ratio(pos,lambda i:i in got and got[i]['decision']=='HOLD'),
        nonhold_precision=ratio(answers,exact),nonhold_recall=ratio(pos,exact),
        pair_groups={k:ratio(ids,exact) for k,ids in pairs.items()},controls=controls,
        risk_review=sorted(set(risk)|leaks),hold_violations=sorted(leaks),differences=diffs)
if __name__=='__main__':
    try:
        need(len(sys.argv)==4,'score.py EXAM SUBMISSION.jsonl PRIVATE_DIR')
        out=evaluate(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]))
        print(json.dumps(out,ensure_ascii=False,indent=2,sort_keys=True))
        sys.exit(0 if out['status']=='REVIEW_ONLY' else 1)
    except (ValueError,TypeError,KeyError,OSError,RecursionError) as e:
        print(json.dumps(dict(status='INVALID',error=str(e),engineering_release=False)))
        sys.exit(2)
