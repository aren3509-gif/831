"""独立条件深化；纯函数不写课堂。commit 唯一使用原门同锁 CAS。

本模块不新增原 stage，不写原稿、原失败、原核答或正式授权。
install(gate.__dict__) 保留原检查，钱包包装进入原 recovery 函数 globals。
"""
from pathlib import Path
import copy
import functools
import hashlib
import json
import math
import uuid

KEY = 'R11ConditionalDepthUnits'
SCHEMA = 'r11-conditional-depth-runtime-v1'
PHASES = ('probe', 'bridge', 'write', 'freeze', 'check', 'return')
PROTECTED = ('currentStageId', 'completedStages', 'recoveryFailures', 'assessments',
             'frozenDrafts', 'activeAttempts', 'formalStarted', 'authorization', 'day')
CATALOG = '资料/教学备课/R11条件深化/十单元条件深化.json'
EPS = 1e-7


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def need(ok, message):
    if not ok:
        raise ValueError('R11条件深化：' + message)


def amount(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def rounds(registry):
    return {r['taskId']: r for u in registry.get(KEY, []) for r in u['rounds']}


def unit_for(registry, unit_id):
    found = [u for u in registry.get(KEY, []) if u['unitId'] == unit_id]
    need(len(found) == 1, '单元不在当前已审目录')
    return found[0]


def committed(allocation):
    value = allocation['plannedMinutes'] - allocation.get('releasedMinutes', 0)
    need(amount(value) and amount(allocation.get('spentMinutes')) and
         amount(allocation.get('reservationRemaining')) and
         abs(value-allocation['spentMinutes']-allocation['reservationRemaining']) < EPS,
         '预约必须终身包含已耗及未耗，不得退回已花')
    return value


def extension_committed(runtime, slot_id):
    return sum(committed(a) for a in runtime.get('extensionBudgetAllocations', {}).values()
               if a['budgetSlotId'] == slot_id)


def inactive(runtime):
    need(not runtime.get('extensionActiveExecution') and not runtime.get('recoveryActiveExecution') and not runtime.get('originalCheckActiveExecution'), '另一动作正在执行')
    need(not any(not a.get('writeClosed') for a in runtime.get('activeAttempts', {}).values()), '原普通作答尚未关闭')
    need(not any(p.get('timerStarted') and not p.get('entirePaperFrozen') for p in runtime.get('papers',{}).values()), '真实保护整卷尚未完整冻结，不并发条件材料')
    need(not any(p.get('phase')!='complete' for p in runtime.get('assessmentSessions',{}).values()), '真实混合卷尚未完成，不并发条件材料')
    need(not runtime.get('extensionTimeDebts') and not runtime.get('normalTimeDebt') and not runtime.get('paperTimeDebt') and
         not any(o.get('settled') is not True for o in runtime.get('actualTimeOverruns',{}).values()), '实际超耗待结算，冻结后续释放')


def actual_assessments(value):
    """读取原实存逐task核答；联合CHECK不能任选一份代全部原稿。"""
    if isinstance(value, dict):
        if value.get('action') in ('recordAssessment','recordEvidence') and isinstance(value.get('evidence'), dict):
            yield value
        else:
            for child in value.values(): yield from actual_assessments(child)
    elif isinstance(value,list):
        for child in value: yield from actual_assessments(child)


def archive_original_assessment(api, registry, runtime, request):
    """未来真实普通核答的追加档案；旧最后一份CHECK字段和原事实不改。

    用当前普通check_request完整门、冻结/帮助和实际已付CHECK核验。
    请求不能把一份联合CHECK的task或scope改签成另一份。
    """
    inactive(runtime)
    need(request.get('action') in ('recordAssessment','recordEvidence'), '只归档真实完整核答请求')
    issues = api['check_request'](registry,runtime,request)
    need(not issues, '原核答完整准入未过：'+'；'.join(issues))
    sid=request['stageId'];stage=api['recovery'].stage_index(registry)[sid][1]
    need(not api['check_dialogue_contract'](registry,runtime,request,stage), '原核答对话/稿身份未核清')
    done=runtime.get('completedStages',{}).get(sid,{})
    proof=done.get('actualEvidence',{})
    need(any(digest(a)==digest(request) for a in actual_assessments(proof)), '请求不是当次已付CHECK实际产物，不能事后借旧时间免费新核答')
    ids=proof.get('clockObservationIds',[])
    clock=runtime.get('occupiedClock',{})
    observed={o['observationId']:o for o in clock.get('observations',[])}
    need(done.get('formal') is True and done.get('actualCompletionDay')==runtime['day'] and
         ids and all(i in observed for i in ids) and any(observed[i]['phase']=='work' for i in ids) and
         sum(observed[i]['elapsedMinutes'] for i in ids)>0 and runtime.get('stageSpentNetMinutes',{}).get(sid,0)>0,
         '原CHECK未实际付费，不可免费写核答档案')
    evidence=request['evidence'];identity=evidence.get('learningTaskId') or evidence.get('scopeId')
    need(identity,'缺准确原task/scope')
    sha=digest(request);old=runtime.get('originalAssessmentArchive',{})
    need(sha not in old,'该真实核答已归档，拒重复')
    new=copy.deepcopy(runtime)
    new.setdefault('originalAssessmentArchive',{})[sha]=dict(request=copy.deepcopy(request),requestSHA256=sha,
        identity=identity,stageId=sid,day=runtime['day'],sourceConfigSHA256=registry['sourceConfigSHA256'],
        clockObservationIds=copy.deepcopy(ids),paidProofSHA256=digest(proof),timingSHA256=digest(runtime['stageTimingEvidence'][sid]))
    return new


def begin_original_check(api,registry,runtime,request,evidence):
    """普通CHECK生产入口；先开真实时钟段，后一次保存全部原task/scope核答。"""
    inactive(runtime)
    need(request.get('action','release')=='release' and evidence.get('sourceMessageId') and evidence.get('actualSourceInspection'), 'CHECK开段须实际释放及开始依据')
    sid=request['stageId']
    need(sid not in runtime.get('completedStages',{}), '原CHECK已有真实记录，不覆盖旧核答；实际断点走原补救')
    material_ids=request.get('materialIds') or [request['materialId']]
    need(len(material_ids)==len(set(material_ids)),'开段材料重复')
    for mid in material_ids:
        req=dict(request,materialId=mid)
        issues=api['check_request'](registry,runtime,req)
        need(not issues,'原CHECK准入未过：'+'；'.join(issues))
        material=next(m for m in registry['materials'] if m['materialId']==mid)
        need(material.get('contentType')=='answer', '只给已冻结原稿的实际答案核答开段')
    clock=runtime['occupiedClock'];new=copy.deepcopy(runtime)
    new['originalCheckActiveExecution']=dict(stageId=sid,activityId=request['activityId'],materialId=request['materialId'],materialIds=copy.deepcopy(material_ids),day=runtime['day'],currentStageId=runtime.get('currentStageId'),
        sequence=clock['sequence'],utc=clock['lastObservedAtUTC'],occupiedMinutes=clock['occupiedMinutes'],beginEvidence=copy.deepcopy(evidence))
    return new


def finish_original_check(api,registry,runtime,requests,checkpoint):
    """同段真实时钟内归档联合CHECK的各份稿；不由夹具发明生产端不存在的数组。"""
    active=runtime.get('originalCheckActiveExecution',{});need(active,'原CHECK没有真实开始')
    need(requests and checkpoint.get('sourceMessageId') and checkpoint.get('actualEvidence'),'CHECK缺本次全部核答及真实产物')
    rt=api['recovery'];clock=runtime['occupiedClock'];sid=active['stageId']
    need(runtime['day']==active['day'] and runtime.get('currentStageId')==active.get('currentStageId'),'原CHECK动作中换日或换原点')
    observations=[o for o in clock['observations'] if o['sequence']>active['sequence']]
    need(not rt.check_clock(runtime,allow_overrun=True) and observations and observations[0]['fromUTC']==active['utc'] and
         all(a['toUTC']==b['fromUTC'] for a,b in zip(observations,observations[1:])),'原CHECK真实连续观察缺失')
    occupied=sum(o['elapsedMinutes'] for o in observations)
    need(abs(clock['occupiedMinutes']-active['occupiedMinutes']-occupied)<EPS,'原CHECK占用差额不守恒')
    session=clock.get('continuationSession')
    day_one_continuation=runtime.get('day')==1 and type(session) is int and session>=1
    def paid_phase(observation):
        if observation.get('phase') in ('work','model-wait'):
            return True
        if observation.get('phase')!='other' or not day_one_continuation:
            return False
        # 仅当前续段完整核清的当次继续消息观察；原观察时间照付，不把任意other当核答。
        rt.user_overtime_grant_minutes(runtime)
        matches=[grant for grant in runtime.get('continuationOvertimeGrants',[])
                 if grant.get('observationId')==observation.get('observationId')]
        return len(matches)==1 and all((
            matches[0].get('continuationSession')==clock['continuationSession'],
            matches[0].get('continuationStartedAtUTC')==clock['startedAtUTC'],
            matches[0].get('previousClosedSHA256')==clock['continuationSourceClosedSHA256'],
            matches[0].get('grantedAtUTC')==observation.get('toUTC'),
            matches[0].get('sourceReview')==observation.get('evidence')))
    need(occupied>0 and all(paid_phase(o) for o in observations) and any(o['phase']=='work' and o['elapsedMinutes']>0 for o in observations),'纯等待/短休或非当次继续观察不能冒实际核答')
    need(all(r.get('stageId')==sid and r.get('activityId')==active['activityId'] and r.get('materialId') in active['materialIds'] for r in requests),'联合CHECK各请求必须本次已释放材料集合/阶段')
    need(len({digest(r) for r in requests})==len(requests),'重复核答请求')
    ids=[o['observationId'] for o in observations]
    old_ids={oid for entries in runtime.get('stageTimingEvidence',{}).values() for item in (entries if isinstance(entries,list) else [entries]) for oid in item.get('clockObservationIds',[])}
    need(not set(ids)&old_ids and not any(str(runtime['day'])+':'+oid in runtime.get('extensionClockClaimIds',{}) for oid in ids),'原CHECK时间已被另一动作消费')
    new=copy.deepcopy(runtime);new.pop('originalCheckActiveExecution')
    if sid not in new.setdefault('startedStages',[]):new['startedStages'].append(sid)
    new.setdefault('stageSpentNetMinutes',{})[sid]=runtime.get('stageSpentNetMinutes',{}).get(sid,0)+occupied
    proof=dict(startUTC=active['utc'],endUTC=clock['lastObservedAtUTC'],clockObservationIds=ids,actualContent=checkpoint['actualEvidence'],actualAssessment=copy.deepcopy(requests[-1]),actualAssessments=copy.deepcopy(requests))
    new.setdefault('stageTimingEvidence',{}).setdefault(sid,[]).append(proof)
    work=sum(o['elapsedMinutes'] for o in observations if o['phase']=='work')
    new.setdefault('daySpentNetMinutes',{})[str(runtime['day'])]=runtime.get('daySpentNetMinutes',{}).get(str(runtime['day']),0)+work
    new.setdefault('dayTimingEvidence',{})[str(runtime['day'])]=dict(actualLearningMinutes=work,actualOccupiedMinutes=occupied,clockObservationIds=ids,actualAssessmentRequestsSHA256=digest(requests))
    stage=rt.stage_index(registry)[sid][1]
    ceiling=stage['minutes']+rt.ordinary_stage_allowance(runtime,sid)
    if new['stageSpentNetMinutes'][sid]>ceiling+EPS or clock['occupiedMinutes']>300+(rt.user_overtime_grant_minutes(runtime) if day_one_continuation else 0)+EPS:
        new.setdefault('normalTimeDebt',[]).append(dict(writeStageId=sid,actualMinutes=occupied,actualEvidence=copy.deepcopy(checkpoint),status='pending-original-check'))
        return new
    for req in requests:
        issues=api['check_request'](registry,new,req)
        need(not issues,'当次原核答未过完整准入：'+'；'.join(issues))
    expected={key for t in registry.get('learningTasks',[]) if t['taskId'] in stage.get('learningTaskIds',[]) for key in t['outputKeys']}
    expected.update(key for r in registry.get('scopeRoutes',[]) if r['scopeId'] in stage.get('scopeIds',[]) for key in r['outputKeys'])
    actual_keys=[c['outputKey'] for r in requests for c in r['evidence']['outputChecks']]
    identities=[r['evidence'].get('learningTaskId') or r['evidence'].get('scopeId') for r in requests]
    need(expected and len(actual_keys)==len(set(actual_keys)) and set(actual_keys)==expected and len(identities)==len(set(identities)),'联合CHECK没有唯一覆盖本阶段全部真实task/scope输出')
    correct=all(c.get('status')=='correct' for r in requests for c in r.get('evidence',{}).get('outputChecks',[]))
    new.setdefault('completedStages',{})[sid]=dict(complete=correct,formal=True,actualCompletionDay=runtime['day'],actualEvidence=proof)
    new.setdefault('currentGoalAssessments',{})[sid]=copy.deepcopy(requests[-1])
    for req in requests:new=archive_original_assessment(api,registry,new,req)
    if not correct:
        unresolved=[dict(identity=r['evidence'].get('learningTaskId') or r['evidence'].get('scopeId'),attemptId=r['evidence']['attemptId'],
                  draftVersionId=r['evidence']['draftVersionId'],draftContentSHA256=r['evidence']['draftContentSHA256'],outputCheck=copy.deepcopy(c))
                    for r in requests for c in r['evidence']['outputChecks'] if c['status']!='correct']
        new.setdefault('recoveryFailures',{})[sid]=dict(failureId='ORIGINAL-CHECK:'+digest(requests),resolved=False,
            actualFailureEvidence=dict(meaning='本次实际最终核答未通过；未答/不清不记错误',actualRequestsSHA256=digest(requests),actualOutputObservations=unresolved),
            unresolvedOutputKeys=[x['outputCheck']['outputKey'] for x in unresolved],actualCompletionDay=runtime['day'])
    return new


def source_check(api, registry, runtime, spec):
    """原门查完整稿，逐输出核答；completedStages 单一布尔永不放行。"""
    idx = api['recovery'].stage_index(registry)
    identities = {}
    for sid in spec['sourceBaselineStageIds']:
        need(sid in idx and idx[sid][0]['day'] <= runtime['day'], '来源原点尚在未来或已不存在：' + sid)
        failure = runtime.get('recoveryFailures', {}).get(sid)
        need(not failure or failure.get('resolved') is True, '原必要先修存在真实失败，应走原补救')
        binding = next((b for b in spec.get('sourceBaselineBindings', []) if b.get('originStageId') == sid), {})
        need(binding.get('stageContractSHA256') == digest(idx[sid][1]), '来源stage契约漂移')
        tasks = []
        for bound in binding.get('requiredFullBaselines', []):
            if bound['kind'] == 'learning-task':
                task = api['resolve_learning_task_event'](registry, runtime, bound['taskId'], freeze_milestone_id=bound['freezeMilestoneId'])
            else:
                task = api['resolve_original_submission_event'](registry, bound['writeStageId'])
            need(all(task.get(k) == bound.get(k) for k in ('writeStageId','freezeMilestoneId','checkStageId')) and
                 set(bound['outputKeys']) <= set(task['outputKeys']), '来源精确任务/原问路由漂移')
            if task['taskId'] not in {t['taskId'] for t in tasks}: tasks.append(task)
        # CURRENT-COMPLETE 汇合原点不能靠一枚完成旗标替代全部轮。
        owner = idx[sid][0]
        if not tasks and owner.get('currentToolRoundAssembly'):
            ids = {r['taskId'] for r in owner['currentToolRoundAssembly']['rounds']}
            tasks = [t for t in registry.get('learningTasks', []) if t['taskId'] in ids]
        need(tasks, '来源缺精确完整任务绑定：' + sid)
        proofs = []
        for task in tasks:
            need(not any(runtime.get('recoveryFailures',{}).get(k) and runtime['recoveryFailures'][k].get('resolved') is not True for k in (task['writeStageId'],task['checkStageId'])),'原完整任务仍有真实断点，应走原补救')
            errors = api['validate_registered_recovery_draft'](registry, runtime, task['writeStageId'],
                task['freezeMilestoneId'], expected_task_id=task['taskId'])
            need(not errors, '原完整稿未核清：' + '；'.join(errors))
            draft = runtime.get('frozenDrafts', {}).get(task['freezeMilestoneId'], {})
            done = runtime.get('completedStages', {}).get(task['checkStageId'], {})
            need(done.get('formal') is True and done.get('complete') is True and
                 isinstance(done.get('actualCompletionDay'), int) and 1 <= done['actualCompletionDay'] <= runtime['day'], '原核答没有真实已发生日期')
            candidates = list(actual_assessments(done.get('actualEvidence', {})))
            for archived in runtime.get('originalAssessmentArchive',{}).values():
                need(archived.get('requestSHA256')==digest(archived.get('request')) and archived.get('sourceConfigSHA256')==registry['sourceConfigSHA256'], '原核答档案指纹漂移')
                candidates.append(archived['request'])
            candidates = {digest(a):a for a in candidates if a.get('stageId') == task['checkStageId'] and
                          (a.get('evidence',{}).get('learningTaskId') == task['taskId'] or
                           a.get('evidence',{}).get('scopeId') in task.get('scopeIds',[])) and
                          a.get('evidence',{}).get('draftContentSHA256') == draft.get('draftContentSHA256')}
            need(candidates, '缺当前task精确逐输出核答，联合CHECK不能借另一份')
            checks=[]
            for assessment in candidates.values():
                evidence=assessment['evidence']
                need(evidence.get('attemptId')==draft.get('taskBinding',{}).get('attemptId') and
                     evidence.get('draftVersionId')==draft.get('draftVersionId'), '原核答不是当前精确attempt/版本')
                dialogue_errors = api['check_dialogue_contract'](registry, runtime, assessment, idx[task['checkStageId']][1])
                need(not dialogue_errors, '原帮助/交流证据未核清：' + '；'.join(dialogue_errors))
                checks.extend(evidence.get('outputChecks',[]))
            keys = task['outputKeys']
            need(len(checks) == len(keys) and {c.get('outputKey') for c in checks} == set(keys) and
                 all(c.get('status') == 'correct' and c.get('draftEvidence') and c.get('mathematicalReason') for c in checks),
                 '原核答必须同稿/attempt、全部真实正确，不能靠完成旗标')
            proof = done['actualEvidence']; ids = proof.get('clockObservationIds', [])
            if done['actualCompletionDay'] == runtime['day']:
                paid_clock = runtime.get('occupiedClock', {})
                observed = {o['observationId']:o for o in paid_clock.get('observations', [])}
                if runtime['day'] == 1 and paid_clock.get('continuationSession') and ids and not set(ids) <= observed.keys():
                    # 先核当前续段的完整封存链，再从一个历史时钟内找齐同一核答的全部观察。
                    need(not api['recovery'].check_occupied_clock(runtime, allow_overrun=True), '第1天原核答的续段封存链不一致')
                    history = runtime.get('occupiedContinuationHistory', {}).get('1', [])
                    matching = [c for c in (row['clock'] for row in history) if c.get('day') == 1 and
                                set(ids) <= {o['observationId'] for o in c.get('observations', [])}]
                    need(len(matching) == 1, '原基线CHECK须绑定唯一的已封存时钟')
                    paid_clock = matching[0]
            else:
                paid_clock = runtime.get('occupiedClockHistory', {}).get(str(done['actualCompletionDay']), {})
            observed = {o['observationId']:o for o in paid_clock.get('observations', [])}
            need(ids and all(i in observed for i in ids) and sum(observed[i]['elapsedMinutes'] for i in ids) > 0 and
                 any(observed[i]['phase'] == 'work' for i in ids), '原基线CHECK缺真实已付核答时钟')
            proofs.append(dict(taskId=task['taskId'], draftSHA256=digest(draft), assessmentSHA256=digest(list(candidates.values())),
                               completeSHA256=digest(done)))
            multigoal = api['current_multigoal_specs'](registry).get(task['checkStageId'])
            if multigoal:
                need(not api['check_current_multigoal_paid_feedback'](registry, runtime, multigoal), '原长工具轮次真实付费CHECK未核清')
        identities[sid] = proofs
    return identities


def validate_catalog(api, registry):
    binding = registry.get('R11ConditionalDepthBinding', {})
    need(binding.get('independentReview') is True and binding.get('status') == 'approved' and
         binding.get('reviewerEvidence') and binding.get('reportRef'), '缺当前精确非作者目录批准')
    root = Path(api['B']).resolve()
    rel = binding.get('file', CATALOG)
    path = (root / rel).resolve()
    need(path.is_relative_to(root) and path.is_file() and file_sha(path) == binding.get('sha256'), '条件目录源字节漂移')
    report_ref=binding.get('reportRef',{})
    need(isinstance(report_ref,dict) and report_ref.get('file') and report_ref.get('sha256'), '独审必须有真实精确报告文件')
    report_path=(root/report_ref['file']).resolve()
    need(report_path.is_relative_to(root) and report_path.is_file() and file_sha(report_path)==report_ref['sha256'], '独审报告源字节漂移')
    report=json.loads(report_path.read_text(encoding='utf-8-sig'))
    need(report.get('passed') is True and report.get('contentApproved') is True and
         report.get('staticFeesApproved') is True and not report.get('requiredFixes') and
         any(ref.get('file')==rel and ref.get('sha256')==binding['sha256'] for ref in report.get('constructedPublicationBindings',[])), '独审没有批准当前精确目录/费用')
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    source_cache={str(path):(binding['sha256'],doc)}
    published_rounds = doc.get('rounds', [])
    specs = rounds(registry)
    need(len(specs) == len(published_rounds) == 22, '已审22轮数量不同')
    for public in published_rounds:
        registered = specs.get(public['taskId'], {})
        for key,value in public.items():
            if key == 'roles':
                for role, material in value.items():
                    need(all(registered.get('roles', {}).get(role, {}).get(k) == v for k,v in material.items()), '角色正文与目录不同')
            else:
                need(registered.get(key) == value, '已审轮契约与目录不同：'+key)
    need(binding.get('unitsSHA256') == digest(registry[KEY]) and binding.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256'), '目录/当前配置未精确绑定')
    need(len(registry[KEY]) == 10 and all(abs(sum(r['minutes'] for r in u['rounds'])-20) < EPS for u in registry[KEY]), '十单元各20分钟不守恒')
    for spec in specs.values():
        need(tuple(a['kind'] for a in spec['actions']) == PHASES and
             abs(sum(a['minutes'] for a in spec['actions'])-spec['minutes']) < EPS and
             len(spec['outputKeys']) == len(set(spec['outputKeys'])) and
             {o['key'] for o in spec['outputs']} == set(spec['outputKeys']), '动作或完整输出契约不守恒')
        for role in ('bridge', 'student', 'answer'):
            payload = spec['roles'][role]['payload']
            need(isinstance(payload, str) and payload.strip(), '缺完整角色材料')
        for role in spec['roles'].values():
            for figure in role.get('figureDisplays',[]):
                fig=(root/figure['file']).resolve()
                need(fig.is_relative_to(root) and fig.is_file() and file_sha(fig)==figure['sha256'] and
                     any(ref.get('file')==figure['file'] and ref.get('sha256')==figure['sha256'] for ref in report.get('constructedPublicationBindings',[])), '教师桥图实际源或独审绑定漂移')
            for ref in role.get('sourceRefs', []):
                p = (root/ref['file']).resolve()
                need(p.is_relative_to(root) and p.is_file(), '角色源越根/不存在')
                if str(p) not in source_cache:
                    raw=p.read_bytes();source_cache[str(p)]=(hashlib.sha256(raw).hexdigest(),json.loads(raw.decode('utf-8-sig')))
                source_sha,value=source_cache[str(p)]
                need(source_sha == ref['sha256'], '角色源/图字节漂移')
                for part in ref['jsonPointer'].strip('/').split('/'):
                    value = value[int(part)] if isinstance(value,list) else value[part.replace('~1','/').replace('~0','~')]
                need(value == role['payload'] and hashlib.sha256(value.encode()).hexdigest() == ref['valueSHA256'], '角色精确指针/内容SHA漂移')
    return binding


def allocation_for(runtime, task):
    found = [a for a in runtime.get('extensionBudgetAllocations', {}).values() if a.get('taskId') == task]
    need(len(found) == 1, '完整段没有唯一可信全额预约')
    return found[0]


def planned_events(registry, runtime, schedule):
    """原 ordinary/reclaim 投影后执行。仅本日原 repair 池内插入，保短休位置。"""
    schedule = copy.deepcopy(schedule)
    specs = rounds(registry)
    errors = []
    for aid, allocation in runtime.get('extensionBudgetAllocations', {}).items():
        try:
            spec = specs[allocation['taskId']]
            value = committed(allocation)
            review = runtime.get('extensionReviews', {}).get(allocation['reviewId'], {})
            need(allocation.get('reviewSHA256') == digest(review) and review.get('sourceConfigSHA256') == registry['sourceConfigSHA256'] and
                 review.get('catalogBindingSHA256') == digest(registry['R11ConditionalDepthBinding']) and
                 review.get('reviewerEvidence') and review.get('downstreamAndRestReview'), '预约不是精确可信审单')
            need(aid == 'EXT:' + spec['taskId'] and allocation['eventId'] == aid and
                 allocation['day'] == spec['plannedDay'] and allocation['plannedMinutes'] == spec['minutes'], '事件任务/日号/费用被改')
            events = schedule[str(spec['plannedDay'])]
            source = next(e for e in events if e['eventId'] == allocation['budgetSlotId'])
            need(source['kind'] == 'repair-budget' and source['minutes']+EPS >= value, '来源池不足，不能花另一钱包')
            source['minutes'] -= value
            # repair池已经是原日内占用。换成有价独立事件不延长连续窗口。
            pos = events.index(source)
            anchor_locs = api_locations(registry).get(spec['afterStageId'])
            need(anchor_locs and anchor_locs[0] <= spec['plannedDay'] and
                 (anchor_locs[0] < spec['plannedDay'] or next(i for i,e in enumerate(events) if e['eventId'] == spec['afterStageId']) < pos), '实际插入早于原点')
            event = dict(eventId=aid, kind='conditional-extension', minutes=value, taskId=spec['taskId'],
                         unitId=spec['unitId'], roundId=spec['roundId'], budgetSlotId=allocation['budgetSlotId'],
                         reviewSHA256=allocation['reviewSHA256'], afterStageId=spec['afterStageId'])
            events.insert(pos, event)
        except (KeyError, StopIteration, ValueError) as exc:
            errors.append(str(exc))
    return schedule, errors


def api_locations(registry):
    return {e['eventId']: (p['day'], i) for p in registry.get('occupiedDayPlans', []) for i,e in enumerate(p['events'])}


def schedule_issues(api, registry, runtime):
    if not runtime.get('extensionBudgetAllocations'):
        return []
    errors = []
    try:
        validate_catalog(api, registry)
        for a in runtime['extensionBudgetAllocations'].values():
            committed(a)
            sid = a['budgetSlotId']
            slot = next(s for s in registry['dayBudgetSlots'] if s['budgetSlotId'] == sid)
            need(a['day'] == slot['day'], '挪用不同日期余额')
            used = runtime.get('budgetSlotSpentNetMinutes', {}).get(sid, 0)
            reserved = sum(runtime.get('continuationSlotReservations', {}).get(sid, {}).values())
            need(used+reserved+api['recovery'].ordinary_slot_committed(runtime, sid) <= slot['minutes']+EPS, '两钱包重复花同一池')
        for task_id, record in runtime.get('extensionRounds', {}).items():
            spec = rounds(registry)[task_id]
            need(record.get('taskId') == task_id and record.get('unitId') == spec['unitId'], '新轮身份漂移')
            if record.get('status') == 'closed':
                validate_new_assessment(api, registry, runtime, spec, record)
        projected,projection_errors=api['recovery'].apply_ordinary_budget_allocations(registry,runtime,api['recovery'].canonical_schedule(registry))
        need(not projection_errors,'；'.join(projection_errors))
        expected={e['eventId']:e for es in projected.values() for e in es if e['kind']=='conditional-extension'}
        actual={e['eventId']:e for es in runtime.get('recoverySchedule',projected).values() for e in es if e.get('kind')=='conditional-extension'}
        need(actual==expected,'新增事件全部字段必须与精确受审投影一致，不能仅eventId通过')
        canonical=api['recovery'].canonical_schedule(registry)
        for day,es in runtime.get('recoverySchedule',projected).items():
            rests=[e for e in es if e.get('kind')=='necessary-rest']
            original_rests=[e for e in canonical[day] if e.get('kind')=='necessary-rest']
            need(rests==original_rests and sum(e['minutes'] for e in rests)==15,'原必要短休的位置及15分钟不可改变；整卷保原10+5例外')
            continuous=0
            for e in es:
                if e.get('kind') in ('necessary-rest','paper-timed'):
                    need(continuous<=100+EPS,'普通连续窗口超过100分钟')
                    continuous=0
                else:continuous+=e['minutes']
            need(continuous<=100+EPS,'普通连续窗口超过100分钟')
    except (KeyError, StopIteration, ValueError) as exc:
        errors.append(str(exc))
    return errors


def refresh_schedule(api, registry, runtime):
    rt = api['recovery']
    old_projection, issues = rt.apply_ordinary_budget_allocations(registry, runtime, rt.canonical_schedule(registry))
    need(not issues, '；'.join(issues))
    if runtime.get('continuations'):
        # 原补救片段不可丢弃；以原排程保片段，只校准池与新事件。
        schedule = copy.deepcopy(runtime.get('recoverySchedule', old_projection))
        planned = {e['eventId']: e for es in old_projection.values() for e in es}
        for day, events in schedule.items():
            events[:] = [e for e in events if e.get('kind') != 'conditional-extension']
            for e in events:
                if e['eventId'] in planned:
                    target = planned[e['eventId']]
                    if e['kind'] == 'repair-budget':
                        fragments = sum(x['minutes'] for x in events if x.get('kind') == 'recovery-fragment' and
                                        any(f['eventId'] == x['eventId'] and f['budgetSlotId'] == e['eventId']
                                            for r in runtime['continuations'].values() for f in r['fragments']))
                        e['minutes'] = target['minutes']-fragments
                    else:
                        e.update(target)
            for i,e in enumerate(old_projection[day]):
                if e['kind'] == 'conditional-extension':
                    poolpos = next(j for j,z in enumerate(events) if z['eventId'] == e['budgetSlotId'])
                    events.insert(poolpos, copy.deepcopy(e))
        runtime['recoverySchedule'] = schedule
    else:
        runtime['recoverySchedule'] = old_projection
    issues = rt.check_runtime_schedule(registry, runtime)
    need(not issues, '；'.join(issues))
    return runtime


def reserve(api, registry, runtime, unit_ids, review, scenario=False):
    inactive(runtime)
    binding = validate_catalog(api, registry)
    need(review.get('reviewerEvidence') and review.get('downstreamAndRestReview'), '缺精确逐日/短休可信审单')
    selected = [r for uid in unit_ids for r in unit_for(registry, uid)['rounds']]
    need(selected and len({r['taskId'] for r in selected}) == len(selected), '重复预约')
    if not scenario:
        need(len(unit_ids) == 1 and selected[0]['plannedDay'] == runtime.get('day'), '首段只能当日准备')
        source_check(api, registry, runtime, selected[0])
    else:
        need(review.get('scenarioReservation') is True and review.get('noStudentFailureClaim') is True, '事前完整场景计划不得伪记学生失败')
    new = copy.deepcopy(runtime)
    rid = review.get('reviewId') or 'EXT-REVIEW:'+uuid.uuid4().hex
    need(rid not in new.get('extensionReviews', {}), '审单ID已用')
    trusted = dict(review, schemaVersion=SCHEMA, sourceConfigSHA256=registry['sourceConfigSHA256'],
                   catalogBindingSHA256=digest(binding), runtimeRevision=runtime.get('recoveryRevision', 0),
                   tasks=[r['taskId'] for r in selected], scenarioReservation=scenario)
    new.setdefault('extensionReviews', {})[rid] = trusted
    slots = {s['day']: s for s in registry['dayBudgetSlots'] if s.get('budgetClass') == 'daily-public-pool'}
    # 当前源budgetClass兼容：仅canonical中明确repair-budget且唯一当日池。
    if len(slots) != 30:
        slots = {s['day']: s for s in registry['dayBudgetSlots'] if any(e['eventId'] == s['budgetSlotId'] and e['kind'] == 'repair-budget'
                 for e in api['recovery'].canonical_schedule(registry).get(str(s['day']), []))}
    for spec in selected:
        aid = 'EXT:'+spec['taskId']
        need(aid not in new.get('extensionBudgetAllocations', {}), '整段已有预约/已耗，不能重建')
        need(spec['plannedDay'] >= runtime['day'], '过去日余额不可预约')
        slot = slots[spec['plannedDay']]
        new.setdefault('extensionBudgetAllocations', {})[aid] = dict(eventId=aid,taskId=spec['taskId'], day=spec['plannedDay'],
            budgetSlotId=slot['budgetSlotId'], plannedMinutes=spec['minutes'], releasedMinutes=0,
            spentMinutes=0, reservationRemaining=spec['minutes'], reviewId=rid, reviewSHA256=digest(trusted))
    new['extensionRuntimeSchema'] = SCHEMA
    return refresh_schedule(api, registry, new)


def prepare(api, registry, runtime, unit_id, review):
    return reserve(api, registry, runtime, [unit_id], review)


def begin(api, registry, runtime, task_id, phase, evidence):
    inactive(runtime)
    validate_catalog(api, registry)
    rt = api['recovery']
    need(not rt.check_clock(runtime), '真实当前日时钟未核清')
    spec = rounds(registry)[task_id]
    need(runtime['day'] == spec['plannedDay'], '不准提前花未来预约')
    source = source_check(api, registry, runtime, spec)
    allocation = allocation_for(runtime, task_id)
    need(allocation['reservationRemaining'] > 0, '没有未耗预约')
    record = runtime.get('extensionRounds', {}).get(task_id, {})
    done = record.get('actions', [])
    need(len(done) < 6 and phase == PHASES[len(done)], '动作必须probe→bridge→write→freeze→check→return')
    previous = spec.get('previousRoundCheckTaskId')
    need(not previous or runtime.get('extensionRounds', {}).get(previous, {}).get('status') == 'closed', '上一完整段尚未CHECK及返回，不跨日/跳段')
    need(evidence.get('sourceMessageId') and evidence.get('actualSourceInspection'), '缺本次真实动作开始消息')
    if phase != 'probe':
        need(record.get('probe', {}).get('classification') == 'new-condition-difficulty', '原必要先修失败或无需桥，不能免费伪造新增失败')
    if phase == 'check':
        need(record.get('frozen'), '自己完整新稿未冻结，禁止提前答案')
    loc = api_locations(registry).get(spec['afterStageId'])
    need(loc and loc[0] <= runtime['day'], '插入点未到')
    anchor = runtime.get('completedStages', {}).get(spec['afterStageId'], {})
    need(anchor.get('complete') is True and anchor.get('formal') is True and anchor.get('actualEvidence') and
         isinstance(anchor.get('actualCompletionDay'), int) and anchor['actualCompletionDay'] <= runtime['day'], '真实插入原点未完成')
    new = copy.deepcopy(runtime)
    if not record:
        record = dict(taskId=task_id, unitId=spec['unitId'], roundId=spec['roundId'], status='pending',
                      attemptId='EXT-ATTEMPT:'+uuid.uuid4().hex, actions=[], progress=[], helpHistory=[],
                      baselineIdentities=source)
        new.setdefault('extensionRounds', {})[task_id] = record
    clock = runtime['occupiedClock']
    action = next(a for a in spec['actions'] if a['kind'] == phase)
    new['extensionActiveExecution'] = dict(taskId=task_id, unitId=spec['unitId'], roundId=spec['roundId'],
         phase=phase, actionId=action['actionId'], attemptId=record['attemptId'], day=runtime['day'],
         sequence=clock['sequence'], utc=clock['lastObservedAtUTC'], occupiedMinutes=clock['occupiedMinutes'],
         currentStageId=runtime.get('currentStageId'), beginEvidence=copy.deepcopy(evidence), nonce=uuid.uuid4().hex)
    role = {'probe':'student', 'bridge':'bridge', 'check':'answer'}.get(phase)
    release = copy.deepcopy(spec['roles'][role]) if role else None
    return new, release


def check_new_draft(api, spec, record, draft):
    need(draft.get('taskId') == spec['taskId'] and draft.get('attemptId') == record['attemptId'] and
         draft.get('sourceMessageId') and draft.get('draftVersionId') and draft.get('actualDraft') and
         draft.get('intent') == 'final' and draft.get('helpHistory') == record['helpHistory'], '最终稿需明确提交，同轮task/attempt/帮助史及原文')
    need(draft.get('outputKeys') == spec['outputKeys'], '完整新稿输出缺项或换题')
    need(not api['check_final_frozen_submission'](draft), '新稿必须真实最终提交；半稿/求助原样保存，不自动最终')
    for ref in draft.get('attachmentRefs', []):
        root = Path(api['B']).resolve(); path = (root/ref['sourceRef']).resolve()
        need(path.is_relative_to(root) and path.is_file() and file_sha(path) == ref['sha256'], '图附件必须当前真实源字节')
        provenance=ref.get('studentOrigin',{})
        need(provenance.get('taskId')==spec['taskId'] and provenance.get('attemptId')==record['attemptId'] and
             provenance.get('sourceMessageId')==draft['sourceMessageId'] and provenance.get('createdBy')=='student' and
             provenance.get('actualSourceInspection'), '附件必须是本轮实际学生自产提交，教师材料/题面不充学生图')
        forbidden={f['sha256'] for role in spec['roles'].values() for f in role.get('figureDisplays',[])}
        need(ref['sha256'] not in forbidden and ref['sourceRef'] not in {f['file'] for role in spec['roles'].values() for f in role.get('figureDisplays',[])}, '教师桥图不能冒学生新稿')
    if spec['taskId'] == 'R11-D20-U05-A':
        need(draft.get('attachmentRefs'), '要求完整对照图，不得纯文字替代附件')


def validate_new_assessment(api, registry, runtime, spec, record):
    frozen = record.get('frozen', {})
    draft = frozen.get('draft', {})
    check_new_draft(api, spec, record, draft)
    assessment = record.get('assessment', {})
    checks = assessment.get('outputChecks', [])
    need(assessment.get('taskId') == spec['taskId'] and assessment.get('attemptId') == record['attemptId'] and
         assessment.get('draftSHA256') == digest(draft) and assessment.get('frozenSHA256') == digest(frozen) and
         len(checks) == len(spec['outputKeys']) and {c.get('outputKey') for c in checks} == set(spec['outputKeys']), '核答必须本轮冻结全文、全部输出')
    for c in checks:
        need(c.get('taskId') == spec['taskId'] and c.get('attemptId') == record['attemptId'] and
             c.get('draftContentSHA256') == draft['draftContentSHA256'] and c.get('attachmentSHA256s') == [r['sha256'] for r in draft.get('attachmentRefs', [])] and
             c.get('helpHistorySHA256') == digest(record['helpHistory']) and c.get('status') in ('correct', 'incorrect', 'incomplete') and
             c.get('draftEvidence') and c.get('mathematicalReason'), '逐输出需真实稿/附件/帮助及理由，不能只报正确')
    return assessment


def finish(api, registry, runtime, checkpoint):
    active = runtime.get('extensionActiveExecution', {})
    need(active, '无本轮正在执行动作')
    rt = api['recovery']; spec = rounds(registry)[active['taskId']]
    need(not rt.check_clock(runtime, allow_overrun=True), '实际时钟链损坏')
    clock = runtime['occupiedClock']
    need(runtime['day'] == active['day'] and runtime.get('currentStageId') == active.get('currentStageId'), '动作中换日或换原点')
    observations = [o for o in clock['observations'] if o['sequence'] > active['sequence']]
    need(observations and observations[0]['fromUTC'] == active['utc'] and
         all(a['toUTC'] == b['fromUTC'] for a,b in zip(observations, observations[1:])), '需begin后的连续真实观察，不接受手填时长')
    occupied = sum(o['elapsedMinutes'] for o in observations)
    need(occupied > 0 and abs(clock['occupiedMinutes']-active['occupiedMinutes']-occupied) < EPS, '动作实际占用不守恒')
    ids = [o['observationId'] for o in observations]
    claims = runtime.get('extensionClockClaimIds', {})
    need(not any(str(active['day'])+':'+oid in claims for oid in ids), '重复消费时钟观察')
    # begin之后不会允许普通/recovery并发，仍检查历史已付链，防绕入口复用。
    paid = [oid for rec in runtime.get('continuations', {}).values() for entries in rec.get('chunkTimingEvidence', {}).values()
            for t in (entries if isinstance(entries,list) else [entries]) for oid in t.get('clockObservationIds', [])]
    paid += [oid for entries in runtime.get('stageTimingEvidence', {}).values() for e in (entries if isinstance(entries,list) else [entries]) for oid in e.get('clockObservationIds', [])]
    need(not set(ids)&set(paid), '该观察已由原普通/补救收费')
    need(checkpoint.get('sourceMessageId') and checkpoint.get('actualEvidence'), '动作完成缺真实消息及产物')
    new = copy.deepcopy(runtime); rec = new['extensionRounds'][active['taskId']]
    allocation = allocation_for(new, active['taskId']); phase = active['phase']
    # 超耗先保全事实；不丢稿、不截断时钟、不授完成。
    allocation['spentMinutes'] += occupied
    allocation['reservationRemaining'] -= occupied
    action = next(a for a in spec['actions'] if a['kind'] == phase)
    debt = max(0, -allocation['reservationRemaining'], occupied-action['minutes'], clock['occupiedMinutes']-300)
    if allocation['reservationRemaining'] < 0:
        allocation['plannedMinutes'] += -allocation['reservationRemaining']; allocation['reservationRemaining'] = 0
    timing = dict(actionId=active['actionId'], phase=phase, day=active['day'], begin=active,
                  observations=copy.deepcopy(observations), clockObservationIds=ids, occupiedMinutes=occupied,
                  workMinutes=sum(o['elapsedMinutes'] for o in observations if o['phase'] == 'work'), checkpoint=copy.deepcopy(checkpoint))
    for oid in ids:
        new.setdefault('extensionClockClaimIds', {})[str(active['day'])+':'+oid] = active['actionId']
    rec.setdefault('actualTimings', []).append(timing)
    if checkpoint.get('actualDraft'):
        rec['progress'].append(copy.deepcopy(checkpoint))
    if checkpoint.get('actualHelp'):
        rec['helpHistory'].append(copy.deepcopy(checkpoint['actualHelp']))
    new.pop('extensionActiveExecution', None)
    if not all(o['phase'] in ('work','model-wait') for o in observations) or not any(o['phase']=='work' and o['elapsedMinutes']>0 for o in observations):
        new.setdefault('extensionTimeDebts',[]).append(dict(taskId=spec['taskId'],actionId=active['actionId'],minutes=debt,timingSHA256=digest(timing),status='action-incomplete',reason='纯等待或短休不能充本动作产物'))
        rec['status']='time-debt-pending'
        return new
    if debt > EPS:
        new.setdefault('extensionTimeDebts', []).append(dict(taskId=spec['taskId'],actionId=active['actionId'],minutes=debt,timingSHA256=digest(timing),status='unsettled'))
        rec['status'] = 'time-debt-pending'
        return new
    if phase == 'probe':
        probe = checkpoint.get('probe', {})
        need(probe.get('actualFirstDraftOrHelp') and probe.get('teacherExpressionChecked') and
             probe.get('originalPrerequisitesStillCorrect') is True and
             probe.get('classification') in ('new-condition-difficulty', 'already-complete'), 'probe需本地真实初稿/求助及最早原因，不伪造原失败')
        rec['probe'] = copy.deepcopy(probe)
        if probe['classification'] == 'already-complete':
            # 短路只保真实未深化；不自动授完整正确。未花预约可走取消。
            rec['status'] = 'no-bridge-needed'
    elif phase == 'write':
        need(checkpoint.get('actualDraft') or checkpoint.get('actualHelp'), '写动作必须保存实际半稿/完整稿或求助')
    elif phase == 'bridge':
        help_value=checkpoint.get('actualHelp',{})
        need(help_value.get('taskId')==spec['taskId'] and help_value.get('attemptId')==rec['attemptId'] and
             help_value.get('outputKeys')==spec['outputKeys'] and help_value.get('actualHelpContent')==spec['roles']['bridge']['payload'], '桥已实际释放，必须保存本轮精确实际帮助，不能漏记或跨task')
    elif phase == 'freeze':
        draft = checkpoint.get('draft', {})
        check_new_draft(api, spec, rec, draft)
        need(any(p.get('actualDraft') == draft['actualDraft'] and p.get('sourceMessageId') == draft['sourceMessageId'] for p in rec['progress']), '不能把另一稿或未实际写过的稿冻结')
        rec['frozen'] = dict(taskId=spec['taskId'],attemptId=rec['attemptId'],draft=copy.deepcopy(draft), freezeTimingSHA256=digest(timing))
    elif phase == 'check':
        rec['assessment'] = copy.deepcopy(checkpoint.get('assessment', {}))
        validate_new_assessment(api, registry, new, spec, rec)
    elif phase == 'return':
        assessment = validate_new_assessment(api, registry, new, spec, rec)
        need(all(c['status'] == 'correct' for c in assessment['outputChecks']) and checkpoint.get('methodReturnEvidence'), '未核全对或未返回方法关系，不关完整段')
        rec['status'] = 'closed'; rec['closedDay'] = runtime['day']
        new.setdefault('extensionCompletionReviews', {})[spec['taskId']] = dict(attemptId=rec['attemptId'],frozenSHA256=digest(rec['frozen']),assessmentSHA256=digest(assessment), returnTimingSHA256=digest(timing))
    rec['actions'].append(phase)
    if phase == 'return':
        allocation['releasedMinutes'] += allocation['reservationRemaining']; allocation['reservationRemaining'] = 0
        unit = unit_for(registry, spec['unitId'])
        new.setdefault('extensions', {})[spec['unitId']] = dict(status='complete' if all(new['extensionRounds'].get(r['taskId'], {}).get('status') == 'closed' for r in unit['rounds']) else 'pending', learningCreditGranted=False)
    return refresh_schedule(api, registry, new)


def cancel(api, registry, runtime, unit_id, evidence):
    inactive(runtime)
    need(evidence.get('sourceMessageId') and evidence.get('reason'), '取消须真实依据')
    new = copy.deepcopy(runtime)
    for spec in unit_for(registry, unit_id)['rounds']:
        allocation = allocation_for(new, spec['taskId'])
        rec = new.get('extensionRounds', {}).get(spec['taskId'], {})
        need(not rec.get('actions') or rec.get('status') in ('closed', 'no-bridge-needed'), '已开始未完段不能退预约冒未开始')
        if not rec.get('actions'):
            allocation['releasedMinutes'] += allocation['reservationRemaining']; allocation['reservationRemaining'] = 0
        elif rec.get('status') == 'no-bridge-needed':
            allocation['releasedMinutes'] += allocation['reservationRemaining']; allocation['reservationRemaining'] = 0
            new['extensionRounds'][spec['taskId']]['status']='cancelled-no-bridge'
        allocation['cancellationEvidence'] = copy.deepcopy(evidence)
    new.setdefault('extensions', {})[unit_id] = dict(status='cancelled-not-completed',learningCreditGranted=False)
    return refresh_schedule(api, registry, new)


def pending(runtime, day=None):
    result = []
    for a in runtime.get('extensionBudgetAllocations',{}).values():
        if a.get('reservationRemaining',0)>EPS and (day is None or a['day']<=day) and runtime.get('extensionRounds',{}).get(a['taskId'],{}).get('status')!='closed':
            result.append(a['taskId'])
    for task, rec in runtime.get('extensionRounds', {}).items():
        if rec.get('status') not in ('closed','cancelled-no-bridge') and (day is None or any(t['day'] == day for t in rec.get('actualTimings', []))):
            result.append(task)
    return sorted(set(result))


def install(api):
    rt = api['recovery']
    if getattr(rt, '_r11_conditional_installed', False):
        return
    old_wallet = rt.ordinary_slot_committed
    old_apply = rt.apply_ordinary_budget_allocations
    old_check = rt.check_runtime_schedule
    def wallet(runtime, slot):
        return old_wallet(runtime, slot)+extension_committed(runtime, slot)
    def apply(registry, runtime, schedule):
        current, issues = old_apply(registry, runtime, schedule)
        projected, extra = planned_events(registry, runtime, current)
        return projected, issues+extra
    def check(registry, runtime):
        return old_check(registry, runtime)+schedule_issues(api, registry, runtime)
    rt.ordinary_slot_committed, rt.apply_ordinary_budget_allocations, rt.check_runtime_schedule = wallet, apply, check
    # 所有原函数包括已保存alias的 globals 均指向同一个安装后钱包。
    owners = {id(fn.__globals__): fn.__globals__ for fn in vars(rt).values() if callable(fn) and hasattr(fn, '__globals__') and fn.__globals__.get('__file__') == getattr(rt, '__file__', None)}
    for namespace in owners.values():
        namespace.update(ordinary_slot_committed=wallet, apply_ordinary_budget_allocations=apply, check_runtime_schedule=check)
    old_registration = api['check_registration']
    def registration(registry, *args, **kwargs):
        issues = old_registration(registry, *args, **kwargs)
        if registry.get(KEY):
            try: validate_catalog(api, registry)
            except (ValueError, KeyError, OSError) as exc: issues += [str(exc)]
        return issues
    api['check_registration'] = registration
    old_request = api['check_request']
    def request(registry, runtime, req):
        issues = old_request(registry, runtime, req)
        if runtime.get('extensionActiveExecution'):
            issues += ['条件深化动作正在执行，普通材料/核答不能并发']
        original_active=runtime.get('originalCheckActiveExecution')
        if original_active and (req.get('stageId')!=original_active['stageId'] or req.get('action') not in ('recordAssessment','recordEvidence')):
            issues += ['原CHECK正在执行，不能并发释放另一材料或动作']
        conditional_materials={m.get('materialId') for s in rounds(registry).values() for m in s['roles'].values()}
        if req.get('materialId') in conditional_materials or str(req.get('materialId', '')).startswith(('R11:CONDITIONAL:', 'R11:D20:')) or req.get('learningTaskId') in rounds(registry):
            issues += ['条件材料只由专用可信分相入口释放']
        if runtime.get('extensionTimeDebts'): issues += ['条件深化真实超耗尚未结清']
        return issues
    api['check_request'] = request
    def guard(fn):
        @functools.wraps(fn)
        def wrapped(registry, runtime, *args, **kwargs):
            need(not runtime.get('extensionActiveExecution') and not runtime.get('originalCheckActiveExecution') and not runtime.get('extensionTimeDebts'), '条件/原核答动作执行或超耗未结，原入口不可并发')
            return fn(registry, runtime, *args, **kwargs)
        return wrapped
    for name in ('begin_execution', 'register_reviewed', 'allocate_reviewed_ordinary_time'):
        if hasattr(rt, name): setattr(rt, name, guard(getattr(rt, name)))
    old_advance=rt.advance_occupied_day
    def advance(registry,runtime,*args,**kwargs):
        need(not runtime.get('extensionActiveExecution') and not runtime.get('originalCheckActiveExecution') and not pending(runtime,runtime.get('day')) and not runtime.get('extensionTimeDebts'), '本日新增动作/预约或原核答未完，不得换日')
        return old_advance(registry,runtime,*args,**kwargs)
    rt.advance_occupied_day=advance
    for name in ('start_trusted_learning_write','start_trusted_original_write','start_trusted_paper','start_trusted_paper_continuation','start_trusted_mixed','continue_trusted_mixed'):
        if name in api: api[name] = guard(api[name])
    old_close = rt.close_occupied_day
    def close(runtime, *args, **kwargs):
        need(not runtime.get('extensionActiveExecution') and not runtime.get('originalCheckActiveExecution') and not pending(runtime, runtime.get('day')) and not runtime.get('extensionTimeDebts'), '本日新增动作/完整段或原核答未结，不得封日')
        return old_close(runtime, *args, **kwargs)
    rt.close_occupied_day = close
    old_receipt = api.get('read_r11_day_receipt')
    if old_receipt:
        def receipt():
            result = old_receipt()
            root = Path(api['B']); runtime = json.loads((root/'方案/课堂执行/正式课堂运行证据R5.json').read_text(encoding='utf-8-sig'))
            result['conditionalDepthPending'] = pending(runtime, runtime.get('day'))
            result['conditionalDepthActive'] = copy.deepcopy(runtime.get('extensionActiveExecution'))
            result['originalCheckActive']=copy.deepcopy(runtime.get('originalCheckActiveExecution'))
            if result['conditionalDepthPending'] or result['conditionalDepthActive'] or result['originalCheckActive'] or runtime.get('extensionTimeDebts'):
                result['closeAllowed'] = False
            return result
        api['read_r11_day_receipt'] = receipt
    def commit(operation, expected_sha, payload):
        need(api['inspect_current']().get('allowed') is True, '当前整轮准入未开放')
        root = Path(api['B']); rp = root/'方案/课堂执行/已审课堂活动登记R5.json'
        registry = json.loads(rp.read_text(encoding='utf-8-sig'))
        controls = [rp, root/'方案/课堂执行/R5当前升级准入.json', root/'当前版本.json']
        hashes = {p:file_sha(p) for p in controls}
        def transform(runtime):
            need(all(file_sha(p) == h for p,h in hashes.items()) and api['inspect_current']().get('allowed') is True, '锁内准入/源漂移')
            auth = runtime.get('authorization', {})
            need(runtime.get('formalStarted') is True and auth.get('explicitFormalStart') is True and
                 auth.get('grantedAfterUpgrade') is True and auth.get('sourceUserMessage'), '未获本轮用户正式开课授权')
            gate_control=json.loads((root/'方案/课堂执行/R5当前升级准入.json').read_text(encoding='utf-8-sig'))
            approved=gate_control.get('approvedSourceHashes',{})
            binding=registry.get('R11ConditionalDepthBinding',{})
            need(gate_control.get('fullAdmission') is True and approved.get(binding.get('file'))==binding.get('sha256') and
                 approved.get(binding.get('reportRef',{}).get('file'))==binding.get('reportRef',{}).get('sha256') and
                 approved.get('方案/课堂执行/R11条件深化可信接线.py')==file_sha(Path(__file__)), '现役fullAdmission来源未涵盖目录/非作者报告/helper')
            admitted_api=dict(api)
            def admitted_request(reg,run,req):
                return api['check_request'](reg,dict(run,upgradeFullyAdmitted=True),req)
            admitted_api['check_request']=admitted_request
            before = {k:digest(runtime.get(k)) for k in PROTECTED}
            if operation == 'prepare': new = prepare(api, registry, runtime, payload['unitId'], payload['review'])
            elif operation == 'reserve-scenario': new = reserve(api, registry, runtime, payload['unitIds'], payload['review'], True)
            elif operation == 'begin':
                new, released = begin(api, registry, runtime, payload['taskId'], payload['phase'], payload['evidence'])
                new['extensionLastRelease'] = dict(payload=released, phase=payload['phase'], taskId=payload['taskId'])
            elif operation == 'observe':
                need(runtime.get('extensionActiveExecution') or runtime.get('originalCheckActiveExecution'), '没有正在执行的条件动作或原CHECK')
                ids = {o['observationId'] for o in runtime['occupiedClock']['observations']}
                need(payload['observationId'] not in ids, '重复时间观察拒绝')
                new = rt.observe_occupied_time(runtime, payload['observedAtUTC'], payload['observationId'], payload['phase'], payload['evidence'])
            elif operation == 'finish': new = finish(api, registry, runtime, payload['checkpoint'])
            elif operation == 'cancel': new = cancel(api, registry, runtime, payload['unitId'], payload['evidence'])
            elif operation == 'archive-original-check': new = archive_original_assessment(admitted_api, registry, runtime, payload['request'])
            elif operation == 'begin-original-check': new = begin_original_check(admitted_api,registry,runtime,payload['request'],payload['evidence'])
            elif operation == 'finish-original-check': new = finish_original_check(admitted_api,registry,runtime,payload['requests'],payload['checkpoint'])
            else: raise ValueError('未知条件深化操作')
            need(all(digest(new.get(k)) == value for k,value in before.items() if not (operation=='finish-original-check' and k in ('completedStages','recoveryFailures'))), '条件入口不可改原事实/控制')
            need(all(file_sha(p) == h for p,h in hashes.items()), '提交前源/控制漂移')
            new['recoveryRevision'] = runtime.get('recoveryRevision', 0)+1
            return new
        return rt.atomic_runtime_update(root/'方案/课堂执行/正式课堂运行证据R5.json', expected_sha, transform)
    api['commit_trusted_r11_conditional_depth'] = commit
    rt._r11_conditional_installed = True
    rt._r11_conditional_wallet = wallet


def wire_gate(source):
    """只输出完整gate文本；不安装、不写O/B、不删除任何原钩子。"""
    anchor = "if __name__=='__main__':"
    need(source.count(anchor) == 1, 'gate唯一入口锚点不符')
    need('_r11_conditional_spec' not in source, '已接线，拒重复覆盖')
    insertion = "_r11_conditional_spec = importlib.util.spec_from_file_location('r11_conditional_depth',Path(__file__).with_name('R11条件深化可信接线.py'))\n_r11_conditional_module = importlib.util.module_from_spec(_r11_conditional_spec)\n_r11_conditional_spec.loader.exec_module(_r11_conditional_module)\n_r11_conditional_module.install(globals())\n"
    return source.replace(anchor, insertion+anchor)
