#!/usr/bin/env python3
"""831 本地宿主（正式）启动器。

手机与云端都没有系统管理员部署的原生宿主；本宿主由授课端在本机以 root 运行，提供闸门要求的
收件端（/run/831-native/<端>.sock）与输入服务。它不是独立第三方：授课端登记的事实按原样回答并标
hostKind=local-teacher-host；第二层由 GitHub 服务器上的“核验831”重核（用户 2026-11-28 同意两层方案）。

  python3 -B 发送闸门/本地宿主/启动.py 启动 --端 Claude
  python3 -B 发送闸门/本地宿主/启动.py 状态 --端 Claude
  python3 -B 发送闸门/本地宿主/启动.py 停止 --端 Claude
  python3 -B 发送闸门/本地宿主/启动.py 登记消息 --端 Claude --文本 "用户原话"   # 每条用户/学生消息先登记，再运行闸门命令
  python3 -B 发送闸门/本地宿主/启动.py 审查号 --端 Claude --包 审查包.json --审查者 X --模型 M --强度 E
  python3 -B 发送闸门/本地宿主/启动.py 意图 --端 Claude --消息 消息号 --意图 final|draft|help|critique

状态库在 手机课堂记录/本地宿主/<端>/，随进度提交；进程号与端点不入库。
"""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import time

from 隔离 import need, store

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NATIVE = Path('/run/831-native')
RUNTIME = Path('/run/831-local-host')
HOST_UID = 0
HOST_KIND = 'local-teacher-host'
SCRIPTS = {'provider': '本地输入服务.py', 'receiver': '受控收件.py'}
READY, ABSENT, BROKEN = 0, 1, 2


def state_dir(side):
    return ROOT / '手机课堂记录' / '本地宿主' / side


def runtime_dir(side):
    return RUNTIME / side


def endpoints(side):
    return dict(provider=state_dir(side) / 'ipc' / 'provider' / (side + '.sock'),
                receiver=NATIVE / (side + '.sock'))


def origin():
    return subprocess.run(['git', '-C', str(ROOT), 'remote', 'get-url', 'origin'], check=True,
                          capture_output=True, text=True).stdout.strip()


def env():
    return dict(os.environ, LOCAL_HOST_FORMAL='1', PYTHONDONTWRITEBYTECODE='1')


def lstat(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def directory(path, mask=0o022):
    st = path.lstat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid == HOST_UID and not (st.st_mode & mask),
         '宿主目录类型、属主或权限不符：' + str(path))


def check_directories(side):
    provider = endpoints(side)['provider'].parent
    for path, mask in ((NATIVE.parent, 0o022), (NATIVE, 0o022), (RUNTIME.parent, 0o022),
                       (RUNTIME, 0o022), (runtime_dir(side), 0o077),
                       (state_dir(side), 0o022),
                       (provider.parent, 0o022), (provider, 0o077)):
        need(path.resolve() == path, '宿主路径经过符号链接：' + str(path))
        if lstat(path) is not None:
            directory(path, mask)


def info(side):
    path = runtime_dir(side) / '进程.json'
    directory(RUNTIME)
    directory(path.parent, 0o077)
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid == HOST_UID and not (st.st_mode & 0o022),
         '进程记录类型、属主或权限不符')
    current = json.loads(path.read_text(encoding='utf-8'))
    need(isinstance(current, dict) and current.get('side') == side and current.get('hostKind') == HOST_KIND,
         '进程记录的端别、宿主类型或格式不符')
    need(current.get('state') == str(state_dir(side)), '进程记录属于其他检出：' + str(current.get('state')))
    need(all(type(current.get(role)) is int and current[role] > 1 for role in SCRIPTS)
         and current['provider'] != current['receiver'], '进程记录的进程号无效')
    need('endpoints' not in current or isinstance(current['endpoints'], dict), '进程记录的端点格式不符')
    if 'startTimes' in current:
        starts = current['startTimes']
        need(isinstance(starts, dict) and starts.keys() == SCRIPTS.keys()
             and all(type(value) is int and value >= 0 for value in starts.values()), '进程出生标识格式不符')
    return current


def script_args(side, role):
    return ['-B', str(HERE / SCRIPTS[role]), '服务-正式', str(state_dir(side)), '--端', side, '--检出', str(ROOT)]


def receiver_args(side, provider, remote):
    return ['--远端', remote, '--端点目录', str(NATIVE),
            '--输入服务', str(endpoints(side)['provider']), '--输入进程', str(provider)]


def process_start_time(process):
    # stat 的第 2 字段允许空格和右括号。最后一个右括号之后从第 3 字段开始。
    _, separator, fields = (process / 'stat').read_text().rpartition(')')
    fields = fields.split()
    need(separator and len(fields) > 19, '无法读取进程出生标识：' + str(process))
    return int(fields[19])


def check_process(side, role, current):
    pid = current[role]
    process = Path('/proc') / str(pid)
    need(process.stat().st_uid == HOST_UID, f'{SCRIPTS[role]}进程 {pid} 的属主不符')
    cmd = os.fsdecode((process / 'cmdline').read_bytes()).rstrip('\0').split('\0')[1:]
    base = script_args(side, role)
    matches = cmd == base if role == 'provider' else (
        len(cmd) == len(base) + 8 and cmd == base + receiver_args(side, current['provider'], cmd[len(base) + 1]))
    need(matches, f'{SCRIPTS[role]}进程 {pid} 已退出、属于其他检出或不是本宿主的进程')
    if 'startTimes' in current:
        need(process_start_time(process) == current['startTimes'][role],
             f'{SCRIPTS[role]}进程 {pid} 的出生标识不符')
    return process


def endpoint_identity(st):
    return [st.st_dev, st.st_ino, st.st_ctime_ns]


def check_endpoint(path, process, recorded=None):
    st = path.lstat()
    need(stat.S_ISSOCK(st.st_mode) and st.st_uid == HOST_UID and stat.S_IMODE(st.st_mode) == 0o600,
         '宿主套接字类型、属主或权限不符：' + str(path))
    identity = endpoint_identity(st)
    need(recorded is None or recorded == identity, '宿主套接字已被替换：' + str(path))
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(0.5)
        try:
            peer.connect(str(path))
        except OSError as exc:
            raise ValueError('无法连接当前宿主套接字监听：' + str(path)) from exc
        creds = struct.Struct('iII')
        pid, uid, _ = creds.unpack(peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, creds.size))
        need(pid == int(process.name) and uid == HOST_UID, '宿主套接字由其他进程监听：' + str(path))
    need(identity == endpoint_identity(path.lstat()), '宿主套接字已被替换：' + str(path))
    return identity


def check_http_listener(pid, port):
    process = Path('/proc') / str(pid)
    loopback = struct.unpack('=I', socket.inet_aton('127.0.0.1'))[0]
    address = f'{loopback:08X}:{port:04X}'
    lines = (process / 'net' / 'tcp').read_text().splitlines()[1:]
    listeners = {'socket:[' + fields[9] + ']' for fields in map(str.split, lines)
                 if len(fields) > 9 and fields[1] == address and fields[3] == '0A'}
    for fd in (process / 'fd').iterdir() if listeners else ():
        try:
            if os.readlink(fd) in listeners:
                return
        except FileNotFoundError:
            continue
    raise ValueError('收件 HTTP 地址没有本次收件进程的监听')


def check_receiver_config(side, pid):
    path = state_dir(side) / '受控进程.json'
    try:
        st = path.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid == HOST_UID and not (st.st_mode & 0o022),
             '记录类型、属主或权限不符')
        config = json.loads(path.read_text(encoding='utf-8'))
        need(isinstance(config, dict), '记录格式不符')
        need(type(config.get('pid')) is int and config['pid'] == pid, '收件进程号不符')
        need(config.get('side') == side, '收件端别不符')
        need(config.get('hasIndependentInputService') is True, '收件端未登记输入服务')
        http = config.get('http')
        match = re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})', http) if isinstance(http, str) else None
        need(match and 0 < int(match[1]) <= 65535, '收件 HTTP 地址不符')
        check_http_listener(pid, int(match[1]))
    except (OSError, ValueError) as exc:
        raise ValueError('受控进程.json：' + str(exc)) from exc


def check_ready(side, current):
    recorded = current.get('endpoints')
    for role, path in endpoints(side).items():
        need(lstat(path) is not None, '缺少宿主套接字：' + str(path))
        actual = check_endpoint(path, check_process(side, role, current), recorded.get(role) if recorded else None)
        need(recorded is None or actual == recorded.get(role), '宿主套接字已被替换：' + str(path))
    check_receiver_config(side, current['receiver'])


def inspect(side):
    paths = endpoints(side)
    state = state_dir(side)
    rt = runtime_dir(side)
    marker = rt / '进程.json'
    try:
        check_directories(side)
        if lstat(marker) is None:
            leftovers = [str(path) for path in (*paths.values(), state / '受控进程.json') if lstat(path) is not None]
            need(not leftovers, '缺少进程记录，但仍有端点或收件进程记录：' + '、'.join(leftovers))
            return ABSENT, '没有活动进程记录或端点，正式放行需先启动'
        current = info(side)
        check_ready(side, current)
        return READY, '输入服务 %d，收件端 %d，端点 %s' % (current['provider'], current['receiver'], paths['receiver'])
    except (OSError, ValueError, RuntimeError) as exc:
        return BROKEN, str(exc)


@contextmanager
def runtime_lock(side, create=False):
    rt = runtime_dir(side)
    if create:
        directory(RUNTIME.parent)
        RUNTIME.mkdir(exist_ok=True, mode=0o755)
    directory(RUNTIME)
    if create:
        rt.mkdir(exist_ok=True, mode=0o700)
    directory(rt, 0o077)
    fd = os.open(rt, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def spawn(side, role, log, *extra):
    with log.open('ab') as output:
        return subprocess.Popen([sys.executable, *script_args(side, role), *extra], cwd=HERE, env=env(),
                                stdout=output, stderr=output, start_new_session=True)


def wait_ready(side, role, path, child, log, seconds):
    deadline = time.monotonic() + seconds
    detail = '端点尚未建立'
    while child.poll() is None and time.monotonic() < deadline:
        try:
            process = Path('/proc') / str(child.pid)
            bound = check_endpoint(path, process)
            if role == 'receiver':
                check_receiver_config(side, child.pid)
            return bound, process_start_time(process)
        except (OSError, ValueError) as exc:
            detail = str(exc)
        time.sleep(0.2)
    raise ValueError(f'{log.stem}未就绪（{detail}），见 {log}')


def end_child(child):
    if child is None:
        return
    child.terminate()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def start(side):
    need(os.geteuid() == HOST_UID, '本地宿主须以 root 运行（闸门核对端点属主为 root）')
    with runtime_lock(side, create=True):
        code, detail = inspect(side)
        if code == READY:
            print('本地宿主已在运行：' + side + '（' + detail + '）')
            return 0
        need(code == ABSENT, '本地宿主状态异常，先核实现场：' + detail)
        rt, state = runtime_dir(side), state_dir(side)
        paths = endpoints(side)
        remote = origin()
        state.mkdir(parents=True, exist_ok=True)
        directory(state)
        directory(NATIVE.parent)
        NATIVE.mkdir(exist_ok=True, mode=0o755)
        directory(NATIVE)
        children, bound, starts = {}, {}, {}

        def interrupted(*_):
            raise SystemExit('本地宿主启动被终止')

        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            for role, label, seconds in (('provider', '输入服务', 10), ('receiver', '收件端', 30)):
                log = rt / (label + '.log')
                extra = receiver_args(side, children['provider'].pid, remote) if role == 'receiver' else []
                children[role] = spawn(side, role, log, *extra)
                bound[role], starts[role] = wait_ready(side, role, paths[role], children[role], log, seconds)
            need(all(child.poll() is None for child in children.values()), '有宿主进程在启动期间退出')
            current = dict(provider=children['provider'].pid, receiver=children['receiver'].pid,
                           side=side, hostKind=HOST_KIND, state=str(state), endpoints=bound, startTimes=starts)
            check_directories(side)
            check_ready(side, current)
            store(rt / '进程.json', current)
        except BaseException:
            try:
                end_child(children.get('receiver'))
            finally:
                end_child(children.get('provider'))
            raise
        finally:
            signal.signal(signal.SIGTERM, previous)
    print('本地宿主已启动：%s（输入服务 %d，收件端 %d，端点 %s）'
          % (side, current['provider'], current['receiver'], paths['receiver']))
    return 0


def stop(side):
    need(os.geteuid() == HOST_UID, '本地宿主须以 root 停止')
    rt = runtime_dir(side)
    marker = rt / '进程.json'
    if lstat(rt) is not None:
        with runtime_lock(side), ExitStack() as handles:
            if lstat(marker) is None:
                return stop_absent(side)
            check_directories(side)
            current = info(side)
            children = []
            for role, path in reversed(tuple(endpoints(side).items())):
                try:
                    fd = os.pidfd_open(current[role])
                except ProcessLookupError:
                    continue
                handles.callback(os.close, fd)
                poll = select.poll()
                poll.register(fd, select.POLLIN)
                if poll.poll(0):
                    continue
                process = check_process(side, role, current)
                endpoint_proof = False
                if lstat(path) is not None:
                    actual = check_endpoint(path, process, current.get('endpoints', {}).get(role))
                    need('endpoints' not in current or actual == current['endpoints'].get(role),
                         '宿主套接字已被替换：' + str(path))
                    endpoint_proof = 'endpoints' in current
                need('startTimes' in current or endpoint_proof,
                     f'{SCRIPTS[role]}进程 {current[role]} 缺少出生标识和可核验的原端点，保留现场')
                children.append((fd, poll))
            for fd, poll in children:
                try:
                    signal.pidfd_send_signal(fd, signal.SIGTERM)
                except ProcessLookupError:
                    continue
                need(poll.poll(5000), '本地宿主进程未退出，保留进程记录供核实')
            need(all(lstat(path) is None for path in endpoints(side).values()),
                 '仍有宿主套接字，保留进程记录供核实')
            need(lstat(state_dir(side) / '受控进程.json') is None,
                 '仍有受控进程.json，保留进程记录供核实')
            marker.unlink()
            return stop_absent(side)
    return stop_absent(side)


def stop_absent(side):
    code, detail = inspect(side)
    need(code == ABSENT, '本地宿主状态异常，先核实现场：' + detail)
    print('本地宿主已停止：' + side)
    return 0


def status(side):
    code, detail = inspect(side)
    print(('运行中', '未运行', '状态异常')[code] + '：' + side + '（' + detail + '）')
    return code


def tool(script, *args):
    return subprocess.run([sys.executable, '-B', str(HERE / script), *args], cwd=HERE, env=env()).returncode


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    for name in ('启动', '停止', '状态'):
        s.add_parser(name).add_argument('--端', choices=('Claude', 'GPT'), required=True)
    x = s.add_parser('登记消息'); x.add_argument('--端', choices=('Claude', 'GPT'), required=True)
    x.add_argument('--文本', required=True); x.add_argument('--键'); x.add_argument('--答复'); x.add_argument('--附件', action='append', default=[])
    x.add_argument('--读题', action='store_true')
    x = s.add_parser('审查号'); x.add_argument('--端', choices=('Claude', 'GPT'), required=True)
    x.add_argument('--包', required=True); x.add_argument('--审查者', required=True); x.add_argument('--模型', required=True); x.add_argument('--强度', required=True)
    x = s.add_parser('意图'); x.add_argument('--端', choices=('Claude', 'GPT'), required=True)
    x.add_argument('--消息', required=True); x.add_argument('--意图', required=True); x.add_argument('--用途', default='submission')
    a = p.parse_args()
    if a.cmd in ('启动', '停止'):
        try:
            return (start if a.cmd == '启动' else stop)(a.端)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            print(str(exc), file=sys.stderr)
            return BROKEN
    if a.cmd == '状态':
        return status(a.端)
    state = str(state_dir(a.端))
    if a.cmd == '登记消息':
        extra = (['--键', a.键] if a.键 else []) + (['--答复', a.答复] if a.答复 else []) + \
                sum((['--附件', f] for f in a.附件), []) + (['--读题'] if a.读题 else [])
        return tool('受控收件.py', '登记消息', state, '--检出', str(ROOT), '--文本', a.文本, *extra)
    if a.cmd == '审查号':
        return tool('本地输入服务.py', '审查号', state, '--包', str(Path(a.包).resolve()), '--审查者', a.审查者,
                    '--模型', a.模型, '--强度', a.强度)
    return tool('本地输入服务.py', '意图', state, '--消息', a.消息, '--意图', a.意图, '--用途', a.用途)


if __name__ == '__main__':
    sys.exit(main())
