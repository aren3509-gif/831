#!/usr/bin/env python3
"""四宽实际排版后回归公式文字，对真实题源、原已装字段和核答引文独立取证。"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('candidate', 'installed', 'published'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--before', action='store_true')
    a = parser.parse_args()
    program = a.candidate.resolve() / '发送闸门.py'
    spec = importlib.util.spec_from_file_location('test_formula_language', program)
    gate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gate
    spec.loader.exec_module(gate)
    installed = a.installed.resolve()
    registry = json.loads((installed / gate.REGISTRY).read_bytes())
    rules = gate.rules()
    published = a.published.read_bytes()
    assert sha(published) == '9a7537bfd074e5d266cae1bf065b692a538be96d8bf03f67cffb600f701adb5f'
    rows = {row['valueSHA256']: row for row in json.loads(published)}
    real = [
        ('实装中文最低费用', 'aef253b127e61ec68d0adf5b34192fa6cd73c636ece2a36516065547d752be15'),
        ('实装期望效用数学实体', 'abd2c058ce517548c7be27aff8e815f68b8b64f1eec2a628000086123c84417d'),
        ('实装原题净出口数学实体', 'ba44df17c3356e7a2f91d4ba6a87e64f190bd01151dd7943ee93d66c7a3cd3d7'),
    ]
    cases = []
    for name, digest in real:
        row = rows[digest]
        raw = (installed / row['file']).read_bytes()
        value = json.loads(raw)
        for key in row['pointer'].split('/')[1:]:
            key = key.replace('~1', '/').replace('~0', '~')
            value = value[int(key)] if isinstance(value, list) else value[key]
        assert sha(raw) == row['sourceSHA256'] and value == row['text'] and sha(value.encode()) == digest
        assert not gate.images(value)
        cases.append((name, value, '答疑', (), '', False))
    index = (installed / gate.INDEX).read_bytes()
    source = next(m for m in json.loads(index)['members'] if m.get('scopeId') == 'index-2019-macro-3:scope-1')
    original = next(sentence for sentence in gate.sentences(source['givenConditions'][0]) if 'LM' in sentence)
    changed = original.replace('LM', 'Unrelated', 1)
    exact = {gate.canon(original)}
    assert not gate.in_original(changed, exact)
    quoted_math = r'$\text{ordinary English}$'
    cases += [
        ('原题正规英文术语', original, '净题', exact, '', False),
        ('换词冒充原题', changed, '净题', exact, '', True),
        ('公式实体和原选项', r'选项 A。比较 $\operatorname{MRS}(x)$ 和 $\alpha+\mathrm{NX}$。', '答疑', (), '', False),
        ('嵌在文字中的数学实体', r'比较 \(\text{净额为 $x+y$。}\)。', '答疑', (), '', False),
        ('颜色属性与单字母变量', r'对照 $\text{\textcolor{red}{中文}}x$。', '答疑', (), '', False),
        ('公式文字里的选项字母', r'比较 $\text{A}$。', '答疑', (), '', False),
        ('公式文字里的孤立英文字母', r'比较 $\text{I}$。', '答疑', (), '', not a.before),
        ('英文放入公式文字', r'比较 $\text{ordinary English}=2$。', '答疑', (), '', not a.before),
        ('跨样式拼写英文', r'比较 $\text{pro\textbf{fit}}$。', '答疑', (), '', not a.before),
        ('颜色样式下藏英文', r'比较 $\text{\textcolor{red}{ordinary English}}$。', '答疑', (), '', not a.before),
        ('分式内部的英文文字', r'比较 $\frac{\textrm{ordinary English}}{2}$。', '答疑', (), '', not a.before),
        ('全角英文字', r'比较 $\text{Ｐｒｏｆｉｔ}$。', '答疑', (), '', not a.before),
        ('核答中的实核原答引文', f'原稿写〈{quoted_math}〉，这一处需要回核。', '核答反馈', (), quoted_math, False),
        ('同句另加非原答公式文字', f'原稿写〈{quoted_math}〉，再比较 {quoted_math}。', '核答反馈',
         (), quoted_math, not a.before),
        ('实际反馈口径的 T08 原答 1/9', '原稿写〈1/9〉，这一处需要回核。', '核答反馈', (), '1/9', False),
    ]
    gate.premeasure(row[1] for row in cases)
    real_names = {name for name, _ in real}
    result = {}
    for name, text, typ, originals, answer_text, want in cases:
        hits, _, _ = gate.body_checks(text, typ, 1, rules, registry, answer_text=answer_text, originals=originals)
        codes = sorted({row['code'] for row in hits})
        f09 = [row['msg'] for row in hits if row['code'] == 'F09']
        checked = [message for message in f09 if message.startswith('公式文字')] if name in real_names else f09
        assert bool(checked) == want, (name, f09)
        if not a.before and name in ('英文放入公式文字', '跨样式拼写英文', '分式内部的英文文字'):
            assert 'F11' not in codes, (name, hits)
        result[name] = dict(f09=bool(checked), f09Diagnostics=f09, codes=codes, bodySHA256=sha(text.encode()))
    print(json.dumps(dict(before=a.before, programSHA256=sha(program.read_bytes()), originalIndexSHA256=sha(index),
                          publishedSHA256=sha(published), cases=result), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
