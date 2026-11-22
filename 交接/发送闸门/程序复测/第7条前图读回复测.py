#!/usr/bin/env python3
"""真实仓外截图、SQLite 和 Git 授权上的上一条图读回试验。"""

import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('driver', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--before', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(args.driver.resolve()))
    from 受控收件 import Service, connection
    from 演练 import Run, initialize
    from 隔离 import BRANCH, RUNTIME, encoded, git, sha, sha_file

    run = Run(initialize(args.candidate, False))
    runtime = sha_file(run.root / RUNTIME)
    service = Service(run.path, run.root, run.bare, 'GPT', None, None)
    gate = service.layout_gate
    assert gate
    day = gate.runtime()['day']
    images = ['资料/教学备课/首段/教师图解/两商品支出比较.png',
              '资料/教学备课/首段/教师图解/最低费用与剩余支出-R5.png']
    body = '看图。\n\n' + '\n\n看图。\n\n'.join(f'![图{i}]({path})' for i, path in enumerate(images, 1))
    wire = dict(text=gate.printable(body, day, 1), attachments=gate.attachment_manifest(body))
    original_key, next_key = f'release:{day}:1', f'release:{day}:2'
    calls = []

    def provider(operation, request):
        calls.append((operation, request['key']))
        return dict(verified=True, reservationId='fixture:' + request['key'], payloadSHA256=sha(encoded(request['wire'])),
                    previousImagesVerified=True)

    def request(key, prepared):
        return dict(key=key, wire=prepared, approvedHead=git(run.root, 'rev-parse', 'HEAD'),
                    state={'runtimeSHA256': runtime}, intent={'type': '事务'})

    def refused(action, message):
        try:
            action()
        except ValueError as exc:
            assert message in str(exc), str(exc)
            return str(exc)
        raise AssertionError('应拒绝的图片读回已通过')

    with patch.object(service, 'provider_call', side_effect=provider):
        grant = service.reserve(request(original_key, wire))
        record = dict(M=1, day=day, 类型='事务', 端='GPT', 正文SHA256=sha(body.encode()),
                      投递SHA256=grant['payloadSHA256'], 宿主预留=grant['reservationId'])
        event = dict(schema=1, kind='release', key=original_key, record=record, body=body)
        ledger = gate.evidence.Ledger(run.root)
        head = ledger.append(event, None)
        delivery = dict(key=original_key, wire=wire, reservation=grant['reservationId'], remoteHead=head,
                        remoteRef=BRANCH, eventSHA256=sha(encoded(event)))
        receipt = service.deliver(delivery)
        old_screen = service.screens / (original_key.replace(':', '-') + '.png')
        screenshot = sha_file(old_screen)
        assert receipt['displayedAttachments'] == wire['attachments']
        next_wire = dict(text=gate.printable('已经核对，继续。', day, 2), attachments=[])
        next_request = request(next_key, next_wire)
        expected = dict(key=original_key, messageId=receipt['messageId'],
                        payloadSHA256=record['投递SHA256'], eventSHA256=sha(encoded(event)))
        with closing(connection(service.db, True)) as con:
            old = con.execute('SELECT identity,wire,receipt FROM delivery WHERE key=?', (original_key,)).fetchone()
        first = (run.root / images[0]).read_bytes()
        second = (run.root / images[1]).read_bytes()
        assert first != second
        calls.clear()
        failures = {}
        if not args.before:
            failures['省略上图要求'] = refused(lambda: service.reserve(next_request), '缺准确的本次实际读回要求')
            failures['篡改原消息号'] = refused(lambda: service.reserve(
                dict(next_request, previousImageExpectation=expected | {'messageId': '另一条'})), '原回执不相符')
            assert not calls
            next_request['previousImageExpectation'] = expected
        with closing(connection(service.db)) as con, con:
            con.execute('UPDATE media SET content=? WHERE key=? AND indexInMessage=0', (second, original_key))
        if args.before:
            old_grant = service.reserve(next_request)
            assert old_grant['previousImagesVerified'] is True and calls == [('reserve-release', next_key)]
        else:
            failures['替换为另一个仍可解码的图'] = refused(
                lambda: service.reserve(next_request), '取到的图片与原件不同')
            assert not calls
            with closing(connection(service.db, True)) as con:
                assert not con.execute('SELECT 1 FROM reservation WHERE key=?', (next_key,)).fetchone()
            with closing(connection(service.db)) as con, con:
                con.execute('UPDATE media SET content=? WHERE key=? AND indexInMessage=0', (first, original_key))
            reply = service.reserve(next_request)
            assert calls == [('reserve-release', next_key)]
            good = dict(identity=expected, readOnly=True, displayedAttachments=wire['attachments'])
            assert reply['previousImageReadback'] == good
            assert gate.verified_previous_images(event, expected, good) == good

            def gate_refused(action, message):
                try:
                    action()
                except gate.GateError as exc:
                    assert message in str(exc), str(exc)
                    return str(exc)
                raise AssertionError('闸门错误接受图片读回')

            failures['交换回执图片顺序'] = gate_refused(lambda: gate.verified_previous_images(
                event, expected, good | {'displayedAttachments': list(reversed(wire['attachments']))}), '原图位不符')
            failures['旧图片哈希另填'] = gate_refused(lambda: gate.verified_previous_images(
                event, expected, good | {'displayedAttachments': [wire['attachments'][0] | {'sha256': '0' * 64},
                                                                  wire['attachments'][1]]}), '原投递信封不符')
            session = dict(side='GPT', day=day, releases=[record], 投递回执=[receipt])
            assert gate.previous_image_context([event], session, [receipt]) == (event, expected)
            with patch.object(gate, 'load_session', return_value=session):
                assert gate.previous_image_context([event], {'day': day + 1}, []) == (event, expected)
            with ExitStack() as stack:
                stubs = dict(verify_capability=None, hold_authority=None, backtrace_problems=[],
                             remote_session=(SimpleNamespace(git_dir=ledger.git_dir), head, [event]),
                             independent_question_problems=[], receipt_now={}, head_rules_differ=False,
                             record_version='图复测夹具', append_requirements=[], state_snapshot={})
                for name, value in stubs.items():
                    stack.enter_context(patch.object(gate, name, return_value=value))
                native = stack.enter_context(patch.object(gate, 'native_ok',
                                    return_value={'verified': True, 'previousImagesVerified': True}))
                failures['原端仅回复布尔'] = gate_refused(
                    lambda: gate.do_release(session, '事务', '', '已经核对，继续。', '夹具.md', 'sha',
                                            '夹具', [], gate.rules(), {}), '缺上一条图片的本次实际读回')
                assert native.call_count == 1 and native.call_args.args[2]['previousImageExpectation'] == expected
                assert not (ledger.git_dir / '831-gate-pending.json').exists()
        with closing(connection(service.db, True)) as con:
            actual = con.execute('SELECT identity,wire,receipt FROM delivery WHERE key=?', (original_key,)).fetchone()
        assert actual == old and sha_file(old_screen) == screenshot
    service.http.shutdown()
    service.http.server_close()
    assert sha_file(run.root / RUNTIME) == runtime
    print(json.dumps(dict(before=args.before, oldWireAndReceiptUnchanged=True, previousImages=2, rejected=failures,
                          nextReservationCalls=calls, originalWireSHA256=record['投递SHA256'],
                          screenshotSHA256=screenshot, protectedRuntimeSHA256=runtime,
                          programSHA256=sha_file(run.root / '发送闸门.py'),
                          receiverSHA256=sha_file(args.driver / '受控收件.py')), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
