"""补救槽运行候选。纯函数不写事实；文件写入仅供可信教师运行端调用。

请求只能引用已登记的 continuationId/chunkId。内容审查、计时事实仍由教师
依据真实消息记录；SHA 是内容/并发绑定，不是身份认证或教学正确性证明。
"""
from pathlib import Path
import copy
import hashlib
import json
import math
import os
import tempfile

EPS = 1e-7


def minutes(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0


def day_number(x):
    return isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 30


def object_sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf8')).hexdigest()


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stage_index(registry):
    return {s['stageId']: (a, s) for a in registry.get('activities', []) for s in a.get('stages', [])}


def derive_day_budget(registry, config, config_sha):
    """调用者先通过 check_plan；固定活动不增不减，450严格按配置逐日派生。"""
    if len(config.get('days', [])) != 30 or {d['day'] for d in config['days']} != set(range(1, 31)):
        raise ValueError('必须是完整30日配置')
    repair = [d.get('repairReserveMinutes') for d in config['days']]
    if not all(minutes(n) and n > 0 for n in repair) or abs(sum(repair) - 450) > EPS:
        raise ValueError('配置明确字段repairReserveMinutes须逐日为正、30日总额450')
    slots, ledger = [], []
    for index, d in enumerate(config['days']):
        values = {k: d[k] for k in ('fixedMinutes', 'openingMinutes', 'repairReserveMinutes', 'otherFlexMinutes', 'capacityMinutes')}
        if not all(minutes(v) for v in values.values()) or values['capacityMinutes'] != 300:
            raise ValueError('日预算不是有限的300分钟')
        if abs(sum(v for k, v in values.items() if k != 'capacityMinutes') - 300) > EPS:
            raise ValueError('日预算不守恒')
        if values['openingMinutes'] != 5:
            raise ValueError('本候选保每天开收5，不自行改预算')
        sid = f'R5:DAY:{d["day"]:02d}:REPAIR'
        start = d['openingMinutes'] + d['fixedMinutes']
        slots.append({'budgetSlotId': sid, 'day': d['day'], 'minutes': d['repairReserveMinutes'],
                      'budgetClass': 'repairReserveMinutes', 'sourceConfigSHA256': config_sha,
                      'budgetSource': {'file': '方案/30天任务配置.json',
                                       'jsonPointer': f'/days/{index}/repairReserveMinutes'},
                      'defaultPlacement': 'after-fixed-before-other-flex',
                      'defaultNetMinuteRange': [start, start + d['repairReserveMinutes']]})
        ledger.append({'day': d['day'], **values, 'sourceConfigSHA256': config_sha})
    registry['dayBudgetSlots'] = slots
    registry['dayBudgetLedger'] = ledger
    return registry


def check_day_budget(registry, config=None, config_sha=None):
    errors = []
    sha = registry.get('sourceConfigSHA256')
    rows = registry.get('dayBudgetLedger', [])
    slots = registry.get('dayBudgetSlots', [])
    if not registry.get('scheduleBound') or not isinstance(sha, str) or len(sha) != 64:
        errors.append('补救槽未绑定当前配置指纹')
    if len(rows) != 30 or {d.get('day') for d in rows} != set(range(1, 31)):
        errors.append('补救日账必须完整30日')
    if len(slots) != 30 or len({s.get('budgetSlotId') for s in slots}) != 30:
        errors.append('每日补救必须是30个唯一槽')
    repair = [s.get('minutes') for s in slots]
    if not all(minutes(n) and n > 0 for n in repair) or abs(sum(repair) - 450) > EPS:
        errors.append('逐日补救额度必须为正、全程只合计450分钟')
    by_day = {s.get('day'): s for s in slots}
    stages = stage_index(registry)
    for d in rows:
        num = d.get('day'); s = by_day.get(num, {})
        vals = [d.get(k) for k in ('fixedMinutes', 'openingMinutes', 'repairReserveMinutes', 'otherFlexMinutes', 'capacityMinutes')]
        if not day_number(num) or not all(minutes(v) for v in vals):
            errors.append('补救日账含非法日号或分钟'); continue
        if vals[4] != 300 or abs(sum(vals[:4]) - 300) > EPS or vals[1] != 5 or vals[2] <= 0:
            errors.append(f'第{num}日未守300/开收5/配置真实正补救额')
        fixed = sum(a['minutes'] for a in registry.get('activities', []) if a.get('day') == num)
        if abs(fixed - vals[0]) > EPS:
            errors.append(f'第{num}日固定活动重复计入或与日账不同')
        if (s.get('budgetSlotId') != f'R5:DAY:{num:02d}:REPAIR' or s.get('budgetSlotId') in stages or
                s.get('budgetClass') != 'repairReserveMinutes' or s.get('minutes') != vals[2] or
                s.get('sourceConfigSHA256') != sha or d.get('sourceConfigSHA256') != sha or
                s.get('defaultPlacement') != 'after-fixed-before-other-flex' or
                s.get('defaultNetMinuteRange') != [vals[0] + vals[1], vals[0] + vals[1] + vals[2]]):
            errors.append(f'第{num}日独立补救槽身份/来源/默认位置不实')
    if config is not None:
        try:
            expected = derive_day_budget({}, config, config_sha or sha)
            if slots != expected['dayBudgetSlots'] or rows != expected['dayBudgetLedger']:
                errors.append('补救槽不是从当前实际配置逐日派生')
        except (KeyError, TypeError, ValueError) as exc:
            errors.append('配置不能派生补救槽：' + str(exc))
    if config_sha is not None and sha != config_sha:
        errors.append('登记sourceConfigSHA256与当前真实配置字节不相同')
    return errors


def canonical_schedule(registry):
    """包含已付固定阶段、开收、独立补救、普通机动；每分钟只有一个来源。"""
    days = {}
    for d in registry['dayBudgetLedger']:
        num = d['day']; events = [{'eventId': f'OPEN:{num}', 'kind': 'opening', 'minutes': d['openingMinutes']}]
        for a in sorted((a for a in registry['activities'] if a['day'] == num), key=lambda a: a['order']):
            events += [{'eventId': s['stageId'], 'kind': 'fixed', 'minutes': s['minutes']} for s in a['stages']]
        events += [{'eventId': f'R5:DAY:{num:02d}:REPAIR', 'kind': 'repair-budget', 'minutes': d['repairReserveMinutes']},
                   {'eventId': f'FLEX:{num}', 'kind': 'other-flex', 'minutes': d['otherFlexMinutes']}]
        days[str(num)] = events
    return days


def locations(schedule):
    return {e['eventId']: (int(day), index) for day, events in schedule.items() for index, e in enumerate(events)}


def slot_index(registry, origin_id):
    out = {s['budgetSlotId']: s for s in registry.get('dayBudgetSlots', [])}
    for sid, (a, s) in stage_index(registry).items():
        # 普通reserve、原整题或request自报budgetClass都没有资格。必须在已审登记实改用途。
        if (s.get('kind') == 'continuation' and s.get('continuationOfStageId') == origin_id and
                s.get('repurposeReviewEvidence') and s.get('replacedTaskDisposition') and
                not s.get('scopeIds') and not s.get('learningTaskIds') and
                not any(m.get('stageId') == sid for m in registry.get('materials', []))):
            out[sid] = {'budgetSlotId': sid, 'day': a['day'], 'minutes': s['minutes'],
                        'budgetClass': 'reviewed-repurposed-fixed',
                        'sourceConfigSHA256': registry['sourceConfigSHA256']}
    return out


def consumers_of(registry, origin_id):
    result = set()
    for sid, (_, stage) in stage_index(registry).items():
        for req in stage.get('prerequisites', []):
            prior = req.get('stageId', req.get('id')) if isinstance(req, dict) else req
            if prior == origin_id:
                result.add(sid)
    return result


def consumer_gap(registry, origin_id, consumer_id):
    gaps = []
    for req in stage_index(registry).get(consumer_id, ({}, {}))[1].get('prerequisites', []):
        if not isinstance(req, dict):
            continue
        if req.get('stageId', req.get('id')) != origin_id:
            continue
        values = [req[k] for k in ('minGapDays', 'minimumGapDays', 'gapDays') if k in req]
        if not all(minutes(v) for v in values) or len(set(values)) > 1:
            raise ValueError('后继最低间隔口径非法或冲突：' + consumer_id)
        gaps.append(values[0] if values else 0)
    return max(gaps, default=0)


def current_event(runtime):
    cursor = runtime.get('recoveryCursor', {})
    if cursor.get('day') == runtime.get('day') and cursor.get('originStageId') == runtime.get('currentStageId'):
        return cursor.get('eventId')
    return runtime.get('currentStageId', runtime.get('checkpoint', {}).get('stageId'))


def check_clock(runtime):
    day = runtime.get('day'); spent = runtime.get('daySpentNetMinutes', {}).get(str(day))
    remaining = runtime.get('remainingNetMinutes')
    if not day_number(day) or not minutes(spent) or not minutes(remaining):
        return ['补救须真实当前日、当日累计净用时与剩余分钟，不按计划/未知填0']
    if spent > 300 + EPS or abs(spent + remaining - 300) > EPS:
        return ['当日累计净用时与剩余不守300分钟']
    if spent and not runtime.get('dayTimingEvidence', {}).get(str(day)):
        return ['当日已耗缺真实计时依据']
    return []


def chunk_done(record, chunk):
    used = record.get('chunkSpentNetMinutes', {}).get(chunk['chunkId'], 0)
    released = record.get('chunkReleasedNetMinutes', {}).get(chunk['chunkId'], 0)
    proof = record.get('chunkCompletionEvidence', {}).get(chunk['chunkId'], {})
    return (minutes(used) and minutes(released) and abs(used + released - chunk['minutes']) <= EPS and
            proof.get('boundaryReached') is True and proof.get('chunkId') == chunk['chunkId'] and
            bool(proof.get('actualBoundaryEvidence')) and bool(proof.get('reviewerEvidence')))


def released_from_fragment(record, fragment):
    return sum(record.get('chunkReleasedNetMinutes', {}).get(c['chunkId'], 0) for c in fragment['chunks'])


def check_runtime_schedule(registry, runtime):
    errors = check_day_budget(registry) + validate_actual_time_overrun_facts(runtime)
    if errors:
        return errors
    canonical, ordinary_errors = apply_ordinary_budget_allocations(registry,runtime,canonical_schedule(registry))
    errors += ordinary_errors
    schedule = runtime.get('recoverySchedule', canonical)
    if set(schedule) != set(canonical):
        return ['运行排程日号不等于真实30日']
    definitions = {}
    for cid, record in runtime.get('continuations', {}).items():
        proposal = record.get('proposal', {})
        if (record.get('proposalSHA256') != object_sha(proposal) or not record.get('registrationEvidence') or
                proposal.get('continuationId') != cid or proposal.get('sourceConfigSHA256') != registry['sourceConfigSHA256']):
            errors.append('运行续接登记内容/配置/可信登记凭证不一致：' + cid)
        expected_fragments = [{'eventId': cid + ':SLOT:' + str(i),
                               'budgetSlotId': s.get('budgetSlotId'), 'day': s.get('day'),
                               'minutes': s.get('minutes'), 'beforeEventId': s.get('beforeEventId'),
                               'chunks': s.get('chunks'), 'originStageId': proposal.get('originStageId'),
                               'continuationId': cid} for i, s in enumerate(proposal.get('slots', []), 1)]
        if record.get('fragments') != expected_fragments:
            errors.append('实际插入片段与可信审定原方案不一致')
        for frag in record.get('fragments', []):
            if frag['eventId'] in definitions:
                errors.append('补救片段重复')
            definitions[frag['eventId']] = (frag, record)
    seen, allocated = set(), {}
    canonical_map = {e['eventId']: (day, e) for day, events in canonical.items() for e in events}
    for day, events in schedule.items():
        if not all(minutes(e.get('minutes')) for e in events):
            errors.append('运行排程分钟非法'); continue
        if abs(sum(e['minutes'] for e in events) - 300) > EPS:
            errors.append(f'第{day}日运行排程不守300分钟')
        fixed = [e['eventId'] for e in events if e['eventId'] in canonical_map]
        if fixed != [e['eventId'] for e in canonical[day]]:
            errors.append('固定任务被偷偷删除/挪日/换序；须先批准真实新日表')
        for e in events:
            eid = e.get('eventId')
            if eid in seen:
                errors.append('运行排程事件重复：' + str(eid))
            seen.add(eid)
            if eid in canonical_map:
                if e.get('kind') != canonical_map[eid][1]['kind']:
                    errors.append('不能把普通固定活动伪装为补救预算')
                continue
            item = definitions.get(eid)
            fragment, record = item if item else ({}, {})
            effective = fragment.get('minutes', 0) - released_from_fragment(record, fragment) if item else 0
            if not item or e != {'eventId': eid, 'kind': 'recovery-fragment', 'minutes': effective} or str(fragment['day']) != day:
                errors.append('运行排程有未登记/改费/挪日的补救片段'); continue
            allocated[fragment['budgetSlotId']] = allocated.get(fragment['budgetSlotId'], 0) + effective
    if set(definitions) - seen:
        errors.append('补救只登记了字段，未实际插入运行排程')
    for eid, (day, e) in canonical_map.items():
        now = next((x for x in schedule[day] if x['eventId'] == eid), {})
        if not minutes(now.get('minutes')) or abs(now.get('minutes', -1) + allocated.get(eid, 0) - e['minutes']) > EPS:
            errors.append('来源槽与所有插入片段未守恒，存在重复计费：' + eid)
    loc = locations(schedule)
    for cid, rec in runtime.get('continuations', {}).items():
        p = rec['proposal']; indexed = slot_index(registry, p['originStageId'], runtime, cid)
        planned, spent_per_slot, released_per_slot = {}, {}, {}
        all_chunks = {}
        for f in rec.get('fragments', []):
            base = indexed.get(f['budgetSlotId'])
            if not base or base['day'] != f['day']:
                errors.append('续接使用了未获用途批准的槽')
            target = f.get('beforeEventId')
            if f['eventId'] not in loc or target not in loc or not (loc[f['eventId']][0] == loc[target][0] and loc[f['eventId']][1] < loc[target][1]):
                errors.append('补救没有实际移到经审插入点之前')
            planned[f['budgetSlotId']] = planned.get(f['budgetSlotId'], 0) + f['minutes']
            if abs(sum(c['minutes'] for c in f['chunks']) - f['minutes']) > EPS:
                errors.append('片段未按每个具体动作足额分配')
            for chunk in f['chunks']:
                if chunk['chunkId'] in all_chunks:
                    errors.append('续接动作片段ID重复')
                all_chunks[chunk['chunkId']] = chunk
                used = rec.get('chunkSpentNetMinutes', {}).get(chunk['chunkId'], 0)
                released = rec.get('chunkReleasedNetMinutes', {}).get(chunk['chunkId'], 0)
                if not minutes(used) or not minutes(released) or used + released > chunk['minutes'] + EPS:
                    errors.append('动作片段已耗非法'); continue
                if used and not rec.get('chunkTimingEvidence', {}).get(chunk['chunkId']):
                    errors.append('动作片段已耗没有实际计时')
                spent_per_slot[f['budgetSlotId']] = spent_per_slot.get(f['budgetSlotId'], 0) + used
                released_per_slot[f['budgetSlotId']] = released_per_slot.get(f['budgetSlotId'], 0) + released
                if released and not chunk_done(rec, chunk):
                    errors.append('退回预约没有动作实际完成依据，不能把预计节时当真实余量')
                if rec.get('chunkCompletionEvidence', {}).get(chunk['chunkId']) and not chunk_done(rec, chunk):
                    errors.append('片段完成、实耗和退回余量不一致')
        for source, allotted in planned.items():
            expected = allotted - spent_per_slot.get(source, 0) - released_per_slot.get(source, 0)
            actual = runtime.get('continuationSlotReservations', {}).get(source, {}).get(cid)
            if not minutes(actual) or abs(actual - expected) > EPS:
                errors.append('可信运行预约账与片段剩余不一致，request不能自报占用')
        consumer_ids = set(p.get('blockedConsumersReviewed', []))
        if not recovery_consumers(registry, runtime, p['originStageId']) <= consumer_ids:
            errors.append('续接遗漏当前登记的直接后继')
        if rec.get('fragments'):
            final_loc = max((loc.get(f['eventId'], (99, 99)) for f in rec['fragments']))
            if any(sid not in loc or loc[sid] <= final_loc for sid in consumer_ids):
                errors.append('直接后继仍在补救完成之前，必须实排；阻断标签不能冒日程闭合')
            completion_day = rec.get('completionEvidence', {}).get('actualCompletionDay', final_loc[0])
            for sid in consumer_ids:
                try:
                    gap = consumer_gap(registry, p['originStageId'], sid)
                except ValueError as exc:
                    errors.append(str(exc)); continue
                if sid in loc and (not day_number(completion_day) or loc[sid][0] - completion_day < gap):
                    errors.append('补救后的直接后继最低日间隔不足，须先真实重排：' + sid)
        if rec.get('status') == 'closed' and (not rec.get('completionEvidence') or any(not chunk_done(rec, c) for c in all_chunks.values())):
            errors.append('尚未付完真实动作或未核恢复输出，不能解除后继')
    # 总账必须覆盖所有真实已花及尚预约；无法解释的已花不按0处理。
    for source, reservations in runtime.get('continuationSlotReservations', {}).items():
        indexed = {s['budgetSlotId']: s for s in registry.get('dayBudgetSlots', [])}
        for rec in runtime.get('continuations', {}).values():
            indexed.update(slot_index(registry, rec['proposal']['originStageId'], runtime, rec['proposal']['continuationId']))
        budget = indexed.get(source)
        used = runtime.get('budgetSlotSpentNetMinutes', {}).get(source, 0)
        base_spent = runtime.get('stageSpentNetMinutes', {}).get(source, 0) if budget and budget.get('budgetClass') in ('reviewed-repurposed-fixed','included-host-feedback') else 0
        if not budget or not minutes(used) or not all(minutes(v) for v in reservations.values()):
            errors.append('真实补救总账非法'); continue
        if any(cid not in runtime.get('continuations', {}) for cid in reservations):
            errors.append('预约只有分钟标签，没有对应可信续接登记')
        if used and not runtime.get('budgetSlotTimingEvidence', {}).get(source):
            errors.append('补救槽已花没有计时依据')
        if not minutes(base_spent) or (base_spent and not runtime.get('stageTimingEvidence', {}).get(source)):
            errors.append('改用途固定槽的原已耗仍须保留计费'); continue
        if base_spent + used + sum(reservations.values()) + ordinary_slot_committed(runtime,source) > budget['minutes'] + EPS:
            errors.append('补救槽已花及已预约超过唯一真实容量')
        known_used = sum(sum(rec.get('chunkSpentNetMinutes', {}).get(c['chunkId'], 0) for f in rec.get('fragments', []) if f['budgetSlotId'] == source for c in f['chunks']) for rec in runtime.get('continuations', {}).values())
        if used + EPS < known_used:
            errors.append('总账漏掉已经发生的补救扣时')
    for origin, failure in runtime.get('recoveryFailures', {}).items():
        if failure.get('resolved') is not True:
            continue
        cid = failure.get('resolutionContinuationId')
        rec = runtime.get('continuations', {}).get(cid, {})
        ready = (runtime.get('postAssessmentRecoveryReadiness', {}).get(cid, runtime.get('recoveredStageReadiness', {}).get(origin, {}))
                 if rec.get('proposal', {}).get('postAssessmentRecoveryTaskId') else runtime.get('recoveredStageReadiness', {}).get(origin, {}))
        actual = rec.get('completionEvidence', {})
        if (rec.get('status') != 'closed' or rec.get('proposal', {}).get('originStageId') != origin or
                ready.get('continuationId') != cid or ready.get('actualEvidence') != actual or
                ready.get('actualCompletionDay') != actual.get('actualCompletionDay') or
                not day_number(ready.get('actualCompletionDay')) or ready.get('complete') is not (ready.get('completionScope') != 'round-only') or ready.get('formal') is not True):
            errors.append('补后就绪日/后继解锁与实际恢复核答不一致，不能沿旧完成日放行')
        if ready.get('completionScope') in ('round-only','whole-task'):
            binding={k:ready.get(k) for k in ('attemptId','deliveryRoundCheckIds','completionScope')}
            if not binding['attemptId'] or not binding['deliveryRoundCheckIds'] or rec.get('roundReadinessBinding')!=binding:
                errors.append('分轮补后就绪未绑定可信核答与真实尝试')
    return list(dict.fromkeys(errors))


def _same_task(registry, origin_id, material):
    index = stage_index(registry)
    if origin_id not in index or material.get('stageId') not in index:
        return False
    oa, origin = index[origin_id]; ma, stage = index[material['stageId']]
    if material.get('activityId') != ma['activityId']:
        return False
    return (origin_id == stage['stageId'] or bool(set(origin.get('scopeIds', [])) & set(stage.get('scopeIds', []))) or
            bool(set(origin.get('learningTaskIds', [])) & set(stage.get('learningTaskIds', []))) or
            material['materialId'] in origin.get('reviewedRecoveryMaterialIds', []))


def register_reviewed(registry, runtime, continuation_id):
    if pending_time_overruns(runtime):
        raise ValueError('已有未结清真实超耗，不能用另一预约遮住原欠账')
    """可信端调用，输入仅ID；计划/审查/失败依据从持久runtime取。失败不作部分写。"""
    errors = check_runtime_schedule(registry, runtime) + check_clock(runtime)
    if runtime.get('recoveryActiveExecution'):
        errors.append('正在执行的有价片段须先保存真实断点与计时')
    review = runtime.get('continuationReviews', {}).get(continuation_id, {})
    p = copy.deepcopy(review.get('proposal', {}))
    if (not p or review.get('proposalSHA256') != object_sha(p) or not review.get('reviewerEvidence') or
            review.get('runtimeRecoveryRevision') != runtime.get('recoveryRevision', 0)):
        errors.append('续接审单未从可信运行记录取得或已过期')
    if continuation_id in runtime.get('continuations', {}):
        errors.append('续接ID已登记，不可重付/覆盖旧断点')
    origin = p.get('originStageId'); index = stage_index(registry); current = runtime.get('currentStageId')
    if (p.get('continuationId') != continuation_id or p.get('sourceConfigSHA256') != registry.get('sourceConfigSHA256') or
            origin not in index or origin != current or runtime.get('checkpoint', {}).get('stageId') != origin):
        errors.append('续接未绑定当前真实断点、来源及唯一ID')
    failure = runtime.get('recoveryFailures', {}).get(origin, {})
    if not failure.get('actualFailureEvidence') or failure.get('resolved') is True:
        errors.append('缺当前真实未解决断点；不能凭request制造失败')
    if p.get('failureId') != failure.get('failureId'):
        errors.append('续接未绑定这一实际失败版本')
    actions = p.get('unfinishedActions', [])
    expected = {a.get('actionId'): a for a in actions}
    if not actions or len(expected) != len(actions) or None in expected:
        errors.append('未完动作缺失或ID重复')
    mats = {m['materialId']: m for m in registry.get('materials', [])}
    for act in actions:
        if not minutes(act.get('remainingMinutes')) or act['remainingMinutes'] <= 0 or not act.get('concreteWork'):
            errors.append('每个未完动作须具体内容与正分钟')
        material = mats.get(act.get('materialId'), {})
        if not material or not material.get('reviewEvidence') or not _same_task(registry, origin, material):
            errors.append('补救动作没有同任务准确已审材料；不能借补救发未审稿')
    required_consumers = recovery_consumers(registry, runtime, origin)
    consumers = p.get('blockedConsumersReviewed')
    if not isinstance(consumers, list) or not required_consumers <= set(consumers or []):
        errors.append('未列齐真实直接后继')
    if not p.get('consumerReviewEvidence') or (not consumers and not p.get('noBlockedConsumersReason')):
        errors.append('后继判读须具体依据；无后继也须实核理由')
    if consumers and (len(consumers) != len(set(consumers)) or not set(consumers) <= set(index)):
        errors.append('后继身份重复或未知')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime); schedule = copy.deepcopy(runtime.get('recoverySchedule', apply_ordinary_budget_allocations(registry,runtime,canonical_schedule(registry))[0]))
    slots = slot_index(registry, origin, runtime, continuation_id); supplied = {k: 0 for k in expected}; chunk_ids = set(); fragments = []
    prev_loc = None; prev_action_index = -1; today = 0; allocated = {}
    for count, selected in enumerate(p.get('slots', []), 1):
        sid = selected.get('budgetSlotId'); source = slots.get(sid)
        if not source:
            errors.append('所选补救槽未登记或原固定任务未实际改用途'); continue
        day = source['day']; amount = selected.get('minutes'); before = selected.get('beforeEventId')
        if not minutes(amount) or amount <= 0 or selected.get('day') != day or day < runtime['day']:
            errors.append('补救槽分钟/日号不实或已经过去'); continue
        if sid in runtime.get('completedStages', {}):
            errors.append('已完成槽不能再次花用')
        recovery_spent = runtime.get('budgetSlotSpentNetMinutes', {}).get(sid, 0)
        original_spent = runtime.get('stageSpentNetMinutes', {}).get(sid, 0) if source['budgetClass'] in ('reviewed-repurposed-fixed','included-host-feedback') else 0
        spent = recovery_spent + original_spent if minutes(recovery_spent) and minutes(original_spent) else None
        if sid in runtime.get('startedStages', []) and (sid not in runtime.get('stageSpentNetMinutes', {}) or not runtime.get('stageTimingEvidence', {}).get(sid)):
            errors.append('已开始原固定槽缺真实已耗/计时')
        if not minutes(spent) or (spent and not (runtime.get('budgetSlotTimingEvidence', {}).get(sid) or runtime.get('stageTimingEvidence', {}).get(sid))):
            errors.append('槽的既有已耗未知或缺计时'); continue
        reservations = runtime.get('continuationSlotReservations', {}).get(sid, {})
        if not all(minutes(v) for v in reservations.values()):
            errors.append('既有预约非法'); continue
        allocated[sid] = allocated.get(sid, 0) + amount
        if allocated[sid] + spent + sum(reservations.values()) + ordinary_slot_committed(runtime,sid) > source['minutes'] + EPS:
            errors.append('过去已花/已预约/本次累计超过唯一补救容量')
        events = schedule[str(day)]; loc = locations(schedule); now = loc.get(current_event(runtime))
        if before not in loc or loc[before][0] != day or before == f'OPEN:{day}':
            errors.append('没有具体可执行的日内插入点'); continue
        if loc[before] > loc[sid] and not transferred_host_slot(runtime, continuation_id, origin, sid):
            errors.append('补救须从未到的源槽提前插入，不能移到已走过源槽之后')
        if day == runtime['day'] and now and loc[before] <= now:
            errors.append('当日插入点已经走过，不能回拨')
        if day == runtime['day'] and now and loc[sid] < now and not transferred_host_slot(runtime, continuation_id, origin, sid):
            errors.append('当日来源槽已走过，不能把过去余量重新挪到后面')
        if day == runtime['day']:
            today += amount
        chunks = selected.get('chunks', [])
        action_minutes = {}
        for c in chunks:
            key = c.get('actionId'); cid = c.get('chunkId'); value = c.get('minutes')
            if (key not in expected or not cid or cid in chunk_ids or not minutes(value) or value <= 0 or
                    not c.get('completionBoundary')):
                errors.append('每个有价片段须唯一ID、动作、正分钟和具体可保存边界'); continue
            action_idx = list(expected).index(key)
            if action_idx < prev_action_index:
                errors.append('未完解释/写作/核答/返回次序倒退')
            prev_action_index = action_idx; chunk_ids.add(cid)
            supplied[key] += value; action_minutes[key] = action_minutes.get(key, 0) + value
        if not chunks or abs(sum(action_minutes.values()) - amount) > EPS or selected.get('actionMinutes') != action_minutes:
            errors.append('片段全部费用未逐动作对齐')
        eid = continuation_id + ':SLOT:' + str(count)
        source_event = next(e for e in events if e['eventId'] == sid)
        if source_event['minutes'] + EPS < amount:
            errors.append('实际运行排程来源槽已被占，不能重复插入'); continue
        source_event['minutes'] -= amount
        insertion = next(i for i, e in enumerate(events) if e['eventId'] == before)
        events.insert(insertion, {'eventId': eid, 'kind': 'recovery-fragment', 'minutes': amount})
        position = (day, insertion)
        if prev_loc is not None and position <= prev_loc:
            errors.append('跨日/同日片段实际次序倒退')
        prev_loc = position
        fragments.append({'eventId': eid, 'budgetSlotId': sid, 'day': day, 'minutes': amount,
                          'beforeEventId': before, 'chunks': chunks, 'originStageId': origin,
                          'continuationId': continuation_id})
    for key, action in expected.items():
        if abs(supplied[key] - action['remainingMinutes']) > EPS:
            errors.append('未完动作无足额且唯一的真实槽：' + key)
    if today > runtime['remainingNetMinutes'] + EPS:
        errors.append('当日预约超过真实剩余分钟')
    if errors:
        raise ValueError('\n'.join(errors))
    new.setdefault('continuations', {})[continuation_id] = {
        'proposal': p, 'proposalSHA256': object_sha(p), 'registrationEvidence': review['reviewerEvidence'],
        'fragments': fragments, 'status': 'open', 'chunkSpentNetMinutes': {}, 'chunkTimingEvidence': {},
        'chunkReleasedNetMinutes': {}, 'chunkCompletionEvidence': {}}
    for sid, amount in allocated.items():
        new.setdefault('continuationSlotReservations', {}).setdefault(sid, {})[continuation_id] = amount
    new['recoverySchedule'] = schedule
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    errors = check_runtime_schedule(registry, new)
    if errors:
        raise ValueError('\n'.join(errors))
    return new


def check_registered(registry, runtime, reference):
    """只读门不预约；request不能交一份方案便自称已占到容量。"""
    cid = reference.get('continuationId'); record = runtime.get('continuations', {}).get(cid)
    errors = check_runtime_schedule(registry, runtime) + check_clock(runtime)
    if not record:
        return errors + ['续接尚未由可信运行端原子登记；请求中的slots/approved不能顶替']
    if set(reference) - {'continuationId', 'originStageId', 'sourceConfigSHA256'}:
        errors.append('只读请求只可引用已登记续接，不能自报预约/替换动作')
    for k in ('originStageId', 'sourceConfigSHA256'):
        if k in reference and reference[k] != record['proposal'].get(k):
            errors.append('请求续接引用与可信运行登记不同')
    return errors


def assessment_submission_readiness(registry, runtime, request, execution, final_submission_check):
    """仅本CID内的已登记write→check核答链使用，表示可批改，不表示全问正确。

    不写completedStages，也不解除一般后继。必须保全部正常材料/保护门。
    写作片段已到真实提交边界，且最终冻稿逐字指纹、版本与该边界相同。
    """
    if execution is None or request.get('action', 'release') not in ('release', 'resume'):
        return None
    cid = execution['continuationId']; rec = runtime.get('continuations', {}).get(cid, {})
    if rec.get('status') != 'open':
        return None
    origin = execution['originStageId']; target = request.get('stageId')
    if target == origin:
        return None
    mats = {m['materialId']: m for m in registry.get('materials', [])}
    material = mats.get(request.get('materialId'), {})
    if material.get('contentType') != 'answer' or material.get('stageId') != target:
        return None
    required = material.get('requiresAllFrozenDrafts') or [material.get('requiresFrozenDraft')]
    if not required or not all(required):
        return None
    pairs = list(registry.get('learningTasks', []))
    for route in registry.get('scopeRoutes', []):
        pairs.extend([route.get('originalFirst', {}), route.get('completeBaseline', {})])
        pairs.extend(route.get('retentionEvents', [])); pairs.extend(route.get('actionObservations', []))
    pair = next((p for p in pairs if p.get('writeStageId') == origin and p.get('checkStageId') == target
                 and p.get('freezeMilestoneId') in required), None)
    if pair is None:
        return None
    actions = {a['actionId']: a for a in rec['proposal']['unfinishedActions']}
    chunks = [c for f in rec['fragments'] for c in f['chunks']]
    current = next((c for c in chunks if c['chunkId'] == execution['chunkId']), None)
    if current is None or actions[current['actionId']].get('materialId') != material.get('materialId'):
        return None
    writes = [c for c in chunks[:chunks.index(current)]
              if mats.get(actions[c['actionId']].get('materialId'), {}).get('stageId') == origin
              and mats.get(actions[c['actionId']].get('materialId'), {}).get('contentType') == 'netQuestion']
    if not writes or any(not chunk_done(rec, c) for c in writes):
        return None
    # 所有本次审单中原写作片段均须在核答前完成，不能选其中一个小段冒整次提交。
    all_writes = [c for c in chunks if mats.get(actions[c['actionId']].get('materialId'), {}).get('stageId') == origin
                  and mats.get(actions[c['actionId']].get('materialId'), {}).get('contentType') == 'netQuestion']
    if writes != all_writes:
        return None
    for draft_id in required:
        if final_submission_check(runtime.get('frozenDrafts', {}).get(draft_id, {})):
            return None
    draft_id = pair['freezeMilestoneId']; draft = runtime['frozenDrafts'][draft_id]
    proof = rec['chunkCompletionEvidence'][writes[-1]['chunkId']]
    cp = runtime.get('checkpoint', {})
    if (not proof.get('draftContentSHA256') or proof.get('draftVersionId') != draft.get('draftVersionId') or
            proof.get('draftContentSHA256') != draft.get('draftContentSHA256') or
            cp.get('draftVersionId') != draft.get('draftVersionId') or
            cp.get('draftContentSHA256') != draft.get('draftContentSHA256') or
            not day_number(proof.get('actualCompletionDay'))):
        return None
    return {'continuationId': cid, 'writeStageId': origin, 'checkStageId': target,
            'prior': {'complete': True, 'formal': True, 'actualCompletionDay': proof['actualCompletionDay'],
                      'actualEvidence': {'freezeMilestoneId': draft_id, 'draftVersionId': draft['draftVersionId'],
                                         'draftContentSHA256': draft['draftContentSHA256'],
                                         'completedWritingChunkId': writes[-1]['chunkId'],
                                         'identity': 'submission-ready-for-this-feedback-only-not-whole-answer-correct'}}}


def blocked_request(registry, runtime, request, assessment_ready=None):
    if request.get('action', 'release') not in ('release', 'resume', 'recordEvidence'):
        return []
    errors = []
    if pending_time_overruns(runtime):
        errors.append('已保存真实超耗但未结清当日预算；先审核重排，不能再发教学或登记通过')
    requested_stage = stage_index(registry).get(request.get('stageId'), ({}, {}))[1]
    if requested_stage.get('kind') == 'continuation':
        errors.append('已改用途固定槽不得再按原任务释放或收费；续接须引用原已审材料和可信片段')
    for origin, failure in runtime.get('recoveryFailures', {}).items():
        if not failure.get('actualFailureEvidence') or failure.get('resolved') is True:
            continue
        consumers = recovery_consumers(registry, runtime, origin)
        for rec in runtime.get('continuations', {}).values():
            if rec['proposal']['originStageId'] == origin:
                consumers.update(rec['proposal'].get('blockedConsumersReviewed', []))
        if request.get('stageId') in consumers:
            same_feedback = (assessment_ready is not None and assessment_ready.get('continuationId') == request.get('continuationId')
                             and assessment_ready.get('writeStageId') == origin and assessment_ready.get('checkStageId') == request.get('stageId'))
            if not same_feedback:
                errors.append('当前真实前置尚需补救，直接后继禁止先学后补')
        if request.get('stageId') == origin and request.get('action', 'release') in ('release', 'resume') and not request.get('continuationId'):
            errors.append('原断点已转有价补救，不能回原阶段逃开预约账')
    return errors


def resolve_execution(registry, runtime, request):
    """保原材料/原输出身份，仅从可信片段取得执行日与费用。"""
    if not request.get('continuationId'):
        if request.get('chunkId'):
            return None, ['片段缺已登记续接ID']
        return None, []
    errors = check_registered(registry, runtime, {'continuationId': request['continuationId']})
    rec = runtime.get('continuations', {}).get(request['continuationId'])
    if not rec:
        return None, errors
    if rec.get('status') != 'open':
        errors.append('续接已关闭，不能再次花用')
    if request.get('action', 'release') not in ('release', 'resume', 'recordProgress', 'recordAssessment', 'recordEvidence'):
        errors.append('该动作不能占有价补救片段')
    p = rec['proposal']; origin = p['originStageId']
    if runtime.get('currentStageId') != origin or runtime.get('checkpoint', {}).get('stageId') != origin:
        errors.append('恢复不在真实原断点，不能只改活动日号跳课')
    found = [(f, c) for f in rec['fragments'] for c in f['chunks'] if c['chunkId'] == request.get('chunkId')]
    if len(found) != 1:
        return None, errors + ['动作片段未在可信预约中']
    f, chunk = found[0]
    act = next(a for a in p['unfinishedActions'] if a['actionId'] == chunk['actionId'])
    mats = {m['materialId']: m for m in registry['materials']}; material = mats.get(act['materialId'], {})
    if (request.get('materialId') != act['materialId'] or request.get('activityId') != material.get('activityId') or
            request.get('stageId') != material.get('stageId')):
        errors.append('请求材料/阶段不是本片段审定的实际动作')
    if f['day'] != runtime.get('day'):
        errors.append('补救片段不在真实当前日，不能预花未来或重花过去')
    used = rec['chunkSpentNetMinutes'].get(chunk['chunkId'], 0)
    need = chunk['minutes'] - used - rec.get('chunkReleasedNetMinutes', {}).get(chunk['chunkId'], 0)
    if need <= EPS and request.get('action', 'release') in ('release', 'resume'):
        errors.append('本片段已经花完，不能再次释放')
    all_chunks = [c for frag in rec['fragments'] for c in frag['chunks']]
    for earlier in all_chunks[:all_chunks.index(chunk)]:
        if not chunk_done(rec, earlier):
            errors.append('先完成并计时前一动作片段，不能先核答后写作')
    loc = locations(runtime['recoverySchedule']); now = loc.get(current_event(runtime)); target = loc.get(f['eventId'])
    if now and target and target < now:
        errors.append('目标补救片段已在真实当前断点之前')
    # 沿当前日实际顺序：不能跃过仍未执行的固定阶段来偷用日末补救。
    if target:
        start = now[1] + 1 if now and now[0] == target[0] else 1
        for event in runtime['recoverySchedule'][str(target[0])][start:target[1]]:
            if event['kind'] == 'fixed' and event['minutes'] > 0:
                state = runtime.get('completedStages', {}).get(event['eventId'], {})
                if not (state.get('complete') and state.get('actualEvidence') and state.get('formal') is True):
                    errors.append('补救实际插入点之前仍有未执行固定任务')
    if runtime.get('recoveryActiveExecution') and request.get('action', 'release') in ('release', 'resume'):
        errors.append('前一有价发送尚未落真实计时和断点，禁止重复释放')
    if (request.get('action', 'release') in ('release', 'resume') and 'additionalNetMinutes' in request and
            (not minutes(request['additionalNetMinutes']) or abs(request['additionalNetMinutes'] - need) > EPS)):
        errors.append('费用只能取可信片段剩余，不能压价或再收原阶段余量')
    return {'continuationId': request['continuationId'], 'chunkId': chunk['chunkId'], 'originStageId': origin,
            'eventId': f['eventId'], 'budgetSlotId': f['budgetSlotId'], 'day': f['day'], 'minimumNeed': need}, errors


def begin_execution(registry, runtime, request, gate_check):
    """先调用完整原门，保护卷、最终稿、受助/材料权限一项也不旁路。"""
    errors = gate_check(registry, runtime, request)
    execution, extra = resolve_execution(registry, runtime, request)
    if errors or extra or not execution or request.get('action', 'release') not in ('release', 'resume'):
        raise ValueError('\n'.join(errors + extra + ([] if execution else ['不是有价续接执行'])))
    new = copy.deepcopy(runtime); new['recoveryActiveExecution'] = execution
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def finish_execution(registry, runtime, timing, checkpoint):
    """只落真实计时与原断点，不写通过/掌握。中断按实耗付，下一次只收本片段余额。"""
    errors = check_runtime_schedule(registry, runtime) + check_clock(runtime)
    active = runtime.get('recoveryActiveExecution', {}); amount = timing.get('actualNetMinutes')
    if active and minutes(amount) and minutes(active.get('minimumNeed')) and amount > active['minimumNeed'] + EPS:
        return capture_actual_time_overrun(registry, runtime, timing, checkpoint)
    if (not active or not minutes(amount) or amount <= 0 or amount > active.get('minimumNeed', 0) + EPS or
            not timing.get('actualTimerEvidence') or not timing.get('actualWorkEvidence') or
            timing.get('chunkId') != active.get('chunkId') or active.get('day') != runtime.get('day') or
            active.get('originStageId') != runtime.get('currentStageId')):
        errors.append('实际扣时须本次已准入片段、正的实测分钟和工作依据；超时另保原始事实并停排')
    if (checkpoint.get('stageId') != active.get('originStageId') or
            not all(checkpoint.get(k) is not None for k in ('activityId', 'lastCorrectLine', 'helpLevel', 'usedNetMinutes', 'unfinishedActions')) or
            not checkpoint.get('draftVersionId') or not checkpoint.get('actualSnapshotEvidence') or not minutes(checkpoint.get('usedNetMinutes'))):
        errors.append('中断/交接须保原稿版本、真实末行、帮助和未完动作')
    old_cp = runtime.get('checkpoint', {})
    if (checkpoint.get('activityId') != old_cp.get('activityId') or
            not minutes(old_cp.get('usedNetMinutes')) or not minutes(amount) or
            not minutes(checkpoint.get('usedNetMinutes')) or
            abs(checkpoint.get('usedNetMinutes', 0) - old_cp.get('usedNetMinutes', 0) - (timing.get('actualLearningMinutes',amount) or 0)) > EPS):
        errors.append('断点累计用时必须增加这次真实扣时，不能回退/重复抵扣')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime); cid = active['continuationId']; chunk = active['chunkId']; sid = active['budgetSlotId']
    rec = new['continuations'][cid]
    rec['chunkSpentNetMinutes'][chunk] = rec['chunkSpentNetMinutes'].get(chunk, 0) + amount
    recorded_timing = dict(copy.deepcopy(timing), actualExecutionDay=runtime['day'])
    rec['chunkTimingEvidence'].setdefault(chunk, []).append(recorded_timing)
    new.setdefault('budgetSlotSpentNetMinutes', {})[sid] = new.get('budgetSlotSpentNetMinutes', {}).get(sid, 0) + amount
    new.setdefault('budgetSlotTimingEvidence', {}).setdefault(sid, []).append(recorded_timing)
    released = 0
    completion = timing.get('chunkCompletion')
    if completion is not None:
        if (completion.get('boundaryReached') is not True or completion.get('chunkId') != chunk or
                not completion.get('actualBoundaryEvidence') or not completion.get('reviewerEvidence')):
            raise ValueError('提前完成/结束动作须真实动作边界与教师核查，不能请求自评退费')
        released = active['minimumNeed'] - amount
        rec.setdefault('chunkReleasedNetMinutes', {})[chunk] = released
        rec.setdefault('chunkCompletionEvidence', {})[chunk] = dict(copy.deepcopy(completion), actualCompletionDay=runtime['day'],
            draftVersionId=checkpoint['draftVersionId'], draftContentSHA256=checkpoint.get('draftContentSHA256'),
            actualSnapshotEvidence=checkpoint['actualSnapshotEvidence'])
        events = new['recoverySchedule'][str(active['day'])]
        next(e for e in events if e['eventId'] == active['eventId'])['minutes'] -= released
        next(e for e in events if e['eventId'] == sid)['minutes'] += released
    new['continuationSlotReservations'][sid][cid] -= amount + released
    new['daySpentNetMinutes'][str(new['day'])] += timing.get('actualLearningMinutes',amount)
    new['dayTimingEvidence'][str(new['day'])] = copy.deepcopy(timing)
    if new.get('timeBasis') != 'occupied-wall-clock-v1':new['remainingNetMinutes'] -= amount
    new['checkpoint'] = copy.deepcopy(checkpoint)
    new['recoveryCursor'] = {'eventId': active['eventId'], 'originStageId': active['originStageId'], 'day': active['day']}
    new.pop('recoveryActiveExecution')
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    errors = check_runtime_schedule(registry, new) + check_clock(new)
    if errors:
        raise ValueError('\n'.join(errors))
    return new


"""拼入独立helper增量，旧84cd候选不改。"""


def prepare_round_recovery_binding(registry,runtime,origin,failure,validator):
    """从可信运行两轮核答求真实绑定；首轮补救只授局部就绪，不能冒整工具。"""
    task=next((t for t in registry.get('learningTasks',[]) if t.get('writeStageId')==origin and t.get('deliveryRounds')),None)
    if task is None:return None,[],[]
    if validator is None:return None,[],['分轮补救须走当前分轮准入的真实核答校验，不能只复制请求标记']
    active=runtime.get('activeAttempts',{}).get(origin,{})
    attempt=active.get('attemptId')
    if not attempt or not active.get('startedEvidence'):return None,[],['分轮补救缺当前真实尝试']
    rounds=task['deliveryRounds'];required=task.get('requiredGoalChecks')
    if required!=[q.get('feedbackCompleteMilestoneId') for q in rounds]:return None,[],['分轮补救整工具核答身份清单不实']
    expected=set(failure.get('unresolvedOutputKeys',[]));covered=set();passed=[];problems=[]
    for q in rounds:
        errors=validator(registry,runtime,task,q,attempt)
        if not errors:
            passed.append(q);covered.update(q.get('originalOutputKeys',[]))
        elif expected.intersection(q.get('originalOutputKeys',[])):
            problems.extend(errors)
    if not expected or not expected<=covered:
        problems.append('本次真正失败输出尚未在对应轮的实际核答/返回稿中闭合')
    if problems:return None,[],list(dict.fromkeys(problems))
    all_done=len(passed)==len(rounds)
    binding={'attemptId':attempt,'deliveryRoundCheckIds':[q['feedbackCompleteMilestoneId'] for q in passed],
             'completionScope':'whole-task' if all_done else 'round-only'}
    actual_days=[runtime['deliveryRoundChecks'][q['feedbackCompleteMilestoneId']]['actualDay'] for q in passed]
    return binding,actual_days,[]


def close_reviewed(registry, runtime, continuation_id, round_feedback_validator=None):
    if pending_time_overruns(runtime):
        raise ValueError('已有未结清真实超耗，不能关闭并授已完成')
    """动作付费不等于恢复成功。教师核真实返回输出之后才解除直接消费者阻断。"""
    errors = check_runtime_schedule(registry, runtime)
    record = runtime.get('continuations', {}).get(continuation_id, {})
    review = runtime.get('continuationCompletionReviews', {}).get(continuation_id, {})
    origin = record.get('proposal', {}).get('originStageId')
    failure = runtime.get('recoveryFailures', {}).get(origin, {})
    expected_outputs = failure.get('unresolvedOutputKeys', [])
    checks = review.get('returnedOutputChecks', [])
    round_binding,round_days,round_errors=prepare_round_recovery_binding(registry,runtime,origin,failure,round_feedback_validator)
    errors+=round_errors
    actual_days = [p.get('actualCompletionDay') for p in record.get('chunkCompletionEvidence', {}).values()]+round_days
    actual_day = max(actual_days) if actual_days and all(day_number(d) for d in actual_days) else None
    if (record.get('status') != 'open' or runtime.get('recoveryActiveExecution') or
            review.get('proposalSHA256') != record.get('proposalSHA256') or
            not all(review.get(k) for k in ('actualRecoveryDraft', 'actualReturnedOutputs', 'teacherMathematicalCheck', 'reviewerEvidence')) or
            review.get('recoverySucceeded') is not True or not day_number(runtime.get('day')) or
            review.get('actualCompletionDay') != actual_day or actual_day is None or actual_day > runtime['day'] or
            not review.get('preservedCorrectOutputsReadinessEvidence')):
        errors.append('没有本次补后返回的实际稿/输出核答，不能只按花满分钟解锁')
    if (not expected_outputs or len(expected_outputs) != len(set(expected_outputs)) or
            set(review.get('actualReturnedOutputs', [])) != set(expected_outputs) or
            len(checks) != len(expected_outputs) or {c.get('outputKey') for c in checks} != set(expected_outputs) or
            any(c.get('status') != 'correct' or not c.get('draftEvidence') or not c.get('mathematicalReason') for c in checks)):
        errors.append('补后逐输出实核未覆盖本断点全部缺项，不能解除后继')
    for f in record.get('fragments', []):
        for c in f['chunks']:
            if not chunk_done(record, c):
                errors.append('解释/接手/反馈/返回尚有未执行有价动作')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime); new['continuations'][continuation_id]['status'] = 'closed'
    new['continuations'][continuation_id]['completionEvidence'] = copy.deepcopy(review)
    new['recoveryFailures'][origin]['resolved'] = True
    new['recoveryFailures'][origin]['resolutionContinuationId'] = continuation_id
    # 追加补后就绪事实，不覆盖旧完成稿/日期；下游延迟从真正修复完的这一天算。
    recovered_ready = {
        'complete': True, 'formal': True, 'actualCompletionDay': actual_day,
        'actualEvidence': copy.deepcopy(review), 'continuationId': continuation_id,
        'identity': 'recovery-readiness-only-not-original-independent-or-mastery'}
    store_recovery_readiness(registry,new,continuation_id,origin,recovered_ready)
    if round_binding is not None:
        new['recoveredStageReadiness'][origin].update(round_binding)
        new['recoveredStageReadiness'][origin]['complete']=round_binding['completionScope']=='whole-task'
        new['continuations'][continuation_id]['roundReadinessBinding']=copy.deepcopy(round_binding)
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    errors = check_runtime_schedule(registry, new)
    if errors:
        raise ValueError('\n'.join(errors))
    return new


def atomic_runtime_update(runtime_path, expected_sha256, transform, allow_day_transition=False):
    """单文件整笔事务。所有教师运行写入方须共用此锁/CAS，不从request取当前事实。

    transform 只能由可信教师端提供；不是向学生/请求暴露任意Python入口。
    锁冲突/旧SHA/验证失败不落半笔预约，原文件不变。临时文件在同目录。
    """
    path = Path(runtime_path).resolve()
    handle = acquire_process_runtime_lock(path)
    temp_path = None
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError('运行文件已变，须重读真实当前事实后重新审单')
        old = json.loads(raw.decode('utf-8-sig')); new = transform(copy.deepcopy(old))
        # 这些控制项不属于补救API的权限，不因预约而启动正式课程/造日期。
        for key in ('formalStarted', 'formalStartDate', 'formalEndDate', 'day', 'authorization', 'upgradeFullyAdmitted'):
            if key=='day' and allow_day_transition:
                old_clock=old.get('occupiedClock',{})
                if (new.get('day')!=old.get('day',0)+1 or not day_number(new.get('day')) or not old_clock.get('closed') or
                    new.get('occupiedClockHistory',{}).get(str(old.get('day')))!=old_clock or not new.get('dayTransitionEvidence')):
                    raise ValueError('专用换日事务未保前日封存或不是下一既定日')
                continue
            if old.get(key) != new.get(key):
                raise ValueError('补救事务不能改变正式启动、日期、日号或准入授权')
        data = (json.dumps(new, ensure_ascii=False, indent=2) + '\n').encode('utf8')
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as tmp:
            temp_path = Path(tmp.name); tmp.write(data); tmp.flush(); os.fsync(tmp.fileno())
        if file_sha(path) != expected_sha256:
            raise ValueError('提交前运行文件已由其他写入方改变，禁止覆盖')
        os.replace(temp_path, path); temp_path = None
        return {'beforeSHA256': expected_sha256, 'afterSHA256': file_sha(path), 'runtime': new}
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
        release_process_runtime_lock(handle)


"""只供候选构建拼入当前helper；不读取或写入正式运行文件。"""

def pending_time_overruns(runtime):
    return {key: item for key, item in runtime.get('actualTimeOverruns', {}).items()
            if item.get('settled') is not True}


def validate_actual_time_overrun_facts(runtime):
    errors = []
    facts = runtime.get('actualTimeOverruns', {})
    if not isinstance(facts, dict):
        return ['超时原事实容器非法']
    for oid, fact in facts.items():
        if not isinstance(fact, dict):
            errors.append('超时原事实非法'); continue
        immutable = {k: v for k, v in fact.items() if k not in ('factSHA256', 'settled', 'settlementEvidence')}
        immutable['settled'] = False
        amount = fact.get('actualNetMinutes'); need = fact.get('bookedRemainingMinutes')
        prior = fact.get('beforeDaySpentNetMinutes'); extra = fact.get('extraMinutes')
        if (fact.get('timingObservationId') != oid or fact.get('factSHA256') != object_sha(immutable) or
                not all(minutes(v) for v in (amount, need, prior, extra)) or
                (minutes(amount) and minutes(need) and (amount <= need + EPS or abs(amount - need - extra) > EPS)) or
                fact.get('timing', {}).get('actualNetMinutes') != amount or not day_number(fact.get('actualDay'))):
            errors.append('超时原事实/计时身份/摘要或分钟不一致')
        day_spent = runtime.get('daySpentNetMinutes', {}).get(str(fact.get('actualDay')))
        if not minutes(day_spent) or (minutes(prior) and minutes(amount) and day_spent + EPS < prior + fact.get('timing',{}).get('actualLearningMinutes',amount)):
            errors.append('已经保存的超时实耗不能从当日累计中抹去')
        if fact.get('settled') is True and not fact.get('settlementEvidence'):
            errors.append('超时结算缺可信依据')
    if len(pending_time_overruns(runtime)) > 1:
        errors.append('尚有未结清超时不得继续开启第二笔学习')
    return errors


def capture_actual_time_overrun(registry, runtime, timing, checkpoint):
    """先保存已经发生的实耗和原稿；未完成预算结算前不准再教学。

    不把多用时间裁成预约值，不授学习通过，不用未来日额度支付今天实耗。
    全部计时事实进入当日累计；若已经超过300，仍保事实但禁止续课。
    """
    errors = check_runtime_schedule(registry, runtime) + check_clock(runtime,allow_overrun=True)
    active = runtime.get('recoveryActiveExecution', {})
    amount = timing.get('actualNetMinutes'); need = active.get('minimumNeed')
    observation_id = timing.get('timingObservationId')
    if (not observation_id or observation_id in runtime.get('actualTimeOverruns', {}) or
            pending_time_overruns(runtime) or not active or
            not minutes(amount) or not minutes(need) or amount <= need + EPS or
            timing.get('chunkId') != active.get('chunkId') or
            not timing.get('actualTimerEvidence') or not timing.get('actualWorkEvidence') or
            active.get('day') != runtime.get('day') or
            active.get('originStageId') != runtime.get('currentStageId')):
        errors.append('超时实录须唯一计时身份、本次活动、实际计时及工作依据；不得重复或伪造实耗')
    old_cp = runtime.get('checkpoint', {})
    if (checkpoint.get('activityId') != old_cp.get('activityId') or
            checkpoint.get('stageId') != active.get('originStageId') or
            not all(checkpoint.get(k) is not None for k in
                    ('lastCorrectLine', 'helpLevel', 'usedNetMinutes', 'unfinishedActions')) or
            not checkpoint.get('draftVersionId') or not checkpoint.get('actualSnapshotEvidence') or
            not minutes(old_cp.get('usedNetMinutes')) or
            not minutes(checkpoint.get('usedNetMinutes')) or not minutes(amount) or
            abs(checkpoint.get('usedNetMinutes', 0) - old_cp.get('usedNetMinutes', 0) - (timing.get('actualLearningMinutes',amount) or 0)) > EPS):
        errors.append('超时实录仍须原稿版本、真实末行、帮助、未完动作及累加正确的实际用时')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime)
    fact = {'timingObservationId': observation_id, 'activeExecution': copy.deepcopy(active),
            'actualDay': runtime['day'], 'actualNetMinutes': amount,
            'beforeDaySpentNetMinutes': runtime['daySpentNetMinutes'][str(runtime['day'])],
            'bookedRemainingMinutes': need, 'extraMinutes': amount - need,
            'timing': copy.deepcopy(timing), 'checkpoint': copy.deepcopy(checkpoint),
            'beforeRuntimeSHA256': object_sha(runtime), 'settled': False,
            'identity': 'actual-time-and-draft-only-not-learning-success'}
    fact['factSHA256'] = object_sha({k: v for k, v in fact.items() if k != 'factSHA256'})
    new.setdefault('actualTimeOverruns', {})[observation_id] = fact
    new['daySpentNetMinutes'][str(runtime['day'])] += timing.get('actualLearningMinutes',amount)
    used = new['daySpentNetMinutes'][str(runtime['day'])]
    if new.get('timeBasis') != 'occupied-wall-clock-v1':new['remainingNetMinutes'] = max(0, 300 - used)
    new.setdefault('dayBudgetOverrunNetMinutes', {})[str(runtime['day'])] = max(0, used - 300)
    new.setdefault('dayTimingEvidence', {})[str(runtime['day'])] = copy.deepcopy(timing)
    new['checkpoint'] = copy.deepcopy(checkpoint)
    new['recoveryCursor'] = {'eventId': active['eventId'], 'originStageId': active['originStageId'],
                             'day': active['day']}
    new.pop('recoveryActiveExecution')
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def settle_actual_time_overrun(registry, runtime, observation_id):
    """可信教师审单将超耗支付到同日、同一真实补救来源，保前版本。

    有未占用同日额度才能结算；未来额度、已占额度或超过300均不代付。
    无合法容量时事实留存、释放保持阻断，先做带全部后继的正式日表重排。
    """
    errors = check_runtime_schedule(registry, runtime) + check_clock(runtime)
    fact = runtime.get('actualTimeOverruns', {}).get(observation_id, {})
    review = runtime.get('timeOverrunSettlementReviews', {}).get(observation_id, {})
    immutable = {k: v for k, v in fact.items() if k not in ('factSHA256', 'settled', 'settlementEvidence')}
    immutable['settled'] = False
    if (not fact or fact.get('settled') is True or
            fact.get('factSHA256') != object_sha(immutable) or
            review.get('factSHA256') != fact.get('factSHA256') or
            review.get('runtimeRecoveryRevision') != runtime.get('recoveryRevision', 0) or
            not review.get('reviewerEvidence') or not review.get('remainingScheduleAndConsumersEvidence')):
        errors.append('超耗结算须来自持久可信审单，绑定完整原事实及当前版本')
    active = fact.get('activeExecution', {}); origin = active.get('originStageId')
    cid = active.get('continuationId'); chunk_id = active.get('chunkId'); sid = active.get('budgetSlotId')
    extra = fact.get('extraMinutes'); amount = fact.get('actualNetMinutes')
    boundary = fact.get('timing', {}).get('chunkCompletion')
    future = review.get('remainingWorkMinutes', 0)
    allocation = (extra + future) if minutes(extra) and minutes(future) else None
    if (not minutes(future) or (boundary is None and (future <= 0 or not review.get('remainingConcreteWork'))) or
            (boundary is not None and future != 0)):
        errors.append('未到片段边界须显式预约具体未完动作的续写分钟；已到边界不另收费')
    rec = runtime.get('continuations', {}).get(cid, {})
    if (runtime.get('currentStageId') != origin or runtime.get('checkpoint') != fact.get('checkpoint') or
            fact.get('actualDay') != runtime.get('day') or active.get('day') != runtime.get('day') or
            review.get('budgetSlotId') != sid or review.get('additionalMinutes') != allocation or
            rec.get('status') != 'open' or not minutes(extra) or extra <= 0):
        errors.append('超耗必须结清实际当前断点和当天原补救来源，不能挪日或改实耗')
    slots = slot_index(registry, origin, runtime, cid) if origin in stage_index(registry) else {}
    source = slots.get(sid, {})
    used = runtime.get('budgetSlotSpentNetMinutes', {}).get(sid, 0)
    reservations = runtime.get('continuationSlotReservations', {}).get(sid, {})
    if (source.get('day') != runtime.get('day') or not minutes(used) or
            not all(minutes(x) for x in reservations.values()) or not minutes(extra) or
            not minutes(allocation) or
            source.get('minutes', -1) - used - sum(reservations.values()) - ordinary_slot_committed(runtime,sid) + EPS < (allocation or 0)):
        errors.append('同日补救真实未占容量不足，不能借未来/过去/已预约分钟结算')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime); rec = new['continuations'][cid]
    rec.setdefault('proposalHistory', []).append({'proposal': copy.deepcopy(rec['proposal']),
        'proposalSHA256': rec['proposalSHA256'], 'registrationEvidence': rec['registrationEvidence'],
        'supersededByActualTimingId': observation_id})
    frag = next(x for x in rec['fragments'] if x['eventId'] == active['eventId'])
    chunk = next(x for x in frag['chunks'] if x['chunkId'] == chunk_id)
    selected = next(x for x in rec['proposal']['slots'] if any(q['chunkId'] == chunk_id for q in x['chunks']))
    selected_chunk = next(x for x in selected['chunks'] if x['chunkId'] == chunk_id)
    action = next(x for x in rec['proposal']['unfinishedActions'] if x['actionId'] == chunk['actionId'])
    selected['minutes'] += allocation; selected['actionMinutes'][chunk['actionId']] += allocation
    # 原注册可能共享同一chunk对象；分别赋值避免别名导致双加。
    prior_chunk_minutes = chunk['minutes']
    selected_chunk['minutes'] = prior_chunk_minutes + allocation
    chunk['minutes'] = prior_chunk_minutes + allocation
    action['remainingMinutes'] += allocation; frag['minutes'] += allocation
    rec['proposalSHA256'] = object_sha(rec['proposal'])
    rec['registrationEvidence'] = {'previous': rec['registrationEvidence'],
        'actualTimingId': observation_id, 'reviewerEvidence': review['reviewerEvidence'],
        'remainingScheduleAndConsumersEvidence': review['remainingScheduleAndConsumersEvidence']}
    events = new['recoverySchedule'][str(runtime['day'])]
    next(x for x in events if x['eventId'] == sid)['minutes'] -= allocation
    next(x for x in events if x['eventId'] == active['eventId'])['minutes'] += allocation
    rec['chunkSpentNetMinutes'][chunk_id] = rec['chunkSpentNetMinutes'].get(chunk_id, 0) + amount
    rec['chunkTimingEvidence'].setdefault(chunk_id, []).append(dict(copy.deepcopy(fact['timing']), actualExecutionDay=runtime['day']))
    new.setdefault('budgetSlotSpentNetMinutes', {})[sid] = used + amount
    new.setdefault('budgetSlotTimingEvidence', {}).setdefault(sid, []).append(copy.deepcopy(fact['timing']))
    new['continuationSlotReservations'][sid][cid] += allocation - amount
    if boundary is not None:
        if (boundary.get('chunkId') != chunk_id or boundary.get('boundaryReached') is not True or
                not boundary.get('actualBoundaryEvidence') or not boundary.get('reviewerEvidence')):
            raise ValueError('原超时事实中的片段边界依据无效；不能用结算改写学习事实')
        rec.setdefault('chunkCompletionEvidence', {})[chunk_id] = dict(copy.deepcopy(boundary),
            actualCompletionDay=runtime['day'], draftVersionId=fact['checkpoint']['draftVersionId'],
            draftContentSHA256=fact['checkpoint'].get('draftContentSHA256'),
            actualSnapshotEvidence=fact['checkpoint']['actualSnapshotEvidence'])
    new['actualTimeOverruns'][observation_id]['settled'] = True
    new['actualTimeOverruns'][observation_id]['settlementEvidence'] = copy.deepcopy(review)
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    errors = check_runtime_schedule(registry, new) + check_clock(new)
    if errors:
        raise ValueError('\n'.join(errors))
    return new


def acquire_process_runtime_lock(path):
    """稳定锁文件＋内核独占锁。进程终止自动解锁，不能unlink产生双锁。"""
    legacy = path.with_name(path.name + '.recovery-lock')
    if legacy.exists():
        raise ValueError('发现旧协议锁；先保状态并核实旧写入进程，不能自动抢锁或删锁。安装时须统一全部写入方。')
    lock_path = path.with_name(path.name + '.runtime-lock-v2')
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    handle = os.fdopen(fd, 'r+b', buffering=0)
    try:
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b'\0')
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if legacy.exists():
            raise ValueError('旧协议写入方出现，禁止混用锁；保状态并停止安装。')
        return handle
    except Exception:
        handle.close()
        raise


def release_process_runtime_lock(handle):
    try:
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


"""把普通作答的实耗/重做接入同日真实补救容量，不借未来、不改写原稿。"""
import copy


def ordinary_stage_allowance(runtime,stage_id):
    return sum(a['additionalMinutes'] for rec in runtime.get('ordinaryBudgetAllocations',{}).values()
               for a in rec['review']['allocations'] if a['stageId']==stage_id)


def ordinary_slot_committed(runtime,slot_id):
    return sum(sum(a['additionalMinutes'] for a in rec['review']['allocations'])
               for rec in runtime.get('ordinaryBudgetAllocations',{}).values()
               if rec['review']['budgetSlotId']==slot_id)


def apply_ordinary_budget_allocations(registry,runtime,schedule):
    """运行账的明确已审置换；原登记仍保原价，增量逐项从同日槽扣。"""
    schedule=copy.deepcopy(schedule);errors=[];index=stage_index(registry)
    for rid,rec in runtime.get('ordinaryBudgetAllocations',{}).items():
        review=rec.get('review',{})
        if (review.get('reviewId')!=rid or rec.get('reviewSHA256')!=object_sha(review) or
                review.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
                not review.get('reviewerEvidence') or not review.get('downstreamAndRestReview')):
            errors.append('普通实耗/重做置换未绑定可信审单和真实后继/休息容量');continue
        day=review.get('day');events=schedule.get(str(day),[])
        source=next((x for x in events if x['eventId']==review.get('budgetSlotId')),None)
        if not source or source.get('kind')!='repair-budget':
            errors.append('普通实耗置换来源不是该日明确补救槽');continue
        amount=0
        for a in review.get('allocations',[]):
            sid=a.get('stageId');value=a.get('additionalMinutes');target=next((x for x in events if x['eventId']==sid),None)
            if sid not in index or index[sid][0]['day']!=day or not target or not minutes(value) or value<=0 or not a.get('concreteWork'):
                errors.append('普通实耗置换目标/日号/动作/分钟不实');continue
            target['minutes']+=value;amount+=value
        source['minutes']-=amount
        if source['minutes'] < -EPS:errors.append('普通实耗和重做超过同日真实槽容量')
    return schedule,errors


def allocate_reviewed_ordinary_time(registry,runtime,review_id):
    """可信运行事务仅取持久审单ID；普通/整卷可共用，学习事实各由本流程判断。"""
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    if (not review or review.get('reviewId')!=review_id or
            review.get('runtimeRecoveryRevision')!=runtime.get('recoveryRevision',0) or
            review.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
            review.get('day')!=runtime.get('day') or not review.get('actualProblemEvidence') or
            not review.get('reviewerEvidence') or not review.get('downstreamAndRestReview')):
        raise ValueError('普通实耗/重做须当前版本持久审单、真实问题和后继/休息审查')
    if review_id in runtime.get('ordinaryBudgetAllocations',{}):
        raise ValueError('同一置换审单不得重复付费')
    if check_clock(runtime):
        raise ValueError('真实当日时钟不允许继续；保超额事实，不能拿剩余计划额抵掉300外占用')
    sid=review.get('budgetSlotId');source=next((x for x in registry.get('dayBudgetSlots',[]) if x['budgetSlotId']==sid),{})
    amount=sum(a.get('additionalMinutes',0) for a in review.get('allocations',[]))
    used=runtime.get('budgetSlotSpentNetMinutes',{}).get(sid,0)
    reserved=sum(runtime.get('continuationSlotReservations',{}).get(sid,{}).values())
    if (source.get('day')!=runtime.get('day') or not minutes(amount) or amount<=0 or
            used+reserved+ordinary_slot_committed(runtime,sid)+amount>source.get('minutes',0)+EPS):
        raise ValueError('同日补救槽真实可用容量不足；不能挪未来或重复花预约')
    already=review.get('alreadyIncurredMinutes',0)
    if not minutes(already) or already>amount or amount-already>runtime.get('remainingNetMinutes',-1)+EPS:
        raise ValueError('待执行部分超过真实当日剩余；已经发生的时间须由调用端绑定原事实')
    new=copy.deepcopy(runtime)
    new.setdefault('ordinaryBudgetAllocations',{})[review_id]={'review':copy.deepcopy(review),'reviewSHA256':object_sha(review)}
    # 若已有重排，保所有既有片段，只改明确的目标与来源；否则按新canonical实际派生。
    if 'recoverySchedule' in new:
        events=new['recoverySchedule'][str(new['day'])]
        next(x for x in events if x['eventId']==sid)['minutes']-=amount
        for a in review['allocations']:
            _occupied_target(events,a['stageId'])['minutes']+=a['additionalMinutes']
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    errors=check_runtime_schedule(registry,new)
    if errors:raise ValueError('\n'.join(errors))
    return new




"""300分钟总占用：连续真实UTC间隔全部入账，休息/模型等待不充当学习。"""


def _utc(value):
    from datetime import datetime, timezone
    if not isinstance(value,str):
        raise ValueError('实际UTC时间缺失')
    stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds()!=0:
        raise ValueError('实际观察时间须明确UTC，不猜本地时区')
    return stamp.astimezone(timezone.utc)


def start_occupied_day(registry,runtime,observed_at_utc,evidence):
    """仅可信运行端在真实开课开始时调用；没有自动开正式课授权。"""
    _utc(observed_at_utc)
    auth=runtime.get('authorization',{})
    if (not day_number(runtime.get('day')) or runtime.get('formalStarted') is not True or
            auth.get('explicitFormalStart') is not True or not auth.get('sourceUserMessage') or
            not auth.get('grantedAfterUpgrade') or not evidence):
        raise ValueError('总占用时钟须已有真实正式开课授权、日号和开课计时依据')
    if runtime.get('occupiedClock'):
        raise ValueError('已有本日或历史时钟；恢复原时钟，不能重置起点')
    if runtime.get('daySpentNetMinutes',{}).get(str(runtime['day']),0):
        raise ValueError('已有学习耗时不能当新日从0启动；须先逐实录迁移真实日开始时刻')
    new=copy.deepcopy(runtime)
    new['timeBasis']='occupied-wall-clock-v1'
    new['occupiedClock']={'version':1,'day':runtime['day'],'startedAtUTC':observed_at_utc,
        'lastObservedAtUTC':observed_at_utc,'startEvidence':evidence,'observations':[],
        'occupiedMinutes':0,'overrunMinutes':0,'pauseIntervals':[],'paused':False,'sequence':0,
        'sourceConfigSHA256':registry.get('sourceConfigSHA256')}
    new.setdefault('daySpentOccupiedMinutes',{})[str(runtime['day'])]=0
    new['remainingOccupiedMinutes']=300
    new['remainingNetMinutes']=300
    new['remainingNetMinutesMeaning']='legacy-key-mirrors-remaining-occupied-minutes-not-net-capacity'
    new.setdefault('daySpentNetMinutes',{})[str(runtime['day'])]=0
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new


def observe_occupied_time(runtime,observed_at_utc,observation_id,phase,evidence):
    """无论是否超过300均先保存事实；此函数从不记阶段完成或学习通过。"""
    clock=runtime.get('occupiedClock',{})
    if runtime.get('timeBasis')!='occupied-wall-clock-v1' or clock.get('day')!=runtime.get('day'):
        raise ValueError('缺当前日已开始的总占用时钟，不能按0重算')
    if clock.get('closed'):raise ValueError('本日已封存；先真实次日开场，不能改写旧日时钟')
    if clock.get('paused'):
        raise ValueError('用户已明确离开课堂；先按真实恢复时刻续表，不把暂停期改算课内时间')
    if not observation_id or not evidence or phase not in ('rest','model-wait','work','other'):
        raise ValueError('时间观察须唯一身份、实际依据和明确分类')
    end=_utc(observed_at_utc);start=_utc(clock['lastObservedAtUTC'])
    existing=next((x for x in clock['observations'] if x['observationId']==observation_id),None)
    if existing:
        if existing['toUTC']==observed_at_utc and existing['phase']==phase and existing['evidence']==evidence:
            return copy.deepcopy(runtime)
        raise ValueError('同一时间观察不能改签或重复收费')
    if end<start:
        raise ValueError('时间观察逆行；保旧事实核时钟，不重置余额')
    amount=(end-start).total_seconds()/60
    new=copy.deepcopy(runtime);clock=new['occupiedClock']
    clock['sequence']+=1
    item={'sequence':clock['sequence'],'observationId':observation_id,'fromUTC':clock['lastObservedAtUTC'],'toUTC':observed_at_utc,
          'elapsedMinutes':amount,'phase':phase,'evidence':copy.deepcopy(evidence)}
    item['factSHA256']=object_sha(item)
    clock['observations'].append(item);clock['lastObservedAtUTC']=observed_at_utc
    clock['occupiedMinutes']+=amount
    clock['overrunMinutes']=max(0,clock['occupiedMinutes']-300)
    new.setdefault('daySpentOccupiedMinutes',{})[str(new['day'])]=clock['occupiedMinutes']
    new['remainingOccupiedMinutes']=max(0,300-clock['occupiedMinutes'])
    new['remainingNetMinutes']=new['remainingOccupiedMinutes']
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new


def user_overtime_grant_minutes(runtime,day=None):
    """第12轮：当日总占用到300后，用户明确说继续时，教师按当条原话登记的续时（userOvertimeGrants）。
    只放宽当日继续发课的上限；300外实际占用仍照实记为overrunMinutes，不改日计划容量、不改30日总量。"""
    d=runtime.get('day') if day is None else day
    total=0
    for g in runtime.get('userOvertimeGrants') or []:
        m=g.get('extraOccupiedMinutes') if isinstance(g,dict) else None
        if (isinstance(g,dict) and g.get('day')==d and minutes(m) and m>0 and g.get('sourceUserMessage') and
                g.get('liveMessageRef') and g.get('grantedAtUTC') and minutes(g.get('occupiedMinutesAtGrant')) and
                g['occupiedMinutesAtGrant']>=285-EPS):
            total+=m
    return total


def check_occupied_clock(runtime,allow_overrun=False):
    clock=runtime.get('occupiedClock',{});errors=[]
    if clock.get('day')!=runtime.get('day') or not clock.get('startEvidence'):
        return ['总占用时钟缺当前日与真实开始依据']
    try:
        previous=clock['startedAtUTC'];total=0
        combined=[(x,'occupied') for x in clock['observations']]+[(x,'pause') for x in clock.get('pauseIntervals',[])]
        combined.sort(key=lambda pair:pair[0]['sequence'])
        if [x['sequence'] for x,k in combined]!=list(range(1,clock['sequence']+1)):
            errors.append('时间分段序号缺失或重复')
        seen=set()
        for item,kind in combined:
            expected={k:v for k,v in item.items() if k!='factSHA256'}
            amount=(_utc(item['toUTC'])-_utc(item['fromUTC'])).total_seconds()/60
            if item['fromUTC']!=previous or amount<0 or object_sha(expected)!=item['factSHA256']:
                errors.append('总占用时间链存在改写、跳秒或缺实际依据')
            if kind=='occupied':
                if (abs(amount-item['elapsedMinutes'])>EPS or not item.get('evidence') or
                        not item.get('observationId') or item['observationId'] in seen or
                        item.get('phase') not in ('rest','model-wait','work','other')):
                    errors.append('占用段实际用时或身份非法')
                seen.add(item.get('observationId'));total+=amount
            else:
                review=item.get('review',{});message=item.get('userMessage',{});quote=review.get('quotedEvidence')
                if (not item.get('resumeEvidence') or not quote or quote not in message.get('text','') or
                        review.get('sourceMessageId')!=message.get('messageId') or
                        not review.get('actualSourceInspection') or
                        review.get('pausePurpose')!='user-left-class-for-unrelated-business'):
                    errors.append('排除占用的暂停段缺真实离开与返回依据')
            previous=item['toUTC']
        if previous!=clock['lastObservedAtUTC'] or abs(total-clock['occupiedMinutes'])>EPS:
            errors.append('总占用累计与实际连续观察不一致')
        remaining=max(0,300-total)
        if (runtime.get('daySpentOccupiedMinutes',{}).get(str(runtime['day']))!=total or
                runtime.get('remainingOccupiedMinutes')!=remaining or runtime.get('remainingNetMinutes')!=remaining or
                clock.get('overrunMinutes')!=max(0,total-300)):
            errors.append('总占用余额/超额与实际时间链不一致，不能抹去休息等待')
        net=runtime.get('daySpentNetMinutes',{}).get(str(runtime['day']),0)
        if not minutes(net) or net>total+EPS:
            errors.append('实际学习时间不能超过已实录总占用')
        if total>300+user_overtime_grant_minutes(runtime)+EPS and not allow_overrun:
            errors.append('当日总占用已超过300（及用户明确续时），保真实欠账，不继续发课')
        if clock.get('paused') and not allow_overrun:
            errors.append('用户已明确离开课堂，须真实恢复后才继续')
    except (KeyError,TypeError,ValueError) as exc:
        errors.append('总占用时钟结构或UTC时间非法：'+str(exc))
    return errors


def occupied_remaining_now(runtime,observed_at_utc=None):
    from datetime import datetime,timezone
    if check_occupied_clock(runtime,allow_overrun=True):
        raise ValueError('总占用时钟未通过一致性核查')
    now=_utc(observed_at_utc) if observed_at_utc is not None else datetime.now(timezone.utc)
    clock=runtime['occupiedClock']
    if clock.get('paused'):
        raise ValueError('用户已明确暂停离开课堂，不可发新教学')
    if now<_utc(clock['lastObservedAtUTC']):
        raise ValueError('当前真实时刻早于最近实录；核时钟，不能增长余额')
    return max(0,300+user_overtime_grant_minutes(runtime)-clock['occupiedMinutes']-(now-_utc(clock['lastObservedAtUTC'])).total_seconds()/60)


def pause_occupied(runtime,observed_at_utc,observation_id,phase,user_message,review):
    """仅显式离开课堂可停占用表；必要短休和等待始终在表内。"""
    quote=review.get('quotedEvidence','')
    if (review.get('pausePurpose')!='user-left-class-for-unrelated-business' or
            review.get('sourceMessageId')!=user_message.get('messageId') or not quote or
            quote not in user_message.get('text','') or not review.get('actualSourceInspection')):
        raise ValueError('暂停须真实用户离开原话及明确无关事务依据；消息空白、必要短休和模型等待不能停表')
    new=observe_occupied_time(runtime,observed_at_utc,observation_id,phase,
                             {'userMessage':user_message,'review':review})
    new['occupiedClock']['paused']=True
    new['occupiedClock']['pendingPause']={'fromUTC':observed_at_utc,'userMessage':copy.deepcopy(user_message),
                                         'review':copy.deepcopy(review)}
    # 纸卷连续计时一旦中断就保受扰身份，恢复不能将其冒标准连续模拟。
    for paper in new.get('papers',{}).values():
        if paper.get('timerStarted') and not paper.get('timedDraftFrozen'):
            paper['timingDisturbed']=True
            paper.setdefault('interruptionEvidence',[]).append(copy.deepcopy(new['occupiedClock']['pendingPause']))
    return new


def resume_occupied(runtime,observed_at_utc,evidence):
    clock=runtime.get('occupiedClock',{})
    if not clock.get('paused') or not clock.get('pendingPause') or not evidence:
        raise ValueError('没有明确暂停或缺真实返回依据，不能凭空重开时钟')
    if _utc(observed_at_utc)<_utc(clock['pendingPause']['fromUTC']):
        raise ValueError('恢复时刻早于暂停')
    new=copy.deepcopy(runtime);clock=new['occupiedClock']
    pause=clock.pop('pendingPause');pause['toUTC']=observed_at_utc;pause['resumeEvidence']=copy.deepcopy(evidence)
    clock['sequence']+=1;pause['sequence']=clock['sequence']
    pause['factSHA256']=object_sha(pause)
    clock['pauseIntervals'].append(pause);clock['paused']=False;clock['lastObservedAtUTC']=observed_at_utc
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new


def close_occupied_day(runtime,observed_at_utc,observation_id,phase,close_evidence):
    if not close_evidence or not close_evidence.get('actualEndEvidence') or 'pendingWork' not in close_evidence:
        raise ValueError('日结须真实结束依据及完整未完事项清单；不得按计划写已完成')
    new=observe_occupied_time(runtime,observed_at_utc,observation_id,phase,close_evidence['actualEndEvidence'])
    if new['occupiedClock'].get('closed'):
        raise ValueError('本日已经封存，不能再次改写日结')
    new['occupiedClock']['closed']=True
    new['occupiedClock']['closeEvidence']=copy.deepcopy(close_evidence)
    new['occupiedClock']['closedSHA256']=object_sha({k:v for k,v in new['occupiedClock'].items() if k!='closedSHA256'})
    return new


def advance_occupied_day(registry,runtime,next_day,observed_at_utc,review):
    """明确次日开场才换日；D1封存原样留存，未完事项不能随换日消失。"""
    clock=runtime.get('occupiedClock',{})
    if (not clock.get('closed') or check_occupied_clock(runtime,allow_overrun=True) or
            clock.get('closedSHA256')!=object_sha({k:v for k,v in clock.items() if k!='closedSHA256'})):
        raise ValueError('前一日未按真实时间与未完事项封存')
    if not day_number(next_day) or next_day!=runtime['day']+1:
        raise ValueError('只可明确进入下一既定日，不跳日、不扩第31日')
    if (review.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
            review.get('previousClosedSHA256')!=clock['closedSHA256'] or
            review.get('pendingWorkCarried')!=clock['closeEvidence']['pendingWork'] or
            not review.get('actualNextDayOpeningEvidence') or not review.get('remainingScheduleReview')):
        raise ValueError('次日开场须实核原欠项原样带入与后继排程，不据日期自动完成')
    if _utc(observed_at_utc)<_utc(clock['lastObservedAtUTC']):
        raise ValueError('次日开场时刻早于前日结束')
    new=copy.deepcopy(runtime)
    new.setdefault('occupiedClockHistory',{})[str(runtime['day'])]=copy.deepcopy(clock)
    new.pop('occupiedClock');new['day']=next_day
    new['pendingWorkFromPreviousDay']=copy.deepcopy(clock['closeEvidence']['pendingWork'])
    new['dayTransitionEvidence']=copy.deepcopy(review)
    return start_occupied_day(registry,new,observed_at_utc,review['actualNextDayOpeningEvidence'])


_legacy_check_clock=check_clock
def check_clock(runtime,allow_overrun=False):
    if runtime.get('timeBasis')=='occupied-wall-clock-v1':
        return check_occupied_clock(runtime,allow_overrun)
    return _legacy_check_clock(runtime)


"""300为真实课堂总占用；课内反馈容量与外部回跳不重复加总。旧日账仅兼容历史夹具。"""
_legacy_derive_day_budget=derive_day_budget
_legacy_check_day_budget=check_day_budget
_legacy_canonical_schedule=canonical_schedule
_legacy_slot_index=slot_index
_legacy_locations=locations
_legacy_allocate_reviewed_ordinary_time=allocate_reviewed_ordinary_time

def _occupied_plans(registry):
    return registry.get('occupiedDayPlans',[])

def derive_day_budget(registry,config,config_sha):
    if config.get('timeBasis')!='occupied-wall-clock-v1':
        return _legacy_derive_day_budget(registry,config,config_sha)
    days=config.get('days',[])
    if len(days)!=30 or {d.get('day') for d in days}!=set(range(1,31)):
        raise ValueError('总占用预算必须保完整30日')
    plans=registry.get('occupiedDayPlans',[])
    if len(plans)!=30:raise ValueError('先有真实逐阶段顺序及短休位置，不能只给日总数')
    ledger=[];slots=[]
    for i,d in enumerate(days):
        vals={k:d[k] for k in ('fixedMinutes','openingMinutes','necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes','capacityMinutes')}
        if (not all(minutes(v) for v in vals.values()) or vals['capacityMinutes']!=300 or
            abs(sum(v for k,v in vals.items() if k!='capacityMinutes')-300)>EPS or vals['openingMinutes']<=0 or vals['necessaryRestMinutes']<=0):
            raise ValueError('固定、开收、必要休息、额外补救、机动须逐项守恒于300')
        plan=next(p for p in plans if p['day']==d['day'])
        row=dict(day=d['day'],**vals,sourceConfigSHA256=config_sha,timeBasis='occupied-wall-clock-v1')
        row['includedHostFeedbackMinutes']=sum(v['minutes'] for v in plan.get('lessonFeedbackCapacity',[]))
        ledger.append(row)
        if vals['repairReserveMinutes']>0:
            event=next(e for e in plan['events'] if e['eventId']==f'R5:DAY:{d["day"]:02d}:REPAIR')
            slots.append(dict(budgetSlotId=event['eventId'],day=d['day'],minutes=vals['repairReserveMinutes'],
                budgetClass='repairReserveMinutes',sourceConfigSHA256=config_sha,includedInFixedMinutes=False,
                budgetSource=dict(file='方案/30天任务配置.json',jsonPointer=f'/days/{i}/repairReserveMinutes'),
                defaultPlacement='explicit-occupied-event',defaultOccupiedMinuteRange=event['occupiedMinuteRange']))
        for j,v in enumerate(plan.get('lessonFeedbackCapacity',[])):
            slots.append(dict(budgetSlotId=v['stageId'],sourceStageId=v['stageId'],day=d['day'],minutes=v['minutes'],
                budgetClass='included-host-feedback',sourceConfigSHA256=config_sha,includedInFixedMinutes=True,
                eligibleHostActivityId=v['activityId'],defaultPlacement='explicit-occupied-event',
                defaultOccupiedMinuteRange=v['minuteRange'],
                budgetSource=dict(file='方案/30天任务配置.json',jsonPointer=f'/days/{i}/lessonFeedbackCapacity/{j}'),
                useBoundary='原宿主真实短错点/回补/反馈与等待；已花或已预约不得再花，不自动改为其他课公共资金'))
    registry['dayBudgetLedger']=ledger;registry['dayBudgetSlots']=slots
    registry['timeBasis']='occupied-wall-clock-v1';registry['sourceConfigSHA256']=config_sha;registry['scheduleBound']=True
    errors=check_day_budget(registry)
    if errors:raise ValueError('\n'.join(errors))
    return registry

def check_day_budget(registry,config=None,config_sha=None):
    if not _occupied_plans(registry):return _legacy_check_day_budget(registry,config,config_sha)
    errors=[];plans=_occupied_plans(registry);ledger=registry.get('dayBudgetLedger',[]);slots=registry.get('dayBudgetSlots',[])
    sig=registry.get('sourceConfigSHA256');idx=stage_index(registry)
    if not registry.get('scheduleBound') or registry.get('timeBasis')!='occupied-wall-clock-v1' or not isinstance(sig,str) or len(sig)!=64:
        errors.append('当前日表未绑定300总占用配置')
    for rows,label in ((plans,'真实顺序'),(ledger,'费用日账')):
        if len(rows)!=30 or {x.get('day') for x in rows}!=set(range(1,31)):errors.append(label+'未完整覆盖30日')
    if len(slots)!=len({s.get('budgetSlotId') for s in slots}):errors.append('同一有价容量重复登记')
    if errors:return errors
    all_seen=set();actual_covered={};locations_by_stage={}
    for p in plans:
        day=p['day'];row=next(x for x in ledger if x['day']==day);events=p.get('events',[])
        if not events or not all(minutes(e.get('minutes')) for e in events):errors.append(f'D{day}事件缺失或费用非法');continue
        if abs(sum(e['minutes'] for e in events)-300)>EPS:errors.append(f'D{day}实际顺序不守总占用300')
        vals=[row.get(k) for k in ('fixedMinutes','openingMinutes','necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes')]
        if not all(minutes(v) for v in vals) or abs(sum(vals)-300)>EPS or row.get('capacityMinutes')!=300 or row.get('sourceConfigSHA256')!=sig:
            errors.append(f'D{day}总占用日账不实');continue
        fixed=sum(a['minutes'] for a in registry['activities'] if a['day']==day)
        if abs(fixed-row['fixedMinutes'])>EPS:errors.append(f'D{day}固定活动与实际阶段账不同')
        for kind,key in [('necessary-rest','necessaryRestMinutes'),('repair-budget','repairReserveMinutes')]:
            if abs(sum(e['minutes'] for e in events if e['kind']==kind)-row[key])>EPS:errors.append(f'D{day}{kind}没有实际付费位置')
        if abs(sum(e['minutes'] for e in events if e['kind'] in ('opening','closing'))-row['openingMinutes'])>EPS:errors.append(f'D{day}开收费用或动作漏记')
        paper_groups={}
        clock=0
        for order,e in enumerate(events):
            eid=e.get('eventId')
            if not eid or eid in all_seen:errors.append('占用事件身份重复或缺失')
            all_seen.add(eid)
            if e.get('occupiedMinuteRange')!=[clock,clock+e['minutes']]:errors.append('实际时段未连续覆盖本日')
            clock+=e['minutes']
            sid=e.get('stageId')
            if sid:
                if sid not in idx or idx[sid][0]['day']!=day or abs(idx[sid][1]['minutes']-e['minutes'])>EPS:errors.append('真实阶段身份/日期/费用不符:'+str(sid))
                actual_covered[sid]=actual_covered.get(sid,0)+1;locations_by_stage[sid]=(day,order,e['occupiedMinuteRange'])
            if e['kind']=='paper-timed':paper_groups.setdefault(e['groupId'],{})['timed']=(order,e)
            if e['kind']=='paper-continuation':paper_groups.setdefault(e['groupId'],{})['continuation']=(order,e)
        for gid,parts in paper_groups.items():
            group=next((g for g in registry.get('timedGroups',[]) if g['groupId']==gid),{})
            if set(parts)!=set(('timed','continuation')) or not group:errors.append('整卷未有两真实计时阶段');continue
            ti,t=parts['timed'];ci,c=parts['continuation'];alloc=t.get('costOwnerAllocations',[])
            expected={s['stageId']:s['minutes'] for a in registry['activities'] if a['activityId'] in group['activityIds'] for s in a['stages']}
            if (t['minutes']!=180 or c['minutes']!=group['unpromptedContinuationReserveMinutes'] or
                len(alloc)!=len(expected) or {v['stageId']:v['minutes'] for v in alloc}!=expected or
                abs(sum(expected.values())-t['minutes']-c['minutes'])>EPS):errors.append('整卷180/续做与原问费用归属不一致')
            middle=events[ti+1:ci]
            if (ci<=ti or any(e['kind']!='necessary-rest' for e in middle) or
                sum(e['minutes'] for e in middle)<group.get('postTimedRestMinutes',10)):errors.append('整卷180后没有计入必要休息，或间隙泄入教学')
            for sid in expected:actual_covered[sid]=actual_covered.get(sid,0)+1;locations_by_stage[sid]=(day,ci,c['occupiedMinuteRange'])
    if set(actual_covered)!=set(idx) or any(v!=1 for v in actual_covered.values()):errors.append('某真实阶段遗漏/重复或整卷费用重复加总')
    for sid,(a,s) in idx.items():
        for req in s.get('prerequisites',[]):
            prev=req.get('stageId');p0=locations_by_stage.get(prev);p1=locations_by_stage.get(sid)
            if not p0 or not p1 or p1[0]-p0[0]<req.get('minGapDays',0) or (p0[0]==p1[0] and p0[2][1]>p1[2][0]):errors.append('实际日内先后/延迟间隔不满足:'+sid)
    for slot in slots:
        day=slot.get('day');p=next((p for p in plans if p['day']==day),{});event=next((e for e in p.get('events',[]) if e['eventId']==slot.get('budgetSlotId')),None)
        if not event or not minutes(slot.get('minutes')) or slot['minutes']<=0 or event['minutes']!=slot['minutes'] or slot.get('sourceConfigSHA256')!=sig:errors.append('有价槽缺真实单一事件/费用')
        if slot.get('budgetClass')=='included-host-feedback':
            a,s=idx.get(slot.get('sourceStageId'),({},{}))
            if (a.get('activityId')!=slot.get('eligibleHostActivityId') or s.get('scopeIds') or s.get('learningTaskIds') or
                s.get('minutes')!=slot.get('minutes') or not slot.get('includedInFixedMinutes')):errors.append('宿主反馈槽冒领真实题目或二次加费')
        elif slot.get('budgetClass')!='repairReserveMinutes' or slot.get('includedInFixedMinutes'):errors.append('额外补救槽身份不实')
    if config_sha is not None and sig!=config_sha:errors.append('配置字节签名不一致')
    if config is not None:
        if config.get('timeBasis')!='occupied-wall-clock-v1':errors.append('配置仍把300写为纯学习净时长')
        for row in ledger:
            d=next((d for d in config.get('days',[]) if d.get('day')==row['day']),{})
            if any(d.get(k)!=row[k] for k in ('fixedMinutes','openingMinutes','necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes','capacityMinutes')):errors.append('配置与逐项费用不一致')
    return list(dict.fromkeys(errors))

def canonical_schedule(registry):
    if not _occupied_plans(registry):return _legacy_canonical_schedule(registry)
    slots={s['budgetSlotId'] for s in registry.get('dayBudgetSlots',[])};days={}
    for p in registry['occupiedDayPlans']:
        events=[]
        for e in p['events']:
            kind=e['kind'] if e['kind'] in ('opening','closing','necessary-rest','repair-budget','paper-timed','paper-continuation') else 'fixed'
            if e['eventId'] in slots:kind='repair-budget'
            event=dict(eventId=e['eventId'],kind=kind,minutes=e['minutes'])
            if e['kind']=='paper-timed':event['costOwnerStageIds']=[v['stageId'] for v in e['costOwnerAllocations']];event['groupId']=e['groupId']
            if e['kind']=='paper-continuation':event['groupId']=e['groupId']
            events.append(event)
        days[str(p['day'])]=events
    return days

def _occupied_target(events,stage_id):
    direct=next((e for e in events if e['eventId']==stage_id),None)
    if direct:return direct
    timed=next((e for e in events if stage_id in e.get('costOwnerStageIds',[])),None)
    return next((e for e in events if e.get('groupId')==timed['groupId'] and e['kind']=='paper-continuation'),None) if timed else None

def apply_ordinary_budget_allocations(registry,runtime,schedule):
    schedule=copy.deepcopy(schedule);errors=[];index=stage_index(registry)
    for rid,rec in runtime.get('ordinaryBudgetAllocations',{}).items():
        review=rec.get('review',{})
        if (review.get('reviewId')!=rid or rec.get('reviewSHA256')!=object_sha(review) or review.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or not review.get('reviewerEvidence') or not review.get('downstreamAndRestReview')):
            errors.append('普通实耗置换未绑定当前可信审单');continue
        day=review.get('day');events=schedule.get(str(day),[]);source=next((x for x in events if x['eventId']==review.get('budgetSlotId')),None)
        if not source or source.get('kind')!='repair-budget':errors.append('真实支付来源不是已审的本日有价槽');continue
        amount=0
        for a in review.get('allocations',[]):
            sid=a.get('stageId');value=a.get('additionalMinutes');target=_occupied_target(events,sid)
            if sid not in index or index[sid][0]['day']!=day or not target or not minutes(value) or value<=0 or not a.get('concreteWork'):
                errors.append('实耗置换目标/日号/动作/分钟不实');continue
            target['minutes']+=value;amount+=value
        source['minutes']-=amount
        if source['minutes'] < -EPS:errors.append('实耗与重做超过同一实际容量')
    return schedule,errors

def locations(schedule):
    out=_legacy_locations(schedule)
    for day,events in schedule.items():
        for e in events:
            if e.get('costOwnerStageIds'):
                final=next((i for i,z in enumerate(events) if z.get('groupId')==e.get('groupId') and z['kind']=='paper-continuation'),None)
                if final is not None:
                    for sid in e['costOwnerStageIds']:out[sid]=(int(day),final)
    return out

def slot_index(registry,origin_id):
    out=_legacy_slot_index(registry,origin_id);origin=stage_index(registry).get(origin_id,({},{}))[0]
    return {sid:s for sid,s in out.items() if s.get('budgetClass')!='included-host-feedback' or s.get('eligibleHostActivityId')==origin.get('activityId')}

def allocate_reviewed_ordinary_time(registry,runtime,review_id):
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    source=next((s for s in registry.get('dayBudgetSlots',[]) if s['budgetSlotId']==review.get('budgetSlotId')),{});idx=stage_index(registry)
    if source.get('budgetClass')=='included-host-feedback':
        if any(idx.get(x.get('stageId'),({},{}))[0].get('activityId')!=source.get('eligibleHostActivityId') for x in review.get('allocations',[])):
            raise ValueError('本课反馈容量不得未经实际改用途自动挪给别课')
        sid=source['sourceStageId'];base=runtime.get('stageSpentNetMinutes',{}).get(sid,0)
        if base and not runtime.get('stageTimingEvidence',{}).get(sid):raise ValueError('宿主容量已用缺计时，不能按零挪走')
        used=runtime.get('budgetSlotSpentNetMinutes',{}).get(sid,0);reserved=sum(runtime.get('continuationSlotReservations',{}).get(sid,{}).values())
        if base+used+reserved+ordinary_slot_committed(runtime,sid)+sum(x.get('additionalMinutes',0) for x in review.get('allocations',[]))>source['minutes']+EPS:
            raise ValueError('宿主反馈已用/预约与新增支付重复超过原额度')
    # 原有有价审单/CAS/时钟/完整运行日账检查全保留；构建器只把原直接事件查找换为统一纸卷映射。
    return _legacy_allocate_reviewed_ordinary_time(registry,runtime,review_id)


"""局部回补只绑定本次CID的局部稿，不改签原整目标稿；时间仍来自既有chunk。"""
def recovery_consumers(registry,runtime,origin_id):
    """原整稿已真实冻结时，保该旧稿节点，阻断其核答后继；不强迫重冻原稿。"""
    consumers=consumers_of(registry,origin_id);idx=stage_index(registry)
    for sid in list(consumers):
        stage=idx.get(sid,({},{}))[1];done=runtime.get('completedStages',{}).get(sid,{})
        frozen=runtime.get('frozenDrafts',{}).get(sid,{})
        binding=frozen.get('taskBinding',{})
        if (stage.get('kind')=='freeze-draft' and done.get('complete') is True and done.get('formal') is True and
            done.get('actualEvidence') and frozen.get('frozen') and frozen.get('submittedAsFinal') and
            binding.get('writeStageId')==origin_id and binding.get('freezeStageId')==sid and
            binding.get('freezeMilestoneId')==sid and binding.get('attemptId') and
            callable(globals().get('validate_registered_frozen_draft')) and
            not validate_registered_frozen_draft(registry,runtime,origin_id,sid)):
            consumers.remove(sid);consumers.update(consumers_of(registry,sid))
    return consumers

def check_continuation_local_draft(registry,runtime,material,final_submission_check,allow_closed=False):
    need=material.get('requiredContinuationDraftBinding')
    if not need:return []
    key=need.get('freezeMilestoneId');draft=runtime.get('frozenDrafts',{}).get(key,{})
    binding=draft.get('continuationBinding',{});cid=binding.get('continuationId')
    rec=runtime.get('continuations',{}).get(cid,{})
    errors=final_submission_check(draft)
    if (need.get('version')!=1 or not cid or rec.get('status') not in (('open','closed') if allow_closed else ('open',)) or
        rec.get('proposal',{}).get('originStageId')!=need.get('originWriteStageId') or
        binding.get('originWriteStageId')!=need.get('originWriteStageId') or
        binding.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
        binding.get('freezeMilestoneId')!=key or binding.get('studentMaterialId')!=need.get('studentMaterialId') or
        binding.get('outputKeys')!=need.get('outputKeys')):
        errors.append('局部回补稿未绑定本次续接、原断点和准确局部输出')
    actions={a['actionId']:a for a in rec.get('proposal',{}).get('unfinishedActions',[])}
    writes=[c for f in rec.get('fragments',[]) for c in f['chunks'] if actions[c['actionId']].get('materialId')==need.get('studentMaterialId')]
    proof=rec.get('chunkCompletionEvidence',{}).get(writes[-1]['chunkId'],{}) if writes else {}
    if (not writes or any(not chunk_done(rec,c) for c in writes) or
        binding.get('writingChunkIds')!=[c['chunkId'] for c in writes] or
        proof.get('draftVersionId')!=draft.get('draftVersionId') or
        proof.get('draftContentSHA256')!=draft.get('draftContentSHA256')):
        errors.append('局部原稿未与本次实际写作/保存边界相同，不能借旧整题稿')
    return list(dict.fromkeys(errors))

_legacy_assessment_submission_readiness=assessment_submission_readiness
def assessment_submission_readiness(registry,runtime,request,execution,final_submission_check):
    material=next((m for m in registry.get('materials',[]) if m['materialId']==request.get('materialId')),{});need=material.get('requiredContinuationDraftBinding')
    if not need:return _legacy_assessment_submission_readiness(registry,runtime,request,execution,final_submission_check)
    if not execution or check_continuation_local_draft(registry,runtime,material,final_submission_check):return None
    cid=execution['continuationId'];rec=runtime['continuations'][cid];draft=runtime['frozenDrafts'][need['freezeMilestoneId']]
    actions={a['actionId']:a for a in rec['proposal']['unfinishedActions']};chunk=next(c for f in rec['fragments'] for c in f['chunks'] if c['chunkId']==execution['chunkId'])
    if (draft['continuationBinding']['continuationId']!=cid or actions[chunk['actionId']]['materialId']!=material['materialId'] or
        execution['originStageId']!=need['originWriteStageId']):return None
    return dict(continuationId=cid,writeStageId=need['originWriteStageId'],checkStageId=material['stageId'],
        prior=dict(complete=True,formal=True,actualCompletionDay=runtime['day'],actualEvidence=dict(localFrozenDraft=need['freezeMilestoneId'],continuationId=cid,identity='本次局部核答就绪，非整目标正确')))



"""仅扩展现有可信 register：同日、已完成宿主的未用容量与本次 CID 原子守恒。
不新增时钟，不把计划余量默认当公共预算；可信教师审单仍须真实证据。
"""
_host_transfer_register = register_reviewed
_host_transfer_check_schedule = check_runtime_schedule
_host_transfer_slot_index = slot_index


def transferred_host_slot(runtime, continuation_id, origin_id, slot_id):
    rec = runtime.get('reviewedHostCapacityTransfers', {}).get(continuation_id, {})
    review = rec.get('review', {})
    return bool(rec and rec.get('reviewSHA256') == object_sha(review) and
                review.get('continuationId') == continuation_id and
                review.get('targetOriginStageId') == origin_id and
                review.get('budgetSlotId') == slot_id)


def slot_index(registry, origin_id, runtime=None, continuation_id=None):
    out = _host_transfer_slot_index(registry, origin_id)
    if not runtime or not continuation_id:
        return out
    rec = runtime.get('reviewedHostCapacityTransfers', {}).get(continuation_id, {})
    review = rec.get('review', {})
    sid = review.get('budgetSlotId')
    if transferred_host_slot(runtime, continuation_id, origin_id, sid):
        source = next((s for s in registry.get('dayBudgetSlots', []) if s['budgetSlotId'] == sid), None)
        if source:
            out[sid] = dict(source, minutes=review['minutes'], sameDayTransferFor=continuation_id)
    return out


def _host_transfer_review(registry, runtime, continuation_id):
    review = runtime.get('sameDayHostCapacityReviews', {}).get(continuation_id, {})
    p = runtime.get('continuationReviews', {}).get(continuation_id, {}).get('proposal', {})
    source = next((s for s in registry.get('dayBudgetSlots', []) if s['budgetSlotId'] == review.get('budgetSlotId')), {})
    idx = stage_index(registry); origin = p.get('originStageId'); errors = []
    if (review.get('continuationId') != continuation_id or review.get('targetOriginStageId') != origin or
            review.get('sourceConfigSHA256') != registry.get('sourceConfigSHA256') or
            review.get('runtimeRecoveryRevision') != runtime.get('recoveryRevision', 0) or
            not review.get('reviewerEvidence') or not review.get('downstreamAndRestReview') or
            not review.get('sourceNoUnresolvedQuestionsEvidence') or not review.get('sourceUnusedEvidence')):
        errors.append('同日转配须本次真实断点、配置和运行版本的可信审单及原宿主问答已结束依据')
    day = runtime.get('day'); amount = review.get('minutes'); sid = source.get('budgetSlotId')
    # 本轮只有这两工具的全部实际局部任务与冻结稿已独立核验。
    # 其他宿主可能还含 originalSubmission，不得只靠 learningTasks 子集释放容量。
    if source.get('eligibleHostActivityId') not in {'TOOL:T05.base:open-domain', 'TOOL:T07.conditional'}:
        raise ValueError('当前同日转配仅开放已核完整任务的开域与条件概率工具；其他宿主未获来源覆盖批准')
    if (source.get('budgetClass') != 'included-host-feedback' or source.get('day') != day or
            review.get('day') != day or idx.get(origin, ({}, {}))[0].get('day') != day or
            source.get('eligibleHostActivityId') != review.get('sourceActivityId') or
            source.get('eligibleHostActivityId') == idx.get(origin, ({}, {}))[0].get('activityId') or
            not minutes(amount) or amount <= 0 or amount > source.get('minutes', 0) + EPS):
        errors.append('只准同日明确两宿主之间正额转配，不能跨日或扩充来源')
    selected = p.get('slots', [])
    if (len(selected) != 1 or selected[0].get('budgetSlotId') != sid or
            selected[0].get('day') != day or selected[0].get('minutes') != amount):
        errors.append('这次转配必须准确支付唯一已审片段；不能附带其他用途')
    errors += check_clock(runtime)
    try:
        available = occupied_remaining_now(runtime)
        if not minutes(amount) or available + EPS < amount:
            errors.append('实际课堂总占用剩余不能支付这次转配')
    except ValueError as exc:
        errors.append(str(exc))
    if sid in runtime.get('completedStages', {}) or sid in runtime.get('startedStages', []):
        errors.append('来源反馈已经开始或完成，不能把已走动作冒未用')
    if (runtime.get('stageSpentNetMinutes', {}).get(sid, 0) != 0 or
            runtime.get('budgetSlotSpentNetMinutes', {}).get(sid, 0) != 0 or
            any(runtime.get('continuationSlotReservations', {}).get(sid, {}).values()) or
            ordinary_slot_committed(runtime, sid) != 0):
        errors.append('来源已花或已预约；本路径只转完整未用额度，不能复用')
    if any(v.get('review', {}).get('budgetSlotId') == sid for v in runtime.get('reviewedHostCapacityTransfers', {}).values()):
        errors.append('该宿主容量已经转配，不能重复授权')
    source_stages = {s['stageId']: s for a in registry.get('activities', []) if a['activityId'] == source.get('eligibleHostActivityId')
                     for s in a['stages'] if s['stageId'] != sid and s.get('requiredForCompletion', True)}
    completion = runtime.get('completedStages', {})
    supplied = review.get('sourceCompletedStageSHA256', {})
    if not source_stages or set(supplied) != set(source_stages):
        errors.append('来源必须逐个核全宿主必要讲、写、核，不能只取最后阶段')
    for stage_id in source_stages:
        done = completion.get(stage_id, {})
        if (done.get('complete') is not True or done.get('formal') is not True or
                done.get('actualCompletionDay') != day or not done.get('actualEvidence') or
                supplied.get(stage_id) != object_sha(done)):
            errors.append('来源仍有未实际完成或未绑定证据的必要阶段：' + stage_id)
        failure = runtime.get('recoveryFailures', {}).get(stage_id, {})
        if failure and failure.get('resolved') is not True:
            errors.append('来源仍有未解决断点，不得挪走其回补')
    tasks = [t for t in registry.get('learningTasks', []) if t.get('writeStageId') in source_stages]
    expected = {o for t in tasks for o in t.get('outputKeys', [])}
    checks = review.get('sourceOutputChecks', [])
    if len(checks) != len(expected) or {c.get('outputKey') for c in checks} != expected:
        errors.append('原宿主全部真实输出须有逐项数学核答，不凭完成标签释放')
    for task in tasks:
        frozen = runtime.get('frozenDrafts', {}).get(task.get('freezeMilestoneId'), {})
        binding = frozen.get('taskBinding', {})
        validator = globals().get('validate_registered_frozen_draft')
        if not callable(validator):
            errors.append('来源原稿缺可信代码的完整身份核验器，不能按标签释放容量')
        else:
            errors += validator(registry, runtime, task['writeStageId'], task['freezeMilestoneId'], expected_task_id=task['taskId'])
        if (not frozen.get('frozen') or not frozen.get('submittedAsFinal') or
                binding.get('learningTaskId') != task.get('taskId') or not binding.get('attemptId')):
            errors.append('来源工具缺本次真实冻结稿身份')
        for c in [z for z in checks if z.get('outputKey') in task.get('outputKeys', [])]:
            if (c.get('status') != 'correct' or not c.get('mathematicalReason') or not c.get('draftEvidence') or
                    c.get('draftVersionId') != frozen.get('draftVersionId') or
                    c.get('draftContentSHA256') != frozen.get('draftContentSHA256')):
                errors.append('来源输出未核正确或借用另一稿，不得释放反馈额度')
    target = idx.get(origin, ({}, {}))[1]
    ready = dict(completion, **runtime.get('recoveredStageReadiness', {}))
    for req in target.get('prerequisites', []):
        previous = req.get('stageId'); done = ready.get(previous, {})
        if (not done.get('complete') or not done.get('formal') or not done.get('actualEvidence') or
                not day_number(done.get('actualCompletionDay')) or
                day - done['actualCompletionDay'] < req.get('minGapDays', 0)):
            errors.append('目标的实际前置尚未成立，不能拿转配绕过：' + str(previous))
    if errors:
        raise ValueError('\n'.join(dict.fromkeys(errors)))
    return copy.deepcopy(review), dict(completedStages={k: copy.deepcopy(completion[k]) for k in source_stages},
        frozenDrafts={t['freezeMilestoneId']: copy.deepcopy(runtime['frozenDrafts'][t['freezeMilestoneId']]) for t in tasks},
        occupiedClock=copy.deepcopy(runtime['occupiedClock']), sourceUnspentMinutes=source['minutes'])


def register_reviewed(registry, runtime, continuation_id):
    if continuation_id not in runtime.get('sameDayHostCapacityReviews', {}):
        return _host_transfer_register(registry, runtime, continuation_id)
    review, snapshot = _host_transfer_review(registry, runtime, continuation_id)
    new = copy.deepcopy(runtime)
    new.setdefault('reviewedHostCapacityTransfers', {})[continuation_id] = dict(review=review,
        reviewSHA256=object_sha(review), admissionSnapshot=snapshot, admissionSnapshotSHA256=object_sha(snapshot),
        identity='same-day-actual-unused-host-to-this-continuation-only')
    # 只在原 register 返回且外层同锁 CAS 成功时持久写入，任何失败不释放来源或预约目标。
    return _host_transfer_register(registry, new, continuation_id)


def check_runtime_schedule(registry, runtime):
    errors = _host_transfer_check_schedule(registry, runtime)
    for cid, rec in runtime.get('reviewedHostCapacityTransfers', {}).items():
        review = rec.get('review', {}); snapshot = rec.get('admissionSnapshot', {})
        if (rec.get('reviewSHA256') != object_sha(review) or rec.get('admissionSnapshotSHA256') != object_sha(snapshot) or
                review.get('sourceConfigSHA256') != registry.get('sourceConfigSHA256') or
                review.get('continuationId') != cid or not snapshot.get('occupiedClock') or
                not review.get('reviewerEvidence')):
            errors.append('同日转配历史签名、配置或实际准入快照损坏')
        p = runtime.get('continuations', {}).get(cid, {}).get('proposal',
                runtime.get('continuationReviews', {}).get(cid, {}).get('proposal', {}))
        if (p.get('originStageId') != review.get('targetOriginStageId') or len(p.get('slots', [])) != 1 or
                p['slots'][0].get('budgetSlotId') != review.get('budgetSlotId') or
                p['slots'][0].get('minutes') != review.get('minutes')):
            errors.append('转配额度未与本次唯一实际来源/目标片段绑定')
    return list(dict.fromkeys(errors))


"""现有补救生命周期绑定同一占用时钟；等待收费但不冒净学习，局部关闭重查本CID稿。"""
_clock_bound_begin_execution=begin_execution
_clock_bound_finish_execution=finish_execution
_local_bound_close_reviewed=close_reviewed


def begin_execution(registry,runtime,request,gate_check):
    if runtime.get('timeBasis')=='occupied-wall-clock-v1':
        problems=check_clock(runtime)
        if problems:raise ValueError('\n'.join(problems))
    new=_clock_bound_begin_execution(registry,runtime,request,gate_check)
    if runtime.get('timeBasis')=='occupied-wall-clock-v1':
        clock=runtime['occupiedClock']
        new['recoveryActiveExecution']['occupiedClockStart']=dict(day=runtime['day'],sequence=clock['sequence'],
            occupiedMinutes=clock['occupiedMinutes'],lastObservedAtUTC=clock['lastObservedAtUTC'],
            evidence='本次begin同锁保存已有总占用时钟位置；后续只沿该时间链取实耗')
    return new


def finish_execution(registry,runtime,timing,checkpoint):
    if runtime.get('timeBasis')!='occupied-wall-clock-v1':
        return _clock_bound_finish_execution(registry,runtime,timing,checkpoint)
    problems=check_clock(runtime,allow_overrun=True)
    active=runtime.get('recoveryActiveExecution',{});start=active.get('occupiedClockStart',{});clock=runtime.get('occupiedClock',{})
    if (not start or start.get('day')!=runtime.get('day') or not isinstance(start.get('sequence'),int) or
            start['sequence']>clock.get('sequence',-1)):
        problems.append('有价动作没有本次实际begin时钟，不能按请求数字扣时')
    if problems:raise ValueError('\n'.join(problems))
    observed=[v for v in clock['observations'] if v['sequence']>start['sequence']]
    occupied=sum(v['elapsedMinutes'] for v in observed);work=sum(v['elapsedMinutes'] for v in observed if v['phase']=='work')
    if (occupied<=EPS or abs(clock['occupiedMinutes']-start['occupiedMinutes']-occupied)>EPS or
            not observed or _utc(observed[0]['fromUTC'])<_utc(start['lastObservedAtUTC'])):
        raise ValueError('本次有价动作没有新增且连续的真实占用观察；零推进不得报已花')
    actual=copy.deepcopy(timing);actual['suppliedTimingClaim']=copy.deepcopy(timing)
    actual.update(actualNetMinutes=occupied,actualOccupiedMinutes=occupied,actualLearningMinutes=work,
        actualNetMinutesMeaning='legacy-fee-key:本次总占用；净学习另见actualLearningMinutes',
        clockObservationIds=[v['observationId'] for v in observed],clockStart=copy.deepcopy(start),
        clockEnd=dict(sequence=clock['sequence'],lastObservedAtUTC=clock['lastObservedAtUTC'],occupiedMinutes=clock['occupiedMinutes']),
        actualTimerEvidence=dict(source='occupiedClock',observations=[copy.deepcopy(v) for v in observed]))
    actual.setdefault('timingObservationId',active.get('chunkId','')+':CLOCK:'+str(start['sequence'])+'-'+str(clock['sequence']))
    cp=copy.deepcopy(checkpoint);old=runtime.get('checkpoint',{})
    actual['suppliedCheckpointTime']={k:checkpoint.get(k) for k in ('usedNetMinutes','usedOccupiedMinutes')}
    cp['usedNetMinutes']=old.get('usedNetMinutes',0)+work
    cp['usedOccupiedMinutes']=old.get('usedOccupiedMinutes',old.get('usedNetMinutes',0))+occupied
    # 超预约由原保全/清债路径真实记录；不让错误少报阻止保存已发生的时间。
    return _clock_bound_finish_execution(registry,runtime,actual,cp)


def close_reviewed(registry,runtime,continuation_id,round_feedback_validator=None,final_submission_check=None):
    record=runtime.get('continuations',{}).get(continuation_id,{})
    action_mids={a.get('materialId') for a in record.get('proposal',{}).get('unfinishedActions',[])}
    needs=[m for m in registry.get('materials',[]) if m['materialId'] in action_mids and m.get('requiredContinuationDraftBinding')]
    if needs:
        if final_submission_check is None:raise ValueError('局部回补关闭须再次校验实际最终提交，不能只凭稿ID真值')
        review=runtime.get('continuationCompletionReviews',{}).get(continuation_id,{})
        reference=review.get('actualRecoveryDraft',{});problems=[]
        unique_drafts={(m['requiredContinuationDraftBinding'].get('originWriteStageId'),
                        m['requiredContinuationDraftBinding'].get('freezeMilestoneId'),
                        m['requiredContinuationDraftBinding'].get('studentMaterialId'),
                        tuple(m['requiredContinuationDraftBinding'].get('outputKeys',[]))) for m in needs}
        if len(unique_drafts)!=1:problems.append('本局部关闭缺唯一准确新稿绑定；不同原断点/冻结键/净题/输出不能混作同稿')
        for material in needs:
            need=material['requiredContinuationDraftBinding'];key=need['freezeMilestoneId'];draft=runtime.get('frozenDrafts',{}).get(key,{})
            problems+=check_continuation_local_draft(registry,runtime,material,final_submission_check)
            if (draft.get('continuationBinding',{}).get('continuationId')!=continuation_id or
                    reference.get('key')!=key or reference.get('version')!=draft.get('draftVersionId') or
                    reference.get('draftContentSHA256')!=draft.get('draftContentSHA256') or
                    reference.get('sourceMessageId')!=draft.get('studentMessage',{}).get('messageId')):
                problems.append('关闭审单没有准确指向本CID新局部稿的版本、内容和真实消息；原整稿不能顶替')
        if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    return _local_bound_close_reviewed(registry,runtime,continuation_id,round_feedback_validator)


"""已完成混合卷之后另做受助完整重建；保旧卷事实，不倒填旧CHECK或授整组结果。"""
_post_recovery_consumers = recovery_consumers
_post_register_reviewed = register_reviewed
_post_close_reviewed = close_reviewed
_post_check_runtime_schedule = check_runtime_schedule


def post_recovery_context(registry, runtime, origin_id):
    matches=[c for c in runtime.get('postAssessmentRecoveryContexts',{}).values() if c.get('originStageId')==origin_id]
    if len(matches)!=1:return None
    context=matches[0]
    spec=next((s for s in registry.get('postAssessmentRecoverySpecs',[]) if s.get('taskId')==context.get('taskId')),None)
    if (not spec or context.get('specSHA256')!=object_sha(spec) or
            context.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256')):return None
    return context


def validate_post_recovery_context(registry,runtime,origin_id):
    context=post_recovery_context(registry,runtime,origin_id)
    if not context:return ['后置恢复缺当前已审独立任务与真实源稿上下文']
    snapshot=context.get('sourceSnapshot',{});errors=[]
    if (context.get('sourceSnapshotSHA256')!=object_sha(snapshot) or
            context.get('sourceReviewSHA256')!=object_sha(context.get('sourceReview',{}))):
        errors.append('后置恢复源稿快照或逐输出审单签名失配')
    for name in ('completedStages','frozenDrafts','activeAttempts','assessmentSessions','stageSpentNetMinutes','stageTimingEvidence'):
        for key,value in snapshot.get(name,{}).items():
            if runtime.get(name,{}).get(key)!=value:errors.append('后置恢复不得改写已发生的混合卷记录：'+name+':'+key)
    if (not snapshot.get('completedStages') or not snapshot.get('frozenDrafts') or
            not snapshot.get('assessmentSessions') or not context.get('sourceReview')):
        errors.append('后置恢复缺实际源完整稿、核答、尝试和逐输出错误依据')
    return list(dict.fromkeys(errors))


def recovery_consumers(registry,runtime,origin_id):
    context=post_recovery_context(registry,runtime,origin_id)
    if context is None:return _post_recovery_consumers(registry,runtime,origin_id)
    # 已发生的核答保签名，不倒排；任何尚未实际完成的直接后继仍照常阻断。
    old=context.get('sourceSnapshot',{}).get('completedStages',{})
    return {sid for sid in consumers_of(registry,origin_id) if sid not in old or runtime.get('completedStages',{}).get(sid)!=old[sid]}


def register_reviewed(registry,runtime,continuation_id):
    p=runtime.get('continuationReviews',{}).get(continuation_id,{}).get('proposal',{})
    task_id=p.get('postAssessmentRecoveryTaskId')
    context=post_recovery_context(registry,runtime,p.get('originStageId'))
    if task_id or context:
        problems=validate_post_recovery_context(registry,runtime,p.get('originStageId'))
        if (not context or context.get('continuationId')!=continuation_id or context.get('taskId')!=task_id or
                p.get('evidenceIdentity')!='assisted-complete-rebuild'):
            problems.append('后置恢复必须绑定本次独立CID与受助重建身份')
        spec=next((s for s in registry.get('postAssessmentRecoverySpecs',[]) if s.get('taskId')==task_id),{})
        if (p.get('unfinishedActions')!=spec.get('actions') or len(p.get('slots',[]))!=1 or
                p['slots'][0].get('budgetSlotId')!=spec.get('budgetSlotId') or
                p['slots'][0].get('day')!=spec.get('day') or p['slots'][0].get('minutes')!=spec.get('minutes') or
                p['slots'][0].get('beforeEventId')!=spec.get('beforeEventId')):
            problems.append('后置恢复必须完整支付已审25分钟及真实末日额外槽，不换为旧C1阶段费用')
        if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    return _post_register_reviewed(registry,runtime,continuation_id)


def store_recovery_readiness(registry,runtime,continuation_id,origin_id,ready):
    """普通续接保持旧语义；后置整问只另记这一scope，不写C1全组就绪。"""
    rec=runtime['continuations'][continuation_id]
    if not rec['proposal'].get('postAssessmentRecoveryTaskId'):
        runtime.setdefault('recoveredStageReadiness',{})[origin_id]=ready
        return
    context=post_recovery_context(registry,runtime,origin_id)
    problems=validate_post_recovery_context(registry,runtime,origin_id)
    spec=next((s for s in registry.get('postAssessmentRecoverySpecs',[]) if s.get('taskId')==context.get('taskId')),{}) if context else {}
    draft=runtime.get('frozenDrafts',{}).get(spec.get('localDraftMilestoneId'),{})
    if (not context or set(ready['actualEvidence'].get('actualReturnedOutputs',[]))!=set(spec.get('outputKeys',[])) or
            draft.get('continuationBinding',{}).get('continuationId')!=continuation_id):
        problems.append('后置整问结果缺本CID完整新稿或未核全本原问全部输出')
    if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    runtime.setdefault('postAssessmentRecoveryReadiness',{})[continuation_id]=ready
    runtime.setdefault('postAssessmentRecoveryResults',{})[continuation_id]=dict(
        taskId=spec['taskId'],scopeId=spec['scopeId'],outputKeys=spec['outputKeys'],
        evidenceIdentity='assisted-complete-rebuild',actualCompletionDay=runtime['day'],
        sourceSnapshotSHA256=context['sourceSnapshotSHA256'],newDraftVersionId=draft['draftVersionId'],
        newDraftContentSHA256=draft['draftContentSHA256'],helpLevel='guided',
        independentCredit=False,retentionCredit=False,transferCredit=False,wholeMixedGroupCredit=False,
        actualEvidence=copy.deepcopy(ready['actualEvidence']))
    # 整问重建是D30独立片段；结束后回准备前真实停点，不把旧C1当仍待写的当前课。
    runtime.setdefault('postAssessmentRecoveryStops',{})[continuation_id]=dict(
        day=runtime['day'],completedContinuationId=continuation_id,unfinishedActions=[],
        restoredCurrentStageId=context.get('priorCurrentStageId'),restoredCurrentEventId=context.get('priorCurrentEventId'),
        actualRecoveryDraft=copy.deepcopy(ready['actualEvidence']['actualRecoveryDraft']),
        usedLearningMinutes=runtime.get('checkpoint',{}).get('usedNetMinutes'),
        usedOccupiedMinutes=runtime.get('checkpoint',{}).get('usedOccupiedMinutes'),
        clockSequence=runtime.get('occupiedClock',{}).get('sequence'),
        clockOccupiedMinutes=runtime.get('occupiedClock',{}).get('occupiedMinutes'),
        identity='completed-assisted-rebuild-returned-to-real-day-stop')
    runtime['currentStageId']=context['priorCurrentStageId']
    if context.get('priorCheckpoint') is None:runtime.pop('checkpoint',None)
    else:runtime['checkpoint']=copy.deepcopy(context['priorCheckpoint'])
    if context.get('priorRecoveryCursor') is None:runtime.pop('recoveryCursor',None)
    else:runtime['recoveryCursor']=copy.deepcopy(context['priorRecoveryCursor'])


def check_runtime_schedule(registry,runtime):
    errors=_post_check_runtime_schedule(registry,runtime)
    for cid,context in runtime.get('postAssessmentRecoveryContexts',{}).items():
        errors+=validate_post_recovery_context(registry,runtime,context.get('originStageId'))
        rec=runtime.get('continuations',{}).get(cid,{})
        if rec.get('status')=='closed':
            result=runtime.get('postAssessmentRecoveryResults',{}).get(cid,{})
            spec=next((s for s in registry.get('postAssessmentRecoverySpecs',[]) if s.get('taskId')==context.get('taskId')), {})
            validator=globals().get('validate_closed_post_recovery_draft')
            if not callable(validator):errors.append('后置恢复关闭后缺新稿的可信持久读回核验器')
            else:errors+=validator(registry,runtime,spec,cid)
            if (result.get('evidenceIdentity')!='assisted-complete-rebuild' or result.get('scopeId')!=spec.get('scopeId') or
                    result.get('outputKeys')!=spec.get('outputKeys') or result.get('actualEvidence')!=rec.get('completionEvidence') or
                    any(result.get(k) is not False for k in ('independentCredit','retentionCredit','transferCredit','wholeMixedGroupCredit')) or
                    runtime.get('recoveredStageReadiness',{}).get(context['originStageId'])!=context.get('priorRecoveredReadiness')):
                errors.append('后置恢复不得授独立/保持/迁移或改签旧C1整组就绪')
            stop=runtime.get('postAssessmentRecoveryStops',{}).get(cid,{})
            if (stop.get('completedContinuationId')!=cid or stop.get('unfinishedActions')!=[] or
                    stop.get('restoredCurrentStageId')!=context.get('priorCurrentStageId') or
                    stop.get('restoredCurrentEventId')!=context.get('priorCurrentEventId') or
                    stop.get('actualRecoveryDraft')!=rec.get('completionEvidence',{}).get('actualRecoveryDraft')):
                errors.append('后置整问结束没有保完成记录及准备前可信D30停点')
    return list(dict.fromkeys(errors))


def close_reviewed(registry,runtime,continuation_id,round_feedback_validator=None,final_submission_check=None):
    rec=runtime.get('continuations',{}).get(continuation_id,{})
    if rec.get('proposal',{}).get('postAssessmentRecoveryTaskId'):
        problems=validate_post_recovery_context(registry,runtime,rec['proposal']['originStageId'])
        if problems:raise ValueError('\n'.join(problems))
    return _post_close_reviewed(registry,runtime,continuation_id,round_feedback_validator,final_submission_check)

