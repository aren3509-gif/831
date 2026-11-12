import json,copy
from pathlib import Path
ROOT=Path('/workspace/831');OUT=Path(__file__).parent
F='资料/教学备课/微观课程实施候选.json';P='资料/教学备课/R5完整复验/非保护完整基线.json';A='资料/教学备课/规范答卷逐问审定R3.json';I='资料/教学备课/教师全量训练任务索引.json';T='资料/教学备课/任务类型与条件选法R5.json';M='资料/教学备课/必要方法覆盖映射.json';R='方案/课堂执行/已审课堂活动登记R5.json'
D={f:json.loads((ROOT/f).read_text(encoding='utf-8-sig')) for f in [F,P,A,I,T,M,R]};ops=[]
def rw(f,p,v):
 cur=D[f]
 for x in p.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~');cur=cur[int(x)] if isinstance(cur,list) else cur[x]
 if cur!=v:ops.append(dict(op='rewrite',file=f,pointer=p,value=v))
def new(f,p,v): ops.append(dict(op='set-new',file=f,pointer=p,value=v))
def summary(e,r,b,bd,err):return '\n'.join(['**小总结**','- 经济含义：'+e,'- 认出它：'+r,'- 骨架：'+b,'- 边界：'+bd,'- 易错：'+err])
# Teacher-only continuous explanations. Clean original prompts are intentionally untouched.
mc0=r'''## 两车间：用边际成本安排给定产量
本段把同一批产品分给两个车间，使总成本最低；以后不同工厂也先比较边际成本。

**题目与条件**
两个车间成本为 \(c_1(y_1)=y_1^2\)、\(c_2(y_2)=y_2^2\)，合计生产给定的 \(y\ge0\)。采用连续非负产量，\(y_1+y_2=y\)。求两车间产量及厂商成本函数。

**思路**
总产量已定，只能换生产地点
↓ 比较多生产一单位各增加多少成本（边际成本）
↓ 两厂都生产时，往新增成本较低的一边调
↓ 找到不能再降低成本的分配，再核边界和总成本

**第1步　固定总量再调分配**
把第一厂产量记为 \(t\)，第二厂就是 \(y-t\)，可选范围为 \(0\le t\le y\)：
\[g(t)=t^2+(y-t)^2。\]
总量 \(y\) 不变，减少第一厂一单位就要增加第二厂一单位。

**第2步　求边际成本并联立**
用 \(\left(t^2\right)'=2t\)，有 \(MC_1=2y_1\)、\(MC_2=2y_2\)。在两厂均正产时，若边际成本不等，就把一点产量从边际成本高的厂移到低的厂。候选满足
\[2y_1=2y_2，\qquad y_1+y_2=y，\]
故 \(y_1=y_2=\frac{y}{2}\)。这是相同成本下的均分结论，不是多厂题都均分。

**第3步　核最低与零产量**
直接对消元后的总成本求导：
\[g'(t)=4t-2y，\qquad g''(t)=4>0。\]
导数在 \(t=\frac{y}{2}\) 左侧为负、右侧为正，所以该可行点是唯一最低点。\(y=0\) 时只有全零。
\[C(y)=2\left(\frac{y}{2}\right)^2=\frac{y^2}{2}。\]
经济含义：同样的总产量在两个相同凸成本车间分担，比集中生产便宜。

原平方差只作验算：
\[y_1^2+y_2^2=\frac{y^2}{2}+\frac{(y_1-y_2)^2}{2}，\]
结果与边际成本法相同。

接手只交一份短稿：总量约束、边际成本联立、产量与成本，并核零产量。'''
mc1=r'''## 两分厂：先辨成本曲率，再求厂商成本
本段处理三种成本技术；沿用“固定总量再分配”，边际成本相等只在适合的分支使用。

**题目与条件**
某厂商有两个分厂，求其生产 \(y\) 的成本函数。采用 \(y\ge0\)、\(y_1,y_2\ge0\)、\(y_1+y_2=y\)。三种技术分别是：
（1）\(c_1(y_1)=\frac{y_1^2}{4}\)，\(c_2(y_2)=y_2\)；
（2）\(c_1(y_1)=\sqrt{y_1}\)，\(c_2(y_2)=4\sqrt{y_2}\)；
（3）\(c_1(y_1)=y_1^2\)，\(c_2(y_2)=2y_2^2\)。
答卷每问交成本函数，分段处交适用区间和最低依据。

**思路**
同一总量可以分给不同厂
↓ 先看增产时成本上升得更快还是更慢
↓ 凸成本求边际条件并核零产量；凹成本比较端点
↓ 把最省钱的分配代回原成本

**第1步　凸成本与线性成本的边界分段（第1问）**
令 \(t=y_1\)，则
\[g(t)=\frac{t^2}{4}+y-t，\quad 0\le t\le y。\]
由 \(\left(\frac{t^2}{4}\right)'=\frac{t}{2}\)，得
\[g'(t)=\frac{t}{2}-1=MC_1-MC_2，\qquad g''(t)=\frac12>0。\]
候选 \(t=2\)。当 \(y\le2\)，候选超出区间或在右端，区间内成本随 \(t\) 增加而下降，故全给第一厂；当 \(y\ge2\)，在 \(t=2\) 达到最低。于是
\[C(y)=\begin{cases}\frac{y^2}{4}，&0\le y\le2，\\ y-1，&y\ge2。\end{cases}\]
分配分别为 \((y,0)\)、\((2,y-2)\)。经济含义：第一厂边际成本升到第二厂的1之前，第二厂不必开工。\(y=2\) 两式都为1。

**第2步　凹成本比较端点（第2问）**
这里 \(g(t)=\sqrt t+4\sqrt{y-t}\)。\(y>0\) 且 \(0<t<y\) 时，由 \(\left(\sqrt t\right)'=\frac{1}{2\sqrt t}\) 得
\[g''(t)=-\frac{1}{4t^{\frac32}}-\frac{1}{(y-t)^{\frac32}}<0。\]
这是凹函数：曲线在连接两端点的弦上方。因此内部值不低于两个端点中较小的值；严格凹还排除内部并列最低。两端成本为
\[g(0)=4\sqrt y，\qquad g(y)=\sqrt y。\]
所以 \(C(y)=\sqrt y\)，唯一分配 \((y,0)\)；\(y=0\) 为全零。经济含义：这类递减边际成本产生集中生产，不能把边际成本相等的驻点当最低点。

**第3步　两种凸成本联立边际条件（第3问）**
\[MC_1=2y_1，\quad MC_2=4y_2，\quad 2y_1=4y_2，\quad y_1+y_2=y。\]
解得 \(y_1=\frac{2y}{3}\)、\(y_2=\frac y3\)。消元总成本 \(g(t)=t^2+2(y-t)^2\) 有 \(g''(t)=6>0\)，候选在区间内，故是唯一最低点：
\[C(y)=\left(\frac{2y}{3}\right)^2+2\left(\frac y3\right)^2=\frac{2y^2}{3}。\]
第一厂增产更便宜，所以承担更多产量，不是均分。三个分问均核总量、非负与 \(y=0\) 后，再进入原题唯一完整写稿；原配方与根号下界只留作验算。'''
mc2=r'''## 多厂：先把平均成本还原为总成本
本段把两厂边际成本相等推广到 \(K\) 厂，求所有正二次系数下的最低成本分配。

**题目与条件**
\(AC_k(q_k)=a+b_kq_k\)，\(k=1,\ldots,K\)，\(q=\sum_kq_k\)，原题给 \(q<\frac{a}{\max_k|b_k|}\)。本段 \(b_k>0\) 对所有厂成立。采用连续非负产量 \(q,q_k\ge0\)，无单厂容量上限。求各厂如何生产，并说明最低成本依据。

**思路**
平均成本是每件花费
↓ 乘产量得到总成本，再求新增一件的成本
↓ 总量固定，把产量往边际成本低的厂挪
↓ 联立共同边际成本与总量，核唯一最低

**第1步　由平均成本求边际成本**
\[TC_k(q_k)=q_kAC_k(q_k)=aq_k+b_kq_k^2，\]
\[MC_k=\frac{dTC_k}{dq_k}=a+2b_kq_k。\]
求导用了 \((q_k^2)'=2q_k\)。\(AC\) 不是 \(MC\)，不能对平均成本直接求导充当边际成本。

**第2步　确定各厂都正产（\(q>0\)）**
若某厂零产，它的边际成本为 \(a\)；总量正必有另一厂正产，边际成本大于 \(a\)。把一点产量移给零产厂能降低成本，故最优时所有厂正产。共同边际成本满足
\[a+2b_kq_k=\lambda，\qquad q_k=\frac{\lambda-a}{2b_k}。\]
这里 \(\lambda\) 只是各厂相同的边际成本，不要求先学拉格朗日法。

**第3步　用总量求共同值**
记 \(H=\sum_{j=1}^K\frac{1}{b_j}>0\)，则
\[q=\frac{\lambda-a}{2}H，\qquad \lambda-a=\frac{2q}{H}，\]
\[q_k^*=\frac{q}{b_kH}。\]
系数越大，边际成本随产量升得越快，最优分到的产量越少。

**第4步　核全局最低并代回**
总成本为 \(aq+\sum_kb_kq_k^2\)，各 \(b_k>0\)，故是严格凸函数，在凸的固定总量可行集上，共同边际成本解是唯一全局最小。具体说，对任意另一可行分配沿直线移动，总成本二阶导为 \(2\sum_kb_k(q_k-q_k^*)^2>0\)，在候选的一阶变化为 \(\lambda\sum_k(q_k-q_k^*)=0\)，因此离开候选只会增加成本。
\[\sum_kq_k^*=\frac qH\sum_k\frac1{b_k}=q，\qquad C_{\min}=aq+\frac{q^2}{H}。\]
\(q=0\) 时只有全零。原上界保留；平均成本为正不能在其他分支被误说成边际成本必正。原加权平方与柯西下界留作验算。'''
mc3=r'''## 负系数与混合系数：先排分散，再比较单厂端点
本段保留同一原题总量与非负条件，分别处理全部 \(b_k<0\) 和至少一正一负；不再套正系数的共同边际成本解。

**题目与条件**
\(AC_k(q_k)=a+b_kq_k\)，\(q=\sum_kq_k\)，\(q<\frac{a}{\max_k|b_k|}\)，\(q_k\ge0\)。分别求全负、正负混合时的全部最优分配，包括最负系数并列与 \(q=0\)。总成本仍为
\[C=aq+\sum_kb_kq_k^2。\]

**思路**
总量固定，共同一次项不影响配置
↓ 混合情形先把非负系数厂的产量转给负系数厂
↓ 负系数厂之间的成本是凹的，分散不可能更便宜
↓ 比较单厂全产成本，列出所有并列最低

**第1步　排除非负系数厂正产（混合情形）**
至少有一个负系数厂 \(i\)。若 \(b_j\ge0\) 的厂 \(j\) 还有产量，把它的一点产量 \(d>0\) 移给厂 \(i\)，总量不变。二次成本的变化为
\[b_i(2q_id+d^2)+b_j(-2q_jd+d^2)<0，\quad0<d\le q_j。\]
第一项严格负；第二项非正。因此任何非负系数厂正产都还可改进，最优只能用负系数厂。

**第2步　负系数厂之间比较端点**
若两家负系数厂都有正产量，保持两家合计 \(s\) 不变，令一家产量为 \(t\)，两家二次成本为
\[h(t)=b_it^2+b_j(s-t)^2，\quad0\le t\le s，\qquad h''(t)=2(b_i+b_j)<0。\]
曲线严格在两端连线之上，所以内部的分散生产严格贵于至少一个端点。最优不可能有两家正产。这个论证也覆盖“全负”分支。

**第3步　列出全部最优**
令 \(b_{\min}=\min_k b_k<0\)。单厂全产成本为 \(aq+b_kq^2\)，比较可知：\(q>0\) 时，任选一家 \(b_k=b_{\min}\) 的厂承担全部 \(q\)，其余为0，且只有这些分配最优。
\[C_{\min}=aq+b_{\min}q^2。\]
若最负厂并列，每一家都可单独全产，但不能把产量在它们之间混分；\(q=0\) 只有全零。

原条件 \(q_k\le q<\frac a{\max|b_k|}\) 保证 \(a+b_kq_k>0\)，即平均成本为正；\(MC_k=a+2b_kq_k\) 带系数2，不能据同一上界断言为正。原负系数下界链保留为验算。'''
cv0=r'''## 从预算图读端点，核全部最优消费
本段用两商品图识别端点，再说明比较端点能够覆盖可行区域的依据；图仍由教师示范，不能记作学生独立作图。

**题目**
平新乔第1讲习题2：\(u(x_1,x_2)=\max\{x_1,x_2\}\)。第（1）问画三条无差异曲线；第（2）问在 \(p_1=1,p_2=2\)、收入10时，在同图找到最优消费组合。采用非负连续数量。

**思路**
收入和价格限定能买的区域
↓ 读清同效用曲线对应哪些消费束
↓ 说明目标的凸性允许从区域端点寻找最大值
↓ 比较原效用，再核是否还有并列解

**第1步　读图示范（第1问）**
\(\max\) 只取较大的数。效用恰为 \(k>0\)，表示两个数量都不超过 \(k\)，且至少一个等于 \(k\)。因此曲线从 \((0,k)\) 水平到 \((k,k)\)，再竖直到 \((k,0)\)，不是折角向右上延伸。

![max效用三条原题曲线与预算](D:/ChatGPT/831手册/带学系统/资料/教学备课/审定复用/既有Word图/image5.png)

横轴是商品1数量，纵轴是商品2数量；图中三条效用曲线分别为 \(k=2,5,10\)。预算线 \(x_1+2x_2=10\) 连接 \((10,0)\)、\((0,5)\)，与两轴围成的三角形含边界都是买得起的组合。

**第2步　说明可比较端点（第2问）**
凸函数的含义是：把两种组合按比例混合，混合组合的函数值不高于两个函数值按同样比例加权。
\[f(\theta A+(1-\theta)B)\le\theta f(A)+(1-\theta)f(B)，\quad0\le\theta\le1。\]
\(\max\{x_1,x_2\}\) 满足它：混合后的每个坐标都不超过右边两项最大值的加权和。反复混合就能覆盖三角形，所以三角形里任一组合的效用不高于三个顶点效用中的最大值。

**第3步　比较并核唯一**
三个顶点 \((0,0)\)、\((10,0)\)、\((0,5)\) 的效用为0、10、5，故 \((10,0)\) 最优。任意可行点可写为这三点的凸组合；若给后两个低效用顶点任何正权重，其加权效用就严格小于10。因此只有 \((10,0)\) 达到10。

直接核验也有 \(x_1\le10,x_2\le5\)，所以 \(u\le10\)；\(u=10\) 必有 \(x_1=10,x_2=0\)。接手仍只做原第（2）问的图与最优选择，曲线示范不授独立作图。'''
# Avoid accidentally reversed reference above: low vertices are origin and good2, not "后两个".
cv0=cv0.replace('若给后两个低效用顶点任何正权重','若给原点或商品2轴端点任何正权重')
cv1=r'''## 凸效用：把全体可行束归到预算顶点
本段先建立端点比较的全域依据，再下一段完成三种数量的选择；不把内部驻点当最大。

**题目与条件**
2024原问：\(U(x,y,z)=x^2+3y^2+8z^2\)，三商品价格分别为1、2、4，收入16，求最优选择下各商品消费量。采用 \(x,y,z\ge0\)，预算 \(x+2y+4z\le16\)。原问要求交三种最优数量；最大效用用于证明。

**思路**
预算限定一个包含没花完钱组合的区域
↓ 平方目标是凸的，混合组合不会超过端点效用的加权平均
↓ 列出所有预算顶点并比较原效用
↓ 用凸组合核全域与全部并列解

**第1步　核凸性**
平方函数满足
\[\theta a^2+(1-\theta)b^2-[\theta a+(1-\theta)b]^2=\theta(1-\theta)(a-b)^2\ge0。\]
因此每个平方项是凸函数；本题三项乘的是正系数，相加仍凸。经济含义：混合购买的效用不高于把预算集中到各端点后效用的加权平均。这与前面适合内点条件的效用不同，不能机械令每元边际效用相等求最大。

**第2步　列全预算顶点并覆盖未花完钱的束**
预算区域的四个顶点是
\[O=(0,0,0)，\quad A=(16,0,0)，\quad B=(0,8,0)，\quad C=(0,0,4)。\]
任意可行束均有非负权重
\[\lambda_A=\frac{x}{16}，\quad\lambda_B=\frac{y}{8}，\quad\lambda_C=\frac{z}{4}，\quad\lambda_O=1-\lambda_A-\lambda_B-\lambda_C\ge0，\]
且四权重之和为1，\((x,y,z)=\lambda_OO+\lambda_AA+\lambda_BB+\lambda_CC\)。这里 \(\lambda_O\) 对应未花掉的预算比例，不能漏掉它。
凸性给
\[U(x,y,z)\le\lambda_OU(O)+\lambda_AU(A)+\lambda_BU(B)+\lambda_CU(C)\le\max\{U(O),U(A),U(B),U(C)\}。\]
所以比较四点确实覆盖所有可行束，不是只算几个点就猜答案。下一段把四点代入原效用并查全部最优。'''
cv2=r'''## 比较四个顶点，交齐三种最优数量
本段接刚才的凸组合依据，求原问全部最优消费束。

**第1步　代回原效用**
\[U(O)=0，\quad U(A)=16^2=256，\quad U(B)=3\times8^2=192，\quad U(C)=8\times4^2=128。\]
唯一最高顶点为 \(A\)。这四个数都是效用，不是花费。

**第2步　核唯一并回题**
沿上一段，若 \(\lambda_A<1\)，其余低于256的顶点至少有一个正权重，所以
\[\lambda_O0+\lambda_A256+\lambda_B192+\lambda_C128<256。\]
故任何非 \(A\) 的可行束效用都小于256，唯一最优为
\[(x^*,y^*,z^*)=(16,0,0)。\]
预算检验 \(16+2\times0+4\times0=16\)，原效用为256。经济含义：在这组效用和价格下集中买商品 \(x\) 最好；不能推广到所有消费者。答卷必须交三个数量，不只写最大效用或“全买第一种”。

本课原平方上界链只作验算，保留在历史原稿。关闭讲解后按原安排发一次完整净题、冻结与核答，本段不另加短稿。'''
cv3=r'''## 条件改变后重新比较，保留全部并列解
本段说明端点法何时足够、何时还要查混合点；接手仍是原自编题，不新增练习。

**思路**
条件变化会改变目标形状
↓ 先核凸性和可行域顶点
↓ 比较原目标值
↓ 有并列时再核混合点，不能只报看见的端点

**第1步　用两个已有对照辨并列**
设 \(a,b\ge0\)、\(a+b\le B\)、\(B>0\)。平方目标 \(a^2+b^2\) 严格凸；两个花完预算的顶点 \((B,0)\)、\((0,B)\) 都给 \(B^2\)。二者的真混合点由严格凸性给更小值，所以只有这两个顶点最优。
改成线性目标 \(a+b\)，整条 \(a+b=B\) 都达到 \(B\)，包括混合点。线性同时满足凸与凹，端点有最大值不等于最大值只能在端点。

**第2步　接回已有自编题**
C-G01：\(x,y\ge0\)，两商品价格1、2，收入10，\(U=x^2+2y^2\)。求全部最优消费束并给全域依据；指出与刚才三商品原题相比哪些数值变化、哪些条件仍支持证明。
先据本题条件写预算，再自己列顶点、核凸性、比较原效用并交齐数量。这里不先给本题顶点值和答案；教师核稿在提交后用。'''
# Answers use exam style, independent of explanatory sections.
ANS={
'index-2018-micro-2:scope-1':r'''采用 \(y\ge0\)、\(y_1,y_2\ge0\)、\(y_1+y_2=y\)。令 \(t=y_1\)，则 \(0\le t\le y\)，
\[g(t)=\frac{t^2}{4}+y-t，\quad g'(t)=\frac t2-1，\quad g''(t)=\frac12>0。\]
候选 \(t=2\)；由导数符号及可行区间得 \(t^*=\min\{y,2\}\)，故
\[C(y)=\begin{cases}\frac{y^2}{4}，&0\le y\le2，\\ y-1，&y\ge2。\end{cases}\]
最优配置分别为 \((y,0)\)、\((2,y-2)\)，均非负且合计为 \(y\)。\(y=2\) 两段同为1；\(y=0\) 为全零。''',
'index-2018-micro-2:scope-2':r'''采用 \(y\ge0\)、\(y_1,y_2\ge0\)、\(y_1+y_2=y\)。\(y=0\) 时成本为0。\(y>0\) 时令 \(t=y_1\)，
\[g(t)=\sqrt t+4\sqrt{y-t}，\quad0\le t\le y，\qquad g''(t)=-\frac{1}{4t^{\frac32}}-\frac{1}{(y-t)^{\frac32}}<0\quad(0<t<y)。\]
\(g\) 在闭区间连续且严格凹，内部值严格高于两端点连线，不可能是最小值。\(g(0)=4\sqrt y>g(y)=\sqrt y\)，故唯一最优配置为 \((y_1^*,y_2^*)=(y,0)\)，成本函数 \(C(y)=\sqrt y\)。''',
'index-2018-micro-2:scope-3':r'''采用 \(y\ge0\)、\(y_1,y_2\ge0\)、\(y_1+y_2=y\)。\(y>0\) 时，边际成本为 \(MC_1=2y_1\)、\(MC_2=4y_2\)。联立
\[2y_1=4y_2，\qquad y_1+y_2=y\]
得 \(y_1^*=\frac{2y}{3}\)、\(y_2^*=\frac y3\)。消元目标 \(g(t)=t^2+2(y-t)^2\) 满足 \(g''(t)=6>0\)，候选在 \([0,y]\) 内，故为唯一最小值点。
\[C(y)=\left(\frac{2y}{3}\right)^2+2\left(\frac y3\right)^2=\frac{2y^2}{3}。\]
配置非负、合计 \(y\)；\(y=0\) 时仅全零，上式仍成立。''',
'index-2022-micro-4:scope-1':r'''采用 \(q,q_k\ge0\)、\(\sum_kq_k=q\)，保留原条件 \(q<\frac{a}{\max_k|b_k|}\)，无单厂容量上限。
\[TC_k=aq_k+b_kq_k^2，\quad MC_k=a+2b_kq_k，\quad b_k>0。\]
\(q>0\) 时，若有零产量厂，可从边际成本大于 \(a\) 的正产厂移一点产量给它，降低成本，故最优各厂正产。联立共同边际成本与总量，记 \(H=\sum_{j=1}^K\frac1{b_j}\)：
\[a+2b_kq_k=\lambda，\quad q=\frac{\lambda-a}{2}H，\quad q_k^*=\frac{q}{b_kH}。\]
目标 \(\sum_kTC_k\) 严格凸，可行集为凸集，上述可行解满足固定总量方向的一阶变化为零，故是唯一全局最小。代回得
\[C_{\min}=aq+\frac{q^2}{H}，\qquad\sum_kq_k^*=q。\]
\(q=0\) 时只有全零。原上界保证平均成本为正，不是一般保证边际成本为正的条件。''',
'index-2022-micro-4:scope-2':r'''采用 \(q,q_k\ge0\)、\(\sum_kq_k=q\)，保留 \(q<\frac{a}{\max_k|b_k|}\)，且全部 \(b_k<0\)。
\[C=aq+\sum_kb_kq_k^2。\]
若两厂 \(i,j\) 正产，固定其合计 \(s>0\)，二次成本 \(h(t)=b_it^2+b_j(s-t)^2\) 在 \([0,s]\) 严格凹，因为 \(h''=2(b_i+b_j)<0\)。内部值严格高于两端点连线，故至少一个集中端点成本更低；最优不能有两厂正产。
令 \(b_{\min}=\min_kb_k\)。比较各单厂全产成本 \(aq+b_kq^2\)，得
\[C_{\min}=aq+b_{\min}q^2。\]
\(q>0\) 时全部最优配置为：任选一家 \(b_k=b_{\min}\) 的厂生产全部 \(q\)，其他厂为0。并列最负厂不能混合分产。\(q=0\) 时仅全零。原上界保证 \(AC_k>0\)，不保证 \(MC_k=a+2b_kq_k>0\)。''',
'index-2022-micro-4:scope-3':r'''采用 \(q,q_k\ge0\)、\(\sum_kq_k=q\)，保留 \(q<\frac{a}{\max_k|b_k|}\)，且至少一个 \(b_k>0\)、至少一个 \(b_k<0\)。总成本为 \(C=aq+\sum_kb_kq_k^2\)。
选负系数厂 \(i\)。若 \(b_j\ge0\) 的厂 \(j\) 正产，将 \(0<d\le q_j\) 移给 \(i\)，成本变化
\[b_i(2q_id+d^2)+b_j(-2q_jd+d^2)<0。\]
故最优只可能用负系数厂。任意两负系数厂的固定合计成本严格凹，内部混产严格贵于至少一个集中端点，因此最优只有一家正产。
令 \(b_{\min}=\min_kb_k<0\)，比较单厂成本得 \(C_{\min}=aq+b_{\min}q^2\)。\(q>0\) 时全部最优配置为：任选一家最负系数厂全产 \(q\)，其余为0；并列最负厂不能混合分产。\(q=0\) 时仅全零。原上界仅保证平均成本为正，不保证边际成本为正。''',
'index-2024-micro-1:scope-1':r'''采用 \(x,y,z\ge0\)、\(x+2y+4z\le16\)。\(U=x^2+3y^2+8z^2\) 为凸函数。预算区域顶点为
\[O=(0,0,0)，\ A=(16,0,0)，\ B=(0,8,0)，\ C=(0,0,4)，\]
其效用依次为0、256、192、128。任意可行束均可写成上述顶点的凸组合，其中
\[\lambda_A=\frac{x}{16}，\quad\lambda_B=\frac y8，\quad\lambda_C=\frac z4，\quad\lambda_O=1-\lambda_A-\lambda_B-\lambda_C\ge0。\]
由凸性，
\[U(x,y,z)\le256\lambda_A+192\lambda_B+128\lambda_C\le256。\]
当且仅当 \(\lambda_A=1\) 时，后一等号成立，此时前一等号也成立。因此唯一最优消费为
\[(x^*,y^*,z^*)=(16,0,0)。\]
检验：总支出 \(16+2\times0+4\times0=16\)，\(U=256\)。'''}
GOALS={20:['固定总量，以边际成本安排两相同车间','凸成本查边际与边界，凹成本比较端点','由平均成本还原总成本，联立共同边际成本','负系数及混合分支比较集中生产端点'],5:['从预算图和凸性核两商品最优','用凸组合说明预算顶点覆盖全域','比较四顶点并核全部最优','条件变动先核形状，再查并列混合点']}
TEXT={20:[mc0,mc1,mc2,mc3],5:[cv0,cv1,cv2,cv3]}
KEYS={20:[r'''\(MC_1=2y_1\)、\(MC_2=2y_2\)，共同边际与总量给 \(y_1=y_2=\frac y2\)、\(C=\frac{y^2}{2}\)。\(g''=4>0\) 或导数先负后正核唯一最低，\(y=0\) 全零。平方差只作验算，不要求以它起笔。''',ANS['index-2018-micro-2:scope-1']+'\n\n'+ANS['index-2018-micro-2:scope-2']+'\n\n'+ANS['index-2018-micro-2:scope-3'],ANS['index-2022-micro-4:scope-1'],ANS['index-2022-micro-4:scope-2']+'\n\n'+ANS['index-2022-micro-4:scope-3']],5:[r'''预算三角形三个顶点为 \((0,0)\)、\((10,0)\)、\((0,5)\)，效用0、10、5。\(\max\) 是凸函数，凸组合给全域覆盖；唯有商品1端点达到10。预算图、两数量、全域与唯一性均核；教师示范的三曲线不授独立作图。''',r'''平方项的凸性须有依据；列四顶点，并用非负且和为1的权重表示任意可行束（含原点权重）；凸性给效用不高于四端点值的加权平均。暂不把只列顶点当全域证明。''',ANS['index-2024-micro-1:scope-1'],r'''\(U=x^2+2y^2\) 严格凸，预算三角形顶点为 \((0,0)\)、\((10,0)\)、\((0,5)\)，效用0、100、50；凸组合给唯一最优 \((10,0)\)。若只列端点无凸性覆盖依据则补证；平方上界仍可验算。对照平方同权只有两个端点，线性目标则整条预算线并列。''']}
ROUTES={20:'第12轮主法：固定总量，从TC求MC；凸成本联立共同MC并核零产量边界、以凸性核全局最低；凹成本比较端点，混合系数先排除非负厂再比较负厂端点。平方差、配方和原下界链降为验算。',5:'第12轮主法：核原目标凸性与非负预算区域，列全顶点；用凸组合说明任意可行束被端点值控制；比较原效用、查并列与唯一。原平方上界法保留历史/验算，不作首次主线。'}
for li,pi in [(20,0),(5,13)]:
 lesson=D[F]['lessons'][li];plan=D[P]['plans'][pi]
 rw(F,f'/lessons/{li}/routeChoice',ROUTES[li])
 rw(F,f'/lessons/{li}/firstStroke/whyThisComesFirst','先固定总量及非负范围，判目标曲率后决定边际条件或端点比较。' if li==20 else '先列完整预算区域含原点，再核目标凸性；不能把比较几个点当作未经证明的全域结论。')
 for j,txt in enumerate(TEXT[li]):
  for f,p,fields in [(F,f'/lessons/{li}/segments/{j}',{'goal':GOALS[li][j],'say':txt,'expectedResponse':KEYS[li][j]}),(P,f'/plans/{pi}/teachingRounds/{j}',{'smallGoal':GOALS[li][j],'actualTeachingText':txt,'teacherKey':KEYS[li][j]})]:
   for k,v in fields.items():rw(f,p+'/'+k,v)
 # exact same-string propagation can synchronize other current copies; structural contracts handled explicitly below.
 if li==20:
  rw(F,f'/lessons/{li}/mathBeforeUse',[{'operation':'幂函数求导与一维曲率','usableExplanation':r'\((t^n)\prime=nt^{n-1}\)；消去固定总量后，二阶导正时用边际条件并查区间，二阶导负时比较端点。','handoffAndKey':'对同一总量的成本函数求导，核候选是否可行；原平方恒等式留验算。'}])
  rw(F,f'/lessons/{li}/repairAndReturn',[{'ifObserved':'将共同边际成本用于凹成本或负系数','actualRepair':'先画出消元后凹成本的弦与端点，指出内部驻点不是最低；再回原分支比较集中生产。','returnTo':'S04','retestAction':'在同一原题分别解释正b与负b为何选不同方法。'},{'ifObserved':'把AC直接求导当MC','actualRepair':r'先写 \(TC=qAC=aq+bq^2\)，再导得 \(MC=a+2bq\)。','returnTo':'S03','retestAction':'独立完成一厂AC到TC和MC的转换。'}])
  req='在上面两车间完整条件下，交一份短稿：总量约束、边际成本联立、两厂产量与合并成本；写最低依据并检查零产量。'
  rw(P,f'/plans/{pi}/teachingRounds/0/actualGuidedTask',req)
  rw(F,f'/lessons/{li}/segments/0/handoffOneBatch',req)
 else:
  rw(F,f'/lessons/{li}/mathBeforeUse',[{'operation':'凸函数与凸组合','usableExplanation':r'\(f(\theta A+(1-\theta)B)\le\theta f(A)+(1-\theta)f(B)\)；平方函数用 \(\theta(1-\theta)(a-b)^2\ge0\) 当场核实，含原点的预算顶点覆盖任意可行束。','handoffAndKey':'先交覆盖全域的依据，再比较顶点；唯一最高顶点据权重排除其他解。'}])
  rw(F,f'/lessons/{li}/repairAndReturn',[{'ifObserved':'只列端点没有全域依据','actualRepair':'把任意可行束写成含原点的顶点凸组合，再用已核的凸性作比较。','returnTo':'S02','retestAction':'写清权重非负、和为1、还原原消费束三项。'},{'ifObserved':'多个端点并列便漏报混合最优','actualRepair':'对比严格凸平方目标与线性目标；严格凸真混合不达最大，线性时可能整条边最优。','returnTo':'S04','retestAction':'回原目标逐一核全部并列范围，不把端点存在当仅有端点。'}])
 # Current teacher summary, after exchange only.
 sm=summary('给定总量时把生产放到能使总成本最低的位置；曲率决定分散还是集中。' if li==20 else '预算中的凸目标可从顶点寻找最大；结论须覆盖所有混合消费。','多厂给定总产量、成本或平均成本。' if li==20 else '非负数量、线性预算、凸效用目标。','总量与TC→曲率→MC联立或端点比较→代回并核全部最优。' if li==20 else '预算与顶点→凸性和凸组合→比较原U→并列与数量检验。','有容量、固定开工费或不同约束时重核；凹成本不用共同MC当最低。' if li==20 else '线性目标的并列顶点可能连成整条最优边；非凸目标不能直接套。','AC不是MC，系数并列为负时也不能随意混产。' if li==20 else '只写最大效用而漏三数量，或只算几个点却未证明覆盖全域。')
 rw(P,f'/plans/{pi}/summaryAfterExchange',sm)
for sid,txt in ANS.items():
 rw(A,f'/answers/{sid}/answerMarkdown',txt)
 a=D[A]['answers'][sid]
 if 'R12ReadingGuide' not in a:
  if '2018-micro-2' in sid: terms=[{'term':'成本函数','meaning':'合计生产指定的y时，在两厂所有非负分配中能达到的最少总成本，不是任一分法的成本。'},{'term':'y','meaning':'给定的厂商总产量；要按y的完整取值范围回答，不能把y也当成可随意减少的选择。'}]
  elif '2022-micro-4' in sid:terms=[{'term':'平均成本','meaning':'每件产品的平均花费；乘该厂产量才是该厂总成本，不能直接相加当总成本。'},{'term':'如何生产','meaning':'给出各厂产量分配、适用分支和全部最优配置，并说明最低依据。'}]
  else:terms=[{'term':'最优选择下各商品消费量','meaning':'预算允许范围内使题给U最大的x、y、z三个数量；不是只求一个效用值。'},{'term':'凸效用','meaning':'本题平方目标的混合消费效用不超过端点效用的加权平均；不能照用内点一阶条件求最大。'}]
  new(A,f'/answers/{sid}/R12ReadingGuide',{'asks':a['completeTask'],'termsInThisQuestion':terms,'submitList':[o['required'] for o in a['outputs']],'commonMisreadings':['只列候选而漏全域最低/最高依据。','把平均成本与边际成本混用。' if 'micro-4' in sid else '只交效用值或一句集中购买，漏题问的数量或分段函数。']})
# Exact teacherChecks answer copies and current method orders.
ORD={
'index-2018-micro-2:scope-1':['固定总量，写非负域，消去第二厂产量。','计算边际成本差与正二阶导，核候选2和区间边界。','按总量不超过2或至少2分段，交完整成本函数。','回代分配、零产量与连接点。'],
'index-2018-micro-2:scope-2':['固定总量，写根号总成本及闭区间。','核内部二阶导负，说明凹函数内部不低于较低端点。','比较两厂全产成本，得第一厂全产。','核唯一、非负与零总量。'],
'index-2018-micro-2:scope-3':['写两厂边际成本与总量约束。','联立共同边际成本，得两厂产量比例。','以消元后二阶导正及候选可行证明唯一最低。','代回原成本、总量与零产量。'],
'index-2022-micro-4:scope-1':['AC乘产量还原TC，再求MC。','正总量时排除零产厂，联立共同MC与总量。','解倒数权重分配，并以严格凸性核唯一全局最低。','代回最低成本，保留原上界与零总量。'],
'index-2022-micro-4:scope-2':['固定总量，剥离共同线性项。','两负系数厂固定合计，严格凹性排除内部混产。','比较各单厂全产成本，选全部最负系数厂中的一个。','列并列最负的单厂全产集合，核零总量与AC/MC区别。'],
'index-2022-micro-4:scope-3':['固定总量，将非负系数厂的产量移给负系数厂降低成本。','负系数厂两两比较，严格凹性排除混产。','比较单厂全产成本，选最负系数并列集合。','交全部配置和成本，核零总量与原上界含义。'],
'index-2024-micro-1:scope-1':['保留完整非负预算域，核平方目标凸性。','列含原点的四顶点，用非负权重写任意可行束的凸组合。','比较四个原效用值，并用唯一最高值排除其余混合束。','交三数量，代回预算与原效用。']}
for pi in [0,13]:
 plan=D[P]['plans'][pi]
 for j,part in enumerate(plan.get('uniqueOriginalDelivery',{}).get('originalParts',[])):
  for k,c in enumerate(part.get('teacherChecks',[])):
   sid=c['scopeId']
   if sid in ANS:
    rw(P,f'/plans/{pi}/uniqueOriginalDelivery/originalParts/{j}/teacherChecks/{k}/answerMarkdown',ANS[sid])
    rw(P,f'/plans/{pi}/uniqueOriginalDelivery/originalParts/{j}/teacherChecks/{k}/orderedActions',ORD[sid])
 # L06 actual checks are elsewhere in fullIndependentCheck; walk current-only teacher dicts by scope.
def currentwalk(o,p=()):
 if isinstance(o,dict):
  if any('histor' in str(k).lower() for k in p):return
  sid=o.get('scopeId')
  if sid in ANS and isinstance(o.get('answerMarkdown'),str):yield p+('answerMarkdown',),ANS[sid]
  if sid in ORD and isinstance(o.get('orderedActions'),list):yield p+('orderedActions',),ORD[sid]
  for k,v in o.items():yield from currentwalk(v,p+(k,))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from currentwalk(v,p+(str(i),))
# Main plan checks may be nested outside uniqueOriginalDelivery; prevent duplicate ops.
seen={(o['file'],o['pointer']) for o in ops}
for path,val in currentwalk(D[P]):
 ptr='/'+'/'.join(str(k).replace('~','~0').replace('/','~1') for k in path)
 if (P,ptr) not in seen:rw(P,ptr,val);seen.add((P,ptr))
for f in [I,T]:
 for i,x in enumerate(D[f]['members']):
  sid=x.get('scopeId')
  if sid not in ANS:continue
  fw='framework' if 'framework' in x else 'specificFramework'
  if fw in x:
   rw(f,f'/members/{i}/{fw}/courseMainLine',' → '.join(ORD[sid]))
   rw(f,f'/members/{i}/{fw}/writtenAnswerOrder',ORD[sid])
  if 'methodFamilyAudit' in x:
   li=5 if '2024-micro-1' in sid else 20
   for key in ['currentTaskMainLine','currentMethodDecision']:rw(f,f'/members/{i}/methodFamilyAudit/{key}',ROUTES[li])
for i,x in enumerate(D[M]['rows']):
 if x.get('methodId') not in ['ROUTE:W-M04-L01','ROUTE:W-M01-L06']:continue
 li=5 if 'W-M01-L06' in x['methodId'] else 20
 rw(M,f'/rows/{i}/steps',ROUTES[li]);rw(M,f'/rows/{i}/selectionEvidence','第12轮依据选法三门槛和五优先序：主法按曲率选择稳定的边际条件或端点比较；原平方/配方链保留历史供验算。')
# Align guided batch criterion/requirement with new main method; output keys and identity untouched.
for i,t in enumerate(D[R]['learningTasks']):
 tid=t.get('taskId'); key=None
 if tid=='GUIDED:R5-W-M04-L01-TEACH-01': key=(20,0)
 if tid=='GUIDED:R5-W-M01-L06-TEACH-01': key=(5,0)
 if tid=='GUIDED:R5-W-M01-L06-TEACH-04': key=(5,3)
 if key:
  rw(R,f'/learningTasks/{i}/outputs/0/teacherCriterion',KEYS[key[0]][key[1]])
  if key==(20,0):rw(R,f'/learningTasks/{i}/outputs/0/required',req)
# parent handles registry copy synchronization with rebind.
assert len({(o['file'],o['pointer']) for o in ops})==len(ops),'duplicate ops'
patch={'lesson':['W-M04-L01','W-M01-L06'],'note':'第12轮两课主法与当前讲解、规范答卷、核稿、方法元数据和读题要点；原题与ID分钟输出键不动。','ops':ops}
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'ops':len(ops),'files':sorted(set(o['file'] for o in ops))},ensure_ascii=False))
# Synchronize current pedagogical guards and return lines; keep historical sources and source IDs intact.
REPLACE={
'平方和配方':'边际成本与一维凸性',
'两同系数凸成本：y1²+y2²=(y1+y2)²/2+(y1−y2)²/2，给上界/下界与等号。':r'由 \((t^2)\prime=2t\) 求两厂边际成本；联立总量，消元后二阶导正核全局最低；原平方差只作验算。',
'完整发wu3.13，两车间成本都是各自产量平方。总产量y给定，选择y1和y2分多少。先用y1+y2=y消掉总量，再将平方和写成总量项加差额平方，所以相差越少越省。':'完整给两车间成本与总量；从多生产一点增加多少成本解释MC，联立共同MC与总量，二阶导正并核边界。均分仅是相同凸成本的结果。',
'保持总y，先写平方差项非负，取等要求两量同，不先报答案。':'保持总量，把一点产量从边际成本高的厂移向低的厂；写导数的正负区间，再回原总量。',
'回各原问释放范围，凸成本可由一维配方或MC相等给内部候选；但当一厂线性，候选可能超过当前总量，须截断；两凹成本时集中端点比较。先说当前目标要最少，别把驻点当通行证。':'按原问实际释放范围讲：凸成本以MC相等求候选，核区间与零产量；凹成本核弦和端点。候选不在区间须截断；不能将凹成本驻点当最低。',
'给同负平方比较全产与各半，再回固定量目标最少。':'固定总量画出凹成本曲线与端点弦；中间分散成本更高，再回原题比较端点。',
'逐步看两不等式等号，负b要求平方和最大，只一厂正。':'固定两负系数厂的合计，二阶导为负，分散内点高于端点弦；最优只能一厂正产，再比较最负系数。',
'U(x,y,z)≤预算总量的平方≤给定收入平方':'预算可行束=含原点的顶点凸组合；凸性把原U控制在顶点值加权平均之下',
'约束/效用系数变→重新核上界及等号':'约束或效用变→重核凸性与全部顶点→比较原效用→核并列混合点',
'回本课原问先压所有可行束':'用凸组合说明预算顶点覆盖全域',
'条件变动先查原上界还在不在':'条件变动先核形状，再查并列混合点',
'按首教书题完整给定条件，先画同效用轮廓和预算可行部分，比较两种取值。解释max只取较大的一个，不能把max和平方和的性质混用。':'按书题完整条件读图；解释max及凸性，用预算三角形顶点覆盖全域，再比较原效用和唯一性。教师图示不授独立作图。',
'原题一旦按门禁释放，就按S-CALC当前预算和效用写式。将效用各平方项与总预算平方比较；正价格、非负数量让交叉项都非负，这一步覆盖角点、边、内部和没花完钱的束。':'原题释放后写完整预算与非负域；用平方函数凸性和含原点的四顶点凸组合覆盖内部、边界及未花完钱的束，再比较各原效用值。',
'保留任意a/b/c，展开总量平方，逐个圈非负交叉项。':'保留任意可行x、y、z，写出四个顶点权重；逐一核非负、和为1以及还原原束。',
'刚才上界并不自动能达到。逐个查第一步系数、交叉项和预算不等式的等号要求，把它们合在一起，再找到唯一三数量；不能只在一个端点代个最大数。':'比较四顶点的原效用值；若给低值顶点正权重，凸组合上界严格低于最高值，故唯一最高顶点是全部解。交齐三个数量并回代。',
'现在撤掉“角点”提示。若价格或某系数变了，先重新核各平方项能否由原预算平方控制；不要沿用旧系数的最优点，更不要把min也照旧处理。':'条件变化后重核目标凸性与可行域顶点；有并列时检查严格凸性或线性，列全部混合最优范围，不沿用旧点或对min照套。',
'逐系数重核原上界那行，第一条失效处就停。':'逐条件重核凸性、可行域和顶点；任一条件失效先停用旧结论，回当前目标。',
'非负平方展开':'凸性与预算顶点的凸组合',
'(a+b+c)²=a²+b²+c²+2ab+2ac+2bc；a,b,c≥0使交叉项非负，用来压住所有候选。':r'平方函数满足 \(\theta a^2+(1-\theta)b^2-[\theta a+(1-\theta)b]^2=\theta(1-\theta)(a-b)^2\ge0\)；任意预算束写成含原点的顶点凸组合，利用凸性比较原效用。',
'先说明丢掉哪几项，何时同时0；核S-CALC/C-BASE。':'先给凸性含义与本题成立依据，再核顶点凸组合；平方上界仅作已保留原稿的验算。',
}
def walkstrings(o,path=()):
 if any('histor' in str(k).lower() for k in path):return
 if isinstance(o,dict):
  for k,v in o.items():yield from walkstrings(v,path+(k,))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from walkstrings(v,path+(str(i),))
 elif isinstance(o,str):yield path,o
# An op replacing a parent already contains its complete new value; do not also rewrite descendants.
for li in [20,5]:
 for path,s in walkstrings(D[F]['lessons'][li],('lessons',str(li))):
  ptr='/'+'/'.join(str(k).replace('~','~0').replace('/','~1') for k in path)
  if any(o['file']==F and (ptr==o['pointer'] or ptr.startswith(o['pointer']+'/')) for o in ops):continue
  ns=s
  for old,nv in REPLACE.items():ns=ns.replace(old,nv)
  if ns!=s:rw(F,ptr,ns)
# For guided task metadata, use same revised required wording rather than old square-proof requirement.
for path,s in walkstrings(D[F]['lessons'][20],('lessons','20')):
 ptr='/'+'/'.join(str(k) for k in path)
 if any(o['file']==F and (ptr==o['pointer'] or ptr.startswith(o['pointer']+'/')) for o in ops):continue
 ns=s.replace('在上面两车间的完整条件下，交一份短稿：约束、平方恒等式、两厂产量和合并成本；标明等号为何可行，并检查 $y=0$。',req)
 if ns!=s:rw(F,ptr,ns)
# Repack after metadata follow-up.
patch['ops']=ops
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'finalOps':len(ops)},ensure_ascii=False))
FRAC={r'\frac12':r'\frac{1}{2}',r'\frac32':r'\frac{3}{2}',r'\frac1{b_j}':r'\frac{1}{b_j}',r'\frac qH':r'\frac{q}{H}',r'\frac t2':r'\frac{t}{2}',r'\frac y2':r'\frac{y}{2}',r'\frac y3':r'\frac{y}{3}',r'\frac y8':r'\frac{y}{8}',r'\frac z4':r'\frac{z}{4}',r'\frac a{\max|b_k|}':r'\frac{a}{\max|b_k|}'}
def normalized(o):
 if isinstance(o,str):
  for k,v in FRAC.items():o=o.replace(k,v)
  return o
 if isinstance(o,list):return [normalized(x) for x in o]
 if isinstance(o,dict):return {k:normalized(v) for k,v in o.items()}
 return o
for o in ops:o['value']=normalized(o['value'])
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
for o in ops:
 def fix(o):
  if isinstance(o,str):return o.replace(r'\frac1{b_k}',r'\frac{1}{b_k}')
  if isinstance(o,list):return [fix(x) for x in o]
  if isinstance(o,dict):return {k:fix(v) for k,v in o.items()}
  return o
 o['value']=fix(o['value'])
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
