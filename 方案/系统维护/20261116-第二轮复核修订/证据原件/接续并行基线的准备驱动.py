"""使用已审prepare的验证前缀与apply尾段，接续并行取得的H1真实改前基线。
本任务独立origin/prep已有旧源3546基线，必须重核其ROOT/源码/状态上下文；
所有候选签单仍走已审原验证代码，原apply/rebind/admit/verify尾段完整执行。
"""
import argparse
import ast
import contextlib
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path
sys.dont_write_bytecode = True
root = Path('/workspace/831')
batch = '方案/系统维护/20261116-第二轮复核修订'
source = root/batch/'准备验收输入.py'
assert hashlib.sha256(source.read_bytes()).hexdigest() == '3ca9286bebabeed83fef5f810e7499444d64a17415827b7afa24eab647241b1a'
spec = importlib.util.spec_from_file_location('audited_round2_preparation', source)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
output = Path('/tmp/831-round2-prep-final')
assert output.is_dir() and not output.is_relative_to(root) and not root.is_relative_to(output)
origin, prep = output/'origin', output/'prep'
owned = json.loads((output/'prebase-context.json').read_bytes())
assert owned['readOnly'] and owned['sourceRootsUnchanged'] and owned['requiredRevalidationBeforeApply']
args = argparse.Namespace(out=str(output), review=batch+'/审查/版本指针精确封装.json', extra_input=batch+'/输入补充.json')
fn = next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='prepare')
prefix_start = next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='capture_doc' for t in n.targets))
prefix_end = next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='mkdir')
suffix_start = next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='run' and len(n.value.args)>2 and isinstance(n.value.args[2],ast.Constant) and n.value.args[2].value=='01-apply')
context = dict(m.__dict__)
context.update(dict(output=output, origin=origin, prep=prep, args=args))
exec(compile(ast.Module(body=fn.body[prefix_start:prefix_end],type_ignores=[]),str(source),'exec'),context)
base = context['base']
assert base == owned['baseCommit']
for rel,digest in owned['observedHashes'].items():
    assert m.sha(m.safe(root,rel).read_bytes()) == digest
    assert m.sha(m.safe(origin,rel).read_bytes()) == digest
for side in (origin,prep):
    assert m.git(side,'rev-parse','HEAD').decode().strip() == base
    assert Path(m.git(side,'remote','get-url','origin').decode().strip()).resolve() == root
    gitdir = Path(m.git(side,'rev-parse','--absolute-git-dir').decode().strip()).resolve()
    assert gitdir.is_relative_to(side) and not (gitdir/'831-teaching-session').exists()
for side in (root,origin):
    original = m.loadmod(side,m.R12,'readonly_revalidate_'+side.name)
    with contextlib.chdir(side):
        assert original.load_gate_module().inspect_current()['allowed']
for side in (origin,prep):
    shutil.copytree(root/batch,side/batch,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
context['baseline'] = output/'baseline.json'
assert json.loads(context['baseline'].read_bytes())['runtimeSHA256'] == context['capture_doc']['runtimeSHA256']
exec(compile(ast.Module(body=fn.body[suffix_start:],type_ignores=[]),str(source),'exec'),context)
