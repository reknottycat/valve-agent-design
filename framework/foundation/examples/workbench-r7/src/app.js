/* software-rd/SW-WORKBENCH-R7-20270101/attempt-1 · 事件与本机存储 */
const KEY='sw.valve.r7.demo.1',modal=$('#modal'),drawer=$('#drawer')
let fileBusy=false,remembered=null
let db,persistent=true,pending=false,view='task',prior='task',selectedType=TYPES[0],timer,stable,dirty=false,channel
try{
 const raw=localStorage.getItem(KEY)
 db=raw?JSON.parse(raw):example()
 if(db.schema!==1||!project()||!task(project()))throw Error('数据版本不可读')
 if(!raw)localStorage.setItem(KEY,JSON.stringify(db))
}catch{db=example();persistent=false}
stable=JSON.stringify(db)
function message(msg,bad=false){
 clearTimeout(timer)
 const node=modal.open?$('#err'):$('#toast')
 node.className=bad?(modal.open?'problem':'err'):''
 node.hidden=false;node.textContent=msg
 if(!modal.open)timer=setTimeout(()=>node.hidden=true,bad?6800:3500)
}
const fail=s=>message(s,true)
function safe(fn){return async e=>{try{await fn(e)}catch(err){fail(err.message||'操作未完成，请检查输入。')}}}
const stored=()=>JSON.parse(localStorage.getItem(KEY)||'null')
function recent(){
 if(!persistent)return false
 try{return stored()?.rev!==db.rev}catch{return true}
}
function save(msg,scroll=false,override=false){
 if(!override&&db.readonly){db=JSON.parse(stable);fail('当前为审核只读。请在设置中切换为可编辑。');return false}
 if(pending||recent()){
  db=JSON.parse(stable);pending=true;modal.close();showConflict();return false
 }
 db.rev++;db.stamp=now()
 try{if(persistent)localStorage.setItem(KEY,JSON.stringify(db))}
 catch{db=JSON.parse(stable);fail('本机保存失败，可能空间不足。本次变更未提交，请先导出记录。');return false}
 stable=JSON.stringify(db);dirty=false;modal.close();paint(scroll)
 channel?.postMessage({rev:db.rev})
 message(msg+(persistent?'':' · 仅本次打开有效'));return true
}
function showConflict(){
 $('#top').innerHTML=header(project())
 const root=$('#sync')
 if(root){root.hidden=false;root.innerHTML=`<b>版本冲突，已阻止覆盖</b><p>其他窗口更新了本机记录。请先复制当前输入，再读取最新版本。</p>${btn('reload','读取最新版本')}`;root.scrollIntoView({block:'nearest'})}
}
function receive(){
 if(!persistent||!recent())return
 if(dirty||modal.open||drawer.open){pending=true;showConflict();return}
 readBack()
}
function readBack(){
 const data=stored()
 if(!data||data.schema!==1){fail('没有可读取的兼容记录，当前内容已保留。');return}
 const old=project(),chosen=task(old).id
 db=data
 const found=db.projects.find(p=>p.id===old.id)
 if(found){db.current=found.id;if(found.tasks.some(t=>t.id===chosen))found.selected=chosen}
 pending=false;stable=JSON.stringify(db);modal.close();drawer.close();paint();message('已读取本机最新记录')
}
window.addEventListener('storage',e=>{if(e.key===KEY)receive()})
window.addEventListener('focus',receive)
window.addEventListener('beforeunload',event=>{if(fileBusy){event.preventDefault();event.returnValue=true}})
try{channel=new BroadcastChannel('sw-r7-update');channel.onmessage=receive}catch{}
function paint(scroll=false){
 const p=project(),t=task(p),s=stateOf(p,t)
 drawer.close()
 $('#top').innerHTML=header(p)
 $('#left').innerHTML=sidebar(p,t);$('#right').innerHTML=context(p,t,s)
 const fn={task:taskView,projects:projectsView,files:filesView,bind:bindView,experiment:experimentView,tests:testsView,review:reviewView,settings:settingsView,new:()=>projectForm(false),add:()=>projectForm(true),knowledge:()=>Lab.render(view,labP(p)),search:()=>Lab.render(view,labP(p))}[view]
 $('#main').innerHTML=`<div class="stack"><div id="sync" class="warn" hidden></div>${!persistent?'<div class="warn">浏览器未允许持续保存。请在离开前导出本地记录。</div>':''}${db.readonly?'<div class="hint">审核只读 · 可在设置中切换。</div>':''}${heading(p,t,s)}${fn(p,t,s)}</div>`
 if(db.readonly){
   document.querySelectorAll('main input:not([name=filter]),main textarea,main select:not([name=before],[name=after]),main button[data-act]').forEach(n=>{
   if(n.tagName!=='BUTTON'||!free(n.dataset.act))n.disabled=true
   })
 }
 document.title=views[view]+' · '+p.name+' · R7'
 if(view==='task')preview()
 if(pending)showConflict()
 dirty=false
 if(scroll){window.scrollTo(0,0);$('#main').focus({preventScroll:true})}
}
function go(k){view=k;paint(true)}
function draw(east){
 drawer.className=east?'east':''
 drawer.innerHTML=`<div class="drawerHead between"><h2>${east?'对象与证据':'项目导航'}</h2>${btn('closeDrawer','返回','plain','close')}</div><div class="drawerBody">${$(east?'#right':'#left').innerHTML}</div>`
 drawer.showModal();drawer.scrollTop=0
}
function ask(title,content,act,label){
 modal.innerHTML=`<div class="stack"><div class="between"><h2 id="modalName">${esc(title)}</h2>${btn('cancel','关闭','plain','close')}</div>${content}<div id="err" role="alert" hidden></div>${act?`<div class="row">${btn(act,label,'primary')}${btn('cancel','取消')}</div>`:''}</div>`
 if(!modal.open)modal.showModal()
}
const read=(root,sel='input:not([type=file]),textarea,select')=>Object.fromEntries(Array.from((typeof root==='string'?$(root):root).querySelectorAll(sel),n=>[n.name,n.value.trim()]))
const requireAll=o=>{if(Object.values(o).some(v=>!v))throw Error('请补齐所有必填字段。')}
function preview(){
 const t=task(project()),vs=read('#inputs'),check=E.check(vs,t.rule),changed=keys.some(k=>vs[k]!==t.values[k])
 for(const row of check.list)$('#inputs [name='+row.key+']').setAttribute('aria-invalid',!row.pass)
 $('#live').className=check.pass?'muted':'problem'
 $('#live').textContent=(changed?'尚未保存 · ':'')+(check.pass?'换算后　'+keys.map(k=>check.list.find(r=>r.key===k).norm).join('　/　'):check.reason)
}
function updateValues(p,t,run){
 const vs=read('#inputs'),diff=keys.flatMap((k,i)=>vs[k]===t.values[k]?[]:[labels(t.rule)[i]+'从 '+t.values[k]+' 改为 '+vs[k]])
 const c=E.check(vs,t.rule)
 if(c.error||!vs.m){fail(c.reason||'请填写材料');return}
 if(diff.length){t.values=vs;mark(p,t,diff.join('，'))}
 if(!run){save(diff.length?'变更已保存，请重新校核':'输入未发生变化');return}
 const s=stateOf(p,t),pass=c.pass&&!s.missing.length
 const reason=[c.reason,s.missing.length?'未绑定'+s.missing.join('、'):''].filter(Boolean).join('；')
 t.runs.unshift({id:id(),at:now(),pass,reason,change:t.change,ver:p.ver,rule:clone(t.rule),values:clone(vs),summary:vals(t),refs:s.files.filter(Boolean).map(d=>d.name+' · '+d.version),bind:clone(t.bind)})
 save(pass?'校核通过，已保存输入和依据快照':'已记录未通过的校核与原因')
}
async function documents(fileList,type,name,version,note){
 if(!version)throw Error('请填写资料编号或版次。')
 if(!fileList.length&&!name)throw Error('请填写资料名称或选择本机文件。')
 if(fileList.length>30)throw Error('单次最多登记 30 份，请分批选择。')
 const out=[]
 for(const file of fileList.length?[...fileList]:[null]){
 const d={id:id(),type,name:file?(name?name+' · ':'')+file.name:name,version,note,text:'',at:now()}
 if(file){
 d.size=file.size;d.file=file.name
 if(/\.(txt|csv|tsv|md|json|log)$/i.test(file.name))d.text=(await file.slice(0,32000).text()).slice(0,8000)
 if(file.size<=32*1024*1024&&crypto.subtle)d.hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())),n=>n.toString(16).padStart(2,'0')).join('')
 else d.hash='未计算（超过 32 MB 或浏览器不支持）'
 }
 out.push(d)
 }
 return out
}
function formBinding(p,t){
 const input=read('#bindForm'),bind={},rule={},changes=[]
 TYPES.forEach((type,i)=>{
 const value=input['b'+i],show=v=>{const d=p.docs.find(x=>x.id===v);return d?d.name+' '+d.version:'未绑定'}
 if(value)bind[type]=value
 if(value!==(t.bind[type]||''))changes.push(type+'：'+show(t.bind[type])+' → '+show(value))
 })
 for(const [i,k] of ['name',...keys].entries()){
 rule[k]=input[k]
 if(input[k]!==t.rule[k])changes.push((i?labels(t.rule)[i-1]:'参数')+'：'+t.rule[k]+' → '+input[k])
 }
 requireAll(rule)
 for(const k of ['x','t','p']){const range=E.range(rule[k]);if((k==='t'&&range.kind!=='温度')||(k==='p'&&range.kind!=='压力'))throw Error('温度或压力的单位与字段不相容。')}
 if(!changes.length)throw Error('绑定和规则未变化。')
 return {rule,bind,changes}
}
function recordTests(p){
 return [...document.querySelectorAll('[data-test]')].map((el,i)=>{
 const r=read(el);return {...p.tests[i],value:r.value,bounds:r.bounds,want:r.want==='yes'}
 })
}
function download(name,obj){
 const url=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/json'}))
 const a=document.createElement('a');a.download=name;a.href=url;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
const toContract=rows=>({格式:'工作台区间契约1',用例:rows.map(r=>({产品族:r.family,参数:r.name,输入:r.value,区间:r.bounds,预期满足:r.want}))})
function fromContract(obj){
 if(obj.格式!=='工作台区间契约1'||!Array.isArray(obj.用例)||!obj.用例.length||obj.用例.length>100)throw Error('请使用本工作台导出的区间契约，包含 1 至 100 项。')
 return obj.用例.map((o,i)=>{
 if(!o||![o.产品族,o.参数,o.输入,o.区间].every(v=>typeof v==='string'&&v.trim()&&v.length<=200)||typeof o.预期满足!=='boolean')throw Error('第 '+(i+1)+' 项字段错误。')
 return {family:o.产品族,name:o.参数,value:o.输入,bounds:o.区间,want:o.预期满足}
 })
}
function conflict(p,reason){
 const n=$('#conflict')
 if(!n)return fail(reason)
 n.hidden=false;n.innerHTML=`<b>版本冲突 · 未覆盖任何记录</b><p>${esc(reason)}。当前版本为 ${esc(p.ver)}，请核对差异后重新提交。</p>${btn('rebase','基于当前版本重试')}`
 n.scrollIntoView({block:'nearest'})
}
function submitCandidate(p,t,old,confirmed=false){
 const data=read('#candidate');requireAll(data)
 if(old)data.base='过期版本'
 if(old||data.base!==p.ver)return conflict(p,'所选基准不是当前版本')
 if(p.versions.some(v=>v.label===data.label))return conflict(p,'候选版本号已存在')
 if(!confirmed)return ask('确认形成候选版本',`<p>基于 ${esc(data.base)} 版保存 ${esc(data.label)} 版只读快照，同时登记本机变更与合并申请。现有版本保留。</p>`,'confirmCandidate','确认保存候选')
 const v=snapshot(p,data.label,data.note)
 p.versions.unshift(v);p.reviews.unshift({base:data.base,label:data.label,part:t.part,task:t.id,cr:'已提出',pr:stateOf(p,t).ok?'待评审':'需复验'})
 save('候选已保存，当前工作版本未改变')
}
function verdict(p,i,approve,confirmed=false){
 const r=p.reviews[i],v=p.versions.find(o=>o.label===r.label),current=snapshot(p,'','')
 if(approve){
 if(r.base!==p.ver)return conflict(p,'候选基准已过期')
 if(JSON.stringify(v.tasks)!==JSON.stringify(current.tasks)||JSON.stringify(v.meta)!==JSON.stringify(current.meta))return conflict(p,'候选快照与当前任务已分叉')
 if(!stateOf(p,p.tasks.find(x=>x.id===r.task)).ok||r.pr==='需复验')throw Error('该候选没有有效校核。请复验后创建新候选，原快照保留。')
 }
 if(!confirmed)return ask(approve?'确认本地采纳':'退回评审',`<p>${esc(r.label)} 版仅在当前浏览器${approve?'设为当前版本':'标记为已退回'}，不执行远程操作。</p>`,(approve?'yesAccept:':'yesReject:')+i,'确认')
 if(approve){p.ver=r.label;r.cr='已完成';r.pr='本地已采纳'}else{r.cr='需修改';r.pr='已退回'}
 save(approve?'本机版本已更新':'已退回该候选')
}
const free=a=>/^(go:|open:|doc:|evidence:|left$|right$|settings$|return$|closeDrawer$|cancel$|mode$|backup$|reload$|exportTests$|rebase$|readNow$)/.test(a)
window.refreshLab=()=>paint()
window.labError=fail
window.saveLab=s=>{const ok=save(s);if(ok&&view==='search')window.scrollTo(0,0);return ok}

function switchTo(pid,tid){
 const p=db.projects.find(x=>x.id===pid)
 if(!p||tid&&!p.tasks.some(o=>o.id===tid))return
 db.current=pid;if(tid)p.selected=tid;view='task'
 if(db.readonly){paint(true);return}
 save('已切换到 '+task(p).part,true)
}
async function action(a,el){
 const p=project(),t=task(p),[op,k,j]=a.split(':')
 if(op==='cancel')return modal.close()
 if(op==='closeDrawer')return drawer.close()
 if(drawer.open)drawer.close()
 if(!free(a)&&db.readonly)return fail('审核只读，请在设置中切换。')
 if(op.startsWith('lab-'))return Lab.action(a,p,el)
 switch(op){
 case 'go':return go(k)
 case 'settings':
   if(view!=='settings'){
    prior=view
    remembered=dirty?{pid:p.id,tid:t.id,page:view,controls:[...document.querySelectorAll('main input,main select,main textarea')].map(n=>({value:n.value,checked:n.checked,type:n.type}))}:null
   }
   return go('settings')
 case 'return':
   go(prior)
   if(remembered&&remembered.pid===p.id&&remembered.tid===t.id&&remembered.page===view&&!db.readonly){
     document.querySelectorAll('main input,main select,main textarea').forEach((n,i)=>{
      const old=remembered.controls[i];if(!old||n.type!==old.type||n.type==='file')return
      n.value=old.value
      if(n.type==='checkbox'||n.type==='radio')n.checked=old.checked
     })
     dirty=true;if(view==='task')preview()
   }
   remembered=null;return
 case 'left':return draw(false)
 case 'right':return draw(true)
 case 'open':return switchTo(k,j)
 case 'editMeta':return ask('编辑当前项目与任务',`<div class="grid2">${field('name','项目名称',p.name)}${field('family','产品族',p.family)}${field('customer','客户',p.customer)}${field('product','交付对象',p.product)}<div class="wide">${area('goal','研发目标',t.goal)}</div></div><p class="muted">修改客户、产品族或交付对象后，项目任务需要复验。版本号通过版本评审管理。</p>`,'saveMeta','确认更新')
 case 'saveMeta':{
   const d=read(modal);requireAll(d)
   if(db.projects.some(x=>x!==p&&x.name===d.name))throw Error('项目重名，请换用其他名称。')
   const changed=['customer','family','product'].filter(k=>d[k]!==p[k])
   if(changed.length)for(const obj of p.tasks){obj.change++;obj.log.unshift({at:now(),reason:'项目适用范围已修改'})}
   else if(t.goal!==d.goal)mark(p,t,'任务目标已修改')
   t.goal=d.goal;delete d.goal;Object.assign(p,d);return save('项目与目标已保存')
 }
 case 'create':{
   const add=view==='add',d=read('#create');requireAll(d)
   if(!add&&db.projects.some(x=>x.name===d.name))throw Error('项目重名，请换用其他名称。')
   if(add&&p.tasks.some(x=>x.part===d.part&&x.rule.name===d.param))throw Error('同一零件已有该校核任务。')
   const nt=makeTask(d.part,d.goal,{}, {...DEFAULTS,name:d.param})
   const np=add?p:makeProject(d.name,d.family,d.customer,d.product,d.ver,nt)
   const f=$('#create [name=file]').files
   if(f.length){
     const rows=await documents(f,'实验材料','','第 1 版','项目创建时登记')
     np.docs.unshift(...rows);nt.bind['实验材料']=rows[0].id
   }
   if(add){p.tasks.push(nt);p.selected=nt.id}
   else{np.versions.push(snapshot(np,np.ver,'初始版本'));db.projects.unshift(np);db.current=np.id}
   view='task';return save(add?'已添加任务':'已创建本地项目',true)
 }
 case 'register':{
   const d=read('#register'),files=$('#register [name=files]').files
   const rows=await documents(files,d.type,d.name,d.version,d.note)
   if(rows.some((r,i)=>[...p.docs,...rows.slice(0,i)].some(o=>o.type===r.type&&o.name===r.name&&o.version===r.version)))throw Error('同名同版资料已存在。请修改编号或版次。')
   p.docs.unshift(...rows);selectedType=d.type;return save('已登记 '+rows.length+' 份资料，可选择绑定。')
 }
 case 'evidence':
 case 'doc':{
   const d=op==='doc'?p.docs.find(x=>x.id===k):bound(p,t)[Number(k)]
   if(!d){selectedType=TYPES[Number(k)];return go('files')}
   return ask('资料详情 · 只读',docPanel(d),t.bind[d.type]===d.id||db.readonly?'':'use:'+d.id,'绑定此版')
 }
 case 'use':
 case 'useNow':{
   const d=p.docs.find(x=>x.id===k),old=bound(p,t)[TYPES.indexOf(d.type)]
   if(op==='use')return ask('确认绑定到 '+t.part,`<p>${esc(d.type)}将从“${esc(old?.name||'未绑定')}”更新为“${esc(d.name+' · '+d.version)}”。已有校核与关联任务需要复验。${d.type==='条款'?'请同步核对计算规则。':''}</p>`,'useNow:'+k,'确认绑定')
   t.bind[d.type]=d.id;mark(p,t,d.type+'从 '+(old?old.name+' '+old.version:'未绑定')+' 更新到 '+d.name+' '+d.version)
   view='bind';return save('已变更绑定，请核对规则并重新校核',true)
 }
 case 'binding':
 case 'bindNow':{
   const d=formBinding(p,t)
   if(op==='binding')return ask('确认变更依据',`<p>${esc(d.changes.join('；'))}</p><p>请确认计算规则与条款一致。相关任务、校核和待评审版本需要复验。</p>`,'bindNow','确认更新')
   Object.assign(t,{bind:d.bind,rule:d.rule});mark(p,t,d.changes.join('；'));return save('绑定已更新，请重新校核')
 }
 case 'check':case 'draft':return updateValues(p,t,op==='check')
 case 'resetInput':paint();return message('已恢复最近一次保存的输入')
 case 'runExp':
 case 'draftExp':{
   const d=read('#exp')
   if(op==='draftExp'){t.draft=d;return save('草稿已保存')}
   requireAll(d)
   if(![d.value,d.control].every(x=>/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(x)))throw Error('试验值和对照值只填数字，单位请单独填写。')
   const delta=E.compare(d.value,d.control,d.unit)
   t.experiments.unshift({...d,id:id(),change:t.change,ver:p.ver,at:now(),delta,bind:clone(t.bind)})
   delete t.draft;return save('实验已记录 · 差值 '+delta+' '+d.unit)
 }
 case 'runTests':{
   const tests=recordTests(p)
   if(!tests.length)throw Error('请先添加用例。')
   const rows=tests.map(data=>{const check=E.test(data.value,data.bounds);return {data,check,pass:!check.error&&data.want===check.pass}})
   p.tests=tests;p.testRuns.unshift({at:now(),rows})
   save(rows.filter(r=>r.pass).length+' / '+rows.length+' 通过')
   return
 }
 case 'addTest':return ask('添加测试用例',`<div class="grid2">${field('family','产品族')}${field('name','参数')}${field('value','输入','5 V')}${field('bounds','区间','[4.9,5.1] V')}${pick('want','预期',[['yes','满足'],['no','不满足']],'yes')}</div>`,'newTest','保存用例')
 case 'newTest':{
   const d=read(modal);requireAll(d)
   p.tests=recordTests(p);p.tests.push({...d,want:d.want==='yes'});return save('已添加用例')
 }
 case 'remove':return ask('移除用例','<p>已完成的运行记录会保留。</p>','removeNow:'+k,'确认移除')
 case 'removeNow':p.tests=recordTests(p).filter((_,i)=>i!==Number(k));return save('已移除用例')
 case 'exportTests':return download('区间测试契约.json',toContract(recordTests(p)))
 case 'importTests':return ask('导入测试契约','<label>本地契约文件<input type="file" accept=".json" id="import"><span class="fileBtn">选择本地契约</span></label><p>确认后替换当前用例，保留历史。</p>','importNow','确认导入')
 case 'importNow':{
   const file=$('#import').files[0]
   if(!file||file.size>512000)throw Error('请选择小于 500 KB 的契约文件。')
   let obj;try{obj=JSON.parse(await file.text())}catch{throw Error('文件内容无法解析，请检查格式。')}
   p.tests=fromContract(obj);return save('已导入 '+p.tests.length+' 项用例')
 }
 case 'candidate':case 'conflict':case 'confirmCandidate':return submitCandidate(p,t,op==='conflict',op==='confirmCandidate')
 case 'rebase':{
   $('#candidate [name=base]').value=p.ver
   let i=1;while(p.versions.some(v=>v.label===p.ver+'.'+i))i++
   $('#candidate [name=label]').value=p.ver+'.'+i
   $('#conflict').hidden=true;return message('已切换到当前基准，请核对后提交')
 }
 case 'accept':case 'reject':case 'yesAccept':case 'yesReject':return verdict(p,Number(k),['accept','yesAccept'].includes(op),op.startsWith('yes'))
 case 'tools':db.tools=read('#tools');return save('本机配置意向已保存，未建立连接')
 case 'mode':db.readonly=!db.readonly;return save(db.readonly?'已切换为审核只读':'已恢复编辑',false,true)
 case 'backup':return download('研发工作台-本地记录.json',db)
 case 'reload':return dirty?ask('读取最新版本','<p>未保存的输入将被丢弃。请确认已经复制需要保留的内容。</p>','readNow','确认读取'):readBack()
 case 'readNow':return readBack()
 }
}
document.addEventListener('click',safe(async e=>{
 const el=e.target.closest('button[data-act]')
 if(!el||el.disabled)return
 if(el.dataset.busy||fileBusy)return
 el.dataset.busy='1'
 const isFile=['create','register','importNow'].includes(el.dataset.act)
 if(isFile){fileBusy=true;el.disabled=true;el.setAttribute('aria-busy','true');message('正在读取，请等待保存完成。')}
 try{await action(el.dataset.act,el)}finally{delete el.dataset.busy;if(isFile){fileBusy=false;el.disabled=false;el.removeAttribute('aria-busy')}}
}))
document.addEventListener('input',safe(e=>{
 const el=e.target
 if(el.closest('main')||el.closest('#modal'))dirty=true
 if(el.closest('#inputs')&&!e.isComposing)preview()
 if(el.name==='filter')$('#projectList').innerHTML=projectList(el.value)
 if(el.closest('[data-test]')){const old=el.closest('[data-test]').querySelector('.tag,.grow');if(old)old.outerHTML=tag('输入已改 · 待重跑','wait')}
}))
document.addEventListener('change',safe(e=>{
 const n=e.target,p=project()
 if(n.type==='file'&&n.nextElementSibling)n.nextElementSibling.textContent=(n.files.length?[...n.files].map(f=>f.name).join('、'):'选择文件')
 if(fileBusy&&n.dataset.switch){n.value=n.dataset.switch==='project'?p.id:p.selected;return}
 if(n.dataset.switch==='project')return switchTo(n.value)
 if(n.dataset.switch==='task')return switchTo(p.id,n.value)
 if(n.name==='b1')$('#bindNote').textContent=p.docs.find(d=>d.id===n.value)?.note||'请核对条款适用条件'
 if(n.name==='before'||n.name==='after'){
   const find=k=>p.versions.find(v=>v.label===$('[name='+k+']').value)||snapshot(p,'工作副本','')
   $('#diff').innerHTML=compared(p,find('before'),find('after'))
 }
}))
paint()
