"""W-M01-L01 第12轮联动补丁（段2）：2018微观1规范答卷新主法版与读题要点、训练索引/选法框架/方法映射/考点映射、
组合例md、R11深化B2/B3补救材料。用法：仓库根 python3 -I -B 本文件 输出.json"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path.cwd()
HERE = ROOT / '方案/系统维护/20261112-第12轮方法主干/正文'
spec = importlib.util.spec_from_file_location('l01text', HERE / 'W-M01-L01-新稿.py')
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)
ANS = '资料/教学备课/规范答卷逐问审定R3.json'
IDX = '资料/教学备课/教师全量训练任务索引.json'
TYP = '资料/教学备课/任务类型与条件选法R5.json'
MAP = '资料/教学备课/必要方法覆盖映射.json'
KP = '资料/教学备课/考点覆盖映射.json'
COMBO = '资料/教学备课/首段/2018早段核答组合例-R5.md'
ROLE = '方案/系统维护/20261110-评价闭环R11/深化施工/深化角色材料源.json'
PKG = '方案/系统维护/20261110-评价闭环R11/深化施工/深化材料与当天插入点.json'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
REGCOPY = '资料/教学备课/R5完整复验/活动与子阶段登记.json'


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8-sig'))


ops = []
S3 = 'index-2018-micro-1:scope-3'
S1 = 'index-2018-micro-1:scope-1'

NEW_S3 = r"""本问给定 \(\beta+\gamma+\eta=1\)；采用正价格、正指数、\(a,b,c\ge0\) 及连续数量 \(x\ge a\)、\(y\ge b\)、\(z\ge c\)。

记 \(R=m-p_xa-p_yb-p_zc\)，由题设 \(R>0\)。预算 \(p_xx+p_yy+p_zz\le m\) 等价于
\[
p_x(x-a)+p_y(y-b)+p_z(z-c)\le R。
\]

若 \(x-a\)、\(y-b\)、\(z-c\) 中有一个为0，则 \(U=0\)；而三者均为正时 \(U>0\)，故最优点满足 \(x>a\)、\(y>b\)、\(z>c\)。此时
\[
MU_x=\frac{\partial U}{\partial x}=\frac{\beta U}{x-a}，\qquad
MU_y=\frac{\gamma U}{y-b}，\qquad
MU_z=\frac{\eta U}{z-c}，
\]
均为正，故最优时预算用尽：\(p_x(x-a)+p_y(y-b)+p_z(z-c)=R\)。

最优点满足
\[
\frac{MU_x}{p_x}=\frac{MU_y}{p_y}=\frac{MU_z}{p_z}，
\]
即
\[
\frac{p_x(x-a)}{\beta}=\frac{p_y(y-b)}{\gamma}=\frac{p_z(z-c)}{\eta}=k。
\]
代入预算得 \((\beta+\gamma+\eta)k=R\)，故 \(k=R\)。所以最优消费量为
\[
x^*=a+\frac{\beta R}{p_x}，\qquad
y^*=b+\frac{\gamma R}{p_y}，\qquad
z^*=c+\frac{\eta R}{p_z}，
\qquad R=m-p_xa-p_yb-p_zc。
\]
预算集有界闭、\(U\) 连续，最大值存在；边界上 \(U=0\)，最大值在内部取得，必满足上述条件，而满足条件的点唯一，故上述消费为最优。回代：\(p_xx^*+p_yy^*+p_zz^*=p_xa+p_yb+p_zc+R=m\)。

间接效用函数为
\[
V(p_x,p_y,p_z,m)=\left(\frac{\beta R}{p_x}\right)^\beta\left(\frac{\gamma R}{p_y}\right)^\gamma\left(\frac{\eta R}{p_z}\right)^\eta
=\frac{\beta^\beta\gamma^\gamma\eta^\eta}{p_x^\beta p_y^\gamma p_z^\eta}\left(m-p_xa-p_yb-p_zc\right)。
\]
（\(V\) 的系数底数是指数 \(\beta,\gamma,\eta\)，不是最低量；保留题给效用原刻度。）"""

ans = load(ANS)['answers']
old3 = ans[S3]['answerMarkdown']
ops.append(dict(op='rewrite', file=ANS, pointer=f'/answers/{S3}/answerMarkdown', value=NEW_S3))
ops.append(dict(op='set-new', file=ANS, pointer=f'/answers/{S3}/R12MethodChange', value={
    'method': '第12轮主法：每元边际效用相等（＝边际替代率等于价格比）＋预算用尽＋边界与唯一；先扣最低费用得剩余收入R',
    'previousMethod': '加权算术—几何平均不等式上界＋两处等号（原答卷存 R12HistoricalBeforeRewrite.answerMarkdown，作验算）',
    'numericCheck': '方案/系统维护/20261112-第12轮方法主干/正文/数值核对.py 2018微观1：x*、y*、z*、V 与原答卷逐项一致'}))
ops.append(dict(op='set-new', file=ANS, pointer=f'/answers/{S3}/R12ReadingGuide', value={
    'asks': '在指数和为1时，求三种商品各买多少（最优消费量）和用题给效用算出的最大效用（间接效用函数，写成价格和收入的式子）。',
    'termsInThisQuestion': [
        {'term': '最优消费量', 'meaning': '在收入能买得起的范围内，使题给U最大的x、y、z，要写成价格、收入和a、b、c的式子。'},
        {'term': '间接效用函数', 'meaning': '把最优消费量代回题给U得到的最大效用，写成价格和收入的函数V(p_x,p_y,p_z,m)；不是收入本身，也不是换成对数后的效用。'},
        {'term': 'a、b、c', 'meaning': '三种商品的最低消费量（数量），乘上各自价格才是最低花费。'},
        {'term': 'm>p_xa+p_yb+p_zc', 'meaning': '收入付完最低花费后还有剩，剩下的R=m−p_xa−p_yb−p_zc>0才在三种商品间分。'}],
    'submitList': ['x的最优消费量', 'y的最优消费量', 'z的最优消费量', '间接效用函数V（按题给效用原刻度）', '最优的依据：边界U=0、预算用尽、条件联立得唯一候选'],
    'commonMisreadings': ['把剩余收入R当成总收入m来分', '只写额外数量βR/p_x，忘了加回最低量a', '把间接效用写成R或m，或换成对数效用', 'V的系数底数写成a、b、c']}))
ops.append(dict(op='set-new', file=ANS, pointer=f'/answers/{S1}/R12ReadingGuide', value={
    'asks': '说明效用函数里a、b、c在经济上代表什么（三个各说一句）。',
    'termsInThisQuestion': [{'term': '经济含义', 'meaning': '用经济语言说这个参数代表什么，不是求它的数值。'},
                            {'term': 'x−a', 'meaning': '满足最低需要之后多买的x的数量。'}],
    'submitList': ['a的经济含义', 'b的经济含义', 'c的经济含义'],
    'commonMisreadings': ['把a、b、c说成最低花费（它们是数量，乘价格才是花费）', '只答一个参数，漏答另两个']}))

NEW_DECISION = ('第12轮主法（用户授权自审）：每元边际效用相等（＝边际替代率等于价格比）＋预算用尽＋边界与唯一；有最低量时先扣最低费用得剩余收入R再分配。'
                '加权平均不等式降为验算，原决定见 R12HistoricalBeforeRewrite。')
NEW_MAIN = ('先付最低消费费用得到剩余收入R；解释三个最低量；求三个边际效用，列每元边际效用相等，说明预算用尽与边界U=0；'
            '联立得额外支出与指数成比例；逐一除价格并加回最低量；代回题给U求V，不换效用刻度。')
NEW_COURSE_LINE = ('最低消费平移后的三用途预算分配：原题已给m>最低消费费用，故R=m−p_xa−p_yb−p_zc>0 → 边界上U=0，最优点x>a、y>b、z>c，'
                   '边际效用MU_x=βU/(x−a)等均为正，预算用尽 → 每元边际效用相等给p_x(x−a)/β=p_y(y−b)/γ=p_z(z−c)/η=k，代预算得k=R → '
                   '交x*=a+βR/p_x、y*=b+γR/p_y、z*=c+ηR/p_z，代回原U得V=β^βγ^γη^η·R/(p_x^βp_y^γp_z^η)')
NEW_ORDER = ['原题已给m>最低消费费用，故R=m−p_xa−p_yb−p_zc>0；本问另给β+γ+η=1，采用三价正、指数正、数量达到最低量。',
             '边界上某商品只买最低量时U=0，故最优点各商品都多于最低量；三个边际效用MU_x=βU/(x−a)等均为正，最优时预算用尽。',
             '每元边际效用相等：p_x(x−a)/β=p_y(y−b)/γ=p_z(z−c)/η=k；代入预算(β+γ+η)k=R，得k=R。',
             '交x*=a+βR/p_x、y*=b+γR/p_y、z*=c+ηR/p_z；说明最大值存在、在内部、候选唯一；回代预算为最低费用+R=m；代回原U得V=β^βγ^γη^η·R/(p_x^βp_y^γp_z^η)。']
idx = load(IDX)['members']
for i in (0, 2):
    assert idx[i]['scopeId'] in (S1, S3)
    ops.append(dict(op='rewrite', file=IDX, pointer=f'/members/{i}/methodFamilyAudit/currentMethodDecision', value=NEW_DECISION))
    ops.append(dict(op='rewrite', file=IDX, pointer=f'/members/{i}/methodFamilyAudit/currentTaskMainLine', value=NEW_MAIN))
assert idx[2]['framework']['courseMainLine'].startswith('最低消费平移后')
ops.append(dict(op='rewrite', file=IDX, pointer='/members/2/framework/courseMainLine', value=NEW_COURSE_LINE))
ops.append(dict(op='rewrite', file=IDX, pointer='/members/2/framework/writtenAnswerOrder', value=NEW_ORDER))
typ = load(TYP)['members']
assert typ[2]['scopeId'] == S3
ops.append(dict(op='rewrite', file=TYP, pointer='/members/2/specificFramework/courseMainLine', value=NEW_COURSE_LINE))
ops.append(dict(op='rewrite', file=TYP, pointer='/members/2/specificFramework/writtenAnswerOrder', value=NEW_ORDER))
mp = load(MAP)['rows']
assert mp[0]['methodId'] == 'ROUTE:W-M01-L01'
ops.append(dict(op='rewrite', file=MAP, pointer='/rows/0/steps', value=NEW_MAIN))
ops.append(dict(op='rewrite', file=MAP, pointer='/rows/0/selectionEvidence', value=NEW_DECISION + '选法依据：手机课堂记录/方法调整/消费者选择主干方法.md。'))
kp = load(KP)['rows']
assert kp[5]['knowledgeId'] == 'W-M01-L01-S06'
ops.append(dict(op='rewrite', file=KP, pointer='/rows/5/actualGoal', value='三商品每元边际效用相等，解需求函数并交原V，说明最优'))
ops.append(dict(op='rewrite', file=KP, pointer='/rows/5/actualKeyRelation',
                value='无最低量模型：MU_i/p_i相等给p_ix_i/α_i=k，预算得k=m，x_i*=α_im/p_i，V=∏(α_i/p_i)^{α_i}·m；边界U=0、候选唯一。'))

# 组合例 md：主法与验算
md = (ROOT / COMBO).read_text(encoding='utf-8')
old_a = '由刚核过的完整组合方法，额外支出分别为'
new_a = '由每元边际效用相等，额外支出与指数成比例，分别为'
old_b = '代原评分，\\(U=3^{\\frac14}3^{\\frac12}3^{\\frac14}=3\\)。\\(K=\\frac14\\)，KR=3；预算5+8+3=16。'
new_b = ('代原评分，\\(U=3^{\\frac14}3^{\\frac12}3^{\\frac14}=3\\)；预算5+8+3=16。核每元边际效用：'
         '\\(\\frac{MU_x}{p_x}=\\frac{\\frac14\\times3}{5-2}\\div1=\\frac14\\)，'
         '\\(\\frac{MU_y}{p_y}=\\frac{\\frac12\\times3}{4-1}\\div2=\\frac14\\)，'
         '\\(\\frac{MU_z}{p_z}=\\frac{\\frac14\\times3}{3}\\div1=\\frac14\\)，三者相等。（验算：加权平均不等式 \\(K=\\frac14\\)，\\(KR=3\\)，同值。）')
assert md.count(old_a) == 1 and md.count(old_b) == 1, '组合例原文已变'
ops.append(dict(op='md_replace', file=COMBO, old=old_a, new=new_a))
ops.append(dict(op='md_replace', file=COMBO, old=old_b, new=new_b))

# R11 深化 B2/B3 补救材料：新主法版（角色源、预约包、登记三处同步）
LINE2 = '读取本轮真实稿、教师实际发送与附件，核最早原因和当前范围；H02费用包含旧A1已查不适用的0.5，先付部分只补差额'
B2_CHECK = ('## B2\n\n' + T.B2_ANSWER.split('---')[0].strip() +
            '\n\n逐项核：两个边际效用、每元边际效用相等、钱花完与边界理由、最优消费量、最大效用。操作框架是「求边际效用→每元边际效用相等→钱花完联立预算→核边界→代回」。任何一项缺失保持真实未完。核全后回 B3 既定讲解和完整独立作答。\n')
B3_CHECK = ('## B3\n\n' + T.B3_ANSWER.split('---')[0].strip() +
            '\n\n逐项核：三个边际效用及化简、每元边际效用相等、钱花完与边界、三条需求函数、V及预算回验。操作框架是「求边际效用→每元边际效用相等→设共同值k代预算→核边界与唯一→代回」。回既定后续，保本轮复作单独证据，保2018全原问另做。\n')
RET = '把本次新稿具体位置接回原所求和准确后继；给同型框架及小结，未过仍阻断\n'
NEW_PAYLOADS = {
    'R11:DEPTH:B2:inspect': '实际B2接手稿已写出边际效用或预算，最早失于求导（指数减1、偏导时把另一量也求导）、每元边际效用相等（漏除价格、比值写反）或钱花完与边界理由；实际B1若尚未建立，只有本桥足以接回时适用\n' + LINE2,
    'R11:DEPTH:B2:bridge': r"""# 首课 B2｜从求导到每元边际效用相等的补桥

候选教师材料。只处理实际首次B2接手稿在「求导、每元边际效用相等、钱花完与边界」的最早断点。若原稿更早就把商品数量当钱，先核本轮B1的支出、还原及预算证据；完整B1重教另审。

## 查原稿和教师表达

读当前B2正式讲、写、核及冻结稿。先分清最终稿、半稿、求助、对讲法的批评。教师若一次引入多个新对象、例子放在目的之前，记教师表达缺口。按真实最早断点选下面一段讲。

## 带做桥

**求导断点。** 写出公式 \(\left(x^{n}\right)'=n\,x^{n-1}\)。先做 \(x^{\frac13}\)：指数 \(\frac13\) 拿下来，指数变成 \(\frac13-1=-\frac23\)，得 \(\frac13x^{-\frac23}\)。再对 \(U=x^{\frac13}y^{\frac23}\) 求关于 \(x\) 的偏导：\(y^{\frac23}\) 看成常数原样留下，得 \(\frac13x^{-\frac23}y^{\frac23}\)。请学生自己写关于 \(y\) 的偏导，听到 \(\frac23x^{\frac13}y^{-\frac13}\) 再往下。

**每元边际效用断点。** 用 \(p_x=1\)、\(p_y=2\)：多花1元，\(x\) 多买1件，\(y\) 多买 \(\frac12\) 件，所以每元换来的效用是 \(\frac{MU_x}{1}\) 和 \(\frac{MU_y}{2}\)。两者不等就能挪钱改进，最优时相等。写成 \(\frac{MU_x}{MU_y}=\frac{p_x}{p_y}\) 后化简：系数 \(\frac13\div\frac23=\frac12\)，\(x^{-\frac23}\div x^{\frac13}=x^{-1}\)，\(y^{\frac23}\div y^{-\frac13}=y\)，得 \(\frac{y}{2x}\)。

**钱花完与边界断点。** 只列等式只得到候选。补三句：边际效用为正，剩钱还能多买，所以钱花完；某种商品买0时 \(U=0\)，不是最优；满足条件的点只有一个，所以它是最优。

## 撤提示和返回

收起上面例子和教师答卷，只发本包净题。学生重新写完整B2接手题；原稿、第一次失败与帮助记录均保留。本回做稿另冻，与原CHECK绑同一原任务但各有独立尝试和精确内容。全部子项通过后接B3讲解，再按原7分钟独立完整净题及3.5分钟核答。B2复作受前桥影响，留「撤提示复作」及已给帮助；不能凭B2通过给B3或2018原问独立、保持、迁移结论。
""",
    'R11:DEPTH:B2:write': {'studentPrompt': T.B2_PROMPT + '\n\n', 'exposureRule': '只发本净题；教师桥图和答案收起；真实历史帮助与曝光保留'},
    'R11:DEPTH:B2:check': B2_CHECK,
    'R11:DEPTH:B2:return': RET + B2_CHECK,
    'R11:DEPTH:B3:inspect': 'B2已核清，原B3完整稿失于三商品边际效用化简（x^(β−1)=x^β/x）、由条件解出支出比例或代回求V；保完整五输出独立复作\n' + LINE2,
    'R11:DEPTH:B3:bridge': r"""若首次正确B2而B3完整稿失在「边际效用化简、解共同值、代回求最大效用」，使用同包B3单独返回。先确认B2正确。用不同数字示范一条，然后收起。

例：\(U=x^{\frac12}y^{\frac14}z^{\frac14}\)，\(p_x=2\)、\(p_y=1\)、\(p_z=4\)，\(m=16\)。

① 边际效用：\(MU_x=\frac12x^{-\frac12}y^{\frac14}z^{\frac14}=\frac{U}{2x}\)（因为 \(x^{-\frac12}=\frac{x^{\frac12}}{x}\)）；同理 \(MU_y=\frac{U}{4y}\)，\(MU_z=\frac{U}{4z}\)。

② 每元边际效用相等：\(\frac{U}{2\times2x}=\frac{U}{4\times1\times y}=\frac{U}{4\times4z}\)，约去 \(U\) 取倒数得 \(\frac{2x}{\frac12}=\frac{y}{\frac14}=\frac{4z}{\frac14}=k\)。

③ 钱花完：\(2x+y+4z=16\)，即 \(\frac12k+\frac14k+\frac14k=k=16\)，所以 \(2x=8\)、\(y=4\)、\(4z=4\)，得 \(x=4\)、\(y=4\)、\(z=1\)。

④ 最大效用：\(U=4^{\frac12}\times4^{\frac14}\times1^{\frac14}=2\sqrt2\)。

一般情形逐项对照：\(p_xx=\beta k\) 等，三式相加 \((\beta+\gamma+\eta)k=m\) 得 \(k=m\)；代回 \(V=\frac{\beta^\beta\gamma^\gamma\eta^\eta}{p_x^\beta p_y^\gamma p_z^\eta}m\)，其中 \(m^{\beta+\gamma+\eta}=m\)。不可把 \(m\) 当效用值。原完整稿已存在时，另发B3原净题完整复作，另冻并核五项。B3复作不回改首次独立稿，也不占用或抵扣后续正式2018教学及完整练习。
""",
    'R11:DEPTH:B3:write': {'studentPrompt': T.B3_PROMPT + '\n\n', 'exposureRule': '只发本净题；教师桥图和答案收起；真实历史帮助与曝光保留'},
    'R11:DEPTH:B3:check': B3_CHECK,
    'R11:DEPTH:B3:return': RET + B3_CHECK,
}
role = load(ROLE)['materials']
pkg = load(PKG)['materialAdditions']
reg = load(REG)['materials']
regi = {m['materialId']: i for i, m in enumerate(reg)}
pkgi = {m['materialId']: i for i, m in enumerate(pkg)}
for i, m in enumerate(role):
    mid = m.get('materialId')
    if mid in NEW_PAYLOADS:
        ops.append(dict(op='rewrite', file=ROLE, pointer=f'/materials/{i}/payload', value=NEW_PAYLOADS[mid]))
        ops.append(dict(op='rewrite', file=PKG, pointer=f'/materialAdditions/{pkgi[mid]}/payload', value=NEW_PAYLOADS[mid]))
        for rel in (REG, REGCOPY):
            ops.append(dict(op='rewrite', file=rel, pointer=f'/materials/{regi[mid]}/payload', value=NEW_PAYLOADS[mid]))
# 两个目标各有六种角色；freeze 只绑定原稿，不含教学正文，本轮保持原字节。
# 不把“角色总数12”误当作应改写的10份教学载荷数。
expected_ids = {f'R11:DEPTH:{goal}:{role}' for goal in ('B2', 'B3')
                for role in ('inspect', 'bridge', 'write', 'check', 'return')}
assert set(NEW_PAYLOADS) == expected_ids
assert {m['materialId'] for m in role if m.get('materialId') in NEW_PAYLOADS} == expected_ids
assert sum(1 for o in ops if o['file'] == ROLE) == len(expected_ids)

out = Path(sys.argv[1])
out.write_text(json.dumps({'lesson': 'W-M01-L01-联动', 'note': '段2：第1天补完所需联动', 'ops': ops}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(len(ops), 'ops ->', out)
