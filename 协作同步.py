"""GPT/Claude 共用的只读接手、核验和显式文件保存入口。仅标准库。"""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOLDER = '持有端.json'
BJ = timezone(timedelta(hours=8))


def now():
    return datetime.now(BJ).strftime('%Y-%m-%d %H:%M 北京时间')


def holder():
    p = ROOT / HOLDER
    if not p.is_file():
        return {'holder': None, 'status': '空闲'}
    return json.loads(p.read_text(encoding='utf-8'))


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('start')
    sub.add_parser('check')
    take = sub.add_parser('take', help='在 start 之后认领教学持有权并立即推送')
    take.add_argument('--base', required=True)
    take.add_argument('--actor', required=True, choices=['GPT', 'Claude'])
    take.add_argument('--user-confirmed-takeover', metavar='用户原话',
                      help='上一端未释放（如额度耗尽）时，用户明确同意强制接手的原话')
    save = sub.add_parser('save')
    save.add_argument('--base', required=True, help='本次 start 输出的完整提交号')
    save.add_argument('--actor', required=True, choices=['GPT', 'Claude'])
    save.add_argument('--message', required=True)
    save.add_argument('--dry-run', action='store_true')
    save.add_argument('--release', action='store_true', help='保存同时释放持有权，供另一端接手')
    save.add_argument('files', nargs='+', help='明确列出的仓库相对文件路径；禁止目录和通配符')
    args = parser.parse_args()
    if args.action == 'start':
        clean()
        remote = remote_head()
        git('merge-base', '--is-ancestor', 'HEAD', remote)
        git('merge', '--ff-only', remote)
        count = check()
        clean()
        print(json.dumps(dict(passed=True, base=git('rev-parse', 'HEAD'), checks=count, holder=holder()),
                         ensure_ascii=False))
        return
    if args.action == 'take':
        clean()
        demand(git('rev-parse', 'HEAD') == args.base and remote_head() == args.base,
               '本地或远端已不是 start 输出的版本；重新 start。')
        h = holder()
        if h.get('holder') == args.actor and h.get('status') == '持有':
            print(json.dumps(dict(passed=True, alreadyHeld=True, holder=h), ensure_ascii=False))
            return
        forced = None
        if h.get('status') == '持有':
            demand(bool(args.user_confirmed_takeover and args.user_confirmed_takeover.strip()),
                   f"{h.get('holder')} 仍持有教学且未释放；请先在该端保存并释放。若该端已无法操作，"
                   '须用户明确同意并用 --user-confirmed-takeover 记录原话，接手后先核对未入库对话。')
            forced = {'from': h.get('holder'), 'userMessage': args.user_confirmed_takeover.strip()}
        doc = {'holder': args.actor, 'status': '持有', 'since': now(), 'base': args.base,
               'previous': h.get('holder'), 'forcedTakeover': forced}
        write_holder(doc)
        count = check()
        git('add', '--', HOLDER)
        git('commit', '-m', f'{args.actor} 认领831教学持有权\n\nTeaching-Client: {args.actor}')
        commit = git('rev-parse', 'HEAD')
        git('push', 'origin', 'HEAD:refs/heads/main')
        demand(git('ls-remote', 'origin', 'refs/heads/main').split()[0] == commit, '推送后远端不一致；不能视为已持有。')
        print(json.dumps(dict(passed=True, commit=commit, holder=doc, checks=count), ensure_ascii=False))
        return
    if args.action == 'check':
        print(json.dumps(dict(passed=True, checks=check()), ensure_ascii=False))
        return
    demand(git('rev-parse', 'HEAD') == args.base, '本地提交与接手版本不同；保留修改并重新核对。')
    demand(remote_head() == args.base, '另一端已更新 main；保留本地修改，合并并核对真实学习事实后重新核验，禁止强推。')
    demand(not git('diff', '--cached', '--name-only'), '暂存区已有内容；先人工核对，禁止混入别的提交。')
    h = holder()
    demand(h.get('status') == '持有' and h.get('holder') == args.actor,
           f"当前持有端为 {h.get('holder')}（{h.get('status')}）；本端须先 take 认领后才能保存。")
    files = set(args.files)
    if args.release and not args.dry_run:
        write_holder(dict(h, status='空闲', releasedAt=now(), releasedBy=args.actor))
    if args.release:
        files.add(HOLDER)
    for name in files:
        p = Path(name)
        demand(not p.is_absolute() and '..' not in p.parts and p.parts and p.parts[0] != '.git', '文件路径无效。')
        target = ROOT / p
        demand(target.resolve().is_relative_to(ROOT) and not target.is_symlink() and not target.is_dir(), '只允许仓库内明确文件。')
    changed = set(filter(None, git('diff', '--name-only', '-z').split('\0')))
    changed.update(filter(None, git('ls-files', '--others', '--exclude-standard', '-z').split('\0')))
    demand(changed and changed <= files, '没有变更，或还有未列入的变更；核清全部文件后再保存。')
    def snapshot():
        return (git('status', '--porcelain', '-z'), {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            if (ROOT / name).is_file() else None for name in files})
    before = snapshot()
    count = check()
    demand(snapshot() == before, '核验期间文件发生变化；停止保存，请重新核验。')
    if args.dry_run:
        print(json.dumps(dict(passed=True, dryRun=True, checks=count, files=sorted(changed)), ensure_ascii=False))
        return
    git('add', '--', *sorted(files))
    demand(snapshot()[1] == before[1] and not git('diff', '--name-only'),
           '暂存期间文件发生变化；保留暂存区，人工核对后重新核验。')
    demand(set(filter(None, git('diff', '--cached', '--name-only', '-z').split('\0'))) == changed,
           '暂存文件集合变化；保留暂存区，先人工核对。')
    git('commit', '-m', args.message + '\n\nTeaching-Client: ' + args.actor)
    commit = git('rev-parse', 'HEAD')
    git('push', 'origin', 'HEAD:refs/heads/main')
    observed = git('ls-remote', 'origin', 'refs/heads/main').split()[0]
    demand(observed == commit, '推送后远端已变化；本地提交保留，须重新核对远端，不能宣称完成交接。')
    print(json.dumps(dict(passed=True, pushed=True, commit=commit, checks=count), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, OSError) as exc:
        print(json.dumps(dict(passed=False, error=str(exc)), ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
