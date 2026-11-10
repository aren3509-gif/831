"""GPT/Claude 共用的只读接手、核验和显式文件保存入口。仅标准库。"""
import argparse
import hashlib
import json
import secrets
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOLDER = '持有端.json'
BJ = timezone(timedelta(hours=8))


def now():
    return datetime.now(BJ).strftime('%Y-%m-%d %H:%M 北京时间')


def git_dir():
    return Path(run('git', 'rev-parse', '--absolute-git-dir'))


def holder_at(commit):
    """从已核对的提交读取锁；工作区的锁不作权限依据。"""
    p = subprocess.run(['git', 'show', f'{commit}:{HOLDER}'], cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        return {'holder': None, 'status': '空闲'}
    return json.loads(p.stdout)


def public(h):
    return {k: (v[:8] + '…' if k == 'session' and v else v) for k, v in h.items()}


def my_session():
    f = SESSION_FILE
    return f.read_text(encoding='utf-8').strip() if f.is_file() else None


def write_holder(doc):
    (ROOT / HOLDER).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def run(*args):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f'{args[0]} 执行失败（退出码 {p.returncode}）；请在本机检查该命令，保留本地成果。')
    return p.stdout.strip()


def git(*args):
    return run('git', *args)


def demand(ok, message):
    if not ok:
        raise RuntimeError(message)


def clean():
    demand(not git('status', '--porcelain'), '工作区有未保存内容；先核对并保存，禁止覆盖或重置。')


def remote_head():
    git('fetch', '--quiet', 'origin', 'refs/heads/main:refs/remotes/origin/main')
    return git('rev-parse', 'refs/remotes/origin/main')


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


SESSION_FILE = git_dir() / '831-holder-session'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('start')
    sub.add_parser('check')
    take = sub.add_parser('take', help='在 start 之后认领教学持有权并立即推送')
    take.add_argument('--base', required=True)
    take.add_argument('--actor', required=True, choices=['GPT', 'Claude'])
    take.add_argument('--user-confirmed-takeover', metavar='用户原话',
                      help='上一会话未释放（如额度耗尽）时，用户明确同意强制接手的原话')
    save = sub.add_parser('save')
    save.add_argument('--base', required=True, help='take 或上一次 save 输出的完整提交号')
    save.add_argument('--actor', required=True, choices=['GPT', 'Claude'])
    save.add_argument('--message', required=True)
    save.add_argument('--dry-run', action='store_true')
    save.add_argument('--release', action='store_true', help='保存同时释放持有权，供另一会话接手')
    save.add_argument('files', nargs='*', help='明确列出的仓库相对文件路径；禁止目录和通配符')
    args = parser.parse_args()
    if args.action == 'start':
        clean()
        remote = remote_head()
        git('merge-base', '--is-ancestor', 'HEAD', remote)
        git('merge', '--ff-only', remote)
        count = check()
        clean()
        base = git('rev-parse', 'HEAD')
        h = holder_at(base)
        print(json.dumps(dict(passed=True, base=base, checks=count, holder=public(h),
                              heldByThisCheckout=bool(h.get('session')) and h.get('session') == my_session()),
                         ensure_ascii=False))
        return
    if args.action == 'check':
        print(json.dumps(dict(passed=True, checks=check()), ensure_ascii=False))
        return
    if args.action == 'take':
        clean()
        demand(git('rev-parse', 'HEAD') == args.base and remote_head() == args.base,
               '本地或远端已不是 start 输出的版本；重新 start。')
        h = holder_at(args.base)
        mine = h.get('status') == '持有' and h.get('session') and h.get('session') == my_session()
        if mine:
            print(json.dumps(dict(passed=True, alreadyHeld=True, commit=args.base, holder=public(h)),
                             ensure_ascii=False))
            return
        forced = None
        if h.get('status') == '持有':
            demand(bool(args.user_confirmed_takeover and args.user_confirmed_takeover.strip()),
                   f"{h.get('holder')} 的另一会话仍持有教学且未释放；请先在该会话保存并释放。若该会话已无法操作，"
                   '须用户明确同意并用 --user-confirmed-takeover 记录原话，接手后先核对未入库对话。')
            forced = {'fromActor': h.get('holder'), 'fromSessionTag': (h.get('session') or '')[:8],
                      'userMessage': args.user_confirmed_takeover.strip()}
        session = secrets.token_hex(16)
        doc = {'holder': args.actor, 'status': '持有', 'session': session, 'since': now(), 'base': args.base,
               'previous': h.get('holder'), 'forcedTakeover': forced}
        count = check()
        write_holder(doc)
        try:
            git('add', '--', HOLDER)
            git('commit', '-m', f'{args.actor} 认领831教学持有权\n\nTeaching-Client: {args.actor}')
        except Exception:
            # 提交前失败：撤销暂存并把锁恢复为 base 版本
            git('reset', '--quiet')
            if subprocess.run(['git', 'cat-file', '-e', f'{args.base}:{HOLDER}'], cwd=ROOT).returncode == 0:
                git('checkout', args.base, '--', HOLDER)
            else:
                (ROOT / HOLDER).unlink(missing_ok=True)
            raise
        commit = git('rev-parse', 'HEAD')
        SESSION_FILE.write_text(session, encoding='utf-8')
        git('push', 'origin', 'HEAD:refs/heads/main')
        demand(git('ls-remote', 'origin', 'refs/heads/main').split()[0] == commit, '推送后远端不一致；不能视为已持有。')
        print(json.dumps(dict(passed=True, commit=commit, holder=public(doc), checks=count), ensure_ascii=False))
        return
    # save
    demand(git('rev-parse', 'HEAD') == args.base, '本地提交与接手版本不同；保留修改并重新核对。')
    demand(remote_head() == args.base, '另一端已更新 main；保留本地修改，合并并核对真实学习事实后重新核验，禁止强推。')
    demand(not git('diff', '--cached', '--name-only'), '暂存区已有内容；先人工核对，禁止混入别的提交。')
    h = holder_at(args.base)  # 只信已核对的 base 提交中的锁，不信工作区
    legacy = h.get('status') == '持有' and 'session' not in h and h.get('holder') == args.actor and args.release
    demand(legacy or (h.get('status') == '持有' and h.get('holder') == args.actor
                      and h.get('session') and h.get('session') == my_session()),
           f"本检出不是当前持有会话（持有端 {h.get('holder')}，{h.get('status')}）；须先 start 后 take 认领。")
    files = set(args.files)
    demand(HOLDER not in files, '持有端.json 只能由 take 或 save --release 写入，不能列入普通保存。')
    for name in files:
        p = Path(name)
        demand(not p.is_absolute() and '..' not in p.parts and p.parts and p.parts[0] != '.git', '文件路径无效。')
        target = ROOT / p
        demand(target.resolve().is_relative_to(ROOT) and not target.is_symlink() and not target.is_dir(), '只允许仓库内明确文件。')
    changed = set(filter(None, git('diff', '--name-only', '-z').split('\0')))
    changed.update(filter(None, git('ls-files', '--others', '--exclude-standard', '-z').split('\0')))
    demand(HOLDER not in changed, '工作区的持有端.json 被改动；先恢复为 base 版本，禁止手改锁。')
    demand((changed or args.release) and changed <= files, '没有变更，或还有未列入的变更；核清全部文件后再保存。')
    def snapshot():
        return (git('status', '--porcelain', '-z'), {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            if (ROOT / name).is_file() else None for name in files})
    before = snapshot()
    count = check()
    demand(snapshot() == before, '核验期间文件发生变化；停止保存，请重新核验。')
    planned = sorted(changed | ({HOLDER} if args.release else set()))
    if args.dry_run:
        print(json.dumps(dict(passed=True, dryRun=True, checks=count, files=planned, release=args.release),
                         ensure_ascii=False))
        return
    original_lock = (ROOT / HOLDER).read_bytes() if (ROOT / HOLDER).is_file() else None
    stage = sorted(files | ({HOLDER} if args.release else set()))
    try:
        if args.release:
            write_holder({k: v for k, v in dict(h, status='空闲', releasedAt=now(), releasedBy=args.actor).items()
                          if k != 'session'})
        git('add', '--', *stage)
        demand(snapshot()[1] == before[1] and not git('diff', '--name-only'),
               '暂存期间文件发生变化；保留暂存区，人工核对后重新核验。')
        demand(set(filter(None, git('diff', '--cached', '--name-only', '-z').split('\0'))) == set(planned),
               '暂存文件集合变化；先人工核对。')
        git('commit', '-m', args.message + '\n\nTeaching-Client: ' + args.actor)
    except Exception:
        # 提交前失败：撤销暂存、恢复锁原字节，保留用户其他修改
        git('reset', '--quiet')
        if args.release:
            if original_lock is None:
                (ROOT / HOLDER).unlink(missing_ok=True)
            else:
                (ROOT / HOLDER).write_bytes(original_lock)
        raise
    commit = git('rev-parse', 'HEAD')
    if args.release:
        SESSION_FILE.unlink(missing_ok=True)
    git('push', 'origin', 'HEAD:refs/heads/main')
    observed = git('ls-remote', 'origin', 'refs/heads/main').split()[0]
    demand(observed == commit, '推送后远端已变化；本地提交保留，须重新核对远端，不能宣称完成交接。')
    print(json.dumps(dict(passed=True, pushed=True, commit=commit, checks=count, released=args.release),
                     ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, OSError) as exc:
        print(json.dumps(dict(passed=False, error=str(exc)), ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
