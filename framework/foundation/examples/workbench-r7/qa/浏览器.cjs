// 仅通过可见界面操作，依据 ../contract/任务.json。浏览器不连接网络。
const {chromium}=require('playwright')
const {join,resolve,basename}=require('path')
const fs=require('fs')
const {pathToFileURL}=require('url')
const assert=require('node:assert/strict')
const hash=path=>require('crypto').createHash('sha256').update(fs.readFileSync(path)).digest('hex')
const data=join(__dirname,'../contract'),taskFile=join(data,'任务.json')
const contract=JSON.parse(fs.readFileSync(taskFile,'utf8'))
const input=join(data,'试验单.txt')
const source=fs.readFileSync(input,'utf8').trim().split(/\r?\n/)
module.exports=async function run(version,entry,digest,scenarios){
  const html=resolve(__dirname,entry),url=pathToFileURL(html).href
  assert.equal(hash(html),digest)
  const output=fs.mkdtempSync(join(require('node:os').tmpdir(),'workbench-r7-'))
  const dir=join(output,version)
  fs.mkdirSync(dir)
  console.log('结果目录',output)
  const browser=await chromium.launch()
  const results={版本:version,原件:basename(html),SHA256:digest,契约:hash(taskFile),试验单:hash(input),时间:new Date().toISOString(),浏览器:'Chromium '+browser.version(),入口:'离线 file://，临时上下文。桌面 1440×900，手机触屏视口模拟，像素比 1。',计时:'首屏完成后按标注起点计至最后可见断言。每点击、选项、填字段、上传、刷新各一步。自动化墙钟毫秒含定位与可见断言，扣除截图时间。查找失败及仅观察条目不比较效率。T13 主路径为 390，其他宽度另列。',外部请求拦截:0,页面异常:[],任务:{}}
  const tick=()=>performance.now()
  let p,c,rec,begin,excluded
  const txt=()=>p.locator('body').innerText()
  const exact=s=>p.getByText(s,{exact:typeof s==='string'}).filter({visible:true}).first()
  const loc=s=>p.locator(s)
  async function fresh(w=1440) {
    if(c)await c.close()
    c=await browser.newContext({viewport:{width:w,height:w<600?844:900},isMobile:w<600,hasTouch:w<600,offline:true,serviceWorkers:'block',locale:'zh-CN'})
    await c.route(/^https?:/,r=>{results.外部请求拦截++;return r.abort()})
    p=await c.newPage()
    p.setDefaultTimeout(2600)
    p.on('pageerror',e=>results.页面异常.push(e.message.split('\n')[0]))
    await p.goto(url)
  }
  async function see(...ss){
    const t=tick()
    for(;;){
      const body=await txt(),lines=body.split('\n').map(l=>l.trim())
      const missing=ss.filter(s=>typeof s==='string'?!lines.includes(s)&&!body.includes(s):!s.test(body))
      if(!missing.length)return
      if(tick()-t>2500)throw Error('页面未显示 '+missing.join(','))
      await p.waitForTimeout(15)
    }
  }
  async function gone(s){await p.getByText(s,{exact:typeof s==='string'}).first().waitFor({state:'hidden'})}
  async function step(desc,f){
    const t=tick()
    await f()
    if(rec)rec.操作.push({动作:desc,毫秒:Math.round(tick()-t)})
  }
  const tap=(name,target=exact(name))=>step('点击 '+name,()=>target.click())
  const select=(name,target)=>step('选择 '+name,()=>target.selectOption({label:name}))
  const fill=(name,v,target)=>step('填写 '+name+' = '+v,()=>target.fill(String(v)))
  const upload=target=>step('登记 试验单.txt',()=>target.setInputFiles(input))
  const refresh=()=>step('刷新',()=>p.reload())
  async function photo(name,opts={}){
    const t=tick(),file=rec.编号+'-'+name+'.png'
    await p.screenshot({path:join(dir,file),animations:'disabled',...opts})
    rec.截图.push(version+'/'+file)
    excluded+=tick()-t
  }
  function start(id,origin){
    assert(!rec)
    rec={编号:id,用例:contract.用例[id],起点:origin,操作:[],截图:[]}
    excluded=0;begin=tick()
  }
  function end(reach,ok,note,other={}){
    const t=tick()
    assert(['全','局部','无'].includes(reach))
    assert(!ok||reach==='全')
    Object.assign(rec,{入口:reach,成功:ok,步骤:rec.操作.length,毫秒:Math.round(t-begin-excluded),实测:note},other)
    results.任务[rec.编号]=rec
    console.log(rec.编号,rec.入口,rec.成功,rec.步骤,rec.毫秒)
    rec=null
  }
  async function size(name){
    return await p.evaluate(n=>({状态:n,视口:document.documentElement.clientWidth,页面:document.documentElement.scrollWidth,横向溢出:document.documentElement.scrollWidth>document.documentElement.clientWidth}),name)
  }
  const controls=async()=>await loc('input:visible,select:visible,textarea:visible,button:visible,summary:visible,a:visible').evaluateAll(ns=>ns.map(n=>[n.tagName,n.getAttribute('aria-label')||n.title||n.placeholder||n.innerText.trim().slice(0,30)||n.type].join(' ')).filter(s=>s.trim().length>1))
  const api={contract,input,source,assert,fresh,txt,exact,loc,see,gone,tap,select,fill,upload,refresh,photo,start,end,size,controls,step,page:()=>p,results,record:()=>rec}
  try{
    await scenarios(api)
    assert.deepEqual(Object.keys(results.任务).sort(),Object.keys(contract.用例).sort())
    results.任务=Object.fromEntries(Object.entries(results.任务).sort())
    const rows=Object.values(results.任务)
    const tally=(ids)=>ids.map(i=>results.任务['T'+String(i).padStart(2,'0')]).filter(t=>t.成功).length
    results.汇总={总数:rows.length,...Object.fromEntries(['全','局部','无'].map(v=>[v,rows.filter(t=>t.入口===v).length])),成功:rows.filter(t=>t.成功).length,错误恢复:tally([6,7,11]),扩展:tally([3,9,10]),可理解性:Object.values(results.任务.T14.七项).filter(Boolean).length,手机:tally([13])}
    assert.equal(hash(html),digest)
    results.结束时文件散列一致=true
    fs.writeFileSync(join(output,'结果.json'),JSON.stringify(results,null,2)+'\n')
    assert.deepEqual(results.页面异常,[])
    assert.equal(results.外部请求拦截,0)
    assert.equal(results.汇总.成功,14)
    console.log(results.汇总,results.页面异常,results.外部请求拦截)
  } catch(e) {
    if(rec)console.error('中断于',rec.编号,rec.操作.at(-1))
    throw e
  } finally {await browser.close()}
}
