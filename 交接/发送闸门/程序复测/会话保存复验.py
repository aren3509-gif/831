#!/usr/bin/env python3
"""Check classroom record consistency in a disposable checkout and local readback fixture."""
import argparse
import contextlib
from copy import deepcopy
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch

from 仓外占用时钟 import clock_runtime



def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test(module, source, temp):
    fixture = module.Fixture(source, temp)
    root = fixture.root
    gate = load(root / '发送闸门.py', 'record_save_gate')
    fixture.g = gate
    sync = load(root / gate.SYNC, 'record_save_sync')
    runtime = root / gate.RUNTIME
    receipt = root / sync.GATE_RECEIPT
    timeline = root / '手机课堂记录/D1课堂时序.md'
    tracks = []
    runtime_state = clock_runtime(gate.class_gate().recovery, gate.registry(), 1, 2,
                                  completedStages={}, frozenDrafts={})
    module.put(runtime, runtime_state)
    timeline.write_text('# 合成课堂时序\n', encoding='utf-8')
    fixture.lesson_state(1, 'open')
    fixture.commit('仓外合成测试初始状态')
    anchor = fixture.git('rev-parse', 'HEAD').decode().strip()
    # Isolate platform-only prerequisites. The checkout, append log, record hash, and readback are real local artifacts.
    gate.checked_installation = lambda: anchor
    gate.verify_capability = lambda _side: None
    gate.hold_authority = lambda _side: None
    gate.token = lambda: '本地会话记录测试专用'
    gate.receipt_now = lambda: {'pendingCandidates': []}

    def host(side, operation, payload):
        if operation in ('reserve-release', 'deliver-release'):
            return fixture.host(side, operation, payload)
        if operation != 'replay-historical-release':
            raise gate.GateError('本地夹具无该操作')
        record = payload['record']
        key = 'release:%d:%d' % (record['day'], record['M'])
        with contextlib.closing(sqlite3.connect(fixture.db.as_uri() + '?mode=ro', uri=True)) as conn:
            row = conn.execute('SELECT oid, wire FROM delivery WHERE key = ?', (key,)).fetchone()
        gate.need(row is not None, '仓外SQLite没有该条原始投递')
        event = json.loads(fixture.git('--git-dir', str(fixture.bare), 'show', row[0] + ':event.json'))
        gate.need(record == event['record'] and payload['version'] == event['record']['规则版本'],
                  '仓外原始投递记录或规则版本不一致')
        wire = json.loads(row[1])
        assert wire['text'] == gate.printable(event['body'], record['day'], record['M'])
        assert gate.evidence.digest(wire) == record['投递SHA256']
        assert gate.sha_file(root / record['运行账快照']) == record['放行前']['runtimeSHA256']
        assert payload['rulePackage']['文件SHA256'] == gate.rule_manifest()
        failures, _, _ = gate.body_checks(event['body'], record['类型'], record['day'], gate.rules(), gate.registry(),
                                          answering=record['放行前']['answering'])
        assert not failures, failures
        return dict(verified=True, reconciledAtOriginalRevision=True, releaseSHA256=gate.evidence.digest(record))

    gate.evidence.host_request = host

    def gate_call(action, options, paths):
        args = [action, *options]
        for path in sorted(paths):
            args.extend(['--文件', path])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = gate.main(args)
        print(output.getvalue(), end='')
        sync.demand(rc == 0, '仓外闸门对账拒绝')

    def reconcile(label, expected='', write=False):
        paths = sync.changed_paths()
        parents = fixture.git('rev-parse', 'HEAD')
        prior = receipt.read_bytes() if receipt.is_file() else None
        output = io.StringIO()
        result = 0
        with patch.object(sync, 'gate_call', gate_call), contextlib.redirect_stdout(output):
            try:
                with sync.reconcile_for_save(paths, not write, False, False):
                    pass
            except RuntimeError as exc:
                if str(exc) != '仓外闸门对账拒绝':
                    raise
                result = 1
        messages = output.getvalue().strip()
        if expected:
            assert result == 1 and expected in messages, (label, result, messages)
        else:
            assert result == 0 and '保存对账通过' in messages, (label, result, messages)
        assert fixture.git('rev-parse', 'HEAD') == parents
        if not write or expected:
            assert (receipt.read_bytes() if receipt.is_file() else None) == prior
            assert paths == sync.changed_paths()
        else:
            latest = gate.load_json(receipt)['items'][-1]
            assert latest['父提交'] == parents.decode().strip()
            assert paths <= latest['文件'].keys()
        tracks.append({'用例': label, '退出码': result, '对账输出': messages})

    registered_stage = next(s['stageId'] for s in gate.day_stages(gate.registry(), 1)
                            if s['kind'] == 'teach-demonstrate')
    baseline_timeline = timeline.read_bytes()
    study_note = root / '学习记录/每日学习/第01天-隔离测试.md'
    missing_progress = deepcopy(runtime_state)
    missing_progress['completedStages'][registered_stage] = {'id': registered_stage}
    module.put(runtime, missing_progress)
    study_note.write_text('- 08:01 【测试】学习记录未取得放行。\n', encoding='utf-8')
    timeline.write_bytes(baseline_timeline + '- 08:01 【测试】课堂事件无放行。\n'.encode())
    reconcile('7.3-1 学习记录及运行账推进缺对应放行', '没有对应放行', write=True)
    assert '没有任何放行' in tracks[-1]['对账输出'] and '新时序行没带编号' in tracks[-1]['对账输出']
    study_note.unlink()
    module.put(runtime, runtime_state)
    timeline.write_bytes(baseline_timeline)

    draft = fixture.transaction(1, '收到。', '对账-事务一')
    fixture.entry('正常核及投递第1天第1条', ['核', draft], reason='第1天·第1条')
    first_session = gate.load_session(1)
    first_record, = first_session['releases']
    first_path = gate.session_path(1)
    timeline.write_bytes(baseline_timeline + '- 08:02 ✅ 第1天·第1条 【测试】收到。\n'.encode())
    reconcile('正例 同日事务对应编号，普通保存 dry-run')
    reconcile('正例 真实对账生成父提交和文件摘要回执', write=True)
    fixture.commit('仓外普通存档第一条')
    assert gate.backtrace_problems() == []

    pending_answer = root / '手机课堂记录/D1-测试待核作答原文.txt'
    pending_answer.write_text('[测试] 这是尚未核答的学生原稿。\n', encoding='utf-8')
    reconcile('7.3-5 已普通保存后同日新作答文件无收稿及核答', '新增作答文件未绑定唯一活动、尝试及先收后核', write=True)
    student_text = pending_answer.read_text(encoding='utf-8')
    student_id = '隔离消息-同日补写'
    teaching_task = next(item for item in gate.registry()['learningTasks']
                         if item.get('writeStageId') and item.get('checkStageId'))
    binding = dict(activityId='隔离作答活动', attemptId='隔离尝试', writeStageId=teaching_task['writeStageId'],
                   checkStageId=teaching_task['checkStageId'])
    frozen = dict(frozen=True, actualDraft=student_text, attachmentRefs=[], draftVersionId='隔离稿版本',
                  submittedAsFinal=True, studentMessage=dict(messageId=student_id, text=student_text),
                  intentReview=dict(intent='final', sourceMessageId=student_id, quotedEvidence=student_text.strip(),
                                    reason='本次仅准备结构完整的合成输入', completionBasis='explicitFinalSubmission'),
                  taskBinding=binding)
    frozen['draftContentSHA256'] = gate.class_gate().draft_content_sha256(frozen)
    frozen['submissionBinding'] = dict(sourceMessageId=student_id, draftVersionId=frozen['draftVersionId'],
                                       draftContentSHA256=frozen['draftContentSHA256'], actualSourceInspection='隔离输入')
    assert not gate.class_gate().check_final_frozen_submission(frozen)
    pending_runtime = dict(runtime_state, frozenDrafts={'隔离冻结键': frozen})
    module.put(runtime, pending_runtime)
    reconcile('7.3-5 已普通保存后同日补入结构有效的新冻结稿，无可信收稿', '新增冻结稿缺本活动本尝试的收稿', write=True)
    module.put(runtime, runtime_state)
    pending_answer.unlink()

    draft2 = fixture.transaction(1, '稍等。', '对账-事务二')
    fixture.entry('正常续段核及投递第1天第2条', ['核', draft2], reason='第1天·第2条')
    second_session = gate.load_session(1)
    current_timeline = timeline.read_bytes()
    timeline.write_bytes(current_timeline + '- 08:03 ✅ 第1天·第2条 【测试】稍等。\n'.encode())
    for label, expected in (
        ('照抄上一条放行前状态', '放行前状态与上一条衔接不上'),
        ('无效规则版本', '规则版本未登记'),
        ('删去放行前状态', '放行前状态与上一条衔接不上'),
    ):
        inconsistent = deepcopy(second_session)
        record = inconsistent['releases'][-1]
        if label == '照抄上一条放行前状态':
            record['放行前'] = deepcopy(first_record['放行前'])
        elif label == '无效规则版本':
            record['规则版本'] = 'test-invalid-version'
        else:
            del record['放行前']
        module.put(first_path, inconsistent)
        reconcile('7.3-2 ' + label, expected, write=True)
        assert '远端放行日志与本端会话不符' in tracks[-1]['对账输出']
    module.put(first_path, second_session)

    second_path = root / draft2
    second_body = second_path.read_bytes()
    second_path.write_bytes(second_body + '\n'.encode())
    reconcile('7.3-3 当天放行后改草稿', '放行核不回留档草稿', write=True)
    second_path.write_bytes(second_body)
    modified = deepcopy(second_session)
    del modified['releases'][0]
    module.put(first_path, modified)
    reconcile('7.3-3 同日早先已保存放行行缺失', '旧放行被改动或删减', write=True)
    module.put(first_path, second_session)
    timeline.write_bytes(current_timeline + '- 08:03 ✅ 第2天·第2条 【测试】错日的时序。\n'.encode())
    reconcile('7.3-4 时序引用其他课程日编号', '时序行引用了不存在的编号：第2天·第2条', write=True)
    timeline.write_bytes(current_timeline + '- 08:03 ✅ 第1天·第2条 【测试】稍等。\n'.encode())
    reconcile('正例 恢复草稿、会话和正确引用后可保存续段', write=True)
    fixture.commit('仓外普通存档第二条')
    assert gate.backtrace_problems() == []

    first_day_bytes = first_path.read_bytes()
    runtime_state = clock_runtime(gate.class_gate().recovery, gate.registry(), 2, 2,
                                  completedStages={}, frozenDrafts={})
    module.put(runtime, runtime_state)
    fixture.lesson_state(2, 'open')
    next_path = gate.session_path(2)
    next_session = gate.load_session(2)
    draft3 = fixture.transaction(2, '收到。', '对账-次日事务')
    fixture.entry('正常核及投递第2天第1条', ['核', draft3], reason='第2天·第1条')
    next_body = next_path.read_bytes()
    next_timeline = root / '手机课堂记录/D2课堂时序.md'
    next_timeline.write_text('# 合成课堂时序\n- 08:02 ✅ 第2天·第1条 【测试】收到。\n', encoding='utf-8')
    reconcile('正例 日号正确的跨日普通保存 dry-run')

    module.put(next_path, dict(next_session, day=1))
    reconcile('7.3-4 会话内课程日号与运行账日号不同', '会话的课程日号与应核日期不符', write=True)
    next_path.write_bytes(next_body)

    first_path.unlink()
    reconcile('7.3-3 次日保存时旧日会话缺失', '第1天已保存的放行记录被改动或删减', write=True)
    first_path.write_bytes(first_day_bytes)
    first_draft = root / draft
    first_bytes = first_draft.read_bytes()
    first_draft.write_bytes(first_bytes + '\n'.encode())
    reconcile('7.3-3 次日保存时旧日留档草稿变化', '第1天第1条放行核不回留档草稿', write=True)
    first_draft.write_bytes(first_bytes)
    reconcile('正例 两日历史俱全，下一日普通保存可生成记录', write=True)
    fixture.commit('仓外第2天普通存档')
    assert gate.backtrace_problems() == []

    with contextlib.closing(sqlite3.connect(fixture.db.as_uri() + '?mode=ro', uri=True)) as conn:
        deliveries = conn.execute('SELECT key, oid, wire FROM delivery ORDER BY rowid').fetchall()
    _, releases = gate.evidence.Ledger(root).read()
    assert len(deliveries) == len(releases) == 3
    for (key, oid, wire), event in zip(deliveries, releases, strict=True):
        assert key == event['key'] and gate.sha_bytes(wire) == event['record']['投递SHA256']
        assert json.loads(fixture.git('--git-dir', str(fixture.bare), 'show', oid + ':event.json')) == event
    return dict(发送闸门SHA256=gate.sha_file(root / '发送闸门.py'),
                对账用例=tracks, 原始SQLite和验收Git放行逐字核对=len(releases), 本地证据提交=3,
                作用范围='正常核、对账命令和协作普通保存对账流程。本地裸 Git 与独立 SQLite 读回；宿主能力、持权和安装入口为受控测试边界。',
                正式远端写入=0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path, help='已导出的候选目录')
    parser.add_argument('--fixtures', type=Path, required=True, help='已有程序复测目录')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    os.environ['GIT_ALLOW_PROTOCOL'] = 'file'
    os.environ['GIT_CONFIG_NOSYSTEM'] = '1'
    os.environ['GIT_CONFIG_GLOBAL'] = os.devnull
    os.environ['GIT_OPTIONAL_LOCKS'] = '0'
    source = args.source.resolve(strict=True)
    module = load(args.fixtures.resolve(strict=True) / '第三条复验.py', 'record_save_receiver_fixture')
    with tempfile.TemporaryDirectory(prefix='复验-') as temp:
        result = test(module, source, Path(temp))
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(rendered, encoding='utf-8')
    else:
        print(rendered, end='')


if __name__ == '__main__':
    main()
