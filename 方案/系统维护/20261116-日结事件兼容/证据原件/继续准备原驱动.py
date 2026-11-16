"""代码封装schema修正后，从已审prepare的extra apply循环原样续跑。
已有3546真实sealed63基线与版本指针apply不重复，正式根不写。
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
batch = '方案/系统维护/20261116-日结事件兼容'
source = root/batch/'准备验收输入.py'
assert hashlib.sha256(source.read_bytes()).hexdigest() == '8cc1b0c680bfb7eb6517ce60ec463868649de68530afa53db0602275feeee4fb'
spec = importlib.util.spec_from_file_location('audited_event_preparation', source)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
output = Path('/tmp/831-daycompat-prep-final')
origin, prep = output/'origin', output/'prep'
extras = json.loads((root/batch/'输入补充.json').read_bytes())
extra_candidates = [dict(row, role=role) for role in ('apply','propagate') for row in extras.get(role, [])]
capture_doc = json.loads((root/m.CAPTURE).read_bytes())
base = capture_doc['baseCommit']
review_rel = batch+'/审查/版本指针精确封装.json'
baseline = output/'baseline.json'
assert json.loads(baseline.read_bytes())['runtimeSHA256'] == '876d71e5072b60b4252147f12b6ba93e2c893987f482a934c3ef3d88c6855848'
for side in (origin, prep):
    shutil.copytree(root/batch, side/batch, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
fn = next(n for n in ast.parse(source.read_text()).body if isinstance(n, ast.FunctionDef) and n.name=='prepare')
start = next(i for i,n in enumerate(fn.body) if isinstance(n,ast.For) and isinstance(n.iter,ast.Call) and
             isinstance(n.iter.func,ast.Name) and n.iter.func.id=='enumerate')
tail = ast.Module(body=fn.body[start:], type_ignores=[])
context = dict(m.__dict__)
context.update({k:v for k,v in globals().copy().items() if k in ('output','origin','prep','extras','extra_candidates','capture_doc','base','review_rel','baseline')})
exec(compile(tail, str(source), 'exec'), context)
