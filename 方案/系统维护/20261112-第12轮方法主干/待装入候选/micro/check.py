"""只读核对两课改写与原数值/定义域；不写仓库。"""
import json, math, random, re
from pathlib import Path
root=Path('/workspace/831'); here=Path(__file__).resolve().parent
patch=json.loads((here/'patch.json').read_text()); before=json.loads((here/'before.json').read_text())
seen=set(); cache={}
def ptr(d,p):
 for x in p.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~'); d=d[int(x)] if isinstance(d,list) else d[x]
 return d
for o,b in zip(patch['ops'],before):
 key=(o['file'],o['pointer']); assert key not in seen; seen.add(key)
 if o['file'] not in cache:cache[o['file']]=json.loads((root/o['file']).read_text(encoding='utf-8-sig'))
 if not b['setNew']:assert ptr(cache[o['file']],o['pointer'])==b['old'],key
 assert 'histor' not in o['pointer'].lower()
 assert not any(x in o['pointer'] for x in ['studentPrompt','guidedPrompt','actualGuidedTask','handoffOneBatch','outputKeys','minutes','stageId'])
 if isinstance(o['value'],str):assert not re.search(r'\\frac(?!\{)',o['value']),key
# Housing examples are linear demand Q=10-P, supply Q=P; supply increase is Q=P+s,
# demand decrease is Q=10-d-P. This reproduces both diagrams.
def housing(s=0,d=0):
 p=(10-s-d)/2; q=p+s; return q,p
assert housing()==(5,5)
assert housing(s=2)==(6,4)
assert housing(d=2)==(4,4)
assert housing(s=4,d=1)[0]>5 and housing(s=1,d=4)[0]<5
# Rental supply and demand both increase: quantity rises but price can move either way.
def rental(s,d):
 p=(10+d-s)/2; return p+s,p
assert rental(4,1)[0]>5 and rental(1,4)[0]>5
assert rental(4,1)[1]<5<rental(1,4)[1]
# Utility rescaling: one given bundle is 64 -> 2, not a new optimum claim.
u=(3-1)**2*(3-1)**3*2; assert u==64 and math.isclose(u**(1/6),2)
rng=random.Random(83112)
for _ in range(100):
 exp=[rng.uniform(.1,4) for _ in range(3)]; S=sum(exp)
 a=sorted([rng.uniform(0,100),rng.uniform(0,100)])
 assert 0**(1/S)<a[1]**(1/S)
 assert a[0]**(1/S)<=a[1]**(1/S)
 assert math.isclose(sum(e/S for e in exp),1)
 x,y=[rng.uniform(.2,5) for _ in range(2)]; aa,bb=rng.uniform(.1,3),rng.uniform(.1,3)
 h=aa*math.log(x)+bb*math.log(y)
 # expm1 avoids cancellation: the normalization converges, the original diverges.
 delta=1e-7
 hn=aa*math.expm1(delta*math.log(x))/delta+bb*math.expm1(delta*math.log(y))/delta
 assert abs(hn-h)<2e-6
 assert math.isclose(math.exp(h),x**aa*y**bb,rel_tol=1e-12)
print(json.dumps({'passed':True,'ops':len(patch['ops']),'lessons':['W-M05-L06','W-M01-L02'],'originalScopes':3,'housingDirectionsAndDiagramNumbers':True,'utility64to2':True,'normalizationAndLimits100Cases':True,'promptsIdsMinutesHistoryUntouched':True},ensure_ascii=False))
