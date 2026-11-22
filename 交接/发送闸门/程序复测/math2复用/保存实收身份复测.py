"""复用数学二实发核对的同编号原收件身份用例，执行 831 普通保存对账。"""
import argparse
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from 仓外占用时钟 import clock_runtime
from 会话保存复验 import load


def verify(source, temporary, before_patch):
    helper = load(Path(__file__).resolve().parents[1] / '第三条复验.py', 'receipt_fixture')
    run = helper.Fixture(source, temporary)
    gate, root = run.g, run.root
    sync = load(root / gate.SYNC, 'receipt_sync')
    original_host = gate.evidence.host_request
    results = []

    def host(side, action, request):
        if action != 'replay-historical-release':
            return original_host(side, action, request)
        record = request['record']
        key = f"release:{record['day']}:{record['M']}"
        with contextlib.closing(sqlite3.connect(run.db.as_uri() + '?mode=ro', uri=True)) as database:
            event_commit, wire = database.execute('SELECT oid, wire FROM delivery WHERE key = ?', (key,)).fetchone()
        event = json.loads(run.git('--git-dir', str(run.bare), 'show', event_commit + ':event.json'))
        assert event['record'] == record and gate.sha_bytes(wire) == record['投递SHA256']
        return dict(verified=True, reconciledAtOriginalRevision=True, releaseSHA256=gate.evidence.digest(record))

    gate.evidence.host_request = host

    def begin(day):
        current = clock_runtime(gate.class_gate().recovery, gate.registry(), day, 2,
                                completedStages={}, frozenDrafts={})
        helper.put(root / gate.RUNTIME, current)
        run.clocks[day] = current
        run.lesson_state(day, 'open')
        return root / f'手机课堂记录/D{day}课堂时序.md'

    def deliver(day, timeline):
        draft = run.transaction(day, '收到。', f'实收身份核对-第{day}天')
        run.entry('通过正常核并投递', ['核', draft], reason=f'第{day}天·第1条', save=False)
        timeline.write_text(f'# 合成课堂时序\n- 08:02 ✅ 第{day}天·第1条 【测试】收到。\n', encoding='utf-8')

    receipt_path = gate.ADD / '对账回执.json'

    def reconcile(label, expected=''):
        def contents():
            return receipt_path.read_bytes() if receipt_path.exists() else None

        baseline = contents()
        args = ['对账', '--写回执']
        for path in sorted(sync.changed_paths()):
            args.extend(['--文件', path])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = gate.main(args)
        line = output.getvalue().strip()
        rejected = bool(expected and not before_patch)
        assert code == int(rejected), (label, code, line)
        assert (expected if rejected else '保存对账通过') in line, (label, line)
        written = contents() != baseline
        assert written != rejected, (label, written)
        results.append(dict(用例=label, 返回码=code, 写回执=written, 输出=line))
        if expected and not rejected:
            # 旧程序单独验出缺口后，恢复测试仓的对账回执以便下一例。
            if baseline is None:
                receipt_path.unlink()
            else:
                receipt_path.write_bytes(baseline)

    first_timeline = begin(1)
    run.commit('仓外同编号实收身份基线')
    deliver(1, first_timeline)
    reconcile('首日正常实收并保存')
    run.commit('仓外保存首日原投递回执')
    first_path = gate.session_path(1)
    first_bytes = first_path.read_bytes()
    original = gate.load_session(1)
    changed = deepcopy(original)
    changed['投递回执'][0]['messageId'] = '隔离测试：另一个平台消息号'
    gate.save_session(changed)
    assert gate.existing_delivery_receipts(changed)[0]['messageId'] != original['投递回执'][0]['messageId']
    reconcile('同日替换已保存编号的原平台消息号', '已保存的直接投递回执只许追加')
    first_path.write_bytes(first_bytes)

    second_timeline = begin(2)
    deliver(2, second_timeline)
    gate.save_session(changed)
    reconcile('次日普通保存时替换首日原平台消息号', '第1天已保存的直接投递回执被改动或删减')
    lost = dict(original, 投递回执=[])
    gate.save_session(lost)
    reconcile('次日普通保存时删去首日原直接回执', '第1天已保存的直接投递回执被改动或删减')
    first_path.write_bytes(first_bytes)
    reconcile('次日保留首日原回执且正常保存')
    assert first_path.read_bytes() == first_bytes

    with contextlib.closing(sqlite3.connect(run.db.as_uri() + '?mode=ro', uri=True)) as database:
        delivered = database.execute('SELECT key FROM delivery ORDER BY rowid').fetchall()
    assert delivered == [('release:1:1',), ('release:2:1',)]
    return dict(送达=[row[0] for row in delivered], 代码SHA256=gate.sha_file(root / '发送闸门.py'),
                版本=('增量前' if before_patch else '应用增量后'), 结果=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--增量前', action='store_true')
    args = parser.parse_args()
    os.environ.update(GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    source = args.candidate.resolve(strict=True)
    commit = subprocess.check_output(['git', '-C', source, 'rev-parse', 'HEAD'], text=True).strip()
    with tempfile.TemporaryDirectory(prefix='831-原实收回执-') as directory:
        measured = verify(source, Path(directory), args.增量前)
    print(json.dumps(dict(基准提交=commit, **measured), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
