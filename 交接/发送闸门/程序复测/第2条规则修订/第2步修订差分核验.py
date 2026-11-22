"""核对两个规则表只改指定现行键，且验收指令和真实账原字节一致。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('root', type=Path)
parser.add_argument('revision')
args = parser.parse_args()
revision = subprocess.check_output(['git', '-C', args.root, 'rev-parse', '--verify', args.revision + '^{commit}']).decode().strip()
tables = '方案/课堂执行/系统教师问题闭环/'
cases = (
    ('教师问题与预防表.json', 'T01', 'solution', 2360,
     '开场用主题/用途、顺序表、独立产出和准确接续，细项时间求和',
     '开场按附录E四块说明当日任务、顺序、学习理由和产出，计划时长按当日登记；真实断点和未完事项写入接手报告'),
    ('系统问题与预防表.json', 'S34', 'inspectionBasis', 10870,
     '学习总览及当前未开课状态', '学习总览、正式课堂运行账及当次日结只读回执'),
)


def original(path):
    return subprocess.check_output(['git', '-C', args.root, 'show', revision + ':' + path])


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_entries(entries):
    out = dict(entries)
    if len(out) != len(entries):
        raise ValueError('JSON 含重复键')
    return out


def escape(name):
    return str(name).replace('~', '~0').replace('/', '~1')


def historical_fields(node, pointer=''):
    if isinstance(node, list):
        for index, child in enumerate(node):
            yield from historical_fields(child, pointer + '/' + str(index))
    if isinstance(node, dict):
        for name, child in node.items():
            location = pointer + '/' + escape(name)
            if name.startswith(('historical', 'before')):
                yield location, name, child
            yield from historical_fields(child, location)


results = []
for name, identity, key, line, prior, revised in cases:
    path = tables + name
    before_raw, after_raw = original(path), (args.root / path).read_bytes()
    before = json.loads(before_raw, object_pairs_hook=unique_entries)
    after = json.loads(after_raw, object_pairs_hook=unique_entries)
    before_lines, after_lines = [raw.splitlines(keepends=True) for raw in (before_raw, after_raw)]
    assert len(before_lines) == len(after_lines)
    assert [n for n, (a, b) in enumerate(zip(before_lines, after_lines), 1) if a != b] == [line]
    assert before_lines[line - 1].replace(prior.encode(), revised.encode()) == after_lines[line - 1]

    matches = [n for n, item in enumerate(before['items']) if item.get('id') == identity]
    assert len(matches) == 1
    n = matches[0]
    assert before['items'][n][key] == prior and after['items'][n][key] == revised
    assert after['items'][n]['id'] == identity
    past, present = list(historical_fields(before)), list(historical_fields(after))
    assert past == present
    historical_counts = dict(Counter(name for _, name, _ in past))
    assert historical_counts.get('historicalR5IncrementAudit', 0)
    before['items'][n][key] = revised
    assert before == after
    results.append(dict(路径=path, 条目=identity, 现行字段='/' + f'items/{n}/{key}', 改动行=line,
                        全文件其余字节一致=True, 历史字段逐组一致=len(past), 历史字段分类计数=historical_counts,
                        基线SHA256=sha(before_raw), 修订SHA256=sha(after_raw)))

unchanged = {}
for path in ('方案/系统维护/20261121-发送闸门/给GPT的续做指令.md',
             '方案/课堂执行/正式课堂运行证据R5.json'):
    raw = (args.root / path).read_bytes()
    assert raw == original(path)
    unchanged[path] = sha(raw)
assert '选择题净题、带原题图的净题用第1天真实净题' in (
    args.root / '方案/系统维护/20261121-发送闸门/给GPT的续做指令.md').read_text(encoding='utf-8-sig').splitlines()[144]
print(json.dumps(dict(候选提交=revision, 两表=results, 原件保持=unchanged, 续做指令第145行保持=True),
                 ensure_ascii=False, indent=2))
