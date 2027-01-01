/* software-rd/SW-WORKBENCH-R7-20270101/attempt-1 · 仅合成示例 */
const TYPES=['标准','条款','参数','三维模型','实验材料']
const DEFAULTS={name:'壁厚',x:'[12,13] mm',p:'[0,1.6] MPa',t:'[-20,100] ℃',m:'316L'}
const INPUT={x:'12.45 mm',p:'16 bar',t:'80 ℃',m:'316L'}
const TESTS=[
  ['紧固件','预紧扭矩','2400 N·cm','[22,26] N·m',true],
  ['密封圈','截面直径','0.36 cm','[3.4,3.6) mm',false],
  ['轴承','径向载荷','3000 N','[2,3] kN',true],
  ['电子设备','电源电压','5100 mV','[4.9,5.1] V',true]
].map(([family,name,value,bounds,want])=>({family,name,value,bounds,want}))
const id=()=>crypto.randomUUID?.()||Date.now().toString(36)+Math.random().toString(36).slice(2)
const clone=a=>JSON.parse(JSON.stringify(a))
const now=()=>new Date().toISOString()
function makeTask(part,goal,bind={},rule=DEFAULTS,values=INPUT){
  return {id:id(),part,goal,bind:{...bind},rule:{...rule},values:{...values},change:0,log:[],runs:[],experiments:[]}
}
function makeProject(name,family,customer,product,ver,task){
  return {id:id(),name,family,customer,product,ver,tasks:[task],selected:task.id,docs:[],versions:[],reviews:[],tests:clone(TESTS),testRuns:[]}
}
function example(){
  const t=makeTask('B01 阀体','确认当前模型的阀体壁厚在指定温压与材料条件下满足条款要求。')
  const p=makeProject('浮动球阀样机','球阀','示例客户甲','阀体','A',t)
  const rows=[
    ['阀体设计规范','S-01 · 第 2 版','样例工况下的阀体尺寸与材料控制。'],
    ['承压壁厚','第 4.2 条','成品壁厚 12 至 13 mm，压力不超过 1.6 MPa，温度 −20 至 100 ℃，材料 316L。'],
    ['壁厚测点表','P-04','测点一，壁厚 12.45 mm。'],
    ['阀体实体','M-02','合成三维模型索引。外形示意与模型无几何关联。'],
    ['台架试验单','E-07','80 ℃、16 bar、316L，试验单仅作演示依据。']
  ]
  p.docs=rows.map(([name,version,note],i)=>({id:id(),type:TYPES[i],name,version,note,text:'',synthetic:true}))
  p.docs[1].rule=clone(DEFAULTS)
  t.bind=Object.fromEntries(p.docs.map(d=>[d.type,d.id]))
  const cap=makeTask('C02 阀盖','确认阀盖厚度满足装配边界。',{'标准':p.docs[0].id},{...DEFAULTS,name:'厚度',x:'[8,10] mm'},{...INPUT,x:'9 mm'})
  p.tasks.push(cap)
  p.versions.push(snapshot(p,'A','初始样机'))
  return {schema:1,rev:0,current:p.id,projects:[p],readonly:false,tools:{software:'未接入',mcp:'未接入',model:'本地模拟'}}
}
function snapshot(p,label,note){
  return {label,note,at:now(),tasks:p.tasks.map(t=>({id:t.id,part:t.part,goal:t.goal,values:clone(t.values),rule:clone(t.rule),bind:clone(t.bind),change:t.change,run:t.runs[0]?.id||'',experiment:t.experiments[0]?.id||''})),meta:[p.name,p.family,p.customer,p.product]}
}
function names(p){return [p.family,p.customer,p.product,p.ver].join(' · ')}
function bound(p,t){return TYPES.map(type=>p.docs.find(d=>d.id===t.bind[type]&&d.type===type))}
function stateOf(p,t){
  const check=E.check(t.values,t.rule),files=bound(p,t),missing=TYPES.filter((s,i)=>!files[i]),latest=t.runs[0]
  const stale=!!latest&&t.change!==latest.change
  const reason=[check.reason,missing.length?'缺少'+missing.join('、')+'绑定':'',stale?'上次校核后，'+t.log[0]?.reason:''].filter(Boolean).join('；')
  const ok=!reason&&!!latest?.pass
  const label=stale?'绑定失效':missing.length?'待补证据':!check.pass?'不满足':ok?'已通过':'待校核'
  const next=missing.length?'补齐资料绑定':!check.pass?'修正工况或条款':!ok?'保存并校核':!t.experiments.length?'记录对照实验':'查看版本评审'
  return {check,files,missing,latest,stale,reason,ok,label,next}
}
function impact(p,t){
  const edges=window.Lab?.text(p)||[],start=t.part.replace(/^[a-zA-Z]+\d+\s*/,'').trim()
  const seen=new Set([start,t.part]),queue=[...seen],paths=[]
  while(queue.length){
    const a=queue.shift()
    for(const row of edges){
      if(row.subject===a&&!seen.has(row.object)){seen.add(row.object);queue.push(row.object);paths.push(a+' → '+row.relation+' → '+row.object)}
    }
  }
  const linked=p.tasks.filter(o=>o!==t&&[...seen].some(s=>s&&(s===o.part||s===o.part.replace(/^[a-zA-Z]+\d+\s*/,'').trim())))
  return {linked,paths}
}
function mark(p,t,reason){
  const affected=impact(p,t)
  const dirty=(o,msg)=>{o.change++;o.log.unshift({at:now(),reason:msg});for(const cr of p.reviews)if(cr.task===o.id&&cr.pr==='待评审'){cr.pr='需复验';cr.cr='有变更'}}
  dirty(t,reason)
  for(const item of affected.linked)dirty(item,t.part+' 的关联变更：'+reason)
  return affected
}
