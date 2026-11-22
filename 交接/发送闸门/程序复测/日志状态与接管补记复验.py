"""用仓外本地 Git 镜像验证日志查询、接管凭据和锚点。"""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import 保存与日志读回复验 as fixture


CLI_LOG = ('放行日志核验',)
SHOT2 = '手机课堂记录/第2条仓外凭据.txt'
SHOT3 = '手机课堂记录/第3条仓外凭据.txt'
TAKEOVER = ('接管补记', '--截图', SHOT2, '--编号', '2', '--截图', SHOT3, '--编号', '3')


def event(gate, day, number, body):
    row = fixture.log_event(gate, number, body)
    row.update(key=f'release:{day}:{number}')
    row['record'].update(day=day, 投递SHA256=gate.sha_text(f'{day}-{number}-{body}'))
    return row


def populate(gate, base, label, rows):
    server = fixture.init(base / (label + '.git'), bare=True)
    writer = fixture.init(base / (label + '-写端'))
    fixture.origin(writer, server)
    ledger = gate.evidence.Ledger(writer)
    head = None
    for row in rows:
        head = ledger.append(row, head)
    return server, head


def exercise(source, base, patch):
    helper = fixture.load(source / fixture.EVIDENCE, 'takeover_helper')
    seed = fixture.init(base / '开课试件')
    gate = fixture.install(source, seed, helper, patch)
    probe = {'schema': 1, 'kind': 'probe', 'key': 'probe:接管专项夹具',
             'side': 'GPT', 'attestationId': '仓外能力确认'}
    previous = event(gate, 1, 1, '此前课程日记录。')
    first = event(gate, 2, 1, '待接管课程日已知的第1条。')
    second = event(gate, 2, 2, '待核回的第2条。')
    third = event(gate, 2, 3, '待核回的第3条。')
    other_previous = event(gate, 1, 1, '另一个镜像中的此前课程日记录。')
    other_first = event(gate, 2, 1, '另一个镜像中的当前第1条记录。')
    future = event(gate, 3, 1, '晚于待接管会话的记录。')

    full, full_head = populate(gate, base, '完整日志', [probe, previous, first, second, third])
    short, short_head = populate(gate, base, '旧前缀', [probe, previous, first])
    wrong_prior, wrong_prior_head = populate(gate, base, '前日不符', [probe, other_previous, first, second, third])
    wrong_current, _ = populate(gate, base, '当前不符', [probe, previous, other_first, second, third])
    later_day, _ = populate(gate, base, '晚一日', [probe, previous, first, second, third, future])
    assert fixture.git(seed, 'remote') == ''

    prior = gate.load_json(seed / '授课权.json')
    fixture.git(seed, 'add', '.')
    fixture.git(seed, 'commit', '-qm', '仓外原授课权夹具')
    switched_at = '2026-11-22T12:10:00+08:00'
    switch_token = '仓外本次接管令牌'
    takeover_event = {'event': 'takeover', 'actor': 'GPT', 'reason': '仓外接管测试',
                      'previousHolder': prior['holder'], 'at': switched_at}
    fixture.write_json(seed / '授课权.json', {'holder': 'GPT', 'since': switched_at,
                                            'sessionHash': gate.sha_text(switch_token),
                                            'history': [*prior['history'], takeover_event]})
    capability = {'side': 'GPT', 'version': gate.rules_version(), 'attestationId': probe['attestationId'],
                  'logKey': probe['key']}
    fixture.write_json(gate.cap_path('GPT'), capability)
    gate.save_session({'day': 1, 'releases': [previous['record']], 'state': 'closed', 'segments': []})
    gate.save_session({'day': 2, 'releases': [first['record']], 'state': 'open', 'segments': [], 'side': 'Claude'})
    for name in (SHOT2, SHOT3):
        (seed / name).write_text('仓外模拟截图的身份字节 ' + name, encoding='utf-8')
    fixture.git(seed, 'add', '.')
    fixture.git(seed, 'commit', '-qm', '仓外接管本地会话夹具')

    reader = base / '接管检出'
    subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', str(seed), str(reader)], check=True)
    reader_gate = fixture.load(reader / fixture.CORE, 'takeover_reader')
    reader_gate.sealed_status = lambda _day: ([], True, [])
    (reader_gate.git_dir() / gate.SESSION_TOKEN).write_text(switch_token, encoding='utf-8')
    anchor = reader_gate.evidence.Ledger(reader).anchor
    session_path = reader_gate.session_path(2)
    before = session_path.read_bytes()
    host_calls = []
    deny_third = False

    def host(side, operation, payload):
        assert side == 'GPT'
        if operation == 'verify-capability':
            assert payload == capability
            return {'verified': True}
        assert operation == 'verify-takeover-delivery'
        rec = payload['event']['record']
        number = rec['M']
        host_calls.append(number)
        assert payload['event'] == {2: second, 3: third}[number]
        assert payload['takeover'] == takeover_event
        assert payload['shotSHA256'] == gate.sha_file(seed / {2: SHOT2, 3: SHOT3}[number])
        if number == 3 and deny_third:
            return {'verified': True, 'messageId': '不配对的仓外回执', 'payloadSHA256': '缺少匹配的原消息',
                    'recoveredAt': '2026-11-22T12:10:00+08:00'}
        return {'verified': True, 'messageId': f'仓外消息-{number}', 'payloadSHA256': rec['投递SHA256'],
                'recoveredAt': '2026-11-22T12:10:00+08:00'}

    reader_gate.evidence.host_request = host
    results = {}
    fixture.origin(reader, wrong_prior)
    results['只读查询可观测镜像但不落锚'] = fixture.cli(reader_gate, CLI_LOG, 0)
    assert json.loads(results['只读查询可观测镜像但不落锚']['输出'])['头'] == wrong_prior_head
    assert not anchor.exists() and session_path.read_bytes() == before

    for label, server, reason in (
            ('前日记录不符', wrong_prior, '此前课程日已保存的放行与远端证据不符'),
            ('当前前缀不符', wrong_current, '已有会话与远端放行历史不同'),
            ('含无对应会话的晚一日记录', later_day, '远端放行含晚于待接管会话的课程日'),
            ('截图编号和缺失记录不符', short, '截图编号与远端未恢复的连续放行不符')):
        fixture.origin(reader, server)
        results[label] = fixture.cli(reader_gate, TAKEOVER, 1, reason)
        assert not anchor.exists() and not host_calls and session_path.read_bytes() == before

    fixture.origin(reader, full)
    deny_third = True
    results['第二份宿主凭据不符时整批不落锚'] = fixture.cli(reader_gate, TAKEOVER, 1, '截图与实际学生消息或时间核不回')
    assert host_calls == [2, 3] and not anchor.exists() and session_path.read_bytes() == before
    deny_third = False
    results['合法接管补记'] = fixture.cli(reader_gate, TAKEOVER, 0, '核回并绑定截图 2 条')
    assert host_calls == [2, 3, 2, 3] and json.loads(anchor.read_bytes()) == full_head
    new = reader_gate.load_session(2)
    assert new['releases'] == [first['record'], second['record'], third['record']] and new['side'] == 'GPT'
    assert [r['record'] for r in new['接管回执']] == [2, 3]
    assert reader_gate.remote_session(new)[1] == full_head
    results['合法续号'] = fixture.cli(reader_gate, ('状态',), 0, '下一条：第2天·第4条')

    saved_anchor = anchor.read_bytes()
    after = session_path.read_bytes()
    results['可信完整日志仍可查询'] = fixture.cli(reader_gate, CLI_LOG, 0)
    assert json.loads(results['可信完整日志仍可查询']['输出']) == {'头': full_head, '事件数': 5, '放行数': 4}
    fixture.origin(reader, short)
    results['已锚后的回滚查询拒绝'] = fixture.cli(reader_gate, CLI_LOG, 1, 'Git 操作未完成：merge-base')
    results['已锚后的回滚接管拒绝'] = fixture.cli(reader_gate, TAKEOVER, 1, 'Git 操作未完成：merge-base')
    assert full_head != short_head and anchor.read_bytes() == saved_anchor and session_path.read_bytes() == after
    return {'执行SHA256': reader_gate.sha_file(reader / fixture.CORE), '用例': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--patch', type=Path)
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    patch = args.patch.resolve(strict=True) if args.patch else None
    fixture.configure_git()
    with tempfile.TemporaryDirectory(prefix='接管-') as temporary:
        result = exercise(source, Path(temporary), patch)
    result['边界'] = '仅仓外本地 Git 和内存宿主，占用合成会话及非真实图片。'
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
