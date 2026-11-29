"""本地宿主公用函数（由第7.2项仓外演练的 隔离.py 复制而来）。正式模式由 启动.py 设 LOCAL_HOST_FORMAL=1，允许 https 远端；演练仍只许本地 file 远端。"""
"""第7.2项仅限仓外的共享执行边界。"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
RUNS = Path('/tmp') / ('831-gate-runs-' + str(os.getuid()))
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
ADMISSION = '方案/课堂执行/课堂准入核验R5.py'
BRANCH = 'refs/heads/发送闸门放行日志'
MARKER = '隔离副本.json'


def need(ok, message):
    if not ok:
        raise ValueError(message)


def prepare_runs():
    RUNS.mkdir(mode=0o700,exist_ok=True)
    info=RUNS.lstat()
    need(RUNS.is_dir() and not RUNS.is_symlink() and info.st_uid==os.getuid() and not (info.st_mode & 0o077),
         '仓外演练目录必须为当前用户私有的普通目录')


@contextmanager
def socket_address(path):
    # AF_UNIX 路径长度固定，中文或深层检出借父目录 fd 缩短地址。
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield f'/proc/self/fd/{fd}/{path.name}'
    finally:
        os.close(fd)


def same_user(conn):
    import socket
    import struct
    _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid == os.geteuid()


def is_project_origin(remote):
    return remote in {'https://github.com/aren3509-gif/831', 'https://github.com/aren3509-gif/831.git'}


def safe_env():
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_') and k not in
           {'PYTHONPATH','PYTHONSTARTUP','SSH_AUTH_SOCK','GH_TOKEN','GITHUB_TOKEN'}}
    protocols = 'file:https' if os.environ.get('LOCAL_HOST_FORMAL') == '1' else 'file'
    return env | dict(GIT_ALLOW_PROTOCOL=protocols, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null')


def git(root, *args, check=True, bytes_out=False):
    p = subprocess.run(['git',*args],cwd=root,env=safe_env(),capture_output=True,check=check)
    return p.stdout if bytes_out else p.stdout.decode().strip()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha(path.read_bytes())


def encoded(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def read(path):
    return json.loads(path.read_bytes())


def store(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        name = f.name
        f.write(encoded(obj)+b'\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(name,path)


def rel(root, value):
    p = Path(value)
    need(p.parts and not p.is_absolute() and '..' not in p.parts and '.git' not in p.parts,
         '须明确列出副本内相对文件路径')
    resolved=(root/p).resolve()
    need(resolved.is_relative_to(root) and resolved != root,'文件超出副本')
    return resolved


def git_directories(root):
    return tuple(Path(line).resolve() for line in git(
        root, 'rev-parse', '--path-format=absolute', '--git-dir', '--git-common-dir').splitlines())


def teaching_identity(root, git_dir, *, verify=True):
    token = git_dir / '831-teaching-session'
    try:
        info = token.lstat()
    except FileNotFoundError:
        return None
    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, '演练授课令牌须为该检出的独立普通文件')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(token, flags), encoding='utf-8') as handle:
        current = os.fstat(handle.fileno())
        need(os.path.samestat(info, current) and current.st_nlink == 1, '核验期间演练授课令牌改变')
        value = handle.read().strip()
    digest = sha(value.encode())
    need(value, '授课令牌为空')
    if verify:
        committed = json.loads(git(root, 'show', 'HEAD:授课权.json'))
        need(committed.get('holder') in ('GPT', 'Claude') and committed.get('sessionHash') == digest,
             '演练授课令牌与本检出已提交授课权不一致')
    return digest


def check_rehearsal_source(source, run, checkout, rehearsal_identity):
    need(isinstance(source, str) and Path(source).is_absolute(), '演练标记须记录真实检出的完整路径')
    live = Path(source).resolve()
    need(live.is_dir() and not live.is_relative_to(run) and not run.is_relative_to(live)
         and Path(git(live, 'rev-parse', '--show-toplevel')).resolve() == live,
         '演练标记的真实检出须为独立的实际工作树根')
    directories = git_directories(live)
    need(not any(folder.is_relative_to(run) or run.is_relative_to(folder) for folder in directories),
         '真实检出和演练使用了相同 Git 元数据')
    live_identity = teaching_identity(live, directories[0])
    need(live_identity and live_identity != rehearsal_identity,
         '课堂演练须用与真实检出不同的已核授课令牌')
    day = read(live / RUNTIME).get('day')
    need(type(day) is int and day > 0 and read(checkout / RUNTIME).get('day') == day, '真实检出和演练课次不同')
    name = f'发送闸门/备课/第{day:02d}天/备课来源.json'
    original = git(live, 'show', 'HEAD:' + name, bytes_out=True)
    candidate = git(checkout, 'show', 'HEAD:' + name, bytes_out=True)
    need(original == candidate and (live / name).read_bytes() == original and (checkout / name).read_bytes() == candidate,
         '演练未使用真实检出的同课次已保存备课来源')


def sandbox(path, *, checking_save=False):
    prepare_runs()
    run=Path(path).resolve()
    need(run.parent==RUNS.resolve() and run.is_dir() and (run/MARKER).is_file(),
         '只能操作本程序新建并带隔离标识的 /tmp 副本')
    checkout=(run/'checkout').resolve()
    bare=(run/'origin.git').resolve()
    need(checkout.parent==bare.parent==run and checkout.is_dir() and bare.is_dir(),
         '隔离副本或测试远端越界')
    remotes=git(checkout,'remote').splitlines()
    need(remotes==['origin'] and git(checkout,'remote','get-url','--all','origin')==str(bare)
         and git(checkout,'remote','get-url','--push','--all','origin')==str(bare)
         and git(bare,'rev-parse','--is-bare-repository')=='true','测试检出只能连接本演练本地裸远端')
    need(git_directories(checkout) == (checkout/'.git', checkout/'.git') and git_directories(bare) == (bare, bare)
         and Path(git(checkout,'rev-parse','--show-toplevel')).resolve() == checkout, '不允许共享原仓 Git 元数据')
    marker = read(run / MARKER)
    need(isinstance(marker, dict), '演练隔离标记须为对象')
    # 正常保存会另核原提交的持权；释放提交已产生、尚未推送时，HEAD 暂无持有端。
    identity = teaching_identity(checkout, checkout / '.git', verify=not checking_save)
    if '真实检出' in marker:
        check_rehearsal_source(marker['真实检出'], run, checkout, identity)
    return run,checkout,bare

def rehearsal_side_state(run, side, *, create=False):
    """共享同一隔离放行日志，各端的真实输入和投递各用自己的私有状态。"""
    need(side in ('GPT', 'Claude'), '演练端别无效')
    folder = run / '分端'
    state = folder / side
    for path in (folder, state):
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        need(path.is_dir() and not path.is_symlink(), '演练分端状态目录不存在或类型不符')
        stat_result = path.stat()
        need(stat_result.st_uid == os.geteuid() and not stat_result.st_mode & 0o077, '演练分端状态目录须由当前用户独占')
    return state
