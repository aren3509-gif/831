"""本批旧稿补核原API夹具；只在/tmp隔离克隆运行，不写正式运行账。
用法：python3 -I -B 本文件 /tmp/831-round2-feedback-fixture
夹具须从H1(876d封存63项)克隆，覆盖本批三个受审代码候选并复制A1附录；
当前准入仍旧版，故未准入提交应拒。真实安装后的whole-gate验收另记。
跨300仅一次begin使用原函数的显式UTC参数作测试时钟，随后立即恢复。
"""
import importlib.util,json,copy,hashlib
from pathlib import Path
from datetime import datetime,timezone,timedelta
import sys
R=Path(sys.argv[1] if len(sys.argv)>1 else '/tmp/831-round2-feedback-fixture').resolve()
assert R.is_relative_to(Path('/tmp')) and R.name!='tmp', '只允许/tmp隔离夹具'

def mod(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
g=mod('round2fixturegate',R/'方案/课堂执行/课堂准入核验R5.py');h=mod('round2fixturehelper',R/'方案/课堂执行/第1天原稿补核答可信接线.py');api=g.__dict__
reg=json.loads((R/h.REG).read_text());original=json.loads((R/h.RUN).read_text());checks=[]
def ck(name,ok):
 assert ok,name
 checks.append(dict(check=name,passed=True))
def reject(name,fun):
 try:fun()
 except (ValueError,KeyError,TypeError):ck(name,True)
 else:raise AssertionError('did not reject '+name)
a1=h.archive_a1(api,reg,original)
ck('A1 append only',all(a1.get(k)==v for k,v in original.items()))
ck('A1 record clears feedback despite partial',h.feedback_issues(api,reg,a1,next(t for t in reg['learningTasks'] if t['taskId']==h.A1))==[])
ck('A1 does not grant correct',a1['historicalFeedbackBindings'][h.A1]['allOutputsCorrect'] is False)
reject('A1 repeated archive rejected',lambda:h.archive_a1(api,reg,a1))
for tid in h.QUESTIONS:
 ck('other old feedback still pending '+tid,h.feedback_issues(api,reg,a1,next(t for t in reg['learningTasks'] if t['taskId']==tid)) is None)
clock=a1['occupiedClock'];now=datetime.now(timezone.utc);start=now-timedelta(minutes=20)
review=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=clock['closedSHA256'],pendingWorkCarried=copy.deepcopy(clock['closeEvidence']['pendingWork']),sourceUserMessage='开始第1天续',liveMessageRef='FIXTURE-only',actualContinuationOpeningEvidence='FIXTURE-only independent test',remainingScheduleReview='FIXTURE-only preserve all downstream and rest')
run=g.continue_occupied_course_day(reg,a1,start.isoformat(),review)
run=g.recovery.observe_occupied_time(run,(start+timedelta(minutes=1)).isoformat(),'FIXTURE:PREP','work','FIXTURE-only reading setup')
review=dict(actualUnspentUnreservedEvidence='FIXTURE-only wallet sum excludes original A1 0.270891 and all reservations, not claiming real user surplus',reviewerEvidence='FIXTURE-only teacher review',downstreamAndRestReview='FIXTURE-only reserve remaining B2/B3/all tasks/rest within current session; no other days',actualProblemEvidence='FIXTURE-only current pending old frozen feedback')
first=None;finish_payload=None
for index,tid in enumerate(h.QUESTIONS):
 task,draft=h.task_and_draft(api,reg,run,tid);mats=[m for m in reg['materials'] if m.get('stageId')==task['checkStageId'] and m.get('activityId')==task['costOwner'] and m.get('contentType')=='answer' and m.get('audience')=='teacher'];ck('original answer material exists '+tid,bool(mats))
 payload=dict(taskId=tid,checkId='FIXTURE:'+str(index),binding=h.frozen_binding(task,draft),materialId=mats[0]['materialId'],plannedMinutes=3,beginEvidence=dict(sourceMessageId='FIXTURE-only',actualSourceInspection='FIXTURE-only read old frozen exact bytes',feedbackScope=tid,noReteachingOrRewriting=True),budgetReview=review)
 if first is None:
  first=copy.deepcopy(payload)
  reject('cannot begin before continuation',lambda:h.begin(api,reg,a1,payload))
  bad=copy.deepcopy(payload);bad['binding']['draftVersionId']='OTHER';reject('cross draft rejected',lambda:h.begin(api,reg,run,bad))
  bad=copy.deepcopy(payload);bad['plannedMinutes']=100;reject('cannot spend pool beyond balance',lambda:h.begin(api,reg,run,bad))
 run=h.begin(api,reg,run,payload)
 ck('begin preserves old check and clock',run['completedStages']==original['completedStages'] and run['occupiedClock']['lastObservedAtUTC']==(start+timedelta(minutes=1+index*2)).isoformat())
 stamp=start+timedelta(minutes=3+index*2)
 run=g.recovery.observe_occupied_time(run,stamp.isoformat(),'FIXTURE:WORK:'+str(index),'work','FIXTURE-only actual feedback')
 subs=[dict(questionId=q,status=('incorrect' if j==0 else 'unanswered' if j==1 else 'correct'),draftEvidence='FIXTURE-only original frozen location '+q,mathematicalReason='FIXTURE-only mathematical reason '+q) for j,q in enumerate(h.QUESTIONS[tid])]
 finish_payload=dict(checkId=payload['checkId'],subquestionChecks=subs,estimatedScoreRate=0.4,scoreBasis='teacher-estimate-not-official',lossReasons=['FIXTURE-only mistakes/omissions retained'],sourceMessageId='FIXTURE-only result',actualFeedbackEvidence='FIXTURE-only score and reasons, no new lecture or writing')
 if index==0:
  bad=copy.deepcopy(finish_payload);bad['subquestionChecks']=bad['subquestionChecks'][:-1];reject('missing subquestion rejected',lambda:h.finish(api,reg,run,bad))
 run=h.finish(api,reg,run,finish_payload)
 ck('wrong and unanswered still mean feedback performed '+tid,h.feedback_issues(api,reg,run,task)==[])
 ck('old frozen originals and check signatures unchanged '+tid,run['frozenDrafts']==original['frozenDrafts'] and run['completedStages']==original['completedStages'])
 ck('old sealed63 original snapshot unchanged '+tid,run['occupiedContinuationHistory']['1'][0]['clock']==original['occupiedClock'])
 ck('no all-correct/independent grant '+tid,all(run['supplementalFeedbackBindings'][tid][-1][k] is False for k in ['allOutputsCorrect','independentCreditGranted','retentionCreditGranted','transferCreditGranted','learningCreditGranted']))
# Receipt source hash comes from fixture actual sources, current runtime remains pure test object.
hashes=g._r11_day_close_module.read_snapshot(R)[2]
view=copy.deepcopy(original);view['occupiedClock'].pop('closed');view['occupiedClock'].pop('closedSHA256');before=g._r11_day_close_module.build(reg,view,hashes,api)
a1view=copy.deepcopy(a1);a1view['occupiedClock'].pop('closed');a1view['occupiedClock'].pop('closedSHA256');a1rec=g._r11_day_close_module.build(reg,a1view,hashes,api)
after=g._r11_day_close_module.build(reg,run,hashes,api)
ck('A1 current receipt 63 to62',len(before['pendingCandidates'])==63 and len(a1rec['pendingCandidates'])==62)
ck('four paid feedback current receipt 62 to58',len(after['pendingCandidates'])==58)
ck('only five exact assessment IDs disappear',{x['id'] for x in before['pendingCandidates']}-{x['id'] for x in after['pendingCandidates']}=={'ASSESSMENT:'+t for t in h.FROZEN_SHA})
report=dict(scope='isolated clone + pure original clock/wallet/receipt APIs only; no source repo runtime writes, no real user class or invented future facts',checks=checks,allPassed=True,pendingBefore=63,pendingAfterA1=62,pendingAfterFixturePaidFour=58,newPaidWorkMinutes=8,originalRuntimeSHA256=hashlib.sha256((R/h.RUN).read_bytes()).hexdigest())
Path('/tmp/831-round2-feedback-positive.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print('positive protocol checks',len(checks),'passed')

# Reuse positive protocol setup and original API imports in the isolated clone.
positive=copy.deepcopy(checks);checks=[]
def fresh():
 c=a1['occupiedClock'];stamp=datetime.now(timezone.utc)-timedelta(minutes=8)
 review0=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=c['closedSHA256'],pendingWorkCarried=copy.deepcopy(c['closeEvidence']['pendingWork']),sourceUserMessage='开始第1天续',liveMessageRef='FIXTURE-only',actualContinuationOpeningEvidence='FIXTURE-only',remainingScheduleReview='FIXTURE-only preserve all')
 return g.continue_occupied_course_day(reg,a1,stamp.isoformat(),review0),stamp

def start_one(planned=1,cid='EDGE:ONE'):
 state,stamp=fresh();tid=next(iter(h.QUESTIONS));task,draft=h.task_and_draft(api,reg,state,tid)
 mat=next(m for m in reg['materials'] if m.get('stageId')==task['checkStageId'] and m.get('contentType')=='answer' and m.get('audience')=='teacher')
 begin_payload=dict(taskId=tid,checkId=cid,binding=h.frozen_binding(task,draft),materialId=mat['materialId'],plannedMinutes=planned,beginEvidence=dict(sourceMessageId='FIXTURE-only',actualSourceInspection='FIXTURE-only',feedbackScope=tid,noReteachingOrRewriting=True),budgetReview=review)
 return h.begin(api,reg,state,begin_payload),stamp,task,begin_payload

def answer(task,cid,status='incorrect'):
 return dict(checkId=cid,subquestionChecks=[dict(questionId=q,status=status,draftEvidence='FIXTURE-only '+q,mathematicalReason='FIXTURE-only reason') for q in h.QUESTIONS[task['taskId']]],estimatedScoreRate=0.4,scoreBasis='teacher-estimate-not-official',lossReasons=['FIXTURE-only errors/unknown preserved'],sourceMessageId='FIXTURE-only',actualFeedbackEvidence='FIXTURE-only')
state,stamp,task,beg=start_one()
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=2)).isoformat(),'EDGE:OVER','work','FIXTURE-only two minutes, planned one')
end=h.finish(api,reg,state,answer(task,beg['checkId']))
ck('over reservation saves debt and raw clock',bool(end.get('supplementalFeedbackTimeDebts')) and end['occupiedClock']==state['occupiedClock'])
ck('debt does not clear assessment',bool(h.feedback_issues(api,reg,end,task)))
ck('budget not automatically stretched',g.recovery.ordinary_stage_allowance(end,task['checkStageId'])==1)
fixed=h.settle(api,reg,end,dict(checkId=beg['checkId'],budgetReview=review))
ck('settle pays native wallet shortage',g.recovery.ordinary_stage_allowance(fixed,task['checkStageId'])==2)
ck('settle keeps first record and timing history',len(fixed['supplementalFeedbackBindings'][task['taskId']])==2 and len(fixed['supplementalFeedbackTimingHistory'][beg['checkId']])==1)
ck('settled wrong answer counts checked only',h.feedback_issues(api,reg,fixed,task)==[])
# Pure waiting never makes feedback; same observation cannot pay twice.
state,stamp,task,beg=start_one(3,'EDGE:WAIT')
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=1)).isoformat(),'EDGE:WAITOBS','model-wait','FIXTURE-only')
reject('pure model wait rejected',lambda:h.finish(api,reg,state,answer(task,beg['checkId'])))
state,stamp,task,beg=start_one(3,'EDGE:REUSE')
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=1)).isoformat(),'EDGE:REUSEOBS','work','FIXTURE-only')
bad=copy.deepcopy(state);bad.setdefault('extensionClockClaimIds',{})['1:EDGE:REUSEOBS']='OTHER-ACTION'
reject('already claimed original observation rejected',lambda:h.finish(api,reg,bad,answer(task,beg['checkId'])))
# Paid but unreadable original stays pending, can have a later paid continuation; first facts remain.
state,stamp,task,beg=start_one(3,'EDGE:PENDING')
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=1)).isoformat(),'EDGE:PENDOBS','work','FIXTURE-only')
unclear=h.finish(api,reg,state,answer(task,beg['checkId'],'unclear'))
ck('unclear records stay pending',bool(h.feedback_issues(api,reg,unclear,task)))
more=copy.deepcopy(beg);more['checkId']='EDGE:PENDING:SECOND'
reopened=h.begin(api,reg,unclear,more)
ck('paid pending original can resume without rewriting',reopened['supplementalFeedbackActiveExecution']['checkId']==more['checkId'])
ck('resumed pending preserves paid first evidence',reopened['supplementalFeedbackBindings']==unclear['supplementalFeedbackBindings'] and reopened['supplementalFeedbackTiming']==unclear['supplementalFeedbackTiming'])
# Dedicated order barrier only applies to day1 continuation downstream; supplemental begin remains possible.
blank,stamp=fresh()
req=dict(activityId='TEACH:W-M01-L01',stageId='R5-FIRST:B2#ROUND#GUIDED-WRITE',action='release')
ck('B2 before four checks is explicitly stopped',any('先对已冻结原稿补核答' in reason for reason in g.check_request(reg,blank,req)))
req=dict(activityId=next(a['activityId'] for a in reg['activities'] if a['day']==1 and a['order']==4),stageId='not-a-real-stage',action='release')
ck('day table4 before four checks is explicitly stopped',any('先对已冻结原稿补核答' in reason for reason in g.check_request(reg,blank,req)))
# Exact old-draft pin and historical appendix pin protect this narrow compatibility.
bad=copy.deepcopy(a1);bad['historicalFeedbackBindings'][h.A1]['allOutputsCorrect']=True
ck('historical correct inflation rejected',bool(h.feedback_issues(api,reg,bad,next(t for t in reg['learningTasks'] if t['taskId']==h.A1))))
bad=copy.deepcopy(a1);bad['frozenDrafts']['R5-FIRST:A1#WRITE#END-FROZEN']['actualDraft']+='changed'
ck('historical cross version rejected',bool(h.feedback_issues(api,reg,bad,next(t for t in reg['learningTasks'] if t['taskId']==h.A1))))
other=next(t for t in reg['learningTasks'] if t['taskId'] not in h.FROZEN_SHA)
ck('unrelated task does not gain feedback compatibility',h.feedback_issues(api,reg,run,other) is None)
# Real atomic-runtime CAS exercised only against fixture file; stale SHA leaves bytes unchanged.
before_raw=(R/h.RUN).read_bytes()
reject('stale original atomic CAS rejected',lambda:g.recovery.atomic_runtime_update(R/h.RUN,'0'*64,lambda r:r))
ck('CAS rejected fixture stays byte identical',(R/h.RUN).read_bytes()==before_raw)
# Uninstalled changed helper is properly rejected by original live admission, no write attempt.
sha=hashlib.sha256(before_raw).hexdigest()
reject('unadmitted helper cannot commit real fixture record',lambda:g.commit_trusted_recovery('archive-historical-a1-feedback',sha,feedback_payload={}))
ck('admission refusal leaves fixture runtime byte identical',(R/h.RUN).read_bytes()==before_raw)
report=dict(scope='isolated clone original clock/wallet/receipt and atomic CAS; fixture only, source runtime untouched',positiveChecks=positive,edgeChecks=checks,allPassed=True)
Path('/tmp/831-round2-feedback-all-tests.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print('positive',len(positive),'edge',len(checks),'all passed')

base_report=json.loads(Path('/tmp/831-round2-feedback-all-tests.json').read_text());checks=[]
state,stamp,task,beg=start_one(3,'GRANT:POSITIVE')
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=300)).isoformat(),'GRANT:WORK','work','FIXTURE-only virtual-time work to boundary')
c=state['occupiedClock'];grant_at=(stamp+timedelta(minutes=300.1)).isoformat()
grant_review=dict(sourceUserMessage='继续',userMessageAtUTC=grant_at,liveMessageRef='FIXTURE-only:grant',continuationSession=1,continuationStartedAtUTC=c['startedAtUTC'],previousClosedSHA256=c['continuationSourceClosedSHA256'],extraOccupiedMinutes=10,actualSourceInspection='FIXTURE-only current affirmative message, no real user evidence')
state=g.grant_occupied_continuation_overtime(reg,state,grant_at,grant_review)
other=state['occupiedClock']['observations'][-1]
ck('only exact native session grant-other is accepted',h.feedback_phase_allowed(api,state,other))
end=h.finish(api,reg,state,answer(task,beg['checkId']))
ck('native grant-other does not permanently block finish',not end.get('supplementalFeedbackActiveExecution') and bool(end.get('supplementalFeedbackTimeDebts')))
ck('grant observation time is fully counted and not free',abs(end['supplementalFeedbackTiming'][beg['checkId']]['occupiedMinutes']-300.1)<1e-7 and end['supplementalFeedbackTiming'][beg['checkId']]['workMinutes']==300)
ck('overtime grant does not pay beyond reserved pool',not end['supplementalFeedbackBindings'][task['taskId']][-1]['feedbackPerformed'])
bad=copy.deepcopy(other);bad['evidence']='arbitrary other'
ck('unrelated other observation rejected',not h.feedback_phase_allowed(api,state,bad))
base_report['grantInteractionChecks']=checks;base_report['grantFixtureTimeBasis']='纯函数虚拟UTC观察用于跨300协议验证，无真实课堂或用户未来事实；费用不足仍保存债，未冒核清'
F=Path(__file__).resolve().parents[1];(F/'验收').mkdir(exist_ok=True)
p=F/'验收/旧稿补核原API夹具核验.json';p.write_text(json.dumps(base_report,ensure_ascii=False,indent=2)+'\n');print('grant interaction',len(checks),'passed')

prior_report=json.loads((Path(__file__).with_name('旧稿补核原API夹具核验.json')).read_text());checks=[]
# Grant after300, THEN a fresh paid supplement: all real original wallet checks, legacy mirror remains0.
state,stamp=fresh();end_at=datetime.now(timezone.utc);start=end_at-timedelta(minutes=301)
c=a1['occupiedClock'];r0=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=c['closedSHA256'],pendingWorkCarried=copy.deepcopy(c['closeEvidence']['pendingWork']),sourceUserMessage='开始第1天续',liveMessageRef='FIXTURE-only',actualContinuationOpeningEvidence='FIXTURE-only',remainingScheduleReview='FIXTURE-only')
state=g.continue_occupied_course_day(reg,a1,start.isoformat(),r0)
state=g.recovery.observe_occupied_time(state,end_at.isoformat(),'AFTER300:WAIT','model-wait','FIXTURE-only preparation waiting')
c=state['occupiedClock'];rr=dict(sourceUserMessage='继续',userMessageAtUTC=end_at.isoformat(),liveMessageRef='FIXTURE-only:after300',continuationSession=1,continuationStartedAtUTC=c['startedAtUTC'],previousClosedSHA256=c['continuationSourceClosedSHA256'],extraOccupiedMinutes=60,actualSourceInspection='FIXTURE-only')
state=g.grant_occupied_continuation_overtime(reg,state,end_at.isoformat(),rr)
tid=next(iter(h.QUESTIONS));task,draft=h.task_and_draft(api,reg,state,tid);mat=next(m for m in reg['materials'] if m.get('stageId')==task['checkStageId'] and m.get('contentType')=='answer' and m.get('audience')=='teacher')
p=dict(taskId=tid,checkId='AFTER300:PAID',binding=h.frozen_binding(task,draft),materialId=mat['materialId'],plannedMinutes=3,beginEvidence=dict(sourceMessageId='FIXTURE-only',actualSourceInspection='FIXTURE-only',feedbackScope=tid,noReteachingOrRewriting=True),budgetReview=review)
paid=g.recovery.ordinary_slot_committed(state,'R5:DAY:01:REPAIR');state=h.begin(api,reg,state,p)
ck('valid current grant after300 permits new paid begin',bool(state.get('supplementalFeedbackActiveExecution')))
ck('after300 future budget not invented as incurred',state['ordinaryBudgetReviews']['SUPPLEMENTAL-FEEDBACK:AFTER300:PAID:begin']['alreadyIncurredMinutes']==0)
ck('after300 legacy remaining mirror unchanged0',state['remainingNetMinutes']==0)
ck('after300 native pool still charged exact3',abs(g.recovery.ordinary_slot_committed(state,'R5:DAY:01:REPAIR')-paid-3)<1e-7)
# Existing valid no-other paid evidence stays valid when read back from a closed day1 clock in a day2 context.
history=copy.deepcopy(run);c=copy.deepcopy(history['occupiedClock']);c['closed']=True;c['closedSHA256']=h.digest({k:v for k,v in c.items() if k!='closedSHA256'});history.setdefault('occupiedClockHistory',{})['1']=c;history['day']=2;history.pop('occupiedClock');history['daySpentNetMinutes']['2']=0
history=g.recovery.start_occupied_day(reg,history,datetime.now(timezone.utc).isoformat(),'FIXTURE-only day2 readback context; not real transition')
ck('all four completed paid records survive day2 readback',all(h.feedback_issues(api,reg,history,next(t for t in reg['learningTasks'] if t['taskId']==tid))==[] for tid in h.QUESTIONS))
# Cross300 paid segment: deterministic fixture time uses ORIGINAL remaining(runtime, explicit UTC) only.
end_at=datetime.now(timezone.utc);start=end_at-timedelta(minutes=300.1);state=g.continue_occupied_course_day(reg,a1,start.isoformat(),r0)
state=g.recovery.observe_occupied_time(state,(start+timedelta(minutes=299)).isoformat(),'CROSS:PREP','model-wait','FIXTURE-only before original paid start')
task,draft=h.task_and_draft(api,reg,state,tid);p['taskId']=tid;p['binding']=h.frozen_binding(task,draft);p['materialId']=mat['materialId'];p['checkId']='CROSS:PAID';p['plannedMinutes']=0.9
real_remaining=g.recovery.occupied_remaining_now
try:
 g.recovery.occupied_remaining_now=lambda runtime,observed_at_utc=None:real_remaining(runtime,observed_at_utc or runtime['occupiedClock']['lastObservedAtUTC'])
 state=h.begin(api,reg,state,p)
finally:g.recovery.occupied_remaining_now=real_remaining
state=g.recovery.observe_occupied_time(state,(start+timedelta(minutes=300)).isoformat(),'CROSS:WORK','work','FIXTURE-only positive actual checking')
c=state['occupiedClock'];rr.update(userMessageAtUTC=end_at.isoformat(),liveMessageRef='FIXTURE-only:cross',continuationStartedAtUTC=c['startedAtUTC'],previousClosedSHA256=c['continuationSourceClosedSHA256'])
state=g.grant_occupied_continuation_overtime(reg,state,end_at.isoformat(),rr)
state=h.finish(api,reg,state,answer(task,p['checkId']))
state=h.settle(api,reg,state,dict(checkId=p['checkId'],budgetReview=review))
ck('cross300 grant-other record actually settles old pool',h.feedback_issues(api,reg,state,task)==[])
historical=copy.deepcopy(state);c=copy.deepcopy(state['occupiedClock']);c['closed']=True;c['closedSHA256']=h.digest({k:v for k,v in c.items() if k!='closedSHA256'});historical.setdefault('occupiedClockHistory',{})['1']=c;historical['day']=2;historical.pop('occupiedClock');historical['daySpentNetMinutes']['2']=0
historical=g.recovery.start_occupied_day(reg,historical,datetime.now(timezone.utc).isoformat(),'FIXTURE-only readback day2')
ck('history grant-other keeps paid feedback valid on day2',h.feedback_issues(api,reg,historical,task)==[])
prior_report['contextCombinationChecks']=checks;prior_report['virtualClockDisclosure']='仅跨边界begin夹具调用原occupied_remaining_now(runtime,已记录UTC)作为确定性测试时钟，随即恢复；其余原检查/真实钱包/观察/封存原值均未模拟放宽。day2只是纯函数历史读回上下文，不执行真实换日。';Path(__file__).with_name('旧稿补核原API夹具核验.json').write_text(json.dumps(prior_report,ensure_ascii=False,indent=2)+'\n')
print('context combination',len(checks),'passed')

report_path=Path(__file__).with_name('旧稿补核原API夹具核验.json');prior_report=json.loads(report_path.read_text());checks=[]
state,stamp,task,beg=start_one(1,'STOP:DEBT')
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=2)).isoformat(),'STOP:WORK','work','FIXTURE-only')
state=h.finish(api,reg,state,answer(task,beg['checkId']))
fixture_before=(R/h.RUN).read_bytes()
try:
 (R/h.RUN).write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n')
 receipt=g._r11_day_close_module.build(reg,state,g._r11_day_close_module.read_snapshot(R)[2],api)
 ck('unsettled supplement debt is a separate current pending row',any(row['id']=='SUPPLEMENTAL-FEEDBACK-DEBT:STOP:DEBT' for row in receipt['pendingCandidates']))
 evidence=dict(actualEndEvidence='FIXTURE-only user stop; preserve unfinished debt',dayReceipt=receipt,teacherReviewedAllPending=True,pendingReviewEvidence='FIXTURE-only read every original pending including supplement debt',pendingWork=copy.deepcopy(receipt['pendingCandidates']),nextStart=dict(reference=receipt['pendingCandidates'][0]['id'],actualReason='FIXTURE-only pending remains'))
 closed=g.recovery.close_occupied_day(state,state['occupiedClock']['lastObservedAtUTC'],'STOP:CLOSE','work',evidence)
 ck('original close accepts stopped supplement with debt',closed['occupiedClock']['closed'] is True and closed['supplementalFeedbackTimeDebts']==state['supplementalFeedbackTimeDebts'])
 ck('supplement debt carried verbatim in sealed pending',closed['occupiedClock']['closeEvidence']['pendingWork']==receipt['pendingCandidates'])
 (R/h.RUN).write_text(json.dumps(closed,ensure_ascii=False,indent=2)+'\n')
 reject('debt and actual pending prevent day2 advance',lambda:g.recovery.advance_occupied_day(reg,closed,2,datetime.now(timezone.utc).isoformat(),{}))
 active,stamp,task,beg=start_one(1,'STOP:ACTIVE')
 (R/h.RUN).write_text(json.dumps(active,ensure_ascii=False,indent=2)+'\n');rec=g.read_r11_day_receipt()
 ck('active supplement is a separate current pending row',any(row['id']=='SUPPLEMENTAL-FEEDBACK-ACTIVE:STOP:ACTIVE' for row in rec['pendingCandidates']))
finally:(R/h.RUN).write_bytes(fixture_before)
ck('fixture runtime restored byte identical',(R/h.RUN).read_bytes()==fixture_before)
prior_report['stopAndCloseChecks']=checks;report_path.write_text(json.dumps(prior_report,ensure_ascii=False,indent=2)+'\n');print('stop and close',len(checks),'passed')
# A carried active/debt snapshot can disappear only through its exact finish/settle proof.
prior_report=json.loads(report_path.read_text());checks=[]
state,stamp,task,beg=start_one(1,'CARRIED:CHECK')
hashes=g._r11_day_close_module.read_snapshot(R)[2]
rec=g._r11_day_close_module.build(reg,state,hashes,api)
active_row=next(row for row in rec['pendingCandidates'] if row['id']=='SUPPLEMENTAL-FEEDBACK-ACTIVE:CARRIED:CHECK')
state.setdefault('pendingWorkFromPreviousDay',[]).append(copy.deepcopy(active_row))
state=g.recovery.observe_occupied_time(state,(stamp+timedelta(minutes=2)).isoformat(),'CARRIED:WORK','work','FIXTURE-only')
state=h.finish(api,reg,state,answer(task,beg['checkId']))
rec=g._r11_day_close_module.build(reg,state,hashes,api)
debt_row=next(row for row in rec['pendingCandidates'] if row['id']=='SUPPLEMENTAL-FEEDBACK-DEBT:CARRIED:CHECK')
state['pendingWorkFromPreviousDay'].append(copy.deepcopy(debt_row))
bad=copy.deepcopy(state);bad['supplementalFeedbackTimeDebts'].clear()
rec_bad=g._r11_day_close_module.build(reg,bad,hashes,api)
ck('deleting debt key cannot clear carried debt',any(row['id']==debt_row['id'] for row in rec_bad['pendingCandidates']))
fixed=h.settle(api,reg,state,dict(checkId=beg['checkId'],budgetReview=review))
rec_fixed=g._r11_day_close_module.build(reg,fixed,hashes,api)
ck('exact paid finish resolves carried active snapshot',all(row['id']!=active_row['id'] for row in rec_fixed['pendingCandidates']))
ck('exact added settlement resolves carried debt snapshot',all(row['id']!=debt_row['id'] for row in rec_fixed['pendingCandidates']))
ck('carried original snapshots themselves remain unchanged',fixed['pendingWorkFromPreviousDay']==state['pendingWorkFromPreviousDay'])
prior_report['carriedResolutionChecks']=checks;report_path.write_text(json.dumps(prior_report,ensure_ascii=False,indent=2)+'\n');print('carried exact resolution',len(checks),'passed')
