"""用原备课器在内存核对补丁，并用原发送闸门逐式、逐稿复测四宽。"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys
from unittest.mock import patch

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = '资料/教学备课/R5完整复验/非保护完整基线.json'
PENDING = '方案/系统维护/20261112-第12轮方法主干/待装入候选'
WIDTHS = (320, 375, 390, 430)
FIELD_PATTERN = re.compile(r'/plans/\d+/teachingRounds/\d+/actualTeachingText')
START = r'\begin{aligned}&'
BREAK = r'\\&'
END = r'\end{aligned}'
DELIMITER = re.compile(r'\\(?:left|right)\s*(?:\\[a-zA-Z]+|\\.|.)|\\[a-zA-Z]+|\\.|.', re.S)
SPACING = re.compile(r'\s*\\(?:qquad|quad)(?![a-zA-Z])\s*')

# 43071a4 原分稿指纹及从全月实测取出的原式指纹。
REFERENCE = {
    (2, '066-讲解.md'): (
        '/plans/41/teachingRounds/2/actualTeachingText',
        '05a06b6eae60a9a2e597cfbe8b473504435bb20d2aa38c0d69a1c2acf85b5aa5',
        'd1bae504bb02362f650c9d315ce731e0fa5cdad40df276669aedcf70836ca116',
    ),
    (2, '071-讲解.md'): (
        '/plans/41/teachingRounds/3/actualTeachingText',
        '69bd0290668b56f1e6606ece6e7eaa9357c915d24add91bb811a668859de0329',
        'f7d0c03a130dc7013dff13ea98d4a9ca1a09c61d87f0029acf553394dcc10ea1',
    ),
    (3, '032-讲解.md'): (
        '/plans/32/teachingRounds/3/actualTeachingText',
        'be9b8c7c71c430f7f99230cea44dd81dc4c78035781f4387f86e8571ade58b1b',
        'a84f5166d152f8e01b989c8d58953b301d98e7334f7e0e32efcc10fe95fb1f1d',
    ),
    (3, '061-讲解.md'): (
        '/plans/34/teachingRounds/0/actualTeachingText',
        'a3ddd18931d364385e195eaafb3d91f3f4c39ac90fdce41ce4dff77b697ab314',
        '0936572c8ce969d1b1c4b9cd1a5cd2dbdc8d43e7afb96c4a4c07b91b8b16f7b3',
    ),
    (4, '098-讲解.md'): (
        '/plans/37/teachingRounds/2/actualTeachingText',
        '080613c5ed144e657e3f16ecd5b00412e645fa93818b92654f5abd1b18abfb53',
        '9c00ddde3f0d3cd6e3e7a72f7fdd163c08597d6429dd203f8ef5db557cc0c258',
    ),
    (5, '031-讲解.md'): (
        '/plans/48/teachingRounds/0/actualTeachingText',
        '371203a9b684ea24e9486a9f21ce358af58ea6e178ce8969b939fe0a4d740ec4',
        '87821de7941dcd32b14bce81153f172baa1a0ceca257976758bac40452edb5b8',
    ),
    (5, '039-讲解.md'): (
        '/plans/48/teachingRounds/1/actualTeachingText',
        'a1165279a7daf915ef36746c1fea1347cf268d754144df7cf9104d0f4658c1c6',
        '6e9422b4ee3aed3e7bab6b549d0bbe065344b3aa2cae1eb68ddacfa4d49baf65',
    ),
    (5, '044-讲解.md'): (
        '/plans/48/teachingRounds/2/actualTeachingText',
        '5a2913de40e0cf9b25637988d378b578f23d5739bb88824c3c9a8e83507048e8',
        '6ae88e110b1448b3a48753e29136686466b9896856519fb0d5887721d436e489',
    ),
    (5, '048-讲解.md'): (
        '/plans/48/teachingRounds/3/actualTeachingText',
        '4bfb907c245d1137f251f88b7364b402844f28b1e3fa8a15671af105d8cadb39',
        'ff219187af79305251638bd95c1f00f0fab02c6488d99d95d20d34877ece32d5',
    ),
    (5, '049-讲解.md'): (
        '/plans/48/teachingRounds/3/actualTeachingText',
        'f2d079bca9b26c459f7868e9821e1f950daab3586bf71f7a11858fe0378aba10',
        '8e050764fbe33128b375f31d27e7af1706cede8700685f4370f0d34a531bda83',
    ),
    (5, '068-讲解.md'): (
        '/plans/39/teachingRounds/1/actualTeachingText',
        '4bab0cfbe5ed45f00a29c2dca0706a1dc334d595b132b6531a283eaf209a313c',
        '1ab6933b91562c7a8bbffddc459ce417473c11c1c1069b5d3092771fa03aee12',
    ),
    (6, '044-讲解.md'): (
        '/plans/35/teachingRounds/0/actualTeachingText',
        '4b7bd70d1172131fc82b7451e92debc56e7879db3caee3c4664aa664e495ce78',
        'bf38c5b6785877279e4e8da155611d39893e783effa958a00c10b87740355690',
    ),
    (6, '068-讲解.md'): (
        '/plans/40/teachingRounds/1/actualTeachingText',
        '1bddc087e028a0eb712bff982c3d4216631ab531845b11ea05e081e98a73b36f',
        '1d465477719e55380d0d0da66521f02cfc47840bc8927d4224c12cc4459c8954',
    ),
    (7, '008-讲解.md'): (
        '/plans/49/teachingRounds/0/actualTeachingText',
        'bf4ba70e328025f6c4b81dfd27ce4e3d901deff8d0cb9bf7c3e373cc97031b2d',
        'b332628e078202c123c792478c5b1bd1f6bb3889aa14bb091465c038963a9034',
    ),
    (7, '012-讲解.md'): (
        '/plans/49/teachingRounds/1/actualTeachingText',
        'dcad16575c182c79a09bdce9cd9bbd82e6fd3ff49a15eae3521f0799eeb38208',
        'ed9f7bcb5c893b85bd9c3bd1e8e05af9a521405b902e80035ff724f915016e80',
    ),
    (7, '016-讲解.md'): (
        '/plans/49/teachingRounds/2/actualTeachingText',
        '2a7773cf0fc681109d8eecb9d04cd5098243626a99c4b3d08f724f0def93732a',
        '5ad6948fcf34faea6d91badf203a68ab03021c1b49ef3894f4e7e4aea58e5a28',
    ),
    (7, '036-讲解.md'): (
        '/plans/53/teachingRounds/2/actualTeachingText',
        '88be8212cf2a1a575e97c7076fd88ac56eeb035c50763695db947e51391da954',
        'ccb31a0dee7b7b58442d93c604a42ff5406d838c2adab26a44a971eac611df3c',
    ),
    (10, '069-讲解.md'): (
        '/plans/17/teachingRounds/1/actualTeachingText',
        '6039b083386c8101e0b8acdc8b9956c8031d0b4db699324ae37f09e07ac33529',
        'aee27176daef298810ea429fec49c3fc3059e2530ecfb22b45715a8eccc5ea18',
    ),
    (15, '080-讲解.md'): (
        '/plans/47/teachingRounds/3/actualTeachingText',
        'e2cc2b93aaa0075d792d256d3c7e6a7d368e19d57568568f7c9c418abdedd651',
        '2266b617352395fbd6420ff04f44996fe6d9c993912bd2fddbcb1e54ff0d7a77',
    ),
    (18, '058-讲解.md'): (
        '/plans/6/teachingRounds/0/actualTeachingText',
        '18758430ce8356ccf01fffb06900c0837e40f0e72dffaeead1dc7ee1a03744fd',
        '0f070389144ca2fa4f39ef8be56cf79b3b9e275699e10a62a1045375f9f1c64a',
    ),
    (18, '059-讲解.md'): (
        '/plans/6/teachingRounds/0/actualTeachingText',
        '982a334d250d11ba0f1a2340991d763fe82fa3b5b45ab000f1ce3096e294474b',
        '261106aef43dc66a63191e025f459d7efcb426605e7ad96e9e03dc83d5d5aeef',
    ),
    (18, '068-讲解.md'): (
        '/plans/6/teachingRounds/2/actualTeachingText',
        '190b89d73365cdabf70f7ea8df689070a3554d6d1dac06922b87679a9b3ed446',
        'c412a52db523e7b98ff53ca9709b1629598e145f5d1245fcf67d2f20a411c5d7',
    ),
    (18, '110-讲解.md'): (
        '/plans/24/teachingRounds/2/actualTeachingText',
        '1be13da37fad7ea32d1be1a116a2df90999724825014850a648d23631233bdbe',
        '0c00c46f35613e525b696a68405f31cd873e548b93713278b46f302671b178d2',
    ),
}

# 逐字段保留对照时的原文指纹。
SOURCE_HASHES = {
    '/plans/17/teachingRounds/1/actualTeachingText':
        '6039b083386c8101e0b8acdc8b9956c8031d0b4db699324ae37f09e07ac33529',
    '/plans/24/teachingRounds/2/actualTeachingText':
        '1be13da37fad7ea32d1be1a116a2df90999724825014850a648d23631233bdbe',
    '/plans/32/teachingRounds/3/actualTeachingText':
        '27234f3c1a4249758c97a8b06d143b0168c00773fba23668957b28c4d4a53b46',
    '/plans/34/teachingRounds/0/actualTeachingText':
        '70ae1695796fea73657136e43488633ec31bfad52e18af4c6ee39c0877998ad9',
    '/plans/35/teachingRounds/0/actualTeachingText':
        '739e05105f51e2ede6daa9479a2b6f7a9cab540b149217cfbc3a59c6b2799793',
    '/plans/37/teachingRounds/2/actualTeachingText':
        'bc208c65188075761bbb36c929fdca031576047bb27f762b9cb94bebb05379ac',
    '/plans/39/teachingRounds/1/actualTeachingText':
        '9bf4b52a3b2fb01475b8dfc5281049a36b42417e0fb4dd38aa3d56633707d648',
    '/plans/40/teachingRounds/1/actualTeachingText':
        'cd4a921786f7857af6504e9660046df11cf7f684e8848151fd280c079e1e26bf',
    '/plans/41/teachingRounds/2/actualTeachingText':
        '96bd595a41871ee6907a549b82a58f9af5c5f3eed59d56af8567c6900a3f0ac8',
    '/plans/41/teachingRounds/3/actualTeachingText':
        '44e9476018e4d86a3fb8f360e1c83243bcf677cb685efa78c69ffe4c94673c89',
    '/plans/47/teachingRounds/3/actualTeachingText':
        'e2cc2b93aaa0075d792d256d3c7e6a7d368e19d57568568f7c9c418abdedd651',
    '/plans/48/teachingRounds/0/actualTeachingText':
        'd1564d726b492aa43f79665ec9865bffe49748ff7eefbda01ca783965b9d6ed8',
    '/plans/48/teachingRounds/1/actualTeachingText':
        '00bdd11c216a8ae2bd605cab2b18525e30e91f062fa845f7418fc7ae393949a7',
    '/plans/48/teachingRounds/2/actualTeachingText':
        '287338c997c607cda87ced3897cad136c107003bc56946591297cbae7d5cbd63',
    '/plans/48/teachingRounds/3/actualTeachingText':
        '454457ee3a4b0b91ea5987449e449e6a52d0e99df415acd91b69b892bfa02ed3',
    '/plans/49/teachingRounds/0/actualTeachingText':
        'b2a40cd4bf3f610434e0312e373cf16425bb9ebe95d248b34f58d7a83a10269c',
    '/plans/49/teachingRounds/1/actualTeachingText':
        '31fce2946cc3866b769dbf877a458735a62a3b512e69443ccb989dc521b3d5a0',
    '/plans/49/teachingRounds/2/actualTeachingText':
        '55359d3d1b11468ca43350367022e9e4009f4b31eef4e011a80c03a6f6b300b1',
    '/plans/53/teachingRounds/2/actualTeachingText':
        '484b6d326365708479969fae0ff661491e5a4345cc997c6f18d070605dbda9b7',
    '/plans/6/teachingRounds/0/actualTeachingText':
        'cf78b7623f6af2a271fbd5b3fcced7ee3b7c5b7f1b3e5659ea5e5a58f9e8dfe2',
    '/plans/6/teachingRounds/2/actualTeachingText':
        '9fa489282dec47f7c47e89255b0d8f4e983649d9e1a1a884bc611c620ef327b5',
}


def read_json(path):
    return json.loads(path.read_bytes().decode('utf-8-sig'))


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def allowed_breaks(formula):
    """单个括号、方括号、花括号或伸缩定界符的内部不设断点。"""
    assert not any(mark in formula for mark in (r'\begin', r'\end', r'\{', r'\}', r'\\', '&', '%', '#', '$'))
    closers = {'(': ')', '[': ']', '{': '}'}
    stack, equals = [], []
    allowed = set()
    for match in DELIMITER.finditer(formula):
        token = match[0]
        if token.startswith(r'\left'):
            stack.append(r'\right')
        elif token.startswith(r'\right'):
            assert stack and stack.pop() == r'\right'
        elif token in closers:
            stack.append(closers[token])
        elif token in closers.values():
            assert stack and stack.pop() == token
        elif not stack and token == '=':
            equals.append(match.start())
        elif not stack and token in (',', '，'):
            space = SPACING.match(formula, match.end())
            if space:
                allowed.update((match.end(), space.end()))
                if len(equals) >= 2:
                    allowed.update(equals)
                equals.clear()
    assert not stack
    if len(equals) >= 2:
        allowed.update(equals)
    return allowed


def field_changes(gate, old, new):
    """逐块比较，撤去布局后须精确恢复旧公式和原分隔符。"""
    segments = gate['segments']
    older, newer = segments(old), segments(new)
    assert len(older) == len(newer)
    changes = {}
    equation_index = -1
    for (kind, a, b, original), (other_kind, c, d, candidate) in zip(older, newer, strict=True):
        assert kind == other_kind
        before, after = old[a:b], new[c:d]
        if kind in {'display', 'inline'}:
            equation_index += 1
        if before == after:
            continue
        assert kind == 'display'
        assert candidate.startswith(START) and candidate.endswith(END)
        rows = candidate[len(START):-len(END)].split(BREAK)
        assert len(rows) > 1 and all(row.strip() for row in rows)
        assert ''.join(rows) == original
        assert after == before.replace(original, candidate, 1)
        eligible = allowed_breaks(original)
        offset = 0
        for row in rows[:-1]:
            offset += len(row)
            assert offset in eligible
        changes[equation_index] = (original, candidate)
    return changes


def excluded_pointers():
    paths = [*(ROOT / PENDING).rglob('patch.json'),
             *((HERE.parent / 'D11公式排版').glob('patch.json'))]
    out = {'/plans/1/teachingRounds/0/actualTeachingText'}
    for path in paths:
        out.update(op['pointer'] for op in read_json(path)['ops'] if op.get('file') == SOURCE)
    return out


def verify_fields(gate):
    original = read_json(ROOT / SOURCE)
    updated = deepcopy(original)
    operations = read_json(HERE / 'patch.json')['ops']
    assert len(operations) == len(SOURCE_HASHES)
    assert {op['pointer'] for op in operations} == set(SOURCE_HASHES)
    excluded = excluded_pointers()
    recorded = Counter()
    for op in operations:
        pointer, body = op['pointer'], op['value']
        assert op == dict(op='rewrite', file=SOURCE, pointer=pointer, value=body)
        assert FIELD_PATTERN.fullmatch(pointer) and pointer not in excluded
        old = gate['at_pointer'](original, pointer)
        assert sha(old) == SOURCE_HASHES[pointer]
        changes = field_changes(gate, old, body)
        assert changes
        recorded.update((pointer, sha(json.dumps([before.strip(), True], ensure_ascii=False)))
                        for before, _ in changes.values())
        parent, key = pointer.rsplit('/', 1)
        gate['at_pointer'](updated, parent)[key] = body
    expected = Counter((pointer, formula) for pointer, _, formula in REFERENCE.values())
    assert recorded == expected
    return original, updated


def verify_plan(gate, old_doc, new_doc):
    get_plan = gate['prepared_plan']
    days = sorted({day for day, _ in REFERENCE})
    original = {day: get_plan(day) for day in days}

    def updated_fields(material, cache):
        cache[SOURCE] = new_doc
        return gate['material_fields'](material, cache)

    with patch.dict(get_plan.__globals__, material_fields=updated_fields):
        updated = {day: get_plan(day) for day in days}

    matched = {}
    adjusted_offsets = 0
    for day in days:
        old, new = original[day], updated[day]
        assert list(old) == list(new)
        for name, old_item in old.items():
            new_item = new[name]
            reference = REFERENCE.get((day, name))
            relevant = [f for f in old_item['fields'] if f['file'] == SOURCE and f['pointer'] in SOURCE_HASHES]
            if not relevant:
                assert reference is None and old_item == new_item
                continue
            field, = relevant
            old_fields, new_fields = old_item['fields'], new_item['fields']
            assert old_fields[0] == field and field['channel'] == 'primary'
            assert old_fields[1:] == new_fields[1:]
            assert old_item['kind'] in ('讲解', '小结')
            pointer = field['pointer']
            source_old = gate['at_pointer'](old_doc, pointer)
            source_new = gate['at_pointer'](new_doc, pointer)
            assert field['valueSHA256'] == sha(source_old)
            actual = new_fields[0]
            old_lecture = source_old[field['start']:field['end']]
            new_lecture = source_new[actual['start']:actual['end']]
            assert actual == dict(field, valueSHA256=sha(source_new),
                                  start=actual['start'], end=actual['end'])
            if old_fields[1:]:
                assert '接手题绑定' in old_item and reference is None
                assert old_lecture == new_lecture and old_item['body'] == new_item['body']
            else:
                assert old_lecture == old_item['body'] and new_lecture == new_item['body']
            expected_item = dict(old_item, fields=new_fields, body=new_item['body'],
                                 body_sha256=sha(new_item['body']))
            assert new_item == expected_item
            if reference is None:
                assert old_item['body'] == new_item['body']
                adjusted_offsets += 1
                continue
            assert old_item['kind'] == '讲解' and 2 <= day <= 30
            assert (pointer, old_item['body_sha256']) == reference[:2]
            changes = field_changes(gate, old_item['body'], new_item['body'])
            _, (before, _) = next(iter(changes.items()))
            assert len(changes) == 1, (day, name)
            assert sha(json.dumps([before.strip(), True], ensure_ascii=False)) == reference[2]
            matched[day, name] = (old_item['body'], new_item['body'], changes)
    assert set(matched) == set(REFERENCE)
    print(f'核对 {len(SOURCE_HASHES)} 个源字段、{len(matched)} 份实际讲稿和 {adjusted_offsets} 份正文原样的同字段分稿')
    return matched


def verify_layout(gate, matched):
    changes = [pair for _, _, eqs in matched.values() for pair in eqs.values()]
    equations = [(latex, True) for pair in changes for latex in pair]
    widths = gate['measure_widths'](equations)
    assert tuple(widths) == WIDTHS
    overs = Counter()
    for width, rows in widths.items():
        assert len(rows) == len(equations)
        for old, new in zip(rows[::2], rows[1::2], strict=True):
            assert old[1] == new[1] == width - 32 and not old[2] and not new[2]
            assert 0 < new[0] <= min(old[0], new[1])
            overs[width] += int(old[0] > old[1])
    for i in range(len(changes)):
        assert any(widths[w][2*i][0] > widths[w][2*i][1] for w in WIDTHS)

    visible_path = ROOT / '发送闸门/本地宿主/可见排版.py'
    with patch.object(sys, 'path', [str(visible_path.parent), *sys.path]):
        visible = runpy.run_path(str(visible_path))
    bodies = [body for old, new, _ in matched.values() for body in (old, new)]
    articles, source = gate['layout_articles'](bodies)
    document = gate['layout'].layout_page(articles, source, gate['katex_dir']())
    expected = []
    for article in articles[1::2]:
        projection = visible['Projection'](source)
        projection.feed(article)
        projection.close()
        expected.append(projection.tokens)

    formula_details = '''articles => articles.map(article => [...article.querySelectorAll('[data-eq]')].map(eq => {
        const math = eq.querySelector('math semantics > :first-child');
        const content = eq.querySelector('.katex-html');
        if (!math || !content) return null;
        const boxes = [...content.children].filter(child => child.classList.contains('base'))
            .map(child => child.getBoundingClientRect());
        const width = Math.max(...boxes.map(box => box.right)) - Math.min(...boxes.map(box => box.left));
        return [math.textContent, width];
    }))'''
    summary = {}
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=gate['chrome_path'](), args=['--no-sandbox'])
        try:
            for width in WIDTHS:
                page = browser.new_page(viewport={'width': width, 'height': 880}, offline=True)
                page.set_content(document)
                assert page.evaluate('katex.version') == '0.16.47'
                boxes = page.evaluate('window.layoutReady')
                assert len(boxes) == len(bodies)
                all_drafts = page.locator('article')
                rendered = all_drafts.evaluate_all(formula_details)
                recovered, still_wide = 0, []
                for i, ((day, name), (_, _, changed)) in enumerate(matched.items()):
                    old_box, new_box = boxes[2*i:2*i+2]
                    assert old_box[0] == new_box[0] == width - 32
                    assert new_box[1] <= old_box[1] and new_box[2] <= old_box[2]
                    assert old_box[3:] == new_box[3:] == [0, 0]
                    old_values, new_values = rendered[2*i:2*i+2]
                    assert len(new_values) == len(old_values)
                    for j, (old_value, new_value) in enumerate(zip(old_values, new_values, strict=True)):
                        assert old_value[0] == new_value[0], (day, name, j, old_value, new_value)
                        if j in changed:
                            assert 0 < new_value[1] < old_value[1], (day, name, width, old_value, new_value)
                            assert new_value[1] <= new_box[0]
                    assert all_drafts.nth(2*i+1).evaluate(visible['VISIBLE']) == expected[i]
                    old_failed = old_box[1] > old_box[0] or any(old_box[2:])
                    new_failed = new_box[1] > new_box[0] or any(new_box[2:])
                    recovered += int(old_failed and not new_failed)
                    if new_failed:
                        still_wide.append([day, name, old_box, new_box])
                summary[width] = dict(原目标超宽数=overs[width], 改后目标超宽数=0,
                                     整稿恢复数=recovered, 仍未通过整稿=still_wide)
                page.close()
        finally:
            browser.close()
    return summary


if __name__ == '__main__':
    base = (ROOT / SOURCE).read_bytes()
    gate = runpy.run_path(str(ROOT / '发送闸门.py'))
    matched = verify_plan(gate, *verify_fields(gate))
    print(json.dumps(verify_layout(gate, matched), ensure_ascii=False, indent=2))
    assert (ROOT / SOURCE).read_bytes() == base
