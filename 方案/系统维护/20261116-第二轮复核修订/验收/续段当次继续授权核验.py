"""问题2候选运行核验；新开场/继续消息均为TEST，不写正式课堂事实。"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import copy
import hashlib
import importlib.util
import json
import tempfile

ROOT=Path(__file__).resolve().parents[4]
RUN='方案/课堂执行/正式课堂运行证据R5.json';REG='方案/课堂执行/已审课堂活动登记R5.json';CFG='方案/30天任务配置.json'
MODULE='方案/课堂执行/课程日接续可信接线.py'
CANDIDATE='方案/系统维护/20261116-第二轮复核修订/候选/课程日接续可信接线.py'
raw={p:(ROOT/p).read_bytes() for p in (RUN,REG,CFG,MODULE)}
real_spec=importlib.util.spec_from_file_location

def candidate_spec(name,path,*args,**kwargs):
    if name=='course_day_continuation' and Path(path).name=='课程日接续可信接线.py':path=ROOT/CANDIDATE
    return real_spec(name,path,*args,**kwargs)
importlib.util.spec_from_file_location=candidate_spec
try:
    spec=real_spec('overtime_candidate_gate',ROOT/'方案/课堂执行/课堂准入核验R5.py')
    g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
finally:importlib.util.spec_from_file_location=real_spec
rt=g.recovery;reg=json.loads(raw[REG]);sealed=json.loads(raw[RUN])
assert sealed['occupiedClock']['closed'] and len(sealed['frozenDrafts'])==5
now=datetime.now(timezone.utc)
start=(now-timedelta(minutes=300,seconds=2)).isoformat();at300=(now-timedelta(seconds=2)).isoformat()
review=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=sealed['occupiedClock']['closedSHA256'],
    pendingWorkCarried=sealed['occupiedClock']['closeEvidence']['pendingWork'],sourceUserMessage='开始今天的课',
    liveMessageRef='TEST:续课开场',actualContinuationOpeningEvidence='TEST内存续课',remainingScheduleReview='TEST不挤占后日300')
x=g.continue_occupied_course_day(reg,sealed,start,review)
x=rt.observe_occupied_time(x,at300,'TEST:300','work','TEST累计300分钟，非真实学生用时')
sid='R5-FIRST:B2#ROUND#GUIDED-WRITE';mat=next(m for m in reg['materials'] if m['stageId']==sid and m['audience']=='student')
req=dict(activityId=mat['activityId'],stageId=sid,materialId=mat['materialId'],audience='student',action='release')
def request_errors(run):return g.check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
blocked=request_errors(x)
assert blocked and rt.user_overtime_grant_minutes(x)==0
# 原11-11旧授时即使有正分钟也不能增加本续段上限。
oldgrant=copy.deepcopy(x)
oldgrant.setdefault('userOvertimeGrants',[]).append(dict(day=1,extraOccupiedMinutes=120,sourceUserMessage='继续',
    liveMessageRef='TEST:旧原日',grantedAtUTC='2026-11-11T14:01:00+00:00',occupiedMinutesAtGrant=302))
assert rt.user_overtime_grant_minutes(oldgrant)==0 and request_errors(oldgrant)
obs=(now-timedelta(seconds=0.5)).isoformat();msg=(now-timedelta(seconds=1)).isoformat()
grant_review=dict(sourceUserMessage='继续',userMessageAtUTC=msg,liveMessageRef='TEST:当前继续消息',
    continuationSession=1,continuationStartedAtUTC=start,previousClosedSHA256=x['occupiedClock']['continuationSourceClosedSHA256'],
    extraOccupiedMinutes=30,actualSourceInspection='TEST 当前续段用户当次消息原文/时间/出处')
y=g.grant_occupied_continuation_overtime(reg,x,obs,grant_review)
assert rt.user_overtime_grant_minutes(y)==30
allowed=request_errors(y)
assert allowed==[],allowed
assert y['day']==1 and y['occupiedClock']['startedAtUTC']==x['occupiedClock']['startedAtUTC']
assert y['occupiedClock']['observations'][:-1]==x['occupiedClock']['observations']
assert y['occupiedClock']['occupiedMinutes']>=300 and y['occupiedClock']['overrunMinutes']>0
assert y['occupiedContinuationHistory']==x['occupiedContinuationHistory']
for field in ('daySpentNetMinutes','ordinaryBudgetAllocations','budgetSlotSpentNetMinutes','continuationSlotReservations','frozenDrafts','completedStages'):
    assert y.get(field)==x.get(field),field
assert y['remainingOccupiedMinutes']==0 # 原300占用余额仍0；发课上限另取明确继续分钟。
assert not rt.check_clock(y)
# 授权记录读回不能改签分钟；只改派生grant并重算其指纹，也必须被原观察绑定拒绝。
for field,value in [('extraOccupiedMinutes',120),('userMessageAtUTC',start)]:
    bad=copy.deepcopy(y);row=bad['continuationOvertimeGrants'][0];row[field]=value
    row['grantSHA256']=rt.object_sha({k:v for k,v in row.items() if k!='grantSHA256'})
    try:rt.user_overtime_grant_minutes(bad)
    except ValueError:pass
    else:raise AssertionError('派生授权被改签仍获容量：'+field)
checks=['授权记录不能脱离原观察改签分钟/时间','300分钟用尽无当次继续拒绝','原11-11授时不可借入','有当前肯定原话+时间+出处+续段绑定后真实B2净题全部准入通过','原占用链不重置、超额保真、旧钱包/后日配置不变']

def rejects(label,observation=obs,review=grant_review,runtime=x):
    before=copy.deepcopy(runtime)
    try:g.grant_occupied_continuation_overtime(reg,runtime,observation,review)
    except ValueError:checks.append(label)
    else:raise AssertionError('未拒绝：'+label)
    assert runtime==before

rejects('缺消息时间拒绝',review={k:v for k,v in grant_review.items() if k!='userMessageAtUTC'})
rejects('无时区时间拒绝',review=dict(grant_review,userMessageAtUTC='2026-11-16T08:38:00'))
rejects('旧续段编号拒绝',review=dict(grant_review,continuationSession=2))
rejects('旧开场绑定拒绝',review=dict(grant_review,continuationStartedAtUTC='2026-11-11T07:31:00+00:00'))
rejects('旧封存来源拒绝',review=dict(grant_review,previousClosedSHA256='0'*64))
rejects('旧消息早于本次最近观察拒绝',review=dict(grant_review,userMessageAtUTC=start))
rejects('未来消息晚于当前观察拒绝',review=dict(grant_review,userMessageAtUTC=(now+timedelta(minutes=1)).isoformat()))
rejects('否定继续拒绝',review=dict(grant_review,sourceUserMessage='不继续'))
rejects('条件继续拒绝',review=dict(grant_review,sourceUserMessage='如果还有时间就继续'))
rejects('08:38政策甲不授分钟',review=dict(grant_review,sourceUserMessage='甲'))
rejects('缺消息出处拒绝',review=dict(grant_review,liveMessageRef=''))
rejects('重复同条消息拒绝',runtime=y)
rejects('不提前领取第二次分钟',runtime=y,review=dict(grant_review,liveMessageRef='TEST:新消息',userMessageAtUTC=obs))
# 另一隔离时钟夹具：授权在30分钟前发生，现已用尽330分钟；不注入或桩替材料门。
old_start=(now-timedelta(minutes=330,seconds=2)).isoformat()
old_review=dict(review)
spent=g.continue_occupied_course_day(reg,sealed,old_start,old_review)
old300=(now-timedelta(minutes=30,seconds=2)).isoformat()
spent=rt.observe_occupied_time(spent,old300,'TEST:OLD300','work','TEST只在内存累计300')
old_obs=(now-timedelta(minutes=30,seconds=0.5)).isoformat()
old_msg=(now-timedelta(minutes=30,seconds=1)).isoformat()
old_grant_review=dict(grant_review,userMessageAtUTC=old_msg,liveMessageRef='TEST:独立时钟当前消息',continuationStartedAtUTC=old_start)
spent=g.grant_occupied_continuation_overtime(reg,spent,old_obs,old_grant_review)
limit_end=(now-timedelta(seconds=2)).isoformat()
spent=rt.observe_occupied_time(spent,limit_end,'TEST:330','work','TEST继续授权30分钟已用尽')
assert rt.occupied_remaining_now(spent,limit_end)==0
spent_errors=request_errors(spent)
assert spent_errors and any('当前上限已用尽' in s for s in spent_errors),spent_errors
checks.append('当次30分钟授权用尽后真实B2净题准入再次拒绝，不能无限沿用')
# >300后的原start→observe→finish→freeze→普通核答材料完整流；全部新稿明确TEST。
def write_fixture(minutes=1, with_grant=True, prior_debt=False):
    wstart=(now-timedelta(minutes=303,seconds=2)).isoformat()
    run=g.continue_occupied_course_day(reg,sealed,wstart,dict(review))
    o300=(now-timedelta(minutes=3,seconds=2)).isoformat()
    run=rt.observe_occupied_time(run,o300,'TEST:WRITE300','work','TEST内存300分')
    wobs=(now-timedelta(minutes=3,seconds=0.5)).isoformat()
    wmsg=(now-timedelta(minutes=3,seconds=1)).isoformat()
    if with_grant:
        wr=dict(grant_review,continuationStartedAtUTC=wstart,userMessageAtUTC=wmsg,liveMessageRef='TEST:写稿继续消息')
        run=g.grant_occupied_continuation_overtime(reg,run,wobs,wr)
    task=g.resolve_learning_task_event(reg,run,'GUIDED:R5-FIRST:B2#ROUND',stage_id=sid)
    def admitted(registry,runtime,request):return g.check_request(registry,dict(runtime,upgradeFullyAdmitted=True),request)
    if with_grant:
        run=g.start_trusted_learning_write(reg,run,task['taskId'],req,dict(sourceMessageId='TEST:B2-PROMPT',
            actualSourceInspection='TEST当前原B2学生净题',observedStart=wobs),gate_check=admitted)
    else:
        # 无授权不能在300后开写；另测在300前已开始的写作跨越300时仍保真实债。
        no_grant_start=(now-timedelta(minutes=294,seconds=2)).isoformat()
        before=g.continue_occupied_course_day(reg,sealed,no_grant_start,dict(review))
        early=(now-timedelta(seconds=2)).isoformat()
        before=rt.observe_occupied_time(before,early,'TEST:BEFORE300','work','TEST在294分开始写')
        before=g.start_trusted_learning_write(reg,before,task['taskId'],req,dict(sourceMessageId='TEST:B2-PROMPT',
            actualSourceInspection='TEST当前原B2学生净题',observedStart=early),gate_check=admitted)
        wobs=(datetime.fromisoformat(no_grant_start)+timedelta(minutes=300)).isoformat()
        run=rt.observe_occupied_time(before,wobs,'TEST:WAIT-TO300','model-wait','TEST开始后等待直到300分，等待计入占用')
    end=(datetime.fromisoformat(wobs)+timedelta(minutes=minutes)).isoformat()
    run=rt.observe_occupied_time(run,end,'TEST:B2-WRITE','work','TEST模拟学生写作，不是真实课堂事实')
    if prior_debt:run['normalTimeDebt']=[dict(writeStageId='TEST:OLD-DEBT',status='unsettled',evidence='TEST原有债不可删')]
    attempt=run['activeAttempts'][sid]['attemptId'];version='TEST:B2-OT-FINAL'
    cp=dict(activityId=task['costOwner'],stageId=sid,lastCorrectLine='TEST未核',helpLevel='guided',unfinishedActions='',
        draftVersionId=version,actualSnapshotEvidence='TEST内存最终稿')
    timing=dict(attemptId=attempt,observationId='TEST:B2-WRITE',actualNetMinutes=minutes,
        actualTimerEvidence='TEST精确当前观察',actualWorkEvidence='TEST模拟写作')
    before_finish=copy.deepcopy(run)
    run=g.finish_trusted_learning_write(reg,run,task['taskId'],timing,cp)
    return run,task,version,before_finish

finished,task,version,before_finish=write_fixture()
assert not finished.get('normalTimeDebt') and finished['activeAttempts'][sid]['writeClosed']
assert len(finished['continuationAuthorizedWriteClosures'])==1
assert finished['occupiedClock']==before_finish['occupiedClock']
assert finished['occupiedClock']['occupiedMinutes']>300 and finished['occupiedClock']['overrunMinutes']>0
text='TEST续时后模拟最终稿；仅检验收稿冻结和核答路径，不评数学对错。'
message=dict(messageId='TEST:B2-OT-FINAL-MSG',text=text)
intent=dict(intent='final',sourceMessageId=message['messageId'],quotedEvidence=text,
    completionBasis='completeResponseToAssignedSubmission',reason='TEST模拟明确最终交稿')
draft=dict(frozen=True,draftVersionId=version,actualDraft=text,submittedAsFinal=True,intent='final',studentMessage=message,intentReview=intent)
draft['draftContentSHA256']=g.draft_content_sha256(draft)
draft['submissionBinding']=dict(sourceMessageId=message['messageId'],draftVersionId=version,
    draftContentSHA256=draft['draftContentSHA256'],actualSourceInspection='TEST模拟稿精确绑定')
finished=g.freeze_trusted_learning_draft(reg,finished,task['taskId'],draft)
answers=[m for m in reg['materials'] if m['stageId']==task['checkStageId'] and m['contentType']=='answer' and not m.get('conditionalRecoveryOnly')]
feedback_errors={m['materialId']:g.check_request(reg,dict(finished,upgradeFullyAdmitted=True),dict(
    activityId=task['costOwner'],stageId=task['checkStageId'],materialId=m['materialId'],audience='student',action='release')) for m in answers}
assert answers and not any(feedback_errors.values()),feedback_errors
assert not finished.get('formalResults')
checks.append('有效当次授权下原B2 start→observe→finish→freeze→普通核答释放完整通过，真实超额与阶段计时保留')
no_grant,_,_,_=write_fixture(with_grant=False)
assert no_grant.get('normalTimeDebt') and not no_grant['activeAttempts'][sid]['writeClosed'] and not no_grant.get('continuationAuthorizedWriteClosures')
stage_over,_,_,_=write_fixture(minutes=6)
assert stage_over.get('normalTimeDebt') and not stage_over['activeAttempts'][sid]['writeClosed'] and not stage_over.get('continuationAuthorizedWriteClosures')
old_debt,_,_,_=write_fixture(prior_debt=True)
assert any(d.get('writeStageId')=='TEST:OLD-DEBT' for d in old_debt['normalTimeDebt']) and not old_debt.get('continuationAuthorizedWriteClosures')
checks.append('无当次继续、真实阶段超耗、既有旧债均保债且不闭写，不作授权总占用分类')
# 当前授权在写作中用尽：先在324分合法开5分钟题，等待到330，再写1分钟。
# stage净耗仍1≤5，但331已越当前授权，不能被日总额分类包装放宽。
e_start=(now-timedelta(minutes=324,seconds=2)).isoformat()
expired=g.continue_occupied_course_day(reg,sealed,e_start,dict(review))
e300=(now-timedelta(minutes=24,seconds=2)).isoformat()
expired=rt.observe_occupied_time(expired,e300,'TEST:E300','work','TEST到300')
eobs=(now-timedelta(minutes=24,seconds=0.5)).isoformat()
emsg=(now-timedelta(minutes=24,seconds=1)).isoformat()
expired=g.grant_occupied_continuation_overtime(reg,expired,eobs,dict(grant_review,
    continuationStartedAtUTC=e_start,userMessageAtUTC=emsg,liveMessageRef='TEST:写中授权耗尽'))
e324=(now-timedelta(seconds=2)).isoformat()
expired=rt.observe_occupied_time(expired,e324,'TEST:E324','work','TEST到324')
e_task=g.resolve_learning_task_event(reg,expired,'GUIDED:R5-FIRST:B2#ROUND',stage_id=sid)
expired=g.start_trusted_learning_write(reg,expired,e_task['taskId'],req,dict(sourceMessageId='TEST:E-PROMPT',
    actualSourceInspection='TEST原B2',observedStart=e324),gate_check=lambda rg,rn,rq:g.check_request(rg,dict(rn,upgradeFullyAdmitted=True),rq))
e330=(datetime.fromisoformat(e_start)+timedelta(minutes=330)).isoformat()
expired=rt.observe_occupied_time(expired,e330,'TEST:E330','model-wait','TEST写作中等待已用尽当次继续')
e331=(datetime.fromisoformat(e_start)+timedelta(minutes=331)).isoformat()
expired=rt.observe_occupied_time(expired,e331,'TEST:E331','work','TEST最后1分钟写作')
e_aid=expired['activeAttempts'][sid]['attemptId']
expired=g.finish_trusted_learning_write(reg,expired,e_task['taskId'],dict(attemptId=e_aid,observationId='TEST:E331',actualNetMinutes=1,
    actualTimerEvidence='TEST精确原观察',actualWorkEvidence='TEST写作'),dict(activityId=e_task['costOwner'],stageId=sid,
    lastCorrectLine='TEST',helpLevel='guided',unfinishedActions='',draftVersionId='TEST:EXPIRED',actualSnapshotEvidence='TEST原稿'))
assert expired.get('normalTimeDebt') and expired['stageSpentNetMinutes'][sid]==1
assert not expired['activeAttempts'][sid]['writeClosed'] and not expired.get('continuationAuthorizedWriteClosures')
checks.append('阶段净耗仍在原预算内但当前授权已用尽时，仍保债不闭写')
# 新可信操作经原锁/CAS在临时根实际写入；准入仅此锁协议单元桩替，正向材料门未桩替。
with tempfile.TemporaryDirectory(prefix='831-continuation-overtime-') as tmp:
    root=Path(tmp)
    for path,data in ((RUN,json.dumps(x,ensure_ascii=False).encode()),(REG,raw[REG]),(CFG,raw[CFG]),(MODULE,(ROOT/CANDIDATE).read_bytes())):
        p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    gate=root/'方案/课堂执行/R5当前升级准入.json'
    gate.write_text(json.dumps(dict(fullAdmission=True,approvedSourceHashes={MODULE:hashlib.sha256((root/MODULE).read_bytes()).hexdigest()})))
    (root/'当前版本.json').write_text('{}')
    saved_root,saved_inspect=g.B,g.inspect_current
    g.B,g.inspect_current=root,lambda:{'allowed':True}
    try:
        before=(root/RUN).read_bytes();obsarg=dict(observed_at_utc=obs,review=grant_review)
        try:g.commit_trusted_recovery('clock-grant-continuation-overtime','0'*64,clock_observation=obsarg)
        except ValueError:pass
        else:raise AssertionError('旧SHA未拒绝')
        assert (root/RUN).read_bytes()==before
        committed=g.commit_trusted_recovery('clock-grant-continuation-overtime',hashlib.sha256(before).hexdigest(),clock_observation=obsarg)
        assert committed['operation']=='clock-grant-continuation-overtime'
        assert committed['runtime']['occupiedContinuationHistory']==x['occupiedContinuationHistory']
        duplicate_before=(root/RUN).read_bytes()
        try:g.commit_trusted_recovery('clock-grant-continuation-overtime',hashlib.sha256(duplicate_before).hexdigest(),clock_observation=obsarg)
        except ValueError:pass
        else:raise AssertionError('事务重用消息未拒绝')
        assert (root/RUN).read_bytes()==duplicate_before
    finally:g.B,g.inspect_current=saved_root,saved_inspect
checks.append('新增操作在临时根经原锁/CAS原子写入，旧SHA和重复消息失败不改文件')
for path,data in raw.items():assert (ROOT/path).read_bytes()==data,path
print(json.dumps(dict(passed=True,scope='候选与TEST内存/临时根；未新增真实开场、继续授权、学习分钟或结果',checks=checks,
    policyA=dict(selectedByUser='甲',selectedAt='2026-11-16 08:38 +08:00',policyItselfGrantsMinutes=False,
        noCurrentContinueAllowed=False,currentAffirmativeWithTimestampAllowed=not allowed,B2RequestErrorsAfterGrant=allowed),
    policyB=dict(scope='未选乙的对照：300用尽且未登记当次继续时拒绝',at300WithoutCurrentGrantAllowed=False,requestErrors=blocked),
    clockWasNotReset=True,oldWalletUnchanged=True,officialFilesUnchanged=True,
    B2CompleteWriteFreezeFeedbackAfterCurrentGrant=True,B2FeedbackReleaseErrors=feedback_errors,
    candidateSHA256=hashlib.sha256((ROOT/CANDIDATE).read_bytes()).hexdigest()),ensure_ascii=False,indent=2))
