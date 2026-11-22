"""实际 R5 时钟和隔离 Git 投递的发送闸门授时复测。"""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

import 保存与日志读回复验 as fixture
import 普通日续时宿主接线 as adapter


NOW = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
BODY = '仓外投递测试正文。'
DRAFT = '发送闸门/会话/草稿/第01天/授时测试.md'
B2 = 'R5-FIRST:B2#ROUND#GUIDED-WRITE'


def timestamp(minutes=0, seconds=0):
    return (NOW + timedelta(minutes=minutes, seconds=seconds)).isoformat()


def clock_setup(source, root, helper, patch_file):
    gate = fixture.install(source, root, helper, patch_file)
    execution = Path(fixture.RUNTIME).parent
    for path in (source / execution).glob('*.py'):
        shutil.copyfile(path, root / execution / path.name)
    for name in (gate.REGISTRY, gate.RUNTIME, '方案/30天任务配置.json'):
        shutil.copyfile(source / name, root / name)
    original_gate = gate.class_gate()
    rt = original_gate.recovery
    assert rt._course_day_continuation_installed
    assert rt.user_overtime_grant_minutes.__module__ == 'course_day_continuation'
    real_remaining = rt.occupied_remaining_now
    wall = [NOW]

    def remaining(runtime, observed_at_utc=None):
        return real_remaining(runtime, observed_at_utc or wall[0].isoformat())

    rt.occupied_remaining_now = remaining
    return gate, original_gate, wall


def build_runtime(g, sealed, reg):
    rt = g.recovery
    opening = dict(sourceConfigSHA256=reg['sourceConfigSHA256'], previousClosedSHA256=sealed['occupiedClock']['closedSHA256'],
                   pendingWorkCarried=sealed['occupiedClock']['closeEvidence']['pendingWork'],
                   sourceUserMessage='开始今天的课', userMessageAtUTC=timestamp(-302, -1), liveMessageRef='TEST:开场口令',
                   actualContinuationOpeningEvidence='仓外实际开场测试夹具', remainingScheduleReview='测试未变后日预算')
    restart = g.continue_occupied_course_day(reg, sealed, timestamp(-302), opening)
    restart = rt.observe_occupied_time(restart, timestamp(-2), 'TEST:续段300', 'work', '仓外观察达300')
    review = dict(sourceUserMessage='继续', userMessageAtUTC=timestamp(-1, -10), liveMessageRef='TEST:当前继续',
                  continuationSession=1, continuationStartedAtUTC=restart['occupiedClock']['startedAtUTC'],
                  previousClosedSHA256=restart['occupiedClock']['continuationSourceClosedSHA256'],
                  extraOccupiedMinutes=20, actualSourceInspection='仓外现时原话、出处与时刻')
    continued = g.grant_occupied_continuation_overtime(reg, restart, timestamp(-1), review)
    assert rt.user_overtime_grant_minutes(continued, 1) == 20

    current = dict(day=1, formalStarted=True,
                   authorization=dict(explicitFormalStart=True, sourceUserMessage='正式开课', grantedAfterUpgrade=True))
    ordinary = rt.start_occupied_day(reg, current, timestamp(-302), '仓外普通日开场')
    early = rt.observe_occupied_time(ordinary, timestamp(-3), 'TEST:普通299', 'work', '仓外正常观察299')
    at300 = rt.observe_occupied_time(early, timestamp(-2), 'TEST:普通300', 'work', '仓外观察达300')
    use = rt.observe_occupied_time(at300, timestamp(-1), 'TEST:普通授权观察', 'other', '用户续时决定：继续')
    legacy_grant = dict(grantId='GRANT:TEST', day=1, grantedAtUTC=timestamp(-1), observationId='TEST:普通授权观察',
                        sourceUserMessage='继续', liveMessageRef='TEST:普通原话', extraOccupiedMinutes=20,
                        occupiedMinutesAtGrant=301, teacherNote='仓外当次继续', wiring='mobile-user-overtime-grant-v1')
    use['userOvertimeGrants'] = [legacy_grant]
    assert rt.user_overtime_grant_minutes(use, 1) == 20
    return {'restart': restart, 'continued': continued, 'review': review, 'early': early,
            'ordinary': use, 'legacy_grant': legacy_grant, 'at300': at300, 'start': ordinary}


def make_host(gate, response_mode, calls, ordinary_runtime):
    authoritative = deepcopy(ordinary_runtime)
    deliveries = {}
    def read_user_event(side, ref):
        assert side == 'GPT'
        stamps = {'TEST:普通原话': timestamp(-1, -10), 'TEST:普通别名': timestamp(-1, -10),
                  'TEST:286': timestamp(-16), 'TEST:298': timestamp(-4),
                  'TEST:普通二次过早': timestamp(12, 59), 'TEST:普通二次生效': timestamp(18)}
        if response_mode[0] == 'absent' or ref not in stamps:
            return None
        mode = response_mode[0]
        seen_as = 'TEST:普通原话' if ref == 'TEST:普通别名' else ref
        observed = {'old': timestamp(-301), 'future': timestamp(1)}.get(mode, stamps[ref])
        return dict(messageId='仓外原生:' + seen_as, role='teacher' if mode == 'role' else 'user',
                    day=2 if mode == 'day' else 1, clockStartedAtUTC=timestamp(-302),
                    text='不继续' if mode == 'negative' else '继续', explicitContinue=mode != 'negative',
                    observedAtUTC=observed)

    operations = {}

    def read_recorded_grant(side, day, grant_id):
        assert side == 'GPT' and day == 1
        grant = next((grant for grant in authoritative.get('userOvertimeGrants', []) if grant['grantId'] == grant_id), None)
        if not grant:
            return None
        observation = next(obs for obs in authoritative['occupiedClock']['observations']
                           if obs['observationId'] == grant['observationId'])
        return dict(grant=grant, observation=observation)

    adapter.install(operations, read_user_event, read_recorded_grant)

    def host(side, operation, payload):
        assert side == 'GPT'
        calls.append(operation)
        if operation == 'verify-live-overtime-grants':
            assert payload['day'] == 1 and payload['clockStartedAtUTC'] == timestamp(-302)
            reply = operations[operation](side, payload)
            if response_mode[0] == 'wrong':
                reply['boundPayloadSHA256'] = '不绑定'
            return reply
        if operation == 'reserve-release':
            proof = dict(verified=True, reservationId='仓外签发:' + payload['key'],
                         payloadSHA256=gate.evidence.digest(payload['wire']), noUnapprovedEvents=True,
                         studentContextVerified=True, previousImagesVerified=True, currentStageVerified=True,
                         clockVerified=True, requirementsVerified=True)
            if 'teachingDeadlineUTC' in payload:
                if payload['intent']['type'] in ('事务', '接手报告', '收口'):
                    raise AssertionError('非教学预约不应含截止')
                expected = timestamp(18)
                assert payload['teachingDeadlineUTC'] == expected
                proof['teachingDeadlineUTC'] = expected
            return proof
        if operation == 'deliver-release':
            head, rows = gate.evidence.Ledger(gate.ROOT).read(remember=False)
            assert payload['remoteHead'] == head and rows[-1]['key'] == payload['key']
            assert payload['eventSHA256'] == gate.evidence.digest(rows[-1])
            assert rows[-1]['record'].get('teachingDeadlineUTC') == payload.get('teachingDeadlineUTC')
            receipt = dict(delivered=True, messageId='仓外消息:' + payload['key'],
                           payloadSHA256=gate.evidence.digest(payload['wire']), noUnapprovedEvents=True,
                           displayedAttachments=payload['wire']['attachments'])
            if 'teachingDeadlineUTC' in payload:
                receipt.update(teachingDeadlineUTC=payload['teachingDeadlineUTC'], acceptedAtUTC=timestamp())
            identity = {key: payload[key] for key in ('key', 'reservation', 'eventSHA256', 'releaseCommit', 'remoteRef')}
            identity.update(side=side, payloadSHA256=receipt['payloadSHA256'])
            deliveries[payload['key']] = (identity, receipt)
            return receipt
        if operation == 'lookup-release':
            sent = deliveries.get(payload['key'])
            if sent:
                assert sent[0] == payload
                return dict(verified=True, readOnly=True, status='delivered', identity=sent[0], receipt=sent[1])
            return dict(verified=True, readOnly=True, status='not-delivered')
        raise AssertionError(operation)
    return host


def clock_matrix(gate, original, wall, runs, reg):
    calls, mode, results = [], ['good'], {}
    base, newer, ordinary = runs['restart'], runs['continued'], runs['ordinary']
    gate.evidence.host_request = make_host(gate, mode, calls, ordinary)
    recovery = original.recovery

    def check(label, runtime, allowed, when=NOW, typ='讲解', day=1):
        wall[0] = when
        errors = gate.clock_problems(runtime, day, typ, 'GPT')
        assert (not errors) is allowed, (label, errors)
        results[label] = {'允许': allowed, '原因': errors}

    check('普通日299仍放行', runs['early'], True, NOW - timedelta(minutes=2, seconds=1))
    check('299账面后一分等待实际到300即停', runs['early'], False, NOW - timedelta(minutes=2))
    check('普通日原无授时到300停止', runs['at300'], False)
    check('普通日绑定当前真实消息后放行', ordinary, True)
    for value, label in (('old', '普通日宿主只能见到旧消息'), ('future', '普通日未来原话不计'), ('wrong', '普通日宿主摘要不绑定'),
                         ('absent', '普通日宿主未核准'), ('role', '教师事件不能授权'), ('day', '宿主原话属另一日')):
        mode[0] = value
        check(label, ordinary, False)
    mode[0] = 'good'
    negative = deepcopy(ordinary)
    negative['userOvertimeGrants'][0]['sourceUserMessage'] = '不继续'
    mode[0] = 'negative'
    gate.evidence.host_request = make_host(gate, mode, calls, negative)
    check('原宿主确见否定口令仍不授时', negative, False)
    mode[0] = 'good'
    gate.evidence.host_request = make_host(gate, mode, calls, ordinary)
    wrong_day = dict(ordinary, userOvertimeGrants=[dict(runs['legacy_grant'], day=2)])
    check('另一课程日授时不计', wrong_day, False)
    duplicate = dict(ordinary, userOvertimeGrants=[runs['legacy_grant'], dict(runs['legacy_grant'], grantId='DUP')])
    check('普通日重复引用拒绝', duplicate, False)
    same_original = dict(ordinary, userOvertimeGrants=[runs['legacy_grant'], dict(runs['legacy_grant'], grantId='DUP',
                                                                                liveMessageRef='TEST:普通别名')])
    gate.evidence.host_request = make_host(gate, mode, calls, same_original)
    check('不同出处别名指同一原生消息也拒绝', same_original, False)
    gate.evidence.host_request = make_host(gate, mode, calls, ordinary)
    forged_grant = dict(ordinary, userOvertimeGrants=[dict(runs['legacy_grant'], extraOccupiedMinutes=25)])
    check('普通日有真实原话但擅改授时分钟拒绝', forged_grant, False)
    too_many = dict(ordinary, userOvertimeGrants=[dict(runs['legacy_grant'], extraOccupiedMinutes=121)])
    check('普通单次企图超120拒绝', too_many, False)
    missing_observation = dict(ordinary, userOvertimeGrants=[{key: value for key, value in runs['legacy_grant'].items()
                                                             if key != 'observationId'}])
    check('普通日缺原观察拒绝', missing_observation, False)
    check('普通日授权在实际上限用尽拒绝', ordinary, False, NOW + timedelta(minutes=18))
    check('普通日旧结构没真实时钟不授时', {'day': 1, 'occupiedClock': {'day': 1, 'occupiedMinutes': 301}}, False)
    check('去掉真实时钟字段在300内也不放行', {'day': 1, 'occupiedClock': {'day': 1, 'occupiedMinutes': 299}}, False)

    for label, when, starting, ref, allowed, current, prior in (
            ('普通日286的明确消息仍过早', -16, runs['start'], 'TEST:286', False, 0, []),
            ('同一观察跨300但原话在298仍拒', -1, recovery.observe_occupied_time(
                runs['start'], timestamp(-5), 'TEST:普通297', 'work', '仓外真实占用到297'), 'TEST:298', False, 0, []),
            ('前笔20尚未用尽二次授时拒绝', 13, ordinary, 'TEST:普通二次过早', False, 14, [runs['legacy_grant']]),
            ('前笔已用尽且当次原话同意后可再授', 19, ordinary, 'TEST:普通二次生效', True, 20, [runs['legacy_grant']])):
        observation_id = 'OBS:普通时刻:' + ref
        use = recovery.observe_occupied_time(starting, timestamp(when), observation_id, 'other', '用户续时决定：继续')
        use['userOvertimeGrants'] = [*prior, dict(runs['legacy_grant'], grantId='GRANT:' + ref, liveMessageRef=ref,
                                                  grantedAtUTC=timestamp(when), observationId=observation_id,
                                                  occupiedMinutesAtGrant=use['occupiedClock']['occupiedMinutes'])]
        gate.evidence.host_request = make_host(gate, mode, calls, use)
        check(label, use, allowed, when=NOW + timedelta(minutes=current))
    gate.evidence.host_request = make_host(gate, mode, calls, ordinary)

    check('重启续段到300没有当次授权拒绝', base, False)
    check('普通旧授时不能挪给重启续段', dict(base, userOvertimeGrants=[runs['legacy_grant']]), False)
    before = len(calls)
    check('重启的 R5 当次授权放行', newer, True)
    assert len(calls) == before
    for label, values in (('续段否定', {'sourceUserMessage': '不继续'}), ('续段旧口令', {'userMessageAtUTC': timestamp(-302)}),
                          ('续段来源缺失', {'liveMessageRef': ''}), ('续段绑定错误', {'continuationSession': 2}),
                          ('续段单次超过120', {'extraOccupiedMinutes': 121})):
        try:
            original.grant_occupied_continuation_overtime(reg, base, timestamp(-1), dict(runs['review'], **values))
        except ValueError as exc:
            results[label] = {'允许': False, '原因': [str(exc)]}
        else:
            raise AssertionError(label)
    wrong_grant = deepcopy(newer)
    entry = wrong_grant['continuationOvertimeGrants'][0]
    entry['extraOccupiedMinutes'] = 120
    entry['grantSHA256'] = recovery.object_sha({k: v for k, v in entry.items() if k != 'grantSHA256'})
    check('续段派生授权改分钟不放行', wrong_grant, False)
    check('续段实际授权在上限用尽拒绝', newer, False, NOW + timedelta(minutes=18))
    closed_restart = deepcopy(newer)
    closed_clock = closed_restart['occupiedClock']
    closed_clock.update(closed=True, closeEvidence=deepcopy(base['occupiedContinuationHistory']['1'][0]['clock']['closeEvidence']))
    closed_clock['closedSHA256'] = recovery.object_sha(closed_clock)
    next_restart = original.continue_occupied_course_day(reg, closed_restart, timestamp(1), dict(
        sourceConfigSHA256=reg['sourceConfigSHA256'], previousClosedSHA256=closed_clock['closedSHA256'],
        pendingWorkCarried=closed_clock['closeEvidence']['pendingWork'], sourceUserMessage='开始今天的课',
        userMessageAtUTC=timestamp(0, 59), liveMessageRef='TEST:新续段开场',
        actualContinuationOpeningEvidence='仓外另一合法开场', remainingScheduleReview='仓外不变配置'))
    next_restart = recovery.observe_occupied_time(next_restart, timestamp(301), 'TEST:新续段300', 'work', '仓外观察达300')
    assert recovery.user_overtime_grant_minutes(next_restart, 1) == 0
    check('已经封存的前一续段授权不计当次', next_restart, False, NOW + timedelta(minutes=301))
    paused = deepcopy(newer)
    paused['occupiedClock']['paused'] = True
    check('暂停即使授时也不讲课', paused, False)
    check('暂停可保真实事务', paused, True, typ='事务')
    check('已达上限仍可收口', base, True, typ='收口')
    check('事务也必须匹配课程日', base, False, typ='事务', day=2)
    check('已封存不教', dict(base, occupiedClock=dict(base['occupiedClock'], closed=True)), False)

    wall[0] = NOW
    material = next(m for m in reg['materials'] if m['materialId'] == 'R5-FIRST:A1#TEACH::teacher-first-goal')
    request = dict(activityId=material['activityId'], stageId=material['stageId'], materialId=material['materialId'],
                   action='release', audience='student')
    errors = original.check_request(reg, dict(newer, upgradeFullyAdmitted=True), request)
    assert not errors, errors
    assert original.check_request(reg, dict(base, upgradeFullyAdmitted=True), request)
    results['真实 A1 重讲准入'] = {'允许': True, '材料': material['materialId'], '原因': errors}
    return results


def release_flow(source, base, helper, patch_file, label, use, expire=False, baseline=False, recover=False, bad_time=False):
    root = fixture.init(base / (label + '-检出'))
    server = fixture.init(base / (label + '-裸仓'), bare=True)
    fixture.origin(root, server)
    gate, _, wall = clock_setup(source, root, helper, patch_file)
    fixture.write_json(root / gate.RUNTIME, use)
    draft = root / DRAFT
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text(BODY, encoding='utf-8')
    gate.save_session({'day': 1, 'side': 'GPT', 'state': 'open', 'segments': [], 'releases': []})
    fixture.git(root, 'add', '.')
    fixture.git(root, 'commit', '-qm', '仓外时钟投递夹具')
    calls, mode = [], ['good']
    host = make_host(gate, mode, calls, use)

    def delivery_host(side, operation, request):
        response = host(side, operation, request)
        if bad_time and operation == 'deliver-release':
            return dict(response, acceptedAtUTC=request['teachingDeadlineUTC'])
        return response

    gate.evidence.host_request = delivery_host
    gate.verify_capability = lambda _side: None
    gate.receipt_now = lambda: {}
    gate.backtrace_problems = lambda: []
    original_runtime_bytes = (root / gate.RUNTIME).read_bytes()
    journal = gate.git_dir() / '831-gate-pending.json'

    def release():
        return gate.do_release(gate.load_session(1), '讲解', B2, BODY, DRAFT, gate.sha_file(draft), '当场', [], {}, {})

    if bad_time:
        try:
            release()
        except gate.GateError as exc:
            reason = str(exc)
        else:
            raise AssertionError('普通签字却未核实际过限时间')
        assert '实际入库不早于截止' in reason
        assert journal.is_file() and not gate.load_session(1)['releases']
        wall[0] = NOW + timedelta(minutes=18)
        lookup = fixture.cli(gate, ('核回投递',), 0, '已核回第1天第1条')
        assert calls.count('deliver-release') == calls.count('lookup-release') == 1
        result = {'错回执拒因': reason, '真正原回执读回': lookup, '宿主请求': calls}
    elif recover:
        with patch.object(gate, 'complete_delivery', side_effect=gate.GateError('仓外模拟已送但未落回执')):
            try:
                release()
            except gate.GateError as exc:
                assert '已送但未落回执' in str(exc)
            else:
                raise AssertionError('缺失回执未复现')
        assert journal.is_file() and not gate.load_session(1)['releases']
        wall[0] = NOW + timedelta(minutes=18)
        lookup = fixture.cli(gate, ('核回投递',), 0, '已核回第1天第1条')
        assert len(gate.load_session(1)['releases']) == 1 and not journal.exists()
        assert calls.count('deliver-release') == calls.count('lookup-release') == 1
        result = {'允许只读核回': True, '没有重发': True, '宿主请求': calls, '核回': lookup}
    elif expire:
        append = gate.evidence.Ledger.append

        def append_then_wait(ledger, event, expected_head):
            result = append(ledger, event, expected_head)
            wall[0] = NOW + timedelta(minutes=18)
            return result

        with patch.object(gate.evidence.Ledger, 'append', append_then_wait):
            try:
                release()
            except gate.GateError as exc:
                reason = str(exc)
            else:
                raise AssertionError('继续授权用完仍发出')
        assert '本条已经入日志，当前时钟不准投递' in reason
        assert journal.is_file() and calls.count('reserve-release') == 1 and 'deliver-release' not in calls
        assert not gate.load_session(1)['releases']
        try:
            release()
        except gate.GateError as exc:
            assert '当前实际占用上限已用尽' in str(exc)
        else:
            raise AssertionError('重试已过期仍发出')
        lookup = fixture.cli(gate, ('核回投递',), 1, '只读查询未证实已经投递')
        assert journal.is_file() and calls.count('reserve-release') == 1 and 'deliver-release' not in calls
        result = {'允许': False, '原因': reason, '宿主请求': calls, '核回依然只读': lookup}
    elif baseline:
        try:
            release()
        except gate.GateError as exc:
            reason = str(exc)
        else:
            raise AssertionError('旧规则没有复现')
        assert '已达300分钟' in reason and not calls and not journal.is_file()
        result = {'允许': False, '原因': reason}
    else:
        number, record = release()
        stored = gate.load_session(1)
        assert number == 1 and stored['releases'] == [record]
        assert stored['投递回执'][0]['messageId'] == '仓外消息:release:1:1'
        assert 'deliver-release' in calls and not journal.exists()
        _, _, rows = gate.remote_session(stored, include_events=True)
        assert rows[-1]['record'] == record and rows[-1]['body'] == BODY
        result = {'允许': True, '时段': label, '编号': number, '宿主请求': calls}
    assert (root / gate.RUNTIME).read_bytes() == original_runtime_bytes
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--patch', type=Path)
    parser.add_argument('--baseline', action='store_true')
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    patch_file = args.patch.resolve(strict=True) if args.patch else None
    names = (fixture.CORE, fixture.RUNTIME, '方案/课堂执行/课堂准入核验R5.py',
             '方案/课堂执行/课程日接续可信接线.py', '方案/课堂执行/补救槽运行R5-分轮增量.py')
    source_shas = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    fixture.configure_git()
    helper = fixture.load(source / fixture.EVIDENCE, 'clock_fixture_evidence')
    with tempfile.TemporaryDirectory(prefix='时钟-') as tmp:
        base = Path(tmp)
        clock_only = fixture.init(base / '原时钟夹具')
        gate, original, wall = clock_setup(source, clock_only, helper, patch_file)
        reg, sealed = gate.registry(), gate.runtime()
        runs = build_runtime(original, sealed, reg)
        if args.baseline:
            results = {'原程序在 R5 明确授时后仍拒': release_flow(source, base, helper, patch_file, '原读回', runs['continued'], baseline=True)}
        else:
            results = clock_matrix(gate, original, wall, runs, reg)
            results['重启续段真正到投递'] = release_flow(source, base, helper, patch_file, '重启', runs['continued'])
            results['普通日有绑定后真正到投递'] = release_flow(source, base, helper, patch_file, '普通', runs['ordinary'])
            results['入日志后到达上限不投递也不重试'] = release_flow(source, base, helper, patch_file, '到限', runs['continued'], expire=True)
            results['普通日入日志后也须按实际授权到限'] = release_flow(source, base, helper, patch_file, '普通到限', runs['ordinary'], expire=True)
            results['已实际投递且过限后仍可只读核回'] = release_flow(source, base, helper, patch_file, '过期核回', runs['continued'], recover=True)
            if hasattr(gate, 'teaching_deadline'):
                results['宿主笼统成功但落库时刻过限拒进会话'] = release_flow(
                    source, base, helper, patch_file, '错实际回执', runs['continued'], bad_time=True)
    assert source_shas == {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in names}
    print(json.dumps({'候选字节SHA256': source_shas,
                      '补丁SHA256': hashlib.sha256(patch_file.read_bytes()).hexdigest() if patch_file else None,
                      '结果': results, '边界': '原加载的 R5 在独立副本与内存运行。模拟当前壁钟及原生宿主，真实本地 Git 日志。'},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
