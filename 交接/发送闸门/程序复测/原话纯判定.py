"""在隔离候选只读复测 F20。用法：python3 -B 原话纯判定.py 隔离候选路径"""
import importlib.util
import json
from pathlib import Path
import sys


def main(root):
    spec = importlib.util.spec_from_file_location('gate831', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    rules = gate.rules()
    runtime_path = root / gate.RUNTIME
    before = gate.sha_file(runtime_path)
    drafts = gate.runtime()['frozenDrafts']
    t08 = next(row['actualDraft'] for key, row in drafts.items() if key.startswith('TOOL:T08'))
    verdict = '【核答】\n①〈1/9〉：对\n②〈9〉：对\n③〈没有定义，因为分母不能是0〉：对'
    a1 = next(row['actualDraft'] for key, row in drafts.items() if '2(x-1)+y≤10' in row.get('actualDraft', ''))
    a2 = next(row['actualDraft'] for key, row in drafts.items() if 'ts=10w×4(1-w)' in row.get('actualDraft', ''))
    cases = (
        ('T08逐字引文', verdict, t08, True),
        ('A1逐字引文', '【核答】\n①〈2(x-1)+y≤10〉：对', a1, True),
        ('A2逐字引文', '【核答】\n①〈ts=10w×4(1-w)〉：对', a2, True),
        ('引文外讲理由', verdict + '，因为', t08, False),
        ('改字冒充原话', verdict.replace('不能是0', '不能等于0'), t08, False),
        ('应为植入做法', verdict + '，应为先把', t08, False),
        ('空更正', verdict + '，应为。', t08, False),
        ('仅标点更正', verdict + '，应为，', t08, False),
        ('数字更正', verdict + '，应为八分之一。', t08, True),
        ('年份范围更正', verdict + '，应为2019-2020年', t08, True),
        ('引文内数学排版', '【核答】\n①〈\\(9\\)〉：错', '\\(9\\)', True),
        ('教师补入公式', verdict + '，应为\\(2=2\\)', t08, False),
        ('教师补入裸公式', verdict + '，应为2=2', t08, False),
        ('教师补入全角公式', verdict + '，应为２＝２', t08, False),
        ('教师补入中文运算', verdict + '，应为二乘三', t08, False),
        ('无冻结文字', verdict, '', False),
    )
    rows = []
    for name, body, original, expected in cases:
        hits = gate.check_pure_verdict(body, original, rules)
        rows.append({'用例': name, '预期放行': expected, '符合': (not hits) == expected})
    unchanged = before == gate.sha_file(runtime_path)
    print(json.dumps({'核心SHA256': gate.sha_file(root / '发送闸门.py'),
                      '运行账未改': unchanged, '用例': rows}, ensure_ascii=False, indent=2))
    return 0 if unchanged and all(row['符合'] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main(Path(sys.argv[1]).resolve()))
