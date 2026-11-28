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
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NATIVE = Path('/run/831-native')


def state_dir(side):
    return ROOT / '手机课堂记录' / '本地宿主' / side


def runtime_dir(side):
    return Path('/run/831-local-host') / side


def origin():
    return subprocess.run(['git', '-C', str(ROOT), 'remote', 'get-url', 'origin'], check=True,
                          capture_output=True, text=True).stdout.strip()


def env():
    return dict(os.environ, LOCAL_HOST_FORMAL='1', PYTHONDONTWRITEBYTECODE='1')


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def info(side):
    path = runtime_dir(side) / '进程.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def start(side):
    if os.geteuid() != 0:
        raise SystemExit('本地宿主须以 root 运行（闸门核对端点属主为 root）')
    current = info(side)
    if current and alive(current.get('provider')) and alive(current.get('receiver')):
        print('本地宿主已在运行：' + side)
        return 0
    state, rt = state_dir(side), runtime_dir(side)
    state.mkdir(parents=True, exist_ok=True)
    rt.mkdir(parents=True, exist_ok=True, mode=0o700)
    NATIVE.mkdir(parents=True, exist_ok=True, mode=0o755)
    for stale in (NATIVE / (side + '.sock'), state / 'ipc' / 'provider' / (side + '.sock')):
        if stale.exists() and not current:
            stale.unlink()
    log = (rt / '输入服务.log').open('ab')
    provider = subprocess.Popen([sys.executable, '-B', str(HERE / '本地输入服务.py'), '服务-正式', str(state),
                                 '--端', side, '--检出', str(ROOT)], cwd=HERE, env=env(), stdout=log, stderr=log,
                                start_new_session=True)
    sock = state / 'ipc' / 'provider' / (side + '.sock')
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.2)
    if not sock.exists():
        raise SystemExit('输入服务没有起来，见 ' + str(rt / '输入服务.log'))
    log = (rt / '收件端.log').open('ab')
    receiver = subprocess.Popen([sys.executable, '-B', str(HERE / '受控收件.py'), '服务-正式', str(state),
                                 '--端', side, '--检出', str(ROOT), '--远端', origin(), '--端点目录', str(NATIVE),
                                 '--输入服务', str(sock), '--输入进程', str(provider.pid)],
                                cwd=HERE, env=env(), stdout=log, stderr=log, start_new_session=True)
    endpoint = NATIVE / (side + '.sock')
    for _ in range(150):
        if endpoint.exists():
            break
        time.sleep(0.2)
    if not endpoint.exists():
        raise SystemExit('收件端没有起来，见 ' + str(rt / '收件端.log'))
    (rt / '进程.json').write_text(json.dumps(dict(provider=provider.pid, receiver=receiver.pid, side=side,
                                                  hostKind='local-teacher-host', state=str(state)),
                                             ensure_ascii=False), encoding='utf-8')
    print('本地宿主已启动：%s（输入服务 %d，收件端 %d，端点 %s）' % (side, provider.pid, receiver.pid, endpoint))
    return 0


def stop(side):
    current = info(side)
    for key in ('receiver', 'provider'):
        pid = current.get(key)
        if alive(pid):
            os.kill(pid, signal.SIGTERM)
    (runtime_dir(side) / '进程.json').unlink(missing_ok=True)
    print('本地宿主已停止：' + side)
    return 0


def status(side):
    current = info(side)
    ok = bool(current) and alive(current.get('provider')) and alive(current.get('receiver')) \
        and (NATIVE / (side + '.sock')).exists()
    print(('运行中' if ok else '未运行') + '：' + side + ('（' + json.dumps(current, ensure_ascii=False) + '）' if current else ''))
    return 0 if ok else 1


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
    if a.cmd == '启动':
        return start(a.端)
    if a.cmd == '停止':
        return stop(a.端)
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
