"""还原隔离候选并核对每个变更；只创建新目录，绝不修改基准检出。"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
files = json.loads((here / '隔离候选指纹.json').read_bytes())
base = files['前置提交']
candidate = files['隔离候选提交']
ledger = '方案/课堂执行/正式课堂运行证据R5.json'
expected_ledger = '045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529'
digest = lambda raw: hashlib.sha256(raw).hexdigest()

def git(directory, *args):
    return subprocess.check_output(['git','-C',str(directory), *map(str,args)])

def worktree_hash(target, base_revision):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp)/'index'))
        cmd = ['git', '-C', str(target)]
        subprocess.run([*cmd, 'read-tree', base_revision], check=True, env=env)
        subprocess.run([*cmd, 'add', '-A'], check=True, env=env)
        return subprocess.check_output([*cmd, 'write-tree'], env=env).decode().strip()


def restore_current_program(target, rules_base=None, diff_worktree=False):
    package = here / '程序复测'
    fingerprint = json.loads((package/'程序候选指纹.json').read_bytes())
    patch = (package/'程序差分.patch').read_bytes()
    if digest(patch) != fingerprint['累计差分SHA256'] or fingerprint['差分基准'] != candidate:
        sys.exit('程序补丁与交接候选指纹不符')
    history = package / '程序修订历史.bundle'
    if digest(history.read_bytes()) != fingerprint['程序历史包SHA256']:
        sys.exit('程序历史包与本批指纹不符')
    reviewed = 'refs/heads/gate-program-reviewed'
    tip = 'refs/handoff/当前程序'
    git(target, 'fetch', '--no-tags', history, reviewed + ':' + tip)
    if (git(target, 'rev-parse', tip).decode().strip() != fingerprint['隔离程序提交']
            or git(target, 'rev-parse', tip + '^{tree}').decode().strip() != fingerprint['树']):
        sys.exit('程序历史提交或树与本批指纹不符')
    revision, expected_tree = fingerprint['隔离程序提交'], fingerprint['树']
    if rules_base is not None:
        git(target, 'merge-base', '--is-ancestor', candidate, rules_base)
        git(target, 'merge-base', '--is-ancestor', rules_base, tip)
        revision = rules_base
        expected_tree = git(target, 'rev-parse', revision + '^{tree}').decode().strip()
        patch = git(target, 'diff', '--binary', candidate, revision)
    git(target, 'branch', 'gate-program-reviewed', revision)
    apply = ['git', '-C', str(target), 'apply']
    subprocess.run([*apply, '--check', '-'], input=patch, check=True)
    subprocess.run([*apply, '-'], input=patch, check=True)
    tree = worktree_hash(target, candidate)
    if tree != expected_tree or digest((target/ledger).read_bytes()) != expected_ledger:
        sys.exit('程序恢复后完整 Git 树或正式运行账指纹不符')
    if rules_base is None and not diff_worktree:
        # 已逐字核证的工作树可以直接采用其真实提交；原规则确认还核对 HEAD 历史。
        git(target, 'read-tree', revision)
        git(target, 'update-ref', '--no-deref', 'HEAD', revision, base)
        if git(target, 'status', '--porcelain', '-z'):
            sys.exit('程序提交检出后与已核工作树不一致')
    return {'当前程序树': tree, '隔离程序提交': revision,
            '隔离检出HEAD': git(target,'rev-parse','HEAD').decode().strip()}


def restore_current_rules(target, program):
    rules_dir = here / '程序复测' / '第2条规则修订'
    manifest = json.loads((rules_dir / '最终规则树指纹.json').read_bytes())
    if manifest['程序基准'] != program['隔离程序提交']:
        sys.exit('规则增量的程序基准不符')
    patches = (
        '七份规则文字修订.patch', '中断日结触发修订.patch', 'A1历史补登口径.patch',
        '最终同文节确认增量.patch', '117节后25份确认.patch.gz',
        '课前接续正式学习状态-单处修订.patch', '单行修订后确认增量.patch.gz',
        '教师走查逐条生效范围.patch', '教师走查修订后确认增量.patch.gz',
    )
    for name in patches:
        path = rules_dir / name
        raw = gzip.decompress(path.read_bytes()) if path.suffix == '.gz' else path.read_bytes()
        subprocess.run(['git', '-C', str(target), 'apply', '-'], input=raw, check=True)
    tree = worktree_hash(target, manifest['程序基准'])
    if tree != manifest['规则候选Git树'] or digest((target / ledger).read_bytes()) != expected_ledger:
        sys.exit('规则恢复后 Git 树或正式运行账指纹不符')
    return {'隔离规则候选树': tree}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--基准库', required=True, type=Path)
    parser.add_argument('--新隔离目录', required=True, type=Path)
    parser.add_argument('--当前程序', action='store_true', help='应用同分支累计程序补丁，并核对完整 Git 树')
    parser.add_argument('--当前规则', action='store_true', help='按该规则批已签审的程序基准恢复第2条规则树')
    parser.add_argument('--差分工作树', action='store_true', help='保留前置 HEAD，供按老历史基准预演装入')
    args = parser.parse_args()
    source = args.基准库.resolve()
    target = args.新隔离目录.resolve()
    if target.exists() or target.is_symlink() or source == target or source in target.parents:
        sys.exit('新隔离目录必须不存在，且位于基准库之外。')
    bundle = here/'隔离程序与首日候选.bundle'
    assert digest(bundle.read_bytes()) == files['包SHA256'], '候选包SHA不符'
    git(source,'cat-file','-e',base+'^{commit}')
    assert digest(git(source,'show',base+':'+ledger)) == expected_ledger
    git(source,'bundle','verify',bundle)
    target.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(['git','clone','--no-local','--no-checkout',str(source),str(target)],check=True)
    git(target,'remote','remove','origin')
    git(target,'checkout','--detach',base)
    git(target,'fetch','--no-tags',bundle,'refs/heads/隔离验收候选:refs/handoff/候选')
    assert git(target,'rev-parse','refs/handoff/候选').decode().strip() == candidate
    assert git(target,'rev-parse',candidate+'^{tree}').decode().strip() == files['树']
    git(target,'restore','--source='+candidate,'--staged','--worktree','--','.')
    git(target,'reset','--mixed',base)
    changed=git(target,'diff','--name-only','--no-renames','-z',base)+git(target,'ls-files','--others','--exclude-standard','-z')
    assert {p.decode() for p in changed.split(b'\0') if p} == set(files['文件']), '变更清单不一致'
    for name, expected in files['文件'].items():
        path=target/name
        actual=digest(path.read_bytes()) if path.is_file() else '已删除'
        assert actual == expected, '变更字节不一致：'+name
    assert digest((target/ledger).read_bytes()) == expected_ledger
    assert not git(target,'remote').strip()
    assert not (target/'发送闸门/备课/第01天/封存清单.json').exists()
    assert [p.name for p in (target/'发送闸门/备课').iterdir() if p.is_dir()] == ['第01天']
    assert git(target,'rev-parse','HEAD').decode().strip() == base
    rules_base = None
    if args.当前规则:
        manifest = here / '程序复测' / '第2条规则修订' / '最终规则树指纹.json'
        rules_base = json.loads(manifest.read_bytes())['程序基准']
    program = restore_current_program(target, rules_base, args.差分工作树) if args.当前程序 or args.当前规则 else {}
    if args.当前规则:
        program.update(restore_current_rules(target, program))
    subprocess.run([sys.executable,'-B','发送闸门.py','--help'],cwd=target,check=True,stdout=subprocess.DEVNULL)
    print(json.dumps({'隔离还原通过':True,'工作目录':str(target),'前置提交':base,'候选提交':candidate,
                      '逐文件核回':len(files['文件']),'运行账SHA256':expected_ledger,'正式开课':0,**program},ensure_ascii=False))

if __name__ == '__main__':
    main()
