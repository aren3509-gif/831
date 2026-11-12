"""第12轮两课补丁核对；只读仓库、在内存应用补丁，不写仓库。"""
import copy,json,hashlib,re,math,random
from pathlib import Path
from fractions import Fraction as Q
ROOT=Path('/workspace/831');HERE=Path(__file__).parent
p=json.loads((HERE/'patch.json').read_text());docs={};tests=0
def check(v):
 global tests
 assert v
 tests+=1
def at(d,pointer):
 for x in pointer.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~');d=d[int(x)] if isinstance(d,list) else d[x]
 return d
def protected(o,path=()):
 out={}
 if isinstance(o,dict):
  for k,v in o.items():
   if 'histor' in k.lower():continue
   if k in ('studentPrompt','givenConditions','scopeConditions','completeTask','outputKeys','stageId','minutes','actionMinutes','scopeIds','taskId','learningTaskIds','freezeMilestoneId','writeStageId','checkStageId'):
    out['/'.join(path+(k,))]=v
   else:out.update(protected(v,path+(k,)))
 elif isinstance(o,list):
  for i,v in enumerate(o):out.update(protected(v,path+(str(i),)))
 return out
before={}
for op in p['ops']:
 f=op['file']
 if f not in docs:
  docs[f]=json.loads((ROOT/f).read_text(encoding='utf-8-sig'));before[f]=copy.deepcopy(docs[f])
 d=docs[f];parent,name=op['pointer'].rsplit('/',1);obj=at(d,parent);name=name.replace('~1','/').replace('~0','~')
 check(isinstance(obj,dict));check('histor' not in op['pointer'].lower())
 if op['op']=='rewrite':check(name in obj)
 elif op['op']=='set-new':check(name not in obj)
 else:raise AssertionError('unexpected op')
 obj[name]=op['value']
for f,d in docs.items():check(protected(d)==protected(before[f]))
# Teacher-only reading guides are present for all original scopes and original prompts untouched.
ans=docs['资料/教学备课/规范答卷逐问审定R3.json']['answers']
for sid in ['index-2018-micro-2:scope-'+str(i) for i in range(1,4)]+['index-2022-micro-4:scope-'+str(i) for i in range(1,4)]+['index-2024-micro-1:scope-1']:
 check(bool(ans[sid]['R12ReadingGuide']['submitList']))
# Fractions of authored formulae are all horizontal with braced numerator.
def strings(o):
 if isinstance(o,str):yield o
 elif isinstance(o,list):
  for v in o:yield from strings(v)
 elif isinstance(o,dict):
  for v in o.values():yield from strings(v)
for op in p['ops']:
 for s in strings(op['value']):check(not re.search(r'\\frac(?!\{)',s))
# Two identical convex plants: new MC solution equals old square-difference result.
for y in [Q(0),Q(1,10),Q(1),Q(2),Q(5),Q(17)]:
 t=y/2;check(t*t+(y-t)**2==y*y/2)
 for n in range(101):
  x=y*Q(n,100);check(x*x+(y-x)**2>=y*y/2)
# 2018 three original branches, compare new derivatives/endpoint choices with original formulae.
for y in [Q(0),Q(1,10),Q(1),Q(199,100),Q(2),Q(201,100),Q(5),Q(17)]:
 t=min(y,Q(2));c=t*t/4+y-t;old=y*y/4 if y<=2 else y-1
 check(c==old)
 t=2*y/3;c3=t*t+2*(y-t)**2;check(c3==2*y*y/3)
 for n in range(101):
  x=y*Q(n,100);check(x*x/4+y-x>=c);check(x*x+2*(y-x)**2>=c3)
  check(math.sqrt(float(x))+4*math.sqrt(float(y-x))+1e-12>=math.sqrt(float(y)))
# K positive plants: MC solution vs old weighted-square/Cauchy lower bound; exact rational grid.
rng=random.Random(83112)
for K in [2,3,4,7]:
 for _ in range(12):
  b=[Q(rng.randint(1,9),rng.randint(1,4)) for i in range(K)];q=Q(rng.randint(1,17),3);a=Q(12);H=sum(1/x for x in b);xs=[q/(x*H) for x in b]
  check(sum(xs)==q);check(sum(bi*xi*xi for bi,xi in zip(b,xs))==q*q/H)
  check(len(set(a+2*bi*xi for bi,xi in zip(b,xs)))==1)
  for _ in range(30):
   w=[rng.randint(0,9) for i in range(K)]
   if not sum(w):w[0]=1
   ys=[q*Q(z,sum(w)) for z in w];check(sum(bi*yi*yi for bi,yi in zip(b,ys))>=q*q/H)
# Negative/mixed branches incl ties and zeros: new endpoint method equals original bound and excludes mixed ties.
for b in [[-1,-2],[-2,-2],[-3,-1,-3],[-2,1],[-1,0,2],[-3,2,-3]]:
 b=list(map(Q,b));q=Q(3);bm=min(b);old=bm*q*q
 for chosen in range(len(b)):
  val=b[chosen]*q*q;check((val==old)==(b[chosen]==bm))
 for _ in range(100):
  w=[rng.randint(0,7) for i in b]
  if not sum(w):w[0]=1
  xs=[q*Q(z,sum(w)) for z in w];val=sum(bi*xi*xi for bi,xi in zip(b,xs))
  check(val>=old)
  check((val==old)==(sum(x>0 for x in xs)==1 and all(not x or bi==bm for x,bi in zip(xs,b))))
# Convex utility: exact vertex values, Jensen certificate covers interior, edges and unused income.
check([Q(0),Q(16)**2,3*Q(8)**2,8*Q(4)**2]==[0,256,192,128])
for _ in range(1000):
 w=[rng.randint(0,9) for i in range(4)]
 if not sum(w):w[0]=1
 w=[Q(x,sum(w)) for x in w];x,y,z=16*w[1],8*w[2],4*w[3];u=x*x+3*y*y+8*z*z
 check(x+2*y+4*z<=16);check(u<=256*w[1]+192*w[2]+128*w[3]<=256)
 check((u==256)==(w[1]==1))
 # original square-upper-bound result agrees pointwise with new global optimum.
 check(u<=x*x+4*y*y+16*z*z<=(x+2*y+4*z)**2<=256)
for n in range(101):
 for k in range(101-n):
  x=Q(n,10);y=Q(k,20);u=x*x+2*y*y;check(u<=100);check((u==100)==(x==10 and y==0))
print(json.dumps({'passed':True,'checks':tests,'ops':len(p['ops']),'originalScopes':7,'repositoryWritten':False,'methods':'凸成本共同MC/边界，凹成本端点，混合先剔非负厂；凸效用顶点/凸组合','boundary':'精确代数、数值与结构检查不替代内容审查和课堂实测'},ensure_ascii=False))
