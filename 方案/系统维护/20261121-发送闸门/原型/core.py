"""闸门文本检查原型（施工时并入 发送闸门.py）。"""
import re, unicodedata

MATH = re.compile(r'\\\((.*?)\\\)|\\\[(.*?)\\\]|\$\$(.*?)\$\$|(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)', re.S)
IMAGE = re.compile(r'!\[([^\]]*)\]\(([^)]*)\)')
HEAD = re.compile(r'^(#{1,6})\s*(.*)$', re.M)


def segments(text):
    """返回 [(kind, start, end, content)]，kind: prose / inline / display / image。"""
    out = []
    marks = []
    for m in IMAGE.finditer(text):
        marks.append((m.start(), m.end(), 'image', m.group(2)))
    taken = [(a, b) for a, b, _, _ in marks]
    for m in MATH.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        disp = m.group(2) is not None or m.group(3) is not None
        tex = next(g for g in m.groups() if g is not None)
        marks.append((m.start(), m.end(), 'display' if disp else 'inline', tex))
    marks.sort()
    pos = 0
    for a, b, k, c in marks:
        if a > pos:
            out.append(('prose', pos, a, text[pos:a]))
        out.append((k, a, b, c))
        pos = b
    if pos < len(text):
        out.append(('prose', pos, len(text), text[pos:]))
    return out


def prose(text):
    """数学式和图片替换为空格后的正文（保持位置）。"""
    buf = list(text)
    for k, a, b, c in segments(text):
        if k != 'prose':
            buf[a:b] = ' ' * (b - a)
    return ''.join(buf)


def maths(text):
    return [(k, c) for k, a, b, c in segments(text) if k in ('inline', 'display')]


def blocks(text):
    """按“### ”切块；第一个三级标题之前（含二级标题）为段首块。"""
    parts = re.split(r'(?m)^(?=### )', text)
    return [p for p in parts if p.strip()]


def excerpt(text, i, n=30):
    return text[max(0, i - n): i + n].replace('\n', '⏎')


BACKSTAGE = ['jsonPointer', 'sourceRefs', '运行账', '准入', '候选稿', '教师备注', '主控', '非作者', '装入', '作者重算',
             '原配方', '安全自编', '安全题', '保护卷', '净题', '登记', '哈希', '验收', '脚本', '后台', '冻结版本', '输出键',
             '计划分钟', '实际时钟', '已审', '备课', '教师用', '核稿', '本宿主']
VERSION = re.compile(r'(?<![A-Za-z])R(?:[5-9]|1[0-3])(?![0-9])')
UNISUP = re.compile(r'[⁰-₟ᴬ-ᵪ¹²³]')
NAKED = re.compile(r'√|\bsqrt\s*\(|\bexp\s*[\[(]|\^')
GARBLE = re.compile(r'�|锟斤拷|烫烫|Ã.|â€|TODO|\?\?\?|？？？|【待')
SLOGAN = re.compile(r'交付清单[，,、]?\s*不是解题顺序|不是解题顺序')
BANNED = ['上次', '补充一下', '前面讲过', '原来那句改成', '第1天续']
LATIN = re.compile(r'[A-Za-z]{1,}')


def check_text(text, whitelist_latin=(), original_sentences=()):
    """F01—F10、F13、F14 的纯文本检查。返回 [(编号, 说明, 摘录)]。"""
    hits = []
    p = prose(text)
    for m in re.finditer(r'\*', p):
        hits.append(('F01', '数学式外出现星号', excerpt(text, m.start())))
    for w in BACKSTAGE:
        for m in re.finditer(re.escape(w), p):
            hits.append(('F02', '后台用语：' + w, excerpt(text, m.start())))
    for m in VERSION.finditer(p):
        hits.append(('F02', '版本号', excerpt(text, m.start())))
    for k, c in maths(text):
        if '/' in c:
            hits.append(('F03', '数学式内斜线', c[:60]))
    for m in re.finditer(r'/', p):
        hits.append(('F03', '正文斜线', excerpt(text, m.start())))
    for m in UNISUP.finditer(text):
        hits.append(('F04', 'Unicode上下标', excerpt(text, m.start())))
    for m in NAKED.finditer(p):
        hits.append(('F05', '裸写公式', excerpt(text, m.start())))
    for m in re.finditer(r'`', text):
        hits.append(('F06', '代码格式', excerpt(text, m.start())))
    lines = text.split('\n')
    for i, ln in enumerate(lines):
        if HEAD.match(ln):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines) or HEAD.match(lines[j]):
                hits.append(('F07', '空小节', ln[:40]))
    for m in SLOGAN.finditer(p):
        hits.append(('F08', '套话', excerpt(text, m.start())))
    for m in LATIN.finditer(p):
        w = m.group()
        if w in whitelist_latin:
            continue
        hits.append(('F09', '英文：' + w, excerpt(text, m.start())))
    for m in GARBLE.finditer(text):
        hits.append(('F10', '乱码或草稿字符', excerpt(text, m.start())))
    for w in BANNED:
        for m in re.finditer(re.escape(w), p):
            hits.append(('F13', '禁写：' + w, excerpt(text, m.start())))
    for m in HEAD.finditer(text):
        if m.group(2).strip().startswith('为什么'):
            hits.append(('F14', '标题用为什么', m.group(0)[:40]))
    return hits


OPEN_BLOCKS = ['今天要拿下的考试任务', '从题目倒推的主线', '每部分为什么学', '今天要交的东西']


def check_opening(text, day):
    hits = []
    lines = [l for l in text.split('\n')]
    first = next((l for l in lines if l.strip()), '')
    if not re.fullmatch(r'【第%d天：[^【】]{2,40}】' % day, first.strip()):
        hits.append(('F15', '首行须为“【第N天：一句话】”', first[:40]))
    pos = []
    for b in OPEN_BLOCKS:
        idx = [i for i, l in enumerate(lines) if l.strip() == b]
        if len(idx) != 1:
            hits.append(('F15', '节名须逐字出现一次：' + b, ''))
        else:
            pos.append(idx[0])
    if len(pos) == 4 and pos != sorted(pos):
        hits.append(('F15', '四块顺序不对', ''))
    if len(pos) == 4:
        heads = set(OPEN_BLOCKS)
        extra = [l for l in lines[1:pos[0]] if l.strip()]
        if extra:
            hits.append(('F15', '首行与第一块之间有多余内容', extra[0][:40]))
        main = '\n'.join(lines[pos[1]:pos[2]])
        if not re.search(r'所以今天按这个顺序学：①', main):
            hits.append(('F15', '学习顺序须写“所以今天按这个顺序学：①……”', ''))
        why = [l for l in lines[pos[2] + 1:pos[3]] if l.strip()]
        if not why:
            hits.append(('F15', '每部分为什么学为空', ''))
        for l in why:
            if not re.match(r'^- [①-⑳]', l.strip()):
                hits.append(('F15', '每部分为什么学每条须以“- ①”类编号开头', l[:40]))
            if not re.search(r'学完能在.{1,40}?交出', l):
                hits.append(('F15', '须写到“学完能在……交出……”', l[:50]))
        tail = '\n'.join(lines[pos[3]:])
        if not re.search(r'计划时长：约\s*\d+\s*分钟', tail):
            hits.append(('F15', '缺“计划时长：约××分钟”', ''))
    for w in ['定义', '证明', '答案', '读题要点', '接手题', '上次讲过', '补充一下']:
        if w in prose(text):
            hits.append(('F15', '开场不写：' + w, ''))
    if maths(text) and any('=' in c for k, c in maths(text)):
        hits.append(('F15', '开场不写推导式', ''))
    return hits


USE_VERB = r'(交出|写|求|算|判断|证明|解|列|说明|得出|标出|比较|核)'


def check_lecture_head(text):
    """F16：第一个“### ”之前的段首：标题、用途句、承上句。"""
    hits = []
    head = blocks(text)[0] if blocks(text) else ''
    if head.lstrip().startswith('### '):
        return [('F16', '缺段首（第一个三级标题前没有标题、用途句、承上句）', '')]
    ls = [l.strip() for l in head.split('\n') if l.strip()]
    title = ls[0] if ls else ''
    if not title.startswith('## '):
        hits.append(('F16', '段首第一行须是“## 标题”', title[:30]))
    body = ' '.join(ls[1:])
    sents = re.split(r'(?<=[。！？])', body)
    use = [s for s in sents if s.strip().startswith('这段帮你在')]
    if not use:
        hits.append(('F16', '缺用途句“这段帮你在……”', body[:40]))
    elif not re.search(r'题.*' + USE_VERB, use[0]):
        hits.append(('F16', '用途句须写到哪道题、交出什么', use[0][:50]))
    if not re.search(r'从头讲起|用到|要用|接着|沿用|沿着|用上|接上|上一段|已经得到|前面得到|前一段|刚才得到', body):
        hits.append(('F16', '缺承上句', body[:40]))
    return hits


REASON_WORDS = ['所以', '因为', '可得', '因此', '故', '由于', '于是', '从而', '推出', '得到', '说明', '意味着']
METHOD_WORDS = ['先把', '加到', '代入', '化成', '移项', '两边', '求导', '约掉', '乘以', '除以', '记得', '注意', '应该先', '再把', '用公式']
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'


def check_pure_verdict(body, student_answer, terms=()):
    """F20：纯判定核答。body 为学生可见正文；student_answer 为学生原答文字。"""
    hits = []
    text = body.strip()
    if len(text) > 300:
        hits.append(('F20', '超过300字', ''))
    lines = [l for l in text.split('\n') if l.strip()]
    if not lines or lines[0].strip() != '【核答】':
        hits.append(('F20', '只能有【核答】一节，首行须为“【核答】”', lines[0][:20] if lines else ''))
    if maths(text):
        hits.append(('F20', '不能有公式', ''))
    norm_ans = re.sub(r'\s+', '', student_answer or '')
    for l in lines[1:]:
        m = re.fullmatch(r'([' + CIRCLED + r'])〈(.+?)〉：(对|错|漏)(.*)', l.strip())
        if not m:
            hits.append(('F20', '每行须写成“①〈原答原话〉：对／错／漏”', l[:30]))
            continue
        quote, tail = m.group(2), m.group(4).strip()
        if re.sub(r'\s+', '', quote) not in norm_ans:
            hits.append(('F20', '引号内不是学生原答原话', quote[:20]))
        if tail:
            if tail.startswith('，应为') or tail.startswith('应为'):
                t = tail.lstrip('，')[2:]
                if len(t) > 10:
                    hits.append(('F20', '“应为……”超过10字', tail))
                if any(w in t for w in METHOD_WORDS + REASON_WORDS) or any(w in t for w in terms):
                    hits.append(('F20', '“应为”后夹做法词、推理词或术语', tail))
            else:
                t = tail.lstrip('，：: ')
                if re.sub(r'\s+', '', t) not in norm_ans:
                    hits.append(('F20', '冒号后只能接空、学生原话或“应为……”', tail[:20]))
    for w in REASON_WORDS + METHOD_WORDS:
        if w in text:
            hits.append(('F20', '含推理词或做法词：' + w, ''))
    for w in terms:
        if w in text and w not in norm_ans:
            hits.append(('F20', '含新术语：' + w, ''))
    return hits


ANSWERING_PARTS = ['稍等', '收到', '好的', '请拍照发我', '我看一下照片']


def check_transaction(body, answering, templates):
    """F19：事务。templates 为规则里的模板正则（槽位只许数字、时刻、提交号）。"""
    hits = []
    t = body.strip()
    if len(t) > 150:
        hits.append(('F19', '超过150字', ''))
    if maths(t):
        hits.append(('F19', '含公式', ''))
    if answering:
        rest = re.sub('|'.join(map(re.escape, ANSWERING_PARTS)), '', t)
        rest = re.sub(r'[，。、！,.!\s]', '', rest)
        if rest:
            hits.append(('F19', '学生作答期间事务只许由“稍等”“收到”“好的”“请拍照发我”“我看一下照片”组成', rest[:20]))
        return hits
    sents = [s for s in re.split(r'(?<=[。！？])', t) if s.strip()]
    for s in sents:
        if not any(re.fullmatch(p, s.strip()) for p in templates):
            hits.append(('F19', '不符合任何事务模板', s[:30]))
    return hits
