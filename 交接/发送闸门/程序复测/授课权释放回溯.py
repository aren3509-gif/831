import contextlib
import copy
import io
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace

root = Path(sys.argv[1]).resolve()
field = '发送闸门/放行证据.py'
receipts = '发送闸门/追加/对账回执.json'


def command(directory, *arguments):
    return subprocess.check_output(['git', '-C', str(directory), *arguments], text=True).strip()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


current = load(root / field, 'evidence831_release')
previous_code = command(root, 'show', 'refs/handoff/候选:' + field)
old = ModuleType('old_evidence831_release')
exec(compile(previous_code, '<原候选放行证据.py>', 'exec'), old.__dict__)
gate = load(root / '发送闸门.py', 'gate831_release')

with TemporaryDirectory(prefix='831-release-only-') as temporary:
    repo = Path(temporary)
    command(repo, 'init', '-q', '-b', 'main')
    command(repo, 'config', 'user.name', '831 Release Fixture')
    command(repo, 'config', 'user.email', '831-release@example.invalid')
    command(repo, 'config', 'commit.gpgsign', 'false')
    old_cwd = Path.cwd()
    try:
        os.chdir(repo)
        sync = load(root / '协作同步.py', 'sync831_release')
    finally:
        os.chdir(old_cwd)
    sync.ROOT = repo
    sync.SESSION_FILE = repo / '.git' / '831-teaching-session'
    sync.check = lambda: 1
    sync.push_and_readback = lambda *args: command(repo, 'rev-parse', 'HEAD')
    gate.ROOT = repo
    lock = dict(holder='GPT', since='2026-11-21T10:00:00+08:00', sessionHash=sync.token_hash('仅限临时仓库的测试令牌'), history=[dict(event='claim', actor='GPT', at='2026-11-21T10:00:00+08:00', previousHolder=None, reason=None)])
    sync.write_lock(lock)
    sync.SESSION_FILE.write_text('仅限临时仓库的测试令牌')
    document = repo / '维护试验.txt'
    document.write_text('前像\n')
    command(repo, 'add', '--', '授课权.json', document.name)
    command(repo, 'commit', '-qm', '临时仓库基线')
    base = command(repo, 'rev-parse', 'HEAD')
    gate.checked_installation = lambda: base
    document.write_text('后像\n')
    gate.write_save_receipt(repo / receipts, {'items': []}, base, {document.name: gate.sha_file(document)})
    args = SimpleNamespace(release=True, actor='GPT', message='隔离释放测试', dry_run=True, base=base)
    files = {document.name, receipts}
    with contextlib.redirect_stdout(io.StringIO()) as dry_run_output:
        sync.commit_save(args, lock, files)
    assert json.loads(dry_run_output.getvalue())['dryRun'] is True
    assert command(repo, 'rev-parse', 'HEAD') == base and sync.SESSION_FILE.is_file()
    args.dry_run = False
    with contextlib.redirect_stdout(io.StringIO()) as save_output:
        sync.commit_save(args, lock, files)
    assert json.loads(save_output.getvalue())['released'] is True
    after = command(repo, 'rev-parse', 'HEAD')
    assert after != base and command(repo, 'rev-parse', 'HEAD^') == base and not sync.SESSION_FILE.exists()
    assert not command(repo, 'remote')
    result = json.loads(command(repo, 'show', 'HEAD:授课权.json'))
    assert not old.lock_transition(lock, result)
    assert current.lock_transition(lock, result)
    assert gate.backtrace_problems() == [], gate.backtrace_problems()

    wrong_actor = dict(result, releasedBy='Claude')
    wrong_time = dict(result, releasedAt='2026-11-21T12:00:00+08:00')
    missing_time = {k: v for k, v in result.items() if k != 'releasedAt'}
    extra = dict(result, unrelated=True)
    wrong_holder = dict(result, holder='Claude')
    missing_clear = dict(result, sessionHash='1' * 64)
    wrong_history = copy.deepcopy(result)
    wrong_history['history'][0]['actor'] = 'Claude'
    history_actor_mismatch = copy.deepcopy(result)
    history_actor_mismatch['history'][-1]['actor'] = 'Claude'
    negative = (wrong_actor, wrong_time, missing_time, extra, wrong_holder, missing_clear, wrong_history, history_actor_mismatch)
    assert all(not current.lock_transition(lock, sample) for sample in negative)
    compatibility = {k: v for k, v in result.items() if k not in ('releasedAt', 'releasedBy')}
    compatibility['sessionHash'] = None
    assert old.lock_transition(lock, compatibility) and current.lock_transition(lock, compatibility)
    command(repo, 'checkout', '--detach', '-q', base)
    sync.write_lock(result)
    document.write_text('未经保存回执的更改\n')
    command(repo, 'add', '--', '授课权.json', document.name)
    command(repo, 'commit', '-qm', '临时负例：混入改动且无对账回执')
    assert any('没有带相符的对账回执' in text for text in gate.backtrace_problems()), gate.backtrace_problems()

historical = {}
for sha in command(root, 'log', '--format=%H', '--', '授课权.json').splitlines():
    after = json.loads(command(root, 'show', sha + ':授课权.json'))
    if not after.get('history'):
        continue
    parent = subprocess.run(['git', '-C', str(root), 'show', sha + '^:授课权.json'], capture_output=True, text=True)
    before = json.loads(parent.stdout) if parent.returncode == 0 else {'holder': None, 'history': []}
    event = after['history'][-1]['event']
    if current.lock_transition(before, after):
        historical[event] = historical.get(event, 0) + 1
assert historical['release'] == 43, historical
print(json.dumps({'临时仓库': '实际保存函数 dry-run 和保存提交均通过，未配置远端；Git前后像回溯通过', '隔离范围': '仅隔离核验器中的安装锚、保存前手机核验和远端推送。未模拟课堂或独审，真实创建本地Git提交并核回。', '远端写入': 0, '原候选拒绝正常释放': True, '错误释放格式拒绝': len(negative), '缺对账回执混合释放拒绝': True, '旧核验格式兼容': True, '历史读取通过': historical, '程序SHA256': gate.sha_file(root / field)}, ensure_ascii=False, indent=2))
