#!/usr/bin/env python3
"""返工试装：在仓库外新克隆里按序 apply 返工补丁 → rebind → 备课 N → 生成冷读包。

用法（在仓库根运行）：
  python3 -B 交接/Claude施工/工具/返工试装.py --天 1 --出 /tmp/返工试装 交接/Claude施工/返工/A1/patch.json [更多 patch.json …]
默认对改动稿出包；可重复指定 --阶段 阶段ID，为指定阶段所有需冷读的稿出包，包括未改动的稿。
输出：/tmp/返工试装/检出（已试装的克隆）、/tmp/返工试装/冷读包/<稿名>.冷读包.json、/tmp/返工试装/改动稿.json。
真实检出不动；克隆里的改动不提交。
"""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace

R12 = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'


def run(cwd, *args):
    out = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if out.returncode:
        raise SystemExit('失败：' + ' '.join(map(str, args)) + '\n' + out.stdout[-2000:] + out.stderr[-2000:])
    return out.stdout


def drafts_for_stages(gate, clone, folder, stages):
    found = set()
    selected = []
    for path in sorted((clone / folder).glob('*.md')):
        _, _, header, _ = gate['read_draft'](path.absolute())
        stage = header.get('阶段')
        if stage in stages:
            found.add(stage)
            if header.get('类型') in gate['cold'].COLD_TYPES:
                selected.append(path.relative_to(clone).as_posix())
    if missing := stages - found:
        raise SystemExit('备课稿中没有指定阶段：' + '、'.join(sorted(missing)))
    return selected


def make_packets(gate, clone, draft_names, destination):
    made = []
    for name in draft_names:
        draft = clone / name
        _, _, header, _ = gate['read_draft'](draft)
        if header.get('类型') not in gate['cold'].COLD_TYPES:
            continue
        output = StringIO()
        with redirect_stdout(output):
            gate['cmd_cold_packet'](SimpleNamespace(draft=draft))
        stem = draft.stem
        (destination / (stem + '.冷读包.json')).write_text(output.getvalue(), encoding='utf-8')
        made.append(stem)
    return made


def restore_receipts(archive, clone):
    destination = clone / '交接/Claude施工/返工/历史冷读原件'
    files = sorted(archive.rglob('*.冷读-*.json'))
    if not files:
        raise SystemExit('提供的历史目录里没有冷读回执：' + str(archive))
    destination.mkdir(exist_ok=True)
    for file in files:
        target = destination / file.name
        if target.exists():
            if target.read_bytes() != file.read_bytes():
                raise SystemExit('历史回执同名异文：' + file.name)
        else:
            shutil.copyfile(file, target)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--天', type=int, required=True)
    p.add_argument('--出', required=True)
    p.add_argument('--阶段', action='append', help='可重复，按阶段为所有需冷读的稿出包')
    p.add_argument('--历史', type=Path, help='在首次出包前恢复此前各轮冷读原件')
    p.add_argument('patches', nargs='+')
    a = p.parse_args()
    root = Path.cwd()
    out = Path(a.出)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    clone = out / '检出'
    branch = run(root, 'git', 'rev-parse', '--abbrev-ref', 'HEAD').strip()
    run(out, 'git', 'clone', '-q', '--no-checkout', str(root), str(clone))
    run(clone, 'git', 'checkout', '-q', branch)
    staged = out / '补丁'
    staged.mkdir()
    for k, patch in enumerate(a.patches):
        copy = staged / ('%02d-' % k + Path(patch).parent.name + '.json')
        shutil.copyfile(root / patch, copy)   # apply 会在补丁旁写 pairs 文件，不能写进真实检出
        print(run(clone, sys.executable, '-I', '-B', R12, 'apply', str(copy)).strip()[-300:])
    run(clone, sys.executable, '-I', '-B', R12, 'rebind')
    print(run(clone, sys.executable, '-B', '发送闸门.py', '备课', str(a.天)).strip()[-200:])
    folder = '发送闸门/备课/第%02d天' % a.天
    changed = [line[3:].strip().strip('"') for line in run(clone, 'git', '-c', 'core.quotepath=false', 'status', '--porcelain',
                                                            '--', folder).splitlines()]
    drafts = sorted(c for c in changed if c.endswith('.md'))
    if a.历史:
        restore_receipts(a.历史, clone)
    gate = runpy.run_path(str(clone / '发送闸门.py'))
    packet_drafts = drafts_for_stages(gate, clone, folder, set(a.阶段)) if a.阶段 else drafts
    (out / '冷读包').mkdir()
    made = make_packets(gate, clone, packet_drafts, out / '冷读包')
    (out / '改动稿.json').write_text(json.dumps(dict(改动稿=drafts, 冷读包=made), ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(dict(改动稿=drafts, 冷读包=made), ensure_ascii=False))


if __name__ == '__main__':
    main()
