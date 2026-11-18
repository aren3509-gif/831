"""第1天旧冻稿的核答证据附录：完成核答与全部答对严格分开。

A1只归档精确旧逐输出证据；其余四稿须在第1天续通过原钱包实付补核。
本模块不重写原CHECK、旧稿、旧占用或封存pending快照，不授独立/保持/迁移。
"""
from pathlib import Path
import copy
import hashlib
import json
import math
import inspect
import sys
sys.dont_write_bytecode = True

MODULE = '方案/课堂执行/第1天原稿补核答可信接线.py'
APPENDIX = '方案/系统维护/20261116-第二轮复核修订/A1历史逐输出核答证据附录.json'
APPENDIX_SHA = '3f7d4cc41b2004059fce865746f0af8b4c7d94fea81244f303f8928a1ccda6cb'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
A1 = 'R5-FIRST:A1'
FROZEN_SHA = {'R5-FIRST:A1': '35fab03b3ca3b073e5931b5c53dca3729f0f28a93f3fa6a77139f40b99cd309c', 'R5-TOOL:T08.base:powers': 'c4bc88c43538c26e13835c10064cfacb78933dd75b28572acc722c5c165a5ac8', 'GUIDED:R5-FIRST:A2#ROUND': '543db43b5dfe49857458dc0c10035264db26096e761eb23c3a37341a72c05b01', 'GUIDED:R5-FIRST:A3#ROUND': '7ba2f8751769d074d7842c3ae8d89e64fdfea267379b94b4afc69f200bd27878', 'GUIDED:R5-FIRST:B1#ROUND': '410c69d27ac6e0701d1b4c82c1be335802062fe84e62be0e64b60368be6e9f6d'}
CHECK_SHA = {'R5-FIRST:A1': 'aeffd618d78b9640ba24383aa79c1f84724317dfae00706fd732a2597512924d', 'R5-TOOL:T08.base:powers': 'f4836d5417fc6e6b92be1273d915da47bda866137f36f8e13628b21d16ef496b', 'GUIDED:R5-FIRST:A2#ROUND': 'fd3696f09aac80917bbbea2d25a5f4774c535b322a25ba7f46b7796b69774619', 'GUIDED:R5-FIRST:A3#ROUND': '7c99d8fdbb0263fa72faa84efba9c5b9ebc955312ae804a92053edbbf04e984e', 'GUIDED:R5-FIRST:B1#ROUND': '5112b803d9add01422b442b2870197e62d4eb31357b850d64952bffd7c55ce0a'}
QUESTIONS = {
 'R5-TOOL:T08.base:powers': ['negative-power', 'fractional-power', 'zero-negative-power'],
 'GUIDED:R5-FIRST:A2#ROUND': ['budget-used-up', 'quantities-from-spending', 'comparison-expression'],
 'GUIDED:R5-FIRST:A3#ROUND': ['two-spending-amounts', 'two-quantities', 'original-utility', 'global-bound-and-attainment'],
 'GUIDED:R5-FIRST:B1#ROUND': ['three-spending-amounts', 'budget-and-money-unit', 'three-quantity-recoveries'],
}
EPS = 1e-7


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def need(ok, message):
    if not ok:
        raise ValueError('第1天旧稿补核答：' + message)


def amount(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def task_and_draft(api, registry, runtime, task_id):
    need(task_id in FROZEN_SHA, '仅可核本轮精确五份第1天旧稿')
    found = [t for t in registry['learningTasks'] if t['taskId'] == task_id]
    need(len(found)==1, '旧稿task在当前登记缺失或不唯一')
    task = api['resolve_learning_task_event'](registry, runtime, task_id, stage_id=found[0]['checkStageId'])
    draft = runtime.get('frozenDrafts', {}).get(task['freezeMilestoneId'], {})
    need(digest(draft) == FROZEN_SHA[task_id], '旧稿版本、内容、任务或受助身份已变化')
    need(digest(runtime.get('completedStages', {}).get(task['checkStageId'], {})) == CHECK_SHA[task_id],
         '旧核答签字已改变，不准冒为本批原证据')
    issues = api['check_bound_learning_draft'](registry, runtime, {'requiredDraftBinding':dict(
        version=1, learningTaskId=task_id, freezeMilestoneId=task['freezeMilestoneId'])})
    need(not issues, '原冻结身份核验未过：' + '；'.join(issues))
    return task, draft


def original_feedback_view(runtime, task):
    """复核已经转存的旧稿核答，原稿、新稿和各自尝试均从真实记录取。"""
    key, write, check = task['freezeMilestoneId'], task['writeStageId'], task['checkStageId']
    tid = task['taskId']
    drafts = [d for d in runtime.get('frozenDraftHistory', {}).get(key, []) if digest(d) == FROZEN_SHA[tid]]
    if not drafts:
        return None
    need(len(drafts) == 1, '历史原稿不唯一')
    draft = drafts[0]
    attempts = [a for a in runtime.get('attemptHistory', {}).get(write, [])
                if a.get('attemptId') == draft['taskBinding']['attemptId']]
    signatures = [s for s in runtime.get('stageCompletionHistory', {}).get(check, []) if digest(s) == CHECK_SHA[tid]]
    need(len(attempts) == len(signatures) == 1, '旧稿对应的历史尝试或原核答签字缺失')
    view = copy.deepcopy(runtime)
    view['frozenDrafts'][key] = draft
    view['activeAttempts'][write] = attempts[0]
    view['completedStages'][check] = signatures[0]
    view['frozenDraftHistory'][key].remove(draft)
    return view


def frozen_binding(task, draft):
    return dict(taskId=task['taskId'], checkStageId=task['checkStageId'],
        freezeMilestoneId=task['freezeMilestoneId'], frozenRecordSHA256=digest(draft),
        draftVersionId=draft['draftVersionId'], draftContentSHA256=draft['draftContentSHA256'],
        attemptId=draft['taskBinding']['attemptId'])


def appendix(root):
    path = Path(root) / APPENDIX
    need(file_sha(path) == APPENDIX_SHA, 'A1已审历史证据附录变化')
    data = json.loads(path.read_text(encoding='utf-8'))
    for name, sha in data['sourceHashes'].items():
        need(file_sha(Path(root)/name) == sha, 'A1原始证据文件变化：' + name)
    return data


def archive_a1(api, registry, runtime):
    data = appendix(api['B'])
    task, draft = task_and_draft(api, registry, runtime, A1)
    need(runtime.get('day') == 1 and runtime.get('formalStarted') is True, '仅补现有第1天旧核答')
    need(A1 not in runtime.get('historicalFeedbackBindings', {}), 'A1已归档，不重复改签')
    record = data['expectedRecord']
    need(all(record.get(k) == v for k,v in frozen_binding(task,draft).items()), 'A1附录稿身份不符')
    need(digest(data['existingCheck']) == record['existingCheckSHA256'] == CHECK_SHA[A1], 'A1旧CHECK摘要不符')
    need(set(x['outputKey'] for x in record['outputReviews']) == set(task['outputKeys']) and
         len(record['outputReviews']) == len(task['outputKeys']), 'A1原逐输出覆盖不完整')
    new = copy.deepcopy(runtime)
    new.setdefault('historicalFeedbackBindings', {})[A1] = copy.deepcopy(record)
    return new


def inactive(api, runtime, allow_debt=False):
    need(not runtime.get('supplementalFeedbackActiveExecution'), '已有补核段，先保真结束')
    need(allow_debt or not runtime.get('supplementalFeedbackTimeDebts'), '补核实际超耗未结')
    for key in ('originalCheckActiveExecution', 'recoveryActiveExecution', 'extensionActiveExecution',
                'normalTimeDebt', 'paperTimeDebt', 'extensionTimeDebts'):
        need(not runtime.get(key), '先处理原动作或时间债：' + key)
    need(not any(not a.get('writeClosed') for a in runtime.get('activeAttempts', {}).values()), '原作答仍在进行')
    need(not api['recovery'].pending_time_overruns(runtime), '原实际超耗未结')
    need(not any(p.get('timerStarted') and not p.get('entirePaperFrozen') for p in runtime.get('papers',{}).values()), '保护整卷尚在作答')
    need(not any(p.get('phase')!='complete' for p in runtime.get('assessmentSessions',{}).values()), '混合卷尚未完成')


def valid_session(api, runtime, allow_overrun=False):
    clock = runtime.get('occupiedClock', {})
    session = clock.get('continuationSession')
    need(runtime.get('day') == 1 and type(session) is int and session >= 1 and not clock.get('closed'),
         '四份现场补核只能在已开始的第1天续时段执行')
    need(not clock.get('paused'), '用户已暂停，不能补发核答')
    need(not api['recovery'].check_occupied_clock(runtime, allow_overrun=allow_overrun), '原续课时钟不一致或未授权超时')
    return clock


def allocate_supplemental_time(api, registry, runtime, review_id):
    """原1093钱包体的精确四稿审单适配，仅待执行时限取原真实占用余额。"""
    rt=api['recovery']
    need(hashlib.sha256(inspect.getsource(rt._legacy_allocate_reviewed_ordinary_time).encode()).hexdigest()=='130003ea81a2abef787964d499c00e579669e78396edbf6c5fe1c7f5487e694c', '原钱包源码变化，须重新差分审本窄适配')
    need(not runtime.get('extensionActiveExecution') and not runtime.get('originalCheckActiveExecution') and not runtime.get('extensionTimeDebts'), '原钱包并发保护不允许此时追加')
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    need(review.get('supplementalOnly') is True and review.get('budgetSlotId')=='R5:DAY:01:REPAIR' and
         str(review_id).startswith('SUPPLEMENTAL-FEEDBACK:') and len(review.get('allocations',[]))==1,
         '只有本模块构造的精确补核审单可用此时限适配')
    need(review and review.get('reviewId')==review_id and
         review.get('runtimeRecoveryRevision')==runtime.get('recoveryRevision',0) and
         review.get('sourceConfigSHA256')==registry.get('sourceConfigSHA256') and
         review.get('day')==runtime.get('day') and review.get('actualProblemEvidence') and
         review.get('reviewerEvidence') and review.get('downstreamAndRestReview'), '原钱包当前版本/审单/后继审查不符')
    need(review_id not in runtime.get('ordinaryBudgetAllocations',{}), '原钱包审单不得重复支付')
    need(not rt.check_clock(runtime), '原真实时钟不允许继续；不能以计划余额抵300外占用')
    sid=review['budgetSlotId'];source=next((x for x in registry.get('dayBudgetSlots',[]) if x['budgetSlotId']==sid),{})
    value=sum(a.get('additionalMinutes',0) for a in review['allocations'])
    used=runtime.get('budgetSlotSpentNetMinutes',{}).get(sid,0)
    reserved=sum(runtime.get('continuationSlotReservations',{}).get(sid,{}).values())
    need(source.get('day')==runtime.get('day') and rt.minutes(value) and value>0 and
         used+reserved+rt.ordinary_slot_committed(runtime,sid)+value<=source.get('minutes',0)+EPS,
         '原本日池已花/预约/普通与条件深化承诺后容量不足')
    already=review.get('alreadyIncurredMinutes',0)
    # 唯一语义差分：原runtime.remainingNetMinutes替换为原可信占用时钟当前余额。
    need(rt.minutes(already) and already<=value and value-already<=rt.occupied_remaining_now(runtime)+EPS,
         '未来预算超过本续段真实余额/当次授权，已发生与未发生分钟分开')
    new=copy.deepcopy(runtime)
    new.setdefault('ordinaryBudgetAllocations',{})[review_id]={'review':copy.deepcopy(review),'reviewSHA256':digest(review)}
    if 'recoverySchedule' in new:
        events=new['recoverySchedule'][str(new['day'])]
        next(x for x in events if x['eventId']==sid)['minutes']-=value
        for allocation in review['allocations']:
            rt._occupied_target(events,allocation['stageId'])['minutes']+=allocation['additionalMinutes']
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    need(not rt.check_runtime_schedule(registry,new), '原钱包实际有价日账/条件深化联动守恒失败')
    return new


def reserve(api, registry, runtime, task, check_id, value, review, already=0, suffix='begin'):
    need(amount(value) and value > 0, '补核预算必须为正实价')
    need(all(isinstance(review.get(k), str) and review[k].strip() for k in (
        'actualUnspentUnreservedEvidence', 'reviewerEvidence', 'downstreamAndRestReview', 'actualProblemEvidence')),
        '须真实未花未预约、问题、后继及必要休息的当次审查，不把计划余额当实测节余')
    rid = 'SUPPLEMENTAL-FEEDBACK:' + check_id + ':' + suffix
    need(rid not in runtime.get('ordinaryBudgetReviews', {}), '补核审单ID重复')
    slot = 'R5:DAY:01:REPAIR'
    remaining = api['recovery'].occupied_remaining_now(runtime)
    need(value - already <= remaining + EPS, '本续段剩余及当次超时授权不足，不能借后日300分钟')
    old = copy.deepcopy(runtime)
    old.setdefault('ordinaryBudgetReviews', {})[rid] = dict(reviewId=rid,
        runtimeRecoveryRevision=runtime.get('recoveryRevision',0), sourceConfigSHA256=registry['sourceConfigSHA256'],
        day=1, budgetSlotId=slot, allocations=[dict(stageId=task['checkStageId'], additionalMinutes=value,
        concreteWork='仅核已冻结原稿，不重讲不重写：' + task['taskId'])],
        alreadyIncurredMinutes=already, remainingWorkMinutes=value-already,
        actualProblemEvidence=review['actualProblemEvidence'], reviewerEvidence=review['reviewerEvidence'],
        downstreamAndRestReview=review['downstreamAndRestReview'],
        actualUnspentUnreservedEvidence=review['actualUnspentUnreservedEvidence'],
        supplementalFeedbackId=check_id, supplementalOnly=True)
    # 原钱包保旧已花/预约/条件深化承诺，目标为同日原CHECK的有价追加，不重用旧CHECK分钟。
    new = allocate_supplemental_time(api,registry,old,rid)
    need(not api['recovery'].check_runtime_schedule(registry,new), '追加后原有价日账不守恒')
    return new, rid


def begin(api, registry, runtime, payload):
    inactive(api,runtime)
    clock = valid_session(api,runtime)
    tid = payload.get('taskId')
    need(tid in QUESTIONS, '现场补核只接受T08、A2、A3、B1四稿')
    task, draft = task_and_draft(api,registry,runtime,tid)
    previous=feedback_issues(api,registry,runtime,task)
    if previous is not None:
        need(previous and feedback_issues(api,registry,runtime,task,allow_pending=True)==[],
             '该旧稿已核清或已有附录结构失配；不重复收费或绕过失配')
    need(payload.get('binding') == frozen_binding(task,draft), '开段须准确原冻稿版本/内容/attempt，不能借稿')
    cid = payload.get('checkId')
    need(isinstance(cid,str) and cid.strip() and cid not in runtime.get('supplementalFeedbackTiming', {}), '缺唯一补核ID')
    evidence = payload.get('beginEvidence', {})
    need(all(evidence.get(k) for k in ('sourceMessageId','actualSourceInspection','feedbackScope')),
         '须当次实际补核开段消息和原稿范围')
    need(evidence.get('noReteachingOrRewriting') is True, '补核不得重讲或要求重写')
    material = next((m for m in registry['materials'] if m['materialId'] == payload.get('materialId')), {})
    need(material.get('activityId') == task['costOwner'] and material.get('stageId') == task['checkStageId'] and
         material.get('contentType') == 'answer' and material.get('audience') == 'teacher' and material.get('reviewEvidence'),
         '补核只读原已审CHECK答案材料，不开新题或新讲解')
    new, rid = reserve(api,registry,runtime,task,cid,payload.get('plannedMinutes'),payload.get('budgetReview',{}))
    new['supplementalFeedbackActiveExecution'] = dict(checkId=cid,taskId=tid,binding=frozen_binding(task,draft),
        materialId=material['materialId'], materialSHA256=digest(material), sequence=clock['sequence'],
        startUTC=clock['lastObservedAtUTC'], occupiedMinutes=clock['occupiedMinutes'],
        clockStartedAtUTC=clock['startedAtUTC'], sourceConfigSHA256=registry['sourceConfigSHA256'],
        plannedMinutes=payload['plannedMinutes'], budgetReviewIds=[rid], beginEvidence=copy.deepcopy(evidence))
    return new


def validate_checks(task_id, payload):
    checks = payload.get('subquestionChecks', [])
    expected = QUESTIONS[task_id]
    need(len(checks) == len(expected) and [x.get('questionId') for x in checks] == expected,
         '须按原题逐小问核答，batch键不能冒整段全部输出')
    for row in checks:
        need(row.get('status') in ('correct','incorrect','unanswered','unclear','pending-review'), '补核状态不明')
        need(row.get('draftEvidence') and row.get('mathematicalReason'), '每小问须原稿位置及判读理由，漏答不记为答错')
        need(row.get('reasonCode') not in ('different-from-reference-only','reference-route-match-only'), '不得凭照范文判对错')
    score = payload.get('estimatedScoreRate')
    need(amount(score) and score <= 1 and payload.get('scoreBasis') == 'teacher-estimate-not-official',
         '须0—1教师估计得分率并标非官方评分')
    loss = payload.get('lossReasons')
    need(isinstance(loss,list) and all(isinstance(x,str) and x.strip() for x in loss), '须列丢分原因，满分可为空表')
    need(all(x['status']=='correct' for x in checks) or bool(loss), '有错漏或待核时须写丢分/不确定原因')
    need(payload.get('sourceMessageId') and payload.get('actualFeedbackEvidence'), '缺真实补核消息及实际发出的反馈')
    return checks


def claimed_ids(runtime):
    claimed = {key.split(':',1)[1] for key in runtime.get('extensionClockClaimIds',{}) if ':' in key}
    for container in ('stageTimingEvidence','supplementalFeedbackTiming'):
        for entries in runtime.get(container,{}).values():
            for entry in (entries if isinstance(entries,list) else [entries]):
                claimed.update(entry.get('clockObservationIds',[]))
    return claimed


def historical_clock_view(runtime, source_clock):
    """把运行账临时投影回补核所在续段：时钟取该段，续段历史和续时授权截到该段为止。
    第2个及以后续段打开后，前段补核的续时观察仍按前段自己的历史和授权核，不借也不受后段影响。"""
    view=copy.deepcopy(runtime);view['day']=1;view['occupiedClock']=copy.deepcopy(source_clock)
    session=source_clock.get('continuationSession')
    history=runtime.get('occupiedContinuationHistory',{}).get('1',[])
    need(type(session) is int and 1<=session<=len(history), '补核原时钟不是已登记续段')
    previous=history[session-1]
    need(previous.get('recordSHA256')==digest({k:v for k,v in previous.items() if k!='recordSHA256'}) and
         source_clock.get('continuationSourceClosedSHA256')==previous['clock']['closedSHA256'],
         '补核原时钟与前段封存证据不相符')
    view.setdefault('occupiedContinuationHistory',{})['1']=copy.deepcopy(history[:session])
    view['continuationOvertimeGrants']=[copy.deepcopy(g) for g in runtime.get('continuationOvertimeGrants',[])
                                        if (g.get('continuationSession') or 0)<=session]
    return view


def feedback_phase_allowed(api, runtime, observation):
    if observation.get('phase') in ('work','model-wait'):
        return True
    if observation.get('phase') != 'other':
        return False
    # 原续课grants完整核用户原话/时刻/本session/指纹；仅其精确other观察可计费。
    api['recovery'].user_overtime_grant_minutes(runtime)
    clock=runtime.get('occupiedClock',{})
    grants=[g for g in runtime.get('continuationOvertimeGrants',[]) if g.get('observationId')==observation.get('observationId')]
    return len(grants)==1 and all((
        grants[0].get('grantSHA256')==digest({k:v for k,v in grants[0].items() if k!='grantSHA256'}),
        grants[0].get('continuationSession')==clock.get('continuationSession'),
        grants[0].get('continuationStartedAtUTC')==clock.get('startedAtUTC'),
        grants[0].get('previousClosedSHA256')==clock.get('continuationSourceClosedSHA256'),
        grants[0].get('grantedAtUTC')==observation.get('toUTC'),
        grants[0].get('sourceReview')==observation.get('evidence')))


def finish(api, registry, runtime, payload):
    active = runtime.get('supplementalFeedbackActiveExecution', {})
    need(active and payload.get('checkId') == active['checkId'], '补核未开始或ID不符')
    clock = valid_session(api,runtime,allow_overrun=True)
    task,draft = task_and_draft(api,registry,runtime,active['taskId'])
    need(active['binding'] == frozen_binding(task,draft) and active['clockStartedAtUTC'] == clock['startedAtUTC'], '开段后原稿或续课时段变化')
    material=next((m for m in registry['materials'] if m['materialId']==active['materialId']),{})
    need(digest(material)==active['materialSHA256'] and registry['sourceConfigSHA256']==active['sourceConfigSHA256'], '开段后已审核答材料变化，先核新来源')
    checks = validate_checks(task['taskId'],payload)
    obs = [o for o in clock['observations'] if o['sequence'] > active['sequence']]
    need(obs and obs[0]['fromUTC'] == active['startUTC'] and
         all(feedback_phase_allowed(api,runtime,o) for o in obs), '补核仅用原工作/等待及本session精确继续授权观察，不冒短休或任意other')
    # 原clock检查负责真实暂停间隙，当前占用差额必须正好等于实际观察合计。
    occupied = sum(o['elapsedMinutes'] for o in obs)
    work = sum(o['elapsedMinutes'] for o in obs if o['phase'] == 'work')
    need(work > 0 and abs(clock['occupiedMinutes']-active['occupiedMinutes']-occupied)<EPS,
         '纯等待或未记录的时钟差不能冒实际核答')
    ids = [o['observationId'] for o in obs]
    need(len(ids)==len(set(ids)) and not set(ids)&claimed_ids(runtime), '同一真实分钟已由另一动作付费，不重复使用')
    new = copy.deepcopy(runtime)
    new.pop('supplementalFeedbackActiveExecution')
    paid = occupied <= active['plannedMinutes'] + EPS and not api['recovery'].check_occupied_clock(runtime)
    timing = dict(checkId=active['checkId'],taskId=task['taskId'],clockStartedAtUTC=clock['startedAtUTC'],
        startUTC=active['startUTC'],endUTC=clock['lastObservedAtUTC'],clockObservationIds=ids,
        observations=copy.deepcopy(obs),occupiedMinutes=occupied,workMinutes=work,
        plannedMinutes=active['plannedMinutes'],budgetReviewIds=copy.deepcopy(active['budgetReviewIds']),
        beginEvidence=copy.deepcopy(active['beginEvidence']),materialId=active['materialId'],materialSHA256=active['materialSHA256'])
    new.setdefault('supplementalFeedbackTiming',{})[active['checkId']] = timing
    for oid in ids:
        new.setdefault('extensionClockClaimIds',{})['1:'+oid]='SUPPLEMENTAL-FEEDBACK:'+active['checkId']
    new.setdefault('daySpentNetMinutes',{})['1'] = runtime.get('daySpentNetMinutes',{}).get('1',0)+work
    complete = paid and all(row['status'] in ('correct','incorrect','unanswered') for row in checks)
    record = dict(schema='d1-paid-supplemental-feedback-v1',checkId=active['checkId'],
        binding=frozen_binding(task,draft),timingSHA256=digest(timing),subquestionChecks=copy.deepcopy(checks),
        sourceMessageId=payload['sourceMessageId'],actualFeedbackEvidence=payload['actualFeedbackEvidence'],
        estimatedScoreRate=payload['estimatedScoreRate'],scoreBasis=payload['scoreBasis'],lossReasons=copy.deepcopy(payload['lossReasons']),
        feedbackPerformed=complete,budgetSettled=paid,allOutputsCorrect=False,learningCreditGranted=False,
        independentCreditGranted=False,retentionCreditGranted=False,transferCreditGranted=False,
        identity='仅核答完成；逐问结果原样保留，不据此授全对、独立或保持')
    record['recordSHA256']=digest(record)
    new.setdefault('supplementalFeedbackBindings',{}).setdefault(task['taskId'],[]).append(record)
    if not paid:
        new.setdefault('supplementalFeedbackTimeDebts',{})[active['checkId']]=dict(taskId=task['taskId'],
            checkId=active['checkId'],actualOccupiedMinutes=occupied,plannedMinutes=active['plannedMinutes'],
            recordSHA256=record['recordSHA256'],reason='超预约或本续段未获当次超时授权；原时钟保真，未清核答欠项')
    return new


def settle(api, registry, runtime, payload):
    inactive(api,runtime,allow_debt=True)
    valid_session(api,runtime)
    cid=payload.get('checkId');debt=runtime.get('supplementalFeedbackTimeDebts',{}).get(cid)
    need(debt, '没有该补核时间债')
    task,draft=task_and_draft(api,registry,runtime,debt['taskId'])
    entries=runtime['supplementalFeedbackBindings'][task['taskId']]
    record=next((r for r in entries if r['checkId']==cid and r['recordSHA256']==debt['recordSHA256']),None)
    need(record, '补核时间债与原记录失配')
    new=copy.deepcopy(runtime)
    shortage=max(0,debt['actualOccupiedMinutes']-debt['plannedMinutes'])
    if shortage > EPS:
        new,rid=reserve(api,registry,new,task,cid,shortage,payload.get('budgetReview',{}),already=shortage,suffix='settle')
        new.setdefault('supplementalFeedbackTimingHistory',{}).setdefault(cid,[]).append(copy.deepcopy(new['supplementalFeedbackTiming'][cid]))
        new['supplementalFeedbackTiming'][cid]['budgetReviewIds'].append(rid)
    # 不重写首次未结记录，追加结算版本，前条及债快照保历史。
    settled=copy.deepcopy(record);settled['budgetSettled']=True
    settled['feedbackPerformed']=all(r['status'] in ('correct','incorrect','unanswered') for r in settled['subquestionChecks'])
    settled['timingSHA256']=digest(new['supplementalFeedbackTiming'][cid]);settled['settlesRecordSHA256']=record['recordSHA256']
    settled.pop('recordSHA256');settled['recordSHA256']=digest(settled)
    new['supplementalFeedbackBindings'][task['taskId']].append(settled)
    new.setdefault('supplementalFeedbackTimeDebtHistory',[]).append(copy.deepcopy(debt))
    del new['supplementalFeedbackTimeDebts'][cid]
    return new


def feedback_issues(api, registry, runtime, task, allow_pending=False, include_archived=False):
    """None走原核答协议；[]只证明此精确旧稿已核答，不证明全部正确。"""
    tid=task['taskId']
    if tid not in FROZEN_SHA:
        return None
    record=runtime.get('historicalFeedbackBindings',{}).get(tid) if tid==A1 else None
    entries=runtime.get('supplementalFeedbackBindings',{}).get(tid,[]) if tid in QUESTIONS else []
    if record is None and not entries:
        return None
    try:
        view = original_feedback_view(runtime, task)
        if view is not None and not include_archived:
            return None  # 新稿回到原逐输出核答和补救协议。
        original_task,draft=task_and_draft(api,registry,view or runtime,tid)
        need(all(task.get(k)==original_task.get(k) for k in ('checkStageId','writeStageId','freezeMilestoneId','costOwner')), '不是这五稿的原执行事件，不能借旧附录')
        if tid==A1:
            need(record==appendix(api['B'])['expectedRecord'], 'A1历史附录绑定不符')
            return []
        record=entries[-1]
        need(record.get('binding')==frozen_binding(original_task,draft),'补核绑定旧稿不符')
        need(record.get('recordSHA256')==digest({k:v for k,v in record.items() if k!='recordSHA256'}),'补核附录指纹不符')
        need(record.get('budgetSettled') is True and (record.get('feedbackPerformed') is True or
             (allow_pending and record.get('feedbackPerformed') is False and any(r.get('status') in ('unclear','pending-review') for r in record.get('subquestionChecks',[])))), '补核尚有待核或未结实际时间债')
        need(all(record.get(k) is False for k in ('allOutputsCorrect','learningCreditGranted','independentCreditGranted','retentionCreditGranted','transferCreditGranted')),'补核不得自动授通过/独立/保持')
        validate_checks(tid,record)
        timing=runtime.get('supplementalFeedbackTiming',{}).get(record['checkId'],{})
        need(record['timingSHA256']==digest(timing) and timing.get('workMinutes',0)>0,'补核未绑定正实耗原时钟')
        need(timing.get('beginEvidence',{}).get('noReteachingOrRewriting') is True and timing['beginEvidence'].get('sourceMessageId'), '缺真实补核开段证据')
        need(timing.get('observations') and timing['startUTC']==timing['observations'][0]['fromUTC'] and timing['endUTC']==timing['observations'][-1]['toUTC'], '补核观察的起止不符')
        clocks=[runtime.get('occupiedClock',{})]+[x['clock'] for x in runtime.get('occupiedContinuationHistory',{}).get('1',[])]
        clocks+=list(runtime.get('occupiedClockHistory',{}).values())
        matching=[c for c in clocks if c.get('startedAtUTC')==timing['clockStartedAtUTC'] and c.get('day')==1 and
                  type(c.get('continuationSession')) is int and c['continuationSession']>=1]
        need(matching,'补核原时钟已失去来源')
        source_clock=matching[0]
        need(all(c==source_clock for c in matching),'同一续段时钟身份有冲突副本')
        if source_clock != runtime.get('occupiedClock',{}):
            need(source_clock.get('closed') is True and source_clock.get('closedSHA256')==digest({k:v for k,v in source_clock.items() if k!='closedSHA256'}), '历史续段时钟未真实封存或指纹变化')
            session=source_clock['continuationSession']
            history=runtime.get('occupiedContinuationHistory',{}).get('1',[])
            if session<len(history):
                saved=history[session]
                need(saved.get('clock')==source_clock and saved.get('recordSHA256')==
                     digest({k:v for k,v in saved.items() if k!='recordSHA256'}), '补核所在历史续段的档案指纹已变')
        # 跨日只选回已保存的原时段上下文；不造时钟、授时或钱包余额。
        clock_view=historical_clock_view(runtime,source_clock)
        need(all(feedback_phase_allowed(api,clock_view,o) for o in timing['observations']), '补核观察阶段或原时段继续授权不符')
        observations={o['observationId']:o for c in matching for o in c.get('observations',[])}
        need(all(observations.get(o['observationId'])==o for o in timing['observations']),'补核观察不在原时钟精确字节')
        need([o['observationId'] for o in timing['observations']]==timing['clockObservationIds'],'补核观察ID失配')
        need(abs(sum(o['elapsedMinutes'] for o in timing['observations'])-timing['occupiedMinutes'])<EPS and
             abs(sum(o['elapsedMinutes'] for o in timing['observations'] if o['phase']=='work')-timing['workMinutes'])<EPS, '补核计时加总不一致')
        need(all(runtime.get('extensionClockClaimIds',{}).get('1:'+oid)=='SUPPLEMENTAL-FEEDBACK:'+record['checkId'] for oid in timing['clockObservationIds']), '补核观察未精确登记唯一付费身份')
        need(len(timing['budgetReviewIds'])==len(set(timing['budgetReviewIds'])),'重复加总同一补核审单')
        total=0
        for rid in timing['budgetReviewIds']:
            allocation=runtime.get('ordinaryBudgetAllocations',{}).get(rid,{})
            review=allocation.get('review',{})
            need(allocation.get('reviewSHA256')==digest(review) and review.get('supplementalFeedbackId')==record['checkId'] and
                 review.get('supplementalOnly') is True and rid.startswith('SUPPLEMENTAL-FEEDBACK:'+record['checkId']+':') and
                 review.get('budgetSlotId')=='R5:DAY:01:REPAIR' and review.get('day')==1 and
                 review.get('sourceConfigSHA256')==registry['sourceConfigSHA256'],'补核原钱包审单失配')
            need(len(review.get('allocations',[]))==1 and review['allocations'][0]['stageId']==task['checkStageId'],'补核预算借其他课')
            total+=review['allocations'][0]['additionalMinutes']
        need(total+EPS>=timing['occupiedMinutes'],'补核实际占用没有全部付费')
        need(not api['recovery'].check_runtime_schedule(registry,runtime),'当前原钱包日账不一致')
        return []
    except (ValueError,KeyError,TypeError,AttributeError) as exc:
        return ['旧稿补核证据未核清：'+str(exc)]


def carried_pending_resolved(api, registry, runtime, key, item):
    """只凭精确带入快照+实际finish/settle凭证核销，不凭删除活跃/债键。"""
    try:
        source=item.get('sourcePending',item)
        reason=source.get('reason',{})
        active=reason.get('activeEvidence')
        debt=reason.get('debtEvidence')
        evidence=active if key.startswith('SUPPLEMENTAL-FEEDBACK-ACTIVE:') else debt
        need(isinstance(evidence,dict) and evidence.get('checkId')==key.split(':',1)[1], '带入补核快照缺精确原ID')
        tid=evidence.get('taskId')
        need(tid in QUESTIONS,'带入项不是本四份精确旧稿')
        task=api['resolve_learning_task_event'](registry,runtime,tid)
        _,draft=task_and_draft(api,registry,original_feedback_view(runtime,task) or runtime,tid)
        need(feedback_issues(api,registry,runtime,task,allow_pending=True,include_archived=True)==[], '实际补核/付费链尚未核清')
        cid=evidence['checkId'];records=runtime.get('supplementalFeedbackBindings',{}).get(tid,[])
        matching=[r for r in records if r.get('checkId')==cid]
        need(matching,'没有对应真实补核记录')
        latest=matching[-1];timing=runtime['supplementalFeedbackTiming'][cid]
        need(latest.get('recordSHA256')==digest({k:v for k,v in latest.items() if k!='recordSHA256'}) and
             latest.get('binding')==frozen_binding(task,draft) and latest.get('timingSHA256')==digest(timing), '带入项与真实补核稿/计时失配')
        if active:
            need(key.startswith('SUPPLEMENTAL-FEEDBACK-ACTIVE:') and active.get('binding')==frozen_binding(task,draft) and
                 all(active.get(k)==timing.get(k) for k in ('checkId','taskId','startUTC','clockStartedAtUTC','plannedMinutes','beginEvidence','materialId','materialSHA256')) and
                 timing['budgetReviewIds'][:len(active['budgetReviewIds'])]==active['budgetReviewIds'] and
                 all(o['sequence']>active['sequence'] for o in timing['observations']) and
                 runtime.get('supplementalFeedbackActiveExecution',{}).get('checkId')!=cid,
                 '原活跃快照不是此实际结束的补核段')
        else:
            need(key.startswith('SUPPLEMENTAL-FEEDBACK-DEBT:') and cid not in runtime.get('supplementalFeedbackTimeDebts',{}) and
                 any(row==debt for row in runtime.get('supplementalFeedbackTimeDebtHistory',[])) and
                 latest.get('settlesRecordSHA256')==debt.get('recordSHA256') and
                 any(r.get('recordSHA256')==debt.get('recordSHA256') and r.get('recordSHA256')==digest({k:v for k,v in r.items() if k!='recordSHA256'}) for r in records),
                 '原时间债缺精确历史快照与追加结算凭证')
        return True
    except (ValueError,KeyError,TypeError,AttributeError):
        return False


def install(api):
    rt=api['recovery']
    if getattr(rt,'_d1_feedback_supplement_installed',False):
        return
    old_commit=api['commit_trusted_recovery'];old_request=api['check_request']
    operations={'archive-historical-a1-feedback','begin-supplemental-feedback','finish-supplemental-feedback','settle-supplemental-feedback'}

    def commit(operation,expected_runtime_sha256,*args,**kwargs):
        if operation not in operations:
            root=Path(api['B']);runtime=json.loads((root/RUN).read_text(encoding='utf-8-sig'))
            if runtime.get('supplementalFeedbackActiveExecution') or runtime.get('supplementalFeedbackTimeDebts'):
                forbidden={'clock-next-day','clock-continue-day'}
                if runtime.get('supplementalFeedbackActiveExecution'):forbidden.add('clock-close-day')
                need(operation.startswith('clock-') and operation not in forbidden,
                     '先结束补核；时间债可保真封存未完，但不能换日、另开续段或发别课')
            return old_commit(operation,expected_runtime_sha256,*args,**kwargs)
        need(not args and set(kwargs)=={'feedback_payload'},'补核只接受专用feedback_payload')
        root=Path(api['B']);paths=[REG,'方案/课堂执行/R5当前升级准入.json','当前版本.json',MODULE,APPENDIX]
        controls={p:file_sha(root/p) for p in paths}
        registry=json.loads((root/REG).read_text(encoding='utf-8-sig'))
        def recheck():
            need(all(file_sha(root/p)==h for p,h in controls.items()) and api['inspect_current']().get('allowed') is True,
                 '当前源/版本/准入未通过或在事务期间变化')
            admission=json.loads((root/'方案/课堂执行/R5当前升级准入.json').read_text(encoding='utf-8-sig'))
            need(admission.get('approvedSourceHashes',{}).get(MODULE)==controls[MODULE],'当前准入未精确覆盖补核模块')
        def mutate(runtime):
            recheck();auth=runtime.get('authorization',{})
            need(runtime.get('formalStarted') is True and auth.get('explicitFormalStart') is True and
                 auth.get('sourceUserMessage') and auth.get('grantedAfterUpgrade') is True,'原正式开课授权缺失')
            payload=kwargs['feedback_payload'];need(isinstance(payload,dict),'补核payload须对象')
            if operation=='archive-historical-a1-feedback':
                need(not payload,'A1只取已审附录，不接受教师临时编核答');new=archive_a1(api,registry,runtime)
            elif operation=='begin-supplemental-feedback':new=begin(api,registry,runtime,payload)
            elif operation=='finish-supplemental-feedback':new=finish(api,registry,runtime,payload)
            else:new=settle(api,registry,runtime,payload)
            for key in ('completedStages','frozenDrafts','activeAttempts','occupiedClock','occupiedClockHistory','occupiedContinuationHistory','currentStageId'):
                need(new.get(key)==runtime.get(key),'补核事务越权改写原签字/原稿/时钟/断点：'+key)
            recheck();return new
        recheck();result=rt.atomic_runtime_update(root/RUN,expected_runtime_sha256,mutate)
        result['operation']=operation;return result

    def request(registry,runtime,req):
        if runtime.get('supplementalFeedbackActiveExecution') or runtime.get('supplementalFeedbackTimeDebts'):
            return ['旧稿补核尚未结束或实际超耗待结，不释放其他课或登记通过']
        clock=runtime.get('occupiedClock',{})
        session=clock.get('continuationSession')
        if (runtime.get('day')==1 and type(session) is int and session>=1 and not clock.get('closed') and
                req.get('action','release') in ('release','resume','recordEvidence','recordAssessment')):
            stage_id=req.get('stageId','')
            owner=next((a for a in registry.get('activities',[]) if a.get('activityId')==req.get('activityId')), {})
            downstream=(owner.get('day')==1 and (owner.get('order',0)>=4 or stage_id.startswith(('R5-FIRST:B2#','R5-FIRST:B3#'))))
            if downstream:
                tasks={t['taskId']:t for t in registry['learningTasks']}
                pending=[tid for tid in QUESTIONS if feedback_issues(api,registry,runtime,tasks[tid],include_archived=True)!=[]]
                if pending:
                    return ['先对已冻结原稿补核答，再进B2及后续：'+'、'.join(pending)]
        return old_request(registry,runtime,req)

    api['check_d1_recorded_feedback_completion']=lambda registry,runtime,task:feedback_issues(api,registry,runtime,task)
    api['d1_feedback_carried_pending_resolved']=lambda registry,runtime,key,item:carried_pending_resolved(api,registry,runtime,key,item)
    api['commit_trusted_recovery']=commit;api['check_request']=request
    rt._d1_feedback_supplement_installed=True
