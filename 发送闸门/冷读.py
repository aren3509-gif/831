"""冷读关卡：正式审查前，由不读规则文件的第三方按学生此时的知识逐句读一遍。

来源：数学二第3天第17条十二版讲解反复出现“先用后讲、题目先问的放到后面、同一结论反复交代”，
正式审查都判过，学生仍看不懂。冷读只回答“学生读到这里在做什么、能不能看懂”，与规则审查分开。
闸门生成冷读包（正文、学生已学术语、学生本段原话、前轮冷读者），冷读回执绑定冷读包摘要。
"""
import hashlib
import json
import re

COLD_TYPES = ('开场', '续段开场', '讲解', '重讲', '专练', '补救', '答疑', '核答反馈', '小结', '同型框架', '收口')
MIN_LINES = 3
SEND_TIME = {
    '小结': '学生交了本段接手题、教师单发核答之后，学生说“继续”才发',
    '同型框架': '核答之后、学生说“继续”才发',
    '核答反馈': '学生交卷后，针对学生原答单发',
    '收口': '当天最后一项核完后',
    '开场': '当天第一条',
}
PUNCT = re.compile(r'[\s，。、；：！？,.;:!?（）()【】\[\]“”"‘’\'《》<>—\-…·]+')

ANSWER_REQUIREMENT = (
    '你只拿到这份冷读包，不读任何规则文件。按“学生已学”、“学生此前读过的本段各条”、“发送时点”和“学生原话”设想学生此刻的知识，'
    '从头逐句读正文：每读一句写下学生此时在做什么、能否看懂、卡在哪个没学过或没交代的词。'
    '对照“学生原话”逐条判断学生说过的问题会不会再出现。'
    '把会让学生看不懂或再犯原问题的地方列进“必须改”，可改可不改的列进“可改”。'
    '回执照抄冷读包SHA256、草稿SHA256、天、阶段和整个“冷读轮”对象，并写冷读者（稳定号）、冷读会话、逐句（至少3条，每条含原句和学生此时）、'
    '必须改（列表）、可改（列表）、结论（必须改为空才写过）。')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def name_key(value):
    """把“claude-cold-0003（子代理）”“claude-cold-0003 会话”归成同一键，防止换写法冒充新人。"""
    text = re.sub(r'[（(][^）)]*[）)]', '', str(value or ''))
    text = re.sub(r'(独立)?(子代理|会话|审查者|冷读者|运行)', '', text)
    return re.sub(r'[\s:：,，、]+', '', text).lower()


def plain(text):
    return PUNCT.sub('', text or '')


def receipt_files(draft):
    return sorted(draft.parent.glob(draft.stem + '.冷读-*.json'))


# 试点回执没有填天。第01天的《备课来源》及《接续说明》共同证实这一包的归属。
# 固定归档稿与原包的指纹，备课重生后仍能认回；其他缺天的回执不据阶段名推断。
UNDATED_ARCHIVE = {
    ('R5-FIRST:A1#TEACH', '5bdf8b59575a1a74f0b8a673c2ff11261c001fbccf09f70dbf7c2366c3fcf4f7',
     '8d4e6a7a7ec19f5e8381f9a1373839fe8f54d2619bc40396b0713706013ce2aa'): '1',
}


def source_days(sources, stage):
    """按备课来源中的日号、文件名、阶段、稿件指纹识别缺天旧稿；同稿归属多天则无法判定。"""
    days = {}
    for path, raw in sources:
        folder = re.fullmatch(r'第(\d+)天', path.parent.name)
        if not folder:
            continue
        source = json.loads(raw.decode('utf-8'))
        day = str(int(folder.group(1)))
        if str(source.get('day')) != day:
            continue
        for row in source.get('items', []):
            if row.get('stage') == stage:
                days.setdefault((row['file'], row['draft']), set()).add(day)
    return days


def stage_receipts(draft, header, archive, prep, tracked, tracked_sources):
    stage, day = header.get('阶段', ''), str(header.get('天', ''))

    def matching(rows, sources, known_bytes=()):
        origins = None
        for other, raw in rows:
            if raw in known_bytes:
                continue
            try:
                rv = json.loads(raw.decode('utf-8'))
            except ValueError:
                continue
            if not isinstance(rv, dict) or rv.get('阶段', '') != stage:
                continue
            receipt_day = str(rv.get('天', ''))
            if not receipt_day:
                sha = str(rv.get('草稿SHA256'))
                receipt_day = UNDATED_ARCHIVE.get((stage, sha, str(rv.get('冷读包SHA256'))), '')
                if not receipt_day and prep is not None:
                    if origins is None:
                        origins = source_days(sources, stage)
                    name = other.name.split('.冷读-', 1)[0] + '.md'
                    days = origins.get((name, sha), set())
                    if len(days) == 1:
                        receipt_day, = days
            yield raw, rv, receipt_day

    def working_receipts():
        files = set(receipt_files(draft))
        if stage:
            files.update(draft.parent.parent.rglob('*.冷读-*.json'))
            if archive is not None:
                files.update(archive.rglob('*.冷读-*.json'))
        for other in sorted(files):
            try:
                yield other, other.read_bytes()
            except OSError:
                continue

    sources = () if prep is None else ((p, p.read_bytes()) for p in prep.glob('第*天/备课来源.json'))
    # Git 前像补入历史；现场移走或改写不抹掉前轮，原字节另存不改变名单及轮号。
    known_bytes = set()
    for raw, rv, receipt_day in matching(tracked, tracked_sources):
        if receipt_day:
            known_bytes.add(raw)
        if receipt_day == day:
            yield rv
    for _, rv, receipt_day in matching(working_receipts(), sources, known_bytes):
        if receipt_day == day:
            yield rv


def round_key(rv):
    stamp = rv.get('冷读轮')
    if not isinstance(stamp, dict):
        return None
    number = stamp.get('序号')
    keys = ['阶段草稿SHA256', '前轮名单SHA256']
    if '前轮名单SHA256' not in stamp:  # 初版轮号仍计入历史
        keys.pop()
    if type(number) is not int or number < 1 or set(stamp) != {'序号', *keys}:
        return None
    values = [stamp[k] for k in keys]
    if all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v) for v in values):
        return (number, *values)
    return None


def packet_content(draft, header, body, sha, terms, before):
    words = header.get('学生原话', [])
    return {
        '学生此前读过的本段各条': before,
        '发送时点': SEND_TIME.get(header.get('类型', ''), '按课堂顺序发送'),
        '草稿': draft.name, '草稿SHA256': sha, '类型': header.get('类型', ''),
        '天': header.get('天', ''), '阶段': header.get('阶段', ''), '正文': body,
        '学生已学': sorted(terms), '学生原话': [words] if isinstance(words, str) else list(words),
        '作答要求': ANSWER_REQUIREMENT,
    }


def packet(draft, stage_packets, archive=None, prep=None, *, tracked=(), tracked_sources=()):
    content = stage_packets[draft.name]
    stage_sha = digest(stage_packets)
    retained = [(round_key(rv), rv) for rv in stage_receipts(draft, content, archive, prep, tracked, tracked_sources)]
    latest = max((key[0] for key, _ in retained if key), default=0)

    def prior_readers(current):
        return sorted({name_key(rv.get(field)) for key, rv in retained if not key or key != current
                       for field in ('冷读者', '冷读会话')} - {''})

    latest_keys = {key for key, _ in retained if key and key[0] == latest}
    if len(latest_keys) == 1:
        current = next(iter(latest_keys))
        prior = prior_readers(current)
        if current == (latest, stage_sha, digest(prior)):
            return dict(content, 冷读轮=dict(序号=latest, 阶段草稿SHA256=stage_sha, 前轮名单SHA256=current[2]), 前轮冷读者=prior)
    prior = prior_readers(None)
    stamp = dict(序号=latest + 1, 阶段草稿SHA256=stage_sha, 前轮名单SHA256=digest(prior))
    return dict(content, 冷读轮=stamp, 前轮冷读者=prior)


def problems(draft, header, body, sha, cold_packet, formal_rows, clause_aligned):
    """返回冷读问题列表。formal_rows 为已核过的正式审查（含审查者、宿主审查号、写稿人）。"""
    if header.get('类型') not in COLD_TYPES:
        return []
    stamp = round_key(cold_packet)
    if stamp is None:
        return ['冷读包缺有效的当前冷读轮']
    files = receipt_files(draft)
    current = []
    for f in files:
        try:
            rv = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return [f.name + '：冷读回执不是有效 JSON']
        if not isinstance(rv, dict):
            return [f.name + '：冷读回执须为 JSON 对象']
        if rv.get('草稿SHA256') == sha and round_key(rv) == stamp:
            current.append((f, rv))
    if len(current) != 1:
        return ['冷读：当前稿和冷读轮须恰有一份冷读回执（现有 %d 份）；改稿后须换新冷读者重读整段' % len(current)]
    f, rv = current[0]
    out = []
    if rv.get('冷读包SHA256') != digest(cold_packet):
        out.append('冷读回执没有绑定闸门当前生成的冷读包')
    if rv.get('天') != cold_packet['天'] or rv.get('阶段') != cold_packet['阶段']:
        out.append('冷读回执的天或阶段与草稿不符')
    reader, session = name_key(rv.get('冷读者')), name_key(rv.get('冷读会话'))
    if not reader or not session:
        out.append('冷读回执须写冷读者稳定号和冷读会话')
    taken = {name_key(header.get('写稿人')), name_key(header.get('写稿会话'))}
    for row in formal_rows:
        taken |= {name_key(row.get(k)) for k in ('审查者', '审查会话', '宿主审查号', 'principal', 'runId', '写稿人')}
    taken.discard('')
    if reader in taken or session in taken:
        out.append('冷读者或冷读会话与写稿人、正式审查者或其会话相同')
    if reader in set(cold_packet['前轮冷读者']) or session in set(cold_packet['前轮冷读者']):
        out.append('冷读者在本阶段前轮已读过，改稿后须换新冷读者')
    lines = rv.get('逐句')
    seen = set()
    good = 0
    if isinstance(lines, list):
        for item in lines:
            if not isinstance(item, dict):
                continue
            quote, state = item.get('原句', ''), item.get('学生此时', '')
            key = plain(quote)
            if len(key) >= 6 and key not in seen and clause_aligned(quote, body) and len(plain(state)) >= 6:
                seen.add(key)
                good += 1
    if good < MIN_LINES:
        out.append('冷读逐句须至少%d条不同的正文原句，并写出学生此时在做什么' % MIN_LINES)
    if rv.get('必须改') != []:
        out.append('冷读“必须改”不为空，须改稿后换新冷读者重读')
    if rv.get('结论') != '过':
        out.append('冷读结论须为过')
    return [f.name + '：' + x for x in out]
