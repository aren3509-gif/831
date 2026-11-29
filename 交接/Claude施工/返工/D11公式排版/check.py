"""在内存复验第11天分段式补丁。运行 python3 -I -B check.py。"""
import hashlib
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

from playwright.sync_api import sync_playwright


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DAY = 11
NAME = '045-讲解.md'
STAGE = 'R5-W-M06-L01-TEACH-01#EXPLAIN'
SOURCE = '资料/教学备课/R5完整复验/非保护完整基线.json'
POINTER = '/plans/1/teachingRounds/0/actualTeachingText'
OLD_FORMULA = r'BR_A(b)=\begin{cases}\{100-b\},&0\le b<100,\\[0,100],&b=100.\end{cases}'
GROUPED_FORMULA = r'BR_A(b)=\begin{cases}\{100-b\},&0\le b<100,\\{[0,100]},&b=100.\end{cases}'
NEW_FORMULA = (r'\begin{aligned}&BR_A(b)=\\&\quad\begin{cases}'
               r'\{100-b\},&0\le b<100,\\{[0,100]},&b=100.\end{cases}\end{aligned}')


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def verify_source(gate):
    old_plan = gate['prepared_plan'](DAY)
    old_item = old_plan[NAME]
    assert old_item['stage'] == STAGE and old_item['kind'] == '讲解'
    assert old_item['body_sha256'] == 'a835e31a6f02306b262547c5a9bca02b5ea12401252cc32f8b2db376d12b1ea2'
    source_file = ROOT / SOURCE
    source_bytes = source_file.read_bytes()
    source_doc = json.loads(source_bytes.decode('utf-8-sig'))
    original = gate['at_pointer'](source_doc, POINTER)
    material = gate['material_by_id'](gate['registry'](), old_item['material_id'])
    material_fields = gate['material_fields']
    fields, errors = material_fields(material)
    assert not errors and len(fields) == 1
    assert fields[0] == dict(file=SOURCE, pointer=POINTER, channel='primary',
                             text=original, valueSHA256=sha(original))
    assert old_item['fields'][0] == {key: value for key, value in fields[0].items() if key != 'text'} | {
        'start': 0, 'end': len(original)}

    op, = json.loads((HERE / 'patch.json').read_text(encoding='utf-8'))['ops']
    updated = op['value']
    assert op == dict(op='rewrite', file=SOURCE, pointer=POINTER, value=updated)
    assert original.count(OLD_FORMULA) == 1 and updated == original.replace(OLD_FORMULA, NEW_FORMULA)
    assert NEW_FORMULA.removeprefix(r'\begin{aligned}&').removesuffix(r'\end{aligned}').replace(
        r'\\&\quad', '') == GROUPED_FORMULA
    assert GROUPED_FORMULA.replace(r'\\{[0,100]}', r'\\[0,100]') == OLD_FORMULA

    parent, key = POINTER.rsplit('/', 1)
    gate['at_pointer'](source_doc, parent)[key] = updated

    def read_updated_fields(material, cache):
        cache[SOURCE] = source_doc
        return material_fields(material, cache)

    with patch.dict(gate['prepared_plan'].__globals__, material_fields=read_updated_fields):
        new_plan = gate['prepared_plan'](DAY)
    assert list(new_plan) == list(old_plan)
    assert [name for name in old_plan if old_plan[name] != new_plan[name]] == [NAME]
    new_item = new_plan[NAME]
    expected_item = dict(old_item, body=old_item['body'].replace(OLD_FORMULA, NEW_FORMULA))
    expected_item['body_sha256'] = sha(expected_item['body'])
    expected_item['fields'] = [dict(old_item['fields'][0], valueSHA256=sha(updated), end=len(updated)),
                               *old_item['fields'][1:]]
    assert new_item == expected_item and source_file.read_bytes() == source_bytes
    print('讲解字段 SHA256', sha(original), '→', sha(updated))
    print('候选正文 SHA256', old_item['body_sha256'], '→', new_item['body_sha256'])
    return old_item['body'], new_item['body']


def verify_layout(gate, old_body, new_body):
    old_math = [(tex.strip(), kind == 'display') for kind, tex in gate['maths'](old_body)]
    new_math = [(tex.strip(), kind == 'display') for kind, tex in gate['maths'](new_body)]
    assert len(old_math) == len(new_math) == 11
    target = old_math.index((OLD_FORMULA, True))
    assert new_math == old_math[:target] + [(NEW_FORMULA, True)] + old_math[target + 1:]
    dimensions = gate['measure_widths'](old_math + new_math + [(GROUPED_FORMULA, True)])
    assert tuple(dimensions) == (320, 375, 390, 430)
    measured, available, error = dimensions[320][-1]
    assert measured > available == 288 and not error
    print(f'仅分组的单行式在320px视口的滚动宽度 {measured}/{available}px')

    visible_script = ROOT / '发送闸门/本地宿主/可见排版.py'
    with patch.object(sys, 'path', [str(visible_script.parent), *sys.path]):
        visible = runpy.run_path(str(visible_script))
    articles, equations = gate['layout_articles']([new_body, old_body])
    expected = visible['Projection'](equations)
    expected.feed(articles[0])
    expected.close()
    assert sum(token[0] == 'formula' for token in expected.tokens) == 11
    assert not any(token[0] == 'image' for token in expected.tokens)
    document = gate['layout'].layout_page(articles, equations, gate['katex_dir']())

    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=gate['chrome_path'](), args=['--no-sandbox'])
        try:
            for width in dimensions:
                rows = dimensions[width][:-1]
                cap = width - 32
                assert len(rows) == 22
                assert rows[target][:2] == [-1, cap] and "Invalid size: '0,100'" in rows[target][2]
                healthy = rows[:target] + rows[target + 1:]
                assert all(0 < measured <= available == cap and not error
                           for measured, available, error in healthy)

                page = browser.new_page(viewport={'width': width, 'height': 880}, offline=True)
                page.set_content(document)
                assert page.evaluate('katex.version') == '0.16.47'
                new_box, old_box = page.evaluate('window.layoutReady')
                assert old_box == [cap, cap, 0, 1, 0]
                assert new_box == [cap, cap, 0, 0, 0]
                article = page.locator('article').first
                assert article.evaluate(visible['VISIBLE']) == expected.tokens

                formula = article.locator('[data-eq]').nth(target)
                branches = formula.locator('math mtable').last.locator(':scope > mtr').evaluate_all(
                    'rows => rows.map(row => [...row.children].map(cell => cell.textContent))')
                assert branches == [['{100−b},', '0≤b<100,'], ['[0,100],', 'b=100.']]
                natural_width = formula.locator('.katex-html > .base').bounding_box()['width']
                assert 0 < natural_width <= cap
                print(f'{width}px\t正文 {old_box} → {new_box}\t两行公式 {natural_width:.2f}px\t11式与正文可见')
                page.close()
        finally:
            browser.close()
    print('原式错误', dimensions[320][target][2])


if __name__ == '__main__':
    gate = runpy.run_path(str(ROOT / '发送闸门.py'))
    verify_layout(gate, *verify_source(gate))
