"""在已恢复的候选中复核短等式的程序定位，以及桌面 Codex 原答的范围。"""
import importlib.util
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
path = Path(sys.argv[1]).resolve() / '发送闸门.py'
spec = importlib.util.spec_from_file_location('gate_equation_check', path)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
sys.path.insert(0, str(here.parent / '审查语义复核'))
from semantic_review import checked_verdict

case = json.loads((here / '短等式审查输入.json').read_bytes())
reply = json.loads((here / '短等式Codex答卷.json').read_bytes())
units = case['units']
checks = checked_verdict(reply, [unit['id'] for unit in units])
rows = []
for unit, check in zip(units, checks, strict=True):
    point, = gate.checkpoints('$' + unit['checkpoint']['text'] + '$', {'术语表': []})
    basis = unit['answer']['依据']
    before = any(token in basis for token in point['tokens'])
    after = gate.checkpoint_basis_matches(point, basis)
    recognized = after and check['status'] == 'supported'
    assert recognized == (unit['id'] in {'E1', 'E4', 'E6'}), unit['id']
    rows.append(dict(id=unit['id'], 原式子前缀命中=before, 程序锚定=after, 独立答卷=check['status']))
assert [r['id'] for r in rows if not r['原式子前缀命中'] and r['独立答卷']=='supported'] == ['E4','E6']
for equation, explanation in [
    ('x_{1}=x_{2}', '两边消去相同常数，得到 x_1 与 x_2 相等。'),
    (r'\alpha=\beta', '由两边同除原正数得到 α 等于 β。'),
]:
    point, = gate.checkpoints('$' + equation + '$', {'术语表': []})
    assert gate.checkpoint_basis_matches(point, explanation)
    assert not gate.checkpoint_basis_matches(point, '已经逐项核对完全正确')
print(json.dumps(dict(范围='候选真实检查点及程序定位，核同一输入的桌面独立答卷，未签发课堂审单。',逐项=rows),ensure_ascii=False, indent=2))
