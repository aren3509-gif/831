"""第1天续：保课程日和旧封存，另记一次真实课堂时段；不改30日配置。

本模块只由原日结接线安装，正式写入继续共用原运行锁、CAS和准入。
旧作答、核答、公共池支付及预约均不重置。新增可信事务均不发送材料。
"""
from pathlib import Path
import copy
import hashlib
import json

MODULE = '方案/课堂执行/课程日接续可信接线.py'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
CFG = '方案/30天任务配置.json'
POLICY = dict(choice='甲', sourceUserMessage='甲', selectedAt='2026-11-16 06:26 +08:00')


def need(ok, message):
    if not ok:
        raise ValueError('第1天续：' + message)


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def install(api):
    rt = api['recovery']
    if getattr(rt, '_course_day_continuation_installed', False):
        return
    old_check = rt.check_occupied_clock
    old_observe = rt.observe_occupied_time
    old_grants = rt.user_overtime_grant_minutes
    old_advance = rt.advance_occupied_day
    old_request = api['check_request']
    old_commit = api['commit_trusted_recovery']
    old_receipt = api['read_r11_day_receipt']
    old_finish_write = api['finish_trusted_learning_write']

    def archive(runtime):
        clock = runtime.get('occupiedClock', {})
        if not clock.get('continuationSession'):
            return None
        history = runtime.get('occupiedContinuationHistory', {}).get(str(runtime.get('day')), [])
        need(runtime.get('day') == 1 and clock.get('continuationSession') == 1 and len(history) == 1,
             '续课身份或原封存档案不完整')
        entry = history[0]
        original = entry.get('clock', {})
        need(original.get('closed') is True and original.get('closedSHA256') == rt.object_sha(
            {k: v for k, v in original.items() if k != 'closedSHA256'}), '原封存时钟已改变')
        need(entry.get('recordSHA256') == rt.object_sha({k:v for k,v in entry.items() if k != 'recordSHA256'}),
             '续课历史档案已改变')
        need(clock.get('continuationSourceClosedSHA256') == original['closedSHA256'] and
             clock.get('continuationNetBaseline') == entry['daySpentNetMinutes'].get('1', 0) and
             clock.get('continuationOccupiedBaseline') == entry['daySpentOccupiedMinutes'].get('1', 0),
             '续课与原封存/累计用时基线失配')
        need(rt._utc(clock['startedAtUTC']) >= rt._utc(original['lastObservedAtUTC']), '续课早于原真实结束')
        return entry

    def clock_check(runtime, allow_overrun=False):
        try:
            entry = archive(runtime)
        except (ValueError, KeyError, TypeError) as exc:
            return [str(exc)]
        if not entry:
            return old_check(runtime, allow_overrun)
        view = copy.deepcopy(runtime)
        c = view['occupiedClock']
        view['daySpentNetMinutes']['1'] -= c['continuationNetBaseline']
        if abs(view['daySpentOccupiedMinutes']['1'] - c['continuationOccupiedBaseline'] - c['occupiedMinutes']) > rt.EPS:
            return ['第1天续：累计总占用与原封存/当前时段不一致']
        # 原检查精确比较浮点数；累积账相减有舍入误差，验证守恒后用原时段值。
        view['daySpentOccupiedMinutes']['1'] = c['occupiedMinutes']
        return old_check(view, allow_overrun)

    def message_time(value):
        from datetime import datetime, timezone
        need(isinstance(value, str) and value, '当次继续消息缺明确时间')
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        need(stamp.tzinfo is not None and stamp.utcoffset() is not None, '当次继续消息须含明确时区')
        return stamp.astimezone(timezone.utc)

    def affirmative(text):
        # 仅认当前明确肯定口令；政策“甲”、否定、条件句或转述不代继续。
        return isinstance(text, str) and text.strip().rstrip('。！!') in (
            '继续', '继续吧', '继续上课', '继续上课吧', '继续今天的课', '继续第1天续',
            '继续第1天', '我想继续', '我决定继续')

    def grants(runtime, day=None):
        clock = runtime.get('occupiedClock', {})
        if not clock.get('continuationSession'):
            return old_grants(runtime, day)
        archive(runtime)
        if day is not None and day != runtime.get('day'):
            return 0
        # 原11-11授时和旧手机补接线userOvertimeGrants均不能借入本续段。
        total, seen_refs, seen_sources = 0, set(), set()
        observations = {row['observationId']: row for row in clock.get('observations', [])}
        for grant in runtime.get('continuationOvertimeGrants', []):
            need(isinstance(grant, dict) and grant.get('grantSHA256') == rt.object_sha(
                {k:v for k,v in grant.items() if k != 'grantSHA256'}), '当前续段继续授权指纹不一致')
            need(grant.get('day') == runtime['day'] and
                 grant.get('continuationSession') == clock['continuationSession'] and
                 grant.get('continuationStartedAtUTC') == clock['startedAtUTC'] and
                 grant.get('previousClosedSHA256') == clock['continuationSourceClosedSHA256'],
                 '继续授权不属于当前续段/开场/原封存')
            text, ref, at = grant.get('sourceUserMessage'), grant.get('liveMessageRef'), grant.get('userMessageAtUTC')
            need(affirmative(text) and ref and ref not in seen_refs and grant.get('actualSourceInspection'),
                 '继续授权缺当次肯定原话/出处，或重复引用消息')
            source = rt.object_sha(dict(text=text, atUTC=message_time(at).isoformat(), liveMessageRef=ref))
            need(source not in seen_sources and grant.get('sourceIdentitySHA256') == source and
                 grant.get('grantId') == 'CONTINUATION-GRANT:' + source, '继续消息身份重复或被改签')
            observation = observations.get(grant.get('observationId'), {})
            need(observation and observation.get('toUTC') == grant.get('grantedAtUTC') and
                 rt._utc(clock['startedAtUTC']) <= message_time(at) and
                 rt._utc(observation['fromUTC']) <= message_time(at) <= rt._utc(grant['grantedAtUTC']) and
                 observation.get('phase') == 'other' and observation.get('evidence') == grant.get('sourceReview'),
                 '继续授权未绑定本续段真实消息时间与占用观察')
            need(all(grant.get(field) == grant['sourceReview'].get(field) for field in (
                'sourceUserMessage', 'userMessageAtUTC', 'liveMessageRef', 'continuationSession',
                'continuationStartedAtUTC', 'previousClosedSHA256', 'extraOccupiedMinutes', 'actualSourceInspection')),
                '继续授权与原观察中的当次用户消息/分钟不一致')
            occupied = sum(row['elapsedMinutes'] for row in clock['observations']
                           if row['sequence'] <= observation['sequence'])
            extra = grant.get('extraOccupiedMinutes')
            need(rt.minutes(extra) and 0 < extra <= 120 and
                 abs(occupied - grant.get('occupiedMinutesAtGrant', -1)) <= rt.EPS and
                 occupied >= 300 + total - rt.EPS, '继续授权分钟非法或尚未用尽当次上限')
            total += extra
            seen_refs.add(ref); seen_sources.add(source)
        return total

    def grant_overtime(registry, runtime, observed_at_utc, review):
        clock = runtime.get('occupiedClock', {})
        archive(runtime)
        need(clock.get('continuationSession') and not clock.get('closed') and not clock.get('paused'),
             '仅当前已开场且未封存/未暂停的续段可登记当次继续')
        need(not clock_check(runtime, allow_overrun=True), '续段真实占用链未核清')
        need(review.get('continuationSession') == clock['continuationSession'] and
             review.get('continuationStartedAtUTC') == clock['startedAtUTC'] and
             review.get('previousClosedSHA256') == clock['continuationSourceClosedSHA256'],
             '当次继续必须准确绑定当前续段/开场/原封存')
        text, ref = review.get('sourceUserMessage'), review.get('liveMessageRef')
        need(affirmative(text) and ref and review.get('actualSourceInspection'),
             '须当前用户当次明确继续原话、出处与实际判读；政策选甲不授时')
        msg_at = message_time(review.get('userMessageAtUTC'))
        end = rt._utc(observed_at_utc)
        need(rt._utc(clock['lastObservedAtUTC']) <= msg_at <= end and
             msg_at >= rt._utc(clock['startedAtUTC']), '旧消息或未到时的消息不能授权当前继续')
        extra = review.get('extraOccupiedMinutes')
        need(rt.minutes(extra) and 0 < extra <= 120, '单次继续须明确正分钟且不超过120')
        source = rt.object_sha(dict(text=text, atUTC=msg_at.isoformat(), liveMessageRef=ref))
        need(not any(grant.get('liveMessageRef') == ref or grant.get('sourceIdentitySHA256') == source
                     for grant in runtime.get('continuationOvertimeGrants', [])), '同条继续消息不能重复授时')
        limit = 300 + grants(runtime)
        observation_id = 'OBS:CONTINUATION-GRANT:' + source
        new = observe(runtime, observed_at_utc, observation_id, 'other', copy.deepcopy(review))
        occupied = new['occupiedClock']['occupiedMinutes']
        need(occupied >= limit - rt.EPS, '尚未用尽当前续段上限，不提前领取继续分钟')
        need(limit + extra > occupied + rt.EPS, '本次分钟不足覆盖已记录超耗，仍须停后继并报告')
        grant = dict(grantId='CONTINUATION-GRANT:' + source, day=runtime['day'],
            continuationSession=clock['continuationSession'], continuationStartedAtUTC=clock['startedAtUTC'],
            previousClosedSHA256=clock['continuationSourceClosedSHA256'], sourceUserMessage=text,
            userMessageAtUTC=review['userMessageAtUTC'], liveMessageRef=ref,
            sourceIdentitySHA256=source, grantedAtUTC=observed_at_utc, observationId=observation_id,
            extraOccupiedMinutes=extra, occupiedMinutesAtGrant=occupied,
            actualSourceInspection=review['actualSourceInspection'], sourceReview=copy.deepcopy(review),
            policy=dict(choice='甲', sourceUserMessage='甲', selectedAt='2026-11-16 08:38 +08:00',
                        meaning='仅政策选择；本条分钟仅来自当前用户当次继续消息'),
            meaning='仅放宽当前第1天续发课上限；实际超额保真，不改后日300分钟或旧钱包')
        grant['grantSHA256'] = rt.object_sha(grant)
        new.setdefault('continuationOvertimeGrants', []).append(grant)
        need(not clock_check(new), '当次继续授权后时钟一致性未通过')
        return new

    def observe(runtime, *args, **kwargs):
        entry = archive(runtime)
        new = old_observe(runtime, *args, **kwargs)
        if entry:
            new['daySpentOccupiedMinutes']['1'] = (
                new['occupiedClock']['continuationOccupiedBaseline'] + new['occupiedClock']['occupiedMinutes'])
        return new

    def receipt_for(registry, runtime):
        # 原回执仍逐项核稿/核答；封存后只读复核时临时打开副本，不改正式状态。
        view = copy.deepcopy(runtime)
        view['occupiedClock'].pop('closed', None)
        view['occupiedClock'].pop('closedSHA256', None)
        root = Path(api['B'])
        hashes = {name:file_sha(root/name) for name in (REG, CFG, RUN)}
        result = api['_r11_day_close_module'].build(registry, view, hashes, api)
        result['runtimeDigest'] = api['_r11_day_close_module'].digest(runtime)
        result['actualClockDigest'] = api['_r11_day_close_module'].digest(runtime['occupiedClock'])
        result['projectionNote'] = '只读复核原快照；临时移除封存标记以沿原回执逐项检查，正式文件未改变'
        return result

    def read_receipt():
        root = Path(api['B'])
        runtime = json.loads((root/RUN).read_text(encoding='utf-8-sig'))
        if not runtime.get('occupiedClock', {}).get('closed'):
            return old_receipt()
        clock = runtime['occupiedClock']
        need(not clock_check(runtime, allow_overrun=True) and
             clock.get('closedSHA256') == rt.object_sha({k:v for k,v in clock.items() if k != 'closedSHA256'}),
             '已封存回执的原时钟链或封存指纹不一致')
        registry = json.loads((root/REG).read_text(encoding='utf-8-sig'))
        result = receipt_for(registry, runtime)
        result.update(status='sealed-actual-snapshot-review-required', alreadyClosed=True, closeAllowed=False,
                      sealedSHA256=runtime['occupiedClock'].get('closedSHA256'))
        return result

    def advance(registry, runtime, *args, **kwargs):
        if runtime.get('day') == 1:
            clock = runtime.get('occupiedClock', {})
            need(clock.get('closed') is True, '第1天须先原可信封存')
            pending = receipt_for(registry, runtime)['pendingCandidates']
            need(not pending and not clock.get('closeEvidence', {}).get('pendingWork'),
                 '第1天仍有未完项，先报告剩余项并请用户确认，不自动进入第2天')
        return old_advance(registry, runtime, *args, **kwargs)

    def request(registry, runtime, req):
        errors = old_request(registry, runtime, req)
        clock = runtime.get('occupiedClock', {})
        if clock.get('closed'):
            errors.append('本日已封存；有未完须按第1天续可信开场，不可直接发课')
        if clock.get('continuationSession'):
            errors += clock_check(runtime, allow_overrun=True)
            if req.get('action', 'release') in ('release', 'resume'):
                try:
                    if rt.occupied_remaining_now(runtime) <= rt.EPS:
                        errors.append('第1天续当前上限已用尽，先报告未完；须用户当次明确继续及真实时间证据才放宽')
                    source = archive(runtime)['clock']['closeEvidence']['pendingWork']
                    refs = {row.get('reference') for row in source}
                    if req.get('stageId') not in refs:
                        errors.append('第1天续只接原封存未完阶段，不重开已完成内容或挤入第2天')
                except (ValueError, KeyError, TypeError) as exc:
                    errors.append(str(exc))
        return list(dict.fromkeys(errors))

    def continue_day(registry, runtime, observed_at_utc, review):
        clock = runtime.get('occupiedClock', {})
        need(runtime.get('day') == 1 and clock.get('closed') is True,
             '只可接续已封存且未完的第1天')
        need(not runtime.get('occupiedContinuationHistory', {}).get('1'),
             '本次第1天续时段已启用，不自动加续段；到300分钟仍未完请报告用户')
        need(not old_check(runtime, allow_overrun=True), '原占用链不一致')
        need(clock.get('closedSHA256') == rt.object_sha({k:v for k,v in clock.items() if k != 'closedSHA256'}),
             '原封存校验不一致')
        work = clock.get('closeEvidence', {}).get('pendingWork')
        need(isinstance(work, list) and work, '没有原未完清单，不开续课')
        need(review.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256') and
             review.get('previousClosedSHA256') == clock['closedSHA256'] and
             review.get('pendingWorkCarried') == work, '未完清单/配置/封存来源失配')
        need(review.get('sourceUserMessage') in ('开始今天的课', '开始第1天', '开始第1天续', '继续第1天') and
             review.get('liveMessageRef') and review.get('actualContinuationOpeningEvidence') and
             review.get('remainingScheduleReview'), '须当前用户实时续课口令、实际开场和后继排程核对')
        need(rt._utc(observed_at_utc) >= rt._utc(clock['lastObservedAtUTC']), '续课时刻早于原结束')
        need(not any(runtime.get(k) for k in ('recoveryActiveExecution', 'extensionActiveExecution',
                 'originalCheckActiveExecution', 'normalTimeDebt', 'paperTimeDebt', 'extensionTimeDebts')) and
             not any(not attempt.get('writeClosed') for attempt in runtime.get('activeAttempts', {}).values()),
             '先处理原活跃事务和未结时间债')
        need(not rt.pending_time_overruns(runtime), '先结清原真实时间债')
        new = copy.deepcopy(runtime)
        entry = dict(clock=copy.deepcopy(clock), daySpentNetMinutes=copy.deepcopy(runtime['daySpentNetMinutes']),
                     daySpentOccupiedMinutes=copy.deepcopy(runtime['daySpentOccupiedMinutes']),
                     continuationOpeningReview=copy.deepcopy(review), policy=copy.deepcopy(POLICY))
        entry['recordSHA256'] = rt.object_sha(entry)
        new.setdefault('occupiedContinuationHistory', {})['1'] = [entry]
        net = runtime['daySpentNetMinutes'].get('1', 0)
        occupied = runtime['daySpentOccupiedMinutes'].get('1', 0)
        # 原start只接受无旧时钟/净耗的开场；在纯临时视图调用后立即恢复累计净账。
        new.pop('occupiedClock')
        new['daySpentNetMinutes']['1'] = 0
        new = rt.start_occupied_day(registry, new, observed_at_utc, review['actualContinuationOpeningEvidence'])
        new['daySpentNetMinutes']['1'] = net
        new['daySpentOccupiedMinutes']['1'] = occupied
        new['occupiedClock'].update(continuationSession=1, continuationSourceClosedSHA256=clock['closedSHA256'],
            continuationNetBaseline=net, continuationOccupiedBaseline=occupied, continuationLabel='第1天续')
        new['pendingWorkFromPreviousDay'] = copy.deepcopy(work)
        new['courseDayContinuationPolicy'] = copy.deepcopy(POLICY)
        need(not clock_check(new), '新续课时钟一致性未通过')
        return new


    def finish_write(registry, runtime, learning_task_id, timing, checkpoint):
        # 先走完整原事务；中间状态尚未发布。只分类原函数不识别的当次授权总占用。
        new = old_finish_write(registry, runtime, learning_task_id, timing, checkpoint)
        clock = runtime.get('occupiedClock', {})
        if not clock.get('continuationSession'):
            return new
        if (any(runtime.get(key) for key in ('normalTimeDebt', 'paperTimeDebt', 'extensionTimeDebts')) or
                rt.pending_time_overruns(runtime)):
            return new
        task = api['resolve_learning_task_event'](registry, runtime, learning_task_id)
        sid = task['writeStageId']; attempt = runtime.get('activeAttempts', {}).get(sid, {})
        debts = new.get('normalTimeDebt', [])
        if len(debts) != 1:
            return new
        debt = debts[0]
        booked = rt.stage_index(registry)[sid][1]['minutes'] + rt.ordinary_stage_allowance(runtime, sid)
        spent = new.get('stageSpentNetMinutes', {}).get(sid)
        grants_total = grants(runtime)
        observation = next((row for row in clock.get('observations', [])
                            if row.get('observationId') == timing.get('observationId')), {})
        # 不修改真实时钟视图、不豁免真实阶段超耗、不借旧债/另一attempt的时间。
        if (not grants_total or not rt.minutes(spent) or spent > booked + rt.EPS or
                clock['occupiedMinutes'] <= 300 + rt.EPS or
                clock['occupiedMinutes'] > 300 + grants_total + rt.EPS or
                debt.get('day') != runtime['day'] or debt.get('writeStageId') != sid or
                debt.get('attemptId') != attempt.get('attemptId') or
                debt.get('observationId') != timing.get('observationId') or
                debt.get('bookedMinutes') != booked or
                debt.get('actualDaySpentMinutes') != clock['occupiedMinutes'] or
                not observation or observation.get('phase') != 'work' or
                observation.get('toUTC') != clock['lastObservedAtUTC'] or
                abs(observation.get('elapsedMinutes', -1) - timing.get('actualNetMinutes', -2)) > rt.EPS or
                not attempt.get('startedEvidence', {}).get('observedStart') or
                rt._utc(observation['fromUTC']) < message_time(attempt['startedEvidence']['observedStart'])):
            return new
        # 原债只由actual_day>300分支触发，当前当次继续已明确覆盖这段；阶段预算仍满足。
        if 'normalTimeDebt' in runtime:
            new['normalTimeDebt'] = copy.deepcopy(runtime['normalTimeDebt'])
        else:
            new.pop('normalTimeDebt', None)
        new['activeAttempts'][sid]['writeClosed'] = True
        new['activeAttempts'][sid]['writeCloseEvidence'] = copy.deepcopy(checkpoint)
        new['currentStageId'] = task['freezeStageId']
        identity = rt.object_sha(dict(attemptId=attempt['attemptId'], observationId=timing['observationId']))
        audit = dict(classification='current-explicit-continuation-overtime-not-stage-overrun',
            day=runtime['day'], continuationSession=clock['continuationSession'],
            continuationStartedAtUTC=clock['startedAtUTC'], previousClosedSHA256=clock['continuationSourceClosedSHA256'],
            attemptId=attempt['attemptId'], writeStageId=sid, observationId=timing['observationId'],
            originalNativeDayBoundDebt=copy.deepcopy(debt), actualStageSpentMinutes=spent,
            originalStageBookedMinutes=booked, actualOccupiedMinutes=clock['occupiedMinutes'],
            currentExplicitOccupiedLimit=300+grants_total,
            grantReferences=[dict(grantId=row['grantId'], grantSHA256=row['grantSHA256'])
                             for row in runtime.get('continuationOvertimeGrants', [])],
            timingSHA256=rt.object_sha(timing), beforeRuntimeSHA256=rt.object_sha(runtime),
            meaning='仅识别本时段当前授权覆盖的总占用分支；原实际占用/超额/阶段计时和钱包均未改')
        audit['auditSHA256'] = rt.object_sha(audit)
        new.setdefault('continuationAuthorizedWriteClosures', {})[identity] = audit
        need(not clock_check(new), '当次授权总占用分类后的真实时钟未核清')
        return new

    def commit(operation, expected_runtime_sha256, *args, **kwargs):
        if operation not in ('clock-continue-day', 'clock-grant-continuation-overtime'):
            return old_commit(operation, expected_runtime_sha256, *args, **kwargs)
        need(not args and set(kwargs) == {'clock_observation'}, '续课只接受专用开场观察参数')
        observation = kwargs['clock_observation']
        need(set(observation) == {'observed_at_utc', 'review'}, '续课观察参数不完整或越界')
        root = Path(api['B'])
        controls = [root / REG, root/'方案/课堂执行/R5当前升级准入.json', root/'当前版本.json', root/MODULE]
        hashes = {p:file_sha(p) for p in controls}
        registry = json.loads((root/REG).read_text(encoding='utf-8-sig'))
        def recheck():
            need(all(file_sha(p) == h for p,h in hashes.items()) and api['inspect_current']().get('allowed') is True,
                 '当前源/准入已改变或未准入')
            gate = json.loads((root/'方案/课堂执行/R5当前升级准入.json').read_text(encoding='utf-8-sig'))
            need(gate.get('approvedSourceHashes', {}).get(MODULE) == hashes[root/MODULE], '当前准入未覆盖续课接线')
        recheck()
        def transform(runtime):
            recheck()
            auth = runtime.get('authorization', {})
            need(runtime.get('formalStarted') is True and auth.get('explicitFormalStart') is True and
                 auth.get('grantedAfterUpgrade') is True and auth.get('sourceUserMessage'), '正式开课授权缺失')
            new = (continue_day(registry, runtime, **observation) if operation == 'clock-continue-day' else
                   grant_overtime(registry, runtime, **observation))
            recheck()
            return new
        result = rt.atomic_runtime_update(root/RUN, expected_runtime_sha256, transform)
        result['operation'] = operation
        return result

    rt.check_occupied_clock = clock_check
    rt.observe_occupied_time = observe
    rt.user_overtime_grant_minutes = grants
    rt.advance_occupied_day = advance
    api['check_request'] = request
    api['commit_trusted_recovery'] = commit
    api['read_r11_day_receipt'] = read_receipt
    api['finish_trusted_learning_write'] = finish_write
    api['continue_occupied_course_day'] = continue_day
    api['grant_occupied_continuation_overtime'] = grant_overtime
    api['read_course_day_continuation_receipt'] = receipt_for
    rt._course_day_continuation_installed = True
