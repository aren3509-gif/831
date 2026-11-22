"""用原核稿与放行入口复验 7.4 作答期事务，在仓外 Git 和 SQLite 收件。"""

import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch

import 保存与日志读回复验 as fixture


STAGE = 'R5-FIRST:B2#ROUND#GUIDED-WRITE'
BODY = '收到，稍等'
KEY = 'release:1:1'


def draft(gate, label, body):
    path = gate.SESS / '草稿' / '第01天' / (label + '.md')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\n类型：事务\n写稿人：仓外工程复验\n---\n' + body, encoding='utf-8')
    return gate.rel(path)


def run_gate(gate, *args):
    console = io.StringIO()
    with contextlib.redirect_stdout(console):
        code = gate.main(list(args))
    return code, console.getvalue()


def read_delivery(db):
    with contextlib.closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as reader:
        return reader.execute('select id, commit_id, event_sha256, wire from delivery order by id').fetchall()


def run(source, work, base):
    client = work / '私有检出'
    bare = fixture.init(work / '裸库', bare=True)
    db = work / '收件.sqlite'
    fixture.git(work, 'clone', '--quiet', '--shared', '--no-checkout', str(source), str(client))
    fixture.origin(client, bare)
    fixture.git(client, 'checkout', '--quiet', '--detach', base)
    fixture.git(client, 'config', 'user.name', '831 Local Fixture')
    fixture.git(client, 'config', 'user.email', 'fixture@example.invalid')
    gate = fixture.load(client / fixture.CORE, 'transaction76_gate')
    original = gate.sha_file(source / gate.RUNTIME)
    assert gate.sha_file(client / gate.RUNTIME) == original
    runtime = gate.runtime()
    assert runtime['currentStageId'] == STAGE
    stages = {stage['stageId']: stage for stage in gate.day_stages(gate.registry(), 1)}
    assert 'write' in stages[STAGE]['kind'] and STAGE not in runtime['activeAttempts']
    assert not gate.answering_now(runtime, gate.load_session(1))
    runtime['activeAttempts'][STAGE] = {'attemptId': '仓外作答期试验-1', 'writeClosed': False}
    gate.save_json(client / gate.RUNTIME, runtime)
    runtime_sha = gate.sha_file(client / gate.RUNTIME)
    session = gate.load_session(1)
    assert session['state'] == 'none' and not session['releases']
    session.update(state='open', side='GPT', segments=[{'端': 'GPT', '开始前放行数': 0}])
    gate.save_session(session)
    assert gate.answering_now(gate.runtime(), gate.current_session())
    (gate.git_dir() / gate.SESSION_TOKEN).write_text('仅仓外7.4作答期复验', encoding='utf-8')
    good = draft(gate, '合法事务', BODY)
    bad = draft(gate, '夹带提示', '收到，记得先列式。')

    with contextlib.closing(sqlite3.connect(db)) as connection, connection:
        connection.execute('create table delivery(id text primary key, commit_id text unique, '
                           'event_sha256 text, wire blob)')

    operations = []
    reservation = '仓外7.4预留-1'
    expected_wire = {'text': '收到，稍等\n\n✅ 第1天·第1条', 'attachments': []}

    def host(side, operation, payload):
        assert side == 'GPT'
        operations.append(operation)
        if operation == 'reserve-release':
            assert payload['key'] == KEY and payload['wire'] == expected_wire, payload['wire']
            assert payload['approvedHead'] == base and payload['intent']['type'] == '事务'
            assert payload['state']['answering'] is True and payload['state']['currentStageId'] == STAGE
            assert payload['state']['runtimeSHA256'] == runtime_sha
            assert payload['previousDelivery'] == [] and payload['pendingRequirements'] == []
            return dict(verified=True, reservationId=reservation, payloadSHA256=gate.evidence.digest(expected_wire),
                        noUnapprovedEvents=True, studentContextVerified=True, previousImagesVerified=True,
                        currentStageVerified=True, clockVerified=True, requirementsVerified=True)
        assert operation == 'deliver-release', operation
        assert payload['key'] == KEY and payload['reservation'] == reservation
        ref, commit = payload['remoteRef'], payload['releaseCommit']
        assert ref == gate.evidence.BRANCH
        assert fixture.git(bare, 'rev-parse', ref) == commit == payload['remoteHead']
        event = json.loads(fixture.git(bare, 'show', commit + ':event.json'))
        assert event['key'] == KEY and event['record']['宿主预留'] == reservation and event['body'] == BODY
        assert gate.evidence.digest(event) == payload['eventSHA256']
        assert event['record']['投递SHA256'] == gate.evidence.digest(expected_wire)
        assert payload['wire'] == expected_wire
        raw = gate.evidence.encoded(payload['wire'])
        with contextlib.closing(sqlite3.connect(db)) as connection, connection:
            connection.execute('insert into delivery values (?,?,?,?)',
                               (KEY, commit, payload['eventSHA256'], raw))
        assert read_delivery(db) == [(KEY, commit, payload['eventSHA256'], raw)]
        return dict(delivered=True, messageId=KEY, payloadSHA256=hashlib.sha256(raw).hexdigest(),
                    noUnapprovedEvents=True, displayedAttachments=[])

    # 外部产品身份与安装回溯属于夹具边界，原规则、核稿、Git 及本地投递记账保留。
    with patch.object(gate, 'verify_capability'), patch.object(gate, 'hold_authority'), \
            patch.object(gate, 'backtrace_problems', return_value=[]), \
            patch.object(gate.evidence, 'host_request', side_effect=host):
        rejected, refused = run_gate(gate, '核', bad)
        assert rejected == 1 and '[F19]' in refused, refused
        assert operations == [] and read_delivery(db) == []
        assert gate.evidence.Ledger(client).read() == (None, [])
        accepted, delivered = run_gate(gate, '核', good)
        assert accepted == 0 and delivered.rstrip() == expected_wire['text'], delivered
        assert operations == ['reserve-release', 'deliver-release']

    stored = gate.load_session(1)
    record, = stored['releases']
    receipt, = gate.existing_delivery_receipts(stored)
    owner_log, = gate.local_log()
    head, events = gate.evidence.Ledger(client).read()
    event, = events
    delivery, = read_delivery(db)
    assert head == delivery[1] and event['record'] == record and record['hmac'] == gate.sign(record)
    assert json.loads(owner_log)['hmac'] == record['hmac']
    assert record['审查'] == [] and record['放行前']['answering'] is True and record['类型'] == '事务'
    assert json.loads(delivery[3]) == expected_wire and event['key'] == receipt['messageId'] == delivery[0]
    assert hashlib.sha256(delivery[3]).hexdigest() == receipt['payloadSHA256'] == record['投递SHA256']
    assert gate.sha_file(client / record['运行账快照']) == gate.sha_file(client / gate.RUNTIME) == runtime_sha
    assert gate.sha_file(source / gate.RUNTIME) == original
    assert not (gate.git_dir() / '831-gate-pending.json').exists()
    assert fixture.git(client, 'rev-parse', 'HEAD') == base
    assert fixture.git(bare, 'for-each-ref', '--format=%(refname)') == gate.evidence.BRANCH
    return {
        '通过': True, '原程序SHA256': gate.sha_file(client / fixture.CORE), '固定提交': base,
        '故障对照': {'返回码': rejected, '原诊断': refused.strip(), '未预留且无放行或收件': True},
        '实际放行': {'返回码': accepted, '原输出': delivered.rstrip(), '实际作答值': True, '审单数': 0,
                 '阶段': STAGE, '放行提交': head, '事件SHA256': delivery[2], '收件行数': 1, '回执': receipt},
        '保真': {'原运行账SHA256': original, '本地开立作答试验后运行账SHA256': runtime_sha,
               '原运行账未变': True, '本地放行时运行账与快照一致': True, '待核回记录已清': True},
        '证据落点': {'实际裸库': str(bare), '实际SQLite收件库': str(db)},
        '范围': '私有检出用当前已登记写阶段建立未完试验尝试。原核、预留约束、专用日志追加和回读、正式回执字段检查、会话记账真实执行。宿主协议对端为持久工程收件器，端能力、授课权和安装回溯使用仓外夹具。',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--commit')
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    fixture.configure_git()
    base = args.commit or fixture.git(source, 'rev-parse', 'HEAD')
    work = Path(tempfile.mkdtemp(prefix='831-7.4-transaction-'))
    try:
        print(json.dumps(run(source, work, base), ensure_ascii=False, indent=2))
    except (AssertionError, subprocess.CalledProcessError) as error:
        raise RuntimeError('仓外复验检出保留于 ' + str(work)) from error


if __name__ == '__main__':
    main()
