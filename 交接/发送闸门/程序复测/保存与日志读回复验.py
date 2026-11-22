"""用独立的本地 Git 仓复验开课保存回溯、补核和放行日志。"""

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


CORE = '发送闸门.py'
EVIDENCE = '发送闸门/放行证据.py'
BRIEF = '开课简报.py'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
FEEDBACK = '方案/课堂执行/第1天原稿补核答可信接线.py'
POOL = '发送闸门/追加/考核池.json'
REPAIR_FILE = '发送闸门/追加/补核回执.json'
SAVE_FILE = '发送闸门/追加/对账回执.json'
MAINTENANCE = '仓外维护记录.txt'
OPEN = ('开课', '--原话', '开始第1天', '--端', 'GPT')


def configure_git():
    for key in list(os.environ):
        if key.startswith('GIT_'):
            del os.environ[key]
    os.environ.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                      GIT_ALLOW_PROTOCOL='file', GIT_TERMINAL_PROMPT='0',
                      GIT_AUTHOR_DATE='2026-11-22T12:00:00+08:00',
                      GIT_COMMITTER_DATE='2026-11-22T12:00:00+08:00')
    sys.dont_write_bytecode = True


def git(repo, *args):
    result = subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)
    return result.stdout.decode().strip()


def init(path, bare=False):
    path.mkdir()
    git(path, 'init', '--quiet', '--initial-branch=main', *(['--bare'] if bare else []))
    if not bare:
        git(path, 'config', 'user.name', '831 Local Fixture')
        git(path, 'config', 'user.email', 'fixture@example.invalid')
        git(path, 'config', 'commit.gpgsign', 'false')
    return path


def origin(repo, server):
    assert server.parent == repo.parent and server.is_absolute() and server.is_dir()
    command = ['remote', 'set-url', 'origin'] if git(repo, 'remote') else ['remote', 'add', 'origin']
    git(repo, *command, str(server))
    assert git(repo, 'remote', 'get-url', 'origin') == str(server)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def log_event(gate, number, body):
    return {'schema': 1, 'kind': 'release', 'key': f'release:1:{number}', 'body': body,
            'record': {'day': 1, 'M': number, '正文SHA256': gate.sha_text(body)}}


def cli(gate, args, expected, contains=None):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        rc = gate.main(args)
    message = output.getvalue().strip()
    assert rc == expected, (args, expected, rc, message)
    assert contains is None or contains in message, (args, contains, message)
    return {'命令': ['发送闸门.py', *args], '返回码': rc, '输出': message}


def caught_session(gate, session, expected):
    try:
        gate.remote_session(session)
    except (gate.GateError, gate.evidence.EvidenceError) as exc:
        assert str(exc) == expected, (str(exc), expected)
        return str(exc)
    raise AssertionError('读回没有拦截与已保存会话不一致的日志')


def fixture_prerequisites(gate):
    # 本专项的正例假定对照、回归和整日封存已经从独立阶段验收。
    gate.current_items = lambda refresh=False: []
    gate.regression_results = lambda: [('专项前置夹具', (), (), True)]

    def fixture_seal(day, *, committed=False):
        assert day == 1 and committed
        return [], True, []

    gate.sealed_status = fixture_seal


def install(source, root, helper, patch):
    copied = (*helper.INSTALL_CORE, FEEDBACK, BRIEF, '831_mobile.py', POOL)
    for relative in copied:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, target)
    if patch:
        git(root, 'apply', str(patch))

    write_json(root / RUNTIME, {'formalStarted': False, 'day': 1})
    write_json(root / REGISTRY, {'activities': []})
    write_json(root / '当前版本.json', {'executionVersion': '831-R11-20261110'})
    write_json(root / '学习记录/个人档案/学习总览.json', {})
    write_json(root / '方案/30天任务配置.json', {'days': [{'day': 1}]})
    (root / '交接状态.md').write_text('仓外保存复测试件，无正式课堂事实。\n', encoding='utf-8')
    agreement = root / '手机课堂记录/系统改进约定.md'
    agreement.parent.mkdir()
    agreement.write_text('# 仓外保存复测试件\n', encoding='utf-8')

    write_json(root / '发送闸门/备课/第01天/封存清单.json', {'fixture': '该试件仅验证保存回溯'})

    gate = load(root / CORE, 'gate831_save_acceptance')
    assert gate.ROOT == root
    local_token = '仅供仓外保存复测'
    moment = '2026-11-22T12:00:00+08:00'
    write_json(root / '授课权.json', {'holder': 'GPT', 'since': moment,
                                    'sessionHash': gate.sha_text(local_token),
                                    'history': [{'event': 'claim', 'actor': 'GPT', 'at': moment,
                                                 'previousHolder': None, 'reason': None}]})
    (gate.git_dir() / gate.SESSION_TOKEN).write_text(local_token, encoding='utf-8')
    write_json(root / helper.ADMISSION, {'approvedSourceHashes': {
        path: gate.sha_file(root / path) for path in helper.INSTALL_CORE}})
    index = {name: {'bytes': (root / name).stat().st_size, 'sha256': gate.sha_file(root / name)}
             for name in (*helper.INSTALL_CORE, helper.ADMISSION)}
    serialized = (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
    write_json(root / helper.MANIFEST, {'format': '831-mobile-base-v1',
                                       'systemId': '831-DIRECT-LEARNING',
                                       'executionVersion': '831-R11-20261110',
                                       'baseId': hashlib.sha256(serialized).hexdigest(), 'files': index})

    fixture_prerequisites(gate)
    return gate


def verify_save(source, base, helper, patch, expect_clean_retry):
    root = init(base / '保存检出')
    server = init(base / '保存日志.git', bare=True)
    origin(root, server)
    gate = install(source, root, helper, patch)
    ledger = gate.evidence.Ledger(root)
    probe = {'schema': 1, 'kind': 'probe', 'key': 'probe:仓外保存专项',
             'side': 'GPT', 'attestationId': '仓外能力夹具'}
    probe_head = ledger.append(probe, None)
    capability = {'side': 'GPT', 'attestationId': probe['attestationId'],
                  'version': gate.rules_version(), 'logKey': probe['key'], 'logHead': probe_head}
    write_json(gate.cap_path('GPT'), capability)
    (root / MAINTENANCE).write_text('仓外维护前像。\n', encoding='utf-8')
    git(root, 'add', '.')
    git(root, 'commit', '-qm', '仓外独立安装夹具')
    installed = git(root, 'rev-parse', 'HEAD')
    install_proof = helper.locate_installation(root)
    assert install_proof['commit'] == installed

    expected_replay = None
    replay_allowed = False
    readback_allowed = False
    observed = []
    audit = '仓外历史补核目击编号'

    def host(side, operation, payload):
        assert side == 'GPT'
        observed.append(operation)
        if operation == 'verify-installation':
            assert payload == install_proof
            return {'verified': True, 'readbackVerified': True, 'independentInstallationReview': True,
                    'authorizedInstaller': '仓外安装夹具', 'boundPayloadSHA256': helper.digest(payload)}
        if operation == 'verify-capability':
            assert payload == capability
            return {'verified': True}
        if operation == 'preflight-open':
            assert payload['runtimeSHA256'] == gate.sha_file(root / RUNTIME)
            assert payload['words'] == '开始第1天' and payload['day'] == 1 and len(payload['briefCode']) == 8
            return {'verified': True, 'userMessageId': '仓外开课口令夹具'}
        if operation == 'replay-historical-commit':
            assert payload == expected_replay
            return {'verified': True, 'reconciledAtOriginalRevision': replay_allowed,
                    'auditId': audit if replay_allowed else None}
        if operation == 'verify-historical-replay':
            assert payload == dict(expected_replay, auditId=audit)
            return {'verified': True, 'reconciledAtOriginalRevision': readback_allowed}
        raise AssertionError((operation, payload))

    gate.evidence.host_request = host
    results = {'干净历史正例': cli(gate, OPEN, 0, '前检通过')}
    preflight = gate.git_dir() / '831-gate-open.json'
    preflight.unlink()
    old_state = (root / RUNTIME).read_bytes()

    (root / MAINTENANCE).write_text('仓外合法维护内容，普通提交时漏做保存对账。\n', encoding='utf-8')
    git(root, 'add', '--', MAINTENANCE)
    git(root, 'commit', '-qm', '普通单文件维护提交，无保存回执')
    target = git(root, 'rev-parse', 'HEAD')
    expected_replay = {'commit': target, 'parent': installed, 'paths': [MAINTENANCE],
                       'tree': git(root, 'rev-parse', 'HEAD^{tree}'), 'side': 'GPT'}
    observed.clear()
    results['未对账提交阻止开课'] = cli(gate, OPEN, 1, f'提交 {target[:8]} 改了 {MAINTENANCE}')
    assert '没有带相符的对账回执' in results['未对账提交阻止开课']['输出']
    assert 'preflight-open' not in observed and not preflight.exists()

    repair = ('对账', '--补核', target)
    results['原提交未获准则拒绝补核'] = cli(gate, repair, 1, '原事件不合法或资料不足')
    assert not (root / REPAIR_FILE).exists()
    replay_allowed = True
    results['独立回执未读回则拒绝补核'] = cli(gate, repair, 1, '历史补核回执未被核准')
    assert not (root / REPAIR_FILE).exists()
    readback_allowed = True
    results['原提交按原版本补核'] = cli(gate, repair, 0, '历史提交已按原版本和证据补核')
    original_receipt = (root / REPAIR_FILE).read_bytes()
    assert json.loads(original_receipt) == {'items': [dict(expected_replay, auditId=audit)]}
    results['重复补核原样读回'] = cli(gate, repair, 0, '历史补核记录已核回')
    assert (root / REPAIR_FILE).read_bytes() == original_receipt

    results['补核回执完成正常对账'] = cli(gate, ('对账', '--写回执', '--文件', REPAIR_FILE), 0, '保存对账通过')
    git(root, 'add', '.')
    git(root, 'commit', '-qm', '正常保存原版本补核回执')
    reconciled = git(root, 'rev-parse', 'HEAD')
    assert git(root, 'rev-parse', 'HEAD^') == target
    assert git(root, 'show', target + ':' + MAINTENANCE) == git(root, 'show', 'HEAD:' + MAINTENANCE)
    receipts = json.loads(git(root, 'show', 'HEAD:' + SAVE_FILE))['items']
    assert len(receipts) == 1 and receipts[0]['父提交'] == target
    assert receipts[0]['文件'][REPAIR_FILE] == gate.sha_bytes(original_receipt)
    assert gate.backtrace_problems() == []

    readback_allowed = False
    results['已保存补核仍须读回'] = cli(gate, OPEN, 1, '没有带相符的对账回执')
    readback_allowed = True
    results['补核后开课前检通过'] = cli(gate, OPEN, 0, '前检通过')
    assert preflight.is_file() and (root / RUNTIME).read_bytes() == old_state
    assert not gate.session_path(1).exists() and not git(root, 'status', '--porcelain')
    results['临时Git对象'] = {'安装提交': installed, '普通提交': target, '补核保存提交': reconciled}
    results['临时执行字节SHA256'] = {name: gate.sha_file(root / name) for name in (CORE, EVIDENCE)}

    reader = base / '新检出开课'
    subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', str(root), str(reader)], check=True)
    alternate = base / '新检出不一致响应.git'
    shutil.copytree(server, alternate)
    other_writer = init(base / '开课日志夹具写端')
    origin(other_writer, alternate)
    helper.Ledger(other_writer).append(log_event(gate, 1, '仓外另一个日志快照。'), probe_head)

    origin(reader, alternate)
    fresh = load(reader / CORE, 'gate831_fresh_open')
    fresh.evidence.host_request = host
    fixture_prerequisites(fresh)
    (fresh.git_dir() / gate.SESSION_TOKEN).write_text(gate.token(), encoding='utf-8')
    anchor = fresh.evidence.Ledger(reader).anchor
    assert not anchor.exists()
    observed.clear()
    first = cli(fresh, OPEN, 1, '远端放行日志与本端会话不符')
    assert 'preflight-open' not in observed
    wrote_anchor = anchor.exists()
    assert wrote_anchor is not expect_clean_retry
    origin(reader, server)
    retry = (cli(fresh, OPEN, 0, '前检通过') if expect_clean_retry
             else cli(fresh, OPEN, 1, 'Git 操作未完成：merge-base'))
    if expect_clean_retry:
        assert json.loads(anchor.read_bytes()) == probe_head
    results['新检出开课失败后切回已核日志'] = {
        '初次拒绝': first, '初次失败写了锚点': wrote_anchor, '恢复读回': retry}
    if expect_clean_retry:
        origin(reader, alternate)
        rejected = cli(fresh, OPEN, 1, '远端放行日志与本端会话不符')
        assert json.loads(anchor.read_bytes()) == probe_head
        origin(reader, server)
        results['内容不符的后续日志保留原有锚点'] = {
            '拒绝': rejected, '原锚保持': True, '恢复读回': cli(fresh, OPEN, 0, '前检通过')}
    return results


def verify_log(source, base, helper, patch, expect_clean_retry):
    writer = init(base / '日志写端')
    confirmed = init(base / '完整日志.git', bare=True)
    prefix = base / '只见旧前缀.git'
    different = base / '读见不一致记录.git'
    missing = init(base / '未读见日志.git', bare=True)
    origin(writer, confirmed)
    gate = install(source, writer, helper, patch)
    ledger = gate.evidence.Ledger(writer)
    first = log_event(gate, 1, '第1条仓外日志记录。')
    second = log_event(gate, 2, '第2条此前已读回的仓外记录。')
    other = log_event(gate, 2, '另一个仓外快照中的不同记录。')
    initial = ledger.append(first, None)
    shutil.copytree(confirmed, prefix)
    shutil.copytree(confirmed, different)
    current = ledger.append(second, initial)
    other_writer = init(base / '独立快照写端')
    origin(other_writer, different)
    helper.Ledger(other_writer).append(other, initial)

    gate.save_session({'day': 1, 'segments': [], 'releases': [first['record'], second['record']]})
    git(writer, 'add', '.')
    git(writer, 'commit', '-qm', '仓外已核会话记录')
    results = {'连续两条均读回': cli(gate, ('放行日志核验',), 0)}
    readback = json.loads(results['连续两条均读回']['输出'])
    assert readback == {'头': current, '事件数': 2, '放行数': 2}
    assert json.loads(ledger.anchor.read_bytes()) == current

    for label, server, diagnostic in (
            ('已锚分支缺失', missing, '远端放行日志已消失'),
            ('已锚末条缺失', prefix, 'Git 操作未完成：merge-base'),
            ('已锚末条内容与锚点不一致', different, 'Git 操作未完成：merge-base')):
        origin(writer, server)
        results[label] = cli(gate, ('放行日志核验',), 1, diagnostic)
        assert json.loads(ledger.anchor.read_bytes()) == current

    origin(writer, confirmed)
    results['原日志仍可读回'] = cli(gate, ('放行日志核验',), 0)
    assert json.loads(results['原日志仍可读回']['输出']) == readback

    # 新检出没有本地锚。上一日主仓已保存的会话还须与日志逐项一致。
    for label, server in (('无锚新检出对账发现日志缺失', missing),
                          ('无锚新检出对账发现末条缺失', prefix),
                          ('无锚新检出对账发现此前内容不一致', different),
                          ('无锚新检出读取完整日志', confirmed)):
        reader = base / label
        subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', str(writer), str(reader)], check=True)
        origin(reader, server)
        current_gate = load(reader / CORE, 'gate831_' + label)
        assert not helper.Ledger(reader).anchor.exists()
        if server == confirmed:
            _, head = current_gate.remote_session(current_gate.load_session(2))
            assert head == current
            results[label] = {'符合': True, '提交': head}
        else:
            expected = '此前课程日已保存的放行与远端证据不符'
            results[label] = {'符合': True, '拒绝': caught_session(current_gate, current_gate.load_session(2), expected)}
            if expect_clean_retry:
                assert not current_gate.evidence.Ledger(reader).anchor.exists()
            if server == different:
                anchor = current_gate.evidence.Ledger(reader).anchor
                results[label]['失败写了锚点'] = anchor.exists()
                assert anchor.exists() is not expect_clean_retry
                origin(reader, confirmed)
                if expect_clean_retry:
                    _, after = current_gate.remote_session(current_gate.load_session(2))
                    assert after == current
                    results[label]['恢复读回'] = {'通过': True, '提交': after}
                else:
                    try:
                        current_gate.remote_session(current_gate.load_session(2))
                    except current_gate.evidence.EvidenceError as exc:
                        assert str(exc).startswith('Git 操作未完成：merge-base')
                        results[label]['恢复读回'] = {'通过': False, '拒绝': str(exc)}
                    else:
                        raise AssertionError('首次拒绝写下的错误锚点应在原候选暴露')
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--patch', type=Path, help='仅应用到仓外试件副本')
    parser.add_argument('--对照旧版', dest='old_baseline', action='store_true', help='仅用于复现旧版拒绝后写错锚点的问题')
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    patch = args.patch.resolve(strict=True) if args.patch else None
    configure_git()
    helper = load(source / EVIDENCE, 'gate831_evidence_for_fixture')
    sources = [source / name for name in (*helper.INSTALL_CORE, FEEDBACK, BRIEF, '831_mobile.py', POOL, RUNTIME)]
    before = {path.relative_to(source).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sources}
    initial_head = git(source, 'rev-parse', 'HEAD')
    with tempfile.TemporaryDirectory(prefix='运行-') as temporary:
        base = Path(temporary)
        save = verify_save(source, base, helper, patch, not args.old_baseline)
        log = verify_log(source, base, helper, patch, not args.old_baseline)
    assert initial_head == git(source, 'rev-parse', 'HEAD')
    assert before == {path.relative_to(source).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in sources}
    report = {'候选读取HEAD': initial_head, '候选文件SHA256': before,
              '试件补丁': {'文件': patch.name, 'SHA256': hashlib.sha256(patch.read_bytes()).hexdigest()} if patch else None,
              '边界': ['所有 Git 服务均为仓外本地裸仓，Git 仅启用 file 协议。',
                       '仅对 Git 历史、补核分支、保存对账、前检和日志读回作专项判定。',
                       '合成运行账为空，权限绑定使用临时令牌。宿主通过内存夹具核对安装、能力、原提交回放和开课口令。',
                       '对照条目、回归和整日封存使用专项前置夹具。开课简报生成与验码用候选原程序。',
                       '未执行原可信开课事务，无原生宿主验签、真实课程或外部连接。'],
              '已验证候选HEAD及所用文件字节无改动': True,
              '普通提交与补核': save, '日志读回': log}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
