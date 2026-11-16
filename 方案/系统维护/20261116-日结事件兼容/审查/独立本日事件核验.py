import json,copy,importlib.util,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[4]
def mod(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
new=mod('independent_event_new',R/'方案/系统维护/20261116-日结事件兼容/候选/R11日结只读回执.py')
old=mod('independent_event_old',R/'方案/系统维护/20261116-日结事件兼容/候选/改前R11日结只读回执.py')
g=mod('independent_event_gate',R/'方案/课堂执行/课堂准入核验R5.py')
reg=json.loads((R/'方案/课堂执行/已审课堂活动登记R5.json').read_bytes());original=(R/'方案/课堂执行/正式课堂运行证据R5.json').read_bytes();r=json.loads(original)
r['occupiedClock'].pop('closed',None);r['occupiedClock'].pop('closedSHA256',None)
h={new.CFG:hashlib.sha256((R/new.CFG).read_bytes()).hexdigest()}
a=old.build(reg,r,h,g.__dict__);b=new.build(reg,r,h,g.__dict__)
ai={x['id']:x for x in a['pendingCandidates']};bi={x['id']:x for x in b['pendingCandidates']}
assert len(ai)==len(bi)==63 and set(ai)==set(bi)
changed={k for k in ai if ai[k]!=bi[k]};expected={'ASSESSMENT:R5-SAFE-MONEY-MIXED-RATIOS',*{'ASSESSMENT:R5-FOUNDATION:'+x for x in ('A0-T1','A0-GUIDE','A0-PRICE','A0-T4')}};assert changed==expected
checks=['原63当前欠项ID不变，仅5行reason/reference变化']
for k in expected:assert not any('KeyError' in str(v) or "'freezeMilestoneId'"==str(v) or "'checkStageId'"==str(v) for v in bi[k]['reason'])
for variant in ('missing','duplicate'):
 bad=copy.deepcopy(reg);t=next(t for t in bad['learningTasks'] if t['taskId']=='R5-FOUNDATION:A0-GUIDE')
 if variant=='missing':t['executionEvents'][0]['plannedDay']=99;t['executionEvents'][0]['plannedCheckDay']=99
 else:t['executionEvents'].append(copy.deepcopy(t['executionEvents'][0]))
 x=new.build(bad,r,h,g.__dict__);row=next(x for x in x['pendingCandidates'] if x['id']=='ASSESSMENT:R5-FOUNDATION:A0-GUIDE');assert ('缺失' if variant=='missing' else '不唯一') in str(row['reason'])
checks.append('本日事件缺失/多解均保欠项，不静默遗漏')
day11,keys,issues=new.resolve_day_feedback_tasks(reg,dict(r,day=11),g.__dict__);assert 'R5-FOUNDATION:A0-T1' in keys and day11['R5-FOUNDATION:A0-T1']['checkStageId']=='ASSESS:W-A01-L09#CHECK'
checks.append('第11日同任务选对应执行事件，不取第1日旧稿')
tasks,keys,issues=new.resolve_day_feedback_tasks(reg,r,g.__dict__)
synth=copy.deepcopy(r);synth['normalTimeDebt']=[]
for task_id in sorted(k[11:] for k in expected):
 t=tasks[task_id];text='TEST ONLY submission '+task_id;attempt='TEST-ATTEMPT:'+task_id;version='TEST-DRAFT:'+task_id;mid='TEST-MSG:'+task_id
 synth.setdefault('activeAttempts',{})[t['writeStageId']]=dict(attemptId=attempt,startedEvidence={'test':'isolated-only'},writeClosed=True,writeCloseEvidence={'test':'isolated-only'})
 d=dict(frozen=True,draftVersionId=version,actualDraft=text,submittedAsFinal=True,intent='final',studentMessage={'messageId':mid,'text':text},intentReview={'intent':'final','sourceMessageId':mid,'reason':'隔离协议夹具，不代表学生真实作答','completionBasis':'completeResponseToAssignedSubmission','quotedEvidence':text})
 d['draftContentSHA256']=g.draft_content_sha256(d);d['submissionBinding']=dict(sourceMessageId=mid,draftVersionId=version,draftContentSHA256=d['draftContentSHA256'],actualSourceInspection='TEST ONLY')
 synth['currentStageId']=t['freezeStageId'];synth=g.freeze_trusted_learning_draft(reg,synth,task_id,d);f=synth['frozenDrafts'][t['freezeMilestoneId']]
 mat=next(m for m in reg['materials'] if m.get('stageId')==t['checkStageId'] and m.get('contentType')=='answer')
 e=dict(learningTaskId=task_id,attemptId=attempt,draftVersionId=version,draftContentSHA256=f['draftContentSHA256'],actualDraft=text,outputKeys=t['outputKeys'],outputChecks=[dict(outputKey=o,status='correct',draftEvidence='TEST ONLY '+o,mathematicalReason='TEST ONLY protocol field',sourceDraftVersionId=version,sourceDraftContentSHA256=f['draftContentSHA256']) for o in t['outputKeys']],identity='assisted',helpLevel='guided',outcome='correct',resultScope='attempt-only')
 assessment=dict(action='recordAssessment',activityId=t['costOwner'],stageId=t['checkStageId'],materialId=mat['materialId'],studentMessage=f['studentMessage'],intentReview=f['intentReview'],evidence=e)
 synth['completedStages'][t['checkStageId']]=dict(complete=True,formal=True,actualCompletionDay=1,actualEvidence={'actualAssessment':assessment})
 assert new.task_feedback_issues(reg,synth,t,g.__dict__,{})==[],task_id
 # Fingerprint drift must not become ready.
 wrong=copy.deepcopy(synth);wrong['frozenDrafts'][t['freezeMilestoneId']]['actualDraft']+=' CHANGED';assert new.task_feedback_issues(reg,wrong,t,g.__dict__,{}),task_id
checks.append('5任务隔离TEST稿经原freeze和真实逐输出/指纹/意图校验后无KeyError且可核清；篡改稿指纹仍拒绝')
assert (R/'方案/课堂执行/正式课堂运行证据R5.json').read_bytes()==original
checks.append('正式运行账原字节未改变；旧封存pending及SHA仍保原样')
print(json.dumps({'passed':True,'scope':'独立只读/隔离纯函数协议核验，TEST稿不授真实学习成果','checks':checks},ensure_ascii=False,indent=2))
