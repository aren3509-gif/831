"""GPT/Claude 共用的接手、核验、授课权和显式文件保存入口。仅标准库。

命令与数学二仓库一致：start --actor 领取授课权；save 只允许当前持有会话写入，--release 释放；
上一会话未释放时，须用户确认后 --takeover "原因" 接管。831 另加：权限只认已核对提交中的锁、
检出凭据（另一检出不能冒用；每个聊天会话须使用自己的检出）、提交前失败回滚锁。"""
import argparse
import contextlib
import importlib.util
import os
import re
import tempfile
import hashlib
import json
import secrets
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
LOCK = '授课权.json'
OLD_LOCK = '持有端.json'
BJ = timezone(timedelta(hours=8))


def now():
    return datetime.now(BJ).isoformat(timespec='seconds')


def git_dir():
    return Path(run('git', 'rev-parse', '--absolute-git-dir'))


def lock_at(commit):
    """从已核对的提交读取授课权；工作区文件不作权限依据。
    只有该提交确实不含授课权文件时才视为首次无锁；其余读取或结构错误一律停止。"""
    commit = git('rev-parse', '--verify', commit + '^{commit}')
    listed = git_z('ls-tree', '-z', '--name-only', commit, '--', LOCK)
    if not listed:
        return {'holder': None, 'since': None, 'history': []}
    demand(listed == [LOCK], '授课权文件路径异常；停止操作。')
    p = subprocess.run(['git', 'show', f'{commit}:{LOCK}'], cwd=ROOT, capture_output=True, text=True)
    demand(p.returncode == 0, '读取授课权失败；不能当作无人持有，先诊断。')
    try:
        lock = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise RuntimeError('授课权文件不是有效 JSON；停止操作，先诊断。')
    demand(isinstance(lock, dict) and {'holder', 'since', 'history'} <= lock.keys(),
           '授课权文件缺少必需字段（holder/since/history）；停止操作，先诊断。')
    holder = lock['holder']
    demand(all(isinstance(e, dict) and e.get('event') in ('claim', 'release', 'takeover') and e.get('actor')
               in ('GPT', 'Claude') and e.get('at') for e in lock['history'] if isinstance(lock['history'], list)),
           '授课权历史记录结构异常；停止操作，先诊断。')
    demand(holder in (None, 'GPT', 'Claude')
           and isinstance(lock.get('history'), list)
           and (holder is None) == (lock.get('sessionHash') is None)
           and (holder is None or (isinstance(lock.get('sessionHash'), str)
                                   and len(lock['sessionHash']) == 64 and lock.get('since'))),
           '授课权文件结构异常；停止操作，先诊断。')
    return lock


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def my_token():
    try:
        original = SESSION_FILE.lstat()
    except FileNotFoundError:
        return None
    demand(stat.S_ISREG(original.st_mode) and original.st_nlink == 1, '授课令牌须为本检出的独立普通文件。')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(SESSION_FILE, flags), encoding='utf-8') as handle:
        current = os.fstat(handle.fileno())
        demand(os.path.samestat(original, current) and current.st_nlink == 1, '核验期间授课令牌文件改变。')
        return handle.read().strip()


def mine(lock, actor):
    t = my_token()
    return lock.get('holder') == actor and bool(t) and lock.get('sessionHash') == token_hash(t)


def public(lock):
    return {k: v for k, v in lock.items() if k not in ('history', 'sessionHash')} | \
        {'historyCount': len(lock.get('history', []))}


def write_lock(lock):
    (ROOT / LOCK).write_text(json.dumps(lock, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def restore_lock(base):
    git('reset', '--quiet')
    for name in (LOCK, OLD_LOCK):
        if subprocess.run(['git', 'cat-file', '-e', f'{base}:{name}'], cwd=ROOT).returncode == 0:
            git('checkout', base, '--', name)
        else:
            (ROOT / name).unlink(missing_ok=True)


def pinned_transport(operation, endpoint, refspec, *options):
    # 一次性完整别名使 Git 在本次传输中只展开到已核地址，避免二次命中普通 URL 改写。
    alias = '831-destination-' + secrets.token_hex(16)
    return git('-c', f'url.{endpoint}.insteadOf={alias}', '-c', f'url.{endpoint}.pushInsteadOf={alias}',
               operation, *options, '--', alias, refspec)


def push_and_readback(commit, remote):
    demand(configured_remote() == remote, '本次核验后 Git 远端已改变，先核对实际推送目的地。')
    endpoint = remote['push']
    pinned_transport('push', endpoint, commit + ':refs/heads/main')
    reply = pinned_transport('ls-remote', endpoint, 'refs/heads/main').split()
    demand(reply == [commit, 'refs/heads/main'],
           '推送后远端已变化；本地提交保留，须重新核对远端，不能宣称完成。')
    return commit


def run(*args, binary=False):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=not binary)
    if p.returncode:
        raise RuntimeError(f'{args[0]} 执行失败（退出码 {p.returncode}）；请在本机检查该命令，保留本地成果。')
    return p.stdout if binary else p.stdout.strip()


def git(*args):
    return run('git', *args)


def git_z(*args):
    """以 NUL 分开记录，保留各记录内的空白和换行。"""
    records = []
    for entry in run('git', *args, binary=True).split(b'\0'):
        if entry:
            try:
                records.append(entry.decode('utf-8'))
            except UnicodeDecodeError as exc:
                raise RuntimeError(f'Git 路径不是有效 UTF-8：{entry!r}；请核对原始路径字节。') from exc
    return records


def demand(ok, message):
    if not ok:
        raise RuntimeError(message)


def clean():
    demand(not git('status', '--porcelain'), '工作区有未保存内容；先核对并保存，禁止覆盖或重置。')


def remote_address(url):
    # HTTPS、GitHub 普通 SSH 和 GitHub 的 SSH 443 入口可对应同一仓库。
    scp = re.fullmatch(r'git@github\.com:(.+)', url, flags=re.I)
    if scp:
        project = scp[1]
    else:
        location = urlsplit(url)
        if location.scheme in ('https', 'ssh'):
            allowed = (location.scheme == 'https' and location.hostname == 'github.com' and location.port in (None, 443)
                       or location.scheme == 'ssh' and location.username == 'git' and
                       ((location.hostname == 'github.com' and location.port in (None, 22))
                        or (location.hostname == 'ssh.github.com' and location.port == 443)))
            demand(allowed and not location.query and not location.fragment, '远端须使用 831 的 GitHub HTTPS 或 SSH 地址。')
            project = location.path.removeprefix('/')
        else:
            demand((location.scheme == 'file' and location.netloc in ('', 'localhost') and not location.query and not location.fragment)
                   or (not location.scheme and ':' not in url and not url.startswith('//')),
                   '远端须使用 831 的 GitHub 地址或隔离的本地裸仓。')
            path = (ROOT / (unquote(location.path) if location.scheme else url)).resolve()
            demand(path.is_dir() and not overlap(path, ROOT) and not overlap(path, git_dir().resolve())
                   and run('git', '-C', str(path), 'rev-parse', '--is-bare-repository') == 'true'
                   and Path(run('git', '-C', str(path), 'rev-parse', '--absolute-git-dir')).resolve() == path,
                   '本地远端必须是独立裸仓。')
            return 'file:' + str(path)
    demand(project.rstrip('/').removesuffix('.git').lower() == 'aren3509-gif/831', '远端不是正式 831 GitHub 仓库。')
    return 'github.com/aren3509-gif/831'


def configured_remote(*, allow_disabled=False, read_only=False):
    fetch = git('remote', 'get-url', '--all', 'origin').splitlines()
    demand(len(fetch) == 1, 'origin 须有唯一读地址。')
    identity = remote_address(fetch[0])
    fetch_url = identity[5:] if identity.startswith('file:') else fetch[0]
    rehearsal = (ROOT.parent / '隔离副本.json').is_file()
    if read_only and not rehearsal:
        return dict(fetch=fetch_url, push=None, repository=identity)
    push = git('remote', 'get-url', '--push', '--all', 'origin').splitlines()
    demand(len(push) == 1, 'origin 须有唯一推送地址。')
    if rehearsal:
        expected = str((ROOT.parent / 'origin.git').resolve())
        demand(identity == 'file:' + expected and remote_address(push[0]) == identity,
               '演练的实际 Git 读写目的地必须是本次隔离裸仓。')
        spec = importlib.util.spec_from_file_location('gate831_save_isolation', ROOT / '发送闸门/本地宿主/隔离.py')
        isolation = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(isolation)
        try:
            _, checkout, bare = isolation.sandbox(ROOT.parent, checking_save=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('演练 Git 对象或已保存备课来源无法核回。') from exc
        demand(checkout == ROOT and str(bare) == expected, '保存使用的检出与演练标记不同。')
    if allow_disabled and push[0] == '/dev/null':
        return dict(fetch=fetch_url, push=push[0], repository=identity)
    demand(remote_address(push[0]) == identity, 'origin 的实际读取和推送指向不同仓库；未执行推送。')
    if identity.startswith('file:'):
        return dict(fetch=identity[5:], push=identity[5:], repository=identity)
    return dict(fetch=fetch[0], push=push[0], repository=identity)


def remote_head(remote):
    pinned_transport('fetch', remote['fetch'], 'refs/heads/main:refs/remotes/origin/main', '--quiet')
    return git('rev-parse', 'refs/remotes/origin/main')


def overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def check_git_environment():
    overrides = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY',
                 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_CONFIG', 'GIT_CONFIG_COUNT', 'GIT_CONFIG_PARAMETERS')
    demand(not any(name in os.environ for name in overrides), 'Git 环境变量覆盖本检出或实际配置，先清除覆盖。')


def check():
    if (ROOT / '原件清单.json').is_file():
        commands = [
            ('-I', '-B', '工具/仓库续接核验.py'),
            ('-B', '接收核验.py', '--resume'),
            ('-B', 'phone_runtime.py', 'ready'),
        ]
    elif (ROOT / '831-base-manifest.json').is_file():
        # 构造期的模型政策验收冻结未开课运行账，不能用于日常学习后的保存。
        # 仓库核验本身会读取现行准入，并允许可信运行账及指定学习档案变化。
        commands = [('-I', '-B', '手机仓库核验.py', str(ROOT))]
    else:
        raise RuntimeError('无法识别系统清单。')
    for args in commands:
        result = json.loads(run(sys.executable, *args))
        demand(result.get('passed') is True, f'核验未通过：{args[-1]}。先诊断，不推送。')
    return len(commands)


SESSION_FILE = None if __name__ == '__main__' else git_dir() / '831-teaching-session'


def print_brief():
    """领取授课权后自动打印开课简报（第一行之后），新会话不必另记一条命令。"""
    if (ROOT / '开课简报.py').is_file():
        p = subprocess.run([sys.executable, '-B', '开课简报.py'], cwd=ROOT, capture_output=True, text=True)
        demand(p.returncode == 0, '开课简报生成失败；先诊断，不要凭记忆开讲。' + p.stderr[-300:])
        print('\n' + p.stdout)
    if GATE.is_file():
        # 只打印闸门状态，不阻断领取授课权；开课前必须另跑“发送闸门.py 开课”。
        p = subprocess.run([sys.executable, '-B', str(GATE), '状态'], cwd=ROOT, capture_output=True, text=True)
        print('## 发送闸门状态（上课前先运行：python3 -B 发送闸门.py 开课 --原话 … --端 …）\n' + p.stdout)
        if p.stderr:
            sys.stderr.write(p.stderr)


GATE = ROOT / '发送闸门.py'
GATE_RECEIPT = '发送闸门/追加/对账回执.json'
GATE_VERSIONS = '发送闸门/追加/规则版本链.json'


def changed_paths():
    tracked = git_z('diff', '--no-renames', '--name-only', '-z')
    untracked = git_z('ls-files', '--others', '--exclude-standard', '-z')
    return set(tracked + untracked)


def validate_path(name):
    q = Path(name)
    demand(not q.is_absolute() and '..' not in q.parts and q.parts and '.git' not in q.parts, '文件路径无效。')
    target = ROOT / q
    demand(str(q) == name and target.resolve() == target and not target.is_dir(),
           '只允许仓库内明确的普通文件。')
    return target


def gate_call(action, options, paths):
    demand(GATE.is_file(), '发送闸门程序缺失，须先从受保护装入恢复。')
    args = [sys.executable, '-B', str(GATE), action, *options]
    for path in sorted(paths):
        args.extend(['--文件', path])
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    demand(proc.returncode == 0, '闸门' + action + '未通过：\n' + proc.stdout[-3000:])


def eligible_output(name):
    # 自动收集只限闸门实际产出的路径，其他文件由使用者明确列出。
    if name in (GATE_RECEIPT, GATE_VERSIONS, '发送闸门/追加/课中新要求.json',
                '发送闸门/追加/已验证有效做法.json', '发送闸门/追加/补核回执.json'):
        return True
    return re.fullmatch(
        r'发送闸门/(?:日报/第[0-9]{2,}天\.md|会话/(?:第[0-9]{2,}天\.json|'
        r'请求/[a-f0-9]{64}\.json|运行账快照/第[0-9]{2,}天/[a-f0-9]{64}\.json|'
        r'草稿/第[0-9]{2,}天/[^/.][^/]*\.md))', name
    ) is not None


def restore_output(path, original):
    if original is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(original)
    os.replace(temp.name, path)


@contextlib.contextmanager
def save_mutex():
    with (git_dir() / '831-gate-save.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            if handle.tell() == 0:
                handle.write(bytes(1))
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield


@contextlib.contextmanager
def reconcile_for_save(requested, dry_run, release, stop):
    changed = changed_paths()
    paths = set(requested) | {p for p in changed if eligible_output(p)}
    for name in paths:
        validate_path(name)
    demand(not changed & {LOCK, OLD_LOCK}, '授课权文件须与已提交版本一致。')
    demand((changed or release) and changed <= paths, '没有变更或仍有未列出的文件。')
    demand(not stop or release, '中停须使用带释放的日结保存。')
    original_head = git('rev-parse', 'HEAD')
    rt = json.loads((ROOT / '方案/课堂执行/正式课堂运行证据R5.json').read_bytes())
    day = rt.get('day')
    demand(type(day) is int and day >= 1, '运行账缺少有效课程日。')
    generated = [validate_path(GATE_RECEIPT), validate_path(GATE_VERSIONS),
                 validate_path('发送闸门/会话/第%02d天.json' % day)]
    before = {p: p.read_bytes() if p.is_file() else None for p in generated}
    written = {}
    stop_args = ['--释放检查'] + (['--中停'] if stop else [])
    try:
        if release:
            gate_call('日结检查', stop_args, paths)
        gate_call('对账', [], paths)
        if not dry_run:
            if release:
                gate_call('日结检查', stop_args + ['--写'], paths)
                paths |= {p for p in changed_paths() if eligible_output(p)}
            gate_call('对账', ['--写回执'], paths)
        for p in generated:
            data = p.read_bytes() if p.is_file() else None
            if data != before[p]:
                written[p] = data
                paths.add(str(p.relative_to(ROOT)))
        demand(not dry_run or not written, '只读演练意外改动了闸门文件。')
        yield paths
    except BaseException:
        # 如果提交已经产生，保存实物供推送读回；仅在提交之前撤回本次生成的证据。
        if git('rev-parse', 'HEAD') == original_head:
            for p, old in before.items():
                data = p.read_bytes() if p.is_file() else None
                if data != old:
                    if p in written:
                        demand(data == written[p], '闸门证据发生并发修改，保留现场核对。')
                    restore_output(p, old)
        raise


def save_request(args):
    return dict(base=args.base, actor=args.actor, message=args.message, release=args.release,
                stop=getattr(args, 'stop', False), files=sorted(set(getattr(args, 'files', ()))))


def store_local_bytes(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def store_save(path, record):
    store_local_bytes(path, json.dumps(record, ensure_ascii=False).encode('utf-8'))


def save_result(record):
    req = record['request']
    commit = record['commit']
    print(json.dumps(dict(passed=True, pushed=True, commit=commit, nextBase=record.get('remoteHead', commit),
                          checks=record['checks'], released=req['release']), ensure_ascii=False))


def delivered_at(commit, remote):
    if commit == remote:
        return True
    # remote 来自一次实际 fetch，沿提交历史核实原提交已经送达。
    return subprocess.run(['git', 'merge-base', '--is-ancestor', commit, remote],
                          cwd=ROOT, check=False).returncode == 0


def publish_save(record, pending, destination, remote=None):
    req = record['request']
    check_saved_destination(record, destination)
    commit = git('rev-parse', 'HEAD')
    demand(git('show', '-s', '--format=%P', commit) == req['base']
           and git('rev-parse', commit + '^{tree}') == record['tree']
           and git('show', '-s', '--format=%B', commit) == record['commitMessage']
           and record.get('commit', commit) == commit, '待保存记录与实际提交不符。')
    if remote is None or not delivered_at(commit, remote):
        demand(remote is None or remote == req['base'], '远端已另有提交，保留本地保存现场。')
        demand(mine(lock_at(req['base']), req['actor']), '重试推送须有原持权检出的凭据。')
        demand(push_and_readback(commit, destination) == commit, '远端读回与原保存提交不符。')
        remote = commit
    record['remoteHead'] = remote
    record['commit'] = commit
    store_save(pending, record)
    os.replace(pending, pending.with_name('831-last-save.json'))
    if req['release'] and mine(lock_at(req['base']), req['actor']):
        SESSION_FILE.unlink(missing_ok=True)
    save_result(record)


def recheck_save(head, tree):
    check()
    demand(git('rev-parse', 'HEAD') == head and git('write-tree') == tree
           and not changed_paths(), '重验期间保存现场变化。')


def check_saved_destination(record, destination):
    demand(record.get('remoteRepository') is not None, '旧保存凭据缺原目标绑定，保留原提交及凭据待核。')
    demand(record['remoteRepository'] == destination['repository'], '保存重试目标与原目的仓不同，已保留原提交及凭据。')


def retry_save(args, pending, destination):
    request = save_request(args)
    if not pending.exists():
        last = pending.with_name('831-last-save.json')
        if not args.dry_run and last.is_file():
            record = json.loads(last.read_bytes())
            if record['request'] == request and git('rev-parse', 'HEAD') == record['commit']:
                check_saved_destination(record, destination)
                remote = remote_head(destination)
                demand(delivered_at(record['commit'], remote), '原保存提交与当前远端历史不符。')
                record['remoteHead'] = remote
                if request['release'] and mine(lock_at(args.base), args.actor):
                    SESSION_FILE.unlink(missing_ok=True)
                save_result(record)
                return True
        return False
    record = json.loads(pending.read_bytes())
    demand(not args.dry_run and record['request'] == request,
           '有未核回的保存，请以原保存参数重试。')
    check_saved_destination(record, destination)
    remote = remote_head(destination)
    head = git('rev-parse', 'HEAD')
    if head == args.base:
        demand(remote == head, '远端已另有提交，保留本地保存现场。')
        demand(mine(lock_at(head), args.actor) and git('write-tree') == record['tree'] and not changed_paths(),
               '暂存或工作副本与已核保存现场不符。')
        recheck_save(head, record['tree'])
        demand(configured_remote() == destination and mine(lock_at(head), args.actor),
               '重验期间实际远端或本检出的授课令牌已改变。')
        git('commit', '--cleanup=verbatim', '-m', record['commitMessage'])
    publish_save(record, pending, destination, remote)
    return True


def main():
    global SESSION_FILE
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    start = sub.add_parser('start')
    start.add_argument('--actor', choices=['GPT', 'Claude'], help='领取授课权；不加则只读接手')
    start.add_argument('--takeover', default='', help='上一会话未释放时，写明用户确认放弃或已补记的原因')
    sub.add_parser('check')
    save = sub.add_parser('save')
    save.add_argument('--base', required=True, help='start 或上一次 save 输出的 nextBase')
    save.add_argument('--actor', required=True, choices=['GPT', 'Claude'])
    save.add_argument('--message', required=True)
    save.add_argument('--dry-run', action='store_true')
    save.add_argument('--release', action='store_true', help='换端或日末：保存同时释放授课权')
    save.add_argument('--stop', action='store_true', help='仅限用户明确停课或断线接管，须有对应证据')
    save.add_argument('files', nargs='*', help='明确列出的仓库相对文件路径；禁止目录和通配符')
    args = parser.parse_args()
    check_git_environment()
    SESSION_FILE = git_dir() / '831-teaching-session'
    with save_mutex():
        return dispatch(args)


def dispatch(args):
    pending = SESSION_FILE.with_name('831-pending-save.json')
    if args.action == 'check':
        count = check()
        gate_call('对账', [], changed_paths())
        print(json.dumps(dict(passed=True, checks=count + 1), ensure_ascii=False))
        return
    destination = configured_remote(read_only=args.action == 'start' and not args.actor,
                                    allow_disabled=args.action == 'save' and args.dry_run)
    if args.action == 'start':
        demand(not pending.exists(), '有未核回的保存，请先以原参数重试保存。')
        clean()
        remote = remote_head(destination)
        git('merge-base', '--is-ancestor', 'HEAD', remote)
        git('merge', '--ff-only', remote)
        count = check()
        clean()
        base = git('rev-parse', 'HEAD')
        lock = lock_at(base)
        holder = lock.get('holder')
        if not args.actor or mine(lock, args.actor):
            print(json.dumps(dict(passed=True, base=base, nextBase=base, checks=count, lock=public(lock),
                                  heldByThisSession=bool(args.actor)), ensure_ascii=False))
            if args.actor:
                print_brief()
            return
        if holder:
            demand(bool(args.takeover.strip()),
                   f'授课权仍在{holder}的另一会话（自{lock.get("since")}起），没有保存释放。请先回到那里保存并释放；'
                   '若用户确认那边最后保存后的内容已放弃或已带来补记，再加 --takeover "原因" 接管。')
        token = secrets.token_hex(16)
        event = dict(event='takeover' if holder else 'claim', actor=args.actor, at=now(),
                     previousHolder=holder, reason=args.takeover.strip() or None)
        new = dict(holder=args.actor, since=event['at'], sessionHash=token_hash(token),
                   history=lock.get('history', []) + [event])
        demand(configured_remote() == destination, '领取授课权前 Git 远端已改变。')
        try:
            write_lock(new)
            git('add', '--', LOCK)
            if (ROOT / OLD_LOCK).is_file():
                git('rm', '--quiet', '--', OLD_LOCK)
            git('commit', '-m', f'授课权：{args.actor}接手\n\nTeaching-Client: {args.actor}')
        except Exception:
            restore_lock(base)
            raise
        store_local_bytes(SESSION_FILE, token.encode('utf-8'))
        commit = push_and_readback(git('rev-parse', 'HEAD'), destination)
        print(json.dumps(dict(passed=True, base=commit, nextBase=commit, checks=count, lock=public(new),
                              heldByThisSession=True), ensure_ascii=False))
        print_brief()
        return
    # save
    if retry_save(args, pending, destination):
        return
    demand(git('rev-parse', 'HEAD') == args.base, '本地提交与 --base 不同；保留修改并重新核对。')
    demand(remote_head(destination) == args.base, '另一端已更新 main；保留本地修改，合并并核对真实学习事实后重新核验，禁止强推。')
    demand(not git('diff', '--no-renames', '--cached', '--name-only'), '暂存区已有内容；先人工核对，禁止混入别的提交。')
    lock = lock_at(args.base)
    demand(mine(lock, args.actor),
           f'授课权不在本会话（当前：{lock.get("holder")}）；先 start --actor 领取，不能替另一端写入。')
    files = set(args.files)
    demand(not files & {LOCK, OLD_LOCK}, '授课权.json 只能由 start/save --release 写入，不能列入保存。')
    # 先验已装基线，再调用闸门；同一检出的两个保存不得同时写会话和回执。
    check()
    with reconcile_for_save(files, args.dry_run, args.release, args.stop) as planned_files:
        commit_save(args, lock, planned_files, destination)


def commit_save(args, lock, files, destination=None):
    def snapshot():
        return (git_z('status', '--porcelain', '--no-renames', '-z', '--untracked-files=all'), {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            if (ROOT / name).is_file() else None for name in files})
    before = snapshot()
    changed = changed_paths()
    demand(changed <= files, '核验期间发现未列入的变更。')
    count = check()
    demand(snapshot() == before, '核验期间文件发生变化；停止保存，请重新核验。')
    planned = sorted(changed | ({LOCK} if args.release else set()))
    if args.dry_run:
        print(json.dumps(dict(passed=True, dryRun=True, checks=count, files=planned, release=args.release),
                         ensure_ascii=False))
        return
    demand(destination is not None and configured_remote() == destination, '保存核验期间 Git 远端已改变。')
    demand(mine(lock, args.actor), '保存核验期间本检出的授课令牌已改变。')
    try:
        if args.release:
            at = now()
            write_lock(dict(holder=None, since=None,
                            history=lock.get('history', []) + [dict(event='release', actor=args.actor, at=at)],
                            releasedBy=args.actor, releasedAt=at))
        stage = sorted(files | ({LOCK} if args.release else set()))
        git('--literal-pathspecs', 'add', '--', *stage)
        demand(snapshot()[1] == before[1] and not changed_paths(),
               '暂存期间文件发生变化；人工核对后重新核验。')
        demand(set(git_z('diff', '--no-renames', '--cached', '--name-only', '-z')) == set(planned),
               '暂存文件集合变化；先人工核对。')
        message = args.message + '\n\nTeaching-Client: ' + args.actor
        commit_message = subprocess.run(['git', 'stripspace'], cwd=ROOT, input=message, text=True,
                                        check=True, capture_output=True).stdout.strip()
        record = dict(request=save_request(args), tree=git('write-tree'), checks=count,
                      commitMessage=commit_message, remoteRepository=destination['repository'])
        pending = SESSION_FILE.with_name('831-pending-save.json')
        store_save(pending, record)
        git('commit', '--cleanup=verbatim', '-m', commit_message)
    except BaseException:
        # 提交前失败：撤销暂存、锁恢复为 base 版本，保留其他修改，可直接重试
        if git('rev-parse', 'HEAD') == args.base:
            restore_lock(args.base)
            SESSION_FILE.with_name('831-pending-save.json').unlink(missing_ok=True)
        raise
    publish_save(record, pending, destination)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, OSError) as exc:
        print(json.dumps(dict(passed=False, error=str(exc)), ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
