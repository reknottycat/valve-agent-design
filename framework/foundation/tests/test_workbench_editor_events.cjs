'use strict';
// Node DOM simulation, not a real browser or native IME test.
// Usage: node test-workbench-v1.2.cjs [HTML file]
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const html=fs.readFileSync(process.argv[2]||path.join(__dirname,'C-workbench-v1.2.html'),'utf8');
const js=html.split('<script>')[1].split('</script>')[0];
function createHarness(protocol){
  const nodes=new Map(), listeners={}; let mounts=0, events=0;
  function node(id,dataset={}){
    let h='';return {id,dataset,value:'',checked:false,hidden:false,textContent:'',selectionStart:0,selectionEnd:0,composing:false,
      get innerHTML(){return h},set innerHTML(value){h=value;if(id==='main'){mounts++;for(const k of [...nodes.keys()])if(k.startsWith('editor:')||['view-slot','draft-slot','filelist'].includes(k))nodes.delete(k);document.activeElement=null;for(const k of ['view-slot','draft-slot','filelist'])nodes.set(k,node(k));}},
      classList:{toggle(){}},addEventListener(k,f){this[k]=f},setAttribute(){},removeAttribute(){},focus(){document.activeElement=this}};
  }
  const docEl=id=>{if(!nodes.has(id)&&!['view-slot','draft-slot','filelist'].includes(id))nodes.set(id,node(id));return nodes.get(id)||null};
  const document={activeElement:null,getElementById:docEl,querySelectorAll:()=>[],body:docEl('body'),addEventListener(k,f){listeners[k]=f}};
  class EventSource {constructor(url){events++;this.url=url;this.events={};this.closed=false}addEventListener(k,f){this.events[k]=f}close(){this.closed=true}emit(k,data){this.events[k]?.({data})}}
  const api={mountCount:()=>mounts, eventCount:()=>events, editor(id,data){const e=node(id,data);nodes.set('editor:'+id,e);return e;}, fire(event,target){listeners[event]?.({target})}};
  const ctx=vm.createContext({document,location:{protocol},navigator:{},console,setTimeout,clearInterval,setInterval,URL,Blob,EventSource,assert,api});
  vm.runInContext(js,ctx);return ctx;
}
const cx=createHarness('http:');
vm.runInContext(`
assert(source.url==='/events');assert(timer===null);source.emit('open');
let s=fixture();s.project_id='ONE';source.emit('snapshot',JSON.stringify(s));assert(state.snapshot.project_id==='ONE');
const baseline=api.mountCount();s.generated_at='2026-12-30T09:30:00+00:00';source.emit('snapshot',JSON.stringify(s));assert.equal(api.mountCount(),baseline);
state.view='intake';render();const e=api.editor('goal',{intake:'goal'});e.focus();e.composing=true;e.value='正在输入中';e.selectionStart=2;e.selectionEnd=5;api.fire('input',e);const mounted=api.mountCount();
// An unrelated phase changes at the same revision during composition.
s.stages[4].tasks[0].status='READY';source.emit('snapshot',JSON.stringify(s));
assert.equal(api.mountCount(),mounted);assert.equal(document.activeElement,e);assert.equal(e.selectionStart,2);assert.equal(e.selectionEnd,5);assert.equal(e.value,'正在输入中');assert(e.composing);assert.equal(state.snapshot.stages[4].tasks[0].status,'READY');
e.value='正在输入中文';e.composing=false;api.fire('compositionend',e);assert.equal(state.intake.goal,'正在输入中文');
setDraft(makeDraft('intake'));assert(exportableDraft());const preserved=state.draft;s.stages[4].tasks[0].status='REVIEW';source.emit('snapshot',JSON.stringify(s));assert.equal(state.draft,preserved);assert.equal(api.mountCount(),mounted);
s.ledger_revision++;source.emit('snapshot',JSON.stringify(s));assert.equal(state.draft,null);assert.equal(exportableDraft(),null);assert.equal(document.activeElement,e);assert.equal(e.value,'正在输入中文');
setDraft(makeDraft('intake'));e.value='修订需求';api.fire('input',e);assert.equal(exportableDraft(),null);assert.equal(document.activeElement,e);
state.view='settings';render();const settingsEditor=api.editor('need',{setting:'need'});settingsEditor.focus();settingsEditor.value='检查设备';api.fire('input',settingsEditor);const settingsMount=api.mountCount();s.environment.mcp[0].protocol_status='UNKNOWN';source.emit('snapshot',JSON.stringify(s));assert.equal(api.mountCount(),settingsMount);assert.equal(document.activeElement,settingsEditor);assert.equal(settingsEditor.value,'检查设备');
state.view='experiment';render();const experimentEditor=api.editor('opinion',{exp:'opinion'});experimentEditor.focus();experimentEditor.value='比较三个方案';api.fire('input',experimentEditor);const experimentMount=api.mountCount();setDraft(makeDraft('experiment'));assert.equal(state.draft.status,'INCOMPLETE_DRAFT');s.knowledge.revision++;source.emit('snapshot',JSON.stringify(s));assert.equal(state.draft,null);assert.equal(api.mountCount(),experimentMount);assert.equal(document.activeElement,experimentEditor);assert.equal(experimentEditor.value,'比较三个方案');
source.emit('error');assert(state.eventStatus.includes('重连'));assert.equal(document.activeElement,experimentEditor);source.emit('unavailable',JSON.stringify({error:'busy'}));assert.equal(state.eventError,'busy');assert.equal(api.mountCount(),experimentMount);
let old=state.snapshot;s.stages[0].tasks[0].evidence=[null];source.emit('snapshot',JSON.stringify(s));assert.equal(state.snapshot,old);assert.equal(document.activeElement,experimentEditor);
state.intake.files=[{name:'private.dwg',size:9}];s=fixture();s.project_id='TWO';source.emit('snapshot',JSON.stringify(s));assert.equal(state.intake.files.length,0);assert.equal(state.settings.need,'');assert.equal(state.experiment.opinion,'');assert.equal(state.draft,null);assert.equal(document.activeElement,null);assert(api.mountCount()>experimentMount);
state.view='workflow';render();s.stages[4].tasks[0].status='REVIEW';source.emit('snapshot',JSON.stringify(s));assert(document.getElementById('main').innerHTML.includes('待审核'));
let prev=source;stopAuto();assert(prev.closed&&source===null);
`,cx);
vm.runInContext("assert.equal(api.eventCount(),0);assert.equal(source,null);assert.equal(timer,null)",createHarness('file:'));
console.log('PASS: EventSource, duplicate snapshots, simulated IME node/focus/selection/value identity across unrelated SSE, all three editors, draft binding/export guards, dropped and invalid events, project isolation, workflow status refresh, file mode no event request.');
