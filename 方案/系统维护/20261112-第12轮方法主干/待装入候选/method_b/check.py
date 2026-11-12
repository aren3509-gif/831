"""只读数值、全域证据与补丁边界核对；仅标准库，不改831。"""
import copy, hashlib, json, math, random, sys
from fractions import Fraction as F
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path.cwd().resolve(); HERE=Path(__file__).resolve().parent
p=json.loads((HERE/'patch.json').read_text()); cache={}; before={}
def load(f):
 if f not in cache:
  raw=(ROOT/f).read_bytes(); cache[f]=json.loads(raw.decode('utf-8-sig')); before[f]=copy.deepcopy(cache[f])
 return cache[f]
def walk(o,p):
 for k in p.strip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');o=o[int(k)] if isinstance(o,list) else o[k]
 return o
for op in p['ops']:
 assert op['op'] in ('rewrite','set-new')
 assert not op['file'].startswith(('学习记录/','手机课堂记录/'))
 assert not any('histor' in k.lower() for k in op['pointer'].split('/'))
 assert all(x not in op['pointer'] for x in ('studentPrompt','studentPackets','actualGuidedTask','/minutes','/stageId','/outputKey'))
 obj=load(op['file']);parent,last=op['pointer'].rsplit('/',1);parent=walk(obj,parent);last=last.replace('~1','/').replace('~0','~')
 if op['op']=='rewrite':assert last in parent
 else: assert last not in parent
 parent[last]=op['value']
# 结构红线：补丁不得更改任何原题或学生输出定义；受保护原问只改教师答案与核答后读题指南。
for f in cache:
 def rec(a,b,path=()):
  if isinstance(a,dict):
   for k,v in a.items():
    if k in ('studentPrompt','studentPackets','scopeId','outputKey','outputKeys','stageId','minutes','outputs'):
     assert v==b[k],(f,path,k)
    elif k in b and isinstance(v,(dict,list)):rec(v,b[k],path+(k,))
  elif isinstance(a,list):
   assert len(a)==len(b),(f,path)
   for i,(x,y) in enumerate(zip(a,b)):
    if isinstance(x,(dict,list)):rec(x,y,path+(i,))
 rec(before[f],cache[f])
# 新边际主法与原配方给同一最优：广告题精确有理数。
q=F(15); s=2*q; A=s*s; price=100-3*q+4*s
profit=90*q-7*q*q+4*q*s-s*s
assert (q,s,A,price,profit)==(15,30,900,175,675)
assert 4*q-2*s==0 and 90-6*q==0
assert (-14)*(-2)-4*4>0 # 原二维利润严格凹
checks=6
# 质量例一般尺度B：原保护题B=2、安全题B=6，逐层导数解与原平方全域界完全一致。
for B in (F(2),F(6)):
 qm=B/2; mm=B*B/8; qs=B; ms=B*B/4
 pm=(B-qm)*mm; pim=qm*(B-qm)*mm-mm*mm
 ws=(B*qs-qs*qs/2)*ms-ms*ms
 assert (qm,mm,pim)==((F(1),F(1,2),F(1,4)) if B==2 else (F(3),F(9,2),F(81,4)))
 assert (qs,ms,ws)==((F(2),F(1),F(1)) if B==2 else (F(6),F(9),F(81)))
 for n in range(121):
  Q=B*F(n,60); h=Q*(B-Q); m=max(h,F(0))/2
  val=h*m-m*m
  assert val<=pim
  hS=B*Q-Q*Q/2; mS=max(hS,F(0))/2
  assert hS*mS-mS*mS<=ws
  # 与旧配方法上界恒等：不是用采样代替正文导数全域证明。
  assert h*m-m*m==h*h/4-(m-h/2)**2
  checks+=3
# 政府题：新一维导数与原配方解及社会两层解逐值相同。
sg=F(36,29); ig=sg*sg; qg=3+sg/4
def W(q,s):return (6+s/2)*q-q*q/2-s*s
def G(s):return W(3+s/4,s)
assert F(9,4)-F(29,16)*sg==0
assert (ig,qg,G(sg))==(F(1296,841),F(96,29),F(432,29))
qs=F(48,7); ss=qs/4; Is=ss*ss
assert F(6)-F(7,8)*qs==0
assert (qs,ss,Is,W(qs,ss))==(F(48,7),F(12,7),F(144,49),F(144,7))
assert ig<Is
for n in range(121):
 s=F(n,20)
 assert G(s)<=G(sg)
 assert G(s)==F(432,29)-F(29,32)*(s-sg)**2
 q=F(9*n,120)
 assert q/4<=F(9,4)<6
 assert W(q,q/4)<=W(qs,ss)
 checks+=4
# 两目标的一般边际，用独立中央差分核投资/产量偏导与沿企业反应全导数。
for q,I in [(0.7,0.5),(1.5,0.2),(2.0,0.9)]:
 c=lambda x:1+math.exp(-x); cp=-math.exp(-I)
 P=lambda x:5-x
 pi=lambda q,I:P(q)*q-c(I)*q-I
 w=lambda q,I:5*q-q*q/2-c(I)*q-I
 h=1e-6
 assert abs((pi(q+h,I)-pi(q-h,I))/(2*h)-(5-2*q-c(I)))<1e-7
 assert abs((pi(q,I+h)-pi(q,I-h))/(2*h)-(-q*cp-1))<1e-7
 assert abs((w(q+h,I)-w(q-h,I))/(2*h)-(5-q-c(I)))<1e-7
 assert abs((w(q,I+h)-w(q,I-h))/(2*h)-(-q*cp-1))<1e-7
 qm=lambda x:(5-c(x))/2
 target=lambda x:w(qm(x),x)
 derived=(P(qm(I))-c(I))*(-cp/2)-qm(I)*cp-1
 assert abs((target(I+h)-target(I-h))/(2*h)-derived)<1e-7
 checks+=5
# 无改一般排序反例的完整资源；确认原第三问正文与六轮证明未被补丁删除。
f='资料/教学备课/规范答卷逐问审定R3.json'
assert cache[f]['answers']['index-2025-micro-5:scope-3']['answerMarkdown']==before[f]['answers']['index-2025-micro-5:scope-3']['answerMarkdown']
f='资料/教学备课/R5完整复验/非保护完整基线.json'
assert cache[f]['plans'][21]['teachingRounds'][3]==before[f]['plans'][21]['teachingRounds'][3]
print(json.dumps({'passed':True,'ops':len(p['ops']),'numericAndIdentityChecks':checks,'files':len(cache),'protectedPromptsIdsMinutesOutputsUnchanged':True,'counterexampleResourcesUnchanged':True,'boundary':'有限数值抽核与代数恒等用于交叉验证；全域性依据为正文逐层凹性、导数符号与原完整反例，不能以数值采样代替证明。'},ensure_ascii=False))
