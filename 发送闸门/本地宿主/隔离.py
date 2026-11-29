"""本地宿主公用函数（由第7.2项仓外演练的 隔离.py 复制而来）。正式模式由 启动.py 设 LOCAL_HOST_FORMAL=1，允许 https 远端；演练仍只许本地 file 远端。"""
"""第7.2项仅限仓外的共享执行边界。"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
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


def sandbox(path):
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
    need(Path(git(checkout,'rev-parse','--absolute-git-dir')).resolve()==checkout/'.git',
         '不允许共享原仓Git目录')
    return run,checkout,bare
