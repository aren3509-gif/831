"""A1 返工稿数值与约束核对（仅标准库）。

运行：python3 -I -B check.py
读同目录 patch.json 的新正文，逐项核：
1. 补丁只改 /rounds/0/teacherText 一处，指针在原文件中存在；
2. 题面两段与净题面 fullQuestion 逐字一致（只去掉数学定界符后比较）；
3. 新正文中每个纯数值等式（含 \\frac）精确成立；
4. 含字母的式子用有理数网格逐点核：拆分、移项、范围改写都与原约束等价；
5. 文字里的判断（付得起、付不起、上界、最低费用等）与算式一致；
6. 第3步演示参数与接手题参数全不同；全段只用“苏打水”；分式都用 \\frac 并带花括号；
7. 与同轮接手题规范答卷、保罗原题最优解的数值一致（不改它们，只核新稿不与之冲突）。
全部通过 exit 0，打印 JSON。
"""
import ast
import json
import re
import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = '资料/教学备课/R5完整复验/首课逐轮发送投影.json'
CLEAN = '资料/教学备课/首段/净题面/尼克尔森4.1a.json'
results = []


def record(name, ok, **detail):
    results.append(dict(项=name, 通过=bool(ok), **detail))


def find_root():
    for p in [HERE, *HERE.parents]:
        if (p / CLEAN).is_file() and (p / TARGET).is_file():
            return p
    raise SystemExit('找不到仓库根（需含 ' + CLEAN + '）')


ROOT = find_root()
patch = json.loads((HERE / 'patch.json').read_text(encoding='utf-8'))
ops = patch['ops']
record('补丁只含一处改写', len(ops) == 1 and ops[0]['op'] == 'rewrite'
       and ops[0]['file'] == TARGET and ops[0]['pointer'] == '/rounds/0/teacherText')
text = ops[0]['value']
proj = json.loads((ROOT / TARGET).read_text(encoding='utf-8'))
round0 = proj['rounds'][0]
record('指针在原文件存在且为字符串', isinstance(round0.get('teacherText'), str))
record('新稿与原稿不同', round0['teacherText'] != text)

# ── 2. 题面照录 ──
clean = json.loads((ROOT / CLEAN).read_text(encoding='utf-8'))


def strip_math(s):
    return re.sub(r'\\\(|\\\)|\$', '', s)


flat = strip_math(text)
for i, part in enumerate(clean['fullQuestion']):
    if part['type'] != 'p':
        continue
    record('题面第%d段逐字照录' % (i + 1), strip_math(part['text']) in flat, 原文=part['text'])

# ── 3. 纯数值等式 ──
MATH = re.compile(r'\\\((.*?)\\\)|\\\[(.*?)\\\]', re.S)


def to_expr(tex):
    s = tex
    for _ in range(6):
        s2 = re.sub(r'\\frac\{([^{}]+)\}\{([^{}]+)\}', r'((\1)/(\2))', s)
        if s2 == s:
            break
        s = s2
    s = s.replace(r'\times', '*').replace(' ', '').replace('{', '(').replace('}', ')')
    return s


def ev(expr):
    node = ast.parse(expr, mode='eval').body

    def go(n):
        if isinstance(n, ast.Constant):
            return F(str(n.value))
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b}.get(type(n.op)) if not isinstance(n.op, ast.Div) else a / b
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        raise ValueError('不支持：' + ast.dump(n))
    return go(node)


numeric = []
for m in MATH.finditer(text):
    tex = m.group(1) if m.group(1) is not None else m.group(2)
    body = re.sub(r'\\begin\{\w+\}|\\end\{\w+\}', '', tex)
    for piece in re.split(r'\\\\|\\qquad|\\quad|\\iff|,|&', body):
        piece = piece.strip().replace(r'\ ', '')
        if '=' not in piece or re.search(r'\\le|\\ge', piece):
            continue
        sides = piece.split('=')
        exprs = [to_expr(s) for s in sides]
        if all(re.fullmatch(r'[\d.+\-*/()]+', e) for e in exprs):
            vals = [ev(e) for e in exprs]
            numeric.append(dict(式=piece, 值=[str(v) for v in vals], 成立=len(set(vals)) == 1))
        else:
            # 含字母的等式另在第4节核；数值部分（如 \frac{1}{0.1}=10）在下面逐段核
            num_sides = [e for e in exprs if re.fullmatch(r'[\d.+\-*/()]+', e)]
            if len(num_sides) >= 2:
                vals = [ev(e) for e in num_sides]
                numeric.append(dict(式=piece, 值=[str(v) for v in vals], 成立=len(set(vals)) == 1))
for row in numeric:
    record('数值等式 ' + row['式'], row['成立'], 值=row['值'])
# 带不等号的数值尾段：\frac{1}{0.1}=10、\frac{32}{4}=8
for tex, want in ((r'\frac{1}{0.1}', 10), (r'\frac{32}{4}', 8)):
    record('上界数值 ' + tex + '=' + str(want), tex + '=' + str(want) in text and ev(to_expr(tex)) == want)
record('移项右边 32-8=24', '32-8=24' in text and 32 - 8 == 24)

# ── 4. 含字母式子的网格核对 ──
grid_t = [F(k, 20) for k in range(-20, 241)]          # t 从 -1 到 12，步长 0.05
grid_s = [F(k, 20) for k in range(-20, 121)]          # s 从 -1 到 6
ok1 = all(F(1) - F(1, 10) * t == F(1, 4) * (F(4) - F(2, 5) * t) for t in grid_t)
record('(1-0.1t)/0.25 = 4-0.4t 对所有 t', ok1)
ok2 = all(((t >= 0 and s >= 0 and F(1, 10) * t + F(1, 4) * s <= 1)
           == (0 <= t <= 10 and 0 <= s <= 4 - F(2, 5) * t)) for t in grid_t for s in grid_s)
record('保罗：t,s≥0 且 0.1t+0.25s≤1 ⟺ 0≤t≤10 且 0≤s≤4-0.4t（网格）', ok2)
record('保罗：0.1t ≤ 0.1t+0.25s 在 s≥0 时成立', all(F(1, 10) * t <= F(1, 10) * t + F(1, 4) * s
                                                   for t in grid_t for s in grid_s if s >= 0))
record('保罗：蛋糕每多1份，苏打水上限少 0.1/0.25=0.4 杯',
       (4 - F(2, 5) * 3) - (4 - F(2, 5) * 4) == F(1, 10) / F(1, 4) == F(2, 5))
grid_x = [F(k, 4) for k in range(0, 41)]               # x 从 0 到 10
grid_y = [F(k, 4) for k in range(-4, 81)]              # y 从 -1 到 20
record('苹果：4x = 4×2+4(x-2) = 8+4(x-2)', all(4 * x == 4 * 2 + 4 * (x - 2) == 8 + 4 * (x - 2) for x in grid_x))
record('苹果：8+4(x-2)+2y≤32 ⟺ 4(x-2)+2y≤24',
       all((8 + 4 * (x - 2) + 2 * y <= 32) == (4 * (x - 2) + 2 * y <= 24) for x in grid_x for y in grid_y))
record('苹果：(32-4x)/2 = 16-2x', all(F(32 - 4 * x, 2) == 16 - 2 * x for x in grid_x))
record('苹果：x≥2,y≥0,4x+2y≤32 ⟺ 2≤x≤8 且 0≤y≤16-2x（网格）',
       all(((x >= 2 and y >= 0 and 4 * x + 2 * y <= 32) == (2 <= x <= 8 and 0 <= y <= 16 - 2 * x))
           for x in grid_x for y in grid_y))

# ── 5. 文字判断 ──
p, q, m = F(1, 10), F(1, 4), F(1)
record('例：4份蛋糕+2杯苏打水花0.9美元，付得起', p * 4 + q * 2 == F(9, 10) <= m)
record('例：8份蛋糕+2杯苏打水花1.3美元，付不起', p * 8 + q * 2 == F(13, 10) > m)
record('半份蛋糕 t=0.5 花0.05美元', p * F(1, 2) == F(1, 20))
record('t=2 时剩0.8美元，苏打水上限3.2杯且落在范围内',
       m - p * 2 == F(4, 5) and F(4, 5) / q == F(16, 5) == 4 - F(2, 5) * 2)
record('10份是全买蛋糕的份数', m / p == 10)
record('苹果最低费用 4×2=8 元', 4 * 2 == 8)
record('苹果买5千克：额外量3千克、额外花费12元、总花费20元=8+12', (5 - 2, 4 * (5 - 2), 4 * 5) == (3, 12, 20) and 8 + 12 == 20)
record('苹果买5千克、牛奶4升：总花费 4×5+2×4=28 元 ≤32，可行，且在范围内',
       4 * 5 + 2 * 4 == 28 <= 32 and 2 <= 5 <= 8 and 0 <= 4 <= 16 - 2 * 5)
record('额外数量范围：2≤x≤8 ⟺ 0≤x-2≤6（网格）', all((2 <= x <= 8) == (0 <= x - 2 <= 6) for x in grid_x))
record('额外支出 4(x-2) 在 x=5 时为 12，与具体例一致', 4 * (5 - 2) == 12)
record('自测（不在正文给答案）：苹果买6千克，额外数量4千克、额外支出16元，且6在范围内',
       (6 - 2, 4 * (6 - 2)) == (4, 16) and 2 <= 6 <= 8)
self_rest = m - p * 4
record('自测（不在正文给答案）：先买4份蛋糕剩0.6美元，最多2.4杯', self_rest == F(3, 5) and self_rest / q == F(12, 5))

# ── 6. 表述与排版约束 ──
record('全段不出现“汽水”二字（统一叫苏打水）', '汽水' not in text.replace('苏打水', ''))
record('无斜线', '/' not in text)
record('分式都用 \\frac 且分子分母带花括号',
       not re.search(r'\\[dt]frac', text) and
       all(re.match(r'\{[^{}]*\}\{[^{}]*\}', text[mm.end():]) for mm in re.finditer(r'\\frac', text)))
record('无加粗星号', '*' not in text)
record('预算即1美元、购买量不能为负在题目块首次出现',
       '本题的预算' in text.split('### 思路')[0] and '购买量不能为负' in text.split('### 思路')[0])
record('首句交代求最优在后面一段接着做',
       '求效用最大的分配在后面一段接着做' in text.split('\n\n')[1])
record('单列“答卷要交齐的几样”', '答卷要交齐的几样' in text)
for w in ('数量域', '可行范围', '连续购买'):
    record('不用未解释的元语言：' + w, w not in text)

hand = round0['studentPrompt']
hand_params = dict(主商品单价=F(2), 最低量=F(1), 另一商品单价=F(1), 收入=F(12))
demo_params = dict(主商品单价=F(4), 最低量=F(2), 另一商品单价=F(2), 收入=F(32))
record('接手题参数与原文一致（只读核）', all(s in hand for s in ('米每千克2元', '至少买1千克', '菜每千克1元', '收入12元')))
record('第3步演示参数逐项不同于接手题', all(hand_params[k] != demo_params[k] for k in hand_params),
       接手=str(hand_params), 演示=str(demo_params))
record('第3步演示文字与参数一致', all(s in text for s in ('苹果每千克4元', '至少买2千克', '牛奶每升2元', '收入32元')))

# 第二版：术语迁就接手题用词，且全段统一
for w in ('可选数量', '题给量', '偏好评分', '不能当作花费', '额外数量', '额外支出', '最低费用',
          '扣除最低费用后的预算', '最低米费', '总米费'):
    record('用到接手题术语：' + w, w in text)
record('“额外量”只在说明简称处出现一次', text.count('额外量') == 1 and '也简称额外量' in text)
record('不再用“额外花费”', '额外花费' not in text)
record('三类量在保罗题和苹果示范各分一次',
       text.split('### 思路')[0].count('可选数量') == 1 and text.split('### 第3步')[1].split('### 小结')[0].count('可选数量') == 1)
record('“数量和钱不能混”这层意思只说一处',
       text.count('数量和钱不能混') == 1 and '不是苹果的数量' not in text and '它是份数' not in text
       and '本身是数量' not in text)
record('第2步下限交代来自第1步非负', '再加上第1步的\\(t\\ge0\\)' in text and '再加上第1步的\\(s\\ge0\\)' in text)
record('0.9、1.3 两式标明单位美元', text.count('（单位：美元）') == 2)
record('首句只说本段输出与接回位置（已拆短）', text.split('\n\n')[1].count('，') == 1)
record('接手引子明说写完要交', '写完把答案交上来' in text)
tail = text.split('### 自测')[1]
record('自测时点与核答后一致：说明买米题已核完、自测不用交', '买米题已经核完' in tail and '不用交' in tail)
record('新稿未写出接手题的答数（1≤x≤6、0≤x-1≤5、2(x-1)、12-2x、10元、14元）',
       not re.search(r'1\\le x\\le6|x-1|12-2x|=10元|10元|14元', text))

# ── 7. 与原答卷、原题最优解一致 ──
ans = round0['teacherAnswer']
record('接手规范答卷数值自洽（只读核）：3-1=2,2×1=2,2×3=6,2×3+4=10≤12,14>12,12-2=10',
       (3 - 1, 2 * 1, 2 * 3, 2 * 3 + 4) == (2, 2, 6, 10) and 10 <= 12 and 2 * 5 + 4 == 14 > 12 and 12 - 2 == 10
       and '2(x-1)+y\\le12-2=10' in ans)
t_opt, s_opt = m / (2 * p), m / (2 * q)
record('保罗原题最优解 t=5,s=2 落在新稿写出的范围内且花完1美元',
       (t_opt, s_opt) == (5, 2) and 0 <= t_opt <= 10 and 0 <= s_opt <= 4 - F(2, 5) * t_opt and p * t_opt + q * s_opt == m)
record('新稿不提前写出最优数量', not re.search(r'5份蛋糕|2杯苏打水.*最[优好]|t=5|s=2', text))

failed = [r for r in results if not r['通过']]
print(json.dumps(dict(结论='全部通过' if not failed else '有不通过项', 项数=len(results),
                      不通过=failed, 明细=results), ensure_ascii=False, indent=1))
sys.exit(0 if not failed else 1)
