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

# Lottery transform and partial-sum identities.
assert (1+9)/2==5 and ((2*1+3)+(2*9+3))/2==13
assert math.isclose((math.log(1)+math.log(9))/2,math.log(3))
assert math.log(4)>math.log(3)
for N in range(1,101):
 S=sum(n/2**n for n in range(1,N+1))
 assert math.isclose(S,2-(N+2)/2**N,rel_tol=1e-13)
 assert (N+3)/(2*N+4)<=2/3+1e-15
 assert all(0<=math.log(n)<=n for n in range(1,N+1))
 assert sum((math.log(n)+n*math.log(2))/2**n for n in range(1,N+1))<=2*(1+math.log(2))
# Quadratic A and A' agree with centered derivatives below increasing-domain boundary.
r=random.Random(831601)
for _ in range(100):
 b=r.uniform(.1,5); c=-r.uniform(.1,3); W=-b/(2*c)-r.uniform(.2,5)
 A=-2*c/(b+2*c*W); deriv=4*c*c/(b+2*c*W)**2
 eps=1e-6
 numerical=((-2*c/(b+2*c*(W+eps)))-(-2*c/(b+2*c*(W-eps))))/(2*eps)
 assert A>0 and deriv>0 and math.isclose(numerical,deriv,rel_tol=1e-5)
 # Complete-square exponent equality used by the exact normal expectation proof.
 mu=r.uniform(-2,2); sigma=r.uniform(.2,1.5); rho=r.uniform(.1,2); w=r.uniform(-5,5)
 lhs=-rho*w-(w-mu)**2/(2*sigma*sigma)
 rhs=-(w-(mu-rho*sigma*sigma))**2/(2*sigma*sigma)-rho*mu+rho*rho*sigma*sigma/2
 assert math.isclose(lhs,rhs,rel_tol=1e-12,abs_tol=1e-12)
 # Simpson integration on standardized normal checks actual expectation independent of formula.
 n=1200; lo=-12; step=24/n
 def f(z):return -math.exp(-rho*(mu+sigma*z))*math.exp(-z*z/2)/math.sqrt(2*math.pi)
 val=(f(lo)+f(12)+sum((4 if i%2 else 2)*f(lo+i*step) for i in range(1,n)))*step/3
 exact=-math.exp(-rho*mu+rho*rho*sigma*sigma/2)
 assert math.isclose(val,exact,rel_tol=1e-9,abs_tol=1e-10)
print(json.dumps(dict(passed=True,ops=len(p['ops']),quadraticAndNormalCases=100,lotteryTransform=True,finiteSeriesIdentities100=True,normalQuadrature=True,protectedReleaseFieldsUntouched=True),ensure_ascii=False))
