"""生成 W-M01-L01 第12轮补丁（只读当前文件，输出补丁 JSON）。用法：在仓库根目录 python3 -I -B 本文件 输出.json"""
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path.cwd()
HERE = ROOT / '方案/系统维护/20261112-第12轮方法主干/正文'
spec = importlib.util.spec_from_file_location('l01text', HERE / 'W-M01-L01-新稿.py')
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)

PROJ = '资料/教学备课/R5完整复验/首课逐轮发送投影.json'
SRC = '资料/教学备课/微观课程实施候选.json'
MD = '资料/教学备课/首段/首课教师执行稿-R5.md'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
REGCOPY = '资料/教学备课/R5完整复验/活动与子阶段登记.json'
NOTE = ('第12轮（2026-11-12）方法主干：B2、B3由加权算术—几何平均不等式改为每元边际效用相等（＝边际替代率等于价格比）＋预算用尽＋边界与唯一；'
        'B2开头先复习幂函数求导与偏导。A1—B1不变（两商品配方法保留为理解“上界＋达到”和验算）。阶段ID与分钟不变。'
        '授权：用户2026-11-11 22:44/22:58/23:01/23:06，2026-11-12 04:02/04:03。')


def h(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8-sig'))


ops = []
proj = load(PROJ)
src = load(SRC)
lesson = src['lessons'][0]
assert lesson['lessonId'] == 'W-M01-L01'
assert [r['roundId'] for r in proj['rounds']][4:6] == ['B2', 'B3']
assert [r['id'] for r in lesson['R5DeliveryRounds']][4:6] == ['B2', 'B3']

# 1 投影
ops.append(dict(op='set-new', file=PROJ, pointer='/R12HistoricalBeforeMethodChange',
                value={'meaning': '第12轮改主法前的B2、B3投影原样（加权平均不等式稿）；只作验算与追溯，不得发送。', 'note': NOTE,
                       'rounds': copy.deepcopy(proj['rounds'][4:6])}))
for i, (teach, prompt, ans) in ((4, (T.B2_TEACH, T.B2_PROMPT, T.B2_ANSWER)), (5, (T.B3_TEACH, T.B3_PROMPT, T.B3_ANSWER))):
    for key, val in (('teacherText', teach), ('studentPrompt', prompt), ('teacherAnswer', ans)):
        ops.append(dict(op='set', file=PROJ, pointer=f'/rounds/{i}/{key}', value=val))
        ops.append(dict(op='set', file=PROJ, pointer=f'/rounds/{i}/{key}SHA256', value=h(val)))

# 2 课程正文
hist = {
    'meaning': '第12轮改主法前的当前字段原样（加权平均不等式主法）；只作验算与追溯，不得作为当前讲法。',
    'note': NOTE,
    'routeChoice': lesson['routeChoice'],
    'mathBeforeUse': lesson['mathBeforeUse'],
    'repairAndReturn': lesson['repairAndReturn'],
    'methodSelectionApproval': lesson['methodSelectionApproval'],
    'terms': lesson['terms'],
    'segments_S03_S06': lesson['segments'][2:6],
    'R5DeliveryRounds_B2_B3': lesson['R5DeliveryRounds'][4:6],
}
ops.append(dict(op='set-new', file=SRC, pointer='/lessons/0/R12HistoricalBeforeMethodChange', value=hist))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/R5DeliveryRounds/4/teacherMarkdown', value=T.B2_TEACH))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/R5DeliveryRounds/5/teacherMarkdown', value=T.B3_TEACH))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/routeChoice', value=(
    '第12轮主法（用户授权自审）：三商品及一般乘积型效用用每元边际效用相等（＝边际替代率等于价格比）＋预算用尽＋边界与唯一；'
    'B2先复习幂函数求导与偏导，再用第1天两商品题验证与配方法同解；B3推三商品需求与间接效用。'
    '两商品配方法（A2、A3）保留为理解“上界＋达到”与验算；三商品加权平均不等式降为验算，原稿见R12HistoricalBeforeMethodChange。'
    '拉格朗日为同一条件的考场写法变体，数学二学到条件极值后再引入。')))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/mathBeforeUse', value=[
    lesson['mathBeforeUse'][0],
    {'operation': '幂函数求导与偏导', 'usableExplanation': '(xⁿ)′=nxⁿ⁻¹，n可为分数；对多元乘积求某一量的偏导时其余量看成常数。x^(β−1)=x^β/x，故乘积型边际效用MU_x=βU/x。',
     'handoffAndKey': 'B2第1、2步先复习（卡点#37、#40、个人R13）；学生求导处写出所用公式；指数减1算错回B2第1步。'},
    {'operation': '每元边际效用相等', 'usableExplanation': '内点最优处任两商品MU/p相等，否则把1分钱从低的一边挪到高的一边，花费不变而效用增加；等价于MU_x/MU_y=p_x/p_y。须另说明边际效用为正故预算用尽、边界效用为0且候选唯一，才得最优。',
     'handoffAndKey': 'B2第3—6步、B3第2—4步；卡点#82候选须核最优、#88花完预算与边际相等要说本题为何成立。'}]))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/repairAndReturn', value=[
    {'ifObserved': '幂函数求导指数减1算错或偏导时把另一量也求导', 'actualRepair': '把(xⁿ)′=nxⁿ⁻¹写在旁边，只对当前量求导，另一量当常数原样保留；用x^(1/2)一例对答后回原式。', 'returnTo': 'B2第1、2步', 'retestAction': '不看提示重写本题全部边际效用。'},
    {'ifObserved': '漏除价格或把边际替代率与价格比写反', 'actualRepair': '回“多花1元能多买1/p份”，用本题价格说出每元各多买几件，再写MU/p。', 'returnTo': 'B2第3步', 'retestAction': '自行写出两种等价写法并化简。'},
    {'ifObserved': '只列等式就报答案，不说钱花完、边界与唯一', 'actualRepair': '指出等式只给候选（卡点#82）；补“边际效用为正故预算用尽”“边界效用为0”“候选唯一”三句。', 'returnTo': 'B2第4、6步／B3第3、4步', 'retestAction': '在原稿上补全最优性说明。'},
    {'ifObserved': '三商品不会化成支出比例或解不出共同值', 'actualRepair': '先写MU_x=βU/x（x^(β−1)=x^β/x），约去U取倒数得p_xx/β相等；设共同值k，三式相加用β+γ+η=1得k=m。', 'returnTo': 'B3第1—3步', 'retestAction': '自行写出三条需求函数与V。'}]))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/methodSelectionApproval', value={
    'owner': '用户授权Claude自审自改（2026-11-11 22:58；2026-11-12 04:03）',
    'scope': '第12轮：本课三商品主法改为每元边际效用相等；阶段与分钟不变',
    'decision': '手机课堂记录/方法调整/消费者选择主干方法.md',
    'historicalApproval': '原加权比较方法批准见R12HistoricalBeforeMethodChange.methodSelectionApproval'}))
ops.append(dict(op='set', file=SRC, pointer='/lessons/0/terms', value=lesson['terms'] + [
    {'term': '边际效用', 'inThisTaskSay': '某商品多买一点（其他不变）时效用增加多少，按每单位算；就是效用对该商品数量的偏导数。'},
    {'term': '每元边际效用', 'inThisTaskSay': '边际效用除以价格：多花1元在这种商品上换来的效用。最优时各商品相等。'},
    {'term': '边际替代率', 'inThisTaskSay': '两种商品边际效用之比MU_x/MU_y；最优时等于价格比p_x/p_y，与每元边际效用相等是同一条件。'}]))
seg_common = {'fullWorkedAnswerRef': {'file': PROJ, 'note': '当前发送正文、净题与规范答案见投影对应轮'},
              'originalFullAnswerRefs': [], 'beforeFirstUseLanguage': '新词第一次出现就用一句白话说清：边际效用、每元边际效用、边际替代率。',
              'preDeliveryActualLanguageCheck': '按831讲课框架：段首一句、题目、思路竖排因果链、步骤先理由后式子、每个结果后一句经济含义；分式一律横线分式。'}
new_segs = [
    dict(segmentId='W-M01-L01-S03', input='B1已写出的三笔支出与预算', goal='复习幂函数求导并求边际效用',
         say='先复习(xⁿ)′=nxⁿ⁻¹（分数指数照用），再在两商品题上对一个量求导、另一个量当常数，得到MU_t、MU_s。',
         keyRelation='MU_t=∂U/∂t=½t^(−½)s^(½)，MU_s=½t^(½)s^(−½)', handoffOneBatch='并入B2接手题第（1）问',
         expectedResponse='写出两个边际效用式子', outputFeedsNext='S04用边际效用列每元边际效用相等',
         barrierExecution='卡点#37、#40、个人R13：求导处写出公式；指数错回本段', completeGoalCheck='两个偏导数正确且能说出含义', **seg_common),
    dict(segmentId='W-M01-L01-S04', input='S03的边际效用', goal='列每元边际效用相等并在两商品题验证',
         say='多花1元换来MU/p；两边不等就能挪钱改进，所以内点最优处相等；边际效用为正故钱花完；联立得t=5、s=2，边界U=0、候选唯一，U最大=√10，与配方法同解。',
         keyRelation='MU_t/p_t=MU_s/p_s ⇔ MU_t/MU_s=p_t/p_s；0.1t+0.25s=1', handoffOneBatch='B2接手：U=x^(1/3)y^(2/3)，p_x=1，p_y=2，m=12',
         expectedResponse='x=y=4，U最大=4，写出条件、钱花完与边界理由', outputFeedsNext='S05把同一条件推广到三商品',
         barrierExecution='卡点#82、#88、#73：等式只给候选，说明钱花完与边界', completeGoalCheck='接手题三问全对且最优性说明完整', **seg_common),
    dict(segmentId='W-M01-L01-S05', input='S04的条件与接手结果', goal='三商品：三个每元边际效用一起相等',
         say='MU_x=βU/x等；三个MU/p相等，约去U取倒数得p_xx/β=p_yy/γ=p_zz/η=k，预算三式相加得k=m。',
         keyRelation='x*=βm/p_x，y*=γm/p_y，z*=ηm/p_z', handoffOneBatch='B3完整净题（1）',
         expectedResponse='三条需求函数', outputFeedsNext='S06求最大效用与最优性',
         barrierExecution='卡点#68（为何设共同值k）、#37（x^(β−1)=x^β/x）', completeGoalCheck='能自行由条件推出支出份额', **seg_common),
    dict(segmentId='W-M01-L01-S06', input='S05的需求函数', goal='最优性说明与间接效用',
         say='边界U=0、最大值存在且在内部、满足条件的点唯一，故为最优；代回得V=β^βγ^γη^η m/(p_x^β p_y^γ p_z^η)。加权平均不等式作验算。',
         keyRelation='V=β^βγ^γη^η·m/(p_x^β p_y^γ p_z^η)', handoffOneBatch='B3完整净题（2）（3）',
         expectedResponse='V式子、最优性说明、预算回验', outputFeedsNext='2018微观第1题early原问：先扣最低费用再用本结论',
         barrierExecution='卡点#82—#84：候选、全局、唯一分开说明', completeGoalCheck='B3三问逐键交齐', **seg_common)]
for k, seg in enumerate(new_segs, start=2):
    assert lesson['segments'][k]['segmentId'] == seg['segmentId']
    ops.append(dict(op='set', file=SRC, pointer=f'/lessons/0/segments/{k}', value=seg))

# 3 登记中的教学任务输出说明（登记与副本同改）
reg = load(REG)
idx = {t['taskId']: i for i, t in enumerate(reg['learningTasks'])}
b2 = reg['learningTasks'][idx['GUIDED:R5-FIRST:B2#ROUND']]
b3 = reg['learningTasks'][idx['R5-FIRST:B3']]
assert b2['outputs'][0]['key'] == 'GUIDED:R5-FIRST:B2#ROUND:batch'
assert [o['key'] for o in b3['outputs']] == ['R5-FIRST:B3:o%d' % i for i in range(1, 6)]
for rel in (REG, REGCOPY):
    base = f'/learningTasks/{idx["GUIDED:R5-FIRST:B2#ROUND"]}/outputs/0'
    ops.append(dict(op='set', file=rel, pointer=base + '/required',
                    value='交两种商品的边际效用、每元边际效用相等条件、钱花完的理由、最优消费量和最大效用（按接手题三问逐问交）。'))
    ops.append(dict(op='set', file=rel, pointer=base + '/teacherCriterion', value=(
        'MU_x=⅓x^(−⅔)y^(⅔)，MU_y=⅔x^(⅓)y^(−⅓)；边界U=0故x,y>0，边际效用为正故x+2y=12；MU_x/MU_y=y/(2x)=p_x/p_y=½得y=x；x*=y*=4；U最大=4。'
        '求导指数错回B2第1步，漏除价格回B2第3步，缺最优性说明回B2第4、6步。')))
    base3 = f'/learningTasks/{idx["R5-FIRST:B3"]}/outputs'
    ops.append(dict(op='set', file=rel, pointer=base3 + '/2/required', value='三个边际效用与每元边际效用相等条件（含依据）'))
    ops.append(dict(op='set', file=rel, pointer=base3 + '/3/required', value='预算用尽理由、边界效用为0、候选唯一的最优性说明'))

# 4 教师执行稿 md：整段替换 B2 至“近期真题应用”之前，并改对账句和题首说明
md = (ROOT / MD).read_text(encoding='utf-8')
start = md.index('## B2 把乘积接到已知预算')
end = md.index('## 近期真题应用及原图2的准确去处')
new_block = (T.B2_TEACH + '\n\n### B2接手净题（5分钟；只发以下正文）\n\n' + T.B2_PROMPT +
             '\n\n### B2交流后规范答案与核稿（3分钟）\n\n' + T.B2_ANSWER + '\n\n' + T.B3_TEACH +
             '\n\n### B完整撤提示净题（7分钟；只发以下正文）\n\n' + T.B3_PROMPT +
             '\n\n### B交流后规范答案与类型框架（3.5分钟）\n\n' + T.B3_ANSWER + '\n\n')
md2 = md[:start] + new_block + md[end:]
old_recon = 'B2具体权重桥、一般规则及输入构造18＝讲10+接手5+核3；B3上界等号、完整净题与核答14.5＝讲4+写7+核3.5。'
assert md2.count(old_recon) == 1
md2 = md2.replace(old_recon, 'B2求导复习、边际效用与每元边际效用相等（两商品验证）18＝讲10+接手5+核3；B3三商品同一条件、完整净题与核答14.5＝讲4+写7+核3.5（第12轮新稿比原加权比较链短，原分钟可容纳；实测另记）。')
title = md2.split('\n', 1)[0]
md2 = md2.replace(title + '\n', title + '\n\n> ' + NOTE + ' 原B2、B3稿见 资料/教学备课/微观课程实施候选.json 的 /lessons/0/R12HistoricalBeforeMethodChange 及投影同名字段。\n', 1)
ops.append(dict(op='write', file=MD, content=md2, overwrite=True))

out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({'lesson': 'W-M01-L01', 'note': NOTE, 'ops': ops}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(len(ops), 'ops ->', out)
