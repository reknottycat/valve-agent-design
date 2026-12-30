const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
class Element {
  constructor() { this.children=[]; this.textContent=''; }
  append(...items) {this.children.push(...items);}
  replaceChildren(...items) {this.children=items;}
}
(async()=>{
  const panel=new Element(), handlers=new Map();
  let workspace={workspaceId:'A',displayName:'A'}, agents=[{title:'Inspector',state:'working'}], calls=[];
  let closed;
  const api={host:{has:()=>true,call:async (method,params)=>{
    calls.push([method,params]);
    if(method==='workspace.readContext') return workspace;
    if(method==='agents.list') return {agents};
    throw Error('unexpected capability');
  }},on:(name,cb)=>{handlers.set(name,cb);return {dispose:()=>handlers.delete(name)};}};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'native-events.js'),'utf8'),{
    document:{getElementById:()=>panel,createElement:()=>new Element()},
    window:{orca:api,addEventListener:(name,cb)=>{if(name==='pagehide')closed=cb;}}
  });
  const flush=()=>new Promise(r=>setImmediate(r));
  await flush();
  assert.match(panel.children[0].textContent,/A/);
  assert.match(panel.children[2].children[0].textContent,/Inspector · 工作中/);
  const old=calls.length;
  handlers.get('agent.status.changed')({workspaceId:'B'});
  await flush(); assert.equal(calls.length,old);
  agents=[{title:'Inspector',state:'done'}];
  handlers.get('agent.status.changed')({workspaceId:'A'});
  await flush(); assert.match(panel.children[2].children[0].textContent,/结束/);
  workspace={workspaceId:'B',displayName:'B'}; agents=[];
  handlers.get('workspace.changed')({context:workspace});
  await flush(); assert.match(panel.children[0].textContent,/B/);
  assert.match(panel.children[2].children[0].textContent,/未登记/);
  assert.equal(calls.every(([m])=>['workspace.readContext','agents.list'].includes(m)),true);
  closed(); assert.equal(handlers.size,0);
  console.log('PASS native event adapter: initial, scoped status change, workspace switch, read only, dispose');
})().catch(err=>{console.error(err);process.exitCode=1;});
