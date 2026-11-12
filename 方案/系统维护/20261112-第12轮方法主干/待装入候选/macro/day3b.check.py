import json
from fractions import Fraction as F
from pathlib import Path
ROOT=Path('/workspace/831');HERE=Path(__file__).resolve().parent
p=json.loads((HERE/'day3b.patch.json').read_text());cache={};seen=set()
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
# 黏价一般式逐组回代未除式；不将s=1强塞除法。
for s in (F(1,10),F(1,2),F(9,10)):
 for a in (F(1,3),F(1),F(4)):
  for ep in (-2,0,4):
   for gap in (-3,0,5):
    P=ep+gap;Ybar=10;Y=Ybar+s/((1-s)*a)*gap
    pf=P+a*(Y-Ybar);ps=ep
    assert P==s*ps+(1-s)*pf
    assert s*(P-ep)==(1-s)*a*(Y-Ybar)
assert (1*(2-2)==(1-1)*3*(17-10))
assert (0*(6-2)==(1-0)*3*(10-10))
# 相对价格恒等式和名义方向不确定的反例。
for q in (F(1,2),F(2),F(3)):
 for P in (F(1),F(4)):
  for ps in (F(2),F(5)):
   e=q*ps/P;assert q==e*P/ps
q0,q1=F(1),F(1,2);e0=q0*1/1;e1=q1*4/1
assert q1<q0 and e1>e0
# 利率目标下需求产出不随P变，M正比P适应。
c=F(1,2);C0=1;I0=8;b=1;i0=2;G=10;T=2
Y=(C0-c*T+I0-b*i0+G)/(1-c)
for P in (F(1,2),F(1),F(4)):
 real_money=Y-i0;M=P*real_money
 assert M/P==real_money
 assert Y==C0+c*(Y-T)+I0-b*i0+G
# 正常世界储蓄投资：S=r，I=A-r；A增→r增。
for A in (10,20,50):
 r=F(A,2);r2=F(A+4,2);assert r2>r
 smallS=20;I=15-r;I2=15-r2;assert I2<I and smallS-I2>smallS-I
print(json.dumps({'passed':True,'ops':len(p['ops']),'checks':['当前指针及元数据','黏性价格聚合回代与退化','汇率单位和名义不定反例','利率目标需求产出与货币适应','世界利率和小国投资方向']},ensure_ascii=False))
