"""初始对照：把全部监控条目挂到 F／Q／流程（施工工具，不进仓库）。用法：python3 build_mapping.py 仓库根"""
import importlib.util, json, re, sys, datetime
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location('gate', root / '发送闸门.py'); g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
R = g.rules()
items = g.current_items(refresh=True)
NOW = datetime.datetime.now(g.BJ).isoformat(timespec='seconds')

NONMSG = [
 (r'授课权|持有端|协作同步|git|提交|推送|push|save|--release|锁|接管', '授课权、保存与推送'),
 (r'装入|安装|admit|apply|verify|回放|基线|manifest|清单哈希|准入签名|一键改稿|补丁|R12装入|维护流程|差分审查|回执', '维护装入与核验'),
 (r'模型|推理档|强度|Astra|Sol|Opus|Sonnet|Haiku|Max|Ultra|Codex|额度', '模型与额度'),
 (r'运行账|可信事务|clock-|occupiedClock|计时|分钟|占用|停表|短休|公共池|钱包|预算池', '运行账事务与计时'),
 (r'\.json|\.py|\.md|jsonPointer|sha256|SHA256|哈希|路径|ID|identity|版本号', '文件、路径与标识'),
 (r'保持|迁移|限时|复验|证据|掌握|独立基线|自然日', '学习证据判定'),
 (r'交接|日结|复盘|七项指令|改进闭环|卡点表登记', '交接与日结流程'),
]
MSG = [
 (r'开场|开场白|今日开场', ['F15', 'Q-E01']),
 (r'段首|用途句|承上', ['F16', 'Q-A01']),
 (r'题目与假设|照录|题面|原问|交齐|关键词', ['Q-A02']),
 (r'思路|逻辑链|箭头', ['Q-A03']),
 (r'步骤|第一笔|每个“所以”|条件写全|求导|代回|核前提', ['Q-A04', 'Q-P01']),
 (r'接手|交回|跟写|自足', ['Q-A05']),
 (r'规范答卷|规范答案|考场版|阅卷提示|当且仅当|取等', ['F18', 'Q-A06']),
 (r'小结|小总结|同型框架', ['Q-A07']),
 (r'段尾|进度|自测', ['Q-A08']),
 (r'甲型|乙型|丙型|段型|净题|独立作答|提示', ['Q-A09', 'F17']),
 (r'排版|留白|横线分式|斜线|星号|加粗|英文|中文|代码|定界符|上下标|乱码|后台|版本号|空小节|套话', ['F01', 'F02', 'F03', 'F05', 'F06', 'F09', 'Q-A10']),
 (r'图|看图|横轴|纵轴', ['F12', 'Q-B-H']),
 (r'方法|主干方法|拉格朗日|配方法|不等式法|巧法', ['Q-M01']),
 (r'核答|得分率|丢分|原稿|冻结|交卷', ['Q-K01', 'F27']),
 (r'宽度|横向|手机宽|溢出', ['F11']),
 (r'事务|稍等', ['F19']),
 (r'新要求', ['F22', 'Q-R01']),
]
APPX = {'## 附录A': ['Q-A01', 'Q-A09'], '## 附录B': ['Q-B-A'], '## 附录D': ['F01', 'F02', 'F03', 'F04', 'F05', 'F06', 'F07', 'F08', 'F09', 'F10', 'F11'],
        '## 附录E': ['F15', 'Q-E01']}
BLETTER = {c: 'Q-B-' + c for c in 'ABCDEFGHIJK'}


def classify(it):
    f, t, sec = it['file'], it['text'], it['section']
    if it.get('rowId'):
        if f.endswith('卡点逐条关联与预防.json'):
            return ['Q-L01'], '卡点按本消息命中筛入审查包'
        row = json.loads(t)
        dim = row.get('dimension') or ''
        if dim in ('预算/训练/证据/恢复', '开课与历史', '定位与目标', '题源身份', '保护卷', '保持安排', '迁移安排', '完整首做身份'):
            return ['流程'], '非消息层：' + dim + '（预算、证据身份与课程安排，不进学生消息正文）'
        return (['Q-T01'] if f.endswith('教师问题与预防表.json') else ['Q-S01']), '三表消息层条目，审查包常驻'
    if f.endswith('第14轮执行指令原文.md'):
        base = next((v for k, v in APPX.items() if sec.startswith(k)), ['Q-C01'])
        if sec.startswith('## 附录B'):
            m = re.match(r'^\|\s*([A-K])\s*\|', t)
            base = [BLETTER[m.group(1)]] if m else ['Q-B-A']
        extra = [c for pat, cs in MSG for c in cs if re.search(pat, t)]
        return sorted(set(base + extra)), '第14轮附录条文'
    if f.endswith('课堂发送前核对.md'):
        extra = [c for pat, cs in MSG for c in cs if re.search(pat, t)]
        return sorted(set(['Q-C01'] + extra)), '课堂发送前核对'
    if f.endswith('第13轮提分规则.md') or f.endswith('第13轮开头练与周限时练执行.md'):
        return sorted(set(['Q-P01'] + [c for pat, cs in MSG for c in cs if re.search(pat, t)])), '提分规则'
    if f.endswith('831讲课框架.md'):
        extra = [c for pat, cs in MSG for c in cs if re.search(pat, t)]
        return sorted(set(extra or ['Q-A10'])), '讲课框架'
    if f == '发送闸门/说明.md':
        return ['流程'], '非消息层：闸门自身用法'
    for pat, why in NONMSG:
        if re.search(pat, t) and not re.search(r'讲|学生看|发给学生|学生正文|课堂消息', t):
            return ['流程'], '非消息层：' + why
    extra = [c for pat, cs in MSG for c in cs if re.search(pat, t)]
    if extra:
        return sorted(set(extra + ['Q-G01'])), '现行规则中的教学与发送条文'
    if f.endswith('.json') and len(t) < 40:
        return ['流程'], '非消息层：配置标识值'
    return ['Q-G01'], '其他现行规则：按本消息命中筛入审查包'


rows = []
for it in items:
    checks, why = classify(it)
    rows.append(dict(id=it['id'], file=it['file'], section=it['section'], fp=it['fp'], 原文=it['text'], 检查=checks, 理由=why,
                     冲突处置={'初始对照': '施工方案第八节已统一现有冲突（C01—C11）'}, 确认人='Claude施工', 时间=NOW, 复核='待GPT复核'))
for k, fp in g.section_fps().items():
    rows.append(dict(id='SEC:' + k, fp=fp, 确认人='Claude施工', 时间=NOW))
out = root / '发送闸门/追加/对照确认.json'
out.write_text(json.dumps(dict(items=rows), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
import collections
c = collections.Counter(x for r in rows if 'fp' in r and '检查' in r for x in r['检查'])
print(len(rows), c.most_common(40))
