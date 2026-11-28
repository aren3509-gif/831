"""A3 两组实际价格的支出、购买量、全范围上界与取等核对。"""
from fractions import Fraction as F
from pathlib import Path
import hashlib
import json
import math
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
FILE = '资料/教学备课/R5完整复验/首课逐轮发送投影.json'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def text_only(text):
    return text.replace(r'\(', '').replace(r'\)', '').replace('$', '')


def main():
    ops = read(HERE / 'patch.json')['ops']
    row = read(ROOT / FILE)['rounds'][2]
    q = read(ROOT / '资料/教学备课/首段/净题面/尼克尔森4.1a.json')['fullQuestion']
    body = ops[0]['value']
    checks = {}

    def test(name, result):
        checks[name] = bool(result)

    test('唯一字段', len(ops) == 1 and ops[0]['op'] == 'rewrite' and
         ops[0]['pointer'] == '/rounds/2/teacherText' and ops[0]['file'] == FILE)
    test('长度', len(body) <= 2490)
    original = body.split('### 原题与条件\n\n')[1].split('\n\n这里仍')[0]
    test('净题两段逐字', text_only(original) == '\n\n'.join(text_only(p['text']) for p in q if p['type'] == 'p'))
    blocks = re.split(r'(?m)^(?=### )', body)
    test('八块', len(blocks) == 8)
    first = ''.join(blocks[:2])
    before = ''.join(blocks[:6]) + row['studentPrompt']
    summary = ''.join(blocks[6:])
    def sha(text):
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    test('018已过整条含尾部逐字', sha(first) == '86fdfd6b64e009355d1b6740b6b8c97dd8fd47bac346a07e060b281e2d0e333e')
    test('原接手逐字', sha(row['studentPrompt']) == '71a490278565af9d99e1ee610a2c7a40f626505df6cb538f6d69139ab13595fe')
    test('规范答卷逐字', sha(row['teacherAnswer']) == '52c680c016d53b0f86a85b564a8ebd9202dad8a78e8fdbcf706efe1180ea1cfb')
    figure = read(ROOT / '资料/教学备课/课堂图示实际取用.json')['items'][0]['displayFiles'][0]
    test('图文件与图登记指纹', hashlib.sha256((ROOT / figure['path']).read_bytes()).hexdigest()
         == figure['sha256'] == '704fed0ba8880c98cd04dab832a86f244db8317c97ce3600daf60feba48f7800')
    reg = read(ROOT / '方案/课堂执行/已审课堂活动登记R5.json')
    release = next(m for m in reg['materials'] if m['materialId'] == 'R5-FIRST:A3#ROUND#EXPLAIN::teacher-goal')
    test('本讲解材料只登记此图一次', [(f['path'], f['sha256'], f['releaseStageId'])
         for f in release['figureReleaseInstructions']] == [(figure['path'], figure['sha256'], release['stageId'])])
    test('原图含两轴只在小结自测发一次', re.findall(r'!\[[^\]]*\]\(([^)]+)\)', body) == [figure['path']]
         and '看图，横轴是蛋糕支出' in blocks[7] and '纵轴是蛋糕份数与苏打水杯数的乘积' in blocks[7]
         and figure['path'] in blocks[7])
    test('提交前无图位或借原图及坐标给答案', all(s not in before for s in (
        '![', '看图', '横坐标', '纵坐标', '绿点', '最高点', '0.5美元', '0.50', '各花一半', '对半',
        r'\frac{1}{2}', r'\sqrt{10}', 't=5', 's=2', '5份', '2杯汽水', '2杯苏打水', 'ts=10', r'ts\le10')))
    test('明示原题应交两种上界与全范围理由', all(s in blocks[5] for s in (
        '先写数量乘积', '的上界，再写原效用', '为何对所有付得起的买法都成立')))
    test('上界前范围后取等', body.index(r'0\le w\le12') < body.index(r'xy=6-\frac{(w-6)^2}{6}\le6') < body.index('当且仅当'))
    test('两步分开限定已花完和未花完的范围', '先只比较花完12美元的分法' in blocks[3]
         and '对花完12美元的每种分法' in blocks[3] and '没花完钱也要算在内' in blocks[4]
         and '任一种买零' in blocks[4] and '新乘积至多为6，所以留钱时达不到6' in blocks[4])
    test('小结方法保留缩小范围、重写、取等、回验', all(s in summary for s in (
        '先说明最优一定花完预算', '用一笔支出写出数量乘积', '固定数减一个非负项', '令其中的平方为零',
        '两笔支出各除以单价', '核预算和原效用', '任一种买零只得零分', '仍留钱就还能提高得分', '取等的支出必须在允许范围内')))
    test('核答保罗各项', all(s in row['teacherAnswer'] for s in (
        r'40w(1-w)', r'10-40\left(w-\frac{1}{2}\right)^2', '各花0.5美元',
        't=5,s=2', r'\sqrt{10}', '唯一最优')))
    test('示范两笔支出及数量', all(s in body for s in (
        '包子每个2美元', '豆浆每杯3美元', '共有12美元', r'12-6=6', r'x=\frac{6}{2}=3',
        r'y=\frac{6}{3}=2', r'2\times3+3\times2=12', r'U(3,2)=\sqrt{3\times2}=\sqrt{6}')))
    test('示范两步配方的式子', all(s in body for s in (
        r'w(12-w)=12w-w^2', r'(w-a)^2&=w^2-2aw+a^2', r'-(w-a)^2&=-w^2+2aw-a^2', r'+2aw', r'+12w', r'2a=12',
        r'-(w-6)^2=-w^2+12w-36', r'12w-w^2=36-(w-6)^2', r'xy=6-\frac{(w-6)^2}{6}')))
    test('平方恒等式系数', all((w-a)**2 == w*w-2*a*w+a*a and -((w-a)**2) == -w*w+2*a*w-a*a for w in range(-4, 5) for a in range(-3, 4)))
    test('匹配一次项及常数项', 2*6 == 12 and 6**2 == 36 and F(36, 2*3) == 6)

    test('原接手前的块均完整收句', all(
        block.rstrip().endswith(('。', '？', r'\]')) for block in (first, ''.join(blocks[2:4]), ''.join(blocks[4:6]), summary)))
    test('示范上界有零量、留钱严格改善及可行取等', all(fragment in body for fragment in (
        r'xy=0<6', r'x>0', r'y>0', r'r>0', r'x(y+\frac{r}{3})>xy', r'U(x,y)\le\sqrt{6}',
        r'0\le w\le12', r'U(3,2)=\sqrt{3\times2}=\sqrt{6}', '唯一得分最高的买法')))
    test('核答通式还原两套价格与预算', all(fragment in row['teacherAnswer'] for fragment in (
        r'\frac{w(m-w)}{pq}', r'\frac{m^2}{4pq}', r'\frac{\left(w-\frac{m}{2}\right)^2}{pq}')))
    sample_count = 0
    for name, p, price2, money, x_best, y_best, best in [
        ('示范', F(2), F(3), F(12), 3, 2, 6),
        ('保罗', F(1, 10), F(1, 4), F(1), 5, 2, 10),
    ]:
        half = money/2
        test(name+'最优支出与数量', p*x_best == price2*y_best == half and x_best*y_best == best)
        test(name+'费用与原效用', p*x_best + price2*y_best == money and
             math.sqrt(x_best*y_best) == math.sqrt(best))
        results = {k: True for k in ('含两端的数量式', '数量乘积及配方', '平方非负与取等',
                   '全部可行数量的上界', '留钱改善及新预算', '唯一达到者', '零量两端')}
        achievers = []
        for i in range(49):
            w = money*F(i, 48)
            x = w/p
            full_y = (money-w)/price2
            results['含两端的数量式'] &= x >= 0 and full_y >= 0 and p*x+price2*full_y == money
            if name == '保罗':
                results['含两端的数量式'] &= x == 10*w and full_y == 4*(1-w)
            results['数量乘积及配方'] &= x*full_y == w*(money-w)/(p*price2) == best-(w-half)**2/(p*price2)
            results['平方非负与取等'] &= x*full_y <= best and ((x*full_y == best) == (w == half))
            if i in (0, 48):
                results['零量两端'] &= x*full_y == 0
            for j in range(49-i):
                y = money*F(j, 48)/price2
                product = x*y
                surplus = money-p*x-price2*y
                results['全部可行数量的上界'] &= surplus >= 0 and 0 <= product <= best
                if x*y > 0 and surplus > 0:
                    more_y = y+surplus/price2
                    results['留钱改善及新预算'] &= p*x+price2*more_y == money and product < x*more_y <= best
                if product == best:
                    achievers.append((x, y))
                sample_count += 1
        results['唯一达到者'] = achievers == [(x_best, y_best)]
        for key, value in results.items():
            test(name+key, value)
    failed = [key for key, ok in checks.items() if not ok]
    print(json.dumps({'项数': len(checks), '购买组合': sample_count, '正文字符': len(body),
                      '未过': failed}, ensure_ascii=False))
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
