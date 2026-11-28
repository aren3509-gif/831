#!/usr/bin/env python3
"""返工试装：在仓库外新克隆里按序 apply 返工补丁 → rebind → 备课 N → 为改动过的稿生成冷读包。

用法（在仓库根运行）：
  python3 -B 交接/Claude施工/工具/返工试装.py --天 1 --出 /tmp/返工试装 交接/Claude施工/返工/A1/patch.json [更多 patch.json …]
输出：/tmp/返工试装/检出（已试装的克隆）、/tmp/返工试装/冷读包/<稿名>.冷读包.json、/tmp/返工试装/改动稿.json。
真实检出不动；克隆里的改动不提交。
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

R12 = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'


def run(cwd, *args):
    out = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if out.returncode:
        raise SystemExit('失败：' + ' '.join(map(str, args)) + '\n' + out.stdout[-2000:] + out.stderr[-2000:])
    return out.stdout


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--天', type=int, required=True)
    p.add_argument('--出', required=True)
    p.add_argument('patches', nargs='+')
    a = p.parse_args()
    root = Path.cwd()
    out = Path(a.出)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    clone = out / '检出'
    branch = run(root, 'git', 'rev-parse', '--abbrev-ref', 'HEAD').strip()
    run(out, 'git', 'clone', '-q', '--no-local', str(root), str(clone))
    run(clone, 'git', 'checkout', '-q', branch)
    staged = out / '补丁'
    staged.mkdir()
    for k, patch in enumerate(a.patches):
        copy = staged / ('%02d-' % k + Path(patch).parent.name + '.json')
        shutil.copyfile(root / patch, copy)   # apply 会在补丁旁写 pairs 文件，不能写进真实检出
        print(run(clone, sys.executable, '-I', '-B', R12, 'apply', str(copy)).strip()[-300:])
    run(clone, sys.executable, '-I', '-B', R12, 'rebind')
    print(run(clone, sys.executable, '-B', '发送闸门.py', '备课', str(a.天)).strip()[-200:])
    changed = [line[3:].strip().strip('"') for line in run(clone, 'git', '-c', 'core.quotepath=false', 'status', '--porcelain',
                                                            '--', '发送闸门/备课/第%02d天' % a.天).splitlines()]
    drafts = sorted(c for c in changed if c.endswith('.md'))
    (out / '冷读包').mkdir()
    made = []
    for d in drafts:
        r = subprocess.run([sys.executable, '-B', '发送闸门.py', '冷读包', d], cwd=clone, capture_output=True, text=True)
        if r.returncode == 0:
            (out / '冷读包' / (Path(d).stem + '.冷读包.json')).write_text(r.stdout, encoding='utf-8')
            made.append(Path(d).stem)
    (out / '改动稿.json').write_text(json.dumps(dict(改动稿=drafts, 冷读包=made), ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(dict(改动稿=drafts, 冷读包=made), ensure_ascii=False))


if __name__ == '__main__':
    main()
