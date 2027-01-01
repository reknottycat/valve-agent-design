/* 仅模块逻辑。使用 Node 内置断言和轻量输入桩，整页入口另行做真实浏览器验证。 */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const task = require('../contract/任务.json');
const sample = fs.readFileSync(path.join(__dirname,'../contract/试验单.txt'),'utf8');
const [first,second] = sample.split('\n').slice(1,3);
const controls = new Map(), errors = [];
let saved = 0;
global.window = {
  esc:v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
  saveLab:() => saved++, refreshLab:() => {}, labError:m => errors.push(m)
};
global.document = {
  addEventListener:() => {},
  getElementById:id => controls.get(id)
};
require('../src/lab.js');
const {render,action,text} = window.Lab;
const input = (id,value,checked = false) => controls.set('lab-' + id,{value,checked});
const project = {id:'主项目',part:task.对象,docs:[]};
const knowledge = p => render('knowledge',p);
const search = p => render('search',p);
const click = (id,p=project,idx=0) => action('lab-' + id,p,{dataset:{idx}});
const before = JSON.stringify(project);
assert.ok(knowledge(project).includes(first));
assert.ok(search(project).includes(task.检索.join('\n')));
assert.equal(JSON.stringify(project),before);
function enter(s,p=project) {
  input('lines',s);
  click('preview',p);
  return knowledge(p);
}
assert.match(enter(first),/新增 1 条/);
assert.equal(text(project).length,0);
input('lines',second);
click('commit');
assert.match(errors.pop(),/重新预览/);
assert.equal(saved,0);
enter(first);
click('commit');
assert.deepEqual(text(project),[{subject:'阀体',attribute:'壁厚',value:'12.45 mm',relation:'连接',object:'阀盖'}]);
click('next');
assert.ok(knowledge(project).includes(second));
assert.match(enter(second),/新增 1 条/);
click('commit');
assert.ok(knowledge(project).includes('阀体 → 阀盖 → 紧固件'));
assert.match(enter(first+'\n'+second),/重复 2 条/);
assert.match(enter('阀体的壁厚为 12.45 mm，与阀盖连接。'),/重复 1 条/);
assert.match(enter('阀盖材料为316L，连接紧固件。'),/重复 1 条/);
assert.match(enter(first+'\n'+first.replace('12.45','13')),/取值冲突/);
assert.ok(!knowledge(project).includes('确认写入'));
assert.match(enter(first.replace('12.45','12.6')),/修订 1 条/);
click('commit');
assert.equal(text(project).length,2);
assert.equal(text(project)[0].value,'12.6 mm');
assert.ok(knowledge(project).includes(first));
const other = {id:'隔离项目',docs:[{name:'试验单.txt',type:'实验材料',text:sample}]};
assert.deepEqual(text(other),[]);
input('doc',0);
click('import',other);
assert.match(knowledge(other),/新增 2 条 · 修订 0 条 · 重复 0 条 · 未识别 2 条/);
input('lines',knowledge(other).match(/id="lab-lines"[^>]*>([\s\S]*?)<\/textarea>/)[1]); // 取预览实际回填的文本
click('commit',other);
assert.equal(text(other).length,2);
assert.equal(text(other)[0].value,'12.45 mm');
assert.equal(text(project)[0].value,'12.6 mm');
console.log('通过 T09 · 五列和中文句式、写入前核对、重放去重、批内冲突、修订、上传文本与多跳、项目隔离。');

input('queries',task.检索.join('\n'));
input('demo','',true);
click('begin');
assert.match(search(project),/请先确认检索对象/);
input('choice-3','');
click('confirm');
assert.match(errors.pop(),/请明确/);
assert.ok(!project.lab.rounds);
input('choice-3','阀体');
click('confirm');
const blind = search(project);
assert.equal((blind.match(/type="checkbox"/g)||[]).length,16);
assert.doesNotMatch(blind,/规则改写|直接检索|模型自主改写|必要时确认/);
assert.match(blind,/12.6 mm/);
click('reveal');
assert.match(errors.pop(),/先锁定/);
for (let i=0;i<4;i++) for (let j=0;j<4;j++) input('mark-'+i+'-'+j,'',true);
click('lock');
assert.doesNotMatch(search(project),/规则改写|直接检索|模型自主改写|必要时确认/);
assert.match(search(project),/评分已锁定/);
const restored = JSON.parse(JSON.stringify(project));
click('reveal',restored);
const detail = search(restored);
assert.ok(detail.includes('2/4 · 50%') && detail.includes('4/4 · 100%'));
const round = restored.lab.rounds[0];
assert.ok(round.locked && round.revealed);
for (const set of round.sets) {
  assert.deepEqual(set.results.map(r=>r.method).sort(),[0,1,2,3]);
  assert.ok(set.results.every(r=>r.ok===!!r.n));
}
assert.equal(round.sets[3].target,'阀体');
assert.match(round.sets[3].results.find(r=>r.method===3).snippet,/1.6 MPa/);
const frozen = JSON.stringify(round);
click('rerun',restored);
assert.match(search(restored),/请先确认/);
click('back',restored);
input('queries','阀盖 紧固件');
input('demo','',false);
click('begin',restored);
assert.ok(search(restored).includes('关系 2'));
for (let j=0;j<4;j++) input('mark-0-'+j,'',j===0);
click('lock',restored);
click('reveal',restored);
assert.equal(restored.lab.rounds.length,2);
assert.equal(JSON.stringify(restored.lab.rounds[1]),frozen);
assert.equal(restored.lab.rounds[0].sets[0].results.filter(r=>r.ok).length,1);
assert.deepEqual(errors,[]);
input('queries','请问阀体壁厚是多少？');
input('demo','',false);
click('begin',other);
const natural = search(other);
assert.match(natural,/关系 1/);
assert.equal((natural.match(/ disabled/g)||[]).length,2);
assert.doesNotMatch(natural,/12.6 mm/);
const inert = '示例<标签>|材料|316L|连接|阀体';
assert.ok(!enter(inert,other).includes('<标签>'));
assert.equal(text(other).length,2);
console.log('通过 T08 · 四问四路、澄清拦截、盲评与揭晓、手工判定复算、复跑、知识检索和历史结果隔离。');
