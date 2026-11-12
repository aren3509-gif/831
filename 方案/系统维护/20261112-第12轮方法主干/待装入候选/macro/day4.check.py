import json,math
from fractions import Fraction as F
from pathlib import Path
ROOT=Path('/workspace/831');HERE=Path(__file__).resolve().parent
p=json.loads((HERE/'day4.patch.json').read_text());cache={};seen=set()
def ptr(o,path):
 for q in path.lstrip('/').split('/'):
  q=q.replace('~1','/').replace('~0','~');o=o[int(q)] if isinstance(o,list) else o[q]
 return o
for op in p['ops']:
 k=op['file'],op['pointer'];assert k not in seen;seen.add(k)
 assert op['op'] in ('rewrite','set-new')
 assert not any('histor' in q.lower() for q in op['pointer'].split('/'))
 if op['file'] not in cache:cache[op['file']]=json.loads((ROOT/op['file']).read_text(encoding='utf-8-sig'))
 par,last=op['pointer'].rsplit('/',1);o=ptr(cache[op['file']],par)
 assert (last in o)==(op['op']=='rewrite')
 assert not last.endswith(('Id','Ids','minutes','Minutes','outputKeys'))
assert F(112,100)/F(104,100)-1==F(1,13)
assert F(110,100)/F(104,100)-1==F(3,52)
for theta in (F(-1,2),F(0),F(1,10),F(3,10)):
 assert 1+theta>0
 k1k0=1/(1+theta);assert k1k0-1==-theta/(1+theta)
 pi=F(110,100)*(1+theta)/F(104,100)-1
 if theta==0:assert pi==F(3,52)
# 费雪精确式、只税利息、不税本金。
i=F(102,100)*F(110,100)-1
assert i==F(122,1000)
after=F(3,4)*i;assert after==F(915,10000)
assert (1+after)/F(110,100)-1==-F(17,2200)
assert F(3,4)*F(2,100)==F(15,1000)
assert F(105)/F(11,10)==F(1050,11)
assert F(105)-F(1050,11)==F(105,11)
assert F(110,100)/F(110,100)==1
# 对数求导关系用直接微分的解析值核对。
for Y in (1.,4.,9.):
 for i in (1.,2.,5.):
  lam=2.; dY=.3;di=.1
  m=math.sqrt(Y)/(i*lam)
  dm=dY/(2*math.sqrt(Y)*i*lam)-math.sqrt(Y)*di/(i*i*lam)
  gm=.5*dY/Y-di/i
  assert math.isclose(dm/m,gm)
  V=i*lam*math.sqrt(Y);dV=di*lam*math.sqrt(Y)+i*lam*dY/(2*math.sqrt(Y))
  assert math.isclose(dV/V,di/i+.5*dY/Y)
print(json.dumps({'passed':True,'ops':len(p['ops']),'checks':['当前指针与元数据','12%和10%两种题数值分开','普通年速度及k倍率','精确利息税和实际回报','实际债务转移与指数化','对数增长率']},ensure_ascii=False))
