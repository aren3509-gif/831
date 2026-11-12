import json
from fractions import Fraction as F
from pathlib import Path
ROOT=Path('/workspace/831');HERE=Path(__file__).resolve().parent
p=json.loads((HERE/'day3a.patch.json').read_text());cache={};seen=set()
def ptr(o,path):
 for q in path.lstrip('/').split('/'):
  q=q.replace('~1','/').replace('~0','~');o=o[int(q)] if isinstance(o,list) else o[q]
 return o
for op in p['ops']:
 k=op['file'],op['pointer'];assert k not in seen;seen.add(k)
 assert op['op'] in ('rewrite','set-new')
 assert not any('histor' in q.lower() for q in op['pointer'].split('/'))
 if op['file'] not in cache:cache[op['file']]=json.loads((ROOT/op['file']).read_text(encoding='utf-8-sig'))
 parent,last=op['pointer'].rsplit('/',1);o=ptr(cache[op['file']],parent)
 assert (last in o)==(op['op']=='rewrite')
 assert not last.endswith(('Id','Ids','minutes','Minutes','outputKeys'))
for n in range(1,10):
 c=F(n,10)
 for shock in (-7,-1,2,5):
  dG=F(shock);dT=dG
  dy=(dG-c*dT)/(1-c)
  assert dy==dG and c*(dy-dT)==0
  dbar=F(-abs(shock));dy=dbar/(1-c);dc=dbar+c*dy
  assert dy<0 and dc==dy and dy-dc==0
# 自编数例，不用一般符号结果替代具体四量。
def solve(G,T):
 Y=F(20+G,1)-F(T,2) # 联立IS/LM得Y=20+G-.5T
 i=Y/2-10;C=(Y-T)/2;I=10-i
 assert Y==C+I+G and Y/2-i==10
 return (Y,i,C,I)
x=solve(10,0);y=solve(15,5)
assert x==(30,5,15,5)
assert y==(F(65,2),F(25,4),F(55,4),F(15,4))
assert tuple(v-u for u,v in zip(x,y))==(F(5,2),F(5,4),F(-5,4),F(-5,4))
assert (y[0]-x[0])/5==F(1,2)
# 一般固定余额与古典斜率条件方向。
for c in [F(1,5),F(1,2),F(4,5)]:
 for Ii in (-1,-3):
  for Li in (-1,-4):
   for LY in (1,2):
    mult=(1-c)/(1-c+Ii*F(LY,Li));assert 0<mult<1
for Sr in (0,1,3):
 for Ir in (-1,-2,-5):
  dbar=F(-3);dr=dbar/(Sr-Ir);assert dr<0 and Ir*dr>0
print(json.dumps({'passed':True,'ops':len(p['ops']),'checks':['指针及元数据边界','等额乘数与消费','节俭收入消费储蓄','新旧四量和乘数','固定余额及古典方向']},ensure_ascii=False))
