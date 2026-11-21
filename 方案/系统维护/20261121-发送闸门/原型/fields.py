"""按《实际发布字段抽取.py》同一规则，取单个材料的实际发出字段（有序）。只读。"""
import hashlib, json
from pathlib import Path
EX = '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py'
def _consts(root):
    src = (root / EX).read_text(encoding='utf-8')
    ns = {}
    head = src.split('def sha(')[0]
    exec(compile(head, EX, 'exec'), ns)
    return ns['STUDENT_KEYS'], ns['TEACHER_KEYS'], ns['META_KEYS']
def vsha(x):
    return hashlib.sha256((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'))).encode()).hexdigest()
def esc(k): return str(k).replace('~', '~0').replace('/', '~1')
def at(x, p):
    for k in p.split('/')[1:] if p else []:
        k = k.replace('~1', '/').replace('~0', '~'); x = x[int(k)] if isinstance(x, list) else x[k]
    return x
def material_fields(root, m, cache=None):
    root = Path(root); cache = {} if cache is None else cache
    SK, TK, MK = _consts(root)
    out = []; errors = []
    def load(f):
        if f not in cache: cache[f] = json.loads((root / f).read_bytes().decode('utf-8-sig'))
        return cache[f]
    def leaf(x, p, f, ch):
        out.append(dict(file=f, pointer=p, channel=ch, valueSHA256=vsha(x), text=x))
    def collect(x, p, f, ch, selected=False):
        if isinstance(x, str):
            if selected: leaf(x, p, f, ch)
            return
        if isinstance(x, list):
            for i, v in enumerate(x): collect(v, p + '/' + str(i), f, ch, selected)
            return
        if not isinstance(x, dict) or x.get('sendToStudent') is False: return
        keys = SK if m['audience'] == 'student' else TK
        for k, v in x.items():
            q = p + '/' + esc(k)
            if isinstance(v, dict) and v.get('sendToStudent') is False: continue
            if 'histor' in k.lower() or k in MK or (m['audience'] == 'teacher' and k in {'givenConditions', 'scopeConditions'}): continue
            if k == 'R12ReadingGuide' and not (m.get('requiresFrozenDraft') or m.get('requiresAllFrozenDrafts')): continue
            if k in keys or (k == 'R12ReadingGuide' and m.get('audience') == 'teacher'): collect(v, q, f, ch, True)
            elif isinstance(v, (dict, list)): errors.append(('unknown-container', f, q))
    def project(x, p, sel, f, ch):
        if isinstance(x, list):
            for i, v in enumerate(x): project(v, p + '/' + str(i), sel, f, ch)
        elif isinstance(x, dict):
            missing = [k for k in sel if k not in x]; present = [k for k in sel if k in x]
            if not missing:
                for k in sel: collect(x[k], p + '/' + esc(k), f, ch, True)
            elif not present and isinstance(x.get('studentPromptForDelivery'), str) and 'studentPromptForDelivery' in x.get('sendRule', ''):
                collect(x['studentPromptForDelivery'], p + '/studentPromptForDelivery', f, ch, True)
            else: errors.append(('projection-missing', f, p))
        elif isinstance(x, str): collect(x, p, f, ch, True)
        else: errors.append(('projection-scalar', f, p))
    role = m.get('role', '')
    if m.get('audience') == 'teacher' and (any(t in role for t in ['locate', 'inspect', 'freeze', 'response']) or role == 'prior-draft-summary'):
        return [], []
    kind = m.get('contentType')
    refs = m.get('teachingDeliverySourceRefs', m.get('sourceRefs', [])) if kind == 'teaching' else (
        m.get('answerDeliverySourceRefs', m.get('sourceRefs', [])) if kind == 'answer' else m.get('sourceRefs', []))
    sel = [(r, 'primary') for r in refs] + [(r, 'after-feedback') for r in m.get('frameworkAfterFeedbackSourceRefs', [])]
    for ref, ch in sel:
        f = ref.get('file', ''); p = ref.get('jsonPointer', '')
        if not f.endswith('.json') or 'teacherOnlyDeliveryNote' in p: continue
        x = at(load(f), p)
        if m.get('audience') == 'teacher' and f.endswith('教师全量训练任务索引.json') and isinstance(x, dict):
            if isinstance(x.get('framework'), dict): collect(x['framework'], p + '/framework', f, ch, True)
            continue
        if m.get('audience') == 'teacher' and isinstance(x, dict) and 'executionRegistry' in x and 'currentStageIds' in x: continue
        if m.get('sourceProjection'): project(x, p, m['sourceProjection'], f, ch)
        else: collect(x, p, f, ch, True)
    return out, errors
if __name__ == '__main__':
    root = Path('/home/claude/831')
    reg = json.loads((root / '方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
    days = {a['activityId']: a['day'] for a in reg['activities']}
    pub = {(r['file'], r['pointer']): r for r in json.load(open('/tmp/pub/published-fields.json'))}
    n = 0; mism = 0; cache = {}
    for m in reg['materials']:
        if days.get(m.get('activityId')) != 1: continue
        fs, er = material_fields(root, m, cache)
        for x in fs:
            n += 1
            if (x['file'], x['pointer']) not in pub or pub[(x['file'], x['pointer'])]['valueSHA256'] != x['valueSHA256']: mism += 1
        if er: print('ERR', m['materialId'], er[:2])
    print('day1 fields', n, 'mismatch vs extractor', mism)
