"""第2天宏观补丁只读核对：指针、元数据、五期表及生命周期公式。"""
import json, math, random
from fractions import Fraction
from pathlib import Path
ROOT=Path('/workspace/831'); HERE=Path(__file__).resolve().parent
p=json.loads((HERE/'day2.patch.json').read_text())
cache={};seen=set();checks={}
def ptr(o,path):
 for q in path.lstrip('/').split('/'):
  q=q.replace('~1','/').replace('~0','~');o=o[int(q)] if isinstance(o,list) else o[q]
 return o
for op in p['ops']:
 assert op['op'] in ('rewrite','set-new')
 key=op['file'],op['pointer'];assert key not in seen;seen.add(key)
 assert not any('histor' in q.lower() for q in op['pointer'].split('/'))
 assert op['file'] not in ('方案/课堂执行/正式课堂运行证据R5.json',)
 if op['file'] not in cache:cache[op['file']]=json.loads((ROOT/op['file']).read_text(encoding='utf-8-sig'))
 parent,last=op['pointer'].rsplit('/',1);o=ptr(cache[op['file']],parent)
 if op['op']=='rewrite':assert last in o
 else:assert last not in o
 assert not last.endswith(('Id','Ids','minutes','Minutes','outputKeys'))
 if isinstance(op['value'],str):
  assert '\\frac WT' not in op['value'] and '\\frac RT' not in op['value']
checks['currentPointersAndProtectedMetadata']=True
ys=[[10,10,10,0,0],[4,10,16,0,0]]
expected_s=[[4,4,4,-6,-6],[-2,4,10,-6,-6]]
expected_w=[[0,4,8,12,6,0],[0,-2,2,12,6,0]]
for i,incomes in enumerate(ys):
 c=Fraction(sum(incomes),5);assert c==6
 savings=[v-c for v in incomes];wealth=[Fraction(0)]
 for sv in savings:wealth.append(wealth[-1]+sv)
 assert savings==expected_s[i] and wealth==expected_w[i]
 assert sum(incomes)==5*c and wealth[-1]==0
checks['fivePeriodAllNumbers']=True
for T in range(1,41):
 for R in range(T+1):
  for W in (0,1,30,100):
   for Y in (1,3,20):
    C=Fraction(W+R*Y,T);APC=C/Y
    assert APC==Fraction(W,T*Y)+Fraction(R,T)
    if W>0: assert APC>Fraction(R,T)
    else: assert APC==Fraction(R,T)
    C2=Fraction(W+R*(Y+1),T)
    assert (C2-C)==Fraction(R,T)
    if W>0:assert C2/(Y+1)<APC
checks['lifecycleFormulaAndComparativeConditions']=True
# 需求稳定性示例V=1/k，不把k随输入变化误当常数。
for k in (Fraction(1,4),Fraction(1,2),Fraction(2),Fraction(3)):
 M=100;P=2;Y=Fraction(M,1)/(P*k)
 assert P*Y/M==1/k
checks['quantityEquation']=True
print(json.dumps({'passed':True,'ops':len(p['ops']),'checks':checks},ensure_ascii=False))
