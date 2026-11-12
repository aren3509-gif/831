import json,math,random,re
from pathlib import Path
root=Path('/workspace/831'); here=Path(__file__).resolve().parent
p=json.loads((here/'patch.json').read_text()); before=json.loads((here/'before.json').read_text());cache={};seen=set()
def ptr(d,p):
 for x in p.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~');d=d[int(x)] if isinstance(d,list) else d[x]
 return d
for o,b in zip(p['ops'],before):
 k=(o['file'],o['pointer']);assert k not in seen;seen.add(k)
 if o['file'] not in cache:cache[o['file']]=json.loads((root/o['file']).read_text(encoding='utf-8-sig'))
 if not b['setNew']:assert ptr(cache[o['file']],o['pointer'])==b['old'],k
 assert not any(x in o['pointer'] for x in ['studentPrompt','guidedPrompt','actualGuidedTask','handoffOneBatch','outputKeys','minutes','stageId'])
 if isinstance(o['value'],str):assert not re.search(r'\\frac(?!\{)',o['value']),k

def sq(w,n):return max(0,(w*w-n)/(w*w+w))
def neg(w,n):return max(0,(math.sqrt(w)-n)/(w+math.sqrt(w)))
assert sq(1,0)==.5 and sq(4,0)==.8
r=random.Random(8316);nc=0
for n in [0,.1,.5,1,2,5]:
 for w in [.01,.1,.25,1,2,4,10,40]:
  l=sq(w,n)
  assert 0<=l<1
  def f(t):return math.sqrt(n+w*t)+math.sqrt(1-t)
  assert all(f(l)>=f(t/1000)-1e-10 for t in range(1001))
  if n<w*w and l>1e-5:
   assert abs(w/(2*math.sqrt(n+w*l))-1/(2*math.sqrt(1-l)))<1e-10
   eps=w*1e-6
   numerical=(sq(w+eps,n)-sq(w-eps,n))/(2*eps)
   deriv=(w*w+n*(2*w+1))/(w*w+w)**2
   assert math.isclose(numerical,deriv,rel_tol=2e-6,abs_tol=1e-9)
  ln=neg(w,n)
  assert 0<=ln<1 and n+w*ln>0
  def g(t):return -1/(n+w*t)-1/(1-t)
  assert all(g(ln)>=g(t/1000)-1e-8 for t in range(1,1000))
  if n<math.sqrt(w):
   assert math.isclose(n+w*ln,math.sqrt(w)*(1-ln),rel_tol=1e-12)
   z=math.sqrt(w);deriv=(n*(2*z+1)-z*z)/(2*z*(z*z+z)**2)
   eps=w*1e-6
   numerical=(neg(w+eps,n)-neg(w-eps,n))/(2*eps)
   if abs(w-n*n)>1e-5:assert math.isclose(numerical,deriv,rel_tol=3e-6,abs_tol=1e-8)
  nc+=1
for n in [.1,.5,1,2,5]:
 peak=(n+math.sqrt(n*n+n))**2
 assert neg(peak,n)>=neg(peak*.9,n) and neg(peak,n)>=neg(peak*1.1,n)
 assert math.isclose(neg(n*n,n),0,abs_tol=1e-15)
print(json.dumps({'passed':True,'cases':nc,'derivativesAndEndpoints':True,'negativeUtilityPeak':True,'ops':len(p['ops']),'originalPromptsIdsMinutesUntouched':True},ensure_ascii=False))
