// software-rd/SW-WORKBENCH-R7-20270101/attempt-1
const assert=require('node:assert/strict'),E=require('../src/engine.js')
const tests=[
 ['1.245 cm','[12,13] mm',true],['16 bar','[0,1.6] MPa',true],
 ['17 bar','[0,1.6] MPa',false],['101 ℃','[-20,100] ℃',false],
 ['-20 ℃','[-20,100] ℃',true],['212 °F','[-20,100) ℃',false],
 ['373.15 K','[-20,100] ℃',true],['1.6 MPa','(0,16] bar',true],
 ['0 Pa','(0,16] bar',false],['50 μm','[0,0.05] mm',true],
 ['3500 N·cm','[22,26] N·m',false],['3000 N','[2,3] kN',true],
 ['0.36 cm','[3.4,3.6) mm',false],['5100 mV','[4.9,5.1] V',true],
 ['0 ℃','[0,0] ℃',true],['1.0 m','[0.1 m,100 cm]',true]
]
for(const [v,r,want] of tests){const check=E.test(v,r);assert.equal(check.pass,want,v+' '+r);assert.ok(!check.error,v)}
const invalid=[['1','[0,1] mm'],['1 bar','[0,1] mm'],['200 psi','[0,1] MPa'],['1 mm','[1,0] mm'],['1 mm','(0,0] mm'],['','[0,1] mm'],['1 mm','[0 bar,1 mm]'],['NaN mm','[0,2] mm']]
for(const [v,r] of invalid)assert.equal(E.test(v,r).error,true,v+' '+r)
assert.equal(E.compare('12.45','12.5','mm'),-.05)
const rule={name:'壁厚',x:'[12,13] mm',p:'[0,1.6] MPa',t:'[-20,100] ℃',m:'316L, 碳钢'}
const ok={x:'1.245 cm',p:'16 bar',t:'80 ℃',m:'316L'}
for(const [patch,pass] of [[{},true],[{m:'304'},false],[{t:'101 ℃'},false],[{p:'17 bar'},false],[{m:'碳钢'},true],[{m:''},false]])assert.equal(E.check({...ok,...patch},rule).pass,pass)
console.log('校核器通过',tests.length+invalid.length+7,'项断言组')
