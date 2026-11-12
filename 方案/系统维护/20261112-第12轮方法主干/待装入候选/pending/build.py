import json
from pathlib import Path

ROOT=Path('/workspace/831')
OUT=Path(__file__).parent
MIC='资料/教学备课/微观课程实施候选.json'
GOAL='资料/教学备课/R5完整复验/既有主课与补桥逐段投影.json'
PLAN='资料/教学备课/R5完整复验/非保护完整基线.json'
ANS='资料/教学备课/规范答卷逐问审定R3.json'
IDX='资料/教学备课/教师全量训练任务索引.json'
TYP='资料/教学备课/任务类型与条件选法R5.json'
MAP='资料/教学备课/必要方法覆盖映射.json'
def load(f):return json.loads((ROOT/f).read_text(encoding='utf-8-sig'))
ops=[]
def rw(f,p,v):ops.append({'op':'rewrite','file':f,'pointer':p,'value':v})
def new(f,p,v):ops.append({'op':'set-new','file':f,'pointer':p,'value':v})

# 固定配方：只改变取得最优量的主法，配齐降维和原效用刻度继续保留。
L05=[r'''### 把配方压成一套
这一段把“买三种商品”改写成“买一种商品和若干套配方”，套数和钱分开写。接着前面的预算与效用。

本段沿用自编题：\(U=\sqrt{x\min\{y,z\}}\)，\(0\le x\le1\)、\(y,z\ge0\)，三种商品单价依次为1、1、3元，预算8元。求有效配套量的含义及其最低费用，写出压缩后的可行约束。

要交清单：①套数及套价；②压缩预算及不浪费配方的依据。这不是解题顺序。

两种投入共同决定配齐多少套
↓
多买无法配齐的一边不增加效用
↓
用每套最低费用核算能负担的套数

#### 第1步　认清有效套数
\(t=\min\{y,z\}\) 表示能配出的套数。一套同时需要1单位\(y\)和1单位\(z\)；只多买一边，另一边仍卡住套数。

#### 第2步　按一套的实物组成算钱
因为\(y\ge t,z\ge t\)，任何实现\(t\)套的购买都满足
\[
y+3z\ge t+3t=4t。
\]
买\(y=z=t\)能实现该最低费用，套价是4元，不是\(t\)元。于是原问题可用
\[
x+4t\le8,\qquad 0\le x\le1,\qquad t\ge0,\qquad U=\sqrt{xt}
\]
研究最优值；求出候选后仍要还原\(y,z\)。经济上，这是把无效多买删去，没有添加原题限制。''',
r'''### 用可行区间定位候选
这一段确认可买范围，再把套数交给单一选择量\(x\)表示。沿用上一段的套价4和预算8。

本段条件：\(U=\sqrt{xt}\)、\(x+4t\le8\)、\(0\le x\le1\)、\(t\ge0\)。写出给定\(x\)能买的最大套数，并检查没有上限时的旧候选是否可行。

要交清单：①套数与效用的比较式；②旧候选的合法性判断。

先看数量上限允许买到哪里
↓
固定一种数量后看还能配多少套
↓
把候选留在真实可行区间内比较

#### 第1步　把余款换成套数
买\(x\)花\(x\)元，剩余钱至多买
\[
t\le\frac{8-x}{4}。
\]
由于\(x\ge0\)，乘以\(x\)不改变不等号方向，故
\[
U^2=xt\le\frac{x(8-x)}4=:f(x)。
\]
\(f(x)\)是给定\(x\)时可达到的效用平方，不是收入；买足相应套数就达到它。比较\(U^2\)和比较非负的\(U\)有相同排序。

#### 第2步　按本题区间筛候选
没有上限时的\(x=4\)不满足\(x\le1\)，不能拿来作当前答案。接下来只在\([0,1]\)上找\(f\)最大的位置。''',
r'''### 用导数判断上限内的最佳消费
这一段求唯一最好买法，并把效用平方还原成题目所问的效用。沿用\(f(x)=\frac{x(8-x)}4\)、\(0\le x\le1\)。

本段仍用\(U=\sqrt{x\min\{y,z\}}\)、单价1、1、3、预算8及\(x\le1\)。求全部最优束和最大原效用，给出全域理由与预算核验。

要交清单：①最优\(x,y,z\)及原\(U\)；②全域依据和可行性。

看区间内多买一点带来什么变化
↓
用变化方向确定最佳位置
↓
把套数拆回原商品并核预算

#### 第1步　求变化方向
用幂函数求导公式\(\frac{d}{dx}x^n=nx^{n-1}\)，得到
\[
f'(x)=\frac{8-2x}{4}>0\qquad(0\le x\le1)。
\]
所以\(f\)在整个允许区间严格增加，唯一最大位置为\(x=1\)。经济上，即使多买一点\(x\)要少配几套，在本区间内它仍提高效用；数量上限先挡住了继续增加。

#### 第2步　还原数量并核最高效用
在\(x=1\)下，效用随\(t\)严格增加，因此买足\(t=\frac{8-1}{4}=\frac74\)套；正价格下若多买无法配齐的一边就超出剩余预算，所以\(y=z=t\)。
\[
(x^*,y^*,z^*)=\left(1,\frac74,\frac74\right),\qquad
U^*=\sqrt{\frac74}=\frac{\sqrt7}{2}。
\]
预算为\(1+\frac74+3\times\frac74=8\)，原条件全满足。任意束先受\(U^2\le f(x)\)限制，而\(f(x)\le f(1)\)，候选把两层都达到，故是唯一全域最优。旧恒等式\(7-(8x-x^2)=(1-x)(7-x)\ge0\)只作验算。''',
r'''### 无上限时按每元边际效用分钱
这一段把固定配方后的两用途问题接回已学的边际主干，并说明数量上限何时要另查。换到一个明确自编的一般题，不搬前题的8元与上限。

已知\(m,k,p,\alpha,\beta>0\)，选择\(t,z\ge0\)，满足\(kt+pz\le m\)，效用\(U=t^\alpha z^\beta\)。求最优两数量和最大原效用，说明若加数量上限应核什么。

要交清单：①最优数量和原效用；②全域理由及加上限后的适用边界。

先核剩余的钱怎样增加效用
↓
把钱分到每元边际效用不再有差别
↓
联立预算并回到原数量与原效用

#### 第1步　先核最优点的位置
正收入与正价格使预算集闭且有界，连续效用有最大值；可以买到两种数量均正的束，其效用为正，而任一数量为0时效用为0。因此最优点两数量都正。增加任一数量都增加效用，故最优时\(kt+pz=m\)。

#### 第2步　写每元边际效用相等
在正数量处，把另一数量当常数，用\(\frac{d}{dx}x^r=rx^{r-1}\)求偏导：
\[
MU_t=\frac{\alpha U}{t},\qquad MU_z=\frac{\beta U}{z}。
\]
若每元回报不同，可以把少量支出移到回报高的一边提高效用，故内点最优必满足
\[
\frac{MU_t}{k}=\frac{MU_z}{p},\qquad
\frac{kt}{\alpha}=\frac{pz}{\beta}。
\]
与预算联立，记\(S=\alpha+\beta\)，得
\[
t^*=\frac{\alpha m}{Sk},\qquad z^*=\frac{\beta m}{Sp}。
\]
经济上，钱按指数在总指数中的占比分给两用途，支出还需除价格才是数量。

#### 第3步　说明是最大并回原效用
最大值已存在且必在正数量、用尽预算处；必要条件只有上述一个可行解，所以它就是唯一最大值。代回原\(U\)：
\[
V=\left(\frac{\alpha m}{Sk}\right)^\alpha
\left(\frac{\beta m}{Sp}\right)^\beta。
\]
不能无依据假设\(\alpha+\beta=1\)。加上数量上限时，先核这个候选是否合法；非法就回实际区间，用一维导数与端点比较。旧加权均值不等式只作验算，不再作为首笔选法。''']

L05KEY=[r'''令\(t=\min\{y,z\}\)。由于\(y,z\ge t\)，有\(y+3z\ge4t\)，且\(y=z=t\)实现最低费用。故套价为4，压缩预算为\(x+4t\le8\)、\(0\le x\le1\)、\(t\ge0\)。单边多买不改变\(\min\{y,z\}\)，正价下会占用预算而不增效用。

经济含义：只为配得齐的套数付最低费用。
认出它：效用中有取小值的固定配方。
骨架：认套数→算套价→写压缩预算。
边界：配比不是一比一时，按真实组成重算套价。
易错：套数不是钱，套数乘套价才是支出。''',
r'''由预算得\(t\le\frac{8-x}{4}\)。因\(x\ge0\)，
\[
U^2=xt\le\frac{x(8-x)}4,\qquad 0\le x\le1。
\]
无上限问题的候选\(x=4\)违反本题\(x\le1\)，不可采用。

经济含义：数量上限改变了能选择的买法。
认出它：原题在预算之外另加购买上限。
骨架：余款换数量→保留真实区间→筛旧候选。
边界：无上限公式只有候选合法时才可继续核用。
易错：预算够不代表数量上限也允许。''',
r'''令\(t=\min\{y,z\}\)，则\(x+4t\le8\)。因此
\[
U^2=xt\le f(x)=\frac{x(8-x)}4,\qquad
f'(x)=\frac{8-2x}4>0\quad(0\le x\le1)。
\]
\(f\)严格增加，最大位置唯一为\(x=1\)。达到\(f(1)\)还须\(t=\frac74\)；正价格及预算要求\(y=z=t\)。故
\[
(x^*,y^*,z^*)=\left(1,\frac74,\frac74\right),\qquad U^*=\frac{\sqrt7}{2}。
\]
支出\(1+\frac74+3\times\frac74=8\)，候选达到全域最大值。

经济含义：本域内增加\(x\)始终有利，最优被上限挡住。
认出它：降维后的一维函数有明确可行区间。
骨架：求导判方向→核端点→还原原数量。
边界：导数变号时须查内部候选与端点。
易错：\(\frac74\)是最大效用平方，原效用要开平方。''',
r'''对\(m,k,p,\alpha,\beta>0\)，最大值存在，零数量边界的效用为0而正数量可行束效用为正，最优必为正数量并满足\(kt+pz=m\)。内点必要条件为
\[
\frac{\alpha U}{kt}=\frac{\beta U}{pz},\qquad
kt+pz=m。
\]
记\(S=\alpha+\beta\)，唯一解为
\[
t^*=\frac{\alpha m}{Sk},\qquad z^*=\frac{\beta m}{Sp},\qquad
V=\left(\frac{\alpha m}{Sk}\right)^\alpha\left(\frac{\beta m}{Sp}\right)^\beta。
\]
此解正且用尽预算；最大值必须满足必要条件而该解唯一，故为唯一全域最优。新增上限时须先核候选合法性，不合法则回实际区间重新优化。

经济含义：两用途每元边际回报相等时不再能靠挪钱提高效用。
认出它：正指数乘积效用、正价、无额外上限。
骨架：核边界→每元边际条件→联预算→代回原效用。
边界：一般指数和不一定为1；上限可能排除内点候选。
易错：支出份额除以相应价格才是数量。''']

mic=load(MIC)
for j,(txt,key) in enumerate(zip(L05,L05KEY)):
 rw(MIC,f'/lessons/4/segments/{j}/say',txt)
 rw(MIC,f'/lessons/4/segments/{j}/expectedResponse',key)
 rw(GOAL,f'/goals/{84+j}/teacherText',txt)
 rw(GOAL,f'/goals/{84+j}/teacherAnswer',key)
rw(MIC,'/lessons/4/mathBeforeUse',[
 {'operation':'配套成本与一维求导','usableExplanation':r'\(t=\min\{y,z\}\)的最低费用为\(4t\)；\(f(x)=\frac{x(8-x)}4\)，\(f\prime(x)=\frac{8-2x}4>0\)在\([0,1]\)上成立，因此最大位置为上限。','handoffAndKey':'保留全域、唯一性、原效用与预算核验；原平方恒等式只作验算。'},
 {'operation':'无上限配套的每元边际效用条件','usableExplanation':r'\(MU_t=\frac{\alpha U}{t}\)、\(MU_z=\frac{\beta U}{z}\)；由每元相等与预算得\(kt=\frac{\alpha m}{\alpha+\beta}\)、\(pz=\frac{\beta m}{\alpha+\beta}\)。','handoffAndKey':'先核两种正数量与预算用尽，再说明必要条件唯一且全局最大存在；不能凭一阶条件直接盖最优。'}])
rw(MIC,'/lessons/4/segments/1/keyRelation',r'\(U^2\le f(x)=\frac{x(8-x)}4\)，只在\(0\le x\le1\)比较。')
rw(MIC,'/lessons/4/segments/2/keyRelation',r'\(f\prime(x)>0\)给\(x^*=1\)，\(y^*=z^*=\frac74\)，\(U^*=\frac{\sqrt7}{2}\)。')
rw(MIC,'/lessons/4/segments/3/keyRelation',r'无上限时\(\frac{MU_t}{k}=\frac{MU_z}{p}\)，联立预算；新增上限先核候选合法。')

# 菜单：保留必要的约束上界证明，主计算改成严格凹的虚拟利润求导。
MENU2=r'''### 用收费限制求最优数量
这一段从两种消费者的实际选择约束推导可收多少钱，再用边际条件定位数量。沿用高反需求\(12-q\)、低反需求\(9-q\)、边际成本3及外部效用0。

题目条件：每类各一人、类型不能辨认；每人至多选一包\((q,T)\)或不买，\(q\ge0\)，净效用为\(\theta q-\frac{q^2}{2}-T\)。求所有可行菜单共同受到的利润限制及其最优数量候选。

要交清单：①从参与、自选比较推导收费限制；②求量并说明还要核哪些可行条件。

低类型可以不买
↓
高类型还可以冒充低类型
↓
两种选择共同限制收费
↓
在该限制下求数量并回核菜单可行性

#### 第1步　从实际选择写收费限制
付费前的价值为\(V_L(q)=9q-\frac{q^2}{2}\)、\(V_H(q)=12q-\frac{q^2}{2}\)。低类型愿意买，要求
\[
T_L\le V_L(q_L)。
\]
高类型不改选低包，要求
\[
T_H\le V_H(q_H)-V_H(q_L)+T_L。
\]
这是原约束对任意可行菜单给出的必要限制；还没有假定哪条一定取等。

#### 第2步　把限制代入利润
由于两种收费都受限制，
\[
\begin{aligned}
\Pi&=T_H+T_L-3(q_H+q_L)\\
&\le V_H(q_H)-V_H(q_L)+2V_L(q_L)-3(q_H+q_L)\\
&=9q_H-\frac{q_H^2}{2}+3q_L-\frac{q_L^2}{2}=:F(q_H,q_L)。
\end{aligned}
\]
低包还影响高类型冒充时能保留的收益，所以不能把两类型当成可直接识别后分别榨尽价值。

#### 第3步　用边际条件求数量
幂函数求导为\(\frac{d}{dq}q^n=nq^{n-1}\)，所以
\[
\frac{\partial F}{\partial q_H}=9-q_H,\qquad
\frac{\partial F}{\partial q_L}=3-q_L。
\]
令两边际为0，得\(q_H=9,q_L=3\)。每个一维部分的二阶导数都为\(-1<0\)，故在非负数量域内各有唯一最大点，\(F\le F(9,3)=45\)。这给出利润上限；经济上，高类型多买的价值与成本权衡、低类型的价值与信息租代价权衡都已算进来。

下一段必须构造收费并核四条约束，达到45才是原问题最优。配方式\(F=45-\frac{(q_H-9)^2}{2}-\frac{(q_L-3)^2}{2}\)只作验算。'''
MENU2KEY=r'''由低参与约束和高类型自选约束，
\[
T_L\le V_L(q_L),\qquad
T_H\le V_H(q_H)-V_H(q_L)+T_L。
\]
故任意可行菜单满足
\[
\Pi\le F=9q_H-\frac{q_H^2}{2}+3q_L-\frac{q_L^2}{2}。
\]
\(\frac{\partial F}{\partial q_H}=9-q_H\)、\(\frac{\partial F}{\partial q_L}=3-q_L\)，各一维二阶导数均为\(-1\)，所以唯一最大位置是\((q_H,q_L)=(9,3)\)，\(F\le45\)。还须构造总付费并验证两参与、两自选约束及其可达性。

经济含义：高类型可能冒充，使低包数量也带来信息租成本。
认出它：类型不可观察，消费者自己从菜单选包。
骨架：列选择比较→代收费界→严格凹求量→回核约束。
边界：求到收费界的最大点不等于已证明菜单可实施。
易错：不能先猜绑定约束，再把猜测当全局证明。'''
MENU4=r'''### 用原参数重新设计菜单
这一段把同一条约束主线用到2020原问，价格、类型差和成本都重新核，不搬自编题数字。

原问条件保持：高反需求\(p=10-q\)、低反需求\(p=8-q\)，市场每类各一人，垄断者不能分辨类型，\(c(q)=4q\)，求销售计划\((T_1,q_1),(T_2,q_2)\)。采用外部选择效用0、每人至多选一包、非负数量；记计划1给低类型，2给高类型，\(T_i\)为整包总付费。

要交清单：两包数量与总付费、参与和自选可行性、利润最大依据。这是教师核答清单，独立作答前只发原净题。

从原反需求算各类总价值
↓
参与和冒充机会限制收费
↓
边际条件给候选数量
↓
构造付费并核全部选择与利润

#### 第1步　按原类型列总价值和约束
反需求曲线下的面积是付费前总价值，
\[
V_L(q)=\int_0^q(8-s)\,ds=8q-\frac{q^2}{2},\qquad
V_H(q)=10q-\frac{q^2}{2}。
\]
两参与约束为\(V_i(q_i)-T_i\ge0\)。两自选约束为各类型选指定包的净效用不低于选另一包。相加两自选约束得\(2(q_H-q_L)\ge0\)，故\(q_H\ge q_L\)。

#### 第2步　从收费界求数量
低参与与高自选给\(T_L\le V_L(q_L)\)、\(T_H\le V_H(q_H)-V_H(q_L)+T_L\)。所以
\[
\Pi\le F=6q_H-\frac{q_H^2}{2}+2q_L-\frac{q_L^2}{2}。
\]
求导得\(\frac{\partial F}{\partial q_H}=6-q_H\)、\(\frac{\partial F}{\partial q_L}=2-q_L\)，各一维二阶导数均为\(-1\)，唯一最大位置为\(q_H=6,q_L=2\)，\(F\le20\)。经济上，原成本4和类型差2决定了本题数量，不能沿用变式的9与3。

#### 第3步　构造付费并核实施
令低类型刚愿参加，\(T_L=V_L(2)=14\)。高类型模仿低包可得\(2q_L=4\)，所以取\(T_H=V_H(6)-4=38\)。四个净效用为
\[
\begin{array}{c|cc}
&\text{低包}&\text{高包}\\
\text{低类型}&0&-8\\
\text{高类型}&4&4
\end{array}
\]
参与和自选均成立，总收费52减成本\(4\times8=32\)，利润20达到共同上限。只服务高类型的利润至多\(\frac{(10-4)^2}{2}=18<20\)，排除低类型不更好。

按原题顺序交\((T_1,q_1)=(14,2)\)、\((T_2,q_2)=(38,6)\)。这里采用弱参与、弱自选，并在无差异时选指定包。高类型不是严格更喜欢高包；要求严格实施时须微调收费，只能逼近原利润上限。'''
for f,p,v in [(MIC,'/lessons/35/segments/1/say',MENU2),(PLAN,'/plans/6/teachingRounds/1/actualTeachingText',MENU2),(MIC,'/lessons/35/segments/1/expectedResponse',MENU2KEY),(PLAN,'/plans/6/teachingRounds/1/teacherKey',MENU2KEY),(MIC,'/lessons/35/segments/3/say',MENU4),(PLAN,'/plans/6/teachingRounds/3/actualTeachingText',MENU4),(PLAN,'/plans/6/uniqueOriginalDelivery/teacherSections/0/text',MENU4)]:rw(f,p,v)
rw(MIC,'/lessons/35/mathBeforeUse',[
 {'operation':'总价值与净效用','usableExplanation':r'反需求\(\theta-q\)积分为\(V(q)=\theta q-\frac{q^2}{2}\)，净效用为\(V(q)-T\)；\(T\)是总付费。','handoffAndKey':'用真实类型评价自己和另一个包，两参与比0，两自选比另包。'},
 {'operation':'收费界与严格凹函数求导','usableExplanation':r'先由低参与和高自选给任意可行菜单的收费上界，代入利润后对两个数量分别求导；二阶导数为负给界的最大点，随后另核收费可达和其他约束。','handoffAndKey':'不能只猜低参与、高自选取等；配方只作验算，达到收费界须另证。'}])
for j in [1]:
 rw(MIC,f'/lessons/35/segments/{j}/handoffOneBatch','沿完整自编题，①从低参与和高自选写收费上界并代入利润；②用一阶条件、二阶条件求数量候选及利润界，说明还需核什么。不以配方作为主法。')
 rw(PLAN,f'/plans/6/teachingRounds/{j}/actualGuidedTask','沿完整自编题，①从低参与和高自选写收费上界并代入利润；②用一阶条件、二阶条件求数量候选及利润界，说明还需核什么。不以配方作为主法。')

routes={
'W-M01-L05':('配套降维→核正域与预算→内点用每元边际效用，受上限时用一维导数和端点→代原U；原AMGM与平方恒等式只作验算。','先证明固定配方不浪费，再按已接通的边际主干求量；不使用凑比较金额或特殊平方差作第一笔，保留原效用刻度、上限和曝光边界。'),
'W-M03-L04':('先列两状态财富及财政/公平预算→核平均资源固定→用严格凹平滑及等财富可达性给全域最优→比较静态和概率端点。','复审保留：固定平均资源下的严格凹平滑是风险厌恶的经济主干，不是题数巧合；2024原题未给可微，强改一阶条件会新增条件；公平/非公平、合同约束和零概率状态仍逐项核。'),
'W-M07-L02':('列两参与、两自选与非负数量→从低参与和高自选导出任意可行菜单的收费界→代利润作严格凹求导→构造总付费→核四约束与排除边界；配方仅验算。','复审保留约束收费界作为全局可行性证明，数量主计算改求导；不能先猜绑定。两类原参数重算，弱自选可达与严格实施仅逼近分清。')}
for i,l in enumerate(mic['lessons']):
 if l['lessonId'] in routes:rw(MIC,f'/lessons/{i}/routeChoice',routes[l['lessonId']][1])
mp=load(MAP)
for i,r in enumerate(mp['rows']):
 for lesson in routes:
  if r.get('courseIds')==[lesson]:
   rw(MAP,f'/rows/{i}/steps',routes[lesson][0]);rw(MAP,f'/rows/{i}/selectionEvidence',routes[lesson][1])
ix=load(IDX)
for i,r in enumerate(ix['members']):
 if r.get('courseId') in routes:
  a,b=routes[r['courseId']];rw(IDX,f'/members/{i}/methodFamilyAudit/currentTaskMainLine',a);rw(IDX,f'/members/{i}/methodFamilyAudit/currentMethodDecision',b)

# 原问答卷：只改核答，不改原问净题、顺序、输出键。
answers={
'index-2023-micro-1:scope-1':r'''采用\(0<\alpha<1\)、\(P_x,P_y,P_z>0\)、\(m\ge0\)及连续非负消费。令\(t=\min\{y,z\}\)，给定\(t\)时有
\[
P_yy+P_zz\ge(P_y+P_z)t,
\]
且\(y=z=t\)实现最低费用，故原问题等价于
\[
\max_{x,t\ge0}x^\alpha t^{1-\alpha},\qquad
P_xx+(P_y+P_z)t\le m。
\]
\(m>0\)时预算集闭且有界，连续目标有最大值。零数量边界效用为0，而正数量束可行且效用为正，故最优为正数量；效用对两数量递增，最优预算用尽。记\(P_t=P_y+P_z\)，内点必要条件为
\[
\frac{MU_x}{P_x}=\frac{MU_t}{P_t},\qquad
MU_x=\frac{\alpha U}{x},\qquad MU_t=\frac{(1-\alpha)U}{t}。
\]
于是
\[
\frac{P_xx}{\alpha}=\frac{P_tt}{1-\alpha},\qquad
P_xx+P_tt=m,
\]
唯一解为
\[
x^*=\frac{\alpha m}{P_x},\qquad
y^*=z^*=t^*=\frac{(1-\alpha)m}{P_y+P_z}。
\]
最大值必满足上述必要条件，且唯一候选正、可行，故其为全域最优。代回题给效用：
\[
V(P_x,P_y,P_z,m)
=\left(\frac{\alpha m}{P_x}\right)^\alpha
\left(\frac{(1-\alpha)m}{P_y+P_z}\right)^{1-\alpha}
=\frac{\alpha^\alpha(1-\alpha)^{1-\alpha}m}
{P_x^\alpha(P_y+P_z)^{1-\alpha}}。
\]
回验\(P_xx^*+P_yy^*+P_zz^*=\alpha m+(1-\alpha)m=m\)，配方相等。\(m=0\)时只有全零消费，\(V=0\)。

得分要点（非官方）：最低配套费用、正域与预算用尽、每元边际条件、代回原效用刻度及零收入边界。''',
'index-2020-micro-5:scope-1':r'''令计划1给低类型，计划2给高类型，\(q_i\ge0\)、\(T_i\)为总付费，外部效用为0。由反需求积分，
\[
V_L(q)=8q-\frac{q^2}{2},\qquad V_H(q)=10q-\frac{q^2}{2}。
\]
可行菜单满足
\[
\begin{aligned}
V_L(q_L)-T_L&\ge0,\\
V_H(q_H)-T_H&\ge0,\\
V_L(q_L)-T_L&\ge V_L(q_H)-T_H,\\
V_H(q_H)-T_H&\ge V_H(q_L)-T_L。
\end{aligned}
\]
两自选约束相加得\(2(q_H-q_L)\ge0\)，即\(q_H\ge q_L\)。低参与、高自选约束给
\[
T_L\le V_L(q_L),\qquad
T_H\le V_H(q_H)-V_H(q_L)+T_L。
\]
故任意可行菜单的利润满足
\[
\begin{aligned}
\Pi&=T_H+T_L-4(q_H+q_L)\\
&\le V_H(q_H)-V_H(q_L)+2V_L(q_L)-4(q_H+q_L)\\
&=6q_H-\frac{q_H^2}{2}+2q_L-\frac{q_L^2}{2}=:F。
\end{aligned}
\]
\(F\)的两个一维部分均严格凹，
\[
\frac{\partial F}{\partial q_H}=6-q_H=0,\qquad
\frac{\partial F}{\partial q_L}=2-q_L=0
\]
给唯一最大位置\(q_H=6,q_L=2\)，各自二阶导数为\(-1<0\)，故\(\Pi\le F(6,2)=20\)。

取\(T_L=V_L(2)=14\)、\(T_H=V_H(6)-[V_H(2)-T_L]=38\)。低类型选低、高包的净效用分别为0、\(-8\)；高类型选低、高包均为4。两参与及两自选约束均成立。总收费52、成本\(4(2+6)=32\)，利润20，达到所有可行菜单的共同上限。仅服务高类型的利润至多\(\frac{(10-4)^2}{2}=18<20\)。因此
\[
(T_1,q_1)=(14,2),\qquad(T_2,q_2)=(38,6)。
\]
此结论采用弱参与、弱自选及无差异时选指定包。若要求高类型严格选高包，可微降\(T_H\)；若还要求低类型严格参与，先微降\(T_L\)再让\(T_H\)降得更多。严格实施下利润20只能逼近，不应声称仍达到。

得分要点（非官方）：四约束、任意可行收费界、严格凹求量、总付费与四格效用、利润达到及实施口径。''',
'index-2021-micro-4:scope-1':r'''采用\(0<\theta<1\)、\(w>0\)、\(0\le t\le1\)及两状态正消费。期望效用为
\[
\theta\ln\alpha+(1-\theta)\ln[(1-t)w]。
\]
财政预算\(\theta\alpha=(1-\theta)tw\)给
\[
\theta\alpha+(1-\theta)(1-t)w=(1-\theta)w。
\]
对数严格凹，故
\[
\theta\ln\alpha+(1-\theta)\ln[(1-t)w]\le\ln[(1-\theta)w]。
\]
当且仅当\(\alpha=(1-t)w\)时，等号成立。联立预算得
\[
\theta(1-t)w=(1-\theta)tw,\qquad
t^*=\theta,\qquad\alpha^*=(1-\theta)w。
\]
此时两消费严格正、\(0<t^*<1\)，预算两侧均为\(\theta(1-\theta)w\)，故该唯一政策可行并达到全域上界。

\(\theta=0\)时预算使\(t=0\)，不发生的失业状态不使\(\alpha\)唯一；\(\theta=1\)时预算使\(\alpha=0\)，实际消费不在对数定义域，无有限对数效用最优政策。

得分要点（非官方）：固定平均消费、严格凹及取等、联立预算、可行性与概率端点。''',
'index-2021-micro-4:scope-2':r'''在\(0<\theta<1\)、\(w>0\)且\(w\)固定时，
\[
t^*(\theta)=\theta,\qquad\alpha^*(\theta)=(1-\theta)w,
\]
所以
\[
\frac{dt^*}{d\theta}=1>0,\qquad
\frac{d\alpha^*}{d\theta}=-w<0。
\]
因此失业概率提高使最优税率上升、每位失业者的保障金下降。失业者增多、纳税者减少，使可平滑的平均消费\((1-\theta)w\)下降。

有限变化满足\(\Delta t^*=\Delta\theta\)、\(\Delta\alpha^*=-w\Delta\theta\)，前提是两端概率均在主域；若\(w\)也变，则\(d\alpha^*=-w\,d\theta+(1-\theta)\,dw\)，方向须另判。

得分要点（非官方）：固定工资、两个导数与方向、保障金不是税率或税额。''',
'index-2021-micro-4:scope-3':r'''对\(u(x)=x^\delta\)、\(0<\delta<1\)，在\(x>0\)上有
\[
u'(x)=\delta x^{\delta-1}>0,\qquad
u''(x)=\delta(\delta-1)x^{\delta-2}<0。
\]
连续延伸到0后仍严格凹。财政预算保持平均消费为\((1-\theta)w\)，故在\(0<\theta<1,w>0\)下，
\[
\theta\alpha^\delta+(1-\theta)[(1-t)w]^\delta
\le[(1-\theta)w]^\delta。
\]
当且仅当\(\alpha=(1-t)w\)时，等号成立。与预算联立仍得\(t^*=\theta\)、\(\alpha^*=(1-\theta)w\)，所以第(1)问政策与第(2)问比较静态均不改变。

原因是严格凹、平均消费固定且等消费可行；不能用“任意单调变换不改变彩票期望效用排序”作理由。\(\theta=0\)仍为\(t=0\)、\(\alpha\)不唯一；\(\theta=1\)时幂效用允许\(\alpha=0\)，实际效用0，任意可行\(t\)不影响结果，与对数端点的定义域不同。

得分要点（非官方）：严格凹的依据、同一固定均值、政策与比较静态两项均答、概率端点区别。''',
'index-2024-micro-2:scope-1':r'''令\(q\)为事故赔款，保费为\(pq\)。采用\(m\ge0\)、\(0<\pi<1\)，\(U\)递增且严格凹；待评价财富均在其定义区间。公平费率为\(p=\pi\)，且须确认合同允许\(q=m\)、\(W_0-\pi m\)在效用域内。原文未给保额区间，不能把\(0\le q\le m\)冒称原给条件。

事故、无事故财富分别为
\[
W_b=W_0-m-pq+q,\qquad W_g=W_0-pq。
\]
两状态都已付保费。公平费率给
\[
\pi W_b+(1-\pi)W_g=W_0-\pi m=:\overline W。
\]
严格凹性给
\[
\pi U(W_b)+(1-\pi)U(W_g)\le U(\overline W)。
\]
当且仅当\(W_b=W_g\)时，等号成立。因\(W_b-W_g=q-m\)，故
\[
q^*=m,\qquad W_b^*=W_g^*=W_0-\pi m。
\]
该合同可行并达到全域上界，无须另加\(U\)可微条件。对数效用另须共同财富为正；评价不投保基准时另核\(W_0-m>0\)。一般效用不应被擅自限为正财富。

\(\pi=0,p=0\)时实际财富恒为\(W_0\)；\(\pi=1,p=1\)时恒为\(W_0-m\)，最优合同一般不唯一。零概率状态是否受域限制按合同规则处理，不写零乘未定义效用。两正概率而\(m=0\)时，可行的\(q=0\)已消除风险。

若另有保额上限低于\(m\)，等财富点不可达，须在实际域重新优化；若\(p\ne\pi\)，平均财富为\(W_0-\pi m+(\pi-p)q\)，随\(q\)变化，不能继续套固定均值结论。

得分要点（非官方）：两状态均扣保费、公平固定均值、严格凹取等、全额赔款的可行域和概率边界。'''}

guides={
'index-2023-micro-1:scope-1':{'asks':'在题给原效用刻度下求价格与收入决定的最大效用V。','termsInThisQuestion':[{'term':'min{y,z}','meaning':'两种商品各一单位才配齐一套，有效套数由较少者决定。'},{'term':'间接效用函数','meaning':'把最优数量代入题给U，写成三种价格及收入的函数；不是需求函数或对数效用。'}],'submitList':['保持原U刻度的V(P_x,P_y,P_z,m)','证明配套降维和求最大值的关键依据','正价格、指数域及m=0边界'],'commonMisreadings':['只交最优数量而没交V','把套价误写成一个商品价','取对数求解后把ln V当原V']},
'index-2020-micro-5:scope-1':{'asks':'给两种不可观察类型设计能自行选择的销售计划，并证明利润最大。','termsInThisQuestion':[{'term':'销售计划(T_i,q_i)','meaning':'整包总付费T_i和可买数量q_i；T_i不是单位价格。'},{'term':'不能分辨类型','meaning':'消费者能冒充另一类型选另一包，因此每一类型都要比较两个包。'}],'submitList':['计划1与2各自的数量、总付费','两参与与两自选约束的实际核验','利润、全域最优依据和无差异实施口径'],'commonMisreadings':['只求q漏T','把T再乘q当总收入','只猜约束取等不证全域最优','把弱自选说成严格更喜欢指定包']},
'index-2021-micro-4:scope-1':{'asks':'在政府预算平衡下求最优税率和每位失业者的保障金。','termsInThisQuestion':[{'term':'α','meaning':'失业状态收到的保障金，不是就业者税款。'},{'term':'t','meaning':'就业时工资的征税比例，税后消费为(1−t)w。'}],'submitList':['t*','α*','预算、消费定义域和最优性依据'],'commonMisreadings':['把α直接认成税前工资','没核两状态平均消费固定就套平滑','把概率端点与主域混为同一唯一解']},
'index-2021-micro-4:scope-2':{'asks':'在工资固定时分别判断失业概率提高对最优税率、保障金的影响。','termsInThisQuestion':[{'term':'θ上升','meaning':'失业更可能发生，就业概率1−θ下降；本比较保持w不变。'}],'submitList':['税率变化方向及依据','保障金变化方向及依据'],'commonMisreadings':['漏答其中一项','误以为税率提高所以保障金也必提高','没说明w固定']},
'index-2021-micro-4:scope-3':{'asks':'更换效用后分别检查前两问结论，并说明共同的经济机制。','termsInThisQuestion':[{'term':'u(x)=x^δ,0<δ<1','meaning':'消费效用仍递增且严格凹，正概率下偏好消费平滑。'},{'term':'是否改变','meaning':'政策水平与θ的比较静态都要回答，不能只说一样。'}],'submitList':['最优t、α是否改变','θ影响方向是否改变','严格凹、固定均值和可行性的理由'],'commonMisreadings':['只答第(1)问不答第(2)问','把单调变换误用于彩票期望排序','忽略幂效用与对数的零消费边界区别']},
'index-2024-micro-2:scope-1':{'asks':'求事故发生时的最优赔款金额，并给出适用条件。','termsInThisQuestion':[{'term':'投保金额q','meaning':'事故发生才收到的赔款；保费pq在买合同时付、两个状态都扣。'},{'term':'公平保费','meaning':'每单位赔款收费等于事故概率，即p=π。'}],'submitList':['最优q','两状态财富和全域最优依据','概率、效用域和合同允许全额赔款的条件'],'commonMisreadings':['只在事故状态扣保费','把保费pq当作赔款q','不核合同上限就答全保','给原题强加可微或正财富条件']}}

ans=load(ANS)['answers']
for sid,txt in answers.items():
 rw(ANS,f'/answers/{sid}/answerMarkdown',txt)
 if 'R12ReadingGuide' not in ans[sid]:new(ANS,f'/answers/{sid}/R12ReadingGuide',guides[sid])
 else:rw(ANS,f'/answers/{sid}/R12ReadingGuide',guides[sid])

typ=load(TYP)
for i,r in enumerate(typ['members']):
 sid=r['scopeId']
 if sid=='index-2023-micro-1:scope-1':
  rw(TYP,f'/members/{i}/specificFramework/courseMainLine',routes['W-M01-L05'][0])
  rw(TYP,f'/members/{i}/specificFramework/writtenAnswerOrder',['写正价、指数域、收入域与配套最低费用，压成两用途预算。','正收入时核最大值存在、零数量边界非优及预算用尽，写每元边际条件。','联预算求x*、配套量，按配方还原y*=z*；必要条件唯一并候选可行，说明全域最大。','代回原U给V，核预算和m=0边界。原不等式稿作验算，不作为主法。'])
 if sid=='index-2020-micro-5:scope-1':
  rw(TYP,f'/members/{i}/specificFramework/courseMainLine',routes['W-M07-L02'][0])
  rw(TYP,f'/members/{i}/specificFramework/writtenAnswerOrder',['积分求总价值，列两参与、两自选与非负数量，明确T为总收费。','两自选相加核数量顺序；由低参与与高自选导出任意可行收费界，不预猜绑定。','代入利润得到严格凹F，对两数量求导，二阶条件给唯一最大位置与利润上限。','构造总付费，逐项核四格效用与参与、自选可行；算利润达到上限。','按题面交两计划，说明无差异实施；仅服务高类型及严格实施口径分别核。'])

doc={'lesson':'W-M01-L05 / W-M03-L04 / W-M07-L02','note':'三待审课实读后决定：固定配方改边际主法；保险保留无可微前提的凹性平滑；菜单保全局收费界但数量主计算改求导。仅草稿，须主控/审核后装入。','ops':ops}
# 明确替换核答引用的非同文副本；学生原净题不动。
rw('资料/教学备课/微观课内净题面/BUNDLE-GENERAL.json','/teacherAnswer',L05KEY[3])
rw('资料/教学备课/首教替代库候选.json','/items/4/teacherAnswer',[
 r'令\(t=\min\{y,z\}\)，则\(x+4t\le8\)，\(U^2\le f(x)=\frac{x(8-x)}4\)。在\(0\le x\le1\)上，\(f\prime(x)=\frac{8-2x}4>0\)，所以唯一最大位置为\(x=1\)。',
 r'此时\(t=\frac74\)，正价格与预算要求\(y=z=t\)。唯一最优束为\(\left(1,\frac74,\frac74\right)\)，\(U=\frac{\sqrt7}{2}\)，支出8。',
 '无上限时的旧内点候选不合法；本题按实际区间用导数判方向，原平方恒等式保留为验算。'])
for i in (84,85,86):
 rw(GOAL,f'/goals/{i}/teacherReferenceActualAnswer',L05KEY[2])
rw(GOAL,'/goals/87/teacherReferenceActualAnswer',L05KEY[3])

(OUT/'patch.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'ops':len(ops),'files':sorted({o['file'] for o in ops})},ensure_ascii=False))
