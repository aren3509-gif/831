"""完整候选集成；TEST虚拟UTC，只注入原remaining函数的公开时间参数。

材料门、原钱包、原稿身份、原start/finish/freeze、付费CHECK/覆盖/归档均未桩替。
模拟反馈和新稿只留内存，不构成学生真实作答、成绩或学习分钟。
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import copy
import hashlib
import importlib.util
import json

ROOT=Path(__file__).resolve().parents[4]
BATCH=ROOT/'方案/系统维护/20261116-第二轮复核修订'
RUN='方案/课堂执行/正式课堂运行证据R5.json';REG='方案/课堂执行/已审课堂活动登记R5.json';CFG='方案/30天任务配置.json'
modules={'r11_day_receipt':'R11日结只读回执.py','course_day_continuation':'课程日接续可信接线.py',
    'd1_feedback_supplement':'第1天原稿补核答可信接线.py','r11_conditional_depth':'R11条件深化可信接线.py'}
raw={rel:(ROOT/rel).read_bytes() for rel in (RUN,REG,CFG)}
candidate_raw={name:(BATCH/'候选'/filename).read_bytes() for name,filename in modules.items()}
real_spec=importlib.util.spec_from_file_location

def candidate_spec(name,path,*args,**kwargs):
    if name in modules:path=BATCH/'候选'/modules[name]
    return real_spec(name,path,*args,**kwargs)
importlib.util.spec_from_file_location=candidate_spec
try:
    spec=real_spec('full_second_review_gate',ROOT/'方案/课堂执行/课堂准入核验R5.py')
    g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
finally:importlib.util.spec_from_file_location=real_spec
spec=real_spec('full_second_review_feedback',BATCH/'候选/第1天原稿补核答可信接线.py')
h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
rt=g.recovery;reg=json.loads(raw[REG]);sealed=json.loads(raw[RUN]);checks=[]
assert sealed['occupiedClock']['closed'] and len(sealed['frozenDrafts'])==5
# A1仅使用已审历史附录，保原63封存正文；此追加也只在本测试副本。
a1=h.archive_a1(g.__dict__,reg,sealed) if not sealed.get('historicalFeedbackBindings') else copy.deepcopy(sealed)
base=datetime.now(timezone.utc)-timedelta(minutes=310)
virtual=[base]
original_remaining=rt.occupied_remaining_now
rt.occupied_remaining_now=lambda runtime,observed_at_utc=None: original_remaining(runtime,observed_at_utc or virtual[0].isoformat())
api=dict(g.__dict__)
api['check_request']=lambda registry,runtime,request:g.check_request(registry,dict(runtime,upgradeFullyAdmitted=True),request)
review=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=sealed['occupiedClock']['closedSHA256'],
    pendingWorkCarried=sealed['occupiedClock']['closeEvidence']['pendingWork'],sourceUserMessage='开始今天的课',liveMessageRef='TEST:VIRTUAL-OPEN',
    actualContinuationOpeningEvidence='TEST虚拟UTC开场，不是真实开课',remainingScheduleReview='TEST先四稿补核→B2→B3→原4—11')
run=g.continue_occupied_course_day(reg,a1,base.isoformat(),review)
sid='R5-FIRST:B2#ROUND#GUIDED-WRITE'
clean=next(m for m in reg['materials'] if m['stageId']==sid and m['audience']=='student')
req=dict(activityId=clean['activityId'],stageId=sid,materialId=clean['materialId'],audience='student',action='release')
initial_errors=api['check_request'](reg,run,req)
assert any('先对已冻结原稿补核答' in x for x in initial_errors),initial_errors
checks.append('四稿未补核时B2由新顺序门明确拦截')

budget_review=dict(actualUnspentUnreservedEvidence='TEST原钱包扣旧A1 0.270891及已有预约，不将计划余额称实测节余',
    reviewerEvidence='TEST对原登记和现有支付逐项核',downstreamAndRestReview='TEST保所有后继/必要短休/后日300',actualProblemEvidence='TEST四份旧冻稿待逐小问补核')
for index,tid in enumerate(h.QUESTIONS):
    task,draft=h.task_and_draft(g.__dict__,reg,run,tid)
    answer=next(m for m in reg['materials'] if m.get('stageId')==task['checkStageId'] and m.get('activityId')==task['costOwner'] and m.get('contentType')=='answer' and m.get('audience')=='teacher')
    check_id='TEST:INTEGRATED-SUPPLEMENT:'+str(index)
    begin=dict(taskId=tid,checkId=check_id,binding=h.frozen_binding(task,draft),materialId=answer['materialId'],plannedMinutes=3,
        beginEvidence=dict(sourceMessageId='TEST:SUPP-BEGIN:'+str(index),actualSourceInspection='TEST读取既存精确冻稿',feedbackScope=tid,noReteachingOrRewriting=True),budgetReview=budget_review)
    run=h.begin(g.__dict__,reg,run,begin)
    virtual[0]+=timedelta(minutes=2)
    run=rt.observe_occupied_time(run,virtual[0].isoformat(),'TEST:SUPP-WORK:'+str(index),'work','TEST模拟逐问核旧冻稿')
    feedback=dict(checkId=check_id,subquestionChecks=[dict(questionId=q,status=('incorrect' if n==0 else 'unanswered' if n==1 else 'correct'),
        draftEvidence='TEST旧稿准确位置:'+q,mathematicalReason='TEST逐问判读协议夹具，非真实学生评价') for n,q in enumerate(h.QUESTIONS[tid])],
        estimatedScoreRate=0.4,scoreBasis='teacher-estimate-not-official',lossReasons=['TEST模拟错漏原样保留'],
        sourceMessageId='TEST:SUPP-END:'+str(index),actualFeedbackEvidence='TEST只补核答与估计得分率/丢分原因，不重讲重写')
    run=h.finish(g.__dict__,reg,run,feedback)
    assert h.feedback_issues(g.__dict__,reg,run,task)==[]
    assert not run.get('supplementalFeedbackTimeDebts')
assert run['frozenDrafts']==sealed['frozenDrafts'] and run['completedStages']==sealed['completedStages']
assert api['check_request'](reg,run,req)==[]
checks.append('四稿经原钱包实付逐问补核后B2门放行；错漏不被改成全对，旧五稿/旧CHECK不动')
hashes={rel:hashlib.sha256(data).hexdigest() for rel,data in raw.items()}
receipt=g._r11_day_close_module.build(reg,run,hashes,g.__dict__)
assert len(receipt['pendingCandidates'])==58
checks.append('A1历史归档及四稿补核只消五个核答ID：原封存63仍保留，当前回执58')

# 所有补核已合法完成，故以下300分钟拦截必须来自时间门，不能被四稿门掩盖。
virtual[0]=base+timedelta(minutes=300)
run=rt.observe_occupied_time(run,virtual[0].isoformat(),'TEST:TO300','model-wait','TEST虚拟课堂等待计入300占用')
no_grant=api['check_request'](reg,run,req)
assert no_grant and any('当前上限已用尽' in e for e in no_grant) and not any('先对已冻结原稿补核答' in e for e in no_grant),no_grant
checks.append('先完成四稿后300用尽，B2确由时间门拒绝')

def grant(state,ref,minutes=30):
    c=state['occupiedClock']
    review=dict(sourceUserMessage='继续',userMessageAtUTC=virtual[0].isoformat(),liveMessageRef=ref,
        continuationSession=1,continuationStartedAtUTC=c['startedAtUTC'],previousClosedSHA256=c['continuationSourceClosedSHA256'],
        extraOccupiedMinutes=minutes,actualSourceInspection='TEST当次肯定原话/虚拟时间/出处，非真实用户证据')
    return g.grant_occupied_continuation_overtime(reg,state,virtual[0].isoformat(),review)
run=grant(run,'TEST:CURRENT-CONTINUE-1')
assert api['check_request'](reg,run,req)==[]
checks.append('当次肯定原话/时间/出处和session绑定授权后，同一真实B2材料门全通过')

# 原写作→计时→finish→freeze，非伪造前置或直接置完成。
task=g.resolve_learning_task_event(reg,run,'GUIDED:R5-FIRST:B2#ROUND',stage_id=sid)
run=g.start_trusted_learning_write(reg,run,task['taskId'],req,dict(sourceMessageId='TEST:B2-PROMPT',actualSourceInspection='TEST当前已审净题',observedStart=virtual[0].isoformat()),gate_check=api['check_request'])
virtual[0]+=timedelta(minutes=1)
run=rt.observe_occupied_time(run,virtual[0].isoformat(),'TEST:B2-WRITE','work','TEST模拟写稿1分，不是真实学生用时')
attempt=run['activeAttempts'][sid]['attemptId'];version='TEST:FULL-INTEGRATION-B2'
checkpoint=dict(activityId=task['costOwner'],stageId=sid,lastCorrectLine='TEST未核',helpLevel='guided',unfinishedActions='',draftVersionId=version,actualSnapshotEvidence='TEST模拟最终稿')
run=g.finish_trusted_learning_write(reg,run,task['taskId'],dict(attemptId=attempt,observationId='TEST:B2-WRITE',actualNetMinutes=1,actualTimerEvidence='TEST精确当前观察',actualWorkEvidence='TEST模拟写稿'),checkpoint)
assert not run.get('normalTimeDebt') and run['activeAttempts'][sid]['writeClosed'] and run.get('continuationAuthorizedWriteClosures')
text='TEST完整集成模拟B2最终稿，只测试准确稿/attempt/核答契约，不形成真实学习评价。'
message=dict(messageId='TEST:B2-FINAL-MSG',text=text)
intent=dict(intent='final',sourceMessageId=message['messageId'],quotedEvidence=text,completionBasis='completeResponseToAssignedSubmission',reason='TEST明确最终交稿')
draft=dict(frozen=True,draftVersionId=version,actualDraft=text,submittedAsFinal=True,intent='final',studentMessage=message,intentReview=intent)
draft['draftContentSHA256']=g.draft_content_sha256(draft)
draft['submissionBinding']=dict(sourceMessageId=message['messageId'],draftVersionId=version,draftContentSHA256=draft['draftContentSHA256'],actualSourceInspection='TEST精确稿绑定')
run=g.freeze_trusted_learning_draft(reg,run,task['taskId'],draft)
checks.append('300后经原start/observe/finish/freeze实际API收下TEST稿，阶段预算不变、原超额不抹')

answer=next(m for m in reg['materials'] if m['stageId']==task['checkStageId'] and m['contentType']=='answer' and not m.get('conditionalRecoveryOnly'))
release=dict(activityId=task['costOwner'],stageId=task['checkStageId'],materialId=answer['materialId'],audience='student',action='release')
# 将当次30分钟授权用至327，剩3分钟，原3分钟CHECK可合法开段。
virtual[0]=base+timedelta(minutes=327)
run=rt.observe_occupied_time(run,virtual[0].isoformat(),'TEST:TO327','model-wait','TEST虚拟课堂等待照计')
assert api['check_request'](reg,run,release)==[]
conditional=g._r11_conditional_module
run=conditional.begin_original_check(api,reg,run,release,dict(sourceMessageId='TEST:CHECK-BEGIN',actualSourceInspection='TEST当前B2已冻稿核答开段'))
virtual[0]=base+timedelta(minutes=329.9)
run=rt.observe_occupied_time(run,virtual[0].isoformat(),'TEST:CHECK-WORK','work','TEST逐输出核答工作2.9分钟')
virtual[0]=base+timedelta(minutes=330)
run=grant(run,'TEST:CURRENT-CONTINUE-2')
assert run['occupiedClock']['observations'][-1]['phase']=='other'
check_input=copy.deepcopy(run)
frozen=run['frozenDrafts'][task['freezeMilestoneId']]
fingerprint=frozen['draftContentSHA256']
evidence=dict(learningTaskId=task['taskId'],attemptId=attempt,draftVersionId=version,draftContentSHA256=fingerprint,
    actualDraft=text,attachmentRefs=[],identity='assisted',helpLevel='guided',teacherCheckEvidence='TEST逐输出完整核答协议夹具，非真实评价',
    outputKeys=task['outputKeys'],outputChecks=[dict(outputKey=key,status='correct',draftEvidence='TEST稿位置:'+key,
        mathematicalReason='TEST数学判读载荷，只验证逐稿/逐输出绑定流程',sourceDraftVersionId=version,sourceDraftContentSHA256=fingerprint) for key in task['outputKeys']],
    outcome='correct',resultScope='attempt-only')
assessment=dict(activityId=task['costOwner'],stageId=task['checkStageId'],materialId=answer['materialId'],audience='teacher',action='recordAssessment',studentMessage=message,intentReview=intent,evidence=evidence)
check_cp=dict(sourceMessageId='TEST:CHECK-END',actualEvidence='TEST完整逐输出核答+准确稿+真实占用绑定')
run=conditional.finish_original_check(api,reg,run,[assessment],check_cp)
assert not run.get('normalTimeDebt') and not run.get('originalCheckActiveExecution')
assert run['completedStages'][task['checkStageId']]['complete'] and run.get('originalAssessmentArchive')
assert run['stageSpentNetMinutes'][task['checkStageId']]==3
assert run['occupiedClock']['occupiedMinutes']==330 and run['occupiedClock']['overrunMinutes']==30
proof=run['completedStages'][task['checkStageId']]['actualEvidence']
assert len(proof['clockObservationIds'])==2 and any(oid.startswith('OBS:CONTINUATION-GRANT:') for oid in proof['clockObservationIds'])
checks.append('真正付费CHECK原begin/observe/finish完成：含精确当次grant-other 0.1分照付，总3分不超阶段预算，330分超额保真')
checks.append('原逐请求准入、同稿输出覆盖、完成登记及archive_original_assessment均实际执行，不只答案释放')

# 任意other、纯等待、缺输出、超阶段预算仍由原门拒绝或保债。
def check_reject(label,state,requests):
    try:conditional.finish_original_check(api,reg,state,requests,check_cp)
    except ValueError:checks.append(label)
    else:raise AssertionError('未拒绝：'+label)
bad=copy.deepcopy(check_input)
last=bad['occupiedClock']['observations'][-1];last['observationId']='TEST:ARBITRARY-OTHER';last['evidence']='TEST无当前grant绑定';last['factSHA256']=rt.object_sha({k:v for k,v in last.items() if k!='factSHA256'})
# 删除原grant记录后时钟仍有合法一期grant30，clock当前330恰到上限，剩余身份检查能查任意other。
bad['continuationOvertimeGrants']=bad['continuationOvertimeGrants'][:1]
check_reject('无精确当次授权匹配的任意other仍拒绝',bad,[assessment])
bad=copy.deepcopy(check_input)
work=next(o for o in bad['occupiedClock']['observations'] if o['observationId']=='TEST:CHECK-WORK');work['phase']='model-wait';work['factSHA256']=rt.object_sha({k:v for k,v in work.items() if k!='factSHA256'})
check_reject('纯等待+授权消息无实际核答工作仍拒绝',bad,[assessment])
bad_assessment=copy.deepcopy(assessment);bad_assessment['evidence']['outputChecks']=[]
check_reject('缺完整逐输出核答仍拒绝',check_input,[bad_assessment])
bad=copy.deepcopy(check_input)
virtual[0]=base+timedelta(minutes=330.1)
bad=rt.observe_occupied_time(bad,virtual[0].isoformat(),'TEST:CHECK-OVER-BUDGET','work','TEST实际CHECK额外0.1分钟，形成3.1分阶段超耗')
# 原检查先保stage超额债，不因当前授权免除；未伪造既存阶段耗时。
with_debt=conditional.finish_original_check(api,reg,bad,[assessment],check_cp)
assert with_debt.get('normalTimeDebt') and task['checkStageId'] not in with_debt.get('completedStages',{})
assert abs(with_debt['stageSpentNetMinutes'][task['checkStageId']]-3.1)<1e-7
checks.append('真实CHECK阶段超耗仍保normalTimeDebt，不被日继续授权豁免')
assert run['occupiedContinuationHistory']['1'][0]['clock']==sealed['occupiedClock']
assert not run.get('formalResults')
for rel,data in raw.items():assert (ROOT/rel).read_bytes()==data,rel
for name,data in candidate_raw.items():assert (BATCH/'候选'/modules[name]).read_bytes()==data,name
rt.occupied_remaining_now=original_remaining
print(json.dumps(dict(passed=True,scope='完整候选+原API的TEST虚拟UTC集成；无正式课堂/作答/成绩/分钟写入',
    timeInjection='仅原occupied_remaining_now公开observed_at_utc参数；材料门、钱包、稿件、逐输出、CHECK及归档未桩替',
    checks=checks,pendingAfterA1AndFour=58,noGrantB2Errors=no_grant,
    paidCheckActuallyFinished=True,answerReleaseOnlyIsNotClaimedAsPaidCheck=True,
    currentGrantOtherCountedMinutes=0.1,paidCheckOccupiedMinutes=3,paidCheckWorkMinutes=2.9,
    totalContinuationOccupiedMinutes=330,overrunMinutes=30,officialFilesUnchanged=True,
    candidateHashes={modules[name]:hashlib.sha256(data).hexdigest() for name,data in candidate_raw.items()}),ensure_ascii=False,indent=2))
