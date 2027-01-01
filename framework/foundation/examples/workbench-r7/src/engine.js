/* software-rd/SW-WORKBENCH-R7-20270101/attempt-1 · R7.0 · 本地校核器 */
const E = (() => {
  const units = {
    mm:['长度',1,'mm'],cm:['长度',10,'mm'],m:['长度',1000,'mm'],'μm':['长度',.001,'mm'],
    pa:['压力',.000001,'MPa'],kpa:['压力',.001,'MPa'],mpa:['压力',1,'MPa'],bar:['压力',.1,'MPa'],
    '°c':['温度',1,'℃'], c:['温度',1,'℃'],k:['温度',1,'℃',-273.15],'°f':['温度',5/9,'℃',-32*5/9],
    'n·m':['扭矩',1,'N·m'],nm:['扭矩',1,'N·m'],'n·cm':['扭矩',.01,'N·m'],
    n:['力',1,'N'],kn:['力',1000,'N'],v:['电压',1,'V'],mv:['电压',.001,'V'],'%':['百分比',1,'%'],
    a:['电流',1,'A'],ma:['电流',.001,'A'],rpm:['转速',1,'rpm']
  }
  const clean=s=>String(s??'').normalize('NFKC').trim().replace(/。/g,'.')
  const round=x=>Number(x.toPrecision(12))
  function read(s,fallback=''){
    const m=clean(s).match(/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([^\d\s.,\[\]()]+)?$/u)
    if(!m) throw Error('请填写数值和单位，如 12.45 mm')
    const unit=m[2]||fallback, key=clean(unit).toLowerCase(),u=Object.hasOwn(units,key) && units[key]
    if(!u) throw Error(unit?'无法识别单位“'+unit+'”':'请补充单位')
    const val=round(Number(m[1])*u[1]+(u[3]||0))
    if(!Number.isFinite(val))throw Error('数值超出范围')
    return {val,kind:u[0],unit:u[2],str:val+' '+u[2]}
  }
  function range(s){
    const m=clean(s).match(/^([\[(])([^,]+),([^\])]+)([\])])\s*(.*)$/)
    if(!m)throw Error('区间示例：[12,13] mm 或 (0,1.6] MPa')
    const l=read(m[2],m[5]),r=read(m[3],m[5])
    if(l.kind!==r.kind)throw Error('区间端点单位不相容')
    if(l.val>r.val||l.val===r.val&&(m[1]==='('||m[4]===')'))throw Error('区间为空或上下限颠倒')
    return {kind:l.kind,lo:l.val,hi:r.val,left:m[1]==='[',right:m[4]===']',unit:l.unit}
  }
  function test(value,bounds,kind){
    try{
      const v=read(value),r=range(bounds)
      if(kind&&kind!==r.kind||v.kind!==r.kind)throw Error('单位与'+(kind||r.kind)+'不相容')
      const pass=(r.left?v.val>=r.lo:v.val>r.lo)&&(r.right?v.val<=r.hi:v.val<r.hi)
      return {pass,norm:v.str,reason:pass?'在允许区间内':v.str+' 超出 '+bounds}
    }catch(error){return {pass:false,error:true,reason:error.message}}
  }
  function check(values,rule){
    const list=[['x',rule.name,null],['t','温度','温度'],['p','压力','压力']].map(([key,label,kind])=>({key,label,...test(values[key],rule[key],kind)}))
    const material=clean(values.m).toUpperCase(),pass=!!material&&clean(rule.m).toUpperCase().split(/[,、/|]/).map(s=>s.trim()).includes(material)
    list.push({key:'m',label:'材料',pass,norm:material,reason:pass?'牌号匹配':(material||'未填写')+' 不在 '+rule.m+' 中'})
    const bad=list.filter(v=>!v.pass)
    return {list,pass:!bad.length,error:bad.some(v=>v.error),reason:bad.map(v=>v.label+'：'+v.reason).join('；')}
  }
  function compare(a,b,unit){
    const x=read(a+' '+unit),y=read(b+' '+unit)
    if(x.kind!==y.kind)throw Error('量纲不相容')
    return round(Number(a)-Number(b))
  }
  return {read,range,test,check,compare}
})()
if(typeof module!=='undefined')module.exports=E
