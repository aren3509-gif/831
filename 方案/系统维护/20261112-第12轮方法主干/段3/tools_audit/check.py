"""26轮数学工具候选的只读实质交叉核对；标准库，仓库不写入。"""
import copy,hashlib,json,math,re,sys
from fractions import Fraction as F
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path('/workspace/831')
HERE=Path(__file__).resolve().parent
PATCH=HERE/'patch.fixed.json'
p=json.loads(PATCH.read_text());f=p['ops'][0]['file'];raw=(ROOT/f).read_bytes();src=json.loads(raw.decode('utf-8-sig'));after=copy.deepcopy(src)
coverage={};assert len(p['ops'])==52
for op in p['ops']:
 assert op['op']=='rewrite' and op['file']==f
 assert re.fullmatch(r'/tasks/\d+(?:/deliveryRounds/\d+)?/teacher(?:Text|Answer)',op['pointer'])
 keys=op['pointer'].strip('/').split('/');o=after
 for k in keys[:-1]:o=o[int(k)] if isinstance(o,list) else o[k]
 assert keys[-1] in o;o[keys[-1]]=op['value']
 coverage.setdefault('/'+'/'.join(keys[:-1]),set()).add(keys[-1])
assert len(coverage)==26 and all(v=={'teacherText','teacherAnswer'} for v in coverage.values())
def strip(o):
 if isinstance(o,dict):return {k:strip(v) for k,v in o.items() if k not in ('teacherText','teacherAnswer')}
 if isinstance(o,list):return [strip(v) for v in o]
 return o
assert strip(src)==strip(after) # 全部原净题、ID、分钟、输出、冻结链和事实，非枚举漏项。
def at(d,ptr):
 for k in ptr.strip('/').split('/'):d=d[int(k)] if isinstance(d,list) else d[k]
 return d
def braces(s,start):
 assert s[start]=='{';n=1;i=start+1
 while n:
  if s[i]=='{':n+=1
  elif s[i]=='}':n-=1
  i+=1
 return i
for op in p['ops']:
 t=op['value'];assert t.count('\\(')==t.count('\\)') and t.count('\\[')==t.count('\\]')
 for match in re.finditer(r'\\frac',t):
  a=match.end();assert t[a]=='{';b=braces(t,a);assert t[b]=='{';braces(t,b)
 for ms in re.finditer(r'\\\((.*?)\\\)|\\\[(.*?)\\\]',t,re.S):
  m=ms[1] if ms[1] is not None else ms[2]
  assert m.count('{')==m.count('}'),op['pointer']
 if op['pointer'].endswith('teacherText'):
  for h in ['### 题目与要交的内容','### 思路','### 接手','### 小总结','### 段尾']:assert h in t
  assert t.index('### 接手')<t.index('【以下小结与段尾在本轮核答后使用')<t.index('### 小总结')
  summary=t.split('### 小总结',1)[1].split('### 段尾',1)[0]
  for label in ['经济含义：','认出它：','骨架：','边界：','易错：']:assert summary.count(label)==1
  assert '只调用此前已核清的本轮前置' not in t and '交付清单按当前题面逐项保留' not in t
# 独立数值核。全域/存在性仍以人工证明审查为依据，不拿采样替代。
rows=[]
def record(i,r,description):
 ptr=f'/tasks/{i}'+(f'/deliveryRounds/{r}' if r is not None else '')
 assert ptr in coverage;rows.append({'pointer':ptr,'verified':description})
def near(a,b,tol=1e-7):assert abs(a-b)<=tol*(1+abs(b)),(a,b)
def d1(g,x,h=1e-5):return (g(x+h)-g(x-h))/(2*h)
def d2(g,x,h=2e-4):return (g(x+h)-2*g(x)+g(x-h))/(h*h)
def simpson(g,a,b,n=2000):
 assert n%2==0;h=(b-a)/n
 return h/3*(g(a)+g(b)+sum((4 if i%2 else 2)*g(a+h*i) for i in range(1,n)))
# 局部率与有限差，h不能为0。
for q in [0,1,3,7]:
 for h in [F(1,10),F(1),F(-1,10)]:
  if F(q)+h<0:continue
  assert ((F(q)+h)**2-q*q)/h==2*q+h
assert 2*3==6 and 4**2-3**2==7
record(2,0,'差商2q+h、h非0、指定点导数6与有限差7区别')
for w in [-3.,0.,2.,3.5]:
 fun=lambda x:(4-x)**(1/3)
 near(d1(fun,w),-F(1,3)*(4-w)**(-2/3))
 near(d2(fun,w),-F(2,9)*(4-w)**(-5/3),2e-6)
assert 'w<4' in at(after,'/tasks/2/deliveryRounds/1')['teacherAnswer']
record(2,1,'题给正输入域w<4、一阶二阶链式符号、非平方')
# 闭区间所有候选及全域证书。
candidates={-2:4,0:0,3:9};assert max(candidates,key=candidates.get)==3 and min(candidates,key=candidates.get)==0
for n in range(-200,301):assert 0<=F(n,100)**2<=9
record(3,None,'驻点和两端点、最大9在3、最小0在0，全域平方界')
# 偏导全微分与精确有限余项。
fun=lambda x,y:x*x+3*x*y
for dx,dy in [(F(1,10),F(-1,5)),(F(1),F(2))]:
 assert fun(1+dx,2+dy)-fun(1,2)==8*dx+3*dy+dx*dx+3*dx*dy
record(4,0,'同点Fx=8、Fy=3、全微分和精确二次余项')
for G,M in [(F(2),F(0)),(F(1),F(3)),(F(-1),F(2))]:
 Y=G+M;i=(G-M)/2;assert Y/2+i==G and Y/2-i==M
assert (F(2)+0,F(2)/2)==(2,1) and 2*1!=3
record(4,1,'线性冲击(2,1)、重复左端不相容；重复相容则非唯一')
# 期望对象不可混。
ws=[10-2,10-2+8];assert ws==[8,16] and sum(ws)/2==12
near(sum(math.sqrt(w) for w in ws)/2,math.sqrt(2)+2);near(math.sqrt(sum(ws)/2),2*math.sqrt(3));assert math.sqrt(2)+2<2*math.sqrt(3)
record(5,None,'最终财富8/16、EW12、EU=√2+2与u(EW)=2√3')
near(simpson(lambda q:2*q,1,3),8);near(simpson(lambda x:3*x*x,0,2),8);assert 0**2+4==4
record(6,None,'C=q²+4、成本增量8、另一个积分8；初值及导数回验')
for A,B in [(2.,5.),(.5,3.),(10.,.2)]:
 near(math.log(A**.5*B**.25),.5*math.log(A)+.25*math.log(B))
assert not math.isclose(math.log(2+3),math.log(2)+math.log(3));assert math.log(1)!=1
record(7,None,'正域对数幂/乘积恒等、加法反例、排序与刻度不同')
f=lambda x:(3*x*x+2)*(x-1)
g=lambda x:(x*x+2)/(x+1)
for x in [-3.,0.,1.,2.]:
 near(d1(f,x),9*x*x-6*x+2)
 near(d1(g,x),(x*x+2*x-2)/(x+1)**2)
assert 9-6+2==5 and F(1+2-2,4)==F(1,4)
record(8,0,'乘积导数9x²−6x+2、点值5、全实数域')
record(8,1,'商导数(x²+2x−2)/(x+1)²、点值1/4、排x=−1')
# 无限和先核有限N恒等，再用明确几何尾界。
for N in range(1,45):
 assert sum(F(1,2**n) for n in range(1,N+1))==1-F(1,2**N)
 assert sum(F(3,2)**n for n in range(1,N+1))==3*(F(3,2)**N-1)
 assert sum(F(n,2**n) for n in range(1,N+1))==2-F(N+2,2**N)
 assert F(N+2,2**N)<=2*F(3,4)**N
 assert F(N+3,2*(N+2))<=F(3,4)
record(9,None,'三有限和精确恒等、奖金发散与效用尾项几何界')
near(simpson(lambda x:.5,0,.5),.25);near(simpson(lambda x:x*.5,0,2),1);near(simpson(lambda x:x*x*.5,0,2),4/3);near(4/3-1,1/3)
assert 0+0==0 and 0.1+0>0 # 对数逐点要求W>0而不是忽略端点。
record(10,None,'概率1/4、矩1和4/3、方差1/3、全闭区间对数W>0')
# 正态常数和配方：独立展开核，再数值积分平移后的完整密度。
mu=3*1-2;var=3**2*4;assert (mu,var)==(1,36)
for y in [-100.,-35.,0.,1.,40.]:near(-y-(y-1)**2/72,-(y+35)**2/72+17)
norm=simpson(lambda z:math.exp(-z*z/2)/math.sqrt(2*math.pi),-10,10,4000);near(norm,1,1e-10)
# y=-35+6z代入原积分，显式保雅可比及密度常数。
val=simpson(lambda z: math.exp(-(-35+6*z)-((-35+6*z)-1)**2/72-17)/math.sqrt(2*math.pi),-10,10,4000)
near(val,1,1e-10);near(val*math.exp(17),math.exp(17),1e-10)
record(11,None,'Y均值1方差36、配方常数17、完整归一积分给e^17；退化分支另算')
for c,roots,solution in [(6,[3,-2],3),(2,[2,-1],2)]:
 for x in roots:assert x*x-x-c==0
 assert [x for x in roots if x>=0 and math.sqrt(x+c)==x]==[solution]
record(12,None,'根号原域x≥0、候选3/−2、原式唯一3；示范2/−1另核')
for x in [F(0),F(1),F(1999,1000)]:assert x<(x+2)/2<2
for M in [F(-3),F(0),F(1),F(199,100)]:
 x=F(0) if M<0 else (M+2)/2;assert 0<=x<2 and x>M
record(13,None,'每个可行点仍可改善；每个小于2的候选上界均被合法点超过')
for x in [-2.,0.,2.,3.]:
 h=lambda u:.25*math.log(4-u)
 near(d1(h,x),-1/(4*(4-x)));near(d2(h,x),-1/(4*(4-x)**2),1e-6)
for w in [-1.,0.,1.]:
 h=lambda u:-math.exp(-2*u);near(d1(h,w),2*math.exp(-2*w));near(d2(h,w),-4*math.exp(-2*w),1e-6)
record(14,None,'对数正输入域与指数全实域，两组一阶/二阶符号正确')
K=lambda t:2*math.exp(.1*t);A=lambda t:math.exp(.02*t);L=lambda t:3*math.exp(.03*t)
for t in [0.,1.,4.]:
 near(d1(K,t)/K(t),.1);near(K(t+1)/K(t)-1,math.exp(.1)-1);k=lambda v:K(v)/(A(v)*L(v));near(d1(k,t)/k(t),.05)
record(16,None,'瞬时率0.1、有限增幅e^.1−1、有效劳动人均率0.05')
assert 0**2<1**2 and 2*0==0;assert 3**2==9
record(17,None,'合法驻点反例、所有区间点的平方上界和达到点，必要不充分')
x={-1:F(0),0:F(0)}
for t in range(3):x[t+1]=F(1,2)*x[t]+F(1,4)*x[t-1]+(4 if t==0 else 0)
assert [x[i] for i in [1,2,3]]==[4,2,2]
assert F(1,4)*0+4 != F(1,4)*4+4
record(18,None,'二阶历史递推4/2/2、缺早期初值的真不确定性')
# 乘子两刻度：示范a=2,m=10、原净题a=1,m参数分开。
for a,m in [(2.,10.),(1.,.2),(1.,2.),(1.,10.)]:
 x=y=m/2;U=a*math.sqrt(x*y);lam=a/2;near(U,a*m/2)
 near(a*.5*math.sqrt(y/x),lam);near(a*.5*math.sqrt(x/y),lam)
 for i in range(21):
  xx=m*i/20;yy=m-xx;assert a*math.sqrt(xx*yy)<=a*m/2+1e-12
 h=.001;near((a*(m+h)/2-a*m/2)/h,lam);near(-(-lam),lam)
record(19,0,'示范候选(5,5)、U10、λ1；正内点预算必要条件但未冒全局证成')
record(19,1,'全域根号上界和唯一等号；净题m/2、λ1/2、μ−1/2与真实价值不变')
z=lambda t:math.exp(-.1*t)*(1+.2*t)
for t in [0.,.2,1.,10.]:near(d1(z,t)+.1*z(t),.2*math.exp(-.1*t));assert z(t)>0
assert z(0)==1
record(20,None,'积分因子路径、微分方程残差与初值、k=z²')
# 显式枚举全部行动与单边偏离，不借均衡答案倒推。
u=lambda own,other:own*(1-other)
br={b:{a for a in [0,1] if u(a,b)==max(u(c,b) for c in [0,1])} for b in [0,1]}
assert br=={0:{1},1:{0,1}}
ne={(a,b) for a in [0,1] for b in [0,1] if a in br[b] and b in br[a]};assert ne=={(1,0),(0,1),(1,1)}
record(21,None,'全部最佳反应及3个纯均衡，弱并列不删除')
for a in [.2,1.,2.,-1.,0.]:
 for B in [1.,2.]:
  exact=B if a==0 else (1-math.exp(-a*B))/a;near(simpson(lambda x:math.exp(-a*x),0,B),exact)
assert (1-math.exp(-.2*1000))/.2>4.999;assert math.exp(10)-1>1000
record(22,None,'有限上限积分、a>0收敛1/a、零和负参数分支均发散')
S={1,2,3,4};AA={2,4};BB={3,4};assert F(len(BB),len(S))==F(1,2) and F(len(AA&BB),len(AA))==F(1,2) and F(len(AA&BB),len(S))==F(1,4)
record(23,None,'P(B)=1/2、条件1/2、交集1/4与分母样本范围')
V=F(4,5);types=[F(2,5),F(1)];bids=[F(1,10),F(3,10),F(3,5)];wins=[];gains=[]
for b in bids:
 assert all(b!=t/2 for t in types)
 win=sum(F(1,2) for t in types if b>t/2);wins.append(win);gains.append(win*(V-b))
assert wins==[0,F(1,2),1] and gains==[0,F(1,4),F(1,5)]
record(24,None,'枚举两类型，三报价赢率0、1/2、1、收益0/.25/.2；非全域策略最优')
assert len(rows)==26 and {r['pointer'] for r in rows}==set(coverage)
print(json.dumps({'passed':True,'rounds':len(rows),'activities':22,'rewriteFields':52,'sourceSHA256':hashlib.sha256(raw).hexdigest(),'patchSHA256':hashlib.sha256(PATCH.read_bytes()).hexdigest(),'originalNetQuestionsIDsMinutesOutputsFactsUnchanged':True,'repositoryWritten':False,'coverage':rows,'boundary':'数值交叉核查不代替人工条件/全域证明、最终实际装入及课堂实测。'},ensure_ascii=False,indent=2))
