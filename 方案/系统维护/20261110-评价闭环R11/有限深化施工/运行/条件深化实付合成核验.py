"""O119真实gate+新增helper，纯合成稿/授权/时钟；不写O/B课堂事实。"""
from pathlib import Path
import copy
import datetime as dt
import importlib.util
import json
import shutil
import tempfile
import traceback
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
U = HERE.parents[1]
B = U.parents[2]
O = U/'候选执行树'


def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))


helper=load('conditional_author_helper', HERE/'R11条件深化可信接线.py')
builder=load('conditional_author_materials', HERE.parent/'材料/R11条件材料构建.py')
tests=[]
rows=[]
errors=[]


def test(name, passed, detail=None):
    tests.append(dict(name=name, passed=bool(passed), detail=detail))
    if not passed: raise AssertionError(name+': '+str(detail))


def reject(name, operation):
    try: operation()
    except (ValueError, KeyError, StopIteration) as exc:
        test(name,True,str(exc));return
    test(name,False,'错误放行')


def run(root):
    directory=root/'方案/课堂执行';directory.mkdir(parents=True)
    for source in (B/'方案/课堂执行',O/'方案/课堂执行'):
        for p in source.glob('*.py'): shutil.copyfile(p,directory/p.name)
    shutil.copyfile(HERE/'R11条件深化可信接线.py',directory/'R11条件深化可信接线.py')
    gatepath=directory/'课堂准入核验R5.py'
    gatepath.write_text(helper.wire_gate(gatepath.read_text(encoding='utf-8-sig')),encoding='utf-8')
    gate=load('conditional_actual_overlay_gate',gatepath)
    api=gate.__dict__;rt=gate.recovery
    reg=read(O/'方案/课堂执行/已审课堂活动登记R5.json')
    package=builder.construct(reg, lambda rel:(B/rel).read_bytes())
    reg.update(package['registryAdditions'])
    for rel,data in package['outputs'].items():
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    review_rel='方案/系统维护/20261110-评价闭环R11/独立复核/350十单元内容与费用独立审查.json'
    (root/review_rel).parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(B/review_rel,root/review_rel)
    reg['R11ConditionalDepthBinding']=dict(file=helper.CATALOG,sha256=helper.file_sha(root/helper.CATALOG),
       unitsSHA256=helper.digest(reg[helper.KEY]),sourceConfigSHA256=reg['sourceConfigSHA256'],
       independentReview=True,status='approved',reviewerEvidence='真实正文/静态费独审；运行接线审批仅合成',reportRef=dict(file=review_rel,sha256=helper.file_sha(root/review_rel)))
    test('实际O gate原钩子保留',all(callable(api.get(k)) for k in ('commit_trusted_r11_depth','read_r11_day_receipt','commit_trusted_r11_conditional_depth','check_request')))
    test('实际recovery alias共用同钱包',all(fn.__globals__.get('ordinary_slot_committed') is rt.ordinary_slot_committed
        for fn in vars(rt).values() if callable(fn) and hasattr(fn,'__globals__') and fn.__globals__.get('__file__')==rt.__file__))
    test('目录全部22轮/66角色精确源',bool(helper.validate_catalog(api,reg)))
    figure=next(f for r in helper.rounds(reg).values() for role in r['roles'].values() for f in role.get('figureDisplays',[]))
    figpath=root/figure['file'];figbytes=figpath.read_bytes();figpath.write_bytes(figbytes+b' ')
    reject('教师SVG实际字节漂移拒',lambda:helper.validate_catalog(api,reg));figpath.write_bytes(figbytes)
    original_reg=read(O/'方案/课堂执行/已审课堂活动登记R5.json')
    test('活动343原stage完整不变',reg['activities']==original_reg['activities'] and len(reg['activities'])==343)
    test('原7分支不受目录改变',reg['R11DepthRecoverySpecs']==original_reg['R11DepthRecoverySpecs'])
    state=dict(day=1,formalStarted=True,upgradeFullyAdmitted=True,
        authorization=dict(explicitFormalStart=True,grantedAfterUpgrade=True,sourceUserMessage='SYNTHETIC ONLY'),
        currentStageId=None,recoveryRevision=0,sourceConfigSHA256=reg['sourceConfigSHA256'])
    state=rt.start_occupied_day(reg,state,'2099-01-01T00:00:00Z','SYNTHETIC 开场')
    test('无extension账原完整check不变',not rt.check_runtime_schedule(reg,state),rt.check_runtime_schedule(reg,state))
    review=dict(reviewId='SYNTHETIC:SCENARIO',reviewerEvidence='合成逐日精确审单',downstreamAndRestReview='只替换原公共池、原固定/短休不动',scenarioReservation=True,noStudentFailureClaim=True)
    state=helper.reserve(api,reg,state,[u['unitId'] for u in reg[helper.KEY]],review,True)
    test('事前200完整预约不造失败/结果',sum(a['reservationRemaining'] for a in state['extensionBudgetAllocations'].values())==200 and not state.get('recoveryFailures') and not state.get('extensionRounds'))
    test('原wallet见200且未加旧spent',sum(rt.ordinary_slot_committed(state,s['budgetSlotId']) for s in reg['dayBudgetSlots'])==200 and not state.get('budgetSlotSpentNetMinutes'))
    reject('未来段不能开始',lambda:helper.begin(api,reg,state,'R11-D20-U02-B','probe',dict(sourceMessageId='x',actualSourceInspection='x')))
    for label,change in [('保护卷timed',dict(papers={'P':dict(timerStarted=True,entirePaperFrozen=False,phase='timed')})),
                         ('保护卷续写',dict(papers={'P':dict(timerStarted=True,entirePaperFrozen=False,phase='continuation')})),
                         ('混合卷timed-frozen',dict(assessmentSessions={'M':dict(phase='timed-frozen')})),
                         ('混合卷无提示续写',dict(assessmentSessions={'M':dict(phase='unprompted-continuation')})),
                         ('整卷时间债',dict(paperTimeDebt=[{'real':True}])),('普通超耗未结',dict(actualTimeOverruns={'O':dict(settled=False)}))]:
        reject('实际schema互斥/'+label,lambda change=change:helper.inactive(dict(state,**change)))
    pool1=next(s for s in reg['dayBudgetSlots'] if s['day']==1 and any(e['eventId']==s['budgetSlotId'] and e['kind']=='repair-budget' for e in rt.canonical_schedule(reg)['1']))
    def wallet_reverse():
        clone=copy.deepcopy(state)
        clone['ordinaryBudgetAllocations']={'SYNTHETIC:OVER':dict(review=dict(reviewId='SYNTHETIC:OVER',sourceConfigSHA256=reg['sourceConfigSHA256'],
              reviewerEvidence='合成原普通支付已审',downstreamAndRestReview='合成',day=1,budgetSlotId=pool1['budgetSlotId'],allocations=[dict(stageId=rt.canonical_schedule(reg)['1'][1]['eventId'],additionalMinutes=6,concreteWork='合成普通已预约')]))}
        clone['ordinaryBudgetAllocations']['SYNTHETIC:OVER']['reviewSHA256']=helper.digest(clone['ordinaryBudgetAllocations']['SYNTHETIC:OVER']['review'])
        issues=rt.check_runtime_schedule(reg,clone)
        helper.need(not issues,'；'.join(issues))
    reject('extension预约后原钱包不可重花',wallet_reverse)
    # 构造原基线只在真实原事件到达时放入合成完整稿/核答，原核验器全部实际调用。
    baseline_tasks={}
    for spec in helper.rounds(reg).values():
        for origin in spec['sourceBaselineBindings']:
            for binding in origin['requiredFullBaselines']:
                task=(gate.resolve_learning_task_event(reg,state,binding['taskId'],freeze_milestone_id=binding['freezeMilestoneId'])
                      if binding['kind']=='learning-task' else gate.resolve_original_submission_event(reg,binding['writeStageId']))
                baseline_tasks[task['taskId']]=task
    writes={};checks={}
    for task in baseline_tasks.values():
        writes.setdefault(task['writeStageId'],[]).append(task)
        checks.setdefault(task['checkStageId'],[]).append(task)
    idx=rt.stage_index(reg)
    def clock(s, minutes, label, phase='work'):
        t=dt.datetime.fromisoformat(s['occupiedClock']['lastObservedAtUTC'].replace('Z','+00:00'))+dt.timedelta(minutes=minutes)
        return rt.observe_occupied_time(s,t.isoformat().replace('+00:00','Z'),label,phase,'SYNTHETIC 连续观察')
    def original_write(s,task):
        canonical=task.get('_canonicalSubmission',task)
        sid=canonical['writeStageId'];fid=canonical['freezeMilestoneId']
        if fid in s.get('frozenDrafts',{}):return
        tag=canonical['taskId']
        text='【SYNTHETIC 原基线完整稿】'+tag+'；逐项输出：'+','.join(canonical['outputKeys'])
        msg=dict(messageId='BASE:'+tag,text=text+'。这是最终提交。')
        d=dict(frozen=True,actualDraft=text,attachmentRefs=[],draftVersionId='VERSION:'+tag,submittedAsFinal=True,
               studentMessage=msg,intentReview=dict(sourceMessageId=msg['messageId'],intent='final',reason='合成明确最终提交',quotedEvidence='这是最终提交。',completionBasis='explicitFinalSubmission'))
        d['draftContentSHA256']=gate.draft_content_sha256(d)
        d['submissionBinding']=dict(sourceMessageId=msg['messageId'],draftVersionId=d['draftVersionId'],draftContentSHA256=d['draftContentSHA256'],actualSourceInspection='合成实读')
        s.setdefault('activeAttempts',{})[sid]=dict(attemptId='BASE-ATTEMPT:'+tag,startedEvidence='合成原写开始',sourceConfigSHA256=reg['sourceConfigSHA256'],writeStageId=sid,
           activityId=canonical['costOwner'],writeClosed=True,writeCloseEvidence='合成原写结束',timingObservations=[dict(actualTimerEvidence=dict(endUTC=s['occupiedClock']['lastObservedAtUTC']))])
        d['taskBinding']=gate.learning_draft_binding(reg,s,canonical)
        s.setdefault('frozenDrafts',{})[fid]=d
        for stage in (task['writeStageId'],task['freezeStageId']):
            s.setdefault('completedStages',{})[stage]=dict(complete=True,formal=True,actualCompletionDay=s['day'],actualEvidence='合成原写冻完成')
    def original_check(s, task, before, after, oid):
        d=s['frozenDrafts'][task['freezeMilestoneId']]
        canonical=task.get('_canonicalSubmission',task)
        mats=[m for m in reg['materials'] if m.get('stageId')==task['checkStageId'] and
              ((m.get('requiredDraftBinding',{}).get('learningTaskId')==task['taskId']) or
               any(b.get('learningTaskId')==task['taskId'] for b in m.get('requiredDraftBindings',[])) or
               task['taskId'].startswith('ORIGINAL-WRITE:') and m.get('contentType')=='answer')]
        test('原基线核答材料存在/'+task['taskId'],bool(mats))
        assessment=dict(stageId=task['checkStageId'],activityId=idx[task['checkStageId']][0]['activityId'],materialId=mats[0]['materialId'],action='recordAssessment',audience='teacher',
           studentMessage=d['studentMessage'],intentReview=d['intentReview'],evidence=dict(learningTaskId=task['taskId'],attemptId=d['taskBinding']['attemptId'],
           draftVersionId=d['draftVersionId'],draftContentSHA256=d['draftContentSHA256'],actualDraft=d['actualDraft'],attachmentRefs=d['attachmentRefs'],outputKeys=task['outputKeys'],
           outputChecks=[dict(outputKey=k,status='correct',draftEvidence=d['actualDraft'],mathematicalReason='合成夹具按既定原关系全输出正确',sourceDraftVersionId=d['draftVersionId'],sourceDraftContentSHA256=d['draftContentSHA256']) for k in task['outputKeys']],
           outcome='correct',resultScope='attempt-only',identity='assisted',helpLevel='guided',teacherCheckEvidence='合成逐项数学核验'))
        requests=[assessment]
        if task['taskId'].startswith('ORIGINAL-WRITE:'):
            requests=[]
            for scopeid in task['scopeIds']:
                req=copy.deepcopy(assessment);ev=req['evidence'];ev.pop('learningTaskId')
                ev['scopeId']=scopeid;route=next(r for r in reg['scopeRoutes'] if r['scopeId']==scopeid)
                ev['outputKeys']=route['outputKeys'];ev['outputChecks']=[c for c in ev['outputChecks'] if c['outputKey'] in route['outputKeys']]
                # 完整scope核答材料按实际当前scope准确选，不借其它子问。
                match=[m for m in mats if scopeid in m.get('scopeIds',[]) or m.get('scopeId')==scopeid]
                if match:req['materialId']=match[0]['materialId']
                requests.append(req)
        return requests
    def timed_call(s, operation):
        moment=rt._utc(s['occupiedClock']['lastObservedAtUTC'])
        class FrozenClock(dt.datetime):
            @classmethod
            def now(cls,tz=None):return moment if tz else moment.replace(tzinfo=None)
        with patch('datetime.datetime',FrozenClock):return operation()
    new_frames=[];cas_frames=[];public_begin_frames=[]
    def extension(s,task_id):
        spec=helper.rounds(reg)[task_id];preserved={k:helper.digest(s.get(k)) for k in helper.PROTECTED}
        if task_id=='R11-D20-U01-A':
            bad=copy.deepcopy(s);base=spec['sourceBaselineBindings'][0]['requiredFullBaselines'][0]
            task=baseline_tasks[base.get('taskId') or 'ORIGINAL-WRITE:'+base['writeStageId']]
            bad['completedStages'][task['checkStageId']]['actualEvidence']['actualAssessment']['evidence']['outputChecks'][0]['status']='incorrect'
            reject('原B3实际错而完成旗标真仍拒',lambda:helper.begin(api,reg,bad,task_id,'probe',dict(sourceMessageId='x',actualSourceInspection='x')))
        for action in spec['actions']:
            phase=action['kind']
            s,release=helper.begin(api,reg,s,task_id,phase,dict(sourceMessageId='SYNTHETIC:'+task_id+':'+phase,actualSourceInspection='合成本次动作'))
            if phase=='probe':
                test('probe仅发净题/'+task_id,release==spec['roles']['student'])
                reject('原ordinary入口不能并发/'+task_id,lambda:gate.start_trusted_learning_write(reg,s,'invalid',{},{}))
                reject('原recovery入口不能并发/'+task_id,lambda:rt.begin_execution(reg,s,{},gate.check_request))
                if task_id=='R11-D20-U01-A':new_frames.append(copy.deepcopy(s))
                if task_id=='R11-D20-U01-A':
                    reject('未完段不能换日',lambda:rt.advance_occupied_day(reg,s,2,'2099-01-02T00:00:00Z',{}))
                    reject('提前桥答案拒',lambda:helper.begin(api,reg,s,task_id,'check',dict(sourceMessageId='x',actualSourceInspection='x')))
            if phase=='check':test('CHECK才发本段答案/'+task_id,release==spec['roles']['answer'])
            wait=action.get('includedModelWaitMinutes',action.get('modelWaitIncludedMinutes',0))
            s=clock(s,action['minutes']-wait,task_id+':'+phase+':work')
            if wait:s=clock(s,wait,task_id+':'+phase+':wait','model-wait')
            rec=s['extensionRounds'][task_id];aid=rec['attemptId']
            cp=dict(sourceMessageId='SYNTHETIC:'+task_id+':'+phase,actualEvidence='合成真实动作产物')
            if phase=='probe':cp['probe']=dict(actualFirstDraftOrHelp='合成：新条件第一笔求助',teacherExpressionChecked='合成核表达',originalPrerequisitesStillCorrect=True,classification='new-condition-difficulty')
            if phase=='bridge':cp['actualHelp']=dict(taskId=task_id,attemptId=aid,outputKeys=spec['outputKeys'],actualHelpContent=spec['roles']['bridge']['payload'])
            if phase=='write':
                cp.update(actualDraft='【SYNTHETIC 本段完整新稿】'+spec['roles']['answer']['payload'])
                rec['testWriteMessage']=cp['sourceMessageId']
            if phase=='freeze':
                text=rec['progress'][-1]['actualDraft']
                draft=dict(taskId=task_id,attemptId=aid,sourceMessageId=rec['progress'][-1]['sourceMessageId'],draftVersionId='EXT-VERSION:'+task_id,
                   actualDraft=text,intent='final',outputKeys=spec['outputKeys'],helpHistory=copy.deepcopy(rec['helpHistory']),attachmentRefs=[],frozen=True,submittedAsFinal=True,
                   studentMessage=dict(messageId=rec['progress'][-1]['sourceMessageId'],text=text+'。这是最终提交。'),
                   intentReview=dict(sourceMessageId=rec['progress'][-1]['sourceMessageId'],intent='final',quotedEvidence='这是最终提交。',completionBasis='explicitFinalSubmission',reason='合成明确最终提交'))
                if task_id=='R11-D20-U05-A':
                    svg=root/'合成学生图.svg';svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>合成学生供需对照图附件（非真实学生）</text></svg>',encoding='utf-8')
                    draft['attachmentRefs']=[dict(sourceRef=svg.relative_to(root).as_posix(),sha256=helper.file_sha(svg),studentOrigin=dict(taskId=task_id,attemptId=aid,
                         sourceMessageId=draft['sourceMessageId'],createdBy='student',actualSourceInspection='合成：检查学生本人本轮图提交消息'))]
                draft['draftContentSHA256']=gate.draft_content_sha256(draft)
                draft['submissionBinding']=dict(sourceMessageId=draft['sourceMessageId'],draftVersionId=draft['draftVersionId'],draftContentSHA256=draft['draftContentSHA256'],actualSourceInspection='合成实读最终稿')
                if task_id=='R11-D20-U05-A':
                    invalid=copy.deepcopy(draft);fig=spec['roles']['bridge']['figureDisplays'][0]
                    invalid['attachmentRefs'][0].update(sourceRef=fig['file'],sha256=fig['sha256'])
                    invalid['draftContentSHA256']=gate.draft_content_sha256(invalid);invalid['submissionBinding']['draftContentSHA256']=invalid['draftContentSHA256']
                    reject('教师桥图不可充学生附件',lambda:helper.check_new_draft(api,spec,rec,invalid))
                cp['draft']=draft
                half=copy.deepcopy(cp);half['draft']['studentMessage']['text']='还没写完，请帮我';half['draft']['intentReview']['quotedEvidence']='这是最终提交。'
                reject('半稿/求助不能自动最终/'+task_id,lambda:helper.finish(api,reg,s,half))
                bad=copy.deepcopy(cp);bad['draft']['taskId']='WRONG'
                reject('错task冻稿拒/'+task_id,lambda:helper.finish(api,reg,s,bad))
            if phase=='check':
                frozen=rec['frozen'];draft=frozen['draft']
                cp['assessment']=dict(taskId=task_id,attemptId=aid,draftSHA256=helper.digest(draft),frozenSHA256=helper.digest(frozen),outputChecks=[dict(outputKey=k,
                    taskId=task_id,attemptId=aid,draftContentSHA256=draft['draftContentSHA256'],attachmentSHA256s=[r['sha256'] for r in draft['attachmentRefs']],helpHistorySHA256=helper.digest(rec['helpHistory']),status='correct',draftEvidence=draft['actualDraft'],mathematicalReason='合成逐输出核条件/过程/边界') for k in spec['outputKeys']])
                bad=copy.deepcopy(cp);bad['assessment']['outputChecks'].pop()
                reject('部分输出核答拒/'+task_id,lambda:helper.finish(api,reg,s,bad))
            if phase=='return':cp['methodReturnEvidence']='合成返回原方法且区分新增目标，不改原结果'
            s=helper.finish(api,reg,s,cp)
        test('每轮新稿全部CHECK并返回/'+task_id,s['extensionRounds'][task_id]['status']=='closed')
        test('原稿原核答失败等原事实不变/'+task_id,all(helper.digest(s.get(k))==v for k,v in preserved.items()))
        return s
    for day in range(1,31):
        if day>1:
            # 只通过原advance换日；测试封日时仅使用原时钟封存算法构成合成回执，非正式日结批准。
            clock_value=state['occupiedClock'];clock_value['closed']=True
            clock_value['closeEvidence']=dict(actualEndEvidence='SYNTHETIC 日末',pendingWork=[])
            clock_value['closedSHA256']=rt.object_sha({k:v for k,v in clock_value.items() if k!='closedSHA256'})
            state=rt.advance_occupied_day(reg,state,day,f'2099-01-{day:02d}T00:00:00Z',dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=clock_value['closedSHA256'],pendingWorkCarried=[],actualNextDayOpeningEvidence='SYNTHETIC 次日',remainingScheduleReview='同池未完真实保留'))
        # 每天5另等待也走原有价ordinary allocation，不与新动作内.25重复。
        day_events=rt.canonical_schedule(reg)[str(day)]
        target=next(e['eventId'] for e in day_events if e['eventId'] in idx and e['kind']=='fixed')
        pool=next(s for s in reg['dayBudgetSlots'] if s['day']==day and any(e['eventId']==s['budgetSlotId'] and e['kind']=='repair-budget' for e in day_events))
        rid='SYNTHETIC:GENERAL-WAIT:'+str(day)
        state.setdefault('ordinaryBudgetReviews',{})[rid]=dict(reviewId=rid,runtimeRecoveryRevision=state.get('recoveryRevision',0),sourceConfigSHA256=reg['sourceConfigSHA256'],day=day,budgetSlotId=pool['budgetSlotId'],actualProblemEvidence='合成另等待5分钟真实观察',reviewerEvidence='合成同池审单',downstreamAndRestReview='保三次短休/同日原顺序',allocations=[dict(stageId=target,additionalMinutes=5,concreteWork='课堂额外model-wait')])
        state=rt.allocate_reviewed_ordinary_time(reg,state,rid)
        day_schedule=copy.deepcopy(state['recoverySchedule'][str(day)])
        continuous=maximum=0;rest=0;extension_amount=0
        for event in day_schedule:
            sid=event['eventId'];minutes=event['minutes']
            if event['kind']=='conditional-extension':
                state=extension(state,event['taskId']);extension_amount+=minutes;continuous+=minutes
            elif event['kind']=='repair-budget':
                # 未花5.5留空，不假造已耗。
                pass
            else:
                before=state['occupiedClock']['lastObservedAtUTC']
                if sid in checks:
                    material=next(m for m in reg['materials'] if m.get('stageId')==sid and m.get('contentType')=='answer')
                    check_header=dict(stageId=sid,activityId=idx[sid][0]['activityId'],materialId=material['materialId'],action='release',audience='teacher')
                    if sid=='R5-FIRST:B3#CHECK':public_begin_frames.append((copy.deepcopy(state),copy.deepcopy(check_header)))
                    state=timed_call(state,lambda:helper.begin_original_check(api,reg,state,check_header,dict(sourceMessageId='SYNTHETIC:BEGIN:'+sid,actualSourceInspection='合成原CHECK实际开段')))
                    if sid=='R5-FIRST:B3#CHECK':
                        reject('原CHECK进行中不能封日',lambda:rt.close_occupied_day(state,before,'SYNTHETIC:CLOSE','work',{}))
                        reject('原CHECK进行中不能换日',lambda:rt.advance_occupied_day(reg,state,2,'2099-01-02T00:00:00Z',{}))
                if sid==target:
                    state=clock(state,5,'GENERAL-WAIT:'+str(day),'model-wait');minutes-=5
                oid='BASE-EVENT:'+str(day)+':'+sid
                if minutes:state=clock(state,minutes,oid,'rest' if event['kind']=='necessary-rest' else 'work')
                after=state['occupiedClock']['lastObservedAtUTC']
                if sid in idx and sid not in checks:state.setdefault('completedStages',{}).setdefault(sid,dict(complete=True,formal=True,actualEvidence='SYNTHETIC 原日事件已发生',actualCompletionDay=day))
                for task in writes.get(sid,[]):original_write(state,task)
                if sid in checks:
                    actual_requests=[req for task in checks[sid] for req in original_check(state,task,before,after,oid)]
                    if sid=='R5-FIRST:B3#CHECK':cas_frames.append((copy.deepcopy(state),copy.deepcopy(actual_requests)))
                    if len(actual_requests)>1:
                        reject('联合真实CHECK漏一task/scope拒/'+sid,lambda:timed_call(state,lambda:helper.finish_original_check(api,reg,state,actual_requests[:-1],dict(sourceMessageId='SYNTHETIC:PARTIAL',actualEvidence='合成缺一份'))))
                    if sid=='R5-FIRST:B3#CHECK':
                        for status,outcome in [('incorrect','incorrect'),('unanswered','incomplete'),('unclear','pending')]:
                            wrong=copy.deepcopy(actual_requests);wrong[0]['evidence']['outputChecks'][0]['status']=status;wrong[0]['evidence']['outcome']=outcome
                            observed=timed_call(state,lambda:helper.finish_original_check(api,reg,state,wrong,dict(sourceMessageId='SYNTHETIC:'+status,actualEvidence='合成真实最终'+status)))
                            test('真实原最终'+status+'保真且不解锁',observed['completedStages'][sid]['complete'] is False and observed['recoveryFailures'][sid]['resolved'] is False and helper.digest(wrong[0]) in observed['originalAssessmentArchive'])
                    old_day_work=state.get('daySpentNetMinutes',{}).get(str(day),0);old_clock=state['occupiedClock']['occupiedMinutes']
                    state=timed_call(state,lambda:helper.finish_original_check(api,reg,state,actual_requests,dict(sourceMessageId='SYNTHETIC:CHECK:'+sid,actualEvidence='合成当次全部逐task/scope核答真实产物')))
                    test('真实普通CHECK生产及逐task档案/'+sid,all(helper.digest(req) in state['originalAssessmentArchive'] for req in actual_requests))
                    test('原CHECK stage/day/clock分别守恒/'+sid,abs(state['stageSpentNetMinutes'][sid]-minutes)<1e-7 and abs(state['daySpentNetMinutes'][str(day)]-old_day_work-minutes)<1e-7 and state['occupiedClock']['occupiedMinutes']==old_clock)
                if event['kind']=='necessary-rest':maximum=max(maximum,continuous);continuous=0;rest+=minutes
                else:continuous+=event['minutes']
            maximum=max(maximum,continuous)
        used=state['occupiedClock']['occupiedMinutes']
        issues=rt.check_runtime_schedule(reg,state)
        test('D'+str(day)+'原完整排程check',not issues,issues)
        test('D'+str(day)+'实钟<=300/短休15',used<=300 and rest==15,dict(used=used,rest=rest))
        test('D'+str(day)+'连续窗口<=100（整卷例外）',maximum<=100 or any(e['kind']=='paper-timed' for e in day_schedule),maximum)
        rows.append(dict(day=day,extensionMinutes=extension_amount,generalWait=5,occupiedMinutes=used,rest=rest,longestContinuous=maximum,
                         clockSHA256=helper.digest(state['occupiedClock'])))
    spent=sum(a['spentMinutes'] for a in state['extensionBudgetAllocations'].values())
    ordinary=sum(rt.ordinary_slot_committed(state,s['budgetSlotId']) for s in reg['dayBudgetSlots'])
    test('22轮全关闭十单元完成且不授原问成果',len(state['extensionRounds'])==22 and all(r['status']=='closed' for r in state['extensionRounds'].values()) and all(u['status']=='complete' and u['learningCreditGranted'] is False for u in state['extensions'].values()))
    test('200+150实付350/终身committed350/余5.5',spent==200 and ordinary==350 and abs(sum(s['minutes'] for s in reg['dayBudgetSlots'])-ordinary-5.5)<1e-7,dict(extensionSpent=spent,allCommitted=ordinary,pool=sum(s['minutes'] for s in reg['dayBudgetSlots'])))
    test('全部新动作内部等待11另等待150',sum(sum(o['elapsedMinutes'] for o in t['observations'] if o['phase']=='model-wait') for r in state['extensionRounds'].values() for t in r['actualTimings'])==11)
    frame=copy.deepcopy(new_frames[0]);task_id='R11-D20-U01-A'
    frame=clock(frame,1.5,'SYNTHETIC:NO-BRIDGE-PROBE')
    probe_cp=dict(sourceMessageId='SYNTHETIC:NO-BRIDGE',actualEvidence='合成probe本身已做完',probe=dict(actualFirstDraftOrHelp='合成本题直接完整做出',teacherExpressionChecked='合成核表达',originalPrerequisitesStillCorrect=True,classification='already-complete'))
    frame=helper.finish(api,reg,frame,probe_cp)
    test('probe已完成不造失败不强教',frame['extensionRounds'][task_id]['status']=='no-bridge-needed')
    frame=helper.cancel(api,reg,frame,'R11-D20-U01',dict(sourceMessageId='SYNTHETIC:CANCEL',reason='真实无需桥'))
    test('取消保已花probe1.5且退出pending',helper.committed(helper.allocation_for(frame,task_id))==1.5 and task_id not in helper.pending(frame,1))
    # 原真实chunkTimingEvidence是每chunk一个list；新的非重叠时间须兼容，重用必须拒。
    frame=copy.deepcopy(new_frames[0]);frame=clock(frame,1.5,'SYNTHETIC:REUSED')
    frame['continuations']={'SYNTHETIC:OLD':dict(chunkTimingEvidence={'OLD:CHECK':[dict(clockObservationIds=['SYNTHETIC:REUSED'])]})}
    reject('原补救list已付观察不可复用',lambda:helper.finish(api,reg,frame,probe_cp))
    for phase in ('rest','model-wait'):
        frame=copy.deepcopy(new_frames[0]);frame=clock(frame,1.5,'SYNTHETIC:NO-WORK:'+phase,phase)
        frame=helper.finish(api,reg,frame,dict(probe_cp,actualDraft='合成实际保存的半稿'))
        test('纯'+phase+'保时保稿但不授动作完成',frame['extensionTimeDebts'] and not frame['extensionRounds'][task_id]['actions'] and helper.allocation_for(frame,task_id)['spentMinutes']==1.5)
    overshoot=copy.deepcopy(new_frames[0]);overshoot=clock(overshoot,21,'SYNTHETIC:OVERRUN')
    overshoot=helper.finish(api,reg,overshoot,dict(probe_cp,actualDraft='合成超耗半稿仍保存'))
    test('超耗保21分钟及半稿/欠账冻结',overshoot['extensionTimeDebts'] and overshoot['extensionRounds'][task_id]['progress'][-1]['actualDraft']=='合成超耗半稿仍保存' and helper.allocation_for(overshoot,task_id)['spentMinutes']==21)
    reject('超耗后原普通入口冻结',lambda:gate.start_trusted_learning_write(reg,overshoot,'invalid',{},{}))
    cas_path=root/'合成CAS.json';cas_path.write_text(json.dumps(dict(day=None,formalStarted=False)),encoding='utf-8')
    cas_sha=helper.file_sha(cas_path)
    rt.atomic_runtime_update(cas_path,cas_sha,lambda s:dict(s,syntheticReservation=True))
    reject('CAS旧SHA不落半笔',lambda:rt.atomic_runtime_update(cas_path,cas_sha,lambda s:dict(s,invalid=True)))
    test('CAS冲突保已提交事实',read(cas_path)==dict(day=None,formalStarted=False,syntheticReservation=True))
    # 仅隔离根模拟整体准入答复以触发真实公开dispatch/同锁CAS；源/控制SHA、
    # 课堂授权、原完整check_request、稿/时钟均仍执行。不是实际开课/准入批准。
    regpath=root/'方案/课堂执行/已审课堂活动登记R5.json';regpath.write_text(json.dumps(reg,ensure_ascii=False),encoding='utf-8')
    version=root/'当前版本.json';version.write_text('{"synthetic":true}',encoding='utf-8')
    admission=root/'方案/课堂执行/R5当前升级准入.json'
    admission.write_text(json.dumps(dict(fullAdmission=True,syntheticOnly=True,approvedSourceHashes={
        helper.CATALOG:helper.file_sha(root/helper.CATALOG),review_rel:helper.file_sha(root/review_rel),
        '方案/课堂执行/R11条件深化可信接线.py':helper.file_sha(directory/'R11条件深化可信接线.py')})),encoding='utf-8')
    runpath=root/'方案/课堂执行/正式课堂运行证据R5.json'
    controls_before={p:helper.file_sha(p) for p in (regpath,version,admission)}
    final_frame,requests=cas_frames[0]
    initial,begin_header=public_begin_frames[0]
    initial.pop('upgradeFullyAdmitted',None)
    for status,outcome in [('incorrect','incorrect'),('unanswered','incomplete'),('unclear','pending')]:
        reqs=copy.deepcopy(requests);reqs[0]['evidence']['outputChecks'][0]['status']=status;reqs[0]['evidence']['outcome']=outcome
        runpath.write_text(json.dumps(initial,ensure_ascii=False),encoding='utf-8')
        expected=helper.file_sha(runpath)
        with patch.dict(api,inspect_current=lambda:dict(allowed=True,syntheticOnly=True)):
            start=timed_call(initial,lambda:api['commit_trusted_r11_conditional_depth']('begin-original-check',expected,dict(request=begin_header,evidence=dict(sourceMessageId='SYNTHETIC:PUBLIC-BEGIN:'+status,actualSourceInspection='合成公开原CHECK开段'))))
            observed=timed_call(start['runtime'],lambda:api['commit_trusted_r11_conditional_depth']('observe',start['afterSHA256'],dict(observedAtUTC=final_frame['occupiedClock']['lastObservedAtUTC'],observationId='SYNTHETIC:PUBLIC-CLOCK:'+status,phase='work',evidence='合成公开原CHECK真实时钟')))
            committed=timed_call(observed['runtime'],lambda:api['commit_trusted_r11_conditional_depth']('finish-original-check',observed['afterSHA256'],dict(requests=reqs,checkpoint=dict(sourceMessageId='SYNTHETIC:PUBLIC:'+status,actualEvidence='合成公开事务'+status))))
        stored=read(runpath);sid='R5-FIRST:B3#CHECK'
        test('真实公开commit/CAS保存最终'+status,stored==committed['runtime'] and stored['completedStages'][sid]['complete'] is False and helper.digest(reqs[0]) in stored['originalAssessmentArchive'] and not stored['recoveryFailures'][sid]['resolved'])
        test('公开准入派生不写持久布尔/'+status,'upgradeFullyAdmitted' not in stored)
        test('公开producer保原冻稿/其它历史/'+status,stored['frozenDrafts']==initial['frozenDrafts'] and all(v==stored['completedStages'][k] for k,v in initial['completedStages'].items()))
        reject('公开CAS旧SHA拒/'+status,lambda:timed_call(initial,lambda:rt.atomic_runtime_update(runpath,expected,lambda v:dict(v,invalid=True))))
    test('公开CAS源控制均未改',all(helper.file_sha(p)==h for p,h in controls_before.items()))
    real_gate=load('strict_real_closed_gate',B/'方案/课堂执行/课堂准入核验R5.py')
    original_root=api['B'];original_inspector=api['inspect_current']
    api['B']=B;api['inspect_current']=real_gate.inspect_current
    before=helper.file_sha(B/'方案/课堂执行/正式课堂运行证据R5.json')
    reject('实际未开课公开入口拒写',lambda:api['commit_trusted_r11_conditional_depth']('prepare',before,dict(unitId='R11-D20-U01',review={})))
    test('实际未开课运行字节不变',before==helper.file_sha(B/'方案/课堂执行/正式课堂运行证据R5.json'))
    api['B']=original_root;api['inspect_current']=original_inspector
    return dict(extensionSpent=spent,committed=ordinary,remaining=5.5,rounds=22,units=10,days=30,
                runtimeDigest=helper.digest(state),gateSHA256=helper.file_sha(gatepath),helperSHA256=helper.file_sha(HERE/'R11条件深化可信接线.py'))


try:
    with tempfile.TemporaryDirectory(prefix='.conditional-clock-',dir=HERE) as temporary:
        result=run(Path(temporary))
except Exception as exc:
    errors.append(dict(error=str(exc),traceback=traceback.format_exc()));result={}
report=dict(passed=not errors,tests=tests,rows=rows,errors=errors,result=result,
            scope='作者运行测试；原gate检查实际调用；全部稿/授权/时间/审单均合成，非学生事实，不自授内容或安装批准',
            formalFactsWritten=False,installed=False)
(HERE/'条件深化实付合成核验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(dict(passed=report['passed'],tests=len(tests),rows=len(rows),errors=errors),ensure_ascii=False))
if errors:raise SystemExit(1)
