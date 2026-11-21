"""还原隔离候选并核对每个变更；只创建新目录，绝不修改基准检出。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
files = json.loads((here / '隔离候选指纹.json').read_bytes())
base = files['前置提交']
candidate = files['隔离候选提交']
ledger = '方案/课堂执行/正式课堂运行证据R5.json'
expected_ledger = '045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529'
digest = lambda raw: hashlib.sha256(raw).hexdigest()

def git(directory, *args):
    return subprocess.check_output(['git','-C',str(directory), *map(str,args)])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--基准库', required=True, type=Path)
    parser.add_argument('--新隔离目录', required=True, type=Path)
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
    subprocess.run([sys.executable,'-B','发送闸门.py','--help'],cwd=target,check=True,stdout=subprocess.DEVNULL)
    print(json.dumps({'隔离还原通过':True,'工作目录':str(target),'前置提交':base,'候选提交':candidate,
                      '逐文件核回':len(files['文件']),'运行账SHA256':expected_ledger,'正式开课':0},ensure_ascii=False))

if __name__ == '__main__':
    main()
