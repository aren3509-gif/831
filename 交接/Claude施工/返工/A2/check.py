"""A2 返工稿数值与约束核对（仅标准库）。

运行：python3 -I -B check.py
读同目录 patch.json 的新正文，逐项核：
1. 补丁只改 /rounds/1/teacherText 一处，指针在原文件中存在；
2. 保罗题面两段与净题面 fullQuestion 逐字一致（只去掉数学定界符后比较）；
3. 新正文中每个纯数值等式（含 \\frac）精确成立；
4. 含字母的式子用有理数网格逐点核（支出换回数量、代回预算、乘积、多买一点的展开）；
5. 文字里的判断（付得起、效用为正、留钱可改进、花完等式）与算式一致；
6. 演示题参数与保罗接手题全不同，且新稿没写出接手题的答数；
7. 接手题用词在讲解中先出现；“汽水”只在说明同物处出现；排版约束；
8. 承上句与 A1 第二版首句对上；块结构与闸门切分一致；
9. 与同轮规范答卷、下一段（A3）沿用的保罗结论数值一致（只读核，不改它们）。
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
       and ops[0]['file'] == TARGET and ops[0]['pointer'] == '/rounds/1/teacherText')
text = ops[0]['value']
proj = json.loads((ROOT / TARGET).read_text(encoding='utf-8'))
rnd = proj['rounds'][1]
record('指针在原文件存在且为字符串（A2 轮）', rnd.get('roundId') == 'A2' and isinstance(rnd.get('teacherText'), str))
record('新稿与原稿不同', rnd['teacherText'] != text)

# ── 2. 题面照录 ──
clean = json.loads((ROOT / CLEAN).read_text(encoding='utf-8'))


def strip_math(s):
    return re.sub(r'\\\(|\\\)|\$', '', s)


flat = strip_math(text)
for i, part in enumerate(clean['fullQuestion']):
    if part['type'] == 'p':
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
            if isinstance(n.op, ast.Div):
                return a / b
            return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b}[type(n.op)]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        raise ValueError('不支持：' + ast.dump(n))
    return go(node)


numeric = []
for mm in MATH.finditer(text):
    tex = mm.group(1) if mm.group(1) is not None else mm.group(2)
    body = re.sub(r'\\begin\{\w+\}|\\end\{\w+\}', '', tex)
    for piece in re.split(r'\\\\|\\qquad|\\quad|,|&', body):
        piece = piece.strip()
        if '=' not in piece or re.search(r'\\le|\\ge|>|<', piece):
            continue
        exprs = [to_expr(s) for s in piece.split('=')]
        nums = [e for e in exprs if e and re.fullmatch(r'[\d.+\-*/()]+', e)]
        if len(nums) >= 2:
            vals = [ev(e) for e in nums]
            numeric.append(dict(式=piece, 值=[str(v) for v in vals], 成立=len(set(vals)) == 1))
for row in numeric:
    record('数值等式 ' + row['式'], row['成立'], 值=row['值'])
record('至少核到8个纯数值等式', len(numeric) >= 8, 个数=len(numeric))

# ── 4. 含字母式子的网格核对（演示题） ──
px, py, m = F(1, 2), F(2), F(4)
grid_w = [F(k, 40) for k in range(0, 161)]           # w 从 0 到 4，步长 0.025
xs = lambda w: w / px
ys = lambda w: (m - w) / py
record('x = w/0.5 = 2w 对所有 w', all(xs(w) == 2 * w for w in grid_w))
record('y = (4-w)/2 与支出除以单价一致', all(ys(w) * py == m - w for w in grid_w))
record('代回：0.5·2w + 2·(4-w)/2 = w+(4-w) = 4', all(px * 2 * w + py * (m - w) / 2 == w + (m - w) == 4 for w in grid_w))
record('xy = 2w·(4-w)/2 = w(4-w)', all(xs(w) * ys(w) == 2 * w * (m - w) / 2 == w * (m - w) for w in grid_w))
record('0≤w≤4 时 x、y 均不为负；w=0、w=4 恰为只买一种',
       all(xs(w) >= 0 and ys(w) >= 0 for w in grid_w) and ys(F(0)) * 0 == 0 and xs(F(0)) == 0 and ys(F(4)) == 0)
# 花完的买法与 w∈[0,4] 一一对应
grid_x = [F(k, 8) for k in range(0, 65)]
ok = all((lambda y: (y >= 0) == (0 <= px * x <= m))((m - px * x) / py) for x in grid_x)
record('花完4元且数量非负 ⟺ 包子支出 w=0.5x 在[0,4]（网格）', ok)
grid = [F(k, 4) for k in range(1, 21)]
record('x(y+Δy) = xy + xΔy，且 x>0、Δy>0 时严格变大',
       all(x * (y + d) == x * y + x * d and x * (y + d) > x * y for x in grid for y in grid for d in grid))
# 平方根保持顺序（只用平方比较，不开方）：a>b≥0 ⟹ √a>√b ⟺ a>b
record('平方根保持大小顺序（非负数上 a>b ⟺ a²>b² 的平方形式）',
       all((a > b) == (a * a > b * b) for a in grid for b in grid))

# ── 5. 文字判断 ──
record('例：包子2个、豆浆1杯花3元，不超过4元', px * 2 + py * 1 == 3 <= m)
record('例：U(2,1)=√2>0（2>0）', 2 * 1 == 2 > 0)
record('只买一种时乘积为0', all(x * 0 == 0 for x in grid))
record('留钱 4-3=1 元，可多买 1/2=0.5 杯，乘积 2→3', m - 3 == 1 and F(1) / py == F(1, 2) and 2 * 1 == 2 and 2 * (1 + F(1, 2)) == 3)
record('多买后仍付得起（花完4元）', px * 2 + py * F(3, 2) == m)
record('分法：包子1元、豆浆3元 → 2个、1.5杯', F(1) / px == 2 and F(3) / py == F(3, 2) and m - 1 == 3)
record('花完等式 0.5x+2y=4 写在正文', '0.5x+2y=4' in text.replace(' ', ''))
record('自测（不在正文给答案）：w=3 → 包子6个、豆浆0.5杯',
       xs(F(3)) == 6 and ys(F(3)) == F(1, 2) and not re.search(r'6个|0\.5杯', text.split('### 自测')[1]))
record('演示题最优（w=2）不在正文提前给出', not re.search(r'w=2(?![\d.])|w=\\frac\{1\}\{2\}|各花一半|对半', text.replace(' ', '')))

# ── 6. 演示题与接手题参数不同；不写接手题答数 ──
hand = rnd['studentPrompt']
record('接手题参数与原文一致（只读核）',
       all(s in hand for s in ('0.1', '0.25', '1', '\\sqrt{ts}', '记蛋糕支出为')))
paul = dict(蛋糕或包子单价=F(1, 10), 苏打水或豆浆单价=F(1, 4), 收入=F(1))
demo = dict(蛋糕或包子单价=px, 苏打水或豆浆单价=py, 收入=m)
record('演示参数逐项不同于保罗题', all(paul[k] != demo[k] for k in paul), 保罗=str(paul), 演示=str(demo))
record('演示文字与参数一致', all(s in text for s in ('包子每个0.5元', '豆浆每杯2元', '收入4元')))
cleaned = text.replace(' ', '')
leaks = [p for p in ('10w', '4(1-w)', '40w', 't=5', 's=2', '0.75', '(5,1)', '0\\lew\\le1', '1-w')
         if p in cleaned]
record('新稿未写出接手题（保罗）的答数', not leaks, 命中=leaks)

# ── 7. 用词与排版 ──
for w in ('可连续购买', '最优为什么不能留钱', '表示的两种数量', '现在要比较的式子', '蛋糕支出', '支出'):
    record('讲解先用过接手题用词：' + w, w in text.split('接手：')[0])
record('“汽水”只在说明同物处出现一次', text.count('汽水') - text.count('苏打水') * 0 == text.count('“汽水”') == 1
       and '两者是同一样东西' in text)
record('其余全叫“苏打水”', '汽水' not in text.replace('“汽水”', ''))
record('无斜线', '/' not in text)
record('无加粗星号', '*' not in text)
record('分式都用 \\frac 且分子分母带花括号',
       not re.search(r'\\[dt]frac', text) and
       all(re.match(r'\{[^{}]*\}\{[^{}]*\}', text[mm.end():]) for mm in re.finditer(r'\\frac', text)))
heads = re.findall(r'(?m)^#{2,3} (.+)$', text)
record('小标题不用“为什么”', not any('为什么' in h for h in heads), 标题=heads)
record('小增量用 \\Delta y 并当场说明', '多买的杯数记作\\(\\Delta y\\)' in text)
record('单列整道题与本段要交的几项', '整道题要交齐三样' in text and text.count('\n1. ') == 1 and '\n3. ' in text)
record('“支出是钱”这层意思不在同一条消息里重复（第1条一处、第3条一处）',
       text.split('### 思路')[0].count('支出是钱') == 1 and text.split('### 第2步')[1].split('### 小结')[0].count('是钱') == 1)

# ── 8. 承上与结构 ──
a1 = json.loads((HERE.parent / 'A1' / 'patch.json').read_text(encoding='utf-8'))['ops'][0]['value']
record('A1 首句仍是“求效用最大的分配在后面一段接着做”', '求效用最大的分配在后面一段接着做' in a1.split('\n\n')[1])
head = text.split('### ')[0]
paras = [p for p in head.split('\n\n') if p.strip()]
record('段首三行：标题、用途句、承上句', len(paras) == 3 and paras[0].startswith('## ') and paras[1].startswith('这段帮你在保罗'))
record('用途句交代最优分配在下一段求出', '最优分配的具体数在下一段求出' in paras[1])
record('承上句对上 A1：求效用最大的分配从这段接着做', '第一段写出了1美元能买的范围' in paras[2] and '求效用最大的分配从这段接着做' in paras[2])
record('承上句引上一段（幂运算）结论：比较√ts 可先比较 ts', '上一段的结论' in paras[2] and '\\sqrt{ts}' in paras[2])
blocks = [p for p in re.split(r'(?m)^(?=### )', text) if p.strip()]
titles = [b.split('\n', 1)[0] for b in blocks]
record('8块：段首、题目、思路、第1—3步、小结、自测',
       len(blocks) == 8 and titles[1].startswith('### 题目') and titles[2] == '### 思路'
       and [t[:7] for t in titles[3:6]] == ['### 第1步', '### 第2步', '### 第3步'] and titles[6] == '### 小结' and titles[7] == '### 自测')
record('接手引子在第3步末尾，明说要交', text.split('### 小结')[0].rstrip().endswith('写完把答案交上来。'))
tail = text.split('### 自测')[1]
record('自测时点与核答后一致', '接手题已经核完' in tail and '不用交' in tail)

# ── 9. 与原答卷、A3 沿用结论一致（只读） ──
ans = rnd['teacherAnswer']
pt, ps, pm = F(1, 10), F(1, 4), F(1)
gw = [F(k, 100) for k in range(0, 101)]
record('保罗类比：t=w/0.1=10w，s=(1-w)/0.25=4(1-w)，ts=40w(1-w)',
       all(w / pt == 10 * w and (pm - w) / ps == 4 * (1 - w) and (w / pt) * ((pm - w) / ps) == 40 * w * (1 - w) for w in gw))
record('保罗类比：(5,1)花0.75美元、效用为正', pt * 5 + ps * 1 == F(3, 4) <= pm and 5 * 1 > 0)
record('规范答卷含这些结论（只读核）', all(s in ans.replace(' ', '') for s in ('0.1t+0.25s=1', 't&=10w', 's=4(1-w)', 'ts=40w(1-w)')))
a3 = proj['rounds'][2]['teacherText'].replace(' ', '')
record('下一段 A3 沿用的式子与本段接手结论同形', 't=10w,s=4(1-w)' in a3 and 'ts=40w(1-w)' in a3)
record('演示题与保罗题同法：最优仍是两笔支出各占一半（只核方法可迁移，不写入正文）',
       max(gw, key=lambda w: 40 * w * (1 - w)) == F(1, 2) and max(grid_w, key=lambda w: w * (m - w)) == 2)

failed = [r for r in results if not r['通过']]
print(json.dumps(dict(结论='全部通过' if not failed else '有不通过项', 项数=len(results),
                      不通过=failed, 明细=results), ensure_ascii=False, indent=1))
sys.exit(0 if not failed else 1)
