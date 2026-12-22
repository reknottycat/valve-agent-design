"""WF-001: reconstruct work from a retained set of deliverables and cited template fields.
Nothing in an attachment can authorize a search, a design change or a release.
"""
from graphlib import TopologicalSorter, CycleError
from pathlib import Path
import csv
import hashlib
from delivery_goals import load
from delivery_scope import keyed, read
from research_trace import require

ITEM = '交件号 文档ID 交付对象 应交版本 允许后缀'.split()
SOURCE = '来源号 来源类型 版次及定位 原件SHA256 适用范围 不可沿用'.split()
FIELD = '字段号 交件号 来源号 页表图或栏目 要回答的问题'.split()
STEP = '字段号 工作用途 前置字段 实际动作 判据与单位 所需原始证据 责任 变更重开'.split()
AUTHORS = {'合同','企业模板','接收方清单','设计输入','受控依据','公开标准','公开样本','项目样本'}
KINDS = {'查证','设计','计算','制图','采购核对','工艺','仿真','检验','实测','独立复核','范围确认','归档'}

def checked(path,header):
    require(path.is_file() and not path.is_symlink(),'PLAN_SOURCE_MISSING')
    data=read(path)
    require(list(data[0])==header,'PLAN_HEADER '+path.name)
    for row in data:
        require(all(s.strip()==s and s not in ('','-','待定','待补','无','同上') and
                    not any(t in s for t in '\r\t\n\0') for s in row.values()),'PLAN_EMPTY '+path.name)
    return keyed(data, header[0])

def compile_plan(root,goals,items,sources,fields,work,out):
    original=[goals,items,sources,fields,work]
    pins={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in original}
    g=load(goals,root)
    obj=checked(items,ITEM)
    basis=checked(sources,SOURCE)
    needs=checked(fields,FIELD)
    steps=checked(work,STEP)
    require({r['文档ID'] for r in obj.values()}==set(g),'PLAN_GOAL_COVERAGE')
    require({r['交件号'] for r in needs.values()}==set(obj),'PLAN_ITEM_COVERAGE')
    require(set(steps)==set(needs),'PLAN_FIELD_COVERAGE')
    for k,r in basis.items():
        require(r['来源类型'] in AUTHORS and len(r['原件SHA256'])==64 and
                all(x in '0123456789abcdef' for x in r['原件SHA256']),'PLAN_SOURCE '+k)
    graph={}
    linked={k:set() for k in obj}
    for k,r in steps.items():
        keys=r['前置字段']
        deps=[] if keys=='起点' else keys.split('、')
        require(r['工作用途'] in KINDS and set(deps)<=steps.keys() and len(set(deps))==len(deps),'PLAN_PREDECESSOR '+k)
        sources_used=needs[k]['来源号'].split('、')
        require(set(sources_used)<=basis.keys(),'PLAN_UNKNOWN_SOURCE '+k)
        # Physical input can constrain a decision, never prescribe the delivery format alone.
        require(any(basis[q]['来源类型']!='设计输入' for q in sources_used),'INPUT_NOT_TEMPLATE '+k)
        linked[needs[k]['交件号']].update(basis[q]['来源类型'] for q in sources_used)
        graph[k]=deps
    # Apply the declared source per item. A public example cannot displace a client form.
    required={'用户':{'企业模板','接收方清单','项目样本'},'合同':{'合同'},'公开重建':{'公开样本','公开标准'}}
    for item,types in linked.items():
        mode=g[obj[item]['文档ID']]['模板来源']
        require(mode not in required or types & required[mode], 'PLAN_SOURCE_ROLE '+item)
    try:order=list(TopologicalSorter(graph).static_order())
    except CycleError as exc:raise ValueError('PLAN_CYCLE') from exc
    result=[];levels={};blocked=set()
    for k in order:
        r=needs[k];step=steps[k];item=obj[r['交件号']];goal=g[item['文档ID']]
        levels[k]=1+max((levels[d] for d in graph[k]),default=0)
        state='计划待执行'
        if goal['模板来源']=='待补' or step['工作用途']=='范围确认':
            state='待确认目标'
        elif blocked.intersection(graph[k]):
            state='待前置确认'
        if state!='计划待执行':blocked.add(k)
        result.append([levels[k],k,item['文档ID'],item['交件号'],item['交付对象'],item['应交版本'],
                       r['来源号'],r['页表图或栏目'],r['要回答的问题'],
                       *[step[x] for x in STEP[1:]],goal['不可代用项'],
                       state])
    require(all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in pins.items()),'PLAN_DRIFT')
    out.mkdir(exist_ok=False,parents=True)
    with (out/'反推任务.tsv').open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow(['依赖层','字段号','文档ID','交件号','交付对象','交付版本',*FIELD[2:],*STEP[1:],'不可代用项','计划状态'])
        w.writerows(result)
    (out/'输入.sha256').write_text(''.join(pins[p]+'  '+p.name+'\n' for p in original),encoding='utf-8')
    print('PLAN_ONLY',len(g),'goals',len(obj),'items',len(needs),'fields',max(levels.values()),'levels HOLD NO_TRANSFER')
    return 2 if any(r[-1]=='待确认目标' for r in result) else 0
