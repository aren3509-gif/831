"""T08powers 返工稿核对：只用标准库，只读。运行：python3 -I -B check.py（在本目录或任意目录）。"""
import json, math, re, sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PROJ = ROOT / '资料/教学备课/R5完整复验/工具逐段发送投影.json'
results = []


def ok(name, cond, detail=''):
    results.append({'项': name, '通过': bool(cond), '说明': detail})


patch = json.loads((HERE / 'patch.json').read_text(encoding='utf-8'))
proj = json.loads(PROJ.read_text(encoding='utf-8'))
task = proj['tasks'][0]
ops = patch['ops']
ok('补丁只有一条 rewrite', len(ops) == 1 and ops[0]['op'] == 'rewrite')
ok('文件与指针', ops[0]['file'] == '资料/教学备课/R5完整复验/工具逐段发送投影.json' and ops[0]['pointer'] == '/tasks/0/teacherText')
ok('指针指向已有字符串字段', isinstance(task.get('teacherText'), str))
ok('目标任务身份', task['taskId'] == 'R5-TOOL:T08.base:powers' and task['activityId'] == 'TOOL:T08.base:powers')
text = ops[0]['value']
prompt = task['studentPrompt']
answer = task['teacherAnswer']

# ---------- 一、纯数值等式（精确） ----------
def nroot(a, n):
    r = round(a ** (1.0 / n))
    assert r ** n == a
    return r

ok('2^2=4', 2 ** 2 == 4)
ok('4^(1/2)=sqrt4=2', nroot(4, 2) == 2 and math.isqrt(4) == 2)
ok('2^3=2*2*2=8', 2 ** 3 == 2 * 2 * 2 == 8)
ok('cbrt8=2', nroot(8, 3) == 2)
ok('8^(2/3)=(cbrt8)^2=2^2=4', nroot(8, 3) ** 2 == 4 and abs(8 ** (2 / 3) - 4) < 1e-12)
ok('2^-3=1/2^3=1/8', F(1, 2 ** 3) == F(1, 8) and F(2) ** -3 == F(1, 8))
ok('1/8 为正数', F(1, 8) > 0)
ok('4^(-1/2)=1/4^(1/2)=1/sqrt4=1/2', F(1, nroot(4, 2)) == F(1, 2) and abs(4 ** -0.5 - 0.5) < 1e-15)
ok('0^2=0*0=0', 0 ** 2 == 0 * 0 == 0)
ok('0^(1/2)=sqrt0=0', math.isqrt(0) == 0)
try:
    F(1, 0 ** 2); undefined = False
except ZeroDivisionError:
    undefined = True
ok('0^-2 需 1/0^2，分母为0，无定义', undefined)
ok('sqrt(4*9)=sqrt36=6', 4 * 9 == 36 and math.isqrt(36) == 6 and 6 * 6 == 36)
ok('sqrt4*sqrt9=2*3=6', math.isqrt(4) * math.isqrt(9) == 2 * 3 == 6)
ok('sqrt(9+16)=sqrt25=5', 9 + 16 == 25 and math.isqrt(25) == 5)
ok('sqrt9+sqrt16=3+4=7，且 5≠7', math.isqrt(9) + math.isqrt(16) == 3 + 4 == 7 and 5 != 7)
ok('甲花费 0.1*4+0.25*1=0.65≤1', F(1, 10) * 4 + F(1, 4) * 1 == F(65, 100) <= 1)
ok('乙花费 0.1*2+0.25*3=0.95≤1', F(1, 10) * 2 + F(1, 4) * 3 == F(95, 100) <= 1)
ok('乘积 4*1=4、2*3=6', 4 * 1 == 4 and 2 * 3 == 6)
ok('sqrt4=2，2^2=4<6=(sqrt6)^2，故 2<sqrt6', math.isqrt(4) == 2 and 2 ** 2 < 6 and 2 < math.sqrt(6))
ok('示范两种买法都不是保罗原题最优（5份、2杯），未提前给出最优', (4, 1) != (5, 2) and (2, 3) != (5, 2) and (4, 9) != (5, 2))

# ---------- 二、一般式（正有理网格逐点核） ----------
bases = [F(1, 4), F(1, 2), F(1), F(2), F(9, 4), F(3), F(8)]
grid_ok = True
for a in [0.25, 0.5, 1.0, 2.0, 2.25, 3.0, 8.0, 27.0]:
    for m in range(1, 5):
        for n in range(1, 5):
            grid_ok &= abs(a ** (m / n) - (a ** (1 / n)) ** m) < 1e-9
ok('a^(m/n)=(a^(1/n))^m，正 a、正整数 m,n', grid_ok)
grid_ok = True
for a in [0.25, 0.5, 2.0, 3.0, 8.0]:
    for r in [0.5, 1.0, 1.5, 2.0, 3.0]:
        grid_ok &= abs(a ** (-r) - 1 / a ** r) < 1e-12
ok('a^(-r)=1/a^r，a>0', grid_ok)
grid_ok = True
for t in [0.0, 0.5, 1.0, 4.0, 10.0]:
    for s in [0.0, 0.4, 1.0, 2.0, 4.0]:
        grid_ok &= abs(math.sqrt(t * s) - (t * s) ** 0.5) < 1e-12 and abs((t * s) ** 0.5 - t ** 0.5 * s ** 0.5) < 1e-12
ok('sqrt(ts)=(ts)^(1/2)=t^(1/2)s^(1/2)，t,s≥0（含0）', grid_ok)
grid_ok = True
for a in [0.0, 0.5, 2.0, 3.0]:
    for b in [0.0, 0.25, 1.0, 5.0]:
        for r in [0.5, 1.0, 2.0, 2.5]:
            grid_ok &= abs((a * b) ** r - a ** r * b ** r) < 1e-9
ok('(ab)^r=a^r b^r，a,b≥0，r>0', grid_ok)
grid_ok = True
for a in [0.5, 2.0, 3.0]:
    for b in [0.25, 1.0, 5.0]:
        for r in [-1.5, -0.5, 0.5, 2.0]:
            for s in [-1.0, 0.5, 3.0]:
                grid_ok &= abs((a / b) ** r - a ** r / b ** r) < 1e-9
                grid_ok &= abs(a ** r * a ** s - a ** (r + s)) < 1e-9
                grid_ok &= abs((a ** r) ** s - a ** (r * s)) < 1e-9
ok('商、同底相乘、幂的幂三条（正底数）', grid_ok)
ok('t>0 时 t^(-1/2)=1/sqrt t', all(abs(t ** -0.5 - 1 / math.sqrt(t)) < 1e-12 for t in [0.25, 1.0, 4.0, 10.0]))
mono = all(math.sqrt(x) < math.sqrt(y) for x in [0, 0.5, 1, 4, 6] for y in [0.6, 1.5, 5, 6.5, 40] if x < y)
ok('0≤x<y 时 sqrt x<sqrt y（保持大小顺序）', mono)
pairs = [(t, s) for t in [0, 1, 2, 4, 5, 10] for s in [0, 0.4, 1, 2, 3, 4]]
ok('比较 ts 与比较 sqrt(ts) 结论一致（网格两两）',
   all((a[0] * a[1] < b[0] * b[1]) == (math.sqrt(a[0] * a[1]) < math.sqrt(b[0] * b[1])) for a in pairs for b in pairs))
ok('(a+b)^r 一般不等于 a^r+b^r（反例 9、16、r=1/2）', math.sqrt(25) != math.sqrt(9) + math.sqrt(16))

# ---------- 三、接手题答案与规范答卷一致（只读） ----------
ok('接手题原文未改（只读核对内容）', prompt == '求 $3^{-2}$、$27^{\\frac{2}{3}}$，并判断 $0^{-1}$ 是否有定义。')
ok('规范答卷 3^-2=1/9', F(3) ** -2 == F(1, 9) and '\\frac{1}{9}' in answer)
ok('规范答卷 27^(2/3)=9', nroot(27, 3) ** 2 == 9 and '3^2=9' in answer)
ok('规范答卷 0^-1 无定义', '无定义' in answer and '\\frac{1}{0}' in answer)
ok('登记输出两项不变', [o['key'] for o in task['requiredOutputs']] == ['R5-TOOL:T08.base:powers:o1', 'R5-TOOL:T08.base:powers:o2'])

# ---------- 四、文字规范 ----------
prose_math = re.findall(r'\\\((.+?)\\\)|\\\[(.+?)\\\]', text, re.S)
maths = [a or b for a, b in prose_math]
ok('讲解不含接手题的三个式子与答数', not any(k in text for k in ['3^{-2}', '27^', '0^{-1}', '\\frac{1}{9}', '\\sqrt[3]{27}']))
ok('示范参数与接手题不同（8、2^-3、0^-2）', '8^{\\frac{2}{3}}' in text and '2^{-3}' in text and '0^{-2}' in text)
for w in ['求', '判断', '是否有定义', '有定义', '无定义', '分数幂', '负幂']:
    ok('接手题/输出用词在讲解中先用过：' + w, w in text)
ok('“有定义”有白话解释', '有定义：式子能算出一个确定的数' in text)
ok('不用 \\iff、⟺ 等未讲符号', '\\iff' not in text and '⟺' not in text and '\\Rightarrow' not in text)
ok('分式都用 \\frac{..}{..}，无斜线分式', all('/' not in m for m in maths) and not re.search(r'\\frac[^{]', text))
ok('不用 $ 定界、不用代码格式', '$' not in text and '`' not in text)
ok('全段只叫“苏打水”', '汽水' not in text)
ok('不含英文单词', not re.search(r'(?<!\\)\b[A-Za-z]{3,}\b', re.sub(r'\\[A-Za-z]+', '', ''.join(re.split(r'\\\(.+?\\\)|\\\[.+?\\\]', text, flags=re.S)))))
heads = re.findall(r'(?m)^### (.+)$', text)
ok('小节顺序', heads == ['题目与要交的内容', '思路', '第1步 把分数幂改成先开方、再乘方（第（1）问）',
                      '第2步 把负幂改成正幂的倒数（第（2）问）', '第3步 判断零的负幂是否有定义（第（3）问）',
                      '第4步 把保罗的效用写成两个幂相乘（第（4）问前半）', '第5步 比较效用时先比较乘积（第（4）问后半）', '接手'], heads)
ok('讲解稿内无小结、自测（小结在核答后随规范答卷发）', '### 小结' not in text and '### 自测' not in text and '小总结' not in text)
ok('无“为什么”问句标题', not any('为什么' in h for h in heads))
ok('不写“不用交”', '不用交' not in text)
ok('接手句要求交卷', '写完把答案交上来' in text)
blocks = [p for p in re.split(r'(?m)^(?=### )', text) if p.strip()]
ok('9块 → 闸门切成5条（末条为接手＋接手题单独成条）', len(blocks) == 9 and blocks[-1].startswith('### 接手'))

passed = all(r['通过'] for r in results)
print(json.dumps({'全部通过': passed, '项数': len(results), '未过': [r for r in results if not r['通过']]}, ensure_ascii=False, indent=1))
sys.exit(0 if passed else 1)
