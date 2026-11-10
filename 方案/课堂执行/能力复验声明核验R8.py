"""只核可选能力声明，不创建学习事实；原问保持不能由自有报告代授。"""
import hashlib
import json
from datetime import datetime, timezone, timedelta

def content_sha(record):
    payload = {'actualDraft': record.get('actualDraft'), 'attachmentRefs': record.get('attachmentRefs', [])}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()

def object_sha(record):
    return hashlib.sha256(json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()

def clock_for(runtime,day):
    return runtime.get('occupiedClock',{}) if day==runtime.get('day') else runtime.get('occupiedClockHistory',{}).get(str(day),{})

def calendar_date(stamp):
    value=datetime.fromisoformat(stamp.replace('Z','+00:00'))
    if value.tzinfo is None:raise ValueError('实际时刻缺时区')
    return value.astimezone(timezone(timedelta(hours=8))).date()

def capture_start(runtime,attempt_id):
    clock=runtime.get('occupiedClock',{});seq=clock.get('sequence')
    if clock.get('day')!=runtime.get('day') or clock.get('paused') or clock.get('closed'):
        raise ValueError('实际开始缺当前有效占用时钟')
    if seq==0:
        fact=dict(day=runtime['day'],atUTC=clock['startedAtUTC'],startEvidence=clock['startEvidence'],sourceConfigSHA256=clock['sourceConfigSHA256'])
        digest=object_sha(fact)
    else:
        positions=[p for p in clock.get('observations',[])+clock.get('pauseIntervals',[]) if p.get('sequence')==seq and p.get('toUTC')==clock.get('lastObservedAtUTC')]
        if len(positions)!=1:raise ValueError('开始位置未匹配唯一已保存时钟事实')
        item=positions[0];digest=object_sha({k:v for k,v in item.items() if k!='factSHA256'})
        if digest!=item.get('factSHA256'):raise ValueError('开始位置时钟内容签名不符')
    return dict(day=runtime['day'],atUTC=clock['lastObservedAtUTC'],sequence=seq,clockFactSHA256=digest,attemptId=attempt_id)

def writing_start_date(runtime,evidence):
    attempt_id=evidence.get('attemptId');found=[]
    for row in runtime.get('activeAttempts',{}).values():
        if row.get('attemptId')==attempt_id:found.append(row.get('actualStartAnchor'))
    for bucket in ('papers','assessmentSessions'):
        for row in runtime.get(bucket,{}).values():
            if row.get('attemptId')==attempt_id:found.append(row.get('actualStartAnchor'))
    found=[x for x in found if x]
    # 同一整卷可能有逐题alias，只能接受完全相同的真实开始锚。
    if not found or any(x!=found[0] for x in found):raise ValueError('缺当前同一attempt的唯一实际开始锚')
    anchor=found[0]
    if anchor.get('attemptId')!=attempt_id:raise ValueError('开始锚借另一尝试')
    clock=clock_for(runtime,anchor.get('day'));seq=anchor.get('sequence')
    if seq==0:
        fact=dict(day=anchor['day'],atUTC=clock.get('startedAtUTC'),startEvidence=clock.get('startEvidence'),sourceConfigSHA256=clock.get('sourceConfigSHA256'))
        digest=object_sha(fact);stamp=clock.get('startedAtUTC')
    else:
        matches=[o for o in clock.get('observations',[])+clock.get('pauseIntervals',[]) if o.get('sequence')==seq]
        if len(matches)!=1:raise ValueError('实际作答开始未绑定持久时钟位置')
        o=matches[0];digest=object_sha({k:v for k,v in o.items() if k!='factSHA256'});stamp=o.get('toUTC')
        if o.get('factSHA256')!=digest:raise ValueError('开始时钟事实已变')
    if anchor.get('clockFactSHA256')!=digest or anchor.get('atUTC')!=stamp:raise ValueError('实际开始时刻或内容已变')
    return calendar_date(stamp)

def checked_date(runtime, day, teacher_check, draft):
    """从持久实际占用观察核日期，不把课程日号当自然日。"""
    if not isinstance(teacher_check, dict):raise ValueError('缺实际核答时间锚')
    stamp=teacher_check.get('checkedAtUTC');oid=teacher_check.get('clockObservationId')
    clock=clock_for(runtime,day)
    matches=[o for o in clock.get('observations', []) if o.get('observationId')==oid and o.get('toUTC')==stamp]
    if not stamp or not oid or len(matches)!=1 or matches[0].get('phase') not in ('work','model-wait'):
        raise ValueError('核答时间未绑定该真实学习日的占用观察')
    observation=matches[0];binding=observation.get('evidence',{})
    if (not isinstance(binding,dict) or binding.get('purpose')!='actual-feedback-completed' or
        binding.get('draftVersionId')!=draft.get('draftVersionId') or binding.get('draftContentSHA256')!=content_sha(draft) or
        observation.get('factSHA256')!=object_sha({k:v for k,v in observation.items() if k!='factSHA256'})):
        raise ValueError('实际核答时钟未绑定该份稿的版本/内容')
    return calendar_date(stamp)

def check_retention_dates(registry,runtime,request):
    e=request.get('evidence',{})
    # 错误/半成最终稿可按attempt-only保真评估；它不授保持结果。
    if request.get('action')!='recordEvidence':return []
    if e.get('identity') not in ('retention','typeRetention'):return []
    task_id=e.get('learningTaskId')
    if e.get('identity')=='typeRetention':
        route=next((r for r in registry.get('scopeRoutes',[]) if r['scopeId']==e.get('scopeId')), {})
        mapping=route.get('completeBaseline',{});task_id=mapping.get('learningTaskId',mapping.get('taskId'))
    baseline=runtime.get('completeTaskBaselines',{}).get(task_id,{}) if task_id else runtime.get('completeBaselines',{}).get(e.get('scopeId'),{})
    try:
        first=checked_date(runtime,baseline.get('checkDay'),baseline.get('teacherCheckEvidence'),baseline)
        current=writing_start_date(runtime,e)
        if (current-first).days<2:return ['真实核答到本次实际开始作答未隔至少2自然日；晚核答不能延长保持间隔']
    except (ValueError,TypeError,KeyError,AttributeError) as exc:return ['保持实际日期未核清：'+str(exc)]
    return []

def check_claims(registry, runtime, request, attachment_validator=None):
    evidence = request.get('evidence', {})
    teacher = evidence.get('teacherCheckEvidence', {})
    claims = teacher.get('capabilityClaims', []) if isinstance(teacher, dict) else []
    task = next((t for t in registry.get('learningTasks', [])
                 if t.get('taskId') == evidence.get('learningTaskId')), {})
    contract = task.get('R8CapabilityReview')
    if not contract:
        return ['能力声明缺对应的已审自有任务合同'] if claims else []
    errors = []
    if claims and request.get('action')!='recordEvidence':
        errors.append('最终尝试评估仅保本次结果；能力通过声明须另经完整recordEvidence核验')
    if 'capabilityClaims' in evidence:
        errors.append('能力声明只能登记在teacherCheckEvidence.capabilityClaims，禁止歧义旁路')
    if evidence.get('identity') in ('retention', 'typeRetention'):
        errors.append('本报告不设整体保持身份；本次独立或迁移和逐能力延迟分别核')
    if evidence.get('scopeId') or evidence.get('sameOriginalRetention'):
        errors.append('自有报告不能回填来源原问保持')
    if not isinstance(claims, list):
        return errors + ['能力声明须为逐目标清单']
    goals = {g['goalId']: g for g in contract.get('goals', [])}
    routes = {r['scopeId']: r for r in registry.get('scopeRoutes', [])}
    mappings = contract.get('sourceMatrix', [])
    checks = {c.get('outputKey'): c for c in evidence.get('outputChecks', [])}
    seen = set()
    for claim in claims:
        if not isinstance(claim, dict):
            errors.append('能力声明项格式错误'); continue
        gid = claim.get('goalId'); goal = goals.get(gid)
        kind = claim.get('identity')
        signature = (gid, kind)
        if signature in seen: errors.append('同一目标身份不能重复声明')
        seen.add(signature)
        if not goal or kind not in ('capabilityDelayed', 'changedConditionTransfer'):
            errors.append('能力目标或声明身份未获当前合同批准'); continue
        own = {x['key'] for x in goal.get('ownOutputs', [])}
        branches = {b.get('branchId') if isinstance(b, dict) else b
                    for b in goal.get('requiredBranches', [])}
        branch_checks = claim.get('branchChecks', [])
        if not isinstance(branch_checks, list) or any(not isinstance(b, dict) for b in branch_checks):
            errors.append('能力分支核答须逐项明确'); continue
        if (set(claim.get('ownOutputKeys', [])) != own or not own or
                {b.get('branchId') for b in branch_checks} != branches or
                len(branch_checks) != len(branches)):
            errors.append('能力声明未完整定位本目标全部自身输出和分支')
        if any(checks.get(k, {}).get('status') != 'correct' or
               not checks.get(k, {}).get('draftEvidence') or
               not checks.get(k, {}).get('mathematicalReason') for k in own):
            errors.append('能力声明缺本次成功输出及实际稿依据')
        if any(b.get('status') != 'correct' or not b.get('draftEvidence') or
               not b.get('mathematicalReason') for b in branch_checks):
            errors.append('能力声明缺全部分支的实际正确核答')
        if (evidence.get('helpLevel') != 'none' or not claim.get('conditionAdaptationCheckEvidence') or
                not claim.get('actualExposureEvidence')):
            errors.append('能力声明缺无提示、条件适配或真实曝光核查')
        if kind == 'changedConditionTransfer':
            if not claim.get('changedConditions') or not claim.get('requiredAdaptation'):
                errors.append('能力迁移须有真实变化及必要改法')
            if claim.get('claimedUnseen') and (claim.get('exposed') is not False or evidence.get('exposed') is not False):
                errors.append('未见迁移须明确核清本次实际未曝光')
            continue
        if goal.get('claimPolicy', {}).get('sourceCapabilityRetentionEligible') is False:
            errors.append('新增共同推导或组合目标没有旧基线，不得声明来源能力保持'); continue
        expected = {m['sourceScopeId'] for m in mappings if gid in m.get('goalIds', [])}
        source_claims = claim.get('sourceBaselines', [])
        if not isinstance(source_claims, list) or any(not isinstance(x, dict) for x in source_claims):
            errors.append('来源基线声明格式错误'); continue
        if (not expected or {x.get('scopeId') for x in source_claims} != expected or
                len(source_claims) != len(expected)):
            errors.append('能力延迟须逐一核齐本目标全部来源基线'); continue
        day = runtime.get('day')
        for source in source_claims:
            sid = source['scopeId']; baseline = runtime.get('completeBaselines', {}).get(sid, {})
            required = set(routes.get(sid, {}).get('outputKeys', []))
            checked = baseline.get('checkDay')
            baseline_checks = baseline.get('outputChecks', [])
            if attachment_validator:
                errors += attachment_validator(baseline)
            if not baseline_checks:
                baseline_checks = baseline.get('teacherCheckEvidence', {}).get('outputChecks', []) if isinstance(baseline.get('teacherCheckEvidence'), dict) else []
            if not isinstance(baseline_checks, list) or any(not isinstance(c, dict) for c in baseline_checks):
                errors.append('来源实际逐输出核答格式错误：' + sid); continue
            by_key = {c.get('outputKey'): c for c in baseline_checks}
            if (baseline.get('formal') is not True or baseline.get('complete') is not True or
                    baseline.get('helpLevel') != 'none' or not required or
                    not baseline.get('teacherCheckEvidence') or
                    set(baseline.get('outputKeys', [])) != required or
                    not (baseline.get('actualDraft') or baseline.get('attachmentRefs')) or
                    set(by_key) != required or len(baseline_checks) != len(required) or
                    any(c.get('status') != 'correct' or not c.get('draftEvidence') or
                        not c.get('mathematicalReason') for c in baseline_checks)):
                errors.append('来源能力延迟缺真实成功完整无提示基线：' + sid)
            if (not isinstance(day, int) or isinstance(day, bool) or not isinstance(checked, int) or
                    isinstance(checked, bool) or not 1 <= checked <= day or day-checked < 2):
                errors.append('来源能力延迟未满足当前路线至少2个实际学习日；自然日另核：' + sid)
            try:
                first_date=checked_date(runtime,checked,baseline.get('teacherCheckEvidence'),baseline)
                current_date=writing_start_date(runtime,evidence)
                if (current_date-first_date).days<2:
                    errors.append('来源能力延迟实际日期未隔至少2个自然日：' + sid)
                if source.get('checkedAtUTC')!=baseline.get('teacherCheckEvidence',{}).get('checkedAtUTC'):
                    errors.append('声明核答时间与同份来源稿的真实核答不符：' + sid)
            except (ValueError,TypeError,AttributeError) as exc:
                errors.append('来源能力延迟真实日期未核清：'+sid+'：'+str(exc))
            if (not baseline.get('draftVersionId') or source.get('draftVersionId') != baseline.get('draftVersionId') or
                    source.get('checkDay') != checked or baseline.get('draftContentSHA256') != content_sha(baseline) or
                    source.get('draftContentSHA256') != content_sha(baseline)):
                errors.append('能力声明来源版本或核答日期与真实基线不符：' + sid)
            if any(c.get('sourceDraftVersionId') != baseline.get('draftVersionId') or
                   c.get('sourceDraftContentSHA256') != content_sha(baseline) for c in baseline_checks):
                errors.append('来源逐输出核答没有绑定该份真实稿版本和内容：' + sid)
    return list(dict.fromkeys(errors))
