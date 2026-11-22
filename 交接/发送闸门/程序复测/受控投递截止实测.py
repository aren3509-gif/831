"""使用独立 Git、真实 SQLite 写锁和收件端 Chromium 核对实际投递截止。"""

import argparse
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from unittest.mock import patch

import 当次授时发送复测 as clock_test
import 普通日续时宿主接线 as adapter


fixture = clock_test.fixture
MATERIAL = '仓外受控端教学截止测试。'


def at_now():
    return datetime.now(timezone.utc)


def utc(value):
    return datetime.fromisoformat(value)


def digest_type_cases():
    start = '2026-11-22T10:00:00+00:00'
    observed = '2026-11-22T15:00:00+00:00'
    end = '2026-11-22T15:01:00+00:00'
    original = {'grant': {'grantId': 'CLOCK-TYPE-TEST', 'day': 1, 'liveMessageRef': 'TEST:继续',
                          'observationId': 'TEST:观察', 'sourceUserMessage': '继续', 'grantedAtUTC': end},
                'observation': {'observationId': 'TEST:观察', 'sequence': 1, 'fromUTC': start, 'toUTC': end}}
    message = dict(messageId='TEST:原生', role='user', day=1, clockStartedAtUTC=start,
                   text='继续', observedAtUTC=observed, explicitContinue=True)
    operations = {}
    adapter.install(operations, lambda _side, _ref: message, lambda _side, _day, _key: original)
    verify = operations[adapter.OPERATION]
    normal = verify('GPT', dict(day=1, clockStartedAtUTC=start, entries=[deepcopy(original)]))
    assert normal.get('verified') is True
    results = {'同类型规范原件': normal['verified']}
    for family, key, value in (('grant', 'day', True), ('observation', 'sequence', True),
                                ('observation', 'sequence', 1.0)):
        altered = deepcopy(original)
        altered[family][key] = value
        assert original == altered and adapter.digest(original) != adapter.digest(altered)
        reply = verify('GPT', dict(day=1, clockStartedAtUTC=start, entries=[altered]))
        assert reply['verified'] is False and '原字节' in reply['reason']
        results[f'{family}.{key}={value!r}'] = reply
    return results


def transport(source, rootdir, helper, gate_patch, receiver, label, *, queued=False, baseline_receiver=False, exempt=False,
              retry=False):
    run = rootdir / label
    run.mkdir()
    root = fixture.init(run / 'checkout')
    bare = fixture.init(run / 'origin.git', bare=True)
    fixture.origin(root, bare)
    gate, admission, _ = clock_test.clock_setup(source, root, helper, gate_patch)
    recovery = admission.recovery
    actual_remaining = recovery.occupied_remaining_now
    recovery.occupied_remaining_now = lambda runtime, observed_at_utc=None: actual_remaining(
        runtime, observed_at_utc or at_now().isoformat())
    gate.verify_capability = lambda _side: None
    gate.backtrace_problems = lambda: []
    gate.receipt_now = lambda: {}
    draft = root / clock_test.DRAFT
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text(MATERIAL, encoding='utf-8')
    gate.save_session({'day': 1, 'side': 'GPT', 'state': '日结中' if exempt else 'open', 'segments': [], 'releases': []})
    fixture.git(root, 'add', '.')
    fixture.git(root, 'commit', '-qm', '仓外收件截止试件')
    fixture.git(root, 'push', '--quiet', 'origin', 'HEAD:refs/heads/main')
    service = receiver.Service(run, root, bare, 'GPT', None, None)
    teaching_limit = at_now() + timedelta(seconds=-3 if exempt else 3.1 if queued else 45)
    started_at = teaching_limit - timedelta(minutes=300)
    budget_runtime = recovery.start_occupied_day(gate.registry(), dict(day=1, formalStarted=True,
        authorization=dict(explicitFormalStart=True, sourceUserMessage='正式开课', grantedAfterUpgrade=True)),
        started_at.isoformat(), '仓外真实壁钟起点夹具')
    budget_runtime = recovery.observe_occupied_time(budget_runtime, (at_now() - timedelta(seconds=1)).isoformat(),
                                                    'TEST:实时时钟', 'model-wait', '计入仓外等待')
    fixture.write_json(root / gate.RUNTIME, budget_runtime)
    before = (root / gate.RUNTIME).read_bytes()
    expected_cutoff = (utc(budget_runtime['occupiedClock']['lastObservedAtUTC']) + timedelta(
        minutes=300 - budget_runtime['occupiedClock']['occupiedMinutes'])).isoformat()
    assert expected_cutoff == teaching_limit.isoformat()
    kind = '收口' if exempt else '讲解'
    requests, edges = {}, {}
    delivery_calls = 0

    def provider(operation, request):
        assert operation == 'reserve-release'
        assert request['state']['runtimeSHA256'] == gate.sha_bytes(before)
        grant = dict(verified=True, reservationId='fixture:' + request['key'],
                     payloadSHA256=gate.evidence.digest(request['wire']), noUnapprovedEvents=True,
                     studentContextVerified=True, previousImagesVerified=True, currentStageVerified=True,
                     clockVerified=True, requirementsVerified=True)
        if not exempt:
            assert request.get('teachingDeadlineUTC') == expected_cutoff
            grant['teachingDeadlineUTC'] = expected_cutoff
        else:
            assert 'teachingDeadlineUTC' not in request
        return grant

    def host(side, operation, request):
        nonlocal delivery_calls
        assert side == 'GPT'
        requests[operation] = deepcopy(request)
        if operation == 'deliver-release':
            delivery_calls += 1
        if operation == 'deliver-release' and queued:
            ready = threading.Event()
            def occupy_write_lock():
                with closing(receiver.connection(service.db)) as conn, conn:
                    conn.execute('BEGIN IMMEDIATE')
                    edges['占用写锁UTC'] = at_now().isoformat()
                    ready.set()
                    time.sleep(max(0.05, (teaching_limit - at_now()).total_seconds() + 0.12))
                    edges['释放写锁UTC'] = at_now().isoformat()
            thread = threading.Thread(target=occupy_write_lock)
            thread.start()
            assert ready.wait(2)
            edges['进收件队列UTC'] = at_now().isoformat()
            assert utc(edges['进收件队列UTC']) < teaching_limit
            try:
                return service.handle(operation, request)
            finally:
                thread.join(6)
                assert not thread.is_alive()
                edges['收件返回UTC'] = at_now().isoformat()
        reply = service.handle(operation, request)
        if retry and operation == 'deliver-release' and delivery_calls == 1:
            return dict(reply, acceptedAtUTC=expected_cutoff)
        return reply

    service.provider_call = provider
    gate.evidence.host_request = host
    error = None
    record = None
    expected_runtime_bytes = before

    def release():
        return gate.do_release(gate.load_session(1), kind, clock_test.B2, MATERIAL, clock_test.DRAFT,
                               gate.sha_file(draft), '当场', [], {}, {})

    try:
        _, record = release()
    except (ValueError, gate.GateError) as exc:
        if retry:
            assert '实际入库不早于截止' in str(exc)
            assert (gate.git_dir() / '831-gate-pending.json').is_file()
            pending_before_retry = deepcopy(requests['deliver-release'])
            database_before_retry = receiver.sha_file(service.db)
            fresh = recovery.observe_occupied_time(budget_runtime, at_now().isoformat(), 'TEST:重试前墙钟刷新',
                                                    'model-wait', '当前授权窗口内的真实追加观察')
            fixture.write_json(root / gate.RUNTIME, fresh)
            expected_runtime_bytes = (root / gate.RUNTIME).read_bytes()
            assert expected_runtime_bytes != before and gate.teaching_deadline(fresh, 1, kind, 'GPT') == expected_cutoff
            _, record = release()
            assert delivery_calls == 2 and requests['deliver-release'] == pending_before_retry
            assert receiver.sha_file(service.db) == database_before_retry
            edges['实际观察刷新后原预约未变'] = True
        else:
            error = str(exc)
            assert queued and ('教学回执缺实际入库UTC' in error if baseline_receiver else '教学截止已到' in error), error
    pending = gate.git_dir() / '831-gate-pending.json'
    with closing(receiver.connection(service.db, True)) as con:
        rows = con.execute('SELECT key,at,receipt FROM delivery').fetchall()
        media_rows = con.execute('SELECT count(*) FROM media').fetchone()[0]
    delivery = requests.get('deliver-release')
    assert delivery is not None
    accepted_at = None
    if not exempt:
        assert delivery['teachingDeadlineUTC'] == expected_cutoff
    else:
        assert 'teachingDeadlineUTC' not in delivery
    if error and not baseline_receiver:
        assert rows == [] and media_rows == 0 and pending.is_file() and not gate.load_session(1)['releases']
        assert utc(edges['释放写锁UTC']) > teaching_limit
        assert service.lookup(dict(key=delivery['key']))['status'] == 'unknown'
        try:
            urlopen(service.origin + '/lesson/' + delivery['key'], timeout=2)
        except HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError('过期消息在浏览器端出现')
    else:
        assert len(rows) == 1 and rows[0][0] == delivery['key']
        ack = json.loads(rows[0][2])
        accepted_at = ack.get('acceptedAtUTC')
        image = service.screens / ('release-1-1.png')
        assert ack['delivered'] and image.is_file() and gate.sha_file(image) == ack['readbackScreenshotSHA256']
        if baseline_receiver and queued:
            assert utc(edges['收件返回UTC']) > teaching_limit and pending.exists()
            assert not gate.load_session(1)['releases']
        elif not exempt:
            assert gate.load_session(1)['releases'] == [record] and not pending.exists()
            assert utc(rows[0][1]) < teaching_limit and ack['acceptedAtUTC'] == rows[0][1]
            assert ack['teachingDeadlineUTC'] == expected_cutoff
            before_retry = receiver.sha_file(service.db)
            with patch.object(receiver, 'now', return_value=(teaching_limit + timedelta(seconds=1)).isoformat()):
                assert service.deliver(delivery) == ack
                identity = {k: delivery[k] for k in ('key', 'reservation', 'eventSHA256', 'releaseCommit', 'remoteRef')}
                identity.update(side='GPT', payloadSHA256=gate.evidence.digest(delivery['wire']))
                assert service.lookup(identity)['receipt'] == ack
            assert receiver.sha_file(service.db) == before_retry
            altered = dict(delivery, teachingDeadlineUTC=(teaching_limit + timedelta(minutes=30)).isoformat())
            try:
                service.deliver(altered)
            except ValueError as exc:
                assert '与独立预约或原日志不同' in str(exc)
            else:
                raise AssertionError('发送请求自行延长截止')
    assert (root / gate.RUNTIME).read_bytes() == expected_runtime_bytes
    service.http.shutdown()
    return {'截止UTC': expected_cutoff if not exempt else None, '实际入库UTC': accepted_at, '真实收件行数': len(rows),
            'Chromium出现': bool(rows), '拒因': error, '队列观测': edges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('receiver', type=Path)
    parser.add_argument('--gate-patch', type=Path)
    parser.add_argument('--receiver-patch', type=Path)
    parser.add_argument('--baseline-receiver', action='store_true')
    args = parser.parse_args()
    source, receiver_dir = args.candidate.resolve(), args.receiver.resolve()
    gate_patch = args.gate_patch.resolve() if args.gate_patch else None
    receiver_patch = args.receiver_patch.resolve() if args.receiver_patch else None
    fixture.configure_git()
    helper = fixture.load(source / fixture.EVIDENCE, 'cutoff_fixture_evidence')
    with tempfile.TemporaryDirectory(prefix='受控实际截止-') as temp:
        work = Path(temp)
        copied_receiver = work / '收件组件'
        copied_receiver.mkdir()
        for name in ('隔离.py', '闸门启动.py', '受控收件.py'):
            shutil.copyfile(receiver_dir / name, copied_receiver / name)
        if receiver_patch:
            shutil.copyfile(receiver_dir / '收件自测.py', copied_receiver / '收件自测.py')
            subprocess.run(['git', 'apply', str(receiver_patch)], cwd=copied_receiver, check=True)
        sys.path.insert(0, str(copied_receiver))
        receiver = fixture.load(copied_receiver / '受控收件.py', 'actual_receiver_cutoff')
        if args.baseline_receiver:
            result = {'旧收件端队列过限仍写入': transport(source, work, helper, gate_patch, receiver, '旧端过期',
                                                          queued=True, baseline_receiver=True)}
        else:
            result = {'合法教学实际受控收件': transport(source, work, helper, gate_patch, receiver, '按期送达'),
                      '同一时钟刷新观察后原样重试': transport(source, work, helper, gate_patch, receiver, '合法原样重试', retry=True),
                      '队列跨截止未送达': transport(source, work, helper, gate_patch, receiver, '过限拦截', queued=True),
                      '过限收口仍送达': transport(source, work, helper, gate_patch, receiver, '收口保持', exempt=True),
                      '原宿主规范字节核验': digest_type_cases()}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
