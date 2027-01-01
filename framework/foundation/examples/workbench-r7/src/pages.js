/* software-rd/SW-WORKBENCH-R7-20270101/attempt-1 · 项目与试验 */
function projectForm(add){
 return `<section class="panel stack" id="create">
 ${add?'':`<div class="grid2">${field('name','项目名称') }${field('family','产品族','球阀')}${field('customer','客户','示例客户甲')}${field('product','交付对象','阀体')}${field('ver','版本','A')}</div>`}
 <div class="grid2">${field('part','零件名称及编号',add?'':'B01 阀体')}${field('param','校核参数','壁厚')}</div>${area('goal','研发目标')}
 <small>新任务预填合成工况。可在证据绑定中修改规则，绑定资料前不能通过校核。</small>
 <label>登记实验材料（可选）<input type="file" name="file" multiple><span class="fileBtn">选择本地文件</span></label><div class="row">${btn('create',add?'新增任务':'创建本地项目','primary')}${forward('task','取消')}</div></section>`
}
function projectsView(){
 return `<div class="stack"><div class="row">${btn('editMeta','编辑当前项目与目标')}${forward('new','新建项目','primary')}</div>${field('filter','查找项目或任务','','按名称、产品族、客户、交付对象、零件或版本检索。')}<div id="projectList" class="stack">${projectList('')}</div></div>`
}
function projectList(q){
 return db.projects.map(p=>{
 const rows=p.tasks.filter(t=>q.trim().toLowerCase().split(/\s+/).every(word=>[p.name,names(p),t.part,t.goal,...p.versions.map(v=>v.label)].join(' ').toLowerCase().includes(word)))
 return !rows.length?'':`<section class="panel tight"><h2>${esc(p.name)}</h2><p class="muted">${esc(names(p))}</p>${rows.map(t=>`<div class="between item">${btn('open:'+p.id+':'+t.id,t.part+' · '+t.rule.name,'link')}${badge(stateOf(p,t))}</div>`).join('')}</section>`
 }).join('')||'<p class="hint">没有匹配项。请缩短关键词。</p>'
}
function filesView(p,t){
 return `<div class="stack"><section class="panel stack" id="register"><div class="between"><h2>登记本地资料</h2>${tag('仅本机')}</div>
 <div class="grid2">${pick('type','资料类型',TYPES,selectedType)}${field('version','编号或版次','第 1 版')}</div>
 <label>选择文件（可多选）<input type="file" name="files" multiple><span class="fileBtn">选择本地文件</span></label>
 ${field('name','资料名称（无文件时必填）')}${area('note','条款、参数或摘要')}
 <small>保存名称、版次、字节数和本机文件指纹。仅摘录文本文件开头 8,000 字符。超过 32 MB 不计算指纹。图纸、模型和其他二进制原件不保存、不解析、不上传。</small>
 <div class="row">${btn('register','登记资料','primary') }${forward('bind','去绑定资料')}</div></section>
 <section class="panel stack"><h2>项目资料 · ${p.docs.length} 份</h2><div>${p.docs.map(d=>`<div class="item between"><div class="grow"><small>${esc(d.type+' · '+d.version)}${d.synthetic?' · 合成示例':''}</small>${btn('doc:'+d.id,d.name,'link')}<small>${esc(d.note.slice(0,100))}</small></div>${t.bind[d.type]===d.id?tag('已绑定','good'):btn('use:'+d.id,'绑定此版')}</div>`).join('')||'<p class="muted">尚未登记资料。</p>'}</div></section></div>`
}
function docPanel(d){
 return `<div class="tight">${dl([['类型',d.type],['名称',d.name],['编号或版次',d.version],['来源',d.synthetic?'合成示例':d.file||'手工登记'],['字节数',d.file?String(d.size):'不适用'],['文件指纹',d.hash||'无文件指纹']])}<p>${esc(d.note||'未填写摘要')}</p>${d.text?`<pre>${esc(d.text)}</pre>`:''}<small>登记记录只读。修订时请登记新版并在绑定中替换。</small></div>`
}
function bindView(p,t,s){
 const affected=impact(p,t)
 return `<section class="panel stack" id="bindForm"><div class="between"><h2>${esc(t.part)} · 证据链</h2>${forward('files','登记新版资料')}</div>
 <div class="grid2">${TYPES.map((type,i)=>pick('b'+i,type,[['','未绑定'],...p.docs.filter(d=>d.type===type).map(d=>[d.id,d.name+' · '+d.version])],t.bind[type]||'')).join('')}</div>
 <div id="bindNote" class="hint">${esc(s.files[1]?.note||'请选择对应条款，核对适用规则。')}</div>
 <div class="rule"></div><div class="between"><h2>适用规则</h2>${tag('本地可改 · 需确认')}</div>
 <div class="grid2">${field('name','校核参数',t.rule.name)}${keys.map((k,i)=>field(k,i?labels(t.rule)[i]+'条件':'参数区间',t.rule[k])).join('')}</div>
 <small>方括号含端点，圆括号不含端点。允许材料用逗号分隔。换条款时请人工转录并核对规则，原文不自动成为计算依据。</small>
 <div>${btn('binding','确认更新绑定','primary')}</div></section>
 <section class="panel stack"><h2>影响范围</h2>${result(t,s)}
 ${dl([['传播路径',[t.part+' → 校核 → 实验 → 候选评审',...affected.paths].join('；')],['关联任务',affected.linked.map(x=>x.part).join('、')||'暂无'],['已记录变更',String(t.log.length)]])}
 ${t.log.map(l=>`<div class="item"><small>${date(l.at)}</small>${esc(l.reason)}</div>`).join('')}</section>`
}
function experimentView(p,t,s){
 const parsed=/^([+-.\d]+)\s*(.+)$/.exec(t.values.x)
 const last=t.draft||t.experiments[0]||{}
 return `<section id="exp" class="panel stack"><div class="between"><h2>${esc(t.part)} · 参数对照</h2>${tag('本地计算')}</div>
 <div class="grid2">${field('parameter','参数名称',last.parameter||t.rule.name)}${field('unit','单位',last.unit||parsed?.[2]||'mm')}${field('value','试验值',last.value||parsed?.[1]||'')}${field('control','对照值',last.control||'')}</div>
 ${field('condition','工况与适用条件',last.condition||[t.values.t,t.values.p,t.values.m].join('、'))}${field('purpose','评价目标',last.purpose||t.goal)}
 <small>按同一单位计算试验值减对照值。独立对照实验不修改校核输入，也不代替真实求解或台架实验。</small>
 <div class="row">${btn('runExp','保存并计算差值','primary','run')}${btn('draftExp','保存实验草稿')}</div></section>
 <section class="panel stack"><div class="between"><h2>实验记录 · ${t.experiments.length}</h2>${forward('review','形成候选版本')}</div>
 <div>${t.experiments.map((r,i)=>`<div class="item tight"><div class="between"><b>第 ${t.experiments.length-i} 轮 · ${esc(r.parameter)}　差值 ${esc(r.delta+' '+r.unit)}</b>${r.change===t.change?tag('已计算','good'):tag('原输入已失效','bad')}</div><small>${esc(r.value+' − '+r.control+' '+r.unit+' · '+r.condition+' · '+r.ver+' 版')} · ${date(r.at)}</small><p>${esc(r.purpose)}</p></div>`).join('')||'<p class="muted">还没有对照实验。</p>'}</div><details><summary>校核记录 · ${t.runs.length} 次</summary>${historyList(t)}</details></section>`
}
function testsView(p){
 return `<section class="panel stack"><div class="between"><h2>参数化测试契约</h2>${tag('本地计算')}</div>
 <small>每项独立计算。不满足区间且预期不满足，也算测试通过。单位错误始终计为测试失败。</small>
 <div id="tests">${p.tests.map((r,i)=>`<div class="item tight" data-test="${i}"><div class="between"><h3>${esc(r.family+' · '+r.name)}</h3>${btn('remove:'+i,'移除','link')}</div>
 <div class="grid2">${field('value','输入',r.value)}${field('bounds','区间',r.bounds)}</div>
 <div class="row">${pick('want','预期',[['yes','满足'],['no','不满足']],r.want?'yes':'no')}${p.testRuns[0]?.rows[i]&&JSON.stringify(p.testRuns[0].rows[i].data)===JSON.stringify(r)?testOutcome(p.testRuns[0].rows[i]):tag('待运行')}</div></div>`).join('')}</div>
 <div class="row">${btn('runTests','运行全部用例','primary','run')}${btn('addTest','添加用例','', 'plus')}${btn('exportTests','导出契约')}${btn('importTests','导入契约')}</div>
 <small>可用单位：mm、cm、m、μm、MPa、bar、kPa、Pa、℃、K、°F、N·m、N·cm、N、kN、V、mV、A、mA、rpm、%。</small></section>
 <section class="panel tight"><h2>运行历史</h2>${p.testRuns.map((g,i)=>`<details class="item" ${i?'':'open'}><summary>${date(g.at)} · ${g.rows.filter(r=>r.pass).length} / ${g.rows.length} 通过</summary>${g.rows.map(r=>`<div class="item tight"><b>${esc(r.data.family+' · '+r.data.name)}</b><small>${esc(r.data.value+'　'+r.data.bounds)} · 预期${r.data.want?'满足':'不满足'}</small>${testOutcome(r)}</div>`).join('')}</details>`).join('')||'<p class="muted">运行后保留每组输入和实测值。</p>'}</section>`
}
const testOutcome=r=>`<div class="grow">${tag(r.pass?'通过':'失败',r.pass?'good':'bad')}　实测${r.check.error?'输入有误':r.check.pass?'满足':'不满足'}<small>${esc((r.check.norm||'')+' '+r.check.reason)}</small></div>`
function compared(p,from,to){
 const changes=[]
 ;['项目名称','产品族','客户','交付对象'].forEach((label,i)=>{if(from.meta[i]!==to.meta[i])changes.push([label,from.meta[i]+' → '+to.meta[i]])})
 const add=(name,a,b)=>{if(a!==b)changes.push([name,(a||'无')+' → '+(b||'无')])}
 const doc=v=>{const d=p.docs.find(x=>x.id===v);return d&&d.name+' · '+d.version}
 for(const t of to.tasks){
 const old=from.tasks.find(x=>x.id===t.id)
 if(!old){changes.push([t.part,'新增任务']);continue}
 const prefix=t.part+' · '
 add(prefix+'目标',old.goal,t.goal)
 for(const [i,k] of keys.entries()){
 add(prefix+labels(t.rule)[i],old.values[k],t.values[k])
 add(prefix+labels(t.rule)[i]+'规则',old.rule[k],t.rule[k])
 }
 add(prefix+'参数名',old.rule.name,t.rule.name)
 for(const type of TYPES)add(prefix+type,doc(old.bind[type]),doc(t.bind[type]))
 if(old.change!==t.change)add(prefix+'变更次数',String(old.change),String(t.change))
 if(old.run!==t.run)changes.push([prefix+'校核',old.run?'有新校核记录':'新增校核记录'])
 if(old.experiment!==t.experiment)changes.push([prefix+'实验',old.experiment?'有新实验记录':'新增实验记录'])
 }
 return changes.length?dl(changes):'<small>当前两版没有字段差异。</small>'
}
function reviewView(p,t,s){
 const live=snapshot(p,'工作副本',''),base=p.versions.find(v=>v.label===p.ver)
 return `<section class="panel stack"><div class="between"><h2>提交候选版本</h2>${tag('本地评审 · 需确认')}</div>
 <div id="candidate" class="grid2">${pick('base','基于版本',p.versions.map(v=>v.label),p.ver)}${field('label','候选版本号',p.ver+'.1')}<div class="wide">${field('note','变更说明','复核 '+t.part+t.rule.name)}</div></div>
 <p class="muted">记录项目任务快照，仅按发起任务的校核状态评审。未通过时可留档，禁止采纳。评审仅在本机模拟，不连接远程仓库。</p><div class="row">${btn('candidate','形成候选版本','primary')}${btn('conflict','模拟旧版提交')}</div>
 <div id="conflict" hidden class="warn"></div></section>
 <section class="panel stack"><h2>变更申请（CR）与合并申请（PR）</h2>${p.reviews.map((r,i)=>{
 const v=p.versions.find(x=>x.label===r.label),old=p.versions.find(x=>x.label===r.base)
 return `<div class="item tight"><div class="between"><b>${esc(r.base+' → '+r.label)}</b><div class="row">${tag('CR · '+r.cr)}${tag('PR · '+r.pr)}</div></div><p>${esc(v.note)}</p><small>${date(v.at)} · ${esc(r.part)}</small>${compared(p,old,v)}
 ${['待评审','需复验'].includes(r.pr)?`<div class="row">${btn('accept:'+i,'确认采纳到本机')}${btn('reject:'+i,'退回')}</div>`:''}</div>`
 }).join('')||'<small>尚未提出申请。</small>'}</section>
 <section class="panel stack"><h2>版本差异</h2><div class="grid2">${pick('before','原版本',p.versions.map(v=>v.label),p.ver)}${pick('after','对比版本',[['','工作副本'],...p.versions.map(v=>v.label)],'')}</div><div id="diff">${compared(p,base,live)}</div><details><summary>只读快照 · ${p.versions.length} 个</summary>${p.versions.map(v=>`<div class="item tight"><b>${esc(v.label)} 版 · ${esc(v.note)}</b>${v.tasks.map(o=>`<small>${esc(o.part+' · '+vals(o))}</small>`).join('')}</div>`).join('')}</details></section>`
}
function settingsView(){
 return `<section class="panel stack"><h2>工作区模式</h2><div class="row">${tag(db.readonly?'审核只读':'可编辑')}${btn('mode',db.readonly?'切换为可编辑':'切换为审核只读')}</div><small>只读模式阻止修改项目数据，属于本机演示，不提供身份鉴权。</small></section>
 <section class="panel stack" id="tools"><h2>工具与连接</h2>${pick('software','专业软件',['未接入','结构求解器（模拟）','三维设计软件（模拟）'],db.tools.software)}${pick('mcp','工具协议（MCP）',['未接入','本机示例（模拟）'],db.tools.mcp)}${pick('model','抽取与改写模型',['本地模拟','本地模拟 · 人工复核'],db.tools.model)}<small>仅保存配置意向。不会连接设备、启动软件、发送文件或调用外部模型。</small><div class="row">${btn('tools','保存设置','primary')}${btn('return','返回原工作面')}</div></section>
 <section class="panel tight"><h2>本机保存</h2><p class="muted">数据保存在当前浏览器和打开位置。换设备、移动文件或清除浏览器数据可能导致记录不可用。导出文件含登记的文本摘要，请妥善保管。</p><div class="row">${btn('backup','导出本地记录')}${btn('reload','重新读取本机保存')}</div></section>`
}
