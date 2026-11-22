"""外置 Git 的接管、续发、普通保存和远端读回回归。"""

import argparse
import contextlib
import datetime
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import 保存与日志读回复验 as test


SHOT = '手机课堂记录/D01-接管截图.png'
SHOT3 = '手机课堂记录/D01-另一次接管截图.png'
TIMELINE = '手机课堂记录/D01课堂时序.md'
BASE_NOTE = '仓外维护记录.txt'


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def gate_run(gate, args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = gate.main(args)
    return result, out.getvalue().strip()


def sync_run(synchronizer, args, expected):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), patch.object(sys, 'argv', ['协作同步.py', *args]):
        try:
            synchronizer.main()
        except RuntimeError as exc:
            assert expected in str(exc), (expected, str(exc))
            return {'命令': args, '返回码': 1, '输出': str(exc)}
    assert expected is None, (expected, out.getvalue())
    return {'命令': args, '返回码': 0, '输出': json.loads(out.getvalue())}


def load_sync(root, gate):
    def dispatch(action, options, files):
        cli = [action, *options]
        for file in sorted(files):
            cli.extend(['--文件', file])
        rc, output = gate_run(gate, cli)
        if rc:
            raise RuntimeError('闸门' + action + '未通过：\n' + output)

    module = test.load(root / gate.SYNC, 'sync831_fixture')
    module.check = lambda: 1
    module.print_brief = lambda: None
    module.gate_call = dispatch
    return module


def save_args(base, side, name, files, *, dry=False):
    return ['save', '--base', base, '--actor', side, '--message', name,
            *(['--dry-run'] if dry else []), *files]


def checkout(base, origin, source, label):
    path = base / label
    subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', str(source), str(path)], check=True)
    test.origin(path, origin)
    test.git(path, 'config', 'user.name', '831 Takeover Fixture')
    test.git(path, 'config', 'user.email', 'fixture@example.invalid')
    return path


def exercise(source, temp, proposed_patch, expected_repair):
    sender = test.init(temp / '原授课端')
    bare = test.init(temp / '日志与协作.git', bare=True)
    test.origin(sender, bare)
    helper = test.load(source / test.EVIDENCE, 'takeoversave_evidence')
    old_gate = test.install(source, sender, helper, proposed_patch)
    rule_sources = {'activities': [], 'materials': []}
    test.write_json(sender / old_gate.REGISTRY, rule_sources)
    test.write_json(sender / old_gate.RUNTIME, {'day': 1, 'formalStarted': False,
                                               'occupiedClock': {'day': 1, 'occupiedMinutes': 4}})
    test.write_json(sender / old_gate.FIGURES, {'items': []})
    old_token = '仓外原端令牌'
    issue = datetime.datetime.now(old_gate.BJ) - datetime.timedelta(minutes=1)
    at = issue.isoformat(timespec='seconds')
    switch_at = (issue + datetime.timedelta(seconds=20)).isoformat(timespec='seconds')
    test.write_json(sender / '授课权.json', {'holder': 'Claude', 'since': at, 'sessionHash': old_gate.sha_text(old_token),
                                              'history': [{'event': 'claim', 'actor': 'Claude', 'at': at,
                                                           'previousHolder': None, 'reason': None}]})
    write(old_gate.git_dir() / old_gate.SESSION_TOKEN, old_token.encode())
    old_gate.save_session({'day': 1, 'side': 'Claude', 'state': 'open', 'releases': [],
                           'segments': [{'宿主开课事件': '仓外开课夹具', '开始前放行数': 0}]})
    test.git(sender, 'add', '.')
    test.git(sender, 'commit', '-qm', '仓外完整安装基线')
    test.git(sender, 'push', '--quiet', 'origin', 'HEAD:refs/heads/main')
    installed = test.git(sender, 'rev-parse', 'HEAD')
    install_proof = helper.locate_installation(sender)
    assert install_proof['commit'] == installed

    requests = []
    delivered = {}
    shot_for_number = {}
    deny_saved_claim = False
    change_after_readback = False

    def host(gate):
        def response(side, operation, payload):
            requests.append((side, operation, payload))
            if operation == 'verify-installation':
                assert payload == install_proof
                return dict(verified=True, readbackVerified=True, independentInstallationReview=True,
                            authorizedInstaller='仓外基线', boundPayloadSHA256=helper.digest(payload))
            if operation == 'reserve-release':
                return dict(verified=True, reservationId='仓外原授权-' + payload['key'],
                            payloadSHA256=helper.digest(payload['wire']), noUnapprovedEvents=True,
                            studentContextVerified=True, previousImagesVerified=True, currentStageVerified=True,
                            clockVerified=True, requirementsVerified=True)
            if operation == 'deliver-release':
                ledger = gate.evidence.Ledger(gate.ROOT)
                log_head, rows = ledger.read(remember=False)
                event = next(row for row in rows if row['key'] == payload['key'])
                assert payload['eventSHA256'] == helper.digest(event) and payload['remoteHead'] == log_head
                ack = dict(delivered=True, messageId='仓外原消息-' + payload['key'],
                           payloadSHA256=helper.digest(payload['wire']), noUnapprovedEvents=True,
                           displayedAttachments=payload['wire']['attachments'])
                delivered[payload['key']] = (event, ack, payload['releaseCommit'])
                return ack
            if operation == 'verify-takeover-delivery':
                event, ack, _ = delivered[payload['event']['key']]
                assert payload['event'] == event and payload['shotSHA256'] == shot_for_number[event['record']['M']]
                return dict(ack, verified=True, recoveredAt=datetime.datetime.now(gate.BJ).isoformat(timespec='seconds'))
            if operation == 'verify-takeover-receipt':
                if not expected_repair:
                    assert payload['record'] == 1
                    return {'verified': True}
                number = payload['record']
                event, ack, release_commit = delivered[f'release:1:{number}']
                assert payload['event'] == event and payload['releaseCommit'] == release_commit
                assert payload['remoteRef'] == helper.BRANCH and payload['sha256'] == shot_for_number[number]
                assert payload['宿主回执']['messageId'] == ack['messageId']
                assert payload['takeoverCommit'] == switch_commit and payload['takeover']['event'] == 'takeover'
                if change_after_readback:
                    write(gate.ROOT / payload['截图'], b'different bytes after host readback')
                return dict(verified=True, readOnly=True, reconciledAtOriginalRevision=True,
                            boundPayloadSHA256=helper.digest(payload) if not deny_saved_claim else '不同载荷')
            if operation == 'replay-historical-release':
                record = payload['record']
                if record['M'] != 2:
                    return {'verified': False}
                assert record['端'] == 'GPT' and payload['rulePackage']['版本'] == payload['version']
                return dict(verified=True, reconciledAtOriginalRevision=True, releaseSHA256=helper.digest(record))
            raise AssertionError((side, operation, payload))
        return response

    def local_gate(gate):
        test.fixture_prerequisites(gate)
        gate.verify_capability = lambda side: None
        gate.receipt_now = lambda: {}
        gate.evidence.host_request = host(gate)

    local_gate(old_gate)
    old_gate.now = lambda: at
    old_sync = load_sync(sender, old_gate)
    write(sender / BASE_NOTE, '最后一次普通保存。\n'.encode())
    initial = sync_run(old_sync, save_args(installed, 'Claude', '最后一次普通保存', [BASE_NOTE]), None)
    saved_before_takeover = initial['输出']['commit']

    def release(gate, label):
        session = gate.load_session(1)
        draft = f'发送闸门/会话/草稿/第01天/{label}.md'
        write(gate.ROOT / draft, f'---\n类型：事务\n---\n{label}\n'.encode())
        number, record = gate.do_release(session, '事务', '', label, draft,
                                         gate.sha_file(gate.ROOT / draft), '当场', [], {}, {})
        return record, draft

    older, old_draft = release(old_gate, '仓外原端已送达')
    assert older['M'] == 1 and (sender / old_draft).is_file()
    assert not test.git(sender, 'ls-tree', 'HEAD', '--', old_draft)
    receiver = checkout(temp, bare, sender, '新授课端')
    new_gate = test.load(receiver / test.CORE, 'gate831_takeover_save')
    local_gate(new_gate)
    new_sync = load_sync(receiver, new_gate)
    new_sync.now = lambda: switch_at
    taken = sync_run(new_sync, ['start', '--actor', 'GPT', '--takeover', '仓外断线接管夹具'], None)
    switch_commit = taken['输出']['nextBase']
    assert test.git(receiver, 'rev-parse', 'HEAD^') == saved_before_takeover
    assert not (receiver / old_draft).exists() and not (receiver / older['运行账快照']).exists()
    assert not new_gate.local_log()

    original_shot = b'fixture screenshot loaded by the independent test host\n'
    write(receiver / SHOT, original_shot)
    shot_for_number[1] = new_gate.sha_file(receiver / SHOT)
    results = {'接管补记': test.cli(new_gate, ('接管补记', '--截图', SHOT, '--编号', '1'), 0, '绑定截图 1 条')}
    original_session = (new_gate.session_path(1)).read_bytes()
    assert new_gate.load_session(1)['releases'] == [older]
    write(receiver / TIMELINE, '- 10:01 从原端截图补记 第1天·第1条\n'.encode())
    earlier_save_receipts = (receiver / test.SAVE_FILE).read_bytes()
    dry = save_args(switch_commit, 'GPT', '恢复截图普通保存', [SHOT, TIMELINE], dry=True)
    if not expected_repair:
        results['旧版普通保存失败'] = sync_run(new_sync, dry, '核不回留档草稿')
        assert '运行账快照' in results['旧版普通保存失败']['输出']
        assert test.git(receiver, 'rev-parse', 'HEAD') == switch_commit
        return results

    write(receiver / SHOT, b'changed screenshot')
    results['换图拒绝'] = sync_run(new_sync, dry, '接管截图缺失或字节已变')
    write(receiver / SHOT, original_shot)
    change_after_readback = True
    results['宿主核回期间换图拒绝'] = sync_run(new_sync, dry, '接管截图在核回期间发生变化')
    change_after_readback = False
    write(receiver / SHOT, original_shot)
    deny_saved_claim = True
    results['宿主回执未绑定拒绝'] = sync_run(new_sync, dry, '接管回执未绑定原放行')
    deny_saved_claim = False
    edited = new_gate.load_session(1)
    edited['接管回执'].clear()
    new_gate.save_session(edited)
    results['缺接管回执拒绝'] = sync_run(new_sync, dry, '没有本地放行日志或校验不符')
    edited['releases'].clear()
    new_gate.save_session(edited)
    results['丢放行拒绝'] = sync_run(new_sync, dry, '远端放行日志未核回')
    write(new_gate.session_path(1), original_session)
    assert (receiver / test.SAVE_FILE).read_bytes() == earlier_save_receipts
    assert test.git(receiver, 'rev-parse', 'HEAD') == switch_commit

    results['仅补记的普通保存演练'] = sync_run(new_sync, dry, None)
    continuation, new_draft = release(new_gate, '仓外接管端后续正常放行')
    assert continuation['M'] == 2 and continuation['放行前']['previousPost'] == older['放行后摘要']
    write(receiver / TIMELINE, ('- 10:01 从原端截图补记 第1天·第1条\n'
                                '- 10:02 真实接续放行 第1天·第2条\n').encode())
    original_new_draft = (receiver / new_draft).read_bytes()
    write(receiver / new_draft, b'changed local draft')
    results['本端正常稿仍严格校验'] = sync_run(new_sync, dry, '核不回留档草稿：' + new_draft)
    write(receiver / new_draft, original_new_draft)
    results['日报'] = test.cli(new_gate, ('日报',), 0)
    report = (new_gate.REPORT / '第01天.md').read_text()
    assert any(line.startswith('- 第1条') and '按截图补记' in line for line in report.splitlines())
    assert any(line.startswith('- 第2条') and '按截图补记' not in line for line in report.splitlines())
    requests.clear()
    results['补记与正常放行一起普通保存并读回'] = sync_run(
        new_sync, save_args(switch_commit, 'GPT', '保存截图和接续放行', [SHOT, TIMELINE]), None)
    after = results['补记与正常放行一起普通保存并读回']['输出']['commit']
    assert test.git(bare, 'rev-parse', 'refs/heads/main') == after
    assert {payload['record']['M'] for _, op, payload in requests if op == 'replay-historical-release'} == {2}
    assert {payload['record'] for _, op, payload in requests if op == 'verify-takeover-receipt'} == {1}
    saved = json.loads(test.git(bare, 'show', f'{after}:发送闸门/会话/第01天.json'))
    assert saved['releases'] == [older, continuation] and len(saved['接管回执']) == 1
    assert new_gate.backtrace_problems() == [] and not test.git(receiver, 'status', '--porcelain')
    assert not (receiver / old_draft).exists() and (receiver / new_draft).exists()
    assert (receiver / new_gate.RUNTIME).read_bytes() == (sender / old_gate.RUNTIME).read_bytes()
    results['保存身份'] = {'接管提交': switch_commit, '原普通保存': saved_before_takeover, '接管普通保存': after,
                           '远端已读回原放行': True, '本端只正常回放': [2], '原端只取真实接管回执': [1]}

    # 旧端文件后来可取回时，按普通保存留档。已经留档的草稿不能使用缺稿豁免删除。
    old_draft_bytes = (sender / old_draft).read_bytes()
    write(receiver / old_draft, old_draft_bytes)
    archived = sync_run(new_sync, save_args(after, 'GPT', '补存后来取回的旧端原稿', [old_draft]), None)
    after = archived['输出']['commit']
    assert new_gate.head_bytes(old_draft) == old_draft_bytes
    (receiver / old_draft).unlink()
    results['已保存的接管草稿被删仍拒绝'] = sync_run(
        new_sync, save_args(after, 'GPT', '保护已留档原稿', [old_draft], dry=True), '核不回留档草稿：' + old_draft)
    write(receiver / old_draft, old_draft_bytes)

    third, _ = release(new_gate, '后来独立的未保存放行')
    assert third['M'] == 3
    stale_root = checkout(temp, bare, receiver, '无新接管授权的检出')
    stale_gate = test.load(stale_root / test.CORE, 'gate831_stale_takeover')
    local_gate(stale_gate)
    write(stale_gate.git_dir() / stale_gate.SESSION_TOKEN, new_gate.token().encode())
    write(stale_root / SHOT3, b'another independent fixture screenshot\n')
    shot_for_number[3] = stale_gate.sha_file(stale_root / SHOT3)
    stale_bytes = stale_gate.session_path(1).read_bytes()
    results['最后保存之后无新接管则拒绝'] = test.cli(stale_gate, ('接管补记', '--截图', SHOT3, '--编号', '3'), 1,
                                                    '当前接管须晚于最后保存回执')
    assert stale_gate.session_path(1).read_bytes() == stale_bytes
    assert not stale_gate.evidence.Ledger(stale_root).anchor.exists()
    assert test.git(stale_root, 'rev-parse', 'HEAD') == after

    lock_path = stale_root / '授课权.json'
    original_lock = lock_path.read_bytes()
    write(lock_path, original_lock + b'\n')
    test.git(stale_root, 'add', '授课权.json')
    test.git(stale_root, 'commit', '-qm', '仓外误存相同锁文件，未追加接管')
    rewritten = test.git(stale_root, 'rev-parse', 'HEAD')
    assert rewritten != after and test.git(stale_root, 'rev-parse', 'HEAD^') == after
    assert json.loads(original_lock) == json.loads(lock_path.read_bytes())
    results['保存后仅重写同一锁仍拒绝'] = test.cli(stale_gate, ('接管补记', '--截图', SHOT3, '--编号', '3'), 1,
                                                   '当前接管须晚于最后保存回执')
    assert stale_gate.session_path(1).read_bytes() == stale_bytes
    assert not stale_gate.evidence.Ledger(stale_root).anchor.exists()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--patch', type=Path)
    parser.add_argument('--expect-repair', action='store_true')
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    patch_file = args.patch.resolve(strict=True) if args.patch else None
    test.configure_git()
    with tempfile.TemporaryDirectory(prefix='验证-') as tmp:
        result = exercise(source, Path(tmp), patch_file, args.expect_repair)
    print(json.dumps({'候选发送闸门SHA256': hashlib.sha256((source / test.CORE).read_bytes()).hexdigest(),
                      '补丁SHA256': hashlib.sha256(patch_file.read_bytes()).hexdigest() if patch_file else None, '测试': result,
                      '边界': '本地 Git 真实接管、保存、推送和读回；原生宿主与课程事实使用仓外夹具。'},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
