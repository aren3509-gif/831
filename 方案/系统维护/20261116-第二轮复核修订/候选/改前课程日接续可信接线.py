"""第1天续：保课程日和旧封存，另记一次真实课堂时段；不改30日配置。

本模块只由原日结接线安装，正式写入继续共用原运行锁、CAS和准入。
旧作答、核答、公共池支付及预约均不重置。唯一新增事务不发送材料。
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

    def grants(runtime, day=None):
        # 第1天原课335.5分的历史续时，不能成为续课的新上限。
        if runtime.get('occupiedClock', {}).get('continuationSession'):
            return 0
        return old_grants(runtime, day)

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
                        errors.append('第1天续本时段300分钟已用尽，停止后继并报告未完')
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

    def commit(operation, expected_runtime_sha256, *args, **kwargs):
        if operation != 'clock-continue-day':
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
            new = continue_day(registry, runtime, **observation)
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
    api['continue_occupied_course_day'] = continue_day
    api['read_course_day_continuation_receipt'] = receipt_for
    rt._course_day_continuation_installed = True
