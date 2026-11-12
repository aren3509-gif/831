import json
from pathlib import Path
ROOT=Path('/workspace/831'); OUT=Path('/workspace/scratch/r12/micro/day6-labor');OUT.mkdir(parents=True,exist_ok=True)
BASE='资料/教学备课/R5完整复验/非保护完整基线.json';ANS='资料/教学备课/规范答卷逐问审定R3.json';SRC='资料/教学备课/微观课程实施候选.json';cache={};ops=[];before=[]
def load(f):
 if f not in cache:cache[f]=json.loads((ROOT/f).read_text(encoding='utf-8-sig'))
 return cache[f]
def ptr(d,p):
 for x in p.strip('/').split('/'):
  x=x.replace('~1','/').replace('~0','~');d=d[int(x)] if isinstance(d,list) else d[x]
 return d
def put(f,p,v,new=False):
 old=None if new else ptr(load(f),p);ops.append({'op':'set-new' if new else 'rewrite','file':f,'pointer':p,'value':v});before.append({'file':f,'pointer':p,'old':old,'setNew':new})
texts=[r'''## 把劳动选择写成一组约束
这一段把“多工作赚消费、少休闲”的经济关系写清，下一轮才能求最佳劳动。先从自编小例开始，不先给最优答案。

### 自编题与要交清单
总时间为1，非劳动收入为0，效用为 \(u(c,h)=\sqrt c+\sqrt h\)。比较工资率 \(w=1\) 和 \(w=4\)。写出两个工资下的消费、闲暇与劳动的关系，说明单位和允许劳动范围。

工资 \(w\) 是每单位劳动时间带来的消费收入；劳动 \(l\) 是可选量，消费 \(c\) 和闲暇 \(h\) 随之变化。两种工资各自固定，不是在同一次选择中自行挑工资。

### 思路
同一份时间在劳动与闲暇间分配
↓
劳动带来消费收入并占用闲暇
↓
把两项关系都写成劳动的函数
↓
用可行范围限定之后的最优化

### 第1步 写收入与时间
没有非劳动收入，多工作 \(l\) 带来 \(wl\) 的消费：\(c=wl\)。总时间1中扣除劳动，余下 \(h=1-l\)。经济上，同一个选择同时增加消费、减少闲暇。

### 第2步 分工资列约束
\[
\begin{array}{c|c|c}
工资率&消费&闲暇\\
w=1&c=l&h=1-l\\
w=4&c=4l&h=1-l
\end{array}
\]
非负消费和闲暇给 \(0\le l\le1\)。\(l,h\) 是时间，\(c\) 是消费金额，\(w\) 是单位时间的收入。

一般原问还有非劳动收入 \(n\)，届时须写 \(c=n+wl\)，不能把本例的0长期沿用。当前未求最优劳动。讲清后发本轮原登记接手题，先核这两条桥再求最优。''',r'''## 沿预算求最佳劳动时间（原第1问）
这一段从消费增益与闲暇损失的平衡求候选，并检查不工作的角点。承接上一轮收入与时间约束。

### 原题与采用条件
效用与消费 \(c\)、闲暇 \(h\) 有关，\(u(c,h)=\sqrt c+\sqrt h\)。工资率 \(w\)，非劳动收入 \(n\)，劳动时间 \(l\)；总时间（劳动加闲暇）标准化为1。原第1问：求最佳劳动时间 \(l^*\)。

采用常规经济域 \(w>0,n\ge0\)，并写 \(c=n+wl\)、\(h=1-l\)、\(0\le l\le1\)。这些域是采用条件，不冒作原题额外明列。要交清单：最佳劳动及参与、零劳动的完整分段。

### 思路
劳动增加消费但减少闲暇
↓
在同一劳动量下比较边际得失
↓
先查不工作是否已最好
↓
有内部平衡才联立求解，并回到允许区间

### 第1步 沿约束求导
代入约束，目标变为
\[
F(l)=\sqrt{n+wl}+\sqrt{1-l}。
\]
在 \(c,h>0\) 的内部，用 \(\frac{d\sqrt t}{dt}=\frac{1}{2\sqrt t}\) 与链式法则：
\[
F'(l)=\frac{w}{2\sqrt{n+wl}}-\frac{1}{2\sqrt{1-l}}。
\]
前项是多劳动的消费增益，后项是失去闲暇的损失。随 \(l\) 增加，前项下降、后项上升，因此 \(F'\) 严格下降。

### 第2步 先查零劳动
若 \(n>0\)，
\[
F'(0)=\frac{w}{2\sqrt n}-\frac12。
\]
当 \(n\ge w^2\) 时，起点导数已不正，之后更小，故最好不工作。若 \(n<w^2\)，起点导数正，接近1时趋负无穷，内部有唯一平衡。\(n=0\) 不能除 \(\sqrt n\)，但右导数极限为正无穷，仍有内部平衡。

### 第3步 解内部并核全局
令两项相等。因为两边都正，平方合法：
\[
w^2(1-l)=n+wl，\qquad
l_0=\frac{w^2-n}{w^2+w}。
\]
在 \(n<w^2\) 时，分子正，分母减分子为 \(w+n>0\)，故 \(0<l_0<1\)。导数由正到负，证明此候选是全局唯一最大，并非只解方程。

因此 \(n\ge w^2\) 时 \(l^*=0\)；否则取 \(l_0\)。内点回代
\[
h=\frac{w+n}{w^2+w}>0，\qquad c=w^2h>0。
\]
回到前例 \(n=0\)，\(w=1\) 给 \((l,h,c)=(\frac12,\frac12,\frac12)\)；\(w=4\) 给 \((\frac45,\frac15,\frac{16}{5})\)。每行核 \(l+h=1\)、\(c=wl\)。经济含义是：劳动最初已不值得就停在0，值得时才让得失平衡。讲清后按原登记完整作答、冻结并核答。''',r'''## 分工资区间判断劳动变化（原第2问）
这一段在非劳动收入固定时比较工资，不能把一个内点导数用于全部工资区间。承接原第1问的分段最优劳动。

### 原题
在 \(u(c,h)=\sqrt c+\sqrt h\)、总时间1、\(c=n+wl\) 下，原第2问：\(w\) 上升，\(l^*\) 如何变化？为什么？

采用 \(w>0,n\ge0\)，比较时固定 \(n\)。要交清单：方向、经济原因、参数区间与边界。

### 思路
先判断当前是否参与劳动
↓
只对合法的内部公式比较工资
↓
再核跨参与门槛时两段怎样接合
↓
用边际得失说明变化原因

### 第1步 分段求变化
\(w\le\sqrt n\) 时劳动为0；\(w>\sqrt n\) 时才使用
\[
l^*=\frac{w^2-n}{w^2+w}。
\]
商法则 \(\left(\frac{f}{g}\right)'=\frac{f'g-fg'}{g^2}\) 给
\[
\frac{dl^*}{dw}
=\frac{2w(w^2+w)-(w^2-n)(2w+1)}{(w^2+w)^2}
=\frac{w^2+n(2w+1)}{(w^2+w)^2}>0。
\]
所以整体弱增，进入劳动后严格增。\(n>0\) 时两段在门槛都给0，连续但一般有折点；\(n=0\) 时 \(l^*=\frac{w}{1+w}\)，始终严格增。

### 第2步 解释边际得失
在固定 \(l\) 且 \(c=n+wl>0\) 处，消费边际增益为 \(\frac{w}{2\sqrt c}\)。对工资求导：
\[
\frac{\partial}{\partial w}\left(\frac{w}{2\sqrt{n+wl}}\right)
=\frac{2n+wl}{4(n+wl)^{\frac{3}{2}}}>0
\]
在参与处成立。工资提高使同一劳动量带来的净边际增益更高，而固定劳动处的闲暇损失不变；又因原总导数随劳动下降，新平衡转向更多劳动。

这是本效用下的结论，不等于工资上升对任何效用都使劳动增加。按原登记交完整方向、理由与边界，核后再给考场答卷。''',r'''## 更换效用后重新核域与参与（原第3问的起点）
这一段保留收入和时间关系，只换效用，先求新的合法最优劳动，为下一轮比较工资作准备。

### 原题与采用条件
原第3问：若效用函数 \(u(c,h)=-\frac1c-\frac1h\)，若 \(w\) 上升，\(l^*\) 如何变化？为什么？仍有总时间1、工资 \(w\)、非劳动收入 \(n\)。

采用 \(w>0,n\ge0\)，但新效用要求
\[
c=n+wl>0，\qquad h=1-l>0。
\]
因此不能取 \(l=1\)；\(n=0\) 时也不能取 \(l=0\)。本轮先交合法域与参与分段，下轮完成工资方向与原因。

### 思路
效用形式改变会改变边际收益与损失
↓
先核哪些劳动量仍合法
↓
查零劳动与内部边际平衡
↓
得到新最优公式后才能比较工资

### 第1步 在新域求导
代约束得 \(G(l)=-\frac{1}{n+wl}-\frac{1}{1-l}\)。用 \(\frac{d(-t^{-1})}{dt}=t^{-2}\) 和链式法则：
\[
G'(l)=\frac{w}{(n+wl)^2}-\frac{1}{(1-l)^2}。
\]
仍是消费增益减闲暇损失。随劳动增加，第一项下降、被减项上升，故 \(G'\) 严格下降。

### 第2步 查参与门槛
\(n>0\) 时 \(G'(0)=\frac{w}{n^2}-1\)。若 \(n\ge\sqrt w\)，起点已不正，最好为0；若 \(n<\sqrt w\)，内部才有平衡。

内部 \(\frac{w}{c^2}=\frac1{h^2}\)。\(w,c,h\) 均正，开正平方根得 \(c=\sqrt w\,h\)，因此
\[
n+wl=\sqrt w(1-l)，\qquad
l_0=\frac{\sqrt w-n}{w+\sqrt w}。
\]
参与时分子正，分母减分子为 \(w+n>0\)，故 \(0<l_0<1\)。导数从正到负，给全局唯一最大。

\(n=0\) 时两端不可取，但导数由正无穷降到负无穷，仍由此内点取得最优。回代核 \(c,h>0\) 和 \(c=\sqrt w\,h\)。工资方向必须对新公式重算，不能搬前一效用的结论。''',r'''## 用新公式判断工资的分段作用（原第3问的结论）
这一段把工资增加收入与边际效用下降两种作用一起核，说明新效用下方向为何会改变。承接上一轮已核参与段。

### 本轮任务与采用条件
在 \(u=-\frac1c-\frac1h\)、\(c=n+wl>0\)、\(h=1-l>0\)、\(w>0,n\ge0\) 下，固定 \(n\)，回答工资提高时最优劳动的方向、参数区间和原因。

### 思路
工资变动既改变每小时收入也改变消费水平
↓
对合法参与段求导，分母先核正
↓
找分子变号的位置
↓
把不参与、上升和下降接成完整答案

### 第1步 换一个记号便于判号
令 \(z=\sqrt w>0\)，只是工资平方根的简称。参与条件为 \(z>n\)，且
\[
l^*=\frac{z-n}{z^2+z}。
\]
用商法则再乘链式导数 \(\frac{dz}{dw}=\frac1{2z}\)：
\[
\frac{dl^*}{dw}
=\frac{(z^2+z)-(z-n)(2z+1)}{2z(z^2+z)^2}
=\frac{n(2z+1)-z^2}{2z(z^2+z)^2}。
\]
分母正，方向只取决于分子。经济上，关键不是“工资更高”一句，而是消费边际增益的净变化。

### 第2步 分清全部区间
若 \(n=0\)，\(l^*=\frac1{1+\sqrt w}\)，严格下降。

若 \(n>0\)，\(w\le n^2\) 时不劳动；参与后分子可写为
\[
n(2z+1)-z^2=n^2+n-(z-n)^2。
\]
它在 \(z=n+\sqrt{n^2+n}\) 变号。记
\[
\overline w=\left(n+\sqrt{n^2+n}\right)^2。
\]
则 \(n^2<w<\overline w\) 劳动增，\(w=\overline w\) 达峰值，\(w>\overline w\) 劳动减。参与门槛处连续，但通常有折点。

### 第3步 把导数翻回经济含义
固定 \(l\) 时，多劳动的消费边际增益是 \(\frac{w}{c^2}\)，其工资导数为
\[
\frac{\partial}{\partial w}\left(\frac{w}{(n+wl)^2}\right)=\frac{n-wl}{c^3}。
\]
工资增加每小时收入，也经既有劳动提高消费、降低边际效用，净作用不恒正。代入最优劳动后，
\[
n-wl^*=\frac{n(2z+1)-z^2}{z+1}，
\]
正好由同一个分子判号。

最后把两种效用各自的域、参与门槛、方向写在一起。跨过峰值的有限工资变化须比较两端真实劳动量，不能只用某处局部导数。讲清后按原登记收稿、冻结、逐输出核答。''']
# Fix all TeX fractions to explicit braces, including exponents.
def tex(s):
 for a,b in {r'\frac12':r'\frac{1}{2}',r'\frac45':r'\frac{4}{5}',r'\frac15':r'\frac{1}{5}',r'\frac1c':r'\frac{1}{c}',r'\frac1h':r'\frac{1}{h}',r'\frac1{':r'\frac{1}{'}.items():s=s.replace(a,b)
 return s
texts=list(map(tex,texts))
put(BASE,'/plans/10/teachingRounds/0/actualTeachingText',texts[0])
for i in range(4):put(BASE,f'/plans/10/uniqueOriginalDelivery/teacherSections/{i}/text',texts[i+1])
# Exam answers remain separate from teaching.
a1=r'''采用 \(w>0,n\ge0\)，令 \(c=n+wl\)、\(h=1-l\)，\(l\in[0,1]\)。沿预算
\[
F(l)=\sqrt{n+wl}+\sqrt{1-l}，\qquad
F'(l)=\frac{w}{2\sqrt{n+wl}}-\frac{1}{2\sqrt{1-l}}。
\]
内部 \(F''(l)=-\frac{w^2}{4(n+wl)^{\frac{3}{2}}}-\frac{1}{4(1-l)^{\frac{3}{2}}}<0\)。

\(n>0\) 且 \(n\ge w^2\) 时，\(F'(0)=\frac{w}{2\sqrt n}-\frac12\le0\)，故 \(l^*=0\)。\(n<w^2\) 时，令 \(F'=0\)，两边为正，平方得
\[
w^2(1-l)=n+wl，\qquad l_0=\frac{w^2-n}{w^2+w}。
\]
此时 \(0<l_0<1\)，由严格凹性知为唯一全局最大。\(n=0\) 时起点右导数趋正无穷，仍属此内点分支；\(l\to1^-\) 时导数趋负无穷。

因此
\[
l^*=\begin{cases}0，&n\ge w^2，\\[2pt]\frac{w^2-n}{w^2+w}，&n<w^2。\end{cases}
\]
内点 \(h=\frac{w+n}{w^2+w}>0\)、\(c=w^2h>0\)，并满足 \(l+h=1\)、\(c=n+wl\)。

得分要点（非官方）：约束、参与门槛、合法内点、全局最优与边界分段。'''
a2=r'''固定 \(n\ge0\)。\(w\le\sqrt n\) 时 \(l^*=0\)；\(w>\sqrt n\) 时
\[
l^*=\frac{w^2-n}{w^2+w}，\qquad
\frac{dl^*}{dw}=\frac{w^2+n(2w+1)}{(w^2+w)^2}>0。
\]
故整体弱增，参与后严格增。\(n>0\) 时门槛处连续但一般有折点；\(n=0\) 时 \(l^*=\frac{w}{1+w}\)，对全部 \(w>0\) 严格增。

在固定 \(l\)、\(c=n+wl>0\) 的参与处，
\[
\frac{\partial}{\partial w}\left(\frac{w}{2\sqrt c}\right)
=\frac{2n+wl}{4c^{\frac{3}{2}}}>0。
\]
工资提高增加同一劳动量下的消费边际增益，而闲暇边际损失不变。又因总导数随劳动严格下降，新的边际平衡移向更多劳动。

得分要点（非官方）：非参与与参与区分、正确导数、门槛接合、边际得失机制。'''
a3=r'''采用 \(w>0,n\ge0,c=n+wl>0,h=1-l>0\)。
\[
G(l)=-\frac1c-\frac1h，\qquad
G'(l)=\frac{w}{c^2}-\frac1{h^2}，\qquad
G''(l)=-\frac{2w^2}{c^3}-\frac2{h^3}<0。
\]
\(n>0\)、\(n\ge\sqrt w\) 时，\(G'(0)=\frac{w}{n^2}-1\le0\)，故 \(l^*=0\)。\(n<\sqrt w\) 时，内部边际条件给 \(c=\sqrt w\,h\)，从而
\[
l^*=\frac{\sqrt w-n}{w+\sqrt w}\in(0,1)。
\]
由严格凹性为唯一最大；\(n=0\) 时零劳动不合法，仍取该内点。

令 \(z=\sqrt w\)，参与段有
\[
\frac{dl^*}{dw}=\frac{n(2z+1)-z^2}{2z(z^2+z)^2}。
\]
\(n=0\) 时 \(l^*=\frac1{1+\sqrt w}\)，严格下降。\(n>0\) 时记 \(\overline w=(n+\sqrt{n^2+n})^2\)：
\[
\begin{array}{c|c}
工资范围&劳动变化\\
w\le n^2&l^*=0\\
n^2<w<\overline w&劳动严格增加\\
w=\overline w&劳动达到峰值\\
w>\overline w&劳动严格减少
\end{array}
\]
参与门槛处连续但一般有折点。

固定 \(l\) 时，消费边际收益 \(\frac{w}{c^2}\) 的工资导数为 \(\frac{n-wl}{c^3}\)；代最优劳动后
\[
n-wl^*=\frac{n(2z+1)-z^2}{z+1}。
\]
工资提高同时增加每小时收入并降低消费边际效用，净作用由上述分子决定，不能断言劳动总增加。跨峰值的有限工资变化须比较两端劳动量。

得分要点（非官方）：新效用正域、参与阈值、全部增减区间、经济原因及等号边界。'''
answers=list(map(tex,[a1,a2,a3]))
# Fix simple TeX single-character forms left in canonical answers.
answers=[x.replace(r'\frac2{',r'\frac{2}{') for x in answers]
for i,a in enumerate(answers,1):
 sid=f'index-2021-micro-5:scope-{i}';put(ANS,f'/answers/{sid}/answerMarkdown',a)
 baseptr=f'/plans/10/uniqueOriginalDelivery/originalParts/{0 if i<3 else 1}/teacherChecks/{i-1 if i<3 else 0}/answerMarkdown';put(BASE,baseptr,a)
 asks=['求平方根效用下最优劳动，含零劳动边界。','在非劳动收入固定时判断工资提高的劳动方向与原因。','换成负倒数效用后重新判断工资提高的劳动方向与原因。'][i-1]
 put(ANS,f'/answers/{sid}/R12ReadingGuide',{'asks':asks,'termsInThisQuestion':[{'term':'工资率w','meaning':'每单位劳动带来的消费收入，是比较参数而非本题选择量。'},{'term':'非劳动收入n','meaning':'不工作也有的收入，不能默认为0。'},{'term':'劳动与闲暇','meaning':'劳动l与闲暇h共用总时间1，h=1-l；效用换成负倒数后两者定义域须重新核。'}],'submitList':[x['required'] for x in load(ANS)['answers'][sid]['outputs']],'commonMisreadings':['把内点公式用于负劳动或无定义端点','比较工资时同时改变非劳动收入','将前一效用的增减结论直接搬到新效用']},True)
# Mirror any exact current source say matched by published base (same proof).
for li,l in enumerate(load(SRC)['lessons']):
 if l['lessonId']=='W-M01-L07':
  for si,s in enumerate(l['segments']):
   for old,new in [(b['old'],o['value']) for b,o in zip(before,ops) if b['file']==BASE and isinstance(b['old'],str) and o['pointer'].endswith(('/text','/actualTeachingText'))]:
    if s.get('say')==old:put(SRC,f'/lessons/{li}/segments/{si}/say',new)
(OUT/'patch.json').write_text(json.dumps({'lesson':'D6 W-M01-L07','ops':ops,'note':'劳动五段实际讲稿和三原问答卷，保持参与/边界与比较静态完整'},ensure_ascii=False,indent=2)+'\n')
(OUT/'before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2)+'\n')
print(len(ops))
