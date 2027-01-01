/* software-rd/SW-WORKBENCH-R7-20270101/attempt-1 · 工作面 */
const $=q=>document.querySelector(q)
const esc=window.esc=v=>String(v??'').replace(/[<>&"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const paths={
 logo:'M2 6l10 6-10 6zM22 6L12 12l10 6zM12 12V4M8 4h8',menu:'M3 5h18M3 12h18M3 19h18',
 plus:'M12 5v14M5 12h14',next:'M9 5l7 7-7 7',close:'M5 5l14 14M19 5L5 19',back:'M20 12H4M11 5l-7 7 7 7',
 task:'M4 3h16v18H4zM8 8h8M8 13l2.5 2.5L16 10',files:'M3 6V4h7l2 3h9v13H3zM3 10h18',
 bind:'M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
 experiment:'M9 3h6M10 3v7L4 20a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1L14 10V3M8 14h8',
 search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
 knowledge:'M9 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0M21 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M9 7l6 4m-6 6 6-4',
 tests:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 17l3 3 5-6',
 review:'M6 8a3 3 0 1 0 0-6 3 3 0 1 0 0 6M6 22a3 3 0 1 0 0-6 3 3 0 1 0 0 6M18 8a3 3 0 1 0 0-6 3 3 0 1 0 0 6M6 8v8m12-8c0 6-9 3-12 8',
 settings:'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7zM13 10h4v4h-4zM7 16h4v4H7z',
 cube:'M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7 4.8l9 5',doc:'M5 2h10l4 4v16H5zM14 2v5h5M9 11h6m-6 4h5',
 check:'M4 12l5 5L20 6',right:'M3 4h18v16H3zM14 4v16',run:'M6 4l13 8-13 8z'
}
const icon=k=>k?`<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]||paths.doc}"/></svg>`:''
const btn=(a,n,c='',i='',extra='')=>`<button type="button" class="${c}" data-act="${esc(a)}" ${extra}>${icon(i)}${esc(n)}</button>`
const tag=(s,c='')=>`<span class="tag ${c}">${esc(s)}</span>`
const field=(key,label,v='',hint='',extra='')=>`<label>${esc(label)}<input name="${key}" value="${esc(v)}" autocomplete="off" ${extra}>${hint?`<small>${esc(hint)}</small>`:''}</label>`
const area=(key,label,v='',extra='')=>`<label>${esc(label)}<textarea name="${key}" rows="3" ${extra}>${esc(v)}</textarea></label>`
const opts=(a,v)=>a.map(item=>{const [key,label]=Array.isArray(item)?item:[item,item];return `<option value="${esc(key)}" ${key===v?'selected':''}>${esc(label)}</option>`}).join('')
const pick=(key,label,a,v)=>`<label>${esc(label)}<select name="${key}">${opts(a,v)}</select></label>`
const dl=a=>`<dl class="meta">${a.map(([name,value])=>`<dt>${esc(name)}</dt><dd>${esc(value||'—')}</dd>`).join('')}</dl>`
const date=v=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'未保存'
const views={task:'任务与校核',files:'资料登记',bind:'证据绑定',experiment:'实验记录',knowledge:'知识关系',search:'检索盲测',tests:'回归与泛化',review:'版本评审',settings:'工作台设置',projects:'项目与任务',new:'新建项目',add:'新增任务'}
const forward=(v,n,c='link')=>btn('go:'+v,n||views[v],c)
const badge=s=>tag(s.label,s.ok?'good':s.stale||!s.check.pass?'bad':'wait')
const project=()=>db.projects.find(p=>p.id===db.current)
const task=p=>p.tasks.find(t=>t.id===p.selected)
const labP=p=>({...p,part:task(p).part})
const heading=(p,t,state)=>`<div class="title"><div class="crumb">${esc([p.family,p.customer,p.product,p.ver+' 版'].join('　/　'))}</div><div class="between"><h1>${esc(view==='task'?'复核 '+t.part+t.rule.name:views[view])}</h1>${view==='task'?badge(state):btn('go:task','返回任务','link','back')}</div></div>`
function header(p){
  return `${btn('left','导航','plain leftOpen','menu')}<div class="brand"><span class="logo">${icon('logo')}</span><span><span class="wideTop">阀门</span>研发工作台</span></div><span class="bar wideTop"></span><b class="clamp wideTop">${esc(p.name)}</b><span class="wideTop">${tag(p.ver+' 版')}</span><span class="grow"></span><span class="status wideTop"><i class="dot ${pending||!persistent?'amber':''}"></i>${!persistent?'仅本次打开有效':pending?'有更新待处理':db.rev?'已保存到本机':'离线 · 示例数据'}</span>${btn('right','证据','plain rightOpen','right')}${btn('settings','设置','plain','settings')}`
}
function sidebar(p,t){
  const links=names=>`<div class="navlist">${names.map(k=>btn('go:'+k,views[k],'nav '+(view===k?'active':''),k,view===k?'aria-current="page"':'')).join('')}</div>`
  return `<nav class="sidebar"><div class="tight">
  <div class="between"><b>当前项目</b>${btn('go:new','新建','plain','plus')}</div>
  <select aria-label="切换项目" data-switch="project">${opts(db.projects.map(o=>[o.id,o.name]),p.id)}</select>
  <div class="between"><span class="muted">${esc(p.family+' · '+p.ver+' 版')}</span>${forward('projects','全部项目','plain')}</div></div>
  <div class="tight"><div class="between"><b>当前任务</b>${btn('go:add','新增','plain','plus')}</div>
  <select aria-label="切换任务" data-switch="task">${opts(p.tasks.map(o=>[o.id,o.part+' · '+o.rule.name]),t.id)}</select>
  ${links(['task','files','bind','experiment'])}</div>
  <div><div class="sideLabel">验证与评审</div>${links(['knowledge','search','tests','review'])}</div>
  <div class="foot tight"><small>${db.readonly?'审核只读':'可编辑'} · 本地工作区</small><small>R7　合成示例，供流程验证</small></div></nav>`
}
function context(p,t,s){
  const a=impact(p,t), refs=s.files.filter(Boolean).length
  return `<div class="stack"><div class="sideBlock stack"><div class="between"><h2>当前对象</h2>${tag(db.readonly?'只读':'可编辑')}</div>
  <div class="row"><span class="tile">${icon('cube')}</span><div class="grow"><b>${esc(t.part)}</b><small>${esc(p.product+' · '+p.ver+' 版 · '+p.customer)}</small></div></div>
  ${dl([['最近校核',s.latest?date(s.latest.at):'尚未运行'],['人工介入',s.ok?'无需介入':s.reason?'需要，处理下列原因':'需要，核对输入并运行']])}</div>
  <div class="sideBlock"><div class="between"><h2>绑定证据</h2>${forward('bind',refs+' / 5 · 管理')}</div>
  ${s.files.map((d,i)=>`<button type="button" class="evidenceLink" data-act="evidence:${i}">${icon(['doc','bind','settings','cube','experiment'][i])}<span class="grow"><small>${TYPES[i]}${d?' · '+esc(d.version):''}</small>${d?esc(d.name):'<span class="blue">选择资料</span>'}</span>${icon('next')}</button>`).join('')}</div>
  <div class="tight"><h2>变更影响</h2><p class="muted">${esc(s.reason||t.log[0]?.reason||'修改工况、条款或模型后，原校核结论将保留为历史记录。')}</p>
  ${dl([['关联对象',a.linked.map(o=>o.part).join('、')||'暂无下游任务'],['受影响记录',(s.stale||t.experiments.some(r=>r.change!==t.change))?t.runs.filter(r=>r.change!==t.change).length+' 项校核，'+t.experiments.filter(r=>r.change!==t.change).length+' 项实验':'无待复验记录']])}
  ${a.paths.length?`<small>${esc(a.paths.join('　'))}</small>`:''}<div>${forward('review','查看版本与变更')}</div></div></div>`
}
function drawing(t){
  if(t.part!=='B01 阀体')return `<div class="blueprint"><div class="tight" style="justify-items:center">${icon('cube')}<b>${esc(t.part)}</b><small>暂无几何预览</small></div></div>`
  return `<div class="blueprint"><svg viewBox="0 0 400 202" role="img" aria-label="合成阀体剖面示意，非工程图">
  <defs><pattern id="metal" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="6" height="6" fill="#d5e6f4"/><path d="M0 0V6" stroke="#90b4d2" stroke-width="1.5"/></pattern>
  <g id="upper" stroke="#294e6f" stroke-width="1.6" stroke-linejoin="round">
  <path fill="url(#metal)" d="M44 105V55h22v15h51l24-23h34V34h50v13h34l24 23h51V55h22v50h-16V87h-71l-26-22h-86l-26 22H60v18Z"/>
  <path d="M44 63h22v9H44zM334 63h22v9h-22z" fill="#f3f8fd"/><path d="M66 70v17m51-17v17m166-17v17m51-17v17M175 47h50" fill="none"/>
  <path d="M127 91h19v14h-19zm127 0h19v14h-19z" fill="#577792"/></g></defs>
  <use href="#upper"/><use href="#upper" transform="translate(0 210) scale(1 -1)"/>
  <g stroke="#294e6f" stroke-width="1.6"><path d="M190 13h20v48h-20z" fill="#f4f9ff"/><path d="M169 11h62v9h-62z" fill="#8cafcc"/>
  <circle cx="200" cy="105" r="52" fill="#f4f9ff"/><path d="M151 87h98v36h-98z" stroke="none" fill="#e1effc"/><path d="M151 87h98m-98 36h98" fill="none"/></g>
  <path d="M21 105h358M200 4v194" stroke="#7193b0" stroke-dasharray="14 3 2 3"/><g stroke="#0861bb" stroke-width="1.5" fill="none"><path d="M68 71h48v15H68z" fill="#77baff" fill-opacity=".72"/><path d="M91 76V32H41"/><circle cx="91" cy="76" r="3" fill="#0861bb"/><path d="M265 53l24-25h72"/></g>
  <g font-size="13" fill="#084f95" font-weight="600"><text x="41" y="25">${esc(t.values.x).slice(0,22)}</text><text x="291" y="21">B01 阀体</text></g></svg><span class="caption">剖面示意 · 非工程图</span></div>`
}
const keys=['x','p','t','m']
const labels=r=>[r.name,'压力','温度','材料']
const vals=t=>keys.map((k,i)=>labels(t.rule)[i]+' '+t.values[k]).join(' · ')
function result(t,s){
  return `<div class="result ${s.ok?'ok':s.reason?'no':''} tight"><div class="between"><b>${s.ok?'校核通过':s.stale?'原校核已失效':s.reason?'未通过校核':'尚未校核'}</b><span class="muted">人工介入 · ${s.ok?'无需':'需要'}</span></div>
  <p>${esc(s.reason?'失败原因 · '+s.reason:(s.ok?'四项输入均在适用范围内，五项依据已关联。':'请核对测点、工况和证据版本，再运行本地校核。'))}</p>
  <div class="row"><small>下一步</small>${s.missing.length?forward('bind',s.next):s.ok?forward(t.experiments.length?'review':'experiment',s.next):`<b>${s.next}</b>`}</div></div>`
}
function taskView(p,t,s){
  return `<div class="taskTop">${drawing(t)}<div class="brief stack"><div class="tight"><h2>任务目标</h2><p>${esc(t.goal)}</p></div><div class="rule"></div><div class="muted">工具 · 本地区间与材料校核器<br>按合成规则计算，未调用工程求解器</div></div></div>
  <section class="panel stack"><div class="between"><h2>校核输入</h2>${forward('bind','核对条款与绑定')}</div>
  <div id="inputs" class="grid4 values">${keys.map((k,i)=>field(k,labels(t.rule)[i],t.values[k],t.rule[k])).join('')}</div>
  <div id="live" class="muted" aria-live="polite"></div><div class="row">${btn('check','保存并校核','primary','run')}${btn('draft','仅保存变更')}${btn('resetInput','还原输入','link')}</div></section>
  <section class="panel stack"><div class="between"><h2>校核结果</h2>${forward('experiment','实验记录 · '+t.experiments.length)}</div>${result(t,s)}</section>
  <details class="panel"><summary>校核历史 · ${t.runs.length} 次</summary>${historyList(t)}</details>`
}
function historyList(t){return t.runs.map(r=>`<div class="item tight"><div class="between">${tag(r.pass?'通过':'未通过',r.pass?'good':'bad')}${r.change!==t.change?tag('已失效','bad'):tag('当前输入')}<small>${date(r.at)} · ${esc(r.ver)} 版</small></div><p>${esc(r.summary)}</p><small>${esc(r.reason||'全部条件满足')} · ${esc(r.refs.join(' / '))}</small></div>`).join('')||'<p class="muted">尚无运行记录。</p>'}
