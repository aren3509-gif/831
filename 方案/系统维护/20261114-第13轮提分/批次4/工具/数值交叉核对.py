import itertools
import json
import math
from fractions import Fraction as F
from pathlib import Path

checks = []

def add(name, passed, cases, basis):
    checks.append(dict(name=name, passed=bool(passed), cases=cases, basis=basis))

# 从原支付规则枚举所有整数行动的最佳反应，不用给定均衡集反推。
br = {b: {a for a in range(101) if (a if a+b <= 100 else 0) ==
          max(z if z+b <= 100 else 0 for z in range(101))} for b in range(101)}
observed = {(a,b) for a in range(101) for b in range(101) if a in br[b] and b in br[a]}
expected = {(a,100-a) for a in range(101)} | {(100,100)}
add('2018微观3纯策略整数域独立最佳反应', observed == expected, 10201,
    '只验证整数子域；连续域与所有混合分布的完备性另取逐行论证实审。')

mixed_ok = True
for a1,a2 in [(10,20),(25,25),(20,60),(40,60)]:
    b1,b2=100-a2,100-a1
    p1,p2=F(a2,100-a1),F(a1,100-a2)
    for a,b,p,opp_a,opp_b,opp_p in [(a1,b1,p1,a2,b2,p2),(a2,b2,p2,a1,b1,p1)]:
        for z in range(1001):
            z=F(z,10)
            payoff=z*(opp_p*(z+opp_a<=100)+(1-opp_p)*(z+opp_b<=100))
            mixed_ok &= payoff <= a
        mixed_ok &= a*(opp_p*(a+opp_a<=100)+(1-opp_p)*(a+opp_b<=100)) == a
        mixed_ok &= b*(opp_p*(b+opp_a<=100)+(1-opp_p)*(b+opp_b<=100)) == a
add('2018微观3两点混合逐报告核验', mixed_ok, 8008,
    '精确有理数计算支付规则；有限网格不是任意CDF完备性证明。')

# CES原生产式回代及独立预算线搜索，正负参数均覆盖。
ces_ok=True; ces_cases=0; max_grid_excess=0.0
for rho,w1,v,y in itertools.product([-2.,-1.,.25,.5,.8,1.,2.],[.7,2.],[1.1,3.],[.5,2.]):
    if rho < 1:
        h=1/(rho-1); r=rho/(rho-1); H=w1**r+v**r
        cost=y*H**(1/r); x=y*H**(-1/rho)*w1**h; z=y*H**(-1/rho)*v**h
    else:
        cost=y*min(w1,v); x,z=(y,0) if w1 <= v else (0,y)
    out=(x**rho+z**rho)**(1/rho)
    ces_ok &= math.isclose(out,y,rel_tol=1e-10) and math.isclose(w1*x+v*z,cost,rel_tol=1e-10)
    for j in range(1,1000):
        xx=cost*(j/1000)/w1; zz=cost*(1-j/1000)/v
        yy=(xx**rho+zz**rho)**(1/rho)
        max_grid_excess=max(max_grid_excess,yy-y)
        ces_ok &= yy <= y+1e-9
    ces_cases += 1
add('2020微观2嵌套CES原式回验',ces_ok,ces_cases,
    f'内层两投入合价后回代原产出/费用，预算线999点搜索；最大超额{max_grid_excess:.3g}；全域性另审证明。')

bayes_ok=True
for a,ch,c,cl,t in itertools.product([10,20],[7],[5],[2],[F(0),F(1,4),F(1,2),F(1)]):
    cb=(1-t)*ch+t*cl; q2=(10*a-8*c-2*cb)/15
    qh=(20*a-15*ch-4*c-cb)/30; ql=(20*a-15*cl-4*c-cb)/30
    bayes_ok &= qh == (a-ch+q2/2)/2 and ql == (a-cl+q2/2)/2
    bayes_ok &= q2 == (a-c+((1-t)*qh+t*ql)/2)/2 and min(qh,ql,q2)>0
    bayes_ok &= ql-qh == F(ch-cl,2)
add('2022微观5贝叶斯反应方程',bayes_ok,8,
    '精确有理数回代原差异品需求对应的三条利润一阶条件；各自二阶导为-2。')

insurance_ok=True; risk_ok=True
for theta,w in itertools.product([.1,.25,.5,.9],[10.,100.]):
    tax=theta; benefit=(1-theta)*w
    insurance_ok &= math.isclose(theta*benefit,(1-theta)*tax*w,rel_tol=1e-12)
    optimum=theta*math.log(benefit)+(1-theta)*math.log((1-tax)*w)
    for j in range(1,1000):
        t=j/1000; aa=(1-theta)*w*t/theta
        insurance_ok &= theta*math.log(aa)+(1-theta)*math.log((1-t)*w)<=optimum+1e-10
for W in [4.,10.,100.]:
    J=((W+3)*math.log(W+3)-(W-3)*math.log(W-3)-6)/6
    n=20000; dh=6/n
    integ=dh/3*(math.log(W-3)+math.log(W+3)+sum((4 if j%2 else 2)*math.log(W-3+j*dh) for j in range(1,n)))/6
    p=W-math.exp(J)
    risk_ok &= abs(J-integ)<1e-9 and 0<p<W and math.isclose(math.log(W-p),J,rel_tol=1e-12)
add('2021微观4税收保障原预算与效用',insurance_ok,8,'原预算回代并以999个税率值检验，不替代严格凹性证明。')
add('2021微观2均匀风险积分交叉核算',risk_ok,3,'原期望独立Simpson积分与闭式J比较，CE和风险补偿回代。')

phillips_ok=True
for d in [F(1,100),F(1,1000)]:
    prev,now=F(0),2*d; cumul=now
    for t in range(1,31):
        if t>1:
            prev,now=now,(prev+now)/2; cumul+=now
        closed=4*d/F(3)*(1-(-F(1,2))**t)
        total=4*d/F(3)*(t+(1-(-F(1,2))**t)/3)
        phillips_ok &= now==closed and cumul==total
add('2022宏观2滞后失业递推与累计式',phillips_ok,60,'从原二阶递推精确生成逐期值及累计和，再核闭式，不混用两种损失基准。')

is_ok=True; counts=0
for c,j,b,h,l in itertools.product([F(1,5),F(2,5)],[F(1,10),F(1,5)],[-F(1,10),-F(1),-F(2)],[F(1,2),F(2)],[F(1,2),F(2)]):
    aa=1-c-j; D=aa+b*l/h
    if not D:continue
    dy=1/D; dr=-l*dy/h; di=j*dy+b*dr
    is_ok &= aa*dy-b*dr==1 and l*dy+h*dr==0 and (di>0)==(D>0)
    counts+=1
add('2020宏观3保L_r正号的联立比较静态',is_ok,counts,'精确回代IS/LM全微分，正负分母两分支；奇异D=0另按原方程无解处理。')

growth_ok=True; count=0
for alpha,beta,n,g,delta,s in itertools.product([.25,.5],[.2],[.01,.03],[.01,.04],[.02],[.1,.3]):
    mu=beta*(g+n)/(1-alpha); hh=delta+mu; z=(s/hh)**(1/(1-alpha))
    growth_ok &= math.isclose(s*z**alpha,hh*z,rel_tol=1e-11)
    growth_ok &= math.isclose(mu,alpha*mu+beta*(g+n),rel_tol=1e-11)
    growth_ok &= math.isclose(mu-n,(beta*g-(1-alpha-beta)*n)/(1-alpha),abs_tol=1e-12)
    count+=1
add('2025宏观5资源增长稳态与增长率',growth_ok,count,'对转换后的资本动态及原生产式对数恒等式各自回代；存在唯一性/稳定性另审。')

report={'passed':all(c['passed'] for c in checks),'checks':checks,
        'limits':'主控针对改前已审公式的独立数学交叉核算；有限数值与有理数代数不替代新稿逐字段数学实审，不证明学习成果。'}
print(json.dumps(report,ensure_ascii=False,indent=2))
if not report['passed']:raise SystemExit(1)
