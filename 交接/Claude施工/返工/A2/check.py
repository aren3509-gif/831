"""第1天 A2 返工自检。运行 python3 -I -B check.py。"""

import hashlib
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path


HERE = Path(__file__).resolve().parent
TARGET = '资料/教学备课/R5完整复验/首课逐轮发送投影.json'
CLEAN = '资料/教学备课/首段/净题面/尼克尔森4.1a.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
ROOT = next(parent for parent in HERE.parents if (parent / TARGET).is_file())
BASE_LENGTH = 1166
LIMIT = 1749


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


results = {}


def check(name, passed):
    results[name] = bool(passed)


patch = read_json(HERE / 'patch.json')
ops = patch['ops']
check('仅改写准许的两个指针', [(op['op'], op['file'], op['pointer']) for op in ops] == [
    ('rewrite', TARGET, '/rounds/1/teacherText'),
    ('rewrite', TARGET, '/rounds/1/studentPrompt'),
])
teacher, prompt = (op['value'] for op in ops)
rounds = read_json(ROOT / TARGET)['rounds']
current = rounds[1]
check('投影轮号和原字段有效', current['roundId'] == 'A2' and isinstance(current['teacherAnswer'], str))
check('原稿长度与新稿硬限', (len(current['teacherText']) == BASE_LENGTH or current['teacherText'] == teacher)
      and len(teacher) <= LIMIT)

original_prompt = current['studentPrompt']
if original_prompt == prompt:
    original_prompt = current['R12HistoricalBeforeRewrite']['studentPrompt']
check('接手三项的原问题可追溯', all(phrase in original_prompt for phrase in (
    '说明最优为什么不能留钱', r'由 \(w\) 表示的两种数量', '现在要比较的式子')))
opening, *tasks = prompt.splitlines()
required_tasks = [
    '1. 说明最优为什么不能留钱。',
    r'2. 用蛋糕支出 \(w\)（美元）表示两种数量（注明花完预算的全部分法中 \(w\) 的取值范围，含两端）。',
    r'3. 把两种购买量的乘积写成只含蛋糕支出 \(w\) 的式子。',
]
check('前批接手题三项逐字保留',
      opening == '回到保罗买蛋糕和苏打水的题。请提交一份作答。'
      and tasks == ['', *required_tasks] and '请提交' not in teacher)
check('饮品叫法一致', '汽水' not in teacher + prompt and '苏打水' in teacher and '苏打水' in prompt)

clean_parts = [p['text'] for p in read_json(ROOT / CLEAN)['fullQuestion'] if p['type'] == 'p']
expected = clean_parts[0].replace('4.1(a)', r'4.1(\(a\))').replace('蛋糕t', r'蛋糕\(t\)').replace(
    '苏打水s', r'苏打水\(s\)').replace('$', r'\(', 1).replace('$', r'\)', 1)
question = '\n\n'.join([expected, clean_parts[1]])
check('原题两段逐字照录，只转换数学定界', teacher.count(question) == 1 and question not in prompt)
intro, _, after_question = teacher.partition(question)
def appear_in_order(text, fragments):
    remaining = text
    for fragment in fragments:
        before, found, remaining = remaining.partition(fragment)
        if not found:
            return False
    return True


head, symbols = intro.split('### 原题与条件')
check('用途与真实承上在首读时无需未定义的经济术语',
      len(head.strip().split('\n\n')) == 3
      and appear_in_order(head, ['这段帮你在保罗买蛋糕和苏打水的题里说明得分最高时为何花完钱',
                                '用蛋糕支出写出两种购买量及其乘积', '下一段再求得分最高的具体分配',
                                '这里用到根号', '取非负平方根，即结果不小于零'])
      and all(word not in head for word in ('效用', '最优', '总预算')))
check('原题前说清评分和资金边界，最优定义有比较范围',
      appear_in_order(symbols, [r'\(t\)是蛋糕份数', r'\(s\)是苏打水杯数', '都不能为负',
                                r'按两种数量打的分叫效用，记作\(U(t,s)\)',
                                '两样合计最多能花的钱叫总预算', '付得起的买法中，得分最高的叫最优']))
check('开平方的取值与大小顺序分别讲清，有数值例，并在首次应用前给出',
      appear_in_order(teacher, ['结果不小于零', r'U(t,s)=\sqrt{ts}', r'乘积\(ts\ge0\)',
                                '非负数越大，开平方后也越大', r'\(4<9\)', r'\sqrt{4}=2<3=\sqrt{9}',
                                r'\sqrt{2\times1}=\sqrt{2}>0'])
      and 4 < 9 and math.sqrt(4) == 2 < 3 == math.sqrt(9))
check('原题金额只给一次且合计不超过它', len(re.findall(r'(?<![\d.])1美元', teacher)) == 1
      and '1美元' in question and r'0.1t+0.25s\le1' in after_question)
check('全文总预算指两样能花的钱的上限', '收入' not in teacher + prompt and not re.search(r'(?<!总)预算', teacher))
titles = re.findall(r'^### (.+)$', teacher, re.M)
check('保留8块及核答后自测', len(titles) == 7 and titles[-2:] == ['小结', '自测']
      and teacher.split('### 自测', 1)[1].strip().startswith('心算'))
check('分式用横线排版', '/' not in teacher and all(
    re.match(r'\{[^{}]+\}\{[^{}]+\}', teacher[match.end():]) for match in re.finditer(r'\\frac', teacher)))
opening_section, rest = teacher.split('### 思路')
check('013带原题和条件，三项清单只在015接手出现',
      opening_section.endswith('先看包子豆浆示范，再做保罗题。\n\n')
      and not re.search(r'^\d+\. ', teacher, re.M)
      and all((teacher + '\n\n' + prompt).count(item) == 1 for item in required_tasks))
demo_intro, later = rest.split('### 第2步')
route, step_one = demo_intro.split('### 第1步 ')
check('014思路仅列任务，标题落到算分，先算再排除零分',
      route.strip().splitlines()[0] == '查零分能否拿到最高分'
      and all(outcome not in route for outcome in ('得不到最高分', '拿不到最高分', '最优时两种数量都为正'))
      and step_one.splitlines()[0] == '算两种买法的得分'
      and appear_in_order(step_one, [r'\(x\ge0\)、\(y\ge0\)、\(0.5x+2y\le4\)',
                                     '任一种买零', r'\sqrt{0}=0',
                                     r'0.5\times2+2\times1=3\le4',
                                     r'\sqrt{2\times1}=\sqrt{2}>0',
                                     '这组付得起又得正分',
                                     '任一种买零的买法即使付得起，也得不到最高分',
                                     '最优时两种数量都为正', r'\(x>0\)、\(y>0\)']))
paid_equation = r'\begin{aligned}&0.5x+2(y+\frac{r}{2})\\&=0.5x+2y+r=4\end{aligned}'
check('015的任意留钱买法有付得起且严格更高分的替换，才得出满预算',
      appear_in_order(later, ['任取两样都买且留钱的买法', 'r=4-(0.5x+2y)>0',
                              '\\[\n' + paid_equation + '\n\\]',
                              r'x\left(y+\frac{r}{2}\right)=xy+\frac{xr}{2}>xy',
                              '新买法付得起，且乘积增大、开平方后得分更高',
                              '原来留钱的买法不能最优', r'最优时\(0.5x+2y=4\)']))
step_three = later.split('### 第3步')[1].split('### 小结')[0]
check('015先在含两端的范围写数量、费用、乘积，再各解释一次端点买法',
      appear_in_order(step_three, [r'\(0\le w\le4\)', r'x=\frac{w}{0.5}=2w', r'y=\frac{4-w}{2}',
                                   '范围内两种数量都非负', '0.5x+2y=w+(4-w)=4', '在花完钱的全范围内',
                                   r'xy=2w\times\frac{4-w}{2}=w(4-w)'])
      and step_three.strip().endswith(r'\(w=0\)时没买包子，\(w=4\)时没买豆浆。')
      and all(step_three.count(token) == 1 for token in ('w=0', 'w=4'))
      and all(token not in step_three for token in ('两端也花完钱', '零分', '0<w<4')))
summary = teacher[teacher.index('### 小结'):teacher.index('### 自测')]
summary_sentence = '零分买法可在总预算内，仍非最优。'
summary_and_self_test = teacher[teacher.index('### 小结'):]
check('016明示零分买法可以符合总预算但非最优，其余小结和自测逐字保留',
      summary.count(summary_sentence) == 1
      and hashlib.sha256(summary_and_self_test.replace(
          summary_sentence, '用付得起的正分买法排除零分。', 1).encode()).hexdigest()
      == 'd573539109a81c74930c3d13bde810b585f9da275e9324972920d74f38fd6ca0')
check('小结先限定花完总预算，再写另一笔支出和两端',
      r'花完总预算时，一笔支出记为\(w\)，另一笔是总预算减\(w\)。两笔非负，\(w\)从0到总预算' in summary)
f = Fraction
cake_price, soda_price, dollars = f('0.1'), f('0.25'), f(1)
bun_price, soy_price, yuan = f('0.5'), f(2), f(4)
check('保罗题价格与预算约束照原题', r'\(t\ge0\)、\(s\ge0\)' in teacher and
      r'\(0.1t+0.25s\le1\)' in teacher and all(value in question for value in ('0.1', '0.25', '1')))
check('演示参数各与保罗题不同', (bun_price != cake_price and soy_price != soda_price and yuan != dollars)
      and '包子每个0.5元，豆浆每杯2元，总预算4元' in teacher)

compact = re.sub(r'\s+', '', teacher)
zero_grid = (f(0), f(1, 2), f(4))
check('任一数量为零含两项皆零，评分仍为零', '含两种都不买' in teacher
      and r'xy=0' in compact and r'\sqrt{0}=0' in compact
      and all(math.sqrt(a * b) == 0 for a in zero_grid for b in zero_grid if a == 0 or b == 0))
demo_spent = 2 * bun_price + soy_price
check('正分演示付得起', r'0.5\times2+2\times1=3\le4' in compact
      and r'\sqrt{2\times1}=\sqrt{2}>0' in compact
      and demo_spent == 3 <= yuan and math.sqrt(2 * 1) == math.sqrt(2) > 0)
extra_cups = (yuan - demo_spent) / soy_price
check('示例余钱、增量、乘积及支付验算', all(fragment in compact for fragment in (
    '4-3=1', r'\frac{1}{2}=0.5', r'2\times1=2', r'2\times1.5=3',
)) and yuan - demo_spent == 1 and extra_cups == f('0.5')
      and 2 * 1 == 2 < 2 * (1 + extra_cups) == 3
      and demo_spent + soy_price * extra_cups == yuan)

check('一般余钱论证公式齐全', all(fragment in compact for fragment in (
    'r=4-(0.5x+2y)>0', paid_equation,
    r'x\left(y+\frac{r}{2}\right)=xy+\frac{xr}{2}>xy', '0.5x+2y=4',
)))
quantity_grid = [f(i, 8) for i in range(65)]
leftover_cases = [(x, y) for x in quantity_grid for y in quantity_grid if x > 0 and y > 0
                  and bun_price * x + soy_price * y < yuan]
improvements = []
for x, y in leftover_cases:
    money_left = yuan - (bun_price * x + soy_price * y)
    more_cups = money_left / soy_price
    new_product = x * (y + more_cups)
    improvements.append(more_cups > 0 and soy_price * more_cups == money_left
                        and bun_price * x + soy_price * (y + more_cups) == yuan
                        and new_product == x * y + x * more_cups > x * y
                        and math.sqrt(new_product) > math.sqrt(x * y))
check('留钱的任意两项正买法可严格改进（有理数网格）', improvements and all(improvements))

check('支出范围、还原、回验、乘积各有算式', all(fragment in compact for fragment in (
    r'0\lew\le4', r'x=\frac{w}{0.5}=2w', r'y=\frac{4-w}{2}',
    '0.5x+2y=w+(4-w)=4', r'xy=2w\times\frac{4-w}{2}=w(4-w)', r'效用为\(\sqrt{xy}\)',
)))


def quantities(spend, first_price, second_price, total_budget):
    return spend / first_price, (total_budget - spend) / second_price


demo_grid = [f(i, 40) for i in range(-1, 162)]
spending_checks = []
for w in demo_grid:
    x, y = quantities(w, bun_price, soy_price, yuan)
    spending_checks.append(x == 2 * w and bun_price * x == w and soy_price * y == yuan - w
                           and bun_price * x + soy_price * y == yuan
                           and (x >= 0 and y >= 0) == (0 <= w <= yuan)
                           and (x > 0 and y > 0) == (0 < w < yuan)
                           and x * y == w * (yuan - w))
check('支出和购买量互相还原，乘积公式与两端覆盖均成立（有理数网格）', all(spending_checks)
      and quantities(f(0), bun_price, soy_price, yuan) == (0, 2)
      and quantities(yuan, bun_price, soy_price, yuan) == (8, 0)
      and all(w * (yuan - w) == 0 for w in (f(0), yuan)))
check('自测可答且正文只给题', quantities(f(3), bun_price, soy_price, yuan) == (6, f('0.5'))
      and all(term in teacher.split('### 自测')[1] for term in ('每个0.5元', '每杯2元', '花完4元', '包子花3元'))
      and not re.search(r'6个|0\.5杯', teacher.split('### 自测')[1]))

answer = re.sub(r'\s+', '', current['teacherAnswer'])
next_teacher = re.sub(r'\s+', '', rounds[2]['teacherText'])
expected_polynomial = 'ts=40w(1-w)'
task = next(task for task in read_json(ROOT / REGISTRY)['learningTasks']
            if task['taskId'] == 'GUIDED:R5-FIRST:A2#ROUND')
criterion = re.sub(r'\s+', '', task['outputs'][0]['teacherCriterion'])
check('原登记仍是一份三项内容，核答要求以蛋糕支出表示乘积',
      task['outputKeys'] == ['GUIDED:R5-FIRST:A2#ROUND:batch'] and len(task['outputs']) == 1
      and task['outputs'][0]['key'] == task['outputKeys'][0]
      and task['outputs'][0]['required'] == '连着写出“最优为什么不能留钱→两种数量怎样由w表示→现在要比较哪个式子”。'
      and all(fragment in criterion for fragment in (r'0\lew\le1', 't=10w', 's=4(1-w)', expected_polynomial)))
check('原核答已要求正确的范围，本轮输出到比较式为止',
      all(fragment in answer for fragment in ('0.1t+0.25s=1', r'0&\lew\le1', 't&=10w',
                                              's=4(1-w)', expected_polynomial, '注明支出变量的取值范围'))
      and all(fragment in next_teacher for fragment in ('t=10w', 's=4(1-w)', expected_polynomial)))
next_answer = re.sub(r'\s+', '', rounds[2]['teacherAnswer'])
check('A3实际用本段乘积求全范围上界和达到者，再还原数量及原效用',
      '比较这个乘积' in next_teacher and '本轮尚未比较全部' in answer
      and all(fragment in next_answer for fragment in (
          expected_polynomial.replace('ts=', 'ts&='), r'10-40\left(w-\frac{1}{2}\right)^2\le10',
          r'w=\frac{1}{2}', 't=5,s=2', r'\sqrt{10}',
      )))
check('原答卷可行例独立验算', cake_price * 5 + soda_price * 1 == f('0.75') <= dollars
      and math.sqrt(5 * 1) > 0)
paul_grid = [f(i, 100) for i in range(101)]
paul_checks = []
for w in paul_grid:
    t, s = quantities(w, cake_price, soda_price, dollars)
    paul_checks.append(t == 10 * w and s == 4 * (1 - w) and t * s == 40 * w * (1 - w)
                       and cake_price * t + soda_price * s == dollars
                       and t * s == 10 - 40 * (w - f(1, 2)) ** 2 <= 10)
check('保罗换算、预算、后续原答卷最优独立验算', all(paul_checks)
      and quantities(f(1, 2), cake_price, soda_price, dollars) == (5, 2)
      and math.sqrt(5 * 2) == math.sqrt(10))
check('演示没有代做接手或下一目标', not any(fragment in compact for fragment in
      ('0.75', '10w', '4(1-w)', '40w', r'0\lew\le1', '(5,1)', '各花一半', 'w=2')))

failed = [name for name, passed in results.items() if not passed]
print(json.dumps({
    '结论': '通过' if not failed else '不通过',
    '项数': len(results),
    '正文字符': len(teacher),
    '正文UTF8字节': len(teacher.encode()),
    '接手字符': len(prompt),
    '接手UTF8字节': len(prompt.encode()),
    '正量留钱样本数': len(leftover_cases),
    '失败': failed,
    '明细': results,
}, ensure_ascii=False, indent=2))
sys.exit(bool(failed))
