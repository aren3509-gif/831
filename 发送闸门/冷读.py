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
    '回执写：冷读包SHA256、草稿SHA256、冷读者（稳定号）、冷读会话、逐句（至少3条，每条含原句和学生此时）、'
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


def prior_readers(draft, header, sha):
    """同一天同一阶段其他稿（含改前版本）用过的冷读者，自动收集，不靠写稿人手填。"""
    readers = set()
    stage, day = header.get('阶段', ''), header.get('天', '')
    if not stage:
        return readers
    for other in draft.parent.parent.rglob('*.冷读-*.json'):
        try:
            rv = json.loads(other.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if rv.get('阶段') == stage and str(rv.get('天', '')) == str(day) and rv.get('草稿SHA256') != sha:
            readers.add(name_key(rv.get('冷读者')))
            readers.add(name_key(rv.get('冷读会话')))
    readers.discard('')
    return readers


def packet(draft, header, body, sha, terms, student_words, before=''):
    return {
        '学生此前读过的本段各条': before,
        '发送时点': SEND_TIME.get(header.get('类型', ''), '按课堂顺序发送'),
        '草稿': str(draft.name), '草稿SHA256': sha, '类型': header.get('类型', ''),
        '天': header.get('天', ''), '阶段': header.get('阶段', ''), '正文': body,
        '学生已学': sorted(terms), '学生原话': list(student_words),
        '前轮冷读者': sorted(prior_readers(draft, header, sha)), '作答要求': ANSWER_REQUIREMENT,
    }


def problems(draft, header, body, sha, cold_packet, formal_rows, clause_aligned):
    """返回冷读问题列表。formal_rows 为已核过的正式审查（含审查者、宿主审查号、写稿人）。"""
    if header.get('类型') not in COLD_TYPES:
        return []
    files = receipt_files(draft)
    current = []
    for f in files:
        try:
            rv = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return [f.name + '：冷读回执不是有效 JSON']
        if rv.get('草稿SHA256') == sha:
            current.append((f, rv))
    if len(current) != 1:
        return ['冷读：当前稿须恰有一份冷读回执（现有 %d 份）；改稿后须换新冷读者重读' % len(current)]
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
