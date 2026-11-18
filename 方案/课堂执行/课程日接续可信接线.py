"""第1天续／第1天重启：保课程日和旧封存，另记真实课堂时段；不改30日配置。

2026-11-18 起用户决定重启第1天（RESTART_POLICY）：续段可多次按时间顺序追加；
重启续段内可重讲第1天已完成的讲解阶段、复习重发已真实核答的核答（只读视图重新计价）；
每次发送经 clock-day1-restart-delivery 追加登记（复习重讲只追加记录，旧完成、已耗、冻结稿不改）。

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
RESTART_POLICY = dict(choice='重启第1天', sourceUserMessage='我打算重启第一天，从开场白开始重新教我',
                      selectedAt='2026-11-18 05:27 +08:00',
                      meaning='从第1天开场白起完整重教；已有原稿、核答、帮助、时间和封存全部保留；冻结原稿在对应位置补核答')
OPENING_MESSAGES = ('开始今天的课', '开始第1天', '开始第1天续', '继续第1天', '重启第1天')
# 已真实核答过的核答阶段可按复习重发；核答未真实完成的（待补核旧稿）不借“复习”提前发答案。
FEEDBACK_KINDS = ('learning-task-feedback-framework', 'guided-feedback', 'full-output-feedback',
                  'foundation-feedback', 'full-safe-task-feedback')
A1_TASK = 'R5-FIRST:A1'
SUPPLEMENTAL_TASKS = ('R5-TOOL:T08.base:powers', 'GUIDED:R5-FIRST:A2#ROUND', 'GUIDED:R5-FIRST:A3#ROUND',
                      'GUIDED:R5-FIRST:B1#ROUND')
REVIEW_KEY = 'day1RestartReviewDeliveries'
# 续段内首次讲完的讲解/核答阶段登记；与原手机手工接线同一阶段范围，但走本模块的续段时钟。
PROTECTED_KEYS = ('completedStages', 'startedStages', 'stageSpentNetMinutes', 'stageTimingEvidence', 'frozenDrafts',
                  'activeAttempts', 'historicalFeedbackBindings', 'supplementalFeedbackBindings', 'exposureRecords',
                  'formalResults', 'normalTimeDebt', 'occupiedContinuationHistory', 'continuationOvertimeGrants')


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
    old_restart = api['restart_trusted_learning_attempt']

    def archive(runtime):
        clock = runtime.get('occupiedClock', {})
        if not clock.get('continuationSession'):
            return None
        history = runtime.get('occupiedContinuationHistory', {}).get(str(runtime.get('day')), [])
        session = clock.get('continuationSession')
        need(runtime.get('day') == 1 and isinstance(session, int) and not isinstance(session, bool) and
             session >= 1 and len(history) == session, '续课身份或原封存档案不完整')
        for index, item in enumerate(history):
            closed = item.get('clock', {})
            need(closed.get('closed') is True and closed.get('closedSHA256') == rt.object_sha(
                {k: v for k, v in closed.items() if k != 'closedSHA256'}), '原封存时钟已改变')
            need(item.get('recordSHA256') == rt.object_sha({k:v for k,v in item.items() if k != 'recordSHA256'}),
                 '续课历史档案已改变')
            # 第1条是原第1天封存时钟；第k条（k≥2）是第k-1个续段封存后的时钟，按时间顺序串联。
            need((closed.get('continuationSession') or 0) == index, '续段历史顺序或身份不连续')
            if index:
                need(closed.get('continuationSourceClosedSHA256') == history[index - 1]['clock']['closedSHA256'] and
                     rt._utc(closed['startedAtUTC']) >= rt._utc(history[index - 1]['clock']['lastObservedAtUTC']),
                     '续段历史前后封存未串联')
        entry = history[-1]
        original = entry.get('clock', {})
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
        history = runtime.get('occupiedContinuationHistory', {}).get('1', [])
        for grant in runtime.get('continuationOvertimeGrants', []):
            need(isinstance(grant, dict) and grant.get('grantSHA256') == rt.object_sha(
                {k:v for k,v in grant.items() if k != 'grantSHA256'}), '当前续段继续授权指纹不一致')
            earlier = grant.get('continuationSession')
            if earlier != clock['continuationSession']:
                # 已封存的前一续段授权：只核它确属历史中对应续段，不计入本续段上限，也不能再引用同条消息。
                need(isinstance(earlier, int) and not isinstance(earlier, bool) and
                     1 <= earlier < clock['continuationSession'] and earlier < len(history) and
                     grant.get('day') == runtime['day'], '继续授权不属于当前或已封存续段')
                sealed = history[earlier]['clock']
                need(sealed.get('continuationSession') == earlier and
                     sealed.get('startedAtUTC') == grant.get('continuationStartedAtUTC') and
                     sealed.get('continuationSourceClosedSHA256') == grant.get('previousClosedSHA256') and
                     any(row.get('observationId') == grant.get('observationId') for row in sealed.get('observations', [])),
                     '前一续段继续授权与其封存时钟不符')
                ref, source = grant.get('liveMessageRef'), grant.get('sourceIdentitySHA256')
                need(ref and source and ref not in seen_refs and source not in seen_sources, '继续消息身份重复')
                seen_refs.add(ref); seen_sources.add(source)
                continue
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

    def restart_active(runtime):
        clock = runtime.get('occupiedClock', {})
        return bool(clock.get('continuationSession')) and clock.get('restartPolicy') == RESTART_POLICY

    def stage_of(registry, req):
        owner = next((a for a in registry.get('activities', []) if a.get('activityId') == req.get('activityId')), {})
        stage = next((s for s in owner.get('stages', []) if s.get('stageId') == req.get('stageId')), {})
        return owner, stage

    def teaching_material(material):
        return (material.get('contentType') == 'teaching' and
                material.get('releasePolicy') == 'plannedTeachingBeforeIndependent' and
                bool(material.get('teachingDeliverySourceRefs')) and
                not material.get('requiresFrozenDraft') and not material.get('requiresAllFrozenDrafts'))

    def feedback_reviewable(registry, runtime, sid):
        """核答阶段只有真实核答过才可复习重发：A1凭历史逐输出绑定；四份旧稿凭补核记录；其余凭已完成。"""
        if not (runtime.get('completedStages', {}).get(sid) or {}).get('complete'):
            return False
        task = next((t for t in registry.get('learningTasks', []) if t.get('checkStageId') == sid), None)
        if not task:
            return True
        if task['taskId'] in (A1_TASK, *SUPPLEMENTAL_TASKS):
            return api['check_d1_recorded_feedback_completion'](registry, runtime, task) == []
        return True

    def restart_review_stage(registry, runtime, req):
        """重启续段中可复习重发的第1天阶段：已讲过的讲解阶段，或已真实核答的核答阶段；返回阶段ID，否则None。"""
        if not restart_active(runtime) or req.get('action', 'release') not in ('release', 'resume'):
            return None
        sid = req.get('stageId')
        owner, stage = stage_of(registry, req)
        if owner.get('day') != 1:
            return None
        material = next((m for m in registry['materials'] if m['materialId'] == req.get('materialId') and
                         m['stageId'] == sid), {})
        if stage.get('kind') == 'teach-demonstrate' and teaching_material(material):
            if runtime.get('completedStages', {}).get(sid, {}).get('complete') is True:
                return sid
        if (stage.get('kind') in FEEDBACK_KINDS and material.get('contentType') == 'answer' and
                not material.get('conditionalRecoveryOnly') and feedback_reviewable(registry, runtime, sid)):
            return sid
        return None

    def record_delivery(registry, runtime, observed_at_utc, review):
        """第1天重启续段的讲解/核答发送登记（只追加）。

        已讲过的讲解或已真实核答的核答：追加一条丙型复习重讲记录，旧完成、已耗、冻结稿、证据身份一字不改。
        续段内首次讲完的讲解/核答阶段：按原手机接线的同一完成结构登记，但走续段时钟。
        两者都先按真实时刻记本续段占用观察，并用当前最外层准入核本次发送。
        """
        clock = runtime.get('occupiedClock', {})
        archive(runtime)
        need(restart_active(runtime) and not clock.get('closed') and not clock.get('paused'),
             '仅当前已开场、未封存、未暂停的第1天重启续段可登记讲解发送')
        req = review.get('request')
        need(isinstance(req, dict) and req.get('action', 'release') == 'release' and req.get('stageId'),
             '发送登记须带本次实际发送请求')
        sid = req['stageId']
        owner, stage = stage_of(registry, req)
        need(owner.get('day') == 1 and stage, '只登记第1天已审阶段')
        stage_materials = {m['materialId']: m for m in registry.get('materials', []) if m.get('stageId') == sid}
        sent = review.get('materialIds')
        need(isinstance(sent, list) and sent and all(isinstance(m, str) for m in sent) and
             len(set(sent)) == len(sent) and set(sent) <= stage_materials.keys() and
             req.get('materialId') in sent, '发送材料须为本阶段已审材料且含本次请求材料')
        need(review.get('deliveredMessageRef') and review.get('actualDeliveryEvidence'),
             '须本次实际发送消息出处和发送依据')
        is_review = restart_review_stage(registry, runtime, req) == sid
        # 发送身份只由阶段和实际发送消息决定，与登记时刻无关：同一条消息换个时刻也不能再入账。
        ref = review['deliveredMessageRef']
        identity = rt.object_sha(dict(stageId=sid, ref=ref))
        used = {(row.get('stageId'), row.get('deliveredMessageRef')) for row in runtime.get(REVIEW_KEY, [])}
        used |= {(stage_id, (row.get('actualEvidence') or {}).get('deliveredMessageRef'))
                 for stage_id, row in runtime.get('completedStages', {}).items()
                 if (row.get('actualEvidence') or {}).get('wiring') == 'day1-continuation-trusted-delivery-v1'}
        need((sid, ref) not in used, '同一发送不能重复登记')
        for mid in sent:
            material = stage_materials[mid]
            actual_request = dict(req, materialId=mid)
            errors = api['check_request'](registry, dict(runtime, upgradeFullyAdmitted=True), actual_request)
            need(not errors, '本次发送未通过当前准入：' + '；'.join(errors))
            if is_review:
                need(restart_review_stage(registry, runtime, actual_request) == sid, '发送材料不属于同一复习阶段')
                continue
            kind = stage.get('kind')
            need((kind == 'teach-demonstrate' and teaching_material(material)) or
                 (kind == 'preview' and material.get('contentType') == 'neutralTimerAdministration' and
                  material.get('audience') == 'student'), '续段首次发送登记只完成讲解或中性作答说明')
            need(sid not in runtime.get('completedStages', {}), '该阶段已有完成记录')
        observation_id = 'OBS:DAY1-RESTART-DELIVERY:' + identity
        new = observe(runtime, observed_at_utc, observation_id, 'work', copy.deepcopy(review))
        current = new['occupiedClock']
        base = dict(day=1, continuationSession=current['continuationSession'],
                    continuationStartedAtUTC=current['startedAtUTC'],
                    previousClosedSHA256=current['continuationSourceClosedSHA256'],
                    stageId=sid, activityId=req.get('activityId'), stageKind=stage.get('kind'),
                    materialIds=list(sent), deliveredMessageRef=review['deliveredMessageRef'],
                    observationId=observation_id, observedAtUTC=observed_at_utc,
                    evidence=copy.deepcopy(review['actualDeliveryEvidence']))
        if is_review:
            row = dict(base, deliveryId='DAY1-RESTART-REVIEW:' + identity, identity='丙型复习重讲',
                       priorCompletionSHA256=rt.object_sha(runtime.get('completedStages', {}).get(sid))
                       if sid in runtime.get('completedStages', {}) else None,
                       meaning='第1天重启复习重讲；不改完成、已耗、冻结稿、帮助和证据身份；时间计入本续段真实时钟')
            row['recordSHA256'] = rt.object_sha(row)
            need(not any(old.get('deliveryId') == row['deliveryId'] for old in runtime.get(REVIEW_KEY, [])),
                 '同一发送不能重复登记')
            new.setdefault(REVIEW_KEY, []).append(row)
            need(all(new.get(k) == runtime.get(k) for k in PROTECTED_KEYS), '复习重讲登记改动了旧学习事实')
        else:
            purpose = 'neutral-preview-delivered' if stage.get('kind') == 'preview' else 'teach-demonstrate-delivered'
            new.setdefault('completedStages', {})[sid] = dict(complete=True, formal=True, actualCompletionDay=1,
                actualEvidence=dict(base, purpose=purpose, wiring='day1-continuation-trusted-delivery-v1'))
            if sid not in new.setdefault('startedStages', []):
                new['startedStages'].append(sid)
            need(all(new.get(k) == runtime.get(k) for k in PROTECTED_KEYS
                     if k not in ('completedStages', 'startedStages')), '首次讲完登记改动了其他旧学习事实')
            need(all(new['completedStages'].get(k) == v for k, v in runtime.get('completedStages', {}).items()),
                 '首次讲完登记改动了旧完成记录')
        need(not clock_check(new, allow_overrun=True), '发送登记后续段时钟未核清')
        return new

    def restart_attempt(registry, runtime, task_id, review_id):
        if restart_active(runtime) and task_id in (A1_TASK, *SUPPLEMENTAL_TASKS):
            task = api['resolve_learning_task_event'](registry, runtime, task_id)
            if not runtime.get('frozenDraftHistory', {}).get(task['freezeMilestoneId']):
                need(api['check_d1_recorded_feedback_completion'](registry, runtime, task) == [],
                     '先完成冻结原稿的补核，再按当次学生要求有价重写')
            clock = runtime['occupiedClock']
            need(not clock.get('closed') and not clock.get('paused'), '须在真实打开的当前续段发起重写')
        return old_restart(registry, runtime, task_id, review_id)

    def paid_retry(registry, runtime, req):
        if not restart_active(runtime):
            return None
        task = next((t for t in registry['learningTasks'] if t['taskId'] in (A1_TASK, *SUPPLEMENTAL_TASKS) and
                     t['costOwner'] == req.get('activityId') and req.get('stageId') in
                     (t['writeStageId'], t['checkStageId'])), None)
        if not task:
            return None
        entry = runtime.get('pendingExplicitRetries', {}).get(task['writeStageId'], {})
        rid = entry.get('reviewId')
        allocation = runtime.get('ordinaryBudgetAllocations', {}).get(rid, {})
        review = allocation.get('review', {})
        drafts = runtime.get('frozenDraftHistory', {}).get(task['freezeMilestoneId'], [])
        if (drafts and review.get('kind') == 'explicit-new-learning-attempt' and review.get('day') == 1 and
                review.get('reviewId') == rid and review.get('learningTaskId') == task['taskId'] and
                review.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256') and
                allocation.get('reviewSHA256') == rt.object_sha(review) and
                entry.get('previousDraftSHA256') == review.get('priorFrozenSHA256') == rt.object_sha(drafts[-1])):
            return task
        return None

    def request(registry, runtime, req):
        review_sid = restart_review_stage(registry, runtime, req)
        retry = paid_retry(registry, runtime, req)
        retry_check = retry and req.get('stageId') == retry['checkStageId']
        historical_check_timing = retry_check and req['stageId'] not in runtime.get('stageSpentNetMinutes', {})
        if review_sid or historical_check_timing:
            # 只读视图：本次重讲按该讲解阶段原分钟重新计价；不读旧已耗、不改真实运行账。
            sid = req['stageId']
            view = copy.deepcopy(runtime)
            view['startedStages'] = [x for x in view.get('startedStages', []) if x != sid]
            view.get('stageSpentNetMinutes', {}).pop(sid, None)
            view.get('stageTimingEvidence', {}).pop(sid, None)
            errors = old_request(registry, view, req)
        else:
            errors = old_request(registry, runtime, req)
        clock = runtime.get('occupiedClock', {})
        if clock.get('closed'):
            errors.append('本日已封存；有未完须按第1天续可信开场，不可直接发课')
        if clock.get('continuationSession'):
            errors += clock_check(runtime, allow_overrun=True)
            if retry_check and req.get('action') in ('recordEvidence', 'recordAssessment'):
                if req.get('evidence', {}).get('identity') != 'assisted':
                    errors.append('重启后的有价重写只记本轮受助核答')
            if req.get('action', 'release') in ('release', 'resume'):
                if retry and req.get('stageId') == retry['writeStageId']:
                    attempt = runtime.get('activeAttempts', {}).get(retry['writeStageId'], {})
                    frozen = runtime.get('frozenDrafts', {}).get(retry['freezeMilestoneId'])
                    if attempt.get('writeClosed') or frozen:
                        errors.append('本次重写已结束，按当前稿进入冻结或核答。另一次重写须有新的授权及付费审单')
                try:
                    if rt.occupied_remaining_now(runtime) <= rt.EPS:
                        errors.append('第1天续当前上限已用尽，先报告未完；须用户当次明确继续及真实时间证据才放宽')
                    source = archive(runtime)['clock']['closeEvidence']['pendingWork']
                    refs = {row.get('reference') for row in source}
                    if req.get('stageId') not in refs and not review_sid and not retry:
                        errors.append('第1天续只接原封存未完阶段，不重开已完成内容或挤入第2天；'
                                      '第1天重启只额外允许重讲已讲过的讲解阶段、复习重发已真实核答的核答')
                except (ValueError, KeyError, TypeError) as exc:
                    errors.append(str(exc))
        return list(dict.fromkeys(errors))

    def continue_day(registry, runtime, observed_at_utc, review):
        clock = runtime.get('occupiedClock', {})
        need(runtime.get('day') == 1 and clock.get('closed') is True,
             '只可接续已封存且未完的第1天')
        history = runtime.get('occupiedContinuationHistory', {}).get('1', [])
        need((clock.get('continuationSession') or 0) == len(history),
             '上一续段未按原流程封存，或续段历史不连续；不自动加续段')
        # 第2个及以后的续段：上一续段时钟带累计基线，须用续段视图核；原第1天封存仍用原检查。
        chain_errors = (clock_check(runtime, allow_overrun=True) if clock.get('continuationSession')
                        else old_check(runtime, allow_overrun=True))
        need(not chain_errors, '原占用链不一致')
        need(clock.get('closedSHA256') == rt.object_sha({k:v for k,v in clock.items() if k != 'closedSHA256'}),
             '原封存校验不一致')
        work = clock.get('closeEvidence', {}).get('pendingWork')
        need(isinstance(work, list) and work, '没有原未完清单，不开续课')
        need(review.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256') and
             review.get('previousClosedSHA256') == clock['closedSHA256'] and
             review.get('pendingWorkCarried') == work, '未完清单/配置/封存来源失配')
        need(review.get('sourceUserMessage') in OPENING_MESSAGES and
             review.get('liveMessageRef') and review.get('actualContinuationOpeningEvidence') and
             review.get('remainingScheduleReview'), '须当前用户实时续课口令、实际开场和后继排程核对')
        # 每个续段须有自己的实时口令：消息出处、开场证据都不得沿用前段，消息时间须晚于上一段真实结束。
        opened_at = message_time(review.get('userMessageAtUTC'))
        need(rt._utc(clock['lastObservedAtUTC']) < opened_at <= rt._utc(observed_at_utc),
             '开课口令须为上一段结束之后、本次开场之前的当次消息')
        earlier = [item.get('continuationOpeningReview', {}) for item in history]
        used_refs = {row.get('liveMessageRef') for row in earlier}
        used_refs |= {row.get('liveMessageRef') for row in runtime.get('continuationOvertimeGrants', [])}
        used_evidence = {rt.object_sha(row.get('actualContinuationOpeningEvidence')) for row in earlier
                         if row.get('actualContinuationOpeningEvidence') is not None}
        need(review['liveMessageRef'] not in used_refs and
             rt.object_sha(review['actualContinuationOpeningEvidence']) not in used_evidence,
             '开课消息出处或开场证据沿用了前一续段')
        need(rt._utc(observed_at_utc) >= rt._utc(clock['lastObservedAtUTC']), '续课时刻早于原结束')
        need(not any(runtime.get(k) for k in ('recoveryActiveExecution', 'extensionActiveExecution',
                 'originalCheckActiveExecution', 'normalTimeDebt', 'paperTimeDebt', 'extensionTimeDebts')) and
             not any(not attempt.get('writeClosed') for attempt in runtime.get('activeAttempts', {}).values()),
             '先处理原活跃事务和未结时间债')
        need(not rt.pending_time_overruns(runtime), '先结清原真实时间债')
        new = copy.deepcopy(runtime)
        entry = dict(clock=copy.deepcopy(clock), daySpentNetMinutes=copy.deepcopy(runtime['daySpentNetMinutes']),
                     daySpentOccupiedMinutes=copy.deepcopy(runtime['daySpentOccupiedMinutes']),
                     continuationOpeningReview=copy.deepcopy(review), policy=copy.deepcopy(POLICY),
                     restartPolicy=copy.deepcopy(RESTART_POLICY))
        entry['recordSHA256'] = rt.object_sha(entry)
        new.setdefault('occupiedContinuationHistory', {})['1'] = copy.deepcopy(history) + [entry]
        net = runtime['daySpentNetMinutes'].get('1', 0)
        occupied = runtime['daySpentOccupiedMinutes'].get('1', 0)
        # 原start只接受无旧时钟/净耗的开场；在纯临时视图调用后立即恢复累计净账。
        new.pop('occupiedClock')
        new['daySpentNetMinutes']['1'] = 0
        new = rt.start_occupied_day(registry, new, observed_at_utc, review['actualContinuationOpeningEvidence'])
        new['daySpentNetMinutes']['1'] = net
        new['daySpentOccupiedMinutes']['1'] = occupied
        new['occupiedClock'].update(continuationSession=len(history) + 1,
            continuationSourceClosedSHA256=clock['closedSHA256'],
            continuationNetBaseline=net, continuationOccupiedBaseline=occupied, continuationLabel='第1天重启',
            restartPolicy=copy.deepcopy(RESTART_POLICY))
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
                             for row in runtime.get('continuationOvertimeGrants', [])
                             if row.get('continuationSession') == clock['continuationSession']],
            timingSHA256=rt.object_sha(timing), beforeRuntimeSHA256=rt.object_sha(runtime),
            meaning='仅识别本时段当前授权覆盖的总占用分支；原实际占用/超额/阶段计时和钱包均未改')
        audit['auditSHA256'] = rt.object_sha(audit)
        new.setdefault('continuationAuthorizedWriteClosures', {})[identity] = audit
        need(not clock_check(new), '当次授权总占用分类后的真实时钟未核清')
        return new

    def commit(operation, expected_runtime_sha256, *args, **kwargs):
        if operation not in ('clock-continue-day', 'clock-grant-continuation-overtime', 'clock-day1-restart-delivery'):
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
            if operation == 'clock-continue-day':
                new = continue_day(registry, runtime, **observation)
            elif operation == 'clock-grant-continuation-overtime':
                new = grant_overtime(registry, runtime, **observation)
            else:
                new = record_delivery(registry, runtime, **observation)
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
    api['restart_trusted_learning_attempt'] = restart_attempt
    api['continue_occupied_course_day'] = continue_day
    api['grant_occupied_continuation_overtime'] = grant_overtime
    api['read_course_day_continuation_receipt'] = receipt_for
    api['record_day1_restart_delivery'] = record_delivery
    rt._course_day_continuation_installed = True
