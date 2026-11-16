"""从真实快照整理结课引用；不核答、不授成果、不代教师确认未完。"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

REG = '方案/课堂执行/已审课堂活动登记R5.json'
CFG = '方案/30天任务配置.json'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError('日结回执：' + message)


def task_feedback_issues(registry, runtime, task, api, multigoals):
    """复用原核验；普通核答还须逐输出绑定实际稿，不信complete标签。"""
    if api is None:
        return ['尚未调用当前原稿及核答核验']
    try:
        if task['checkStageId'] in multigoals:
            return api['check_current_multigoal_paid_feedback'](registry, runtime, multigoals[task['checkStageId']])
        if task.get('deliveryRounds'):
            return [issue for rd in task['deliveryRounds']
                    for issue in api['check_actual_round_feedback'](registry, runtime, task, rd)]
        frozen = runtime.get('frozenDrafts', {}).get(task['freezeMilestoneId'], {})
        issues = api['check_bound_learning_draft'](registry, runtime, {'requiredDraftBinding': dict(
            version=1, learningTaskId=task['taskId'], freezeMilestoneId=task['freezeMilestoneId'])})
        historical_or_paid = api.get('check_d1_recorded_feedback_completion')
        if historical_or_paid is not None:
            completion_issues = historical_or_paid(registry, runtime, task)
            if completion_issues is not None:
                # 仅五份精确第1天旧稿的核答已发生，错漏原样保留；不授全对或独立。
                return list(dict.fromkeys(issues + completion_issues))
        sid = task['checkStageId']
        proof = runtime.get('completedStages', {}).get(sid, {}).get('actualEvidence', {})
        assessment = proof.get('actualAssessment', {}) if isinstance(proof, dict) else {}
        assessment = assessment or runtime.get('currentGoalAssessments', {}).get(sid, {})
        if not assessment:
            for observation in runtime.get('stageTimingEvidence', {}).get(sid, []):
                if observation.get('actualAssessment'):
                    assessment = observation['actualAssessment']
        evidence = assessment.get('evidence', {})
        checks = evidence.get('outputChecks', [])
        expected = set(task['outputKeys'])
        if (assessment.get('stageId') != sid or assessment.get('activityId') != task.get('costOwner') or
                assessment.get('action') not in ('recordAssessment', 'recordEvidence') or
                evidence.get('learningTaskId') != task['taskId'] or
                not evidence.get('attemptId') or evidence.get('attemptId') != frozen.get('taskBinding', {}).get('attemptId') or
                evidence.get('draftVersionId') != frozen.get('draftVersionId') or
                evidence.get('draftContentSHA256') != frozen.get('draftContentSHA256') or
                len(checks) != len(expected) or {x.get('outputKey') for x in checks} != expected or
                any(x.get('status') != 'correct' or not x.get('draftEvidence') or not x.get('mathematicalReason') for x in checks)):
            issues.append('未见绑定本轮精确稿且覆盖全部原输出的实际核答')
        else:
            stage = api['recovery'].stage_index(registry)[sid][1]
            issues += api['check_dialogue_contract'](registry, runtime, assessment, stage)
        if issues:
            failure = runtime.get('recoveryFailures', {}).get(sid, {})
            cid = failure.get('resolutionContinuationId')
            continuation = runtime.get('continuations', {}).get(cid, {})
            ready = runtime.get('recoveredStageReadiness', {}).get(sid, {})
            review = continuation.get('completionEvidence', {})
            returned = review.get('allOriginalOutputChecks', review.get('returnedOutputChecks', []))
            if (failure.get('resolved') is True and continuation.get('status') == 'closed' and
                    ready.get('complete') is True and ready.get('formal') is True and ready.get('continuationId') == cid and
                    ready.get('actualEvidence') == review and expected == {x.get('outputKey') for x in returned} and
                    len(returned) == len(expected) and all(x.get('status') == 'correct' and x.get('draftEvidence') and
                                                        x.get('mathematicalReason') for x in returned)):
                # 只引用原可信close已核的补后就绪；不重写首次稿或授独立成果。
                return []
        return issues
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return ['原核答引用或完整性未核清：' + str(exc)]



def resolve_day_feedback_tasks(registry, runtime, api):
    """只读派生本日核答事件；沿原解析器选准确稿键，不回写登记或事实。"""
    tasks = {t['taskId']: copy.deepcopy(t) for t in registry['learningTasks']}
    current, issues = set(), {}
    day = runtime.get('day')
    day_stage_tasks = {tid for activity in registry['activities'] if activity.get('day') == day
                       for stage in activity.get('stages', []) for tid in stage.get('learningTaskIds', [])}
    for key, task in list(tasks.items()):
        events = task.get('executionEvents')
        if events:
            matches = [event for event in events
                       if event.get('plannedCheckDay', event.get('plannedDay')) == day]
            if not matches:
                if task.get('plannedDay') == day or key in day_stage_tasks:
                    current.add(key)
                    issues[key] = ['本日核答执行事件缺失，须核原登记；不将缺事件当完成']
                continue
            current.add(key)
            if len(matches) != 1:
                issues[key] = ['本日核答执行事件不唯一，须核原登记；不任取其他日旧稿']
                continue
            stage_id = matches[0].get('checkStageId')
        else:
            if task.get('plannedDay') != day and key not in day_stage_tasks:
                continue
            current.add(key)
            stage_id = task.get('checkStageId')
        if api is None:
            # 无原可信解析器时仍保欠项，不把派生位置当已完成。
            continue
        try:
            require(stage_id, '本日事件缺准确核答阶段')
            tasks[key] = api['resolve_learning_task_event'](
                registry, runtime, key, stage_id=stage_id)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            issues[key] = ['本日原核答事件未核清：' + str(exc)]
    return tasks, current, issues


def build(registry, runtime, source_hashes, api=None):
    """纯函数；保留缺失与未知，不以计划或冻结代替实际执行/正确。"""
    result = dict(version=1, readOnly=True, runtimeDigest=digest(runtime),
                  sourceHashes=copy.deepcopy(source_hashes),
                  learningCreditGranted=False, executionVersion=registry.get('executionVersion'))
    if runtime.get('formalStarted') is not True:
        return dict(result, status='not-started', day=None, closeAllowed=False)
    day = runtime.get('day')
    require(isinstance(day, int) and not isinstance(day, bool) and 1 <= day <= 30, '实际日号未知')
    require(runtime.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256') == source_hashes.get(CFG),
            '当前配置与运行绑定不一致')
    clock = runtime.get('occupiedClock', {})
    require(clock and runtime.get('timeBasis') == 'occupied-wall-clock-v1', '缺真实占用时钟')
    require(not clock.get('closed'), '本日已封存')
    stages = {s['stageId']: (a, s) for a in registry['activities'] for s in a['stages']}
    tasks, day_task_ids, event_issues = resolve_day_feedback_tasks(registry, runtime, api)
    multigoals = api['current_multigoal_specs'](registry) if api else {}
    feedback_issues = {}

    def feedback(key):
        if key not in feedback_issues:
            feedback_issues[key] = (event_issues[key] if key in event_issues else
                task_feedback_issues(registry, runtime, tasks[key], api, multigoals))
        return feedback_issues[key]
    pending, recorded, draft_refs, assessment_refs = [], [], [], []
    pending_ids = set()

    def add(key, kind, reference, reason):
        if key not in pending_ids:
            pending.append(dict(id=key, kind=kind, reference=reference, reason=reason))
            pending_ids.add(key)

    for sid, (activity, stage) in stages.items():
        if activity['day'] != day:
            continue
        fact = runtime.get('completedStages', {}).get(sid, {})
        if fact.get('formal') is True and fact.get('actualEvidence') and fact.get('complete') is True:
            recorded.append(dict(stageId=sid, factDigest=digest(fact),
                                 meaning='有真实执行记录；正确性和独立性须另读对应核答'))
        else:
            add('STAGE:' + sid, 'unconfirmed-stage', sid, '未见本目标完整执行证据；未答不记错误')
    for key, task in tasks.items():
        if key not in day_task_ids:
            continue
        issues = feedback(key)
        if issues:
            add('ASSESSMENT:' + key, 'pending-full-feedback', tasks[key].get('checkStageId'), issues)
    for key, draft in runtime.get('frozenDrafts', {}).items():
        binding = draft.get('taskBinding', {})
        task = tasks.get(binding.get('learningTaskId', binding.get('taskId')))
        if task and task.get('plannedDay') != day:
            continue
        draft_refs.append(dict(key=key, recordDigest=digest(draft),
                               draftVersionId=draft.get('draftVersionId'),
                               draftContentSHA256=draft.get('draftContentSHA256'),
                               attemptId=binding.get('attemptId'),
                               meaning='只证明已有冻结记录；不推断正确或掌握'))
    # 不替代各类核答协议，仅列实际保存的记录供教师复用。
    for container in ('currentGoalAssessments', 'deliveryRoundChecks', 'assessments'):
        for key, fact in runtime.get(container, {}).items():
            owner = stages.get(key)
            if owner and owner[0]['day'] != day:
                continue
            assessment_refs.append(dict(container=container, key=key, recordDigest=digest(fact)))
    checkpoint = runtime.get('checkpoint')
    if checkpoint and (checkpoint.get('unfinishedActions') or checkpoint.get('unresolvedOutputKeys')):
        add('CHECKPOINT:' + digest(checkpoint), 'actual-breakpoint', checkpoint.get('stageId'),
            '原断点仍有未完动作或输出')
    for key, failure in runtime.get('recoveryFailures', {}).items():
        if failure.get('resolved') is not True:
            add('FAILURE:' + key, 'unresolved-failure', key, '原失败/待核输出尚未关闭')
    for key, continuation in runtime.get('continuations', {}).items():
        if continuation.get('status') not in ('closed', 'cancelled-inapplicable'):
            add('CONTINUATION:' + key, 'open-continuation', key, '补救尚未闭合')
    for key, debt in runtime.get('actualTimeOverruns', {}).items():
        if debt.get('settled') is not True:
            add('OVERRUN:' + key, 'unsettled-time', key, '真实超时未结')
    for debt in runtime.get('normalTimeDebt', []):
        add('NORMAL-TIME-DEBT:' + digest(debt), 'unsettled-time', debt.get('writeStageId'), '普通阶段真实时间债未结')
    supplemental = runtime.get('supplementalFeedbackActiveExecution')
    if supplemental:
        add('SUPPLEMENTAL-FEEDBACK-ACTIVE:' + supplemental['checkId'], 'open-feedback',
            supplemental.get('taskId'), {'meaning': '旧冻稿补核尚在执行；不冒已核清', 'activeEvidence': copy.deepcopy(supplemental)})
    for key, debt in runtime.get('supplementalFeedbackTimeDebts', {}).items():
        add('SUPPLEMENTAL-FEEDBACK-DEBT:' + key, 'unsettled-time', debt.get('taskId'),
            {'meaning': '补核实际超耗或当次授时待结；可原样封存，不能删除清欠或换日', 'debtEvidence': copy.deepcopy(debt)})
    for paper_id, debt in runtime.get('paperTimeDebt', {}).items():
        add('PAPER-TIME-DEBT:' + digest(debt), 'unsettled-time', paper_id, '整卷真实时间债未结')
    valid_papers, valid_mixed = set(), set()
    for key, paper in runtime.get('papers', {}).items():
        if paper.get('timerStarted') or paper.get('entirePaperFrozen'):
            try:
                issues = api['check_protected_paper_final'](registry, runtime, key) if api else ['缺原始整卷核验']
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                issues = [str(exc)]
            if issues or not paper.get('entirePaperFrozen'):
                add('PAPER:' + key, 'unfinished-paper', key, issues or ['真实已开启保护卷尚未整卷冻结'])
            else:
                valid_papers.add(key)
    for key, session in runtime.get('assessmentSessions', {}).items():
        try:
            issues = api['check_mixed_completion'](registry, runtime, key) if api else ['缺综合卷原稿核验']
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            issues = [str(exc)]
        if issues or session.get('phase') != 'complete':
            add('MIXED:' + key, 'unfinished-mixed-session', key, issues or ['综合卷尚未完成'])
        else:
            valid_mixed.add(key)
    for index, item in enumerate(runtime.get('pendingWorkFromPreviousDay', [])):
        key = item.get('id') if isinstance(item, dict) else None
        key = key if isinstance(key, str) and key else 'CARRIED:' + digest(item)
        resolved = False
        if key.startswith('STAGE:'):
            fact = runtime.get('completedStages', {}).get(key[6:], {})
            resolved = fact.get('formal') is True and fact.get('complete') is True and bool(fact.get('actualEvidence'))
            related = [feedback(tid) for tid, t in tasks.items() if t.get('checkStageId') == key[6:]]
            resolved = resolved and not any(related)
        elif key.startswith('ASSESSMENT:'):
            task = tasks.get(key[11:])
            resolved = bool(task) and not feedback(key[11:])
        elif key.startswith('FAILURE:'):
            resolved = runtime.get('recoveryFailures', {}).get(key[8:], {}).get('resolved') is True
        elif key.startswith('CONTINUATION:'):
            resolved = runtime.get('continuations', {}).get(key[13:], {}).get('status') == 'closed'
        elif key.startswith('OVERRUN:'):
            resolved = runtime.get('actualTimeOverruns', {}).get(key[8:], {}).get('settled') is True
        elif key.startswith('PAPER:'):
            resolved = key[6:] in valid_papers
        elif key.startswith('MIXED:'):
            resolved = key[6:] in valid_mixed
        elif key.startswith(('SUPPLEMENTAL-FEEDBACK-ACTIVE:', 'SUPPLEMENTAL-FEEDBACK-DEBT:')):
            resolver = api.get('d1_feedback_carried_pending_resolved') if api else None
            resolved = bool(resolver and resolver(registry, runtime, key, item))
        elif key.startswith('NORMAL-TIME-DEBT:'):
            resolved = any(digest(row.get('debt')) == key.split(':', 1)[1] and row.get('settlementReviewId')
                           for row in runtime.get('normalTimeDebtHistory', [])) and key not in pending_ids
        elif key.startswith('PAPER-TIME-DEBT:'):
            resolved = any(digest(row.get('fact')) == key.split(':', 1)[1] and row.get('settlementReviewId')
                           for row in runtime.get('paperTimeDebtHistory', [])) and key not in pending_ids
        elif key.startswith('CHECKPOINT:'):
            sid = item.get('reference')
            if sid and key not in pending_ids:
                fact = runtime.get('completedStages', {}).get(sid, {})
                related = [feedback(tid) for tid, t in tasks.items() if t.get('checkStageId') == sid]
                resolved = (fact.get('formal') is True and fact.get('complete') is True and bool(fact.get('actualEvidence')) and not any(related))
                failure = runtime.get('recoveryFailures', {}).get(sid, {})
                cid = failure.get('resolutionContinuationId')
                resolved = resolved or (failure.get('resolved') is True and bool(cid) and
                                         runtime.get('continuations', {}).get(cid, {}).get('status') == 'closed')
        if not resolved:
            if key in pending_ids:
                current = next(row for row in pending if row['id'] == key)
                original = item.get('sourcePending', item) if isinstance(item, dict) else item
                if current != original:
                    current['sourcePending'] = copy.deepcopy(original)
            elif isinstance(item, dict) and item.get('id') == key:
                pending.append(copy.deepcopy(item))
                pending_ids.add(key)
            else:
                add(key, 'prior-pending-review', str(index), copy.deepcopy(item))
    result.update(status='actual-snapshot-review-required', day=day, closeAllowed=False,
                  actualClockDigest=digest(clock), occupiedMinutes=clock.get('occupiedMinutes'),
                  currentStageId=runtime.get('currentStageId'),
                  checkpointDigest=digest(checkpoint), recordedStages=recorded,
                  frozenDraftReferences=draft_refs, assessmentReferences=assessment_refs,
                  pendingCandidates=pending,
                  teacherDisplay=dict(
                      day=day, sourceVersion=registry.get('executionVersion'),
                      storedDrafts=len(draft_refs), storedAssessmentReferences=len(assessment_refs),
                      pendingCount=len(pending),
                      reviewMode='normal-exception-check' if not pending else 'additional-pending-review-count-actual-time',
                      notice='引用不是学习成果；无欠项时只核摘要与真实下一起点，有欠项逐项核并按实际占用付费'),
                  nextStart=None, teacherMustConfirmPendingAndNextStart=True)
    return result


def read_snapshot(root):
    root = Path(root)
    raw = {name: (root / name).read_bytes() for name in (REG, CFG, RUN)}
    parsed = {name: json.loads(data.decode('utf-8-sig')) for name, data in raw.items()}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}
    require(parsed[REG]['sourceConfigSHA256'] == hashes[CFG], '登记并非当前配置字节')
    return parsed[REG], parsed[RUN], hashes


def validate_close(registry, runtime, source_hashes, evidence, api=None):
    receipt = build(registry, runtime, source_hashes, api)
    require(receipt['status'] != 'not-started', '未开课不得生成正式日结')
    require(evidence.get('dayReceipt') == receipt, '回执缺失或快照已变，须重新生成')
    require(evidence.get('teacherReviewedAllPending') is True and evidence.get('pendingReviewEvidence'),
            '教师尚未核完整未完清单')
    work = evidence.get('pendingWork')
    require(isinstance(work, list) and all(isinstance(x, dict) and x.get('id') for x in work), '未完须逐项保身份')
    known = {x['id'] for x in receipt['pendingCandidates']}
    require(known <= {x['id'] for x in work}, '日结遗漏已知欠项，不能静默消失')
    require(len({x['id'] for x in work}) == len(work), '未完清单身份重复')
    by_id = {x['id']: x for x in work}
    require(all(all(by_id[row['id']].get(k) == v for k, v in row.items())
                for row in receipt['pendingCandidates']), '未完正文或实际引用被剥落/改写')
    start = evidence.get('nextStart', {})
    require(start.get('actualReason') and start.get('reference'), '下一起点须教师明确核定')
    if work:
        require(start['reference'] in {x['id'] for x in work}, '有欠项时下一起点须回实际欠项')
    else:
        stage_ids = {s['stageId'] for a in registry['activities'] for s in a['stages']}
        task_ids = {t['taskId'] for t in registry['learningTasks']}
        final_end = start['reference'] == 'END:DAY30' and runtime.get('day') == 30
        require(start['reference'] in stage_ids | task_ids or final_end, '下一起点不在当前登记且不是真实期末终点')
    return receipt


def install(api):
    rt = api['recovery']
    if getattr(rt, '_r11_day_receipt_installed', False):
        return
    old_close = rt.close_occupied_day

    def read_receipt():
        registry, runtime, hashes = read_snapshot(api['B'])
        return build(registry, runtime, hashes, api)

    def close(runtime, observed_at_utc, observation_id, phase, close_evidence):
        registry, saved_runtime, hashes = read_snapshot(api['B'])
        require(digest(saved_runtime) == digest(runtime), '锁内运行快照与回执来源不同')
        validate_close(registry, runtime, hashes, close_evidence, api)
        # 原接口记录最后一段真实占用并封存；CAS、授权及控制重查仍由原可信事务承担。
        return old_close(runtime, observed_at_utc, observation_id, phase, close_evidence)

    rt.close_occupied_day = close
    rt._r11_day_receipt_installed = True
    api['read_r11_day_receipt'] = read_receipt
    # 同课程日续课的新增可信事务；不改原回执与close校验逻辑。
    spec = importlib.util.spec_from_file_location('course_day_continuation',
        Path(__file__).with_name('课程日接续可信接线.py'))
    continuation = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(continuation)
    continuation.install(api)
    feedback_spec = importlib.util.spec_from_file_location('d1_feedback_supplement',
        Path(__file__).with_name('第1天原稿补核答可信接线.py'))
    feedback = importlib.util.module_from_spec(feedback_spec)
    feedback_spec.loader.exec_module(feedback)
    feedback.install(api)
