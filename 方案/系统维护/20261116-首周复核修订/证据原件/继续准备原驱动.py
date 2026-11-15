"""续跑已审准备函数中未执行尾段；不重复已有真实基线/apply/rebind/verify。
原4881a3f5 prepare() AST从acceptance_rel赋值节点开始原样执行。
目录硬门首次失败保原件，readback上下文仅取修复后实际verify原字节。
"""
import ast
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path
sys.dont_write_bytecode = True
root = Path('/workspace/831')
batch = '方案/系统维护/20261116-首周复核修订'
source = root / batch / '准备验收输入.py'
assert hashlib.sha256(source.read_bytes()).hexdigest() == '4881a3f525c1628811393a26db9f7548c2e6e1a3d967cae6cc88383fde73a453'
spec = importlib.util.spec_from_file_location('audited_preparation', source)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
output = Path('/tmp/831-review-prep-final')
origin, prep = output / 'origin', output / 'prep'
extras = json.loads((root / batch / '输入补充.json').read_bytes())
extra_candidates = [dict(row, role=role) for role in ('apply', 'propagate') for row in extras.get(role, [])]
capture_doc = json.loads((root / m.CAPTURE).read_bytes())
base = capture_doc['baseCommit']
review_rel = batch + '/审查/静态候选精确封装.json'
readback, baseline = output / 'readback-r11fixed.json', output / 'baseline.json'
rb = json.loads(readback.read_bytes())
assert all(v.get('passed') is True for v in rb['checks'].values())
assert rb['checks']['全部材料准入回放']['differences'] == {}
for side in (origin, prep):
    shutil.copytree(root / batch, side / batch, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    assert (side / batch / '准备验收输入.py').read_bytes() == source.read_bytes()
    assert (side / batch / '审查/准备脚本独审.json').read_bytes() == (root / batch / '审查/准备脚本独审.json').read_bytes()
fn = next(n for n in ast.parse(source.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'prepare')
start = next(i for i, n in enumerate(fn.body) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'acceptance_rel' for t in n.targets))
tail = ast.Module(body=fn.body[start:], type_ignores=[])
context = dict(m.__dict__)
context.update({k: v for k, v in globals().copy().items() if k in ('output', 'origin', 'prep', 'extras', 'extra_candidates', 'capture_doc', 'base', 'review_rel', 'readback', 'baseline', 'rb')})
exec(compile(tail, str(source), 'exec'), context)
