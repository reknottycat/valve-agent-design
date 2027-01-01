const run=require('./浏览器.cjs')
const entry='../deliverables/R7-研发工作台-离线版.html'
const digest='b750a990e6d11a8f8248739fdbf8b9e2c4137665361f48abd7605bb3415b5a4a'
run('R7',entry,digest,async({contract:k,source,assert,fresh,txt,exact,loc,see,gone,tap,select,fill,upload,refresh,photo,start,end,size,results,page})=>{
 const form=i=>loc('input:visible,textarea:visible').nth(i)
 const button=name=>page().getByRole('button',{name,exact:true}).first()
 const current='复核 B01 阀体壁厚'
 const sample=async()=>{await fresh();await see(current)}
 const full={fullPage:true}
 const experiment=async()=>{
   await tap('实验记录');await see('B01 阀体 · 参数对照')
   for(const [i,j] of [[0,0],[1,2],[2,1],[4,4]]) assert.equal(await form(i).inputValue(),String(k.实验[j]))
   await fill('对照值',k.实验[3],form(3));await fill('评价目标',k.实验[5],form(5))
   await tap('保存并计算差值');await see('第 1 轮 · 壁厚','差值 -0.05 mm','已计算','比较壁厚',k.实验[4])
 }
 const confirm=async()=>{
   await tap('形成候选版本');await see('确认形成候选版本','现有版本保留')
   await tap('确认保存候选');await see('A → A.1','CR · 已提出','只读快照 · 2 个')
 }
 const candidate=async()=>{
   await tap('形成候选版本');await see('提交候选版本','新增实验记录')
   await confirm();await refresh();await see(current,'实验记录 · 1')
   await tap('版本评审');await see('A → A.1','CR · 已提出','只读快照 · 2 个','新增实验记录')
 }
 await sample()
 start('T01','打开文件后首页')
 await see(current,'当前对象','B01 阀体','绑定证据','5 / 5 · 管理','承压壁厚','阀体实体','台架试验单')
 await photo('桌面对象')
 end('全',true,'打开文件直接进入 B01 阀体，右栏显示标准、4.2 条、参数 P-04、模型 M-02 和实验材料 E-07。无须再点击。')
 start('T12','样例 B01 对象')
 await tap('设置');await see('工具与连接','专业软件','工具协议（MCP）','本机示例（模拟）')
 await photo('设置')
 await tap('返回原工作面');await see(current,'保存并校核','绑定证据')
 end('全',true,'设置中同组可见专业软件和 MCP。返回原工作面恢复 B01。未连接任何软件。')
 start('T04','样例 B01 对象')
 await experiment()
 await photo('壁厚结果')
 end('全',true,'逐一核对预填的壁厚、单位、试验值及工况等于冻结输入。填写对照值及评价目标，保存并计算，看到第 1 轮及差值 -0.05 mm。未调用求解器。',{预填核对:['壁厚','mm','12.45',k.实验[4]]})
 start('T14','T04 结果及同一对象的上下文')
 await see('本地计算','-0.05 mm','比较壁厚','12.45 − 12.5 mm','人工介入')
 await photo('实验上下文')
 await tap('返回任务');await see('任务目标','工具 · 本地区间与材料校核器','人工介入','下一步','保存并校核')
 await photo('任务上下文')
 const cols={'目标':'比较壁厚及任务目标','输入':'试验值与对照、工况','工具':'本地计算，关联任务有本地区间与材料校核器','结果':'第 1 轮 -0.05 mm','失败原因':'T06 同一对象超界后显示具体原因','人工介入':'校核前需要，校核通过后无需','下一步':'按状态提示保存并校核或修正工况或条款'}
 end('全',true,'实验及返回后的关联任务显示目标、输入、工具、结果、人工介入与下一步。失败原因由 T06 同一对象超压、超温、材料错误分别核证。',{七项:cols,失败截图:'R7/T06-条件2.png'})
 await tap('实验记录');await see('第 1 轮 · 壁厚')
 start('T05','T04 结果')
 await candidate();await see('PR · 需复验')
 await photo('刷新后基线',full)
 end('全',true,'由实验页进入版本评审，再次点击形成候选版本并确认。刷新后回到任务，需重新打开版本评审，A → A.1 及新增实验记录可见。未校核的候选 PR 需复验。')
 await sample()
 start('T02','打开文件后首页')
 await tap('新建');await see('项目名称','产品族','客户','交付对象','版本')
 const defaults=[]
 for(let i=1;i<=4;i++)defaults.push(await form(i).inputValue())
 assert.deepEqual(defaults,k.项目.slice(1))
 await fill('项目名称',k.项目[0],form(0));await fill('研发目标',k.实验[5],form(7))
 await upload(loc('input[type=file]').first());await see('试验单.txt')
 await photo('建项与结构化字段')
 await tap('创建本地项目');await see(current,'试验单.txt','1 / 5 · 管理','比较壁厚')
 await refresh();await see('试验台甲','试验单.txt','比较壁厚','1 / 5 · 管理','缺少标准、条款、参数、三维模型绑定')
 await photo('刷新后试验单')
 end('全',true,'刷新可见项目、目标及所登记实验材料，明确还缺四种绑定。结构化字段预填与冻结值逐一核对相同。',{已登记字段:defaults})
 start('T03','T02 项目首页')
 await tap('全部项目');await see('查找项目或任务','球阀 · 示例客户甲 · 阀体 · A')
 const lookup=button('B01 阀体 · 壁厚')
 const search=[]
 for(let i=1;i<=4;i++){
   const q=k.项目.map((s,j)=>j===i?s+'错':s).join(' ')
   await fill('查找项目或任务',q,form(0))
   await see('没有匹配项');search.push([q,0])
 }
 await fill('查找项目或任务',k.项目.join(' '),form(0))
 await see('球阀 · 示例客户甲 · 阀体 · A')
 assert.equal(await page().getByRole('button',{name:'B01 阀体 · 壁厚',exact:true}).count(),1)
 search.push([k.项目.join(' '),1])
 await photo('按四字段定位')
 await tap('B01 阀体 · 壁厚',lookup);await see(current,'试验台甲','比较壁厚','试验单.txt')
 end('全',true,'T02 建项时在四个独立字段中保存了球阀、示例客户甲、阀体、A。逐个替换其中一个字段为错误值均无结果。按项目名和四字段可唯一打开该目标。',{查询与结果数:search,字段截图:'R7/T02-建项与结构化字段.png'})
 await sample()
 start('T06','样例 B01 对象')
 await see('[12,13] mm','[0,1.6] MPa','[-20,100] ℃')
 await fill('壁厚','1.245 cm',form(0))
 const inputs=['壁厚','压力','温度','材料']
 const cases=[[[1,'16 bar']],[[1,'17 bar']],[[1,'16 bar'],[2,'101 ℃']],[[2,'80 ℃'],[3,'304']],[[3,'316L']]]
 const reasons=['校核通过','压力：1.7 MPa 超出 [0,1.6] MPa','温度：101 ℃ 超出 [-20,100] ℃','材料：304 不在 316L 中','校核通过']
 const observations=[]
 for(const [i,changes] of cases.entries()){
   for(const [n,v] of changes)await fill(inputs[n],v,form(n))
   await tap('保存并校核');await see('校核历史 · '+(i+1)+' 次',reasons[i])
   if(i===0||i===4)await see(/换算后.*12\.45 mm.*1\.6 MPa.*80 ℃.*316L/,'人工介入 · 无需')
   else await see('未通过校核','失败原因 · '+reasons[i],'人工介入 · 需要','修正工况或条款')
   observations.push({输入:await Promise.all(inputs.map((_,j)=>form(j).inputValue())),输出:(await txt()).split('\n').filter(l=>/^失败原因|^换算后|^校核通过$|^未通过校核$|^人工介入 · /.test(l))})
   await photo('条件'+(i+1),full)
 }
 end('全',true,'1.245 cm、16 bar 换算为 12.45 mm、1.6 MPa，闭区间通过。17 bar、101 ℃、304 各有独立失败解释。恢复后第 5 次通过。',{观察:observations})
 await sample();await tap('保存并校核');await see('校核通过')
 await experiment();await candidate();await see('PR · 待评审')
 start('T07','成功校核一次、完成 T04 实验并形成候选后刷新，进入评审')
 await photo('变更前待评审',full)
 await tap('任务与校核');await fill('压力','17 bar',form(1));await tap('仅保存变更')
 await see('原校核已失效','压力从 16 bar 改为 17 bar','1 项校核，1 项实验','校核历史 · 1 次')
 await photo('变更为17bar')
 await tap('证据绑定');await see('B01 阀体 → 校核 → 实验 → 候选评审','压力从 16 bar 改为 17 bar')
 await photo('绑定的传播路径',full)
 await tap('实验记录');await see('原输入已失效','第 1 轮 · 壁厚')
 await tap('版本评审');await see('CR · 有变更','PR · 需复验','16 bar → 17 bar')
 await tap('确认采纳到本机');await see('版本冲突 · 未覆盖任何记录','候选快照与当前任务已分叉','PR · 需复验')
 await photo('受影响的候选',full)
 await tap('任务与校核');await fill('压力','16 bar',form(1));await tap('仅保存变更')
 await see('原校核已失效','压力从 17 bar 改为 16 bar','校核历史 · 1 次')
 await photo('仅改回仍失效')
 await tap('保存并校核');await see('校核通过','校核历史 · 2 次')
 await photo('重新校核通过')
 await tap('实验记录');await see('原输入已失效','校核记录 · 2 次')
 await photo('原实验仍失效')
 await tap('版本评审');await see('PR · 需复验','CR · 有变更')
 end('全',true,'17 bar 令原校核、实验失效，原候选从待评审变成需复验。采纳按钮仍可点击，点击后报分叉冲突，阻止采纳。只改回 16 bar 仍为失效。手工复验后生成第 2 条校核，旧实验仍失效，原 PR 仍待复验。样例无下游任务，只验证记录和候选传播。')
 await sample()
 start('T08','样例首页')
 await tap('检索盲测');await see('四路盲测','加入四条合成对照资料')
 assert.equal(await form(0).inputValue(),k.检索.join('\n'))
 assert.equal(await form(1).isChecked(),true)
 await tap('开始盲测');await see('请先确认检索对象','“压力上限”指哪个对象？')
 await tap('确认并开始');await see('请明确每个有歧义的查询对象')
 await photo('未选择对象时')
 await select('阀体',loc('select:visible').last());await tap('确认并开始')
 await see('盲评首条结果','已确认对象 · 阀体','9 条检索资料','锁定评分')
 const methods=['直接检索','规则改写','模型自主改写（模拟）','必要时确认']
 const noKeys=s=>assert(methods.every(v=>!s.includes(v))&&!s.includes('首条相关率'))
 const before=await txt();noKeys(before)
 const cards=[...before.matchAll(/答案([甲乙丙丁])\n([^\n]+)/g)]
 assert.equal(cards.length,16)
 const rubric=['阀体壁厚有测值或范围','壳体厚度接受同义的阀体壁厚，须有测值或范围','须给出密封圈材料','选择阀体，须为阀体压力上限，密封圈压力不相关']
 const thickness=s=>/阀体/.test(s)&&/壁厚/.test(s)&&/12\.45 mm|\[12,13\] mm/.test(s)
 const relevant=[thickness,thickness,s=>/密封圈.*材料.*氟橡胶/.test(s),s=>/阀体.*压力上限.*1\.6 MPa/.test(s)]
 const judged=[]
 for(const [i,[,key,line]] of cards.entries()){
   const q=Math.floor(i/4),pt=Number(relevant[q](line))
   const label='第 '+(q+1)+' 题答案'+key+'相关'
   const box=page().getByRole('checkbox',{name:label,exact:true})
   if(pt)await tap(label,box)
   assert.equal(await box.isChecked(),!!pt)
   judged.push({题号:q+1,查询:k.检索[q],答案:key,首条:line,判分:pt})
 }
 await photo('揭晓前盲评',full)
 await tap('锁定评分');await see('评分已锁定','揭晓策略')
 const locked=await txt();noKeys(locked)
 assert.equal(await loc('input[type=checkbox]:visible').count(),0)
 const marks=[...locked.matchAll(/答案([甲乙丙丁]) (?:相关 · )?([01]) 分\n([^\n]+)/g)]
 assert.deepEqual(marks.map(m=>[m[1],+m[2],m[3]]),judged.map(j=>[j.答案,j.判分,j.首条]))
 await photo('锁定评分',full)
 await tap('揭晓策略');await see('首条相关率','逐条复核',...methods)
 const revealed=await txt(),rows=[...revealed.matchAll(/答案([甲乙丙丁]) · ([^ \n]+) (?:相关 · )?([01]) 分\n([^\n]+)\n([^\n]+)/g)]
 assert.equal(rows.length,16)
 for(const [i,[,key,method,point,line,detail]] of rows.entries()){
   const j=judged[i]
   assert.deepEqual([key,+point,line],[j.答案,j.判分,j.首条])
   assert(methods.includes(method))
   Object.assign(j,{揭晓策略:method,揭晓分数:+point,命中说明:detail})
 }
 const scores={}
 for(const method of methods){
   const selected=judged.filter(j=>j.揭晓策略===method)
   assert.deepEqual(selected.map(j=>j.题号),[1,2,3,4])
   const points=selected.map(j=>j.判分),sum=points.reduce((a,b)=>a+b,0)
   const metric=sum+'/4 · '+sum*25+'%'
   assert(revealed.includes(method+'\n'+metric))
   scores[method]={逐题:points,复算与页面相同:metric}
 }
 await photo('策略与得分',full)
 end('全',true,'四条冻结问题，样例项目含四条合成对照共九条资料。压力上限未选对象时受阻，选择阀体后逐一判首条。盲评及锁定时均无答案与策略对应；揭晓后逐项比对，16 条结果和分值均未变。改写为词表模拟。',{首条口径:rubric,分数:scores,明细:judged})
 await sample()
 start('T09','样例首页')
 await tap('知识关系')
 for(const i of [1,2]){
   await fill('五列知识',source[i],form(0));await tap('预览增量')
   await see('写入前核对','新增 1 条 · 修订 0 条 · 重复 0 条 · 未识别 0 条')
   await photo('增量预览'+i,full)
   await tap('确认写入');await see('已确认关系 · '+i+' 条','上次写入 · 新增 1 条','阀体 → 阀盖')
 }
 await tap('追溯关系')
 await see('阀体 → 阀盖 → 紧固件','第 1 条 · 连接（壁厚 12.45 mm） → 第 2 条 · 连接（材料 316L）','手动录入')
 await photo('两跳关系',full)
 end('全',true,'每次写入新增一条，确认后看到阀体经阀盖到紧固件的两跳路径，含关系编号、属性值及手动录入来源。')
 await sample()
 start('T10','样例首页')
 await tap('回归与泛化');await tap('运行全部用例')
 await see('4 / 4 通过','紧固件 · 预紧扭矩','密封圈 · 截面直径','轴承 · 径向载荷','电子设备 · 电源电压','24 N·m 在允许区间内','3.6 mm 超出 [3.4,3.6) mm','3000 N 在允许区间内','5.1 V 在允许区间内')
 const orig=(await txt()).split('运行历史').at(-1).split('当前对象')[0].trim()
 await photo('初始四项',full)
 await fill('紧固件输入','2700 N·cm',form(0));await tap('运行全部用例')
 await see('3 / 4 通过','失败　实测不满足','27 N·m 超出 [22,26] N·m','4 / 4 通过')
 await photo('修改后重跑',full)
 end('全',true,'初始四项均符合预期，包括密封圈恰好位于开区间端点且预期不满足。紧固件改为 2700 N·cm 后，27 N·m 超界，降为 3/4。失败文案中换算值重复出现。',{初次记录:orig,变更后记录:(await txt()).split('运行历史').at(-1).split('当前对象')[0].trim()})
 await sample()
 start('T11','样例首页')
 await fill('压力','15 bar',form(1));await tap('保存并校核');await see('校核通过')
 await tap('版本评审');await see('B01 阀体 · 压力','16 bar → 15 bar')
 await tap('模拟旧版提交');await see('版本冲突 · 未覆盖任何记录','所选基准不是当前版本','只读快照 · 1 个')
 await photo('旧版冲突')
 await tap('基于当前版本重试');await gone('基于当前版本重试')
 await confirm();await see('PR · 待评审','16 bar → 15 bar')
 await tap('只读快照 · 2 个')
 await see('A 版 · 初始样机','A.1 版 · 复核 B01 阀体壁厚','B01 阀体 · 壁厚 12.45 mm · 压力 16 bar','B01 阀体 · 壁厚 12.45 mm · 压力 15 bar')
 await photo('重试后双快照',full)
 end('全',true,'16→15 bar 显示字段差异。旧版模拟触发冲突而未覆盖。重试后再次形成并确认候选，CR 已提出、PR 待评审。A 与 A.1 快照分别保留 16、15 bar。')
 const mobile=[]
 for(const w of [390,375,430]){
   await fresh(w);await see(current)
   if(w===390)start('T13','390×844 打开文件后首页')
   const before=await txt()
   const central=!before.includes('项目导航')&&!before.includes('对象与证据')
   mobile.push({...(await size('默认')),中央:central})
   if(w===390)await photo('手机中央')
   await tap('导航');await see('项目导航','当前项目','当前任务')
   mobile.push(await size('导航'))
   if(w===390)await photo('手机导航')
   await tap('返回');await gone('项目导航')
   await tap('证据');await see('对象与证据','绑定证据','台架试验单')
   mobile.push(await size('上下文'))
   if(w===390)await photo('手机上下文')
   await tap('返回');await gone('对象与证据');await see(current,'保存并校核')
   mobile.push({...(await size('返回')),原任务:true})
   if(w===390)end('全',true,'默认 B01 任务，两侧均可开关后回到同一任务。主路径计步计时为 390，其余宽度同样逐状态检查。',{视口:mobile})
 }
 if(!mobile.every(v=>!v.横向溢出&&v.中央!==false))Object.assign(results.任务.T13,{成功:false,实测:'两侧可开关，但存在首屏布局或横向溢出问题，见逐状态记录。'})
})
