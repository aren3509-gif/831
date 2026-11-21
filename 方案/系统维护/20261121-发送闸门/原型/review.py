"""审查记录核验原型（F26）。"""
import hashlib, re

FORBID_ID = ('作者', '自审', '写稿人本人')
WAYS = ('子代理', '独立会话', '另一端')


def norm(s):
    return re.sub(r'\s+', '', s or '')


def clause_aligned(quote, body):
    """引用须在正文中找到，且起止落在句或分句边界（标点、换行、节标题之后）。"""
    q = (quote or '').strip()
    if len(norm(q)) < 6:
        return False
    i = body.find(q)
    if i < 0:
        return False
    bounds = set('。！？；，、：\n）)】]')
    start_ok = i == 0 or body[i - 1] in bounds or body[i - 1] == ' ' or body[i - 1] == '#'
    j = i + len(q)
    end_ok = j == len(body) or q[-1] in '。！？；，：）)】' or body[j] in bounds
    return start_ok and end_ok


def anchor_text(body, sections, anchor):
    if anchor == '全文':
        return body
    return '\n'.join(t for name, t in sections if anchor in name)


def validate(rv, body, digest, packet, side_expected, pool_len, canary_truth):
    """rv：审查记录 dict；packet：{'items':[{id,anchor,na}], 'points':[{id,text,tokens}], 'canaries':[cid,cid]}；
    sections：[(节名, 文本)]；canary_truth：{cid: {'bad':bool,'target':编号,'len':n,'fp':sha}}。返回问题列表。"""
    p = []
    w, r = rv.get('写稿人', ''), rv.get('审查者', '')
    if not w or not r or norm(w) == norm(r) or any(x in r for x in FORBID_ID):
        p.append('写稿人与审查者须不同，审查者不能写作者或自审')
    if rv.get('独立方式') not in WAYS:
        p.append('独立方式须为：' + '、'.join(WAYS))
    if rv.get('审查端') != side_expected:
        p.append('审查端须为' + side_expected)
    if rv.get('草稿SHA256') != digest:
        p.append('草稿在审查后改过或审查对象不符')
    if rv.get('考核池长度') != pool_len:
        p.append('考核池长度不符')
    items = {x['id']: x for x in packet['items']}
    ans = rv.get('逐项') or {}
    if set(ans) != set(items):
        p.append('逐项须恰好回答全部审查问题')
    quotes = []
    for qid, x in items.items():
        a = ans.get(qid) or {}
        v = a.get('判')
        if v not in ('过', '不过', '不适用'):
            p.append(qid + '：判须为过／不过／不适用'); continue
        if v == '不适用':
            if not x['na'] or len(norm(a.get('理由'))) < 8:
                p.append(qid + '：此项不可判不适用或理由不足')
            continue
        if v == '过':
            q = a.get('引用', '')
            scope = anchor_text(body, packet['sections'], x['anchor'])
            if not clause_aligned(q, body) or q.strip() not in scope:
                p.append(qid + '：引用须是锚节“' + x['anchor'] + '”内按句或分句截取的原文')
            quotes.append(norm(q))
        if v == '不过' and len(norm(a.get('问题'))) < 6:
            p.append(qid + '：判不过须写问题')
    if quotes and len(set(quotes)) < len(quotes):
        p.append('同一引用用于多项')
    pts = {x['id']: x for x in packet['points']}
    pa = rv.get('逐处') or {}
    if set(pa) != set(pts):
        p.append('逐处须恰好回答全部检查点')
    seen = set()
    for pid, x in pts.items():
        a = pa.get(pid) or {}
        if a.get('判') not in ('过', '不过'):
            p.append(pid + '：判须为过或不过'); continue
        basis = a.get('依据', '')
        if not any(t and t in basis for t in x['tokens']):
            p.append(pid + '：依据须含这一处原文的具体内容')
        nb = norm(basis)
        if nb in seen:
            p.append(pid + '：依据与其他处相同')
        seen.add(nb)
    ca = rv.get('考核') or {}
    if set(ca) != set(packet['canaries']):
        p.append('考核须回答抽到的两段')
    for cid in packet['canaries']:
        t, a = canary_truth[cid], ca.get(cid) or {}
        if t['bad']:
            if a.get('判') != '不过':
                p.append('考核' + cid + '判错'); continue
            quote = a.get('错处原文', '')
            n = t['len']
            hit = any(hashlib.sha256(quote[i:i + n].encode()).hexdigest() == t['fp'] for i in range(0, max(0, len(quote) - n) + 1))
            ids = a.get('违反条文') or []
            if not hit:
                p.append('考核' + cid + '未引出真实错处')
            if not ids or len(ids) > 8 or t['target'] not in ids:
                p.append('考核' + cid + '违反条文须含所针对条文且不超过8个')
        elif a.get('判') != '过':
            p.append('考核' + cid + '判错')
    return p
