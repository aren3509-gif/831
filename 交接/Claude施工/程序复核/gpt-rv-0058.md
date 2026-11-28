# S6 第八稿独立程序复审

审查者 gpt-rv-0058。**结论为须改。** 第七稿报告所列的重启后甲型内嵌题已投递、未开计时的两个正例均已修复。第八稿仍会把本次新发的题当成旧进度，或者在有读题实收记录、题面来源却缺失时让接手者回开场、取下一份。以下结果均为独立复验所得。

## 送审对象及标准

基线为 `34b2b65ee465725c00a0d3a2ccd1f0d00891ce56`，隔离候选为 `/workspace/scratch/831-S6`。补丁 SHA-256 为 `38239b3adeeee7217172a5d10848874bfdd5a9fbca9754217fa4c64bd3cc8afa`，工作树反向检查通过。对照原《预防清单.md》第 41 行 S6 的四方对齐和缺项即报要求，以及前次独审 `S6-gpt-rv-0056.md`。

| 文件 | SHA-256 |
| --- | --- |
| 发送闸门.py | 38ff78979e345f49791d551839ae847d4463e3a18342007f98352f26f1feb414 |
| 开课简报.py | 8a0ba5c481cfd0d3398df14966513ef8490965cc9feba17f91830a9b5cdcc5fd |
| 发送闸门/停点一致性回归.py | 94c2ff9259f28b21f289a329030484b4d6ffc0197d671776e5610c6575438208 |

## 缺题面来源时放行

第 1 天重启第 3 项第 4 条讲解完整包含原接手题，第 5 条是学生三行读题核对。保留原讲解来源和草稿、运行账作答段 W、两条投递回执及学生读题事件对第 4 条题面的绑定。仅删第 4 条的 `接手题绑定`。现场重新生成简报，原日表选开场，接手报告停在 W，动作变为「按封存清单取下一份」，校验通过。有绑定的对照中日表和报告均停在 W，动作是等学生作答。

`发送闸门.py:1632` 在绑定为空时直接把讲解当作无题。`发送闸门.py:7021,7051` 又以已经发现题面作为读题证据核验的先决条件。在本例中，讲解仍有组合来源且后续学生读题指向这条放行。修订须在两侧相互核对，缺项应给出具体行号。按原稿、登记、前序讲解及读题引用区分普通讲解、合法的讲解先读三行和实际内嵌题。保留无绑定普通讲解的合法入口。

## 重启前后的作答状态串用

各行使用本稿原 R11 回执、现场生成的简报及接手报告，作答阶段均为第 3 项第 2 段 W。

| 输入变化 | 系统回执 | 日表定位／报告动作 | 校验实得 |
| --- | --- | --- | --- |
| 本次题新发，尚未计时 | W | W／等学生作答 | 通过，对照 |
| 同一题已发、已读，运行账多一条早于本轮的 W 完成事实 | W | 开场／按封存清单取下一份；报告也改指开场 | 通过 |
| 同一题已发、已读，原活动同一 W 留有重启前已结束并闭合的旧尝试 | W | 开场／按封存清单取下一份；报告指 W | 通过 |
| 本轮 W 已启动，唯一题面的原回执明确早于本次重启 | W | W／等本次尝试的作答，且宣称已核对题面 | 通过 |
| 放行行时间在本轮，宿主实收时间反而早于该放行十余天 | W | 开场／按封存清单取下一份；报告指 W | 通过 |

第一、二个错误出在 `发送闸门.py:7039,7047`，程序按阶段的整体完成或任一闭合尝试筛掉新题。第三个出在 `发送闸门.py:6925,7021`，开放尝试仅核对日号／阶段已有一份题。最后一个出在 `发送闸门.py:3669,6797`，两种时间皆在时只取一个。正常放行记录先写 `at`，随后调用投递，见 `发送闸门.py:2843`。复验中的跨度横跨重启界线，和时区、秒级截断无关。

修订应从实际题面、放行序号、重启轮次和同题尝试辨别本次待答与旧完成。旧稿不能消掉后来实收的题，旧题也不能独立证明本轮已收到新题。合法重启继承原完成事实，学生另行授权重写亦保留原稿，依据见《方案/带学规则.md》第 20–23 行。旧格式仅有同条放行时间、前一续段的题延续到本续段、旧稿按原冻结版本补核均须保留。缺少可判定的来源和两份时间冲突应暂缓定位。

## 读题来源已有明确反证仍被接受

在程序自身 `read_guided_reading` 返回同一学生事件的合法三行读题凭据后，保留正确题号、题面消息号和摘要。将一条独审记录中的 `读题依据SHA256` 固定为真实原凭据的摘要，随后分别替换凭据的正文、学生消息、意图审核摘要，每次只替换一个字段。三个不同摘要均仍是合法长度。三次校验全部通过。第四次保留凭据原值，只把同一读题放行行的 `学生原答` 改指另一学生事件，亦通过。

原读题入口在 `发送闸门.py:3032,3088` 已规定了这两项绑定。新接手路径 `发送闸门.py:6822–6835` 对三项摘要只查字符格式。应核对已留存的来源和独审引用；若出现冲突，给出读题行和冲突字段。合法冻结原稿引用、同一题在开始计时前取得的读题凭据仍须通过。独立对照中，正确的旧冻结文本按键读回通过，移走该稿拒绝，两种来源都缺亦拒绝。

## 普通日也会掩盖阶段倒退

第 2 天当前活动讲解内的题已投递，学生还没开计时。补入一个排在该讲解之前、且已有独立完成事实的活动，只将 `currentStageId` 指回那个活动。R11 同样反映该旧活动。重新生成后，原日表与报告都指向待答的 W，校验仍通过。此例把当前状态退到了发题讲解之前的另一活动，排除了同条讲解与随后作答段之间的正常交界。`发送闸门.py:7051` 只在第 1 天重启分支对齐实际题面和当前阶段。正常接手同样须识别与已投递的题面、已完成阶段明确矛盾的旧定位。对照组回执、原日表与报告均指 W。

## 已核对照、映射及验收边界

- 候选普通自检通过，2814 条已确认，151 条回归全部达到预期。另跑 89 个候选合成组合及 421 个正式登记映射。已有学习事件、运行账停点、简报行、待答凭据的原有删除测试通过。
- 原回归已核对当段及前续段题面、正常／接管回执、旧格式时间、读题阶段错位、无时钟、刚重启、旧稿补核、写作与冻结共用段及独立段。本轮增加 18 个观测点。将首个续段的题面换作只存放行时间的旧格式，再进入第二个续段，仍正确接在 W。已在旧账保存的冻结原稿按可读文本核对通过。
- 从已审活动登记逐段反查活动归属，按任务顶层或执行事件提取 W/F/C。逐一核对 421 个不同的写作日、活动及冻结段键和其写作段集合，共顶层 412 项、执行事件 9 项。第 1 天有顶层共用段 13 项、顶层独立冻结 1 项、执行事件独立冻结 4 项。全表 4 项核答归另一活动。
- 正常开课入口 `发送闸门.py:7333` 在前／后检共同路径调用本次复验的校验，后检用同一投影生成接手报告（第 7365 行）。独立实测使用 `开课简报.build`、R11 `build`、`checked_brief_code`、`handover_report` 及正文定位。数据为合成，宿主、材料查询和账本为隔离适配。故障证明本地投影可接受不一致记录；并未声称真实远端已放行这些记录。真实宿主开课前检、可信开课事务与后检、实际换端读回，以及未知学生消息号时按会话、题面、尝试发现或排除最新作答，均保留待验。

## 可复验命令

在隔离候选根目录运行前三条。独立复验使用相同候选，脚本及逐项 JSON 行结果保存在专用临时目录。本报告附脚本，以便临时目录清理后重建。未运行上课、同步或推送。

```bash
git apply --check --reverse .git/S6-候选.patch
python3 -I -B 发送闸门.py 自检
python3 -I -B 发送闸门/停点一致性回归.py
python3 -I -B /tmp/831-s6-gpt-rv-0058/verify.py
```

<details><summary>独立复验脚本</summary>

```python
"""读取固定候选，独立输入仅插入其已隔离的课堂样本，无宿主调用。"""
import ast
import json
import sys
import tempfile
from pathlib import Path
from textwrap import indent, dedent

root = Path('/workspace/scratch/831-S6')
fixture = root / '发送闸门/停点一致性回归.py'
code = fixture.read_text()
def insert(marker, addition):
    global code
    assert code.count(marker) == 1
    spacer = marker[:len(marker) - len(marker.lstrip(' '))]
    code = code.replace(marker, indent(dedent(addition).strip()+'\n', spacer) + marker)

insert("    marker = '\\n## 八、接手报告（必须照做）\\n'", """
def observe(label,s):
    import json
    text=render(s)
    rec=get_receipt()
    row={'case':label,'receipt':rec.get('currentStageId')}
    try:
        code,pos=gate.checked_brief_code(text,state,rec,s)
        report=gate.handover_report(s,pos,code)
        row.update(accepted=True,plan=pos['plan'][2]['stageId'] if pos['plan'] else None,
                   stop=pos['stop'],next=pos['next'], report=report)
        if pos['plan']:
            aid=pos['plan'][0]['activityId']
            lines=text.splitlines()
            n=next(i for i,line in enumerate(lines) if '. '+aid+'｜' in line)
            row['locator']=lines[n+1]
    except gate.GateError as ex:
        row.update(accepted=False,error=str(ex))
    print('RV58 '+json.dumps(row,ensure_ascii=False))
""")
insert("                    current_output = render(with_reading)", """
observe('重启当段已投递',submitted)
observe('未计时并有合法三行',with_reading)
fresh=copy.deepcopy(with_reading)
for key in ('textSHA256','messageSHA256','intentReviewSHA256'):
    sample=copy.deepcopy(fresh)
    sample['releases'][-1].update(学生原答='学生事件 '+reading['messageId'], 审查=[{'读题依据SHA256':gate.evidence.digest(rd)}])
    sample['releases'][-1]['读题依据'][key]='0'*64
    observe('已审核原指纹与更换后的'+key+'冲突',sample)
another=copy.deepcopy(fresh)
another['releases'][-1]['学生原答']='学生事件 另一学生原答'
observe('记录原答指向不同学生事件',another)
delq=copy.deepcopy(fresh)
del delq['releases'][3]['接手题绑定']
observe('内嵌题漏登记绑定，讲解完整、原草稿和读题回执仍在',delq)
deleted=copy.deepcopy(fresh)
del deleted['releases'][-1]['读题依据']
observe('当前读题无任一来源',deleted)
# 独立重造合法的冻结原稿引用，再删除该原稿作负对照。
state['frozenDrafts']={'RV58-HIST':dict(frozen=True,actualDraft='第一行\\n第二行\\n第三行',taskBinding=dict(activityId=restart_activity,attemptId='HIST-Attempt',learningTaskId=restart_task['taskId'],writeStageId=d1_write,checkStageId=d1_check),draftVersionId='RV58-HIST-V')}
old_runtime['frozenDrafts']=copy.deepcopy(state['frozenDrafts'])
deleted['releases'][-1]['学生原答']='冻结稿 RV58-HIST'
observe('合法读题使用冻结原稿',deleted)
del state['frozenDrafts']
old_runtime.pop('frozenDrafts')
observe('读题引用的冻结稿不存在',deleted)
old_done=state['completedStages'].get(d1_write)
state['completedStages'][d1_write]=dict(fact(),actualEvidence={'eventId':'RV58-old-completion','observedAtUTC':'2098-12-20T01:20:00Z'})
observe('本次题已送达，但同写作段留有重启前的完成记录',fresh)
if old_done is None: del state['completedStages'][d1_write]
else: state['completedStages'][d1_write]=old_done
base1=copy.deepcopy(submitted)
base1['releases'][-1]['at']='2099-01-01T01:01:00Z'
base1['投递回执'][-1]['acceptedAtUTC']='2098-12-20T00:00:00Z'
observe('实收时刻早于同条放行',base1)
state['activeAttempts'][d1_write]=copy.deepcopy(original_attempt)
old=copy.deepcopy(submitted)
old['投递回执'][-1]['acceptedAtUTC']='2098-12-20T00:00:00Z'
observe('重启后开始的尝试仅有重启前老题',old)
del state['activeAttempts'][d1_write]
# 未完题后老尝试闭合，不应冒充本轮题已完成。
state['activeAttempts'][d1_write]=dict(original_attempt,startedEvidence={'observedStart':'2098-12-20T01:00:00Z'},writeClosed=True,writeCloseEvidence={'observedEnd':'2098-12-20T01:15:00Z','sourceMessageId':'Old-Student-Work'})
observe('本次刚发题，该段留有重启前的闭合尝试',fresh)
del state['activeAttempts'][d1_write]
""")
insert("                    original_ack = takeover_d1['投递回执'].pop(3)", """
# 有上一续段的题，本续段又开始，旧回执只有放行时刻。
old_format=copy.deepcopy(with_reading)
old_format['releases'][3]['at']=old_format['投递回执'][3].pop('acceptedAtUTC')
prior_clock=state['occupiedClock']
state['occupiedContinuationHistory']['1'].append(dict(clock=dict(prior_clock,closed=True),restartPolicy=policy))
state['occupiedClock']=dict(prior_clock,continuationSession=2,startedAtUTC='2099-01-02T04:10:00Z')
observe('跨相邻续段并沿用旧放行时刻',old_format)
state['occupiedContinuationHistory']['1'].pop()
state['occupiedClock']=prior_clock
""")
insert("            reading = dict(messageId='S6-Reading', text='S6 读题一\\nS6 读题二\\nS6 读题三', attachmentRefs=[])", """
observe('普通日题已投递未开始',inline_open)
state['currentStageId']=teach
observe('普通日题已投递，系统退到已完成的讲解',inline_open)
state['currentStageId']=write
# 前一活动只含一段，已完成。与含题讲解分属两项。
a0=dict(day=day,activityId='RV58-Prev-A',order=0,minutes=1,stages=[dict(stageId='RV58-Prev',kind='teach-demonstrate',minutes=1)])
registry['activities'].append(a0)
state['completedStages']['RV58-Prev']=fact()
state['currentStageId']='RV58-Prev'
observe('普通日题已投递，系统指在含题讲解之前的另一活动',inline_open)
state['currentStageId']=write
registry['activities'].pop()
del state['completedStages']['RV58-Prev']
""")
d={'__file__':str(fixture),'__name__':'rv58'}
exec(compile(code,str(fixture),'exec'),d)
with tempfile.TemporaryDirectory(prefix='运行-',dir=Path(__file__).parent) as path:
    d['main'](Path(path))
d['verify_registered_freezes']()
b=d['module']('开课简报.py','r58_reg')
reg=json.loads((root/b.REGISTRY).read_bytes())
owners={st['stageId']:(a['day'],a['activityId']) for a in reg['activities'] for st in a['stages']}
oracle={}
from collections import Counter
counts=Counter()
for task in reg['learningTasks']:
    for e in task.get('executionEvents') or [task]:
        w,f,c=(e.get(k+'StageId') for k in ('write','freeze','check'))
        if not (w and f): continue
        d0,a=owners[w]
        assert owners[f]==(d0,a) and c in owners
        oracle.setdefault((d0,a,f),set()).add(w)
        counts['执行' if e is not task else '顶层']+=1
        if owners[c]!=(d0,a): counts['异活动核答']+=1
        if d0==1: counts[('第1天', e is not task, w==f)]+=1
assert all(b.registered_freeze_writes(reg,*k)==v for k,v in oracle.items())
print('独立登记核算',len(oracle),counts)
```

</details>
