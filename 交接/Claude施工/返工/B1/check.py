"""用正式分条器核 B1 教学和 B3 原题移位，兼容原检出及试装克隆。"""
from fractions import Fraction
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = '资料/教学备课/R5完整复验/首课逐轮发送投影.json'
STAGE = 'R5-FIRST:B1#ROUND'
QUESTION_HASH = '9c18ae0b80e145f0165fd770f390245711d984d828cd62e551db56f67fc849f3'
V44_PROMPT_HASH = 'd6c3bf94af8618157c01fa2aba7fbf2be56fd25b983af0bcfe1915d0db64e16e'
V44_PROMPT_OP_HASH = '850890f4198fafe40f0778ad4caf1f7be5ba90764b6062f966c3e9afec979033'
OLD_SCOPE = '指出哪几个量以钱计'
NEW_SCOPE = '检查题目给出的量和你在作答中写出的各个量，指出哪些以钱计'
PROMPT_HASH = '91571378c3a6fe5944b1369080f3403bea9566a7ec6237447fe8224fff8b6342'
V44_B1_HASH = '14be9f8f0f7c376441f9b3da0ce88c6da4802c2dac583539ec19241abce6b301'
V44_B3_OP_HASH = '4c3e3c339c730c1e2ced2765edaa32de02394e10864e030e225df2968786aaae'
ANSWER_HASH = 'd6118467bdad1b484377b885d4c6a5bcd692194654be5136ac1fc201c5bf41ca'
BASE_BLOB = 'b7d952ad693e266b3d8af77c495585123dba4354'
B3_BASE_HASH = 'bb870ac53612da79bfdca706772927a60dba483210df6365981530a70bc30ee1'
B3_STAGE = 'R5-FIRST:B3#TEACH'
BASE_HASH = '3b72aa516af9775b3af6ae9aa1ddfd8c966e7fb6117a31a81b2102e2d0139ba3'
A3_HASH = 'f4c7649450f43d582d9e8606ad7d7dcaf738748becccc82b103bb69c7eccf208'
CLOSING_HASH = '6b5146e76e4d7c514f0dd598cd188a45312012ee45c422fe1d0746967f3a5505'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(text):
    return sha256(text.encode()).hexdigest()


def require(condition, name):
    if not condition:
        raise AssertionError(name)


def ordered(text, *needles):
    end = 0
    for needle in needles:
        pos = text.find(needle, end)
        require(pos >= 0, '读序缺失 ' + needle)
        end = pos + len(needle)


def question_block(text, next_heading):
    before, title, middle = text.partition('### 题目\n\n')
    question, boundary, after = middle.partition(next_heading)
    require(title and boundary, '完整题目节边界')
    return before + title, question, boundary + after


def check_question(base_b1, base_b3, new_b3):
    _, question, _ = question_block(base_b1, '\n\n先准备这三问')
    require(len(question.encode()) == 377 and digest(question) == QUESTION_HASH, '原题基线及题面所有字节')
    boundary = '\n\n### 思路\n\n'
    before, former, after = question_block(base_b3, boundary)
    current_before, current, current_after = question_block(new_b3, boundary)
    require(current_before.encode() == before.encode() and current_after.encode() == after.encode(),
            'B3 段首、题目标题、思路及其后全部字节')
    require(current.encode() == question.encode() and former != current, 'B3 整体替换旧转述题面')
    return question


def check_first_task(first):
    ordered(first, '这段帮你在三商品题里列支出和预算', '求最优那段再找',
            '沿用保罗题给每种商品配自己的单价的做法，先用苹果和牛奶示范，接手题再用到三种商品。',
            '### 题目　读懂苹果和牛奶的单价与购买量',
            r'苹果买 \(a\) 千克，对应每千克的单价 \(p_a\)',
            r'牛奶买 \(b\) 升，对应每升的单价 \(p_b\)',
            '看单价右下角的字母，就知道它配哪一个购买量', '都可以不买', '可以买半千克或半升')
    require(first.count('右下角') == 1 and not re.search(r'\\times|[？?]|^> ', first, re.M),
            '首条完成两种实际单价配对的读题教学')
    require(all(first.count(r'\(' + sign + r'\)') == 1 for sign in ('a', 'p_a', 'b', 'p_b'))
            and all(fr'\({sign}\)' not in first for sign in ('s_a', 's_b', 'r')),
            '首条只引入本条需看懂的购买量和单价')


def check_two_goods(example, transfer, prompt):
    ordered(example, '### 核一张账单', '苹果每千克4元，买1.5千克', '牛奶每升5元，买2升',
            r'收入 \(r=24\) 元', '付得起。', '### 第1步 列支出和预算',
            r'苹果和牛奶的支出分别记作 \(s_a\) 和 \(s_b\)', '任意一组购买量',
            '对应的单价乘购买量', r's_a=p_a a,\qquad s_b=p_b b',
            '购买量可以为零或正数，乘以正单价后，每笔支出都非负。',
            '消费者只能用这笔收入付款，两笔支出合计不能超过收入。',
            r's_a\ge0,\quad s_b\ge0', r's_a+s_b\le r')
    numeric = re.findall(r'(\d+)\\times(\d+(?:\.\d+)?)=(\d+)', example)
    require(len(numeric) == 2, '苹果和牛奶的数值支出')
    purchases = [tuple(map(Fraction, row)) for row in numeric]
    require(purchases == [(4, Fraction('1.5'), 6), (5, 2, 10)]
            and all(price > 0 and quantity >= 0 and price * quantity == spending
                    for price, quantity, spending in purchases), '两笔逐笔乘法与条件')
    total = re.search(r'(\d+)\+(\d+)=(\d+)\\le(\d+)', example)
    require(total is not None, '预算的合计数值示例')
    apple, milk, spending, income = map(int, total.groups())
    require([apple, milk] == [row[2] for row in purchases] and apple + milk == spending < income == 24,
            '逐笔、合计与收入的数值关系')

    demonstration = transfer.removesuffix(prompt).rstrip()
    ordered(demonstration, '### 第2步 还原购买量', '对应的正单价',
            r'a=\frac{s_a}{p_a}', r'b=\frac{s_b}{p_b}', '以钱计的量只带货币单位（如元）',
            '苹果的单价按元每千克计', '千克抵消后只剩元',
            r'\frac{\text{元}}{\text{千克}}\times\text{千克}=\text{元}',
            '这张账单里以钱计的是', r'收入 \(r\)', r'两笔支出 \(s_a,s_b\)',
            r'合计 \(s_a+s_b\)', '#### 接手题')
    require(demonstration.endswith('#### 接手题')
            and not any(scope in demonstration for scope in (OLD_SCOPE, NEW_SCOPE, '把题给的量和算出的量'))
            and demonstration.count('合计') == demonstration.count(r'\(s_a+s_b\)') == 1
            and transfer.count('请提交一份作答') == transfer.count(NEW_SCOPE) == 1,
            '示范按单位认金额，范围指令只由接手题给出')
    inverse = re.findall(r'\\frac\{(\d+)\}\{(\d+)\}=(\d+(?:\.\d+)?)', demonstration)
    require(len(inverse) == 2, '两个商品都写出逆算')
    for numeric_inverse, (price, quantity, spending) in zip(inverse, purchases):
        require(tuple(map(Fraction, numeric_inverse)) == (spending, price, quantity)
                and spending / price == quantity, '还原后能按原单价乘回支出')


def main():
    raw = (HERE / 'patch.json').read_bytes()
    operations = json.loads(raw)['ops']
    pointers = ('/rounds/3/teacherText', '/rounds/3/studentPrompt', '/rounds/5/teacherText')
    require([(op['op'], op['file'], op['pointer']) for op in operations] ==
            [('rewrite', SOURCE, p) for p in pointers], '补丁三处白名单')
    body, prompt, b3_body = (op['value'] for op in operations)

    # 用开工 Git blob 同时复测原检出和试装克隆。
    blob = subprocess.check_output(['git', 'cat-file', 'blob', BASE_BLOB], cwd=ROOT)
    base_rounds = json.loads(blob)['rounds']
    actual_rounds = read(ROOT / SOURCE)['rounds']
    original, b3_original = actual_rounds[3], actual_rounds[5]
    base, b3_base = (base_rounds[index]['teacherText'] for index in (3, 5))
    require(digest(base) == BASE_HASH and digest(original['teacherText']) in (BASE_HASH, V44_B1_HASH, digest(body)),
            'B1 教学正文底稿')
    require(digest(b3_base) == B3_BASE_HASH and b3_original['teacherText'] in (b3_base, b3_body),
            'B3 教学正文底稿')
    require({k: v for k, v in b3_original.items() if k != 'teacherText'} ==
            {k: v for k, v in base_rounds[5].items() if k != 'teacherText'}, 'B3 其余字段保真')
    question = check_question(base, b3_base, b3_body)
    require(len(body) * 2 <= 3 * len(base), '篇幅')
    base_prompt_hash = '570b03fcb33b7cbd8127be0beb83455f12d8f6530f8a59bb247d002c3338bf29'
    require(digest(base_rounds[3]['studentPrompt']) == base_prompt_hash
            and digest(original['studentPrompt']) in (base_prompt_hash, V44_PROMPT_HASH, PROMPT_HASH),
            '接手题来源')
    require(prompt.count(NEW_SCOPE) == 1 and prompt.endswith(NEW_SCOPE + '。')
            and digest(prompt.replace(NEW_SCOPE, OLD_SCOPE, 1)) == V44_PROMPT_HASH
            and digest(prompt) == PROMPT_HASH, '接手题只改授权尾句的一个片段，其余与第44版逐字相同')
    raw_prompt_op = b'  {' + raw.split(b'\n  {')[2].removesuffix(b',')
    require(raw_prompt_op.count(NEW_SCOPE.encode()) == 1
            and sha256(raw_prompt_op.replace(NEW_SCOPE.encode(), OLD_SCOPE.encode(), 1)).hexdigest()
            == V44_PROMPT_OP_HASH, '第二操作只改授权片段的字节')
    raw_b3_op = b'  {' + raw.split(b'\n  {')[3]
    require(sha256(raw_b3_op).hexdigest() == V44_B3_OP_HASH, '第三操作与第44版逐字相同')
    answer = original['teacherAnswer']
    require(answer == base_rounds[3]['teacherAnswer'] and digest(answer) == ANSWER_HASH, '答卷逐字保护')

    spec = spec_from_file_location('gate831_b1', ROOT / '发送闸门.py')
    gate = module_from_spec(spec)
    spec.loader.exec_module(gate)
    planner = gate.load_module('发送闸门/逐日备课.py', 'b1_plan')
    overlays = {}
    for name in ('A1', 'T08powers', 'A2', 'A3', 'B1'):
        ops = read(HERE.parent / name / 'patch.json')['ops']
        if name == 'A3':
            require(digest(ops[0]['value']) == A3_HASH, '已通过 A3 正文')
        for op in ops:
            file = op['file']
            if file not in overlays:
                overlays[file] = read(ROOT / file)
            parent, key = op['pointer'].rsplit('/', 1)
            gate.at_pointer(overlays[file], parent)[key] = op['value']

    get_fields = gate.material_fields

    def with_overlays(material, cache=None, source_hashes=None):
        cache = {} if cache is None else cache
        cache.update(overlays)
        return get_fields(material, cache, source_hashes)

    reg, rules = gate.registry(), gate.rules()
    with patch.object(gate, 'material_fields', with_overlays):
        plan = {r['filename']: r for r in planner.build_day(ROOT, 1, gate)['items']}
        rows = [r for r in plan.values() if r['stage'].startswith(STAGE)]
        require([r['filename'] for r in rows] ==
                ['023-讲解.md', '024-讲解.md', '025-讲解.md', '026-小结.md', '027-规范答卷.md'], '实际分条')
        first, example, transfer, closing, frozen = [r['body'] for r in rows]
        b3 = next(r for r in plan.values() if r['stage'] == B3_STAGE and r['first_block'])
        require(list(plan).index(rows[-1]['filename']) < list(plan).index(b3['filename']), 'B3 在 B1 之后')
        with patch.dict(overlays[SOURCE]['rounds'][5], teacherText=b3_base):
            previous_plan = {r['filename']: r for r in planner.build_day(ROOT, 1, gate)['items']}
        require(list(plan) == list(previous_plan), '原题移动前后当天实际分条与编号一致')
        changed_b3 = [name for name in plan if plan[name]['body'] != previous_plan[name]['body']]
        require(changed_b3 == [b3['filename']], 'B3 其余学生投影字节相同')
        projected, _, _, _ = gate.project_source(b3['source'], reg, 1)
        require(projected == b3['body'], 'B3 学生消息回投')
        require(projected.partition('### 题目\n\n')[2] == question + '\n\n',
                '同一学生消息的题目节正文逐字保真')
        require(sum(row['body'].count(question) for row in plan.values()) == 1, '本日完整原题正好出现一次')
        offset = len(projected[:projected.index(question)].encode())
        check_first_task(first)
        demonstration = first + example + transfer.removesuffix(prompt)
        require(all(term not in demonstration + closing for term in
                    ('这是自编教学题。', r'\(x,y,z\)', r'p_x,p_y,p_z', r'\(m\)', r'x^\beta', '（1）求三种商品')),
                'B1 的三商品练习只由固定接手题引入')
        require(digest(closing) == CLOSING_HASH, '已通过的 026 正文精确复用')
        ordered(closing, '含义｜', '认法｜', '做法｜', '边界｜',
                '易错｜金额只带货币单位（如元）', '单价的单位还带有“每单位商品”',
                '### 段尾', '满足程度各提高多少')
        require('题设货币单位' not in transfer + closing and '效用' not in first + closing,
                '接手及小结的货币口径和段首段尾的白话一致')
        require(not any(symbol in closing for symbol in (r's_x=', r'p_xx', r'\frac{s_x}')),
                '小结按操作顺序回顾')
        require(transfer.endswith(prompt) and transfer.count(prompt) == 1, '接手题仅合发一次')
        require('![' not in (first + example + transfer)
                and not any(x in first + example + transfer for x in (r's_x=', r'p_xx', r'\frac{s_x}')),
                '接手前三商品原答无图无解')
        require(frozen == answer and prompt not in closing and '### 小结' not in transfer, '答卷和小结分离')
        check_two_goods(example, transfer, prompt)
        session = {'day': 1, 'releases': []}
        for index, row in enumerate(rows[:3], start=1):
            meta, problems = gate.lesson_metadata(session, row['kind'], row['stage'], row['source'],
                                                   row['body'], rules, plan=plan)
            require(not problems and meta['index'] == index and meta['total'] == 3
                    and meta['complete'] == (index == 3), '逐条课段次序')
            session['releases'].append({'阶段': row['stage'], 'M': index, '课段': meta})
        row = rows[3]
        meta, problems = gate.lesson_metadata(session, row['kind'], row['stage'], row['source'],
                                               row['body'], rules, plan=plan)
        require(not problems and meta['role'] == 'closing' and meta['bodyRelease'] == 3,
                '026 关联完整讲解 025')
        require(rows[2]['接手题绑定'][0]['题面SHA256'] == PROMPT_HASH
                and '等学生作答' in gate.next_step_from('讲解', True, [])
                and '先单发核答' in gate.next_step_from('讲解', True, ['本次作答'])
                and '等学生说“继续”' in gate.next_step_from('核答材料', False, []),
                '接手题绑定和各真实事件后的下一步')
        changed = rows[:3]
        prior_b3 = previous_plan[b3['filename']]
        gate.premeasure([r['body'] for r in [*changed, b3, prior_b3]])
        for row in rows:
            require(gate.project_source(row['source'], reg, 1)[0] == row['body'], '登记字段回投 ' + row['filename'])

        def body_check(row):
            hits, _, width = gate.body_checks(row['body'], row['kind'], 1, rules, reg,
                gate.material_by_id(reg, row['material_id']), originals=(question,),
                first_block=row['first_block'], stage=row['stage'], source=row['source'])
            require(len(width['整稿']) == 4, row['filename'] + ' 四宽')
            return hits

        for row in changed:
            hits = body_check(row)
            require(not hits, row['filename'] + ' ' + str(hits))
        with patch.dict(overlays[SOURCE]['rounds'][5], teacherText=b3_base):
            prior_b3_hits = body_check(prior_b3)
        b3_hits = body_check(b3)
        require(b3_hits == prior_b3_hits, 'B3 移题前后正文检查差分 ' + str(b3_hits))

    route = [STAGE + '#EXPLAIN', STAGE + '#GUIDED-WRITE', STAGE,
             'R5-FIRST:B2#ROUND#EXPLAIN', 'R5-FIRST:B2#ROUND#GUIDED-WRITE',
             'R5-FIRST:B2#ROUND', b3['stage']]
    stages = {r['stageId']: r for r in gate.day_stages(reg, 1)}
    for earlier, later in zip(route, route[1:]):
        require(earlier in {dep['stageId'] for dep in stages[later]['prerequisites']},
                '同一普通教学路线 ' + earlier + ' → ' + later)
    require(gate.material_by_id(reg, rows[-1]['material_id'])['requiresFrozenDraft'] ==
            STAGE + '#GUIDED-WRITE#END-FROZEN', '答卷的冻结点')
    print(json.dumps({'复测正文': [r['filename'] for r in changed], '正文字符': len(body),
          '原稿字符': len(base), '原题字节': len(question.encode()),
          '原题SHA256': digest(question), '第44版接手题SHA256': V44_PROMPT_HASH,
          '接手题SHA256': digest(prompt), '第44版第二操作SHA256': V44_PROMPT_OP_HASH,
          '第二操作SHA256': sha256(raw_prompt_op).hexdigest(), '规范答卷SHA256': digest(answer),
          '原题在B3消息的字节区间': [offset, offset + len(question.encode())],
          'B3移题复测学生稿': b3['filename'], 'B3稿指纹': b3['body_sha256'],
          'B3来源': b3['source'], 'B3移题前后共有检查项': b3_hits,
          '同日阶段链': route, '四宽': list(gate.WIDTHS),
          '实发正文SHA256': {r['filename']: r['body_sha256'] for r in rows}}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
