"""Read existing tools, use only an isolated synthetic ledger."""
from pathlib import Path
import sys, json, copy, tempfile, hashlib
from datetime import date
from contextlib import closing
base = Path(__file__).resolve().parents[3]
def check(x):
    if not x: raise RuntimeError("unexpected upstream result")
def promo():
    sys.path.insert(0,str(base/'framework/foundation/knowledge'))
    import promotion as pm
    import ontology_patch as op
    day=date(2026,12,28)
    txt='模拟规则 F 仅覆盖静密封，不含动密封。'
    (tmp/'source.txt').write_bytes(txt.encode())
    src=dict(source_id='SIM-RULE',source_type='SYNTHETIC_TEST',locator='L1',version='v2',
        evidence_path='source.txt',sha256=hashlib.sha256(txt.encode()).hexdigest(),retrieved_at=day.isoformat())
    item=dict(id='KN-001',canonical_key='sim.seal.scope',layer='FACT',claim=txt,scope='模拟 F 静密封 v2',
        sources=[src],search_rounds=2,confidence=72,confidence_basis='simulated only',evidence_status='VERIFIED',
        authority='STUDY',recheck_trigger='v3',last_checked=day.isoformat(),proposed_action='ADD')
    delta=dict(schema=pm.ks.DELTA_SCHEMA_ID,delta_id='KD-SIM-20261228-001',project_id='SIM',
        iteration_id='IT-SIM-20261228-01',source_task='SIM-E2-REQ-001',source_run='SIM-E2-REQ-001#R1',
        created_at='2026-12-28T00:00:00+00:00',usage='TEST_ONLY',test_only=True,items=[item])
    out={}
    with closing(pm.connect(tmp/'probe.sqlite')) as db:
        for name,change in [('default',{}),('hold',dict(evidence_status='HOLD')),('eligible',{}),
                            ('wrong_scope',dict(scope='模拟 F 静密封和动密封 v2',claim='动静密封均覆盖'))]:
            d=copy.deepcopy(delta)
            d['items'][0].update(change)
            v=pm.propose_delta(db,d,tmp,'exercise',allow_synthetic=name!='default',today=day)
            out[name]=v['status']
            if name=='eligible':
                try: pm.apply_proposal(db,v['proposal_id'],tmp,today=day)
                except ValueError as e: out['apply_without_review']=str(e)
                else: raise RuntimeError('unreviewed apply')
        out['current_count']=len(pm.current_store(pm.project_internal(db))['items'])
    for name,quote,version in [('aligned',txt,'v2'),('missing_exclusion','模拟规则 F 仅覆盖静密封。','v2'),('old',txt,'v1')]:
        try: op.check_citations(tmp,item,[dict(source_id='SIM-RULE',version=version,locator='L1',quote=quote)])
        except ValueError as e: out[name]=str(e)
        else: out[name]='MATCH'
    edges={k:dict(depends_on={x:{} for x in upstream}) for k,upstream in
           dict(spec=[],fit=['spec'],drawing=['fit'],goal=[],tradeoff=['goal']).items()}
    out['recheck']=sorted(op.dependents(edges,{'spec'}))
    check(out['current_count']==0 and out['default']==out['hold']=='BLOCKED'
          and out['eligible']=='PENDING_REVIEW' and out['aligned']=='MATCH'
          and out['missing_exclusion']=='PATCH_QUOTE' and out['old']=='PATCH_SOURCE')
    return out
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td).resolve()
    result = dict(promotion=promo(), engineering_release=False, test_only=True)
    print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True))
    check(result == json.loads((Path(__file__).resolve().parents[1]/'evidence'/'promotion.json').read_text(encoding="utf8")))
