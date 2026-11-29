# S6 九稿独立复审

审查者 gpt-rv-0063。**程序复审结论为须改。** 第 58 审的 18 个观察全部达到修订预期。第九稿仍会在已经送达一道独立题或尚未证实送达小结时提示「按封存清单取下一份」，还会因正常归档而读错或找不到历史读题所用的冻结稿。

对象为隔离检出 `/workspace/scratch/831-S6-9`，基线 `d9bea1913d41176c94dc217d6dd596b3b006b14c`。总体补丁 SHA-256 为 `6256771cf612e0796d5933c6bb1490ac1d0035d257864d287353efda80b609fb`。反向试装检查和 `git diff --check` 均通过。三文件 SHA-256 与九稿交付相符。原需求见《预防清单.md》第 41 行，学习事件、系统状态、简报选段、待提交作业须对齐，漏一处能报。所有新增观察均调用隔离候选的简报生成、R11 回执生成、开课前后检共用的 `checked_brief_code` 及成功时的接手报告。正式的开课入口在《发送闸门.py》第 7474–7476 行先走这条校验。

## 独发题放行的阶段漏一处，接手动作改变

第 2 天单发净题，尚未开作答计时，原教师头、原正文摘要、编号、实收及运行账作答段 W 都保留。完整输入 Q1 在 W 等学生。Q2 只删放行行的「阶段」，现场简报及接手报告仍均选 W，但下一步变成「按封存清单取下一份」，校验通过。第 1629 行把缺阶段的净题当成零个题面，第 3670 行不会再把这一行登记为待答。修订应报告该条独发题的来源缺项，保留无题普通讲解入口。

## 学生继续凭据或小结实收缺失，仍提示取下一份

在甲型原题、实际收稿和核答记录上，沿仓库原接口生成已支持的旧版小结继续绑定。它保留原正文、后继核答、当次学生原话和小结信封。原程序 `check_summary_continuation_record` 成功核回小结与实收；这是带原继续凭据的既有格式。该处两种学生动作分别有独立对照。

| 观察 | 单项变化 | 实际校验及动作 |
| --- | --- | --- |
| C1 | 核答已送达，尚无小结 | 等学生说「继续」 |
| C2 | 当次继续、已放行小结、实收俱全 | 通过，取下一份 |
| C3 | 把原话改为「先别继续」，仍留存原凭据 | 拒绝 |
| C4 | 只删小结放行上的继续凭据，实收仍明载其原 SHA-256 | 通过，取下一份 |
| C5 | 保留原继续凭据及小结放行，仅删末条小结的实际投递回执 | 通过，取下一份 |

C5 还经原 `remote_session` 检查，隔离日志的放行行与会话完全一致。远端放行在投递之前，当末条只有放行记录时，这两个状态要分开。第 3655–3661 行按现存回执长度截取放行行，第 7194–7205 行根据后续放行的类型跳过「等继续」。第 2941 行只从放行行上存在继续凭据的方向核验绑定，遗漏了回执上独立留存的摘要和原课段信息。应按对应历史版本验证已经触发动作变化的那一条小结及实收；线索矛盾或缺件时暂缓。依据为《发送闸门/说明.md》第 24 行及同一程序第 8295–8315 行的原版本小结重放规则。无需给早期确实没有本项协议的记录虚补新字段。

## 历史读题取错冻结版本

F1 在第 1 天第 5 条读题用「冻结稿＋键」引用版本甲。教师原稿及完整哈希仍在，放行前运行账快照按其真实字节 SHA-256 存档。原稿位于当前冻结表时正常通过。F2 把同一份甲移入 `frozenDraftHistory`，保留原快照、原键、原尝试和版本。程序报「缺可读的学生原答」并暂缓。F3 在同一键登记新尝试的乙版本，程序重新通过。以不改变返回值的观察函数记录实际读取结果，简报和校验两次均读到乙的「另一个版本，被替换的字」，原学生甲写的是「甲甲甲／乙乙乙／丙丙丙」。

旧稿归档并移出当前冻结表是《课堂准入核验R5.py》第 1225–1236 行现行可信重做事务的操作。第 6861–6865 行只在当前运行账解析旧引用，且在读取原快照之前结束。应从该次读题的留存快照确认原始冻结身份，再按原键、尝试、版本及原件核回。第 58 审中彻底失去来源的负例仍应拒绝。这个结果只涉及已明示在原件上的版本，未借用对未知学生消息的猜测。

## 读题早于题面、放行位于两续段封存空档

T1 同一重启题 01:01:59 放行、01:02 实收，读题 01:03 放行、01:03:02 实收。其三行由原 `read_guided_reading` 生成，原学生事件、放行前快照、原独审摘要均保留，正常接在 W。T2 只将读题行的放行及实收分别提前到 00:54、00:55，比 01:00 开场和它所引用的题面都早；仍通过并报告已经核对题面。第 6852–6909 行重核绑定，未对照读题本条的时刻与所引题面实收。

T3 在同一重启政策下，第一续段 1 月 1 日 03:00 封存，第二续段 1 月 2 日 04:10 开始，合法沿用第一段已经收到的题，正常通过。T4 原放行编号及快照归第一段，却把题面和读题的放行、实收依次放在 1 月 1 日 08:00 至 08:05:01 的封存空档，同样通过。第 6838–6846 行只比较同轮最初的起点。核验应利用已有的各段开封边界和题面编号，不应丢弃确实在上一续段实收的合法题面。这两个样本均有相隔数分钟或数小时的明确反证。

## 回归与现场边界

- 重新运行已登记的 107 个候选组合及 421 个实际写作日、活动、冻结段映射。第 58 审原脚本只替换候选根路径，18 项逐条重放。8 个应通过的样本都选到写作段、定位第 2 段、等学生作答，10 个缺件或矛盾样本全部拦截。覆盖同题与另发异题、普通日退回更早活动、紧邻讲解与写作、同段旧完成／原闭合尝试、跨续段旧回执、三个原读题摘要以及学生事件。按登记逐个反算 412 个顶层项和 9 个执行事件，其中 4 个核答归另一活动。自检为 2814 条已确认、151 条回归全部符合预期。
- 仓库原真实记录直接生成的只读简报仍定位第 1 天 `TEACH:W-M01-L01` 第 11 段、B2 跟写。实际运行账、原 R11、现场简报和接手报告共用校验通过，三处均为 `R5-FIRST:B2#ROUND#GUIDED-WRITE`，原闸门会话放行数为 0。以上新故障是程序层在隔离适配输入下的实测，本次没有开正式课、领取授课权、运行可信开课事务或向远端发题。
- 普通用户正式宿主下的真实开课前检、可信事务与后检、换端读回，以及不知道学生消息号时能发现或排除最新作答，均保留现场验收状态。未以特权账户、候选模拟、既有远端提交或 GitHub 检查替代当前候选现场验收。

## 复验

独审脚本仅在临时目录写合成材料。候选源码取自上方校准过的隔离目录。18 项旧审可从第 58 审报告附件重建，将候选路径改为九稿路径即可。

```bash
cd /workspace/scratch/831-S6-9
git apply --check --reverse .git/S6-9/S6-九稿-总体.patch
python3 -I -B 发送闸门.py 自检
python3 -I -B 发送闸门/停点一致性回归.py
python3 -I -B 开课简报.py
python3 -I -B /tmp/831-s6-gpt-rv-0063/verify58.py
python3 -I -B /tmp/831-s6-gpt-rv-0063/独审.py
```

<details><summary>独立 14 项观察脚本，保存成可写目录中的 独审.py 即可复验</summary>

```python
from pathlib import Path
from textwrap import indent, dedent
from tempfile import TemporaryDirectory
import json
root=Path('/workspace/scratch/831-S6-9')
fixture=root/'发送闸门/停点一致性回归.py'
code=fixture.read_text()
def insert(marker, source):
    global code
    assert code.count(marker)==1
    pad=marker[:len(marker)-len(marker.lstrip())]
    code=code.replace(marker,indent(dedent(source).strip()+'\n',pad)+marker)
insert("    marker = '\\n## 八、接手报告（必须照做）\\n'",r"""
def observe(key,s):
    text=render(s)
    try:
        rec=get_receipt()
        code,position=gate.checked_brief_code(text,state,rec,s)
        plan=position['plan']
        row=dict(accepted=True,current=rec['currentStageId'],plan=plan[2]['stageId'] if plan else None,stop=position['stop'],next=position['next'],report=gate.handover_report(s,position,code))
    except gate.GateError as exc:
        row=dict(accepted=False,error=str(exc),deferred='暂缓定位' in text)
    print('RV63',json.dumps(dict(key=key,**row),ensure_ascii=False))
def snap(row, snapshot):
    raw=json.dumps(snapshot,ensure_ascii=False).encode()
    digest=gate.sha_bytes(raw)
    name='rv63-'+digest+'.json'
    (root/name).write_bytes(raw)
    row.update(运行账快照=name,放行前={'runtimeSHA256':digest})
""")
insert('                    current_output = render(with_reading)', r"""
# 冻结键相同的旧读题在原始版本上发生。时点快照保存原稿、原教师头和正文保留。
fkey=restart_task['freezeMilestoneId']
orig={'frozen':True,'actualDraft':'甲甲甲\n乙乙乙\n丙丙丙','taskBinding':dict(activityId=restart_activity,attemptId='原稿尝试',learningTaskId=restart_task['taskId'],writeStageId=d1_write,checkStageId=d1_check),'draftVersionId':'冻结版甲'}
state['frozenDrafts']={fkey:orig}
old_runtime['frozenDrafts']={fkey:copy.deepcopy(orig)}
legacy=copy.deepcopy(with_reading)
rr=legacy['releases'][4]
rr.pop('读题依据')
ref='冻结稿 '+fkey
body='合成读题核对'
raw_read=f'---\n类型：读题核对\n阶段：{d1_write}\n学生原答：{ref}\n---\n'+body
(root/'冻结稿读题.md').write_text(raw_read)
rr.update(学生原答=ref,草稿='冻结稿读题.md',草稿SHA256=gate.sha_text(raw_read),正文SHA256=gate.sha_text(body))
snap(rr,state)
observe('F1-原时点读同冻结稿键',legacy)
state['frozenDraftHistory']={fkey:[state['frozenDrafts'].pop(fkey)]}
observe('F2-按正规重做协议转存不可改历史，原快照及版本都在',legacy)
diff=dict(copy.deepcopy(orig),actualDraft='另一个版本，被替换的字',draftVersionId='冻结版乙')
diff['taskBinding']['attemptId']='另一尝试'
state['frozenDrafts'][fkey]=diff
old_runtime['frozenDrafts'][fkey]=copy.deepcopy(diff)
old_runtime['frozenDraftHistory']=copy.deepcopy(state['frozenDraftHistory'])
actual_reads=[]
original_resolve=gate.resolve_student_answer
def capture_ref(ref,rt,stage):
    result=original_resolve(ref,rt,stage)
    actual_reads.append(result[0])
    return result
with patch.object(gate,'resolve_student_answer',capture_ref):
    observe('F3-同键另有乙版本，甲仍在放行前快照和不可改历史',legacy)
assert actual_reads and all(text==diff['actualDraft'] for text in actual_reads),actual_reads
print('F3实际所读正文',actual_reads, '原版正文',orig['actualDraft'])

del state['frozenDraftHistory'],state['frozenDrafts'],old_runtime['frozenDraftHistory'],old_runtime['frozenDrafts']
# 原正常读题主流程签发 rd；独审已绑定其摘要，问题与读题各有实收。
timed=copy.deepcopy(with_reading)
timed['releases'][3]['at']='2099-01-01T01:01:59Z'
tr=timed['releases'][4]
snap(tr,state)
tr.update(学生原答='学生事件 '+reading['messageId'],审查=[{'读题依据SHA256':gate.evidence.digest(rd)}],at='2099-01-01T01:03:00Z')
timed['投递回执'][4]['acceptedAtUTC']='2099-01-01T01:03:02Z'
observe('T1-同一题面与读题正常先后',timed)
early=copy.deepcopy(timed)
early['releases'][4]['at']='2099-01-01T00:54:00Z'
early['投递回执'][4]['acceptedAtUTC']='2099-01-01T00:55:00Z'
observe('T2-读题放行且实收早于本轮开场和被引题面的发送',early)
# 两个真实形状的续段，每段有独立开场；第二段的上一段回执继续有效。
first_clock=state['occupiedClock']
presnap=copy.deepcopy(state)
prior=dict(first_clock,closed=True,lastObservedAtUTC='2099-01-01T03:00:00Z')
state['occupiedContinuationHistory']['1'].append(dict(clock=prior,restartPolicy=policy))
state['occupiedClock']=dict(first_clock,continuationSession=2,startedAtUTC='2099-01-02T04:10:00Z')
observe('T3-合法沿用第一段已发送的题',timed)
between=copy.deepcopy(timed)
snap(between['releases'][3],presnap)
between['segments']=[{'开始前放行数':0,'宿主开课事件':'RV63-第一段','端':'GPT'},{'开始前放行数':5,'宿主开课事件':'RV63-第二段','端':'Claude'}]
between['releases'][3]['at']='2099-01-01T08:00:00Z'
between['投递回执'][3]['acceptedAtUTC']='2099-01-01T08:00:01Z'
between['releases'][4]['at']='2099-01-01T08:05:00Z'
between['投递回执'][4]['acceptedAtUTC']='2099-01-01T08:05:01Z'
observe('T4-题面及读题的原放行和实收均落在两段封存空档',between)
state['occupiedContinuationHistory']['1'].pop()
state['occupiedClock']=first_clock
""")
insert("            prior_stage = 'S6-EARLIER'",r"""
# 历史支持单发题，实际日和放行号的消息指纹正常，原稿带有作答阶段。
raw_q='---\n类型：净题\n阶段：'+write+'\n来源：S6-净题\n---\nS6 仍待作答。'
(root/'独发原题.md').write_text(raw_q)
single=session(dict(question(),草稿='独发原题.md',草稿SHA256=gate.sha_text(raw_q),正文SHA256=gate.sha_text('S6 仍待作答。')))
observe('Q1-历史独发题已送达未开计时',single)
split=copy.deepcopy(single)
del split['releases'][0]['阶段']
observe('Q2-只删独发题放行的阶段，原教师头仍存',split)
""")
insert("            verify('甲型已核且完成小结，旧题无须重新等待',",r"""
# 用原程序生产 binding，并用原 check_summary_continuation_record 核对同条小结及实收。
lecture_row=dict(inline,端='GPT',课段={'id':'RV63-课段','role':'body','complete':True})
checked_row=dict(feedback,端='GPT')
part=session(lecture_row,dict(inline_received,M=2),checked_row)
part['segments']=[{'开始前放行数':0,'宿主开课事件':'RV63-开场','端':'GPT'}]
part['投递回执'][0]['acceptedAtUTC']='2099-01-02T01:10:00Z'
part['投递回执'][2]['acceptedAtUTC']='2099-01-02T01:20:00Z'
release=gate.summary_release_identity(checked_row,part['投递回执'][2])

closure=other_release(4,'小结',check,端='GPT',来源='RV63-小结',草稿SHA256=gate.sha_text('小结原稿'),正文SHA256=gate.sha_text('小结正文'),课段={'id':'RV63-课段','role':'closing','bodyRelease':1})
binding=gate.summary_continuation_binding(part,'GPT',check,closure['来源'],closure['草稿SHA256'],closure['正文SHA256'],closure['投递SHA256'],'RV63-继续',lecture_row,{'followingAssessments':[{'release':release,'frozen':[gate.binding_fields(ident)]}]},require_handoff_boundary=False)
smsg={'role':'student','messageId':'RV63-继续','text':'继续','attachmentRefs':[],'acceptedAtUTC':'2099-01-02T01:21:00Z'}
sp=dict(binding=binding,studentMessage=smsg,evidenceId='RV63-消息记录')
closure['小结继续凭据']=sp
whole=copy.deepcopy(part)
whole['releases'].append(closure)
ack=dict(messageId='S6-M2-4',payloadSHA256=closure['投递SHA256'],acceptedAtUTC='2099-01-02T01:22:00Z',summaryContinuationSHA256=gate.evidence.digest(sp))
whole['投递回执'].append(ack)
assert gate.check_summary_continuation_record(closure,ack)==sp
observe('C1-已核答尚无小结，等学生继续',part)
observe('C2-确认及已送达小结齐全',whole)
bad=copy.deepcopy(whole)
bad['releases'][-1]['小结继续凭据']['studentMessage']['text']='先别继续'
observe('C3-原话被改且仍有凭据',bad)
bad=copy.deepcopy(whole)
del bad['releases'][-1]['小结继续凭据']
observe('C4-仅删小结继续凭据，实收仍绑定其原摘要',bad)
bad=copy.deepcopy(whole)
bad['投递回执'].pop()
with patch.object(gate.evidence,'Ledger',lambda _:remote_adapter(bad['releases'])):
    gate.remote_session(bad)
observe('C5-原小结放行在只读日志，单删末条小结实收',bad)
""")
d={'__file__':str(fixture),'__name__':'rv63'}
exec(compile(code,str(fixture),'exec'),d)
with TemporaryDirectory(dir=Path(__file__).parent) as tmp:
    d['main'](Path(tmp))
```
</details>
