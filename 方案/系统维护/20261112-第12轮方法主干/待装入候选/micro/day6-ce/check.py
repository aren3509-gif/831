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

# Exact two-state CE and normal contrast.
ce=10-math.log((math.exp(2)+math.exp(-2))/2)
eu=-(math.exp(-8)+math.exp(-12))/2
assert 8<ce<10 and math.isclose(-math.exp(-ce),eu,rel_tol=1e-12)
assert 10-4/2==8 and ce>8
r=random.Random(831607)
for _ in range(100):
 rho=r.uniform(.1,3); mu=r.uniform(-2,5); var=r.uniform(0,4); k=r.uniform(-2,2)
 CE=mu-rho*var/2; EU=-math.exp(-rho*mu+rho*rho*var/2)
 assert math.isclose(-math.exp(-rho*CE),EU,rel_tol=1e-12)
 assert math.isclose(math.exp(rho*k)*EU,-math.exp(-rho*(CE-k)),rel_tol=1e-12)
 a=r.uniform(0,4); b=r.uniform(-1,2); F=r.uniform(.01,4); sig2=r.uniform(0,2)
 M=b*a+F-a*a/2; V=b*b*sig2; CEA=M-rho*V/2; CEP=(1-b)*a-F
 assert math.isclose(CEA+CEP,a-a*a/2-rho*b*b*sig2/2,rel_tol=1e-12,abs_tol=1e-12)
 assert V>=0
print(json.dumps(dict(passed=True,ops=len(p['ops']),cases=100,twoPointCE=ce,normalCE=8,normalInversionAndCostShift=True,managerPrincipalNoDoubleCost=True,promptsIdsMinutesUntouched=True),ensure_ascii=False))
