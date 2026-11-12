import json
from pathlib import Path
ROOT=Path('/workspace/831'); OUT=Path('/workspace/scratch/r12/micro/day6-ce');OUT.mkdir(parents=True,exist_ok=True)
G='资料/教学备课/R5完整复验/既有主课与补桥逐段投影.json';A='资料/教学备课/规范答卷逐问审定R3.json';S='资料/教学备课/微观课程实施候选.json';ops=[];before=[];cache={}
def load(f):
 if f not in cache:cache[f]=json.loads((ROOT/f).read_text(encoding='utf-8-sig'))
 return cache[f]
def ptr(d,p):
 for x in p.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~');d=d[int(x)] if isinstance(d,list) else d[x]
 return d
def put(f,p,v,new=False):
 old=None if new else ptr(load(f),p);ops.append(dict(op='set-new' if new else 'rewrite',file=f,pointer=p,value=v));before.append(dict(file=f,pointer=p,old=old,setNew=new))
teach=[r'''## 把风险效用反解为同样好的钱数
这一段求确定性等值：用一个确定的钱数，得到与随机收入相同的期望效用。承接逐状态算效用再平均的规则。

### 自编题
效用 \(u(w)=-e^{-w}\)。随机收入 \(X\) 以各 \(\frac12\) 概率取8或12。
（1）求均值、方差与期望效用。
（2）求确定性等值 \(CE_X\)，并判断它与8、10的大小。

要交清单是两问全部数值、反解与大小依据。\(CE_X\) 用钱计量；\(E[u(X)]\) 是效用分数，不能混作同一个量。

### 思路
不同状态给出不同收入
↓
逐状态效用加权得到平均评分
↓
找一个确定收入给出同样评分
↓
用均值和状态边界核钱数是否合理

### 第1步 算状态收入的期望
\[
E[X]=\frac{8+12}{2}=10，\qquad
\operatorname{Var}(X)=\frac{(8-10)^2+(12-10)^2}{2}=4。
\]
两状态偏离平均收入的幅度相同，但不能用平均钱数直接代替效用平均。分别代入得
\[
E[u(X)]=-\frac{e^{-8}+e^{-12}}{2}
=-e^{-10}\frac{e^2+e^{-2}}{2}。
\]
这仍是负的评分，不是愿意用来替代彩票的确定钱数。

### 第2步 从效用等式反解钱
确定性等值的定义为 \(-e^{-CE_X}=E[u(X)]\)。先约去两边共同负号，再对正数取对数：
\[
e^{-CE_X}=e^{-10}\frac{e^2+e^{-2}}2，
\qquad CE_X=10-\ln\left(\frac{e^2+e^{-2}}2\right)。
\]
取对数用 \(\ln(ab)=\ln a+\ln b\)、\(\ln(e^t)=t\)。经济上，这个确定钱数与风险收入带来相同效用。

### 第3步 核界限
括号内大于1、小于 \(e^2\)，所以 \(8<CE_X<10\)。风险厌恶使确定性等值低于平均收入，但仍高于最低状态。讲清后发原登记接手题；下一轮才比较同均值同方差的另一分布。''',r'''## 同均值同方差，仍须核分布
这一段把正态收入反解为确定性等值，再与上一轮两点收入比较。要用前置正态指数矩，不把公式搬给所有分布。

### 自编题与条件
\(Y\) 服从均值10、方差4的正态分布，效用仍为 \(u(w)=-e^{-w}\)。比较 \(Y\) 与上一轮两点收入 \(X\) 的确定性等值，指出所用公式条件。

### 思路
效用对每个状态的反应是非线性的
↓
均值方差相同仍未指定所有状态概率
↓
按各自分布算精确期望
↓
反解确定钱数再比较

### 第1步 在正态条件下反解
前置工具已证明：若 \(Y\sim N(\mu,\sigma_Y^2)\)、\(u(Y)=-e^{-\rho Y}\)、\(\rho>0\)，则
\[
E[u(Y)]=-\exp\left(-\rho\mu+\frac{\rho^2\sigma_Y^2}{2}\right)。
\]
这是精确正态指数矩，未作近似。令它等于 \(-e^{-\rho CE_Y}\)，约负号、比较指数并除以非零 \(-\rho\)，得
\[
CE_Y=\mu-\frac{\rho\sigma_Y^2}{2}。
\]
前置推导若未完成，要回已排工具段，不能用记公式顶替。

### 第2步 代本题并比较
\(\rho=1,\mu=10,\sigma_Y^2=4\)，故 \(CE_Y=8\)。上一轮已核 \(CE_X>8\)，所以两者不相等。

经济含义是分布影响非线性效用的平均；同均值同方差不足以保证同样好的钱数。\(X\) 只有两个取值，不服从正态，必须保它上一轮的精确期望，不能直接套本轮公式。退化正态允许用同式，非正态则需另算。讲清后按登记交两者比较与条件说明。''',r'''## 先从收入扣确定成本
这一段区分钱数与效用分数，说明确定成本怎样改变CARA的确定性等值。承接前轮同效用反解钱数。

### 自编题
确定收入10，确定货币成本2，先求净收入与其确定性等值。再对 \(u(w)=-e^{-\rho w}\)、\(\rho>0\) 的随机收入 \(X\)，说明扣除确定成本 \(k\) 后的 \(CE\) 怎样变。

要交清单：净收入、确定性等值和一般平移关系。\(k\) 是每状态相同的钱数，不是随机损失。

### 思路
实际可用的钱先扣真实成本
↓
每个状态收入作同样平移
↓
按效用定义重算期望
↓
反解同样好的确定钱数

### 第1步 在钱的层面扣成本
本例每个状态净收入都是 \(10-2=8\)，因此 \(CE=8\)。不能从负的效用分数里直接减2，因为评分与货币单位不同。

### 第2步 核一般平移
由指数运算 \(e^{a+b}=e^ae^b\)，
\[
E[-e^{-\rho(X-k)}]
=e^{\rho k}E[-e^{-\rho X}]
=-e^{-\rho(CE_X-k)}。
\]
故 \(CE(X-k)=CE(X)-k\)。确定成本只把均值减 \(k\)，不改方差。

经理题中，给定已选努力 \(a\) 后，\(\frac{a^2}{2}\) 才是这样的确定货币成本；它不随噪声起伏。讲清后发本轮原登记接手题，再接经理原问。''',r'''## 分别求经理与股东的确定性等值
这一段先分清谁收什么钱、谁承担成本和风险，再各自反解确定性等值。承接前轮“先扣货币成本”和正态CARA公式。

### 已释放原题条件
产出 \(\pi=a+\theta\)，\(\theta\sim N(0,\sigma^2)\)；合同 \(S=b\pi+F\)，努力成本 \(\frac{a^2}{2}\)。经理风险规避，效用 \(-e^{-\rho X}\)；股东风险中性，\(v(Y)=Y\)。原题限制 \(\rho\sigma^2<1\)、\(F>0\) 保留。采用 \(\rho>0\)、\(\sigma^2\ge0\) 及努力成本为货币扣减的解释。

原第2问：求A的确定性等值CE，提示：\(u(CE)=E[u(x)]\)。原第3问：求p的确定性等值。

要交清单：经理净收入的随机变量、均值、方差、经理CE，以及股东CE。合同与努力此时给定；最优合同在后课另求，不在此处提前解。

### 思路
同一产出先按合同分给双方
↓
经理再从工资扣自己的确定成本
↓
固定项进均值，噪声系数平方进方差
↓
按各自风险偏好换成确定钱数

### 第1步 列经理净收入
\[
X=S-\frac{a^2}{2}
=ba+F-\frac{a^2}{2}+b\theta。
\]
固定项只改均值，故
\[
M=E[X]=ba+F-\frac{a^2}{2}，\qquad
V=\operatorname{Var}(X)=b^2\sigma^2。
\]
风险系数必须平方；\(b<0\) 也不产生负方差。\(X\) 为正态，\(V=0\) 时退化。

### 第2步 反解经理的钱数
正态CARA给 \(E[u(X)]=-e^{-\rho M+\frac{\rho^2V}{2}}\)。与 \(-e^{-\rho CE_A}\) 相等，约负号、比较指数，得到
\[
CE_A=ba+F-\frac{a^2}{2}-\frac{\rho b^2\sigma^2}{2}。
\]
最后一项是经理承担风险而扣除的货币风险补偿，不是效用分数。

### 第3步 分别列股东的钱
\[
Y=\pi-S=(1-b)(a+\theta)-F。
\]
股东风险中性，\(v(CE_P)=E[v(Y)]\)，故
\[
CE_P=(1-b)a-F。
\]
经理成本已由经理承担，不能再从股东收入扣一次；也不能替股东扣经理的风险项。两式都用钱计量，后续经理参与约束才能写 \(CE_A\ge x_0\)。讲清后按登记交两人的全部输出，冻结核答后给规范答案。''']
key=[r'''\[
E[X]=10，\quad \operatorname{Var}(X)=4，\quad
E[u(X)]=-e^{-10}\frac{e^2+e^{-2}}2。
\]
由 \(-e^{-CE_X}=E[u(X)]\)，约负号并取对数，得
\[
CE_X=10-\ln\left(\frac{e^2+e^{-2}}2\right)。
\]
因为 \(1<\frac{e^2+e^{-2}}2<e^2\)，所以 \(8<CE_X<10\)。

得分要点（非官方）：逐状态期望、先约负号、反解货币、上下界。

小总结：
- 经济含义：确定性等值是同样好的确定钱数。
- 认出它：题目给 \(u(CE)=E[u(X)]\)。
- 骨架：状态效用→加权→反函数→货币核界。
- 边界：反解要在递增效用的合法域内。
- 易错：把负的期望效用直接当钱。''',r'''正态收入且 \(u=-e^{-\rho Y}\)、\(\rho>0\) 时，
\[
CE_Y=\mu-\frac{\rho\sigma_Y^2}{2}=10-2=8。
\]
上一轮两点分布的精确结果 \(CE_X>8\)，故同均值、同方差不保证相同确定性等值。两点 \(X\) 不能套正态公式。

得分要点（非官方）：正态条件、精确代入、两分布比较。

小总结：
- 经济含义：非线性效用的平均取决于分布。
- 认出它：比较同均值方差的不同分布。
- 骨架：查分布→算期望→反解→比较。
- 边界：均值减半风险项公式限正态CARA或退化正态。
- 易错：把两点分布也当作正态。''',r'''确定净收入 \(10-2=8\)，故 \(CE=8\)。对确定 \(k\)，
\[
E[-e^{-\rho(X-k)}]
=e^{\rho k}E[-e^{-\rho X}]
=-e^{-\rho(CE_X-k)}，
\]
故 \(CE(X-k)=CE(X)-k\)。均值减 \(k\)，方差不变。

得分要点（非官方）：成本先扣货币、确定性平移、期望效用不直接减钱。

小总结：
- 经济含义：每状态同减的钱也从CE同减。
- 认出它：随机收入扣固定货币成本。
- 骨架：列净收入→指数拆项→反解CE。
- 边界：成本须确定；随机损失不能套同一平移。
- 易错：从效用分数直接减货币成本。''',r'''采用 \(\rho>0\)、正态噪声与努力成本为货币扣减的解释。经理净收入
\[
X=ba+F-\frac{a^2}{2}+b\theta，\quad
E[X]=ba+F-\frac{a^2}{2}，\quad
\operatorname{Var}(X)=b^2\sigma^2。
\]
由正态CARA反解，
\[
CE_A=ba+F-\frac{a^2}{2}-\frac{\rho b^2\sigma^2}{2}。
\]
股东净收入 \(Y=(1-b)(a+\theta)-F\)。因 \(v(Y)=Y\)，
\[
CE_P=E[Y]=(1-b)a-F。
\]
原题 \(F>0\)、\(\rho\sigma^2<1\) 保留，不在此问求最优合同。

得分要点（非官方）：双方净收入口径、方差系数平方、经理风险项及股东不重复扣成本。

小总结：
- 经济含义：同一合同下双方承担的成本与风险不同。
- 认出它：线性合同、正态噪声、经理指数效用与股东风险中性。
- 骨架：分钱→列各自净收入→均值方差→按偏好取CE。
- 边界：指数正态公式须满足分布条件，努力与合同当前给定。
- 易错：股东再次扣经理已承担的成本或风险项。''']
def frac(s):
 for a,b in {r'\frac12':r'\frac{1}{2}',r'\frac{e^2+e^{-2}}2':r'\frac{e^2+e^{-2}}{2}'}.items():s=s.replace(a,b)
 return s
for i in range(4):
 put(G,f'/goals/{20+i}/teacherText',frac(teach[i]));put(G,f'/goals/{20+i}/teacherAnswer',frac(key[i]))
manager=r'''采用 \(\rho>0\)、\(\sigma^2\ge0\)，以及努力成本为货币扣减的解释。固定合同与努力后，经理净收入为
\[
X=S(\pi)-c(a)=ba+F-\frac{a^2}{2}+b\theta。
\]
故 \(M=E[X]=ba+F-\frac{a^2}{2}\)、\(V=\operatorname{Var}(X)=b^2\sigma^2\)。\(X\) 为正态，\(V=0\) 时退化。
\[
E[u(X)]=-\exp\left(-\rho M+\frac{\rho^2V}{2}\right)。
\]
由 \(-e^{-\rho CE_A}=E[u(X)]\)，约负号并比较指数，得
\[
CE_A=ba+F-\frac{a^2}{2}-\frac{\rho b^2\sigma^2}{2}。
\]
此为正态与指数效用下的精确值，不另加未给的初始财富。原题 \(F>0\)、\(\rho\sigma^2<1\) 保留。

得分要点（非官方）：工资减成本、随机系数平方进方差、精确期望与CE反解。'''
principal=r'''股东净财富
\[
Y=\pi-S(\pi)=(1-b)(a+\theta)-F。
\]
由 \(v(Y)=Y\)、\(E[\theta]=0\)，
\[
v(CE_P)=E[v(Y)]，\qquad CE_P=(1-b)a-F。
\]
经理努力成本由经理承担，不能再扣一次；股东风险中性，不扣经理的风险补偿。本问 \(a\) 仍是给定变量，不提前求最优合同。

得分要点（非官方）：股东净收入、风险中性取期望、成本不重复扣。'''
for sid,ans,items,asks in [('index-2018-micro-4:scope-2',manager,['经理净收入随机变量','均值和方差的识别','从效用等式反解经理CE'],'按提示求经理的确定性等值，先分清工资与净收入。'),('index-2018-micro-4:scope-3',principal,['股东净收入','风险中性下的确定性等值'],'求股东自己的确定性等值，不能重复扣经理成本。')]:
 put(A,f'/answers/{sid}/answerMarkdown',ans)
 put(A,f'/answers/{sid}/R12ReadingGuide',dict(asks=asks,termsInThisQuestion=[dict(term='确定性等值',meaning='与随机净收入给出相同期望效用的确定货币数。'),dict(term='努力成本',meaning='给定努力a后是经理承担的确定货币扣减。'),dict(term='风险中性股东',meaning='效用等于钱，确定性等值直接取自己的净收入期望。')],submitList=items,commonMisreadings=['把工资直接当经理净收入','方差乘b而不是b平方','从股东收入再次扣经理成本','把负的效用分数当成CE钱数']),True)
# Native source mirrors
for li,l in enumerate(load(S)['lessons']):
 if l['lessonId']=='W-M03-L07':
  for si,s in enumerate(l['segments']):
   for b,o in list(zip(before,ops)):
    if b['file']==G:
     field='say' if o['pointer'].endswith('/teacherText') else 'expectedResponse'
     if s.get(field)==b['old']:put(S,f'/lessons/{li}/segments/{si}/{field}',o['value'])
(OUT/'patch.json').write_text(json.dumps(dict(lesson='D6 W-M03-L07',note='确定性等值四轮框架化及经理/股东原问答卷读题，净题不变',ops=ops),ensure_ascii=False,indent=2)+'\n')
(OUT/'before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2)+'\n');print(len(ops))
