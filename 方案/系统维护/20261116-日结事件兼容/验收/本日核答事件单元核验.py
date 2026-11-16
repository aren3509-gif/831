"""只读候选核验。所有完成/错误测试为TEST夹具，未写正式登记或运行账。

真实63未完状态取正式封存快照；完成分支通过原freeze和原稿/核答校验器，
不桩替这些身份检查。夹具不构成未来课堂事实，也不授学习结果。
"""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json

ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
RUN='方案/课堂执行/正式课堂运行证据R5.json'
REG='方案/课堂执行/已审课堂活动登记R5.json'
CFG='方案/30天任务配置.json'
CANDIDATE='方案/系统维护/20261116-日结事件兼容/候选/R11日结只读回执.py'
def load(name,path):
    s=importlib.util.spec_from_file_location(name,ROOT/path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

g=load('test_event_gate','方案/课堂执行/课堂准入核验R5.py')
before=load('test_event_before','方案/系统维护/20261116-日结事件兼容/候选/改前R11日结只读回执.py')
after=load('test_event_after',CANDIDATE)
raw={p:(ROOT/p).read_bytes() for p in (RUN,REG,CFG)}
reg=json.loads(raw[REG]);runtime=json.loads(raw[RUN]);api=g.__dict__
assert runtime['occupiedClock']['closed']
view=copy.deepcopy(runtime);view['occupiedClock'].pop('closed',None);view['occupiedClock'].pop('closedSHA256',None)
hashes={p:hashlib.sha256(data).hexdigest() for p,data in raw.items()}
b=before.build(reg,view,hashes,api);a=after.build(reg,view,hashes,api)
bids={r['id'] for r in b['pendingCandidates']};aids={r['id'] for r in a['pendingCandidates']}
assert len(bids)==len(aids)==63 and bids==aids
affected={'R5-SAFE-MONEY-MIXED-RATIOS','R5-FOUNDATION:A0-T1','R5-FOUNDATION:A0-GUIDE','R5-FOUNDATION:A0-PRICE','R5-FOUNDATION:A0-T4'}
byid={r['id']:r for r in a['pendingCandidates']}
old={r['id']:r for r in b['pendingCandidates']}
changed=[key for key in bids if byid[key]!=old[key]]
assert set(changed)=={'ASSESSMENT:'+k for k in affected},changed
resolved,current,issues=after.resolve_day_feedback_tasks(reg,view,api)
assert not issues,issues
for tid in affected:
    row=byid['ASSESSMENT:'+tid]
    assert row['reference']==resolved[tid]['checkStageId']
    assert not any("'checkStageId'" in s or "'freezeMilestoneId'" in s for s in row['reason'])
checks=['正式封存63ID原样保留，仅五项当前原因/引用变为合法原事件','候选不改真实封存、登记或运行事实']

# TEST单元夹具：准确原任务、原事件、原freeze接口、原逐稿/逐输出核验。
# 不伪造正式前置；下列字段只在内存副本中构造，用于测试读回协议。
def complete_fixture(tid,day=1):
    run=copy.deepcopy(view);run['day']=day
    tasks,_,problems=after.resolve_day_feedback_tasks(reg,run,api)
    assert tid not in problems,problems
    task=tasks[tid]
    sid=task['writeStageId'];ver='TEST:EVENT:'+tid+':DAY'+str(day)
    run['currentStageId']=task['freezeStageId']
    run.setdefault('activeAttempts',{})[sid]=dict(attemptId=ver+':ATTEMPT',writeClosed=True,
        activityId=task['costOwner'],writeStageId=sid,sourceConfigSHA256=reg['sourceConfigSHA256'],
        startedEvidence=dict(sourceMessageId='TEST:START',actualSourceInspection='TEST协议单元夹具'),
        writeCloseEvidence=dict(draftVersionId=ver,actualSnapshotEvidence='TEST内存稿，非学生真实作答'))
    text='TEST单元夹具最终稿：'+','.join(task['outputKeys'])+'；不构成真实学习事实。'
    msg=dict(messageId=ver+':MSG',text=text)
    intent=dict(intent='final',sourceMessageId=msg['messageId'],quotedEvidence=text,
        completionBasis='completeResponseToAssignedSubmission',reason='TEST夹具明确最终交稿')
    draft=dict(frozen=True,draftVersionId=ver,actualDraft=text,submittedAsFinal=True,intent='final',studentMessage=msg,intentReview=intent)
    draft['draftContentSHA256']=g.draft_content_sha256(draft)
    draft['submissionBinding']=dict(sourceMessageId=msg['messageId'],draftVersionId=ver,
        draftContentSHA256=draft['draftContentSHA256'],actualSourceInspection='TEST内存精确原稿')
    run=g.freeze_trusted_learning_draft(reg,run,tid,draft)
    frozen=run['frozenDrafts'][task['freezeMilestoneId']]
    answer=next(m for m in reg['materials'] if m['stageId']==task['checkStageId'] and m['contentType']=='answer' and not m.get('conditionalRecoveryOnly'))
    evidence=dict(learningTaskId=tid,attemptId=frozen['taskBinding']['attemptId'],draftVersionId=ver,
        draftContentSHA256=frozen['draftContentSHA256'],actualDraft=text,attachmentRefs=[],
        outputKeys=task['outputKeys'],outputChecks=[dict(outputKey=key,status='correct',draftEvidence='TEST内存稿'+key,
            mathematicalReason='TEST已核本输出所需条件和关系；仅测协议，不授真实正确',
            sourceDraftVersionId=ver,sourceDraftContentSHA256=frozen['draftContentSHA256']) for key in task['outputKeys']],
        helpLevel='guided',identity='assisted',outcome='correct',resultScope='attempt-only')
    assessment=dict(activityId=task['costOwner'],stageId=task['checkStageId'],materialId=answer['materialId'],
        action='recordAssessment',audience='teacher',studentMessage=msg,intentReview=intent,evidence=evidence)
    run['completedStages'][task['checkStageId']]=dict(complete=True,formal=True,actualCompletionDay=day,
        actualEvidence=dict(actualAssessment=assessment,fixture='TEST非正式记录'))
    return run,task

for tid in sorted(affected):
    fixture,task=complete_fixture(tid)
    found=after.task_feedback_issues(reg,fixture,task,api,g.current_multigoal_specs(reg))
    assert found==[],(tid,found)
    # 读回只核引用，无写入或自动授证。
    snapshot=copy.deepcopy(fixture)
    assert after.task_feedback_issues(reg,fixture,task,api,g.current_multigoal_specs(reg))==[]
    assert fixture==snapshot and not fixture.get('formalResults')
    wrong=copy.deepcopy(fixture)
    assessment=wrong['completedStages'][task['checkStageId']]['actualEvidence']['actualAssessment']
    assessment['evidence']['outputChecks'][0]['status']='incorrect';assessment['evidence']['outcome']='incorrect'
    assert after.task_feedback_issues(reg,wrong,task,api,g.current_multigoal_specs(reg))
    missing=copy.deepcopy(fixture);missing['frozenDrafts'].pop(task['freezeMilestoneId'])
    assert after.task_feedback_issues(reg,missing,task,api,g.current_multigoal_specs(reg))
    missing=copy.deepcopy(fixture);missing['completedStages'][task['checkStageId']]['actualEvidence']={}
    assert after.task_feedback_issues(reg,missing,task,api,g.current_multigoal_specs(reg))
checks.append('五合同经原freeze及原身份核验后可清；错稿、缺稿、缺核答均保欠项；无自动授证')

# 第11天同一A0-T1必须取当日ASSESS事件，不能漏报或借第1天稿。
run11=copy.deepcopy(view);run11['day']=11
r11,ids11,err11=after.resolve_day_feedback_tasks(reg,run11,api)
tid='R5-FOUNDATION:A0-T1'
assert tid in ids11 and r11[tid]['checkStageId']=='ASSESS:W-A01-L09#CHECK'
assert r11[tid]['costOwner']=='ASSESS:W-A01-L09' and r11[tid]['plannedDay']==11
actual11,task11=complete_fixture(tid,11)
assert after.task_feedback_issues(reg,actual11,task11,api,g.current_multigoal_specs(reg))==[]
actual1,task1=complete_fixture(tid,1)
actual1['day']=11
assert after.task_feedback_issues(reg,actual1,task11,api,g.current_multigoal_specs(reg))
checks.append('A0-T1第11天选ASSESS事件，真实第1天稿不能充第11天稿')

# 缺本日事件、多本日事件都不能静默消欠项。
for mode in ('missing','duplicate'):
    changed_reg=copy.deepcopy(reg)
    target=next(t for t in changed_reg['learningTasks'] if t['taskId']=='R5-FOUNDATION:A0-GUIDE')
    if mode=='missing':target['executionEvents'][0]['plannedDay']=2;target['executionEvents'][0]['plannedCheckDay']=2
    else:target['executionEvents'].append(copy.deepcopy(target['executionEvents'][0]))
    result=after.build(changed_reg,view,hashes,api)
    ids={row['id'] for row in result['pendingCandidates']}
    assert ids==aids
    item=next(row for row in result['pendingCandidates'] if row['id']=='ASSESSMENT:R5-FOUNDATION:A0-GUIDE')
    assert item['reason'] and any('事件' in s for s in item['reason'])
changed_reg=copy.deepcopy(reg)
target=next(t for t in changed_reg['learningTasks'] if t['taskId']=='R5-FOUNDATION:A0-T1')
target.pop('executionEvents')
_,still_current,missing_event_issues=after.resolve_day_feedback_tasks(changed_reg,run11,api)
assert 'R5-FOUNDATION:A0-T1' in still_current and missing_event_issues.get('R5-FOUNDATION:A0-T1')
checks.append('本日事件缺失或重复仍63ID，不因异常消欠项')
for p,data in raw.items():assert (ROOT/p).read_bytes()==data,p
assert runtime['occupiedClock']['closeEvidence']['pendingWork']==json.loads(raw[RUN])['occupiedClock']['closeEvidence']['pendingWork']
print(json.dumps(dict(passed=True,scope='只读候选与TEST单元fixture；非未来课堂事实',checks=checks,
    currentPendingCount=63,currentPendingIdsUnchanged=True,changedCurrentRows=sorted(changed),
    sealedSnapshotUnchanged=True,candidateSHA256=hashlib.sha256((ROOT/CANDIDATE).read_bytes()).hexdigest()),ensure_ascii=False,indent=2))
