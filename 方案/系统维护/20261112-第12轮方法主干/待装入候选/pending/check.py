"""三待审课的独立数值、旧答卷锚点与补丁结构核对。只读仓库，不授课堂准入。"""
import copy
import hashlib
import json
import math
import random
from pathlib import Path

ROOT=Path('/workspace/831')
HERE=Path(__file__).parent
PATCH=HERE/'patch.json'
def load(f):return json.loads((ROOT/f).read_text(encoding='utf-8-sig'))
def near(a,b):assert math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9),(a,b)
ans=load('资料/教学备课/规范答卷逐问审定R3.json')['answers']
# 原答卷锚点取自本轮改前真实稿，不只校新公式自身。
anchors={
 'index-2023-micro-1:scope-1':['P_y+P_z','\\alpha m','1-\\alpha'],
 'index-2020-micro-5:scope-1':['(14,2)','(38,6)','利润20'],
 'index-2021-micro-4:scope-1':['t*=θ','α*=(1−θ)w'],
 'index-2021-micro-4:scope-2':['dt*/dθ=1','dα*/dθ=−w'],
 'index-2021-micro-4:scope-3':['t*=θ','α*=(1−θ)w'],
 'index-2024-micro-2:scope-1':['q*=m','W₀−πm']}
for sid,terms in anchors.items():
 for term in terms:assert term in ans[sid]['answerMarkdown'],(sid,term)

counts={}
# 配套受上限：全三维网格，不预先把y=z作为可行域限制。
best=(-1,None)
for ix in range(101):
 x=ix/100
 for iy in range(201):
  y=iy/50
  maxz=(8-x-y)/3
  if maxz<0:continue
  value=math.sqrt(x*min(y,maxz))
  if value>best[0]:best=(value,(x,y,maxz))
  assert value<=math.sqrt(7)/2+1e-12
near(math.sqrt(1*min(1.75,1.75)),math.sqrt(7)/2)
near(1+1.75+3*1.75,8)
counts['受上限配方原三维网格']=101*201

# 原2023一般配套与旧答卷闭式V逐项相等，并与独立预算份额网格比较。
rng=random.Random(121205)
for n in range(30):
 alpha=rng.uniform(.05,.95);px,py,pz=[rng.uniform(.2,5) for _ in range(3)];m=rng.uniform(.1,50)
 x=alpha*m/px;t=(1-alpha)*m/(py+pz)
 newU=x**alpha*t**(1-alpha)
 oldV=alpha**alpha*(1-alpha)**(1-alpha)*m/(px**alpha*(py+pz)**(1-alpha))
 near(newU,oldV);near(px*x+py*t+pz*t,m)
 for k in range(1001):
  s=m*k/1000;xx=s/px;tt=(m-s)/(py+pz)
  assert xx**alpha*tt**(1-alpha)<=newU+1e-9
counts['原2023配套随机参数及网格']=30*1001

# 一般指数和不为1：与旧权重闭式一致，并检查一维预算边界上的全部网格。
for n in range(20):
 a,b=[rng.uniform(.1,3) for _ in range(2)];k,p,m=[rng.uniform(.2,12) for _ in range(3)];s=a+b
 t=a*m/(s*k);z=b*m/(s*p);v=t**a*z**b
 old=(a/s/k)**a*(b/s/p)**b*m**s
 near(v,old)
 for q in range(501):
  tt=m*q/(500*k);zz=(m-k*tt)/p
  assert tt**a*max(0,zz)**b<=v+1e-8
counts['一般指数预算网格']=20*501

# 社会保障：财政支出与税收独立代入；税率网格分别核对数、幂效用。
for theta in (.05,.2,.4,.7,.95):
 for wage in (20,100,253):
  t=theta;alpha=(1-theta)*wage
  near(theta*alpha,(1-theta)*t*wage)
  fixed=(1-theta)*wage
  for i in range(1,1000):
   ti=i/1000;ai=(1-theta)*ti*wage/theta;employed=(1-ti)*wage
   near(theta*ai+(1-theta)*employed,fixed)
   assert theta*math.log(ai)+(1-theta)*math.log(employed)<=math.log(fixed)+1e-10
   assert theta*ai**.4+(1-theta)*employed**.4<=fixed**.4+1e-10
  eps=1e-6
  near(((1-theta-eps)*wage-(1-theta+eps)*wage)/(2*eps),-wage)
near(.2*80,.8*.2*100)
counts['2021三scope财政政策网格']=15*999

# 事故保险：包含一个非可微但严格凹的效用，证明保留凹性法无需新增可微假设。
for pi in (.05,.2,.5,.8,.95):
 W0,m=200,80;mean=W0-pi*m
 utilities=[math.log,lambda w:math.sqrt(w),lambda w:math.log(w)-.001*abs(w-mean)]
 for U in utilities:
  for i in range(1001):
   q=2*m*i/1000;bad=W0-m-pi*q+q;good=W0-pi*q
   near(pi*bad+(1-pi)*good,mean)
   assert pi*U(bad)+(1-pi)*U(good)<=U(mean)+1e-10
  near(W0-m-pi*m+m,W0-pi*m)
counts['2024公平保险含非可微效用网格']=5*3*1001

# 两类菜单：独立按四约束求可行收费区间；搜索数量网格，不先假设两约束同时紧。
def menu(H,L,c):
 qh=H-c;ql=2*L-H-c
 VL=lambda q:L*q-q*q/2
 VH=lambda q:H*q-q*q/2
 TL=VL(ql);TH=VH(qh)-VH(ql)+TL
 vals=(VL(ql)-TL,VL(qh)-TH,VH(qh)-TH,VH(ql)-TL)
 assert vals[0]>=0 and vals[2]>=0 and vals[0]>=vals[1] and vals[2]>=vals[3]
 target=TL+TH-c*(ql+qh)
 # 对任意q_L<=q_H，低IR与高IC的双约束上界；再核低IC/高IR未被忽略。
 for il in range(201):
  l=il/10
  for ih in range(il,201):
   h=ih/10
   tl=VL(l);th=min(VH(h),VH(h)-VH(l)+tl)
   if VL(l)-tl+1e-10 < VL(h)-th:continue
   value=tl+th-c*(l+h)
   assert value<=target+1e-9
 return ql,TL,qh,TH,vals,target
orig=menu(10,8,4);adapt=menu(12,9,3)
assert orig==(2,14,6,38,(0,-8,4,4),20),orig
assert adapt==(3,22.5,9,58.5,(0,-18,9,9),45),adapt
near((10-4)**2/2,18);near((12-3)**2/2,40.5)
counts['原2020与自编菜单四约束网格']=2*(201*202//2)

# 每个指针存在、只写当前字段；新字段唯一，不允许写题干或ID/分钟。
cache={};patch=json.loads(PATCH.read_text())
for op in patch['ops']:
 assert op['op'] in ('rewrite','set-new')
 assert not op['file'].startswith(('学习记录/','方案/课堂执行/'))
 parts=op['pointer'].strip('/').split('/');parts=[p.replace('~1','/').replace('~0','~') for p in parts]
 assert not any('histor' in p.lower() for p in parts)
 assert parts[-1] not in ('studentPrompt','stageId','minutes','outputKeys','scopeId','lessonId')
 d=cache.setdefault(op['file'],load(op['file']));cur=d
 for p in parts[:-1]:cur=cur[int(p)] if isinstance(cur,list) else cur[p]
 assert isinstance(cur,dict)
 if op['op']=='rewrite':assert parts[-1] in cur
 else:assert parts[-1] not in cur
 cur[parts[-1]]=copy.deepcopy(op['value'])
assert len({(o['file'],o['pointer'])for o in patch['ops']})==len(patch['ops'])
result={'passed':True,'numericChecks':counts,'ops':len(patch['ops']),'originalAnswerScopes':list(anchors),'boundary':'独立数值与结构核对，不代替证明内容审查、装入或准入。','sourceHashes':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in cache}}
(HERE/'check-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False))
