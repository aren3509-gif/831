#!/usr/bin/env python3
"""831 发送闸门：每条课堂消息过三道关（程序检查、独立审查、照打印原样发送）。仅标准库；
公式宽度实测使用 Playwright 和 Chromium，实际课堂须由本端受信宿主验证。

用法见 发送闸门/说明.md。本程序只读运行账、登记、准入和学习记录。输出包括 发送闸门/ 下的文件、
本检出 .git 里的本地放行日志及同级裸仓中的首次审单；不开课、不写学习事实、不改准入。
"""
import argparse
import base64
from collections import Counter
from contextlib import contextmanager
import datetime as _dt
from functools import lru_cache
from fractions import Fraction
import hashlib
import hmac
import importlib.util
import json
import os
import re
import subprocess
import urllib.parse
import sys
import tempfile
import zlib
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
G = ROOT / '发送闸门'
RULES = G / '规则.json'
EXPLAIN = G / '说明.md'
KATEX = G / 'katex.json'
ADD = G / '追加'
PREP = G / '备课'
SESS = G / '会话'
REPORT = G / '日报'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
CLASS_GATE = '方案/课堂执行/课堂准入核验R5.py'
FIGURES = '资料/教学备课/课堂图示实际取用.json'
INDEX = '资料/教学备课/教师全量训练任务索引.json'
OPENING = '资料/教学备课/R5每日开场/第{:02d}天.md'
SYNC = '协作同步.py'
TEACHING_LOCK = '授课权.json'
SESSION_TOKEN = '831-teaching-session'
LOCAL_LOG = '发送闸门放行日志'
BJ = _dt.timezone(_dt.timedelta(hours=8))
APPEND_FILES = ['回归样例.json', '审查项细化.json', '机械规则.json', '考核池.json', '对照确认.json',
                '课中新要求.json', '已验证有效做法.json', '对账回执.json', '补核回执.json', '规则版本链.json']
LEDGER_FILES = {'对账回执.json', '规则版本链.json', '课中新要求.json','补核回执.json'}  # 不进规则版本
REGRESSION_BASE = '29799d8d66a3320211e3ca5e14eefe2f7d86cbce'
REGRESSION_STUDENT_FILES = (
    '手机课堂记录/D1-A1最终稿原文.txt', '手机课堂记录/D1-A2跟写原文.txt', '手机课堂记录/D1-T08跟写原文.txt',
)
REGRESSION_RETAINED_QUOTES = (83, 84, 85)  # 固定基线的条目位置，从 1 起算
REGRESSION_TEXT_KEYS = {'文件', '提交', '字段', '起', '止', '字段SHA256', '片段SHA256'}
REGRESSION_IMAGE_KEYS = {'文件', '图片SHA256'}
REGRESSION_PAYLOAD_KEYS = {'id', '草稿', '期望', '审查落点', '七项指令', '原题句', '宽度缓存',
                           '允许审查', '同段冷读草稿', '忘词自述'}
REGRESSION_FIXED_FIELDS = {
    (): REGRESSION_PAYLOAD_KEYS | {'日', '来源', '合成依据'},
    ('来源',): REGRESSION_TEXT_KEYS | REGRESSION_IMAGE_KEYS,
    ('合成依据',): {'模板', '序号', '构造', '类型', '正文', '检验', '独立发行', '生成输入', '当时提交', '签名'},
    ('合成依据', '正文', None): {'前项正文'},
    ('合成依据', '检验'): {'机械', '通过', '必问', '待程序化'},
    ('合成依据', '生成输入'): {'规则', '序号'},
}


class GateError(Exception):
    pass


class TeacherInstructionError(GateError):
    pass


def need(ok, msg):
    if not ok:
        raise GateError(msg)


def now():
    return _dt.datetime.now(BJ).isoformat(timespec='seconds')


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_text(s):
    return sha_bytes(s.encode('utf-8'))


def sha_file(p):
    return sha_bytes(Path(p).read_bytes())


def vsha(x):
    raw = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return sha_text(raw)


def load_json(path, default=None):
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.is_file():
        if default is not None:
            return default
        raise GateError('缺文件：' + str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p))
    return json.loads(p.read_text(encoding='utf-8-sig'))


def save_json(path, data):
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    evidence.store(p, data)


def rel(p):
    return Path(p).resolve().relative_to(ROOT).as_posix()


def git(*args, check=True, binary=False):
    r = subprocess.run(['git', '--no-optional-locks', *args], cwd=ROOT, capture_output=True)
    if check and r.returncode:
        raise GateError('git ' + ' '.join(args[:3]) + ' 失败：' + r.stderr.decode('utf-8', 'replace')[-300:])
    return r.stdout if binary else r.stdout.decode('utf-8', 'replace')


def git_paths(*args, status=False):
    paths = []
    for entry in git(*args, binary=True).split(b'\0'):
        if entry:
            path = entry[3:] if status else entry  # porcelain 的两位状态和空格
            try:
                paths.append(path.decode('utf-8'))
            except UnicodeDecodeError as exc:
                raise GateError(f'Git 路径不是有效 UTF-8：{path!r}；请核对原始路径字节。') from exc
    return paths


def head_bytes(relpath):
    r = subprocess.run(['git', '--no-optional-locks', 'show', 'HEAD:' + relpath], cwd=ROOT, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def head_json(relpath, default=None):
    b = head_bytes(relpath)
    return json.loads(b.decode('utf-8-sig')) if b is not None else default


def teaching_lock_at(commit=None):
    if commit is None:
        commit = git('rev-parse', 'HEAD').strip()
    source = f'提交 {commit[:8]} 的 {TEACHING_LOCK}'
    listing = git('ls-tree', '-z', commit, '--', TEACHING_LOCK, binary=True)
    if not listing:
        return {'holder': None, 'since': None, 'history': []}
    need(listing.startswith((b'100644 blob ', b'100755 blob ')), f'{source} 必须是普通文件')
    raw = git('show', f'{commit}:{TEACHING_LOCK}', binary=True)
    return evidence.parse_teaching_lock(raw, source)


def git_dir():
    return Path(git('rev-parse', '--absolute-git-dir').strip())


def rules():
    return load_json(RULES)


def load_module(relpath, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def teacher_instruction():
    from types import SimpleNamespace

    return (load_module('发送闸门/主控指令.py', 'gate831_teacher_instruction'),
            sys.modules.get(__name__) or SimpleNamespace(**globals()))


def teacher_package(draft, packet=None, *, cold_packet=None, out=None, number=1, role_archive=None):
    try:
        instruction, gate = teacher_instruction()
        role = '冷读' if cold_packet is not None else '主控'
        tasks = instruction.package_handoffs(gate, draft, packet, cold_packet=cold_packet,
                                              packet_source=out, number=number, output=role_archive, role=role)
        instruction.print_handoffs(tasks, ('冷读',) if cold_packet is not None else tasks)
    except Exception as exc:
        raise TeacherInstructionError(f'本稿派工校验失败，已在出包前中止：{exc}') from exc


_GATE_MOD = None


evidence = load_module('发送闸门/放行证据.py', 'gate831_delivery')
correction = load_module('发送闸门/历史纠正.py', 'gate831_correction')
economics = load_module('发送闸门/经济学核验.py', 'gate831_economics')
cold = load_module('发送闸门/冷读.py', 'gate831_cold_read')
margins = load_module('发送闸门/图片边距.py', 'gate831_margins')
D1_FEEDBACK = '方案/课堂执行/第1天原稿补核答可信接线.py'
d1_feedback = load_module(D1_FEEDBACK, 'gate831_d1_feedback')
layout = load_module('发送闸门/完整正文排版.py', 'gate831_layout')
ECON_RULES = '发送闸门/经济学题簇.json'


def class_gate():
    global _GATE_MOD
    if _GATE_MOD is None:
        _GATE_MOD = ClassroomAdmission(load_module(CLASS_GATE, 'gate831_classgate'))
    return _GATE_MOD


def registry():
    return load_json(REGISTRY)


def runtime():
    return load_json(RUNTIME)


def stage_names(reg):
    names = {}
    kinds = {'teach-demonstrate':'讲解','guided-write':'跟写','guided-task-write':'跟写','freeze-draft':'交稿','preview':'作答说明','read-complete-task':'读题'}
    for activity in reg['activities']:
        for index,stage in enumerate(activity['stages'],1):
            kind = stage['kind']
            action = kinds.get(kind) or ('核答' if any(x in kind for x in ('feedback','check','summary')) else '作答' if 'write' in kind else '环节')
            title = stage.get('title') or activity.get('title') or '当前活动'
            names[stage['stageId']] = '第%d天 %s（%d）｜%s' % (activity['day'],title,index,action)
    return names


def day_stages(reg, day):
    acts = sorted((a for a in reg['activities'] if a['day'] == day), key=lambda a: a.get('order', 0))
    out = []
    for a in acts:
        for s in a['stages']:
            out.append(dict(s, activityId=a['activityId'], activityTitle=a.get('title', '')))
    return out


# ───────────────────────── 文本切分 ─────────────────────────
MATH = re.compile(r'\\\((.*?)\\\)|\\\[(.*?)\\\]|\$\$(.*?)\$\$|(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)', re.S)
IMAGE = re.compile(r'!\[([^\]]*)\]\(([^)]*)\)')
HEAD = re.compile(r'^(#{1,6})\s*(.*)$', re.M)
BARE_ARITHMETIC = (
    r'(?<![A-Za-z0-9_.])(?:[0-9]+(?:\.[0-9]+)?|[A-Za-z])\s*'
    r'(?:[<>]=?|[=+×÷≤≥≠−])\s*[+−-]?(?:[0-9]+(?:\.[0-9]+)?|[A-Za-z])'
    r'(?![A-Za-z0-9_.])'
)
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'


def segments(text):
    """[(kind, start, end, content)]，kind 为 prose / inline / display / image。"""
    marks = [(m.start(), m.end(), 'image', image_source_path(m.group(2))) for m in IMAGE.finditer(text)]
    taken = [(a, b) for a, b, _, _ in marks]
    for m in MATH.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        disp = m.group(2) is not None or m.group(3) is not None
        tex = next(g for g in m.groups() if g is not None)
        marks.append((m.start(), m.end(), 'display' if disp else 'inline', tex))
    marks.sort()
    out, pos = [], 0
    for a, b, k, c in marks:
        if a < pos:
            continue
        if a > pos:
            out.append(('prose', pos, a, text[pos:a]))
        out.append((k, a, b, c))
        pos = b
    if pos < len(text):
        out.append(('prose', pos, len(text), text[pos:]))
    return out


def prose(text):
    buf = list(text)
    for k, a, b, _ in segments(text):
        if k != 'prose':
            buf[a:b] = ' ' * (b - a)
    return ''.join(buf)


def maths(text):
    return [(k, c) for k, a, b, c in segments(text) if k in ('inline', 'display')]


def images(text):
    return [(m.group(1), image_source_path(m.group(2)), m.start()) for m in IMAGE.finditer(text)]


def image_source_path(source):
    """旧教稿保留原字符串及其位置。附件只取登记过的同一仓内资料路径。"""
    origin = 'D:/ChatGPT/831手册/带学系统/'
    if source.startswith(origin + '资料/'):
        relative = source[len(origin):]
        if all(part not in ('', '.', '..') for part in relative.split('/')) and '\\' not in relative:
            return relative
    return source


def blocks(text):
    """按“### ”切块；第一个三级标题之前为段首块（可能为空）。"""
    parts = re.split(r'(?m)^(?=### )', text)
    return [p for p in parts if p.strip()]


SECTION_ALIASES = [
    ('段首', None), ('题目', r'题目|例题|条件|要交'), ('思路', r'思路'), ('步骤', r'^第\s*\d+\s*步|步骤'),
    ('接手', r'接手|停点|交回'), ('核答', r'核答|核对'), ('答卷', r'规范|答卷|考场版|完整论证|阅卷提示|得分要点|参考答案'),
    ('小结', r'小结|小总结|同型框架|框架'), ('自测', r'自测'), ('段尾', r'段尾|进度'), ('作答要求', r'作答要求'),
]


def section_name(title):
    t = title.strip().lstrip('#').strip()
    if re.match(r'^第\s*\d+\s*步', t):
        return '步骤'
    for name, pat in SECTION_ALIASES[1:]:
        if re.search(pat, t):
            return name
    return '其他'


def sections(text):
    """[(节名, 节标题, 文本)]；段首为第一个“### ”前的部分。"""
    out = []
    for i, b in enumerate(blocks(text)):
        first = b.split('\n', 1)[0]
        if first.startswith('### '):
            out.append((section_name(first), first[4:].strip(), b))
        else:
            out.append(('段首', '', b))
    return out


def sentences(text):
    return [s for s in re.split(r'(?<=[。！？；])|\n+', text) if s and s.strip()]


def excerpt(text, i, n=24):
    return text[max(0, i - n): i + n].replace('\n', '⏎')


def norm_space(s):
    return re.sub(r'\s+', '', s or '')


GREEK = {'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'eta': 'η', 'theta': 'θ', 'lambda': 'λ', 'mu': 'μ',
         'pi': 'π', 'rho': 'ρ', 'sigma': 'σ', 'tau': 'τ', 'phi': 'φ', 'omega': 'ω', 'epsilon': 'ε', 'varepsilon': 'ε'}


def canon(s):
    """只折叠原题的排版差异，保留运算、上下标和分组。"""
    s = re.sub(r'^\s*[（(]\d+[)）]\s*', '', s or '')
    s = s.replace('\\(', '').replace('\\)', '').replace('\\[', '').replace('\\]', '').replace('$', '')
    s = re.sub(r'\\begin\{aligned\}|\\end\{aligned\}|\\\\|&|\\quad|\\qquad|\\,|\\;|\\!', '', s)
    s = re.sub(r'\\(' + '|'.join(GREEK) + r')(?![A-Za-z])', lambda m: GREEK[m.group(1)], s)
    s = re.sub(r'\\times(?![a-zA-Z])|\\cdot(?![a-zA-Z])|·', '×', s)
    s = s.replace('−', '-').replace('，', ',').replace('。', '').replace('、', ',')
    s = re.sub(r'\s+', '', s)
    return s


# ───────────────────────── 程序检查 ─────────────────────────
def hit(code, msg, ex=''):
    return dict(code=code, msg=msg, at=ex)


def in_original(fragment, originals):
    c = canon(fragment)
    return bool(c) and any(c in o for o in originals)


def mask_student_quotes(text, answer_text):
    if not answer_text:
        return text
    return re.sub(r'〈([^〈〉\n]+)〉',
                  lambda m: '〈' + '答' * len(m[1]) + '〉' if m[1] in answer_text else m[0], text)


def check_generic(text, R, originals=(), slots=(), answer_text=''):
    """F01—F10、F13、F14。originals：本消息可豁免的原题原句（已规范化）；slots：槽位原文（提交号、端名、确认码）。"""
    hits = []
    full_text = text
    text = mask_student_quotes(text, answer_text)
    p = prose(text)
    for s in slots:
        p = p.replace(s, ' ' * len(s))
    orig_spans = []
    if originals:
        offset = 0
        for sent in sentences(text):
            start = text.index(sent, offset)
            offset = start + len(sent)
            if in_original(sent, originals):
                orig_spans.append((start, offset))

    def exempt(i):
        return any(a <= i < b for a, b in orig_spans)
    for m in re.finditer(r'\*', p):
        if not exempt(m.start()):
            hits.append(hit('F01', '数学式外出现星号（含加粗）', excerpt(text, m.start())))
    for w in R['后台用语']:
        for m in re.finditer(re.escape(w), p):
            if not exempt(m.start()):
                hits.append(hit('F02', '后台用语：' + w, excerpt(text, m.start())))
    for m in re.finditer(R['版本号正则'], p):
        hits.append(hit('F02', '版本号：' + m.group(), excerpt(text, m.start())))
    fraction_glyph = r'[¼½¾⅐-⅞↉]'
    for k, c in maths(text):
        if ('/' in c or re.search(fraction_glyph, c)) and not (originals and in_original(c, originals)):
            hits.append(hit('F03', '数学式内斜线或单字斜排分数', c[:50]))
    for m in re.finditer('/', p):
        if not exempt(m.start()):
            hits.append(hit('F03', '正文斜线（分式、和或、单位都不许）', excerpt(text, m.start())))
    for m in re.finditer(fraction_glyph, p):
        if not exempt(m.start()):
            hits.append(hit('F03', '单字斜排分数须写成横线分式', excerpt(text, m.start())))
    for m in re.finditer(R['上下标正则'], text):
        hits.append(hit('F04', 'Unicode上下标', excerpt(text, m.start())))
    for m in re.finditer(r'(?:' + R['裸公式正则'] + r')|' + BARE_ARITHMETIC, p):
        if not exempt(m.start()):
            hits.append(hit('F05', '没有数学定界符的公式', excerpt(text, m.start())))
    for m in re.finditer('`', text):
        hits.append(hit('F06', '代码格式', excerpt(text, m.start())))
    lines = text.split('\n')
    for i, ln in enumerate(lines):
        if HEAD.match(ln):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines) or HEAD.match(lines[j]):
                hits.append(hit('F07', '标题下没有内容', ln[:30]))
    for m in re.finditer(R['套话正则'], p):
        hits.append(hit('F08', '套话', excerpt(text, m.start())))
    for m in re.finditer(r'[A-Za-z]+', p):
        w = m.group()
        if w in R['英文白名单'] or exempt(m.start()):
            continue
        hits.append(hit('F09', '英文或裸写字母：' + w, excerpt(text, m.start())))
    for m in re.finditer(R['乱码正则'], text):
        hits.append(hit('F10', '乱码或草稿字符', excerpt(text, m.start())))
    text = full_text
    p = prose(text)
    for w in R['禁写']:
        for m in re.finditer(re.escape(w), p):
            hits.append(hit('F13', '学生正文不写：' + w, excerpt(text, m.start())))
    for m in HEAD.finditer(text):
        if m.group(2).strip().startswith('为什么'):
            hits.append(hit('F14', '标题不用“为什么……”', m.group(0)[:30]))
    return hits


def check_formula_language(text, R, originals=(), answer_text=''):
    """定位 KaTeX 实际输出的文字节点，沿用核实的原题和学生原答豁免。"""
    masked = mask_student_quotes(text, answer_text)
    hits = []
    for start, end, rendered in _RENDERED_MATH_TEXT.get(text, ()):
        if masked[start:end] != text[start:end] or (originals and in_original(text[start:end], originals)):
            continue
        for word in re.findall(r'[A-Za-z]+', unicodedata.normalize('NFKC', rendered)):
            if word not in R['英文白名单']:
                hits.append(hit('F09', '公式文字含英文：' + word, excerpt(text, start)))
    return hits


def check_images(text, figs, kind):
    """F12。figs：{路径: sha256} 已登记图；kind：消息类型。"""
    hits = []
    p = prose(text)
    ims = images(text)
    for alt, path, pos in ims:
        f = ROOT / path
        if path not in figs:
            hits.append(hit('F12', '图未登记：' + path))
        elif not f.is_file() or sha_file(f) != figs[path]:
            hits.append(hit('F12', '图文件缺失或 sha256 不符：' + path))
        if kind != '净题':
            before = text[:pos].rstrip()
            last = re.split(r'\n\s*\n', before)[-1] if before else ''
            if '看图' not in last:
                hits.append(hit('F12', '图前一句须含“看图”', path))
    for m in re.finditer('看图', p):
        after = text[m.end():]
        nxt = re.search(r'\n\s*\n', after)
        window = after[: (nxt.end() + 200) if nxt else 400]
        if not IMAGE.search(window):
            hits.append(hit('F12', '“看图”后没有紧跟图', excerpt(text, m.start())))
    for m in re.finditer(r'(资料|方案|手机课堂记录|学习记录)/[^\s)）]+', p):
        hits.append(hit('F12', '正文出现仓库路径', excerpt(text, m.start())))
    return hits


def opening_question_scope(reg, day):
    """区分本日准许预告的原材料与须等到独写阶段才可发的原文。仅供后台核查。"""
    stages = {s['stageId']: s for s in day_stages(reg, day)}
    originals = {r['originalFirst']['writeStageId'] for r in reg.get('scopeRoutes', [])
                 if (r.get('originalFirst') or {}).get('writeStageId') in stages}
    previews, protected = [], []
    cache, hashes = {}, {}
    for material in reg['materials']:
        stage = stages.get(material['stageId'])
        if not stage or material.get('audience') != 'student':
            continue
        preview = stage.get('kind') == 'preview'
        if not preview and (material['stageId'] not in originals or material.get('contentType') != 'netQuestion'):
            continue
        fields, issues = material_fields(material, cache, hashes)
        need(not issues, '开场题源字段不能核回：' + '；'.join(issues))
        refs = [r for r in material.get('sourceRefs', []) if r.get('file') in hashes]
        need(refs and all(hashes[r['file']] == r.get('sha256') and
                          vsha(at_pointer(cache[r['file']], r['jsonPointer'])) == r.get('valueSHA256')
                          for r in refs), '开场预告或独写原题与本日登记指纹不一致：' + material['materialId'])
        for f in fields:
            if f['channel'] == 'primary':
                (previews if preview else protected).append(dict(阶段=material['stageId'], 材料=material['materialId'],
                    文件=f['file'], 字段=f['pointer'], SHA256=f['valueSHA256'], 原文=f['text']))
    return dict(准许预告=previews, 独写时才给=protected)


def opening_preview_problems(text, scope):
    allowed = {key for row in scope['准许预告'] for _, key in flat_units(row['原文'])}
    visible = canon(text)
    for row in scope['独写时才给']:
        for original, key in flat_units(row['原文']):
            if len(key) >= 12 and key not in allowed and key in visible:
                return [hit('F15', '开场提前给出了本日独写题的原文', row['材料'])]
    # 明示独立题条件或解法时直接拦；隐晦改述由独审对照原预告及原题判定。
    detail = re.search(r'(?:独立(?:真题|题)|独写题|本次真题)(?:中|里)?(?:给(?:定|出)?(?:每|两|三|一个|效用|价格|收入)|'
                       r'(?:的)?(?:已知条件|效用函数|具体条件|解法|参考答案)(?:是|为|如下|[：:]))', prose(text))
    if detail:
        return [hit('F15', '开场披露了独立题的条件或解法', detail[0])]
    return []


def check_opening(text, day, R):
    """F15：附录E四块。"""
    hits = []
    lines = text.split('\n')
    first = next((l for l in lines if l.strip()), '')
    if not re.fullmatch(r'【第%d天：[^【】]{2,40}】' % day, first.strip()):
        hits.append(hit('F15', '首行须为“【第%d天：一句话说今天学什么】”' % day, first[:30]))
    names = R['开场节名']
    pos = []
    for b in names:
        idx = [i for i, l in enumerate(lines) if l.strip() == b]
        if len(idx) != 1:
            hits.append(hit('F15', '节名须单独成行、逐字出现一次：' + b))
        else:
            pos.append(idx[0])
    if len(pos) == 4:
        if pos != sorted(pos):
            hits.append(hit('F15', '四块顺序须为：' + '、'.join(names)))
        else:
            extra = [l for l in lines[lines.index(first) + 1:pos[0]] if l.strip()]
            if extra:
                hits.append(hit('F15', '首行与第一块之间不许有其他内容', extra[0][:30]))
            tasks = [line.strip().lstrip('- ').strip() for line in lines[pos[0]+1:pos[1]]]
            if not any(tasks):
                hits.append(hit('F15', '“今天要拿下的考试任务”缺实际任务'))
            main = '\n'.join(lines[pos[1]+1:pos[2]])
            reasons = main.partition('所以今天按这个顺序学：')[0].strip()
            if not reasons:
                hits.append(hit('F15', '倒推主线只有学习顺序，缺从考试输出倒推的依据'))
            if not re.search(r'所以今天按这个顺序学：①', main):
                hits.append(hit('F15', '主线末尾须写“所以今天按这个顺序学：①……”'))
            why = [l for l in lines[pos[2] + 1:pos[3]] if l.strip()]
            if not why:
                hits.append(hit('F15', '“每部分为什么学”为空'))
            for l in why:
                if not re.match(r'^-\s*[' + CIRCLED + ']', l.strip()):
                    hits.append(hit('F15', '“每部分为什么学”每条以“- ①”这类编号开头', l[:30]))
                if not re.search(r'学完能在.{1,60}?交出', l):
                    hits.append(hit('F15', '每条须写到“学完能在……交出……”', l[:40]))
            tail = '\n'.join(lines[pos[3]+1:])
            deliverables = tail.partition('计划时长：')[0].strip()
            if not deliverables.strip('- \t\r\n'):
                hits.append(hit('F15', '“今天要交的东西”缺实际交付内容'))
            if not re.search(r'计划时长：约\s*\d+\s*分钟', tail):
                hits.append(hit('F15', '缺“计划时长：约××分钟”'))
    opening_prose=prose(text)
    for w in R['开场禁写']:
        triggered = bool(re.search(r'定义(?:域)?(?:的定义)?(?:是|为|指|叫|：)|(?:把|将).{1,24}定义(?:为|成)',opening_prose)) if w=='定义' else w in opening_prose
        if triggered:
            hits.append(hit('F15', '开场不写：' + w))
    if any(re.search(r'[=<>≤≥]|\\le|\\ge|\\frac', c) for _, c in maths(text)):
        hits.append(hit('F15', '开场不写推导式和公式结论'))
    return hits


def check_lecture_head(text, R):
    """F16：段首三句。"""
    secs = sections(prose(text))
    if not secs or secs[0][0] != '段首':
        return [hit('F16', '缺段首：第一个三级标题之前须有标题、用途句、承上句')]
    head = secs[0][2]
    ls = [l.strip() for l in head.split('\n') if l.strip()]
    hits = []
    if not ls or not ls[0].startswith('## '):
        hits.append(hit('F16', '段首第一行须为“## 标题”', (ls[0] if ls else '')[:30]))
    body = ' '.join(ls[1:])
    sents = sentences(body)
    use = sents[0].strip() if sents else ''
    if not use.startswith('这段帮你在'):
        hits.append(hit('F16', '标题后第一句须写用途“这段帮你在……题……”', body[:30]))
    elif not re.search(r'题.*' + R['用途动词正则'], use):
        hits.append(hit('F16', '用途句须写到哪道题、交出什么', use[:40]))
    link = sents[1].strip() if len(sents) > 1 else ''
    cue = re.search(R['承上正则'], link)
    start = re.search(r'从.{1,16}(?:题|定义|目标|任务|例题).{0,8}(?:看|讲起|出发)', link)
    remainder = re.sub(R['承上正则'], '', link)
    if not (start or cue and (cue[0] == '从头讲起' or re.search(r'[\w一-龥]', remainder))):
        hits.append(hit('F16', '用途句之后须写承上句，说明承接的结论或目标', link[:40]))
    return hits


_FIGURE_ONLY_LINE = re.compile(
    r'(?:(?:本段|本条|本节|本题|整段|全文|全部|完整|具体|详细|课上|以上|以下)?'
    r'(?:讲解|正文|文字|内容|过程|步骤|段首|段尾|小结|示意|配图)?\s*[:：]?\s*(?:都|均|请|先|再|另)?'
    r'(?:(?:参看|参见|详见|看|见|在)(?:下方|上方|下面|上面|附|下|上|此)?(?:配图|图片|图示|图)(?:中|里)?'
    r'|如下(?:图)?(?:所示)?|(?:配图|图片|图示|图例)))[。！：:，、\s]*'
)


def written_teaching(text):
    """计可见正文，标题、图注替代文字、公式和只引向图片的句子不充当讲解。"""
    visible = re.sub(r'(?m)^\S[^\n]*\n[=-]{2,}[ \t]*$', '', prose(text))
    for line in visible.splitlines():
        line = line.strip()
        if re.match(r'^#{1,6}\s', line) or re.fullmatch(r'【[^】]+】', line):
            continue
        legacy = re.fullmatch(r'\*\*([^*]+)\*\*', line)
        if legacy and section_name(legacy[1]) != '其他':
            continue
        line = re.sub(r'^(?:[-+>]|[0-9]+[.、)]|[①-⑳])\s*', '', line).replace('**', '').strip()
        for sentence in re.split(r'[。！？；，、]', line):
            if not _FIGURE_ONLY_LINE.fullmatch(sentence.strip()) and len(re.findall(r'[\u3400-\u9fff]', sentence)) >= 2:
                return True
    return False


def registered_companion_figure(text, typ, reg, material, source):
    """给出可单取的原始示意图块所对应的已登记教稿字段。"""
    if typ not in ('讲解', '补救') or not material or material.get('contentType') != 'teaching':
        return None
    part = re.fullmatch(r'(材料 (\S+)｜字段 \d+)｜块 (\d+)-\d+', source)
    if not part or part[2] != material['materialId'] or int(part[3]) < 2 or maths(text):
        return None
    visible = re.sub(r'(?m)^### (?:配图|图示|图例)[ \t]*$', '', prose(text))
    if any(line.strip() and not _FIGURE_ONLY_LINE.fullmatch(line.strip()) for line in visible.splitlines()):
        return None
    paths = {path for _, path, _ in images(text)}
    registered = {f.get('path') or f.get('file') for f in figure_instructions(material)
                  if f.get('releaseStageId', material['stageId']) == material['stageId']
                  and f.get('teacherOnly') is not True and not str(f.get('audience', '')).startswith('teacher')
                  and f.get('sendToStudent') is not False}
    if not paths or not paths <= registered or project_source(source, reg)[0] != text:
        return None
    earlier = part[1] + '｜块 1-' + str(int(part[3]) - 1)
    return part[1] if written_teaching(project_source(earlier, reg)[0]) else None


def check_written_teaching(text, typ, reg, material, source):
    if typ not in (*LECTURE_TYPES, '小结'):
        return []
    if not written_teaching(text) and not registered_companion_figure(text, typ, reg, material, source):
        return [hit('F16', '讲课和小结须有可独立阅读的文字正文，标题、看图提示和图片不能代替正文')]
    return [hit('F16', role + '须有可独立阅读的文字正文') for role, part in review_sections(prose(text))
            if role in ('小结', '段尾') and not written_teaching(part)]


def teaching_summary_start(text):
    """结尾的教学小结从原文中分出，原文分块和顺序保持。"""
    return next((i for i, (_, title, _) in enumerate(sections(text))
                 if re.match(r'^(?:本段)?小总?结(?:\s|[:：]|$)', title)), None)


def summary_parts(text, marker=''):
    """段尾以不发送的首句标记、原节标题或可辨认的末段衔接语定位。"""
    headings = list(re.finditer(r'(?m)^#{2,6}\s+(?:段尾|启下|下一段|接下来)(?:\s|[:：]|$).*$', text))
    if not headings:
        headings = list(re.finditer(r'(?m)^#{2,6}\s+(?:自测|接手(?:与停点)?)(?:\s|[:：]|$).*$', text))[:1]
    if len(headings) > 1:
        return None
    if marker:
        marks = list(re.finditer(r'(?m)^' + re.escape(marker) + r'[ \t]*$', text))
        if headings and (len(marks) != 1 or headings[0].start() > marks[0].start()):
            return None
    elif headings:
        marks = headings
    else:
        marks = list(re.finditer(r'(?m)(?:\A|\n[ \t]*\n)(?=\s*(?:下一段|下一步|下一个|接下来|接着|随后|再来|转向|接回))', text))
        marks = marks[-1:]
    if len(marks) != 1:
        return None
    point = marks[0].start()
    summary, tail = text[:point], text[point:]
    if not written_teaching(summary) or not written_teaching(tail):
        return None
    if teaching_summary_start(tail) is not None:
        return None
    return summary, tail


def summary_structure_problems(typ, body, header):
    if typ == '小结':
        parts = summary_parts(body, header.get('段尾起点', ''))
        if not parts:
            return [hit('F16', '小结与段尾须同在一条，先小结后接下段。可在草稿头逐字标“段尾起点”')]
        return [hit('F16', role + '须有可独立阅读的文字正文') for role, text in zip(('小结', '段尾'), parts)
                if not written_teaching(text)]
    if typ in ('讲解', '重讲', '补救') and (header.get('段尾起点') or teaching_summary_start(body) is not None or
                         re.search(r'(?m)^#{2,6}\s+(?:段尾|启下)(?:\s|[:：]|$)', body)):
        return [hit('F16', '讲解正文不能混发小结或段尾。二者须在正文后同一条另审另发')]
    return []


def check_answer_sheet(text, R):
    hits = []
    for name, title, t in sections(text):
        if name != '答卷':
            continue
        for w in R['答卷禁词']:
            if w in prose(t):
                hits.append(hit('F18', '规范答卷不写讲解语：' + w, title))
    return hits


_PURE_CORRECTION_ACTION = re.compile(
    r'^(?:(?:算出|求出|计算)(?:分子|分母|差值|数值|斜率)'
    r'|(?:画|作|添加)(?:一条)?辅助线'
    r'|联立(?:方程|等式)|(?:照此|据此|按此)化简'
    r'|令.+?(?:为|等于).+|查(?:图|表)(?:确定|求出)'
    r'|(?:平方|开方|通分)(?:后|再)|把.+?(?:挪|移|换成))'
)


def check_pure_verdict(body, answer_text, R):
    """F20。"""
    hits = []
    t = body.strip()
    if len(t) > 300:
        hits.append(hit('F20', '纯判定核答超过300字'))
    lines = [l for l in t.split('\n') if l.strip()]
    if len(lines) < 2 or lines[0].strip() != '【核答】':
        hits.append(hit('F20', '只能有【核答】一节，首行须为“【核答】”'))
    na = norm_space(answer_text)
    if not na:
        hits.append(hit('F20', '没有学生文字原答，不能纯判定（照片原答须走审一份的核答反馈）'))
    teacher_lines = []
    for l in lines[1:]:
        m = re.fullmatch(r'([' + CIRCLED + r'])〈([^〈〉]+)〉：(对|错|漏)(.*)', l.strip())
        if not m:
            hits.append(hit('F20', '每行须写成“①〈学生原答原话〉：对／错／漏”', l[:30]))
            teacher_lines.append(l)
            continue
        quote, tail = m.group(2), m.group(4).strip()
        if quote not in (answer_text or ''):
            hits.append(hit('F20', '尖括号里不是学生原答原话', quote[:20]))
            teacher_lines.append(l)
        else:
            teacher_lines.append(m.group(4))
        if tail:
            tt = tail.lstrip('，,：:')
            if tt.startswith('应为'):
                rest = tt[2:].strip().rstrip('。').rstrip()
                if not any(char.isalnum() for char in rest):
                    hits.append(hit('F20', '“应为……”须写出更正内容', tail))
                elif len(rest) > 10:
                    hits.append(hit('F20', '“应为……”超过10字', tail))
                elif _PURE_CORRECTION_ACTION.match(unicodedata.normalize('NFKC', rest)):
                    hits.append(hit('F20', '“应为……”含做法，须走经审查的核答反馈', tail))
            elif tt not in (answer_text or ''):
                hits.append(hit('F20', '冒号后只能接空、学生原话或“应为……”', tail[:20]))
    teacher_text = '\n'.join(teacher_lines)
    normalized = unicodedata.normalize('NFKC', teacher_text)
    without_year_ranges = re.sub(r'(?<![\d-])(\d{4})[ \t]*-[ \t]*(\d{4}[ \t]*年)',
                                 r'\1至\2', normalized)
    naked_formula = re.search(
        r'[\w)\]]\s*[=<>≤≥≠]\s*[\w(\[]'
        r'|[A-Za-z0-9α-ωΑ-Ω)\]]\s*[±^*/×÷+−-]\s*[A-Za-z0-9α-ωΑ-Ω(\[]'
        r'|[零〇一二两三四五六七八九十百千万亿\d]\s*(?:加|减|乘以?|除以|等于)\s*[零〇一二两三四五六七八九十百千万亿\d]',
        without_year_ranges,
    )
    if maths(teacher_text) or naked_formula:
        hits.append(hit('F20', '纯判定不能有公式'))
    for w in R['推理词'] + R['做法词']:
        if w in teacher_text:
            hits.append(hit('F20', '含推理词或做法词：' + w))
    for w in R['术语表']:
        if w in teacher_text and w not in (answer_text or ''):
            hits.append(hit('F20', '含新术语：' + w))
    return hits


def check_transaction(body, answering, R, slots):
    """F19。"""
    hits = []
    t = body.strip()
    if not re.search(r'\w', t):
        return [hit('F19', '事务必须含有符合模板的正文')]
    if len(t) > 150:
        hits.append(hit('F19', '事务超过150字'))
    if maths(t):
        hits.append(hit('F19', '事务不含公式'))
    if answering:
        rest = re.sub('|'.join(map(re.escape, R['作答期事务成分'])), '', t)
        rest = re.sub(r'[，。、！,.!\s]', '', rest)
        if rest:
            hits.append(hit('F19', '学生作答期间，事务只许由“稍等”“收到”“好的”“请拍照发我”“我看一下照片”组成', rest[:20]))
        return hits
    for s in sentences(t):
        if not any(re.fullmatch(pat, s.strip()) for pat in R['事务模板']):
            hits.append(hit('F19', '不符合任何事务模板', s[:30]))
    return hits


# ───────────────────────── 材料文字（按实际发布字段抽取规则） ─────────────────────────
EXTRACTOR = '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py'
_KEYS = None


def extractor_keys():
    """取抽取工具里的三组键名，保证与系统原有发布字段规则同源。"""
    global _KEYS
    if _KEYS is None:
        src = (ROOT / EXTRACTOR).read_text(encoding='utf-8')
        ns = {}
        exec(compile(src.split('def sha(')[0], EXTRACTOR, 'exec'), ns)
        _KEYS = (ns['STUDENT_KEYS'], ns['TEACHER_KEYS'], ns['META_KEYS'])
    return _KEYS


def _esc(k):
    return str(k).replace('~', '~0').replace('/', '~1')


def at_pointer(x, p):
    for k in p.split('/')[1:] if p else []:
        k = k.replace('~1', '/').replace('~0', '~')
        x = x[int(k)] if isinstance(x, list) else x[k]
    return x


def material_fields(m, cache=None, source_hashes=None):
    """返回 (发出字段列表, 问题列表)。字段：file、pointer、channel、valueSHA256、text。"""
    cache = {} if cache is None else cache
    SK, TK, MK = extractor_keys()
    out, errs = [], []

    def load(f):
        if f not in cache:
            data = (ROOT / f).read_bytes()
            if source_hashes is not None:
                source_hashes[f] = sha_bytes(data)
            cache[f] = json.loads(data.decode('utf-8-sig'))
        return cache[f]

    def collect(x, p, f, ch, selected=False):
        if isinstance(x, str):
            if selected:
                out.append(dict(file=f, pointer=p, channel=ch, valueSHA256=vsha(x), text=x))
            return
        if isinstance(x, list):
            for i, v in enumerate(x):
                collect(v, p + '/' + str(i), f, ch, selected)
            return
        if not isinstance(x, dict) or x.get('sendToStudent') is False:
            return
        keys = SK if m['audience'] == 'student' else TK
        for k, v in x.items():
            q = p + '/' + _esc(k)
            if isinstance(v, dict) and v.get('sendToStudent') is False:
                continue
            if 'histor' in k.lower() or k in MK or (m['audience'] == 'teacher' and k in {'givenConditions', 'scopeConditions'}):
                continue
            if k == 'R12ReadingGuide' and not (m.get('requiresFrozenDraft') or m.get('requiresAllFrozenDrafts')):
                continue
            if k in keys or (k == 'R12ReadingGuide' and m.get('audience') == 'teacher'):
                collect(v, q, f, ch, True)
            elif isinstance(v, (dict, list)):
                errs.append('未知容器：' + f + q)

    def project(x, p, sel, f, ch):
        if isinstance(x, list):
            for i, v in enumerate(x):
                project(v, p + '/' + str(i), sel, f, ch)
        elif isinstance(x, dict):
            missing = [k for k in sel if k not in x]
            present = [k for k in sel if k in x]
            if not missing:
                for k in sel:
                    collect(x[k], p + '/' + _esc(k), f, ch, True)
            elif not present and isinstance(x.get('studentPromptForDelivery'), str) and 'studentPromptForDelivery' in x.get('sendRule', ''):
                collect(x['studentPromptForDelivery'], p + '/studentPromptForDelivery', f, ch, True)
            else:
                errs.append('投影缺键：' + f + p)
        elif isinstance(x, str):
            collect(x, p, f, ch, True)
        else:
            errs.append('投影对象不支持：' + f + p)

    role = m.get('role', '')
    if m.get('audience') == 'teacher' and (any(t in role for t in ('locate', 'inspect', 'freeze', 'response')) or role == 'prior-draft-summary'):
        return [], []
    kind = m.get('contentType')
    if kind == 'teaching':
        refs = m.get('teachingDeliverySourceRefs', m.get('sourceRefs', []))
    elif kind == 'answer':
        refs = m.get('answerDeliverySourceRefs', m.get('sourceRefs', []))
    else:
        refs = m.get('sourceRefs', [])
    sel = [(r, 'primary') for r in refs] + [(r, 'after-feedback') for r in m.get('frameworkAfterFeedbackSourceRefs', [])]
    for ref, ch in sel:
        f, p = ref.get('file', ''), ref.get('jsonPointer', '')
        if not f.endswith('.json') or 'teacherOnlyDeliveryNote' in p:
            continue
        x = at_pointer(load(f), p)
        if m.get('audience') == 'teacher' and f.endswith('教师全量训练任务索引.json') and isinstance(x, dict):
            if isinstance(x.get('framework'), dict):
                collect(x['framework'], p + '/framework', f, ch, True)
            continue
        if m.get('audience') == 'teacher' and isinstance(x, dict) and 'executionRegistry' in x and 'currentStageIds' in x:
            continue
        if m.get('sourceProjection'):
            project(x, p, m['sourceProjection'], f, ch)
        else:
            collect(x, p, f, ch, True)
    return out, errs


def material_by_id(reg, mid):
    for m in reg['materials']:
        if m['materialId'] == mid:
            return m
    raise GateError('登记里没有材料：' + mid)


def figure_instructions(material):
    info = (material or {}).get('figureReleaseInstructions')
    if info is None:
        return []
    if isinstance(info,dict):
        return [info]
    need(isinstance(info,list) and all(isinstance(row,dict) for row in info), '登记材料的图示说明结构无效')
    return info


def question_figures(material):
    if not material or material.get('audience') != 'student' or material.get('contentType') != 'netQuestion':
        return {}
    return {f['path']: f['sha256'] for f in figure_instructions(material)
            if f.get('releaseStageId') == material['stageId'] and f.get('answerFigure') is False
            and f.get('teacherOnly') is not True and f.get('sendToStudent') is not False
            and not str(f.get('audience', '')).startswith('teacher') and f.get('path') and f.get('sha256')}


def figure_registry(reg, m=None, table=None):
    """已登记图：课堂图示实际取用表全部 displayFiles，加本材料 figureReleaseInstructions。"""
    figs = {}
    for it in (load_json(FIGURES) if table is None else table).get('items', []):
        for d in it.get('displayFiles', []):
            if d.get('path') and d.get('sha256'):
                figs[d['path']] = d['sha256']
    if m:
        for fr in figure_instructions(m):
            path = fr.get('path') or fr.get('file')
            if path and fr.get('sha256'):
                figs[path] = fr['sha256']
    return figs


def original_sentences(reg, m):
    """F17 原题句：等义排版副本正文（材料来源值）＋本阶段登记 scopeRoutes 对应的全部原题记录。已规范化。"""
    out = Counter()
    idx = load_json(INDEX)['members']
    by_scope = {x.get('scopeId'): x for x in idx}
    scopes = set()
    for r in reg.get('scopeRoutes', []):
        for key in ('originalFirst', 'completeBaseline'):
            o = r.get(key) or {}
            if o.get('activityId') == m.get('activityId') and o.get('writeStageId') == m.get('stageId'):
                scopes.add(r['scopeId'])
    for st in (s for a in reg['activities'] for s in a['stages'] if s['stageId'] == m.get('stageId')):
        scopes.update(st.get('scopeIds') or [])
    for sc in scopes:
        mem = by_scope.get(sc)
        if not mem:
            continue
        # 同一原问的条件和完整题面是重叠表示。各取实际出现次数的最大值。
        scope_counts = Counter()
        for field in ('givenConditions', 'scopeConditions', 'completeTask'):
            values = mem.get(field) or []
            if isinstance(values, str):
                values = [values]
            counts = Counter()
            for value in values:
                units = Counter(canon(line) for line in sentences(value))
                units[canon(value)] = max(1, units[canon(value)])
                counts.update(units)
            scope_counts |= counts
        out.update(scope_counts)
    out.pop('', None)
    return out


def flat_units(text):
    """把数学式换成规范化内容后按句切，供原题比对。返回 [(原句, 规范化)]。"""
    buf = []
    for k, a, b, c in segments(text):
        buf.append(c if k == 'prose' else ('' if k == 'image' else '⟦' + canon(c) + '⟧'))
    flat = ''.join(buf)
    out = []
    for piece in re.split(r'(?<=[。！？；])|\n\s*\n', flat):
        if piece and piece.strip():
            raw = piece.strip()
            out.append((raw.replace('⟦', '').replace('⟧', ''), canon(raw.replace('⟦', '').replace('⟧', ''))))
    return out


def check_net_question(text, R, originals, figs, material=None):
    """F17。返回 (问题, 须审两份？, 多出的句子)。"""
    hits, extra = [], []
    remaining = Counter(originals)
    requirements = False
    seen_titles = set()
    lines = []

    def check_block():
        for raw, key in flat_units('\n'.join(lines)):
            if raw in R['净题标准要求']:
                continue
            if not requirements and remaining[key] > 0:
                remaining[key] -= 1
            else:
                extra.append(raw)
        lines.clear()

    for line in text.splitlines():
        label = line.strip()
        heading = re.match(r'^#{1,6}\s*(.*)$', label)
        name = heading[1].strip() if heading else label
        instruction = re.match(r'^(?:【作答要求】[：:]?|作答要求(?:[：:]|$))\s*', name)
        if instruction:
            check_block()
            requirements = True
            lines.append(name[instruction.end():])
        elif heading:
            check_block()
            if re.fullmatch(R['净题标题模板'], name):
                if name not in seen_titles and requirements and material:
                    fields, errors = material_fields(material)
                    if not errors and any(name == line.lstrip('#').strip()
                                          for row in fields for line in row['text'].splitlines()):
                        requirements = False
                seen_titles.add(name)
            elif name not in R['净题节名']:
                hits.append(hit('F17', '净题标题或节名不合模板', label[:30]))
        else:
            lines.append(line)
    check_block()
    for sent in extra + [alt for alt, _, _ in images(text)]:
        if re.search(r'参考答案|正确答案|正确选项|答案(?:是|为|[：:])|解题思路|解题步骤|解法[：:]|解析[：:]'
                     r'|选项?\s*[A-DＡ-Ｄ]\s*(?:正确|是对的)|(?:本题|故|所以|应)选(?:择)?\s*[A-DＡ-Ｄ]', sent):
            hits.append(hit('F17', '净题含答案或解法：' + sent[:40]))
        for w in R['提示词']:
            if w in sent:
                hits.append(hit('F17', '原题句以外有提示词“' + w + '”', sent[:30]))
    return hits, bool(extra) or not originals, extra


# ───────────────────────── 公式宽度（F11，四种手机宽度实际渲染） ─────────────────────────
WIDTHS = (320, 375, 390, 430)
_KATEX_DIR = None
_MEASURED = {}


def katex_dir():
    global _KATEX_DIR
    if _KATEX_DIR:
        return _KATEX_DIR
    pack = load_json(KATEX)
    assets = pack['files']
    need(pack.get('版本') == '0.16.47' and len(assets) == 22 and
         {'katex.min.js', 'katex.min.css'} <= set(assets), 'KaTeX所需版本或22份核心资源不符')
    need(sha_text(json.dumps(assets, sort_keys=True)) == pack['packSHA256'], 'KaTeX资源清单指纹不符')
    d = Path(tempfile.mkdtemp(prefix='gate831-katex-'))
    import atexit
    import shutil
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    for name, info in assets.items():
        need(name in ('katex.min.js', 'katex.min.css') or
             re.fullmatch(r'fonts/KaTeX_[A-Za-z0-9_-]+\.woff2', name), 'KaTeX资源路径不符')
        raw = base64.b64decode(info['base64'], validate=True)
        need(sha_bytes(raw) == info['sha256'], 'KaTeX文件指纹不符：' + name)
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(raw)
    _KATEX_DIR = d
    return d


def chrome_path():
    for c in ('/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'):
        if c and Path(c).is_file():
            return c
    return None


def measure_widths(items):
    if not items:
        return {w: [] for w in WIDTHS}
    chrome = chrome_path()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    if not chrome:
        return None
    assets = katex_dir()
    def inline_font(match):
        f = assets / match[1]
        if not f.is_file():
            return 'url(data:,)'
        return 'url(data:font/woff2;base64,' + base64.b64encode(f.read_bytes()).decode() + ')'
    css = re.sub(r'url\((fonts/[^)]+)\)', inline_font, (assets/'katex.min.css').read_text())
    js = (assets/'katex.min.js').read_text()
    results = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, args=['--no-sandbox'])
        try:
            for width in WIDTHS:
                page = browser.new_page(viewport={'width': width, 'height': 800})
                page.set_content('<!DOCTYPE html><meta charset=utf-8><style>body{margin:0;padding:0 16px;font:16px sans-serif}</style><main></main>')
                page.add_style_tag(content=css)
                page.add_script_tag(content=js)
                need(page.evaluate('katex.version') == '0.16.47', '浏览器加载的KaTeX版本不符')
                rows = []
                for i in range(0, len(items), 250):
                    rows.extend(page.evaluate("""async items => {
                        const container = document.querySelector('main');
                        container.replaceChildren();
                        const errors = [];
                        for (const [tex,displayMode] of items) {
                            const el = document.createElement('div');
                            container.appendChild(el);
                            try { katex.render(tex, el, {displayMode, strict:'ignore', throwOnError:true}); errors.push(''); }
                            catch(error) { errors.push(String(error)); }
                        }
                        container.getBoundingClientRect();
                        await document.fonts.ready;
                        return [...container.children].map((el,i) =>
                            [errors[i] ? -1 : el.scrollWidth, el.clientWidth, errors[i]]);
                    }""", items[i:i + 250]))
                results[width] = rows
                page.close()
        finally:
            browser.close()
    return results


_FULL_WIDTH = {}
_RENDERED_CODE = set()
_RENDERED_MATH_TEXT = {}
_DETACHED_PUNCTUATION = {}
PUNCTUATION_READBACK = r"""() => [...document.querySelectorAll('article')].map(article => {
    const walk = document.createTreeWalker(article, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
        acceptNode(node) {
            return node.parentElement?.closest('[data-eq]') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        }
    });
    const detached = new Set();
    let equation = null;
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        if (node.nodeType === Node.ELEMENT_NODE) {
            if (node.matches('[data-eq]')) equation = node.querySelector('.katex-display .katex-html');
            else if (node.matches('img, hr, ul, ol, table, h1, h2, h3, h4, h5, h6')) equation = null;
            continue;
        }
        // 引文、表格或相邻列表项均有自己的正文起点。
        const scope = 'blockquote, li, td, th, dt, dd, pre, figcaption';
        if (equation && node.parentElement.closest(scope) !== equation.closest(scope)) equation = null;
        const start = node.data.search(/[^\s\p{Cf}]/u);
        if (start < 0 || !equation) continue;
        const text = node.data.slice(start);
        // 小数点和数字可被 Markdown 强调拆成两个文本节点。
        // 只在同一段落内向后读，独立图、公式和换行会中断小数。
        let decimal = false;
        if (/^[.．]/u.test(text)) {
            const block = node.parentElement.closest('p, li, td, th, dd, dt, article');
            const tail = document.createRange();
            tail.selectNodeContents(block);
            tail.setStart(node, start + 1);
            const fragment = tail.cloneContents();
            for (const boundary of fragment.querySelectorAll('br, img, [data-eq], p, li, blockquote, table'))
                boundary.replaceWith(' ');
            decimal = /^[0-9０-９]/u.test(fragment.textContent.replace(/^\p{Cf}+/u, ''));
        }
        if (!decimal && /^[，。；：、！？…,:;!?.．]/u.test(text)) {
            const range = document.createRange();
            range.setStart(node, start);
            range.setEnd(node, start + 1);
            if (range.getBoundingClientRect().top >= equation.getBoundingClientRect().bottom - 1)
                detached.add(text[0]);
        }
        equation = null;
    }
    return [...detached];
})"""
MATH_TEXT_READBACK = """() => {
    const separate = new Set(['mfrac', 'msub', 'msup', 'msubsup', 'munder', 'mover',
                              'munderover', 'mtable', 'mtr', 'mtd']);
    const symbols = new Set(['mi', 'mn', 'mo', 'mspace', 'annotation', 'annotation-xml']);
    function text(node) {
        if (node.localName === 'mtext') return node.textContent;
        if (symbols.has(node.localName)) return ' ';
        return [...node.children].map(text).join(separate.has(node.localName) ? ' ' : '');
    }
    return [...document.querySelectorAll('article')].map(article =>
        [...article.querySelectorAll('[data-eq]')].map(equation => {
            const math = equation.querySelector('math');
            return math ? text(math) : '';
        }));
}"""


def layout_articles(bodies, image_url=None):
    """为实际展示及验宽生成同一正文；自定义媒体 URL 仍须绑定原图位置。"""
    import html
    equations,articles=[],[]
    for body in bodies:
        source=[]
        fragments={}
        prefix='GATE'+sha_text(body)[:16]+'X'
        need(prefix not in body,'渲染占位符与原稿冲突')
        for kind,a,b,value in segments(body):
            if kind=='prose':
                source.append(body[a:b]); continue
            marker=prefix+str(len(fragments))+'Z'
            source.append(marker)
            if kind=='image':
                if image_url is None:
                    path=(ROOT/value).resolve()
                    need(value and path.is_relative_to(ROOT) and path.is_file(),'整稿渲染的图片源无效')
                    mime={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.svg':'image/svg+xml'}.get(path.suffix.lower())
                    need(mime,'未登记的图片类型')
                    src='data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode()
                else:
                    src=image_url(a,b,value)
                alt=IMAGE.fullmatch(body[a:b]).group(1)
                fragments[marker]='<img alt="'+html.escape(alt,quote=True)+'" src="'+html.escape(src,quote=True)+'">'
            else:
                fragments[marker]='<span data-eq="%d"></span>'%len(equations)
                equations.append((value,kind=='display'))
        rendered=subprocess.run(['pandoc','-f','commonmark+pipe_tables-raw_html','-t','html5','--wrap=none'],
                                input=''.join(source),text=True,capture_output=True,check=True).stdout
        for marker,fragment in fragments.items():
            need(rendered.count(marker)==1,'整稿渲染漏掉公式或图')
            rendered=rendered.replace(marker,fragment)
        articles.append('<article>'+rendered+'</article>')
    return articles,equations


def measure_bodies(texts):
    """将完整学生正文在同一布局上下文中实渲染。数学式、图片和实际邻接文字共用行宽。"""
    bodies = sorted(set(texts) - set(_FULL_WIDTH))
    if not bodies:
        return
    try:
        from playwright.sync_api import sync_playwright, Error as BrowserError
    except ImportError as exc:
        raise GateError('整稿宽度实测需要 Playwright') from exc
    browser_path = chrome_path()
    need(browser_path, '整稿宽度实测需要 Chromium')
    articles,equations=layout_articles(bodies)
    document=layout.layout_page(articles,equations,katex_dir())
    computed = {body:{} for body in bodies}
    math_text = {}
    detached = {body:set() for body in bodies}
    try:
        with sync_playwright() as engine:
            browser = engine.chromium.launch(executable_path=browser_path,args=['--no-sandbox'])
            try:
                for width in WIDTHS:
                    page=browser.new_page(viewport={'width':width,'height':880},offline=True)
                    page.set_content(document)
                    need(page.evaluate('katex.version')=='0.16.47','整稿实渲染器版本不符')
                    rows=page.evaluate('window.layoutReady')
                    for body,row in zip(bodies,rows,strict=True):
                        computed[body][str(width)]=row
                    if equations:
                        for body, marks in zip(bodies, page.evaluate(PUNCTUATION_READBACK), strict=True):
                            detached[body].update(marks)
                    if width == WIDTHS[0] and equations:
                        for body, row in zip(bodies, page.evaluate(MATH_TEXT_READBACK), strict=True):
                            spans = [(a, b) for kind, a, b, _ in segments(body) if kind in ('inline', 'display')]
                            math_text[body] = [(a, b, value) for (a, b), value in zip(spans, row, strict=True)
                                               if value.strip()]
                    page.close()
            finally:
                browser.close()
    except BrowserError as exc:
        raise GateError('整稿 Chromium 渲染失败：'+str(exc).splitlines()[0]) from exc
    _FULL_WIDTH.update(computed)
    _RENDERED_MATH_TEXT.update(math_text)
    _DETACHED_PUNCTUATION.update(detached)
    for body, article in zip(bodies, articles, strict=True):
        if re.search(r'<(?:pre|code)(?=[\s>])', article):
            _RENDERED_CODE.add(body)


def premeasure(texts):
    texts=list(texts)
    eligible=[]
    for text in texts:
        for _,ref,_ in images(text):
            path=(ROOT/ref).resolve()
            if not ref or not path.is_relative_to(ROOT) or not path.is_file() or path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.svg'):
                break
        else:
            eligible.append(text)
    measure_bodies(eligible)
    items = sorted({(c.strip(),k=='display') for text in texts for k,c in maths(text)} - set(_MEASURED))
    if items:
        res = measure_widths(items)
        if res is not None:
            for i,item in enumerate(items):
                _MEASURED[item] = {str(w):res[w][i] for w in WIDTHS}


def check_width(text, cached=None):
    """核验实际排版的代码格式及 F11 四宽，返回 (问题, 实测记录)。"""
    items = [(c.strip(), k == 'display') for k, c in maths(text)]
    try:
        measure_bodies([text])
    except (GateError,OSError,ValueError) as exc:
        return [hit('F11','本稿完整排版未通过：'+str(exc))], {}
    layout = _FULL_WIDTH[text]
    layout_hits = [hit('F11',f'{w}像素整稿越界、公式解析或图显示失败',str(row)) for w,row in layout.items() if row[1]>row[0] or any(row[2:])]
    for mark in sorted(_DETACHED_PUNCTUATION.get(text, ())):
        layout_hits.append(hit('F11', '独占公式后的句读另起，请将句读纳入该式或改写前后句', mark))
    if text in _RENDERED_CODE:
        layout_hits.append(hit('F06', '整稿实际排版出现代码格式'))
    if not items:
        return layout_hits, dict(整稿=layout)
    pack_sha = load_json(KATEX).get('packSHA256')
    key = sha_text(json.dumps([pack_sha, items], ensure_ascii=False))
    premeasure([text])
    if any(item not in _MEASURED for item in items):
        return [hit('F11', '缺少四宽渲染实测，本端能力未通过')], {}
    res = {str(w):[_MEASURED[item][str(w)] for item in items] for w in WIDTHS}
    if cached and cached != dict(key=key,result=res,整稿=layout):
        return [hit('F11','实际重测结果与声明的缓存不符')], {}
    hits = []
    for w, rows in res.items():
        for (tex, disp), (sw, cw, err) in zip(items, rows):
            if sw == -1:
                hits.append(hit('F11', 'KaTeX 无法渲染：' + err, tex[:40]))
            elif sw > cw:
                hits.append(hit('F11', f'{w}像素宽下横向溢出（{sw}>{cw}）', tex[:40]))
    return layout_hits + hits, dict(key=key, result=res, 整稿=layout)


# ───────────────────────── 草稿 ─────────────────────────
def parse_draft(raw):
    need(raw.startswith('---\n'), '草稿须以“---”开头的教师头开始')
    end = raw.find('\n---\n', 4)
    need(end > 0, '教师头须以单独一行“---”结束')
    header = {}
    for line in raw[4:end].split('\n'):
        if not line.strip():
            continue
        m = re.match(r'^([^：:]+)[：:](.*)$', line)
        need(m, '教师头每行写成“键：值”：' + line[:30])
        header[m.group(1).strip()] = m.group(2).strip()
    return header, raw[end + 5:]


def read_draft(path):
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    need(p.resolve().is_relative_to(ROOT) and not p.is_symlink(), '草稿必须为仓库内的普通文件')
    raw = p.read_bytes().decode('utf-8')
    h, body = parse_draft(raw)
    return p, raw, h, body


def classroom_number(record):
    """既有放行没有单列课堂号，当时显示的编号等于流水。"""
    number = record.get('课堂条号', record['M'])
    need(type(number) is int and 0 < number <= record['M'], '放行的课堂条号无效')
    return number


def reissue_request_number(words):
    """只认一条独立、当次、明示课堂号的重发指令。"""
    if not isinstance(words, str) or any(char in words for char in '\r\n') or command_problems(words, '重发原话'):
        return None
    command = re.fullmatch(r'(?:请(?:你)?[ \t]*)?(?:把[ \t]*)?'
                           r'(?:(?:重发|重新输出|重新发|重新发送|重讲|重新讲|再发)[ \t]*第[ \t]*([1-9][0-9]{0,8})[ \t]*条'
                           r'|第[ \t]*([1-9][0-9]{0,8})[ \t]*条[ \t]*(?:重发|重新输出|重新发|重新发送|重讲|重新讲|再发))'
                           r'[。！!]?\s*', words.strip())
    return int(command.group(1) or command.group(2)) if command else None


REISSUE_REGISTRATION = ('day', 'event', 'segment', 'number', 'afterRelease')


def reissue_position(row, stages):
    stage = row.get('阶段')
    event = stages.get(stage)
    section = row.get('课段') or {}
    segment = section.get('index', row.get('段'))
    if row.get('事件', event) != event or row.get('段', segment) != segment:
        return None
    return (event, segment)


def reissue_scope(sess, rt, reg, registered=None):
    """从已登记的流水截点定位原讲解，并按新放行绑定判定是否完成。"""
    if registered is None:
        registered = rt.get('pendingClassroomReissue')
    if registered is None:
        return None
    need(isinstance(registered, dict) and all(key in registered for key in REISSUE_REGISTRATION),
         '原号重发登记缺日号、活动、段、课堂号或流水截点')
    request = {key: registered[key] for key in REISSUE_REGISTRATION}
    day, event, segment, number, cutoff = request.values()
    need(type(day) is int and day > 0, '原号重发登记日号无效')
    if day != sess['day'] or day != rt.get('day'):
        return None
    stages = {stage['stageId']: stage['activityId'] for stage in day_stages(reg, day)}
    need(isinstance(event, str) and event in stages.values(), '原号重发登记活动不在当日日表')
    if stages.get(rt.get('currentStageId')) != event:
        return None
    releases = sess['releases']
    need(all(type(item) is int and item > 0 for item in (segment, number, cutoff))
         and cutoff <= len(releases), '原号重发登记的段、课堂号或流水截点无效')
    originals = [row for row in releases[:cutoff] if row.get('类型') == '讲解' and row.get('day') == day
                 and classroom_number(row) == number and reissue_position(row, stages) == (event, segment)]
    need(len(originals) == 1, '登记截点之前找不到唯一的同活动同段原课堂放行')
    original = originals[0]
    need(type(original['M']) is int and 0 < original['M'] <= cutoff
         and releases[original['M'] - 1] == original, '原讲解流水与会话原位置不符')
    origin = dict(key=f"release:{day}:{original['M']}", stage=original['阶段'],
                  releaseSHA256=evidence.digest(original), draftSHA256=original['草稿SHA256'],
                  bodySHA256=original['正文SHA256'], payloadSHA256=original['投递SHA256'])
    for row in releases[cutoff:]:
        binding = row.get('原号重发') or {}
        if (row.get('类型') == '重讲' and row.get('day') == day and row['M'] > cutoff
                and row.get('阶段') == origin['stage'] and row.get('课堂条号') == row.get('重发原条') == number
                and row.get('事件', event) == event and row.get('段', segment) == segment
                and row.get('正文SHA256') == origin['bodySHA256']
                and row.get('投递SHA256') == origin['payloadSHA256']
                and binding.get('登记') == request and binding.get('原稿') == origin):
            return request, origin, row
    return request, origin, None


def current_reissue_registration(sess, rt, reg, number, stage):
    """从受控预约前的原放行前缀确定本次登记，无需改运行账。"""
    day = sess['day']
    stages = {row['stageId']: row['activityId'] for row in day_stages(reg, day)}
    event = stages.get(stage)
    need(day == rt.get('day') and event and event == stages.get(rt.get('currentStageId')),
         '须先在本段原号重发：原讲解阶段不属于当前活动')
    releases = sess['releases']
    originals = [row for row in releases if row.get('类型') == '讲解' and row.get('阶段') == stage
                 and row.get('day') == day and classroom_number(row) == number]
    need(len(originals) == 1, '本段找不到唯一的原号讲解')
    position = reissue_position(originals[0], stages)
    need(position and type(position[1]) is int and position[1] > 0, '原号讲解缺明确的课段身份')
    return dict(day=day, event=event, segment=position[1], number=number, afterRelease=len(releases))


def unused_reissue_student(sess, student_id):
    for row in sess['releases']:
        old = (row.get('原号重发') or {}).get('学生消息') or {}
        if old.get('id') == student_id and old.get('side', row.get('端')) == sess['side']:
            raise GateError('这条学生原话已用于一次原号重发；仅可核回原投递')


def reissue_next_step(sess, rt):
    """报告与放行入口共用同一原号重发判断。"""
    try:
        reg = registry()
        registered = rt.get('pendingClassroomReissue')
        if registered is None:
            last = next((row for row in reversed(sess['releases'])
                         if row.get('类型') not in ('事务', '接手报告')), {})
            registered = (last.get('原号重发') or {}).get('登记')
            if not registered:
                return ''
        scope = reissue_scope(sess, rt, reg, registered)
        if scope is None:
            return ''
        request, _, delivered = scope
        number = request['number']
        if delivered is None:
            return f'下一步：等学生明确要求重发第{number}条，再从该条开头原号重发'
        if not any(r.get('类型') not in ('事务', '接手报告')
                   for r in sess['releases'][delivered['M']:]) and not waiting_submissions(sess, rt):
            need(delivered['M'] <= len(delivered_session_receipts(sess)), '原号重发缺实际收件回执')
            return f'下一步：第{number}条已原号重发，等学生作答'
    except (GateError, ValueError, KeyError, TypeError) as exc:
        return '下一步：核回原号重发登记和原放行（' + str(exc) + '）'
    return ''


def reissue_intent(sess, rt, reg, header, student_prev, body):
    typ, stage = header.get('类型'), header.get('阶段')
    text = header.get('学生原话', '')
    raw_number = header.get('重发原条', '')
    scope = reissue_scope(sess, rt, reg)
    if not raw_number and (scope is None or scope[2] is not None or typ in ('事务', '接手报告')):
        need(typ in ('事务', '接手报告') or not (reissue_request_number(text) or reissue_request_number(student_prev)),
             '编号重发须使用已登记的原号重发，并填写“重发原条”')
        return None
    if scope is None and raw_number:
        number = reissue_request_number(text)
        need(typ == '重讲' and number and raw_number == str(number),
             '原号重发须使用明确的同号原话及对应稿头')
        registered = current_reissue_registration(sess, rt, reg, number, stage)
        scope = reissue_scope(sess, rt, reg, registered)
    need(scope is not None and scope[2] is None, '当前没有待办理的同段原号重发登记')
    request, origin, _ = scope
    need(typ == '重讲' and stage == origin['stage'] and raw_number == str(request['number']),
         f"须先在本段原号重发第{request['number']}条")
    student_event = header.get('学生事件', '')
    need(reissue_request_number(text) == request['number'] and text == student_prev
         and re.fullmatch(r'[^\s]{1,200}', student_event),
         '原号重发须逐字引用用户当次明确指明同一条号的原话，并填写其学生事件号')
    need(sha_text(body) == origin['bodySHA256'], '原号重发须逐字使用原放行正文')
    unused_reissue_student(sess, student_event)
    return {'登记': request, '原稿': origin, '学生消息': {'side': sess['side'], 'id': student_event, 'text': text}}


def reissue_release_number(sess, rt, reg, typ, stage, body, extra):
    """直达放行入口也只能发本次登记的原正文，由收件端再核用户事件。"""
    scope = reissue_scope(sess, rt, reg)
    binding = extra.get('原号重发')
    need(binding is None or isinstance(binding, dict), '原号重发绑定格式不符')
    if scope is None and binding is not None:
        number = extra.get('重发原条')
        need(type(number) is int and number > 0 and typ == '重讲', '原号重发缺合法课堂条号')
        registration = current_reissue_registration(sess, rt, reg, number, stage)
        scope = reissue_scope(sess, rt, reg, registration)
    if scope is None or scope[2] is not None or typ in ('事务', '接手报告'):
        need(binding is None and '重发原条' not in extra and '课堂条号' not in extra,
             '当前没有待办理的同段原号重发登记')
        return None
    request, origin, _ = scope
    student = (binding or {}).get('学生消息') or {}
    need(typ == '重讲' and stage == origin['stage'] and binding is not None and isinstance(student, dict)
         and binding.get('登记') == request and binding.get('原稿') == origin
         and extra.get('重发原条') == request['number'] == extra.get('课堂条号')
         and reissue_request_number(student.get('text')) == request['number']
         and student.get('side') == sess['side']
         and type(student.get('id')) is str and bool(student['id'])
         and sha_text(body) == origin['bodySHA256'],
         f"须先按用户明确原话重发本段第{request['number']}条，再核答或继续")
    unused_reissue_student(sess, student['id'])
    return request['number']


def printable(body, day, m):
    return body + '\n\n✅ 第%d天·第%d条' % (day, m)


def print_delivery(body, day, m):
    """打印放行原文，并附 Claude 端发送顺序（数学二教训 J1/J5）：文字段用 SendUserMessage 逐字照贴，
    〔发图〕处用 SendUserFile 发所列文件（宽图为留白副本）；GPT 端照原文整条发送。"""
    text = printable(body, day, m)
    print(text)
    manifest = attachment_manifest(body)
    if not manifest:
        return
    print('\n——— Claude 端发送顺序（文字逐字照贴，图按位置发，不加任何别的话）———')
    pos = 0
    for k, item in enumerate(manifest, 1):
        chunk = body[pos:item['start']].strip('\n')
        if chunk.strip():
            print('〔文字段〕\n' + chunk + '\n〔以上一段文字〕')
        print('〔发图〕' + item['path'])
        pos = item['end']
    tail = text[pos:].strip('\n')
    if tail.strip():
        print('〔文字段〕\n' + tail + '\n〔以上一段文字〕')
    print('——— 发送结束 ———')


def attachment_manifest(body):
    result = []
    generated = {}
    for image in IMAGE.finditer(body):
        source = image_source_path(image.group(2))
        path = ROOT / source
        need(not re.match(r'^[A-Za-z]:', source) and not Path(source).is_absolute()
             and '..' not in Path(source).parts and path.resolve().is_relative_to(ROOT)
             and path.is_file() and not path.is_symlink(), '图片不在登记的仓库普通文件中')
        data = path.read_bytes()
        entry = dict(path=source, sha256=sha_bytes(data), start=image.start(), end=image.end())
        copy = outbound_copy(source, data=data, generated=generated)
        if copy:
            entry.update(path=copy['path'], sha256=copy['sha256'], 原图=source, 原图SHA256=entry['sha256'], 留白=copy['留白'])
        result.append(entry)
    return result


OUTBOUND = G / '出站图'


def outbound_target(source, digest):
    return OUTBOUND / (digest[:16] + '-' + Path(source).name)


def attachment_original(row):
    """从原信封读取图的登记身份。历史回执不能依赖后来检出的图片。"""
    fields = {'path', 'sha256', 'start', 'end'}
    need(isinstance(row, dict) and set(row) in (fields, fields | {'原图', '原图SHA256', '留白'})
         and type(row['start']) is int and type(row['end']) is int
         and isinstance(row['sha256'], str) and re.fullmatch(r'[a-f0-9]{64}', row['sha256']),
         '原投递附件字段、图位或指纹无效')
    if '原图' not in row:
        return row['path'], row['sha256']
    source, digest, offsets = row['原图'], row['原图SHA256'], row['留白']
    need(isinstance(source, str) and isinstance(digest, str) and re.fullmatch(r'[a-f0-9]{64}', digest)
         and row['path'] == outbound_target(source, digest).relative_to(ROOT).as_posix()
         and isinstance(offsets, list) and len(offsets) == 2 and all(type(n) is int and n > 0 for n in offsets),
         '留白附件与原图登记身份不同')
    return source, digest


def outbound_copy(source, create=False, *, data=None, generated=None):
    """数学二教训 D1：左右边带有图形的图，手机会裁边。发送时改发四周加底色留白的出站副本，
    原像素逐点保留；副本须事先用“出站图”命令生成并随仓库提交，发送时只核不写。"""
    if not source.lower().endswith('.png'):
        return None
    if data is None:
        data = (ROOT / source).read_bytes()
    # 一次清单内复用精确原/副本字节的像素核验；各图位照常读取当前两份文件并核提交。
    if generated is not None and data in generated:
        made, verified_copies = generated[data]
    else:
        try:
            made = margins.padded(data)
        except margins.PNGError as exc:
            raise GateError('图片格式无法核查留白：' + source + '；' + str(exc)) from exc
        if made is not None:
            need(margins.preserved(data, *made), '出站留白副本与原图确定性生成结果不符：' + source)
        verified_copies = set()
        if generated is not None:
            generated[data] = (made, verified_copies)
    if made is None:
        return None
    out, offset = made
    target = outbound_target(source, hashlib.sha256(data).hexdigest())
    if create and not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(out)
    need(target.is_file() and not target.is_symlink() and target.resolve().is_relative_to(ROOT),
         '该图需要仓内普通文件作为留白副本；先核对“出站图”生成的文件：' + source)
    name, stored = rel(target), target.read_bytes()
    if not create:
        need(stored == head_bytes(name), '出站留白副本与已提交的精确字节不同：' + name)
    if stored not in verified_copies:
        need(margins.same_padded_png(stored, out), '出站留白副本与原图确定性生成结果不符：' + name)
        verified_copies.add(stored)
    return dict(path=name, sha256=sha_bytes(stored), 留白=list(offset))


def cmd_outbound_images(a):
    figs = figure_registry(registry())
    made = 0
    for source in sorted(figs):
        if (ROOT / source).is_file() and outbound_copy(source, create=True):
            made += 1
    print('需要留白副本的已登记图：%d 张，副本在 %s' % (made, rel(OUTBOUND)))
    return 0

def session_path(day):
    return SESS / ('第%02d天.json' % day)


def checked_session_day(session, day):
    need(isinstance(session, dict) and type(session.get('day')) is int and session['day'] == day,
         '会话的课程日号与应核日期不符：第%d天' % day)
    return session


def load_session(day):
    session = load_json(session_path(day), default={'day': day, 'segments': [], 'releases': [], 'receipts': [],
                                                    'state': 'none'})
    return checked_session_day(session, day)


def save_session(s):
    save_json(session_path(s['day']), s)


def current_session():
    files = sorted(SESS.glob('第*天.json'))
    need(files, '还没有会话：先运行“开课”')
    path = files[-1]
    day = re.fullmatch(r'第([0-9]+)天\.json', path.name)
    need(day and session_path(int(day[1])) == path, '会话文件须按课程日号命名')
    s = load_session(int(day[1]))
    need(s.get('state') in ('open', '日结中', '待换日'), '当前没有打开的会话：先运行“开课”')
    return s


def append_requirements():
    path = ADD/'课中新要求.json'
    rows = load_json(path, default={'items': []})['items']
    saved = head_json(rel(path),default={'items':[]})['items']
    need(isinstance(rows,list) and rows[:len(saved)] == saved, '课堂要求原事件或已保存顺序被改动')
    for index, row in enumerate(rows):
        if '宿主登记号' not in row:
            need(index < len(saved), '新增要求缺原宿主登记凭据，不能应用或保存')
            payload = dict(event=row, priorSHA256=evidence.digest(rows[:index]))
            legacy_side = (head_json(rel(session_path(row['天'])),default={}) or {}).get('side')
            proof = native_ok(legacy_side, 'read-legacy-requirement-event', payload)
            need(proof.get('readOnly') is True and proof.get('boundPayloadSHA256')==evidence.digest(payload),
                 '旧课堂要求未核回真实原话和当时生效落点')
            continue
        need(row.get('登记端') in ('GPT','Claude') and row.get('前缀SHA256')==evidence.digest(rows[:index])
             and isinstance(row['宿主登记号'],str) and row['宿主登记号'].strip(), '课堂要求的宿主登记号、前缀或端不符')
        event = {k:v for k,v in row.items() if k!='宿主登记号'}
        proof = native_ok(row['登记端'],'read-requirement-event',dict(eventId=row['宿主登记号'], event=event))
        need(proof.get('readOnly') is True and proof.get('eventId')==row['宿主登记号']
             and proof.get('boundPayloadSHA256')==evidence.digest(event), '课堂要求不能从原宿主逐字核回')
    return rows


def requirement_types(row):
    scope = set(row.get('类型') or (*ONSPOT_TYPES, *SEALED_TYPES, *NO_REVIEW))
    if '小结' in scope:
        scope.add('同型框架')
    return scope


def requirement_scopes(reqs):
    active = {}
    for row in reqs:
        superseded = row.get('取代')
        scope = requirement_types(row)
        if superseded in active:
            old, remaining = active[superseded]
            # 已登记的旧事件保留原有整条取代含义。
            remaining = remaining - scope if row.get('取代按类型') is True else set()
            if remaining:
                active[superseded] = old, remaining
            else:
                del active[superseded]
        active[row['id']] = row, scope
    return active


def active_requirements(reqs=None, *, typ=None):
    # 供放行和逐稿审查使用的都是宿主登记原事件。范围计算只决定是否纳入。
    active = requirement_scopes(append_requirements() if reqs is None else reqs)
    return [row for row, remaining in active.values() if typ is None or typ in remaining]


def release_requirement_scope(reqs, typ):
    active = requirement_scopes(reqs)
    if any(typ in requirement_types(row) and typ not in remaining for row, remaining in active.values()):
        return dict(type=typ, requirementPrefix=reqs,
                    effectiveRequirementIds=[row['id'] for row, remaining in active.values() if typ in remaining])
    return None


def practice_feedback(row, sessions):
    citations = row.get('证据')
    need(isinstance(citations, list) and citations and all(isinstance(c, str) and c.strip() for c in citations),
         '有效做法须引用原放行编号和学生的实际回应')
    points = dict.fromkeys((int(day), int(number)) for citation in citations
                           for day, number in re.findall(r'第([0-9]+)天·第([0-9]+)条', citation))
    need(points and all(day > 0 and number > 0 for day, number in points),
         '有效做法证据须引用“第N天·第M条”的真实放行编号')
    facts = {key: value for key, value in row.items() if key != '反馈凭据'}
    proofs = []
    for day, number in points:
        if day not in sessions:
            session = load_session(day)
            need(session.get('releases'), '有效做法引用的课程日没有放行记录')
            remote_session(session)
            sessions[day] = session, existing_delivery_receipts(session)
        session, receipts = sessions[day]
        need(number <= len(receipts), '有效做法引用的放行编号不存在')
        record, receipt = session['releases'][number - 1], receipts[number - 1]
        release = dict(key='release:%d:%d' % (day, number), messageId=receipt['messageId'],
                       payloadSHA256=record['投递SHA256'], releaseSHA256=evidence.digest(record))
        payload = dict(practice=facts, release=release)
        reply = native_ok(record.get('端') or session.get('side'), 'read-practice-feedback', payload)
        message = reply.get('studentMessage')
        need(isinstance(message, dict), '宿主未读回学生的原消息')
        text, attachments = message.get('text', ''), message.get('attachmentRefs', [])
        need(reply.get('readOnly') is True and reply.get('boundPayloadSHA256') == evidence.digest(payload)
             and reply.get('teacherDelivered') is True and reply.get('afterRelease') is True
             and reply.get('sameConversation') is True and reply.get('supportsPractice') is True
             and message.get('role') == 'student'
             and isinstance(message.get('messageId'), (str, int)) and not isinstance(message['messageId'], bool)
             and message['messageId'] and message['messageId'] != receipt['messageId']
             and isinstance(text, str) and isinstance(attachments, list) and (text.strip() or attachments)
             and isinstance(reply.get('feedbackEvidenceId'), str) and reply['feedbackEvidenceId'].strip(),
             '有效做法须由宿主读回原放行之后、同一课堂中支持该做法的真实学生回应')
        if attachments:
            need(reply.get('inspectedAttachmentsSHA256') == evidence.digest(attachments)
                 and not class_gate().check_attachment_refs(message), '有效做法引用的学生回应缺实际附件原件核对')
        proofs.append(dict(放行=release, 学生原话号=message['messageId'],
                           原话SHA256=evidence.digest(student_message_bytes(message)),
                           原生反馈号=reply['feedbackEvidenceId']))
    return proofs


_PRACTICE_CACHE = None


def practices():
    path = ADD / '已验证有效做法.json'
    raw = path.read_bytes() if path.is_file() else b'{"items": []}'
    if _PRACTICE_CACHE is not None and raw in _PRACTICE_CACHE:
        return _PRACTICE_CACHE[raw]
    current = json.loads(raw.decode('utf-8-sig'))
    baseline = head_json(rel(path), default={'items': []})
    need(isinstance(current, dict) and isinstance(baseline, dict), '有效做法追加文件格式无效')
    rows, saved = current.get('items'), baseline.get('items')
    need(isinstance(rows, list) and isinstance(saved, list) and rows[:len(saved)] == saved,
         '已验证有效做法只许追加，原记录不可改动')
    sessions, ids = {}, set()
    for index, row in enumerate(rows):
        need(isinstance(row, dict) and isinstance(row.get('做法'), str) and row['做法'].strip()
             and isinstance(row.get('id'), str) and row['id'].strip() and row['id'] not in ids,
             '有效做法须有唯一编号和实际正文')
        ids.add(row['id'])
        old_format = '反馈凭据' not in row
        need(not old_format or index < len(saved), '新增有效做法缺少宿主反馈凭据')
        proofs = practice_feedback(row, sessions)
        need(old_format or row['反馈凭据'] == proofs, '已验证有效做法的宿主原反馈与引用不符')
    if _PRACTICE_CACHE is not None:
        _PRACTICE_CACHE[raw] = rows
    return rows


def receipt_now():
    return class_gate().read_r11_day_receipt()


def pending_stage_ids(reg, rec):
    """当前未完清单 → 阶段 ID 集合（ASSESSMENT 映射到 learningTasks 的 checkStageId）。"""
    tasks = {t['taskId']: t for t in reg.get('learningTasks', [])}
    out = set()
    for c in rec.get('pendingCandidates', []):
        cid = c.get('id', '')
        if cid.startswith('STAGE:'):
            out.add(cid[6:])
        elif cid.startswith('ASSESSMENT:'):
            tid = cid[len('ASSESSMENT:'):]
            if tid.startswith('GUIDED:'):
                tid = tid[len('GUIDED:'):]
            t = tasks.get(tid) or tasks.get('GUIDED:' + tid)
            if t and t.get('checkStageId'):
                out.add(t['checkStageId'])
            else:
                for cand in (tid, tid.split(':', 1)[-1]):
                    out.add(cand)
    return out


def restart_active(rt):
    return load_module('开课简报.py', 'gate831_brief_restart').restart_active(rt)


MESSAGE_KINDS_NONE = ('freeze-draft',)


def stage_has_message(reg, st):
    if st.get('kind') in MESSAGE_KINDS_NONE:
        return False
    for m in reg['materials']:
        if m.get('stageId') == st['stageId']:
            role = m.get('role', '')
            if not any(t in role for t in ('locate', 'inspect', 'freeze', 'response')):
                return True
    return False


def sealed_lesson_backtrack(record):
    return record.get('类型') == '讲解' and bool(record.get('封存序号')) and '倒退依据' in record


def question_release_stages(record, reg=None, *, replay=False):
    """旧独发题面继续使用原阶段；内嵌接手题从实际讲解原正文核回。"""
    if record.get('类型') in ('净题', '接手题'):
        stage = record.get('阶段')
        need(isinstance(stage, str) and stage.strip(), '独发题放行缺作答阶段')
        return (stage,)
    if sealed_lesson_backtrack(record) and not replay:
        return ()
    bindings = record.get('接手题绑定') or []
    if record.get('类型') != '讲解':
        need(not bindings, '内嵌接手题须绑定原讲解放行')
        return ()
    source = record.get('来源', '')
    if not record.get('草稿'):
        need(not bindings and HANDOFF_JOIN not in source, '内嵌接手缺原讲解草稿或接手题绑定')
        return ()
    _, raw, header, body = read_draft(record['草稿'])
    if not bindings and all(HANDOFF_JOIN not in value for value in (source, header.get('来源', ''))):
        return ()
    need(isinstance(bindings, list) and bindings, '组合来源的讲解缺接手题绑定')
    need(sha_text(raw) == record.get('草稿SHA256') and sha_text(body) == record.get('正文SHA256'),
         '原讲解草稿、实际完整正文与放行指纹不同')
    reg = registry() if reg is None else reg
    source = header.get('来源', '')
    need(header.get('阶段') == record.get('阶段') and source == record.get('来源', source)
         and HANDOFF_JOIN in source, '内嵌接手须回到同一讲解原稿的组合来源')
    expected, _, _, teacher = project_source(source, reg, record['day'])
    prompt, _, _, question = project_source(source.split(HANDOFF_JOIN)[1], reg, record['day'])
    need(expected == body and teacher['stageId'] == record['阶段']
         and bindings == [handoff_binding(question,prompt)], '接手题绑定与原登记讲解、整道原题或实际放行字节不同')
    return (question['stageId'],)


def answering_now(rt, sess):
    attempts = rt.get('activeAttempts') or {}
    if any(a.get('writeClosed') is not True for a in attempts.values()):
        return True
    for record in reversed(sess['releases']):
        stages = question_release_stages(record)
        if stages:
            closed = {(binding.get('writeStageId'),binding.get('attemptId'))
                      for fd in (rt.get('frozenDrafts') or {}).values() if (binding := fd.get('taskBinding'))}
            return any(not (active := attempts.get(stage, {})).get('writeClosed')
                       or (stage, active.get('attemptId')) not in closed for stage in stages)
    return False


def independent_question_problems(reg, rt, sess, typ, stage):
    """乙型从发题到冻结、逐输出核清分两段；甲型接手仍按原规则。"""
    if typ in ('事务', '接手报告') or (typ == '收口' and sess.get('state') == '日结中'):
        return []
    active = rt.get('activeAttempts') or {}
    opened = {sid for sid, attempt in active.items() if attempt.get('writeClosed') is not True}
    last = next((r for r in reversed(sess['releases']) if r.get('类型') in ('净题', '接手题')), {})
    if not opened and last.get('类型') != '净题':
        return []
    material_ids = {m['materialId'] for m in reg['materials'] if m.get('audience') == 'student'
                    and m.get('contentType') == 'netQuestion'}
    independent = {p['stage'] for p in prepared_plan(sess['day']).values()
                   if p['kind'] == '净题' and p['material_id'] in material_ids}
    sent = last.get('阶段') if last.get('类型') == '净题' else None
    relevant = opened & independent
    if sent in independent:
        relevant.add(sent)
    if not relevant:
        return []
    drafts = {}
    submission_index(rt, include_history=False, drafts=drafts)
    for sid in sorted(relevant):
        attempt = active.get(sid, {})
        frozen = {ident: fd for ident, fd in drafts.items()
                  if ident[3] == sid and ident[2] == attempt.get('attemptId')}
        if attempt.get('writeClosed') is not True or not frozen:
            if typ == '净题' and stage == sid and sent != sid:
                continue
            return [hit('F27', '本次独立作答尚未冻结，只能发本题题面或合规事务')]
        if typ in CHECK_TYPES and all(ident[4] == stage for ident in frozen):
            continue
        issues = answer_release_problems(sess, reg, rt, frozen)
        if issues:
            return issues
    return []


def pending_feedback_problems(reg, rt, sess, typ):
    """已收到的真实终稿须先有单独核答，半稿与读题交流维持原路径。"""
    if typ in (*CHECK_TYPES, '事务', '接手报告') or (typ == '收口' and sess.get('中停')):
        return []
    attempts = rt.get('activeAttempts') or {}
    stages = {stage for record in sess['releases'] for stage in question_release_stages(record, reg)}
    drafts = {}
    submission_index(rt, include_history=False, drafts=drafts)
    current = {ident for ident, draft in drafts.items()
               if ident[3] in stages and attempts.get(ident[3], {}).get('attemptId') == ident[2]
               and draft.get('submittedAsFinal') is True and (draft.get('intentReview') or {}).get('intent') == 'final'}
    if not current and not any((row.get('收稿凭据') or {}).get('intent') == 'final' for row in sess['releases']):
        return []
    unfrozen = {}
    _, received, checked, _ = submission_events(sess, rt, reg, unfrozen)
    if unfrozen or (current | set(received)) - checked.keys():
        return [hit('F27', '本次已交最终稿须先单独核答全部输出，再发得分率、后续讲解或小结')]
    return []


def released_stages(sess_list, reg=None):
    out = set()
    for s in sess_list:
        for r in s['releases']:
            if r.get('阶段'):
                out.add(r['阶段'])
            if r.get('接手题绑定'):
                out.update(question_release_stages(r, reg))
    return out


def progress_check(reg, rt, rec, sess, stage_id, typ, back_words, resend_reason, restart_review_ok):
    """F21。返回问题列表。"""
    if typ == '开场':
        return [hit('F21', msg) for msg in opening_position_problems(rt, sess, stage_id, back_words or resend_reason)]
    if typ in ('事务', '接手报告', '昨日改进', '收口', '续段开场', '周复盘', '读题快练', '答疑', '专练'):
        return []
    if not stage_id:
        return [hit('F21', '这类消息须在教师头写“阶段”')]
    day = sess['day']
    stages = day_stages(reg, day)
    ids = [s['stageId'] for s in stages]
    if stage_id not in ids:
        return [hit('F21', '阶段不属于第%d天：%s' % (day, stage_id))]
    pend = pending_stage_ids(reg, rec)
    rel = released_stages([sess], reg)
    rs = restart_active(rt)

    def satisfied(st):
        if not stage_has_message(reg, st):
            return True
        if rs and st.get('kind') == 'teach-demonstrate':
            return st['stageId'] in rel
        return st['stageId'] not in pend
    first = next((s for s in stages if not satisfied(s)), None)
    if first and first['stageId'] == stage_id:
        return []
    if stage_id in rel and stage_id == rt.get('currentStageId'):
        return []
    if restart_review_ok:
        return []
    if typ in ('净题',) and resend_reason and stage_id in rel:
        return []
    idx = ids.index(stage_id)
    if first is None or idx < ids.index(first['stageId']):
        if back_words:
            return []
        return [hit('F21', '倒退到更早阶段须在教师头写“倒退原话”（学生上条消息的原话）')]
    return [hit('F21', '跳过了未完成的阶段：%s（当前应先发 %s）' % (stage_id, first['stageId']))]


def stage_frozen_keys(reg,stage_id,material=None):
    keys = set()
    for m in ([material] if material is not None else reg['materials']):
        if m.get('stageId') == stage_id:
            keys.update(m.get('requiresAllFrozenDrafts') or [])
            if m.get('requiresFrozenDraft'):
                keys.add(m['requiresFrozenDraft'])
    if material is not None and keys:
        return keys
    for task in reg.get('learningTasks', []):
        if task.get('checkStageId') == stage_id and task.get('freezeMilestoneId'):
            keys.add(task['freezeMilestoneId'])
    return keys


def frozen_for_stage(reg, rt, stage_id):
    keys=stage_frozen_keys(reg,stage_id)
    if not keys:
        return False
    drafts = rt.get('frozenDrafts') or {}
    return all(isinstance(drafts.get(k),dict) and drafts[k].get('frozen') is True for k in keys)

def state_snapshot(reg, rt, rec, sess, rv, reqs=None):
    if reqs is None:
        reqs = append_requirements()
    st = dict(runtimeSHA256=sha_file(ROOT / RUNTIME), day=rt.get('day'), currentStageId=rt.get('currentStageId'),
              pending=sorted(pending_stage_ids(reg, rec)), frozenKeys=sorted((rt.get('frozenDrafts') or {}).keys()),
              releasedStages=sorted(released_stages([sess])), count=len(sess['releases']),
              requirements=[r['id'] for r in active_requirements(reqs)], requirementsCount=len(reqs),
              requirementsSHA256=evidence.digest(reqs), practices=[p['id'] for p in practices()],
              rulesVersion=rv, ruleHead=git('rev-parse','HEAD').strip(),
              previousPost=(sess['releases'][-1]['放行后摘要'] if sess['releases'] else None),
              answering=answering_now(rt, sess))
    return st


def token():
    f = git_dir() / SESSION_TOKEN
    return f.read_text(encoding='utf-8').strip() if f.is_file() else ''


def sign(record):
    body = json.dumps({k: v for k, v in record.items() if k != 'hmac'}, ensure_ascii=False, sort_keys=True)
    return hmac.new(token().encode(), body.encode(), hashlib.sha256).hexdigest()


def local_log_append(line):
    with open(git_dir() / LOCAL_LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
        f.flush()
        os.fsync(f.fileno())


def local_log():
    p = git_dir() / LOCAL_LOG
    return [l for l in p.read_text(encoding='utf-8').split('\n') if l] if p.is_file() else []


# ───────────────────────── 过闸：取（封存）与核（当场） ─────────────────────────
LECTURE_TYPES = ('开场', '续段开场', '讲解', '重讲', '专练', '补救')
CHECK_TYPES = ('核答反馈', '纯判定', '核答材料')
NO_REVIEW = ('事务', '接手报告', '纯判定')
ONSPOT_TYPES = ('昨日改进', '续段开场', '读题核对', '核答反馈', '纯判定', '得分率', '答疑', '重讲', '补救', '读题快练',
                '专练', '周复盘', '小结', '收口', '事务')
SEALED_TYPES = ('开场', '讲解', '接手题', '净题', '规范答卷', '小结', '同型框架', '核答材料', '补救')


def rule_files():
    R = rules()
    monitored = R['监控']
    files = set(monitored['markdown']) | set(monitored['节选']) | set(monitored['json']) | set(monitored['三表'])
    files.update((rel(RULES), rel(KATEX), rel(EXPLAIN), rel(Path(__file__)), '发送闸门/放行证据.py','发送闸门/历史纠正.py','发送闸门/经济学核验.py','发送闸门/冷读.py','发送闸门/图片边距.py','发送闸门/完整正文排版.py',ECON_RULES,'发送闸门/日计划组装.py','发送闸门/逐日备课.py','发送闸门/普通日续时宿主接线.py', SYNC, CLASS_GATE, EXTRACTOR))
    files.add(D1_FEEDBACK)
    files.update(('发送闸门/主控指令.py', '发送闸门/分角色派工.py', '发送闸门/独审派工.py', '发送闸门/双审返修.py'))
    files.update(rel(ADD / n) for n in APPEND_FILES if n not in LEDGER_FILES)
    return sorted(files)


def rule_manifest():
    return {f: sha_file(ROOT / f) if (ROOT / f).is_file() else None for f in rule_files()}


def rules_version(R=None):
    return evidence.digest(rule_manifest())


def head_rules_differ():
    for name, hashed in rule_manifest().items():
        old = head_bytes(name)
        if (sha_bytes(old) if old is not None else None) != hashed:
            return True
    return False

def require_confirmed_review_rules(draft):
    """新出卷和派人前核现行规则，历史原件的核回仍按原签。"""
    problems = mapping_problems()
    need(not problems, '新派工规则未确认：' + '；'.join(f'{kind}｜{item["id"]}' for kind, item in problems[:4]))
    if not head_rules_differ():
        return
    path, _, header, _ = read_draft(draft)
    today_draft = path.parent.parent == SESS / '草稿' and review_folder(path.parent)
    typ = header.get('类型')
    sess = load_session(int(path.parent.name[1:-1])) if today_draft and typ in ('收口', '事务') else {}
    need(sess.get('state') == '日结中', '新派工规则或程序与 HEAD 不同：规则改动先保存再出包或派发')
    dayend_rule_payload(sess, typ)


def slots_in(body, R):
    out = []
    for pat in R['槽位正则'].values():
        out += re.findall(pat, body)
    return out


def economics_local(body,typ,stage='',source=''):
    result=economics.validate_local(body,stage or '',source or '',typ,load_json(ECON_RULES)['题簇'],ROOT)
    # 验证教师的数学断言。纯判定引用中的原错答仍要保真。
    if typ!='纯判定':
        statements=re.sub(r'〈[^〈〉]*〉','',body) if typ in CHECK_TYPES else body
        checks,errors=economics.arithmetic_claims(maths(statements))
        result['逐项实算'].extend(checks)
        result['失败'].extend(errors)
    return result


def economics_evidence(raw,body,typ,stage,source,side,reviews,assessment=None):
    if typ in ('事务','接手报告'):
        return {}
    calculated=economics_local(body,typ,stage,source)
    need(not calculated['失败'],'；'.join(calculated['失败']))
    payload=dict(草稿SHA256=sha_text(raw),正文SHA256=sha_text(body),题源=source,阶段=stage,类型=typ,
                 题簇SHA256=sha_file(ROOT/ECON_RULES),核验器SHA256=sha_file(G/'经济学核验.py'),
                 独立复算=calculated,审查运行=[r.get('runId') for r in reviews])
    # 由可信题源服务签发，要求逐条绑定原题条件、输出和推导；两份消息审查一致不构成金标准。
    if assessment is not None:
        payload['逐输出核答']=assessment
        if assessment.get('照片原件'):
            observation = registered_photo_observation(assessment['作答绑定'])
            if observation:
                payload['既有课堂观察'] = observation
    result=native_ok(side,'verify-economics',payload)
    for key in ('goldId','sourceEvidenceId','verifierRunId','verifierPrincipal','claimSetSHA256'):
        need(isinstance(result.get(key),str) and result[key].strip(),'独立经济学核验证据缺失：'+key)
    need(result['verifierRunId'] not in payload['审查运行'] and result['verifierPrincipal'] not in {r.get('principal') for r in reviews}
         and result.get('independentOfDraftAndReviews') is True and result.get('allClaimsAndConditionsVerified') is True
         and result.get('boundPayloadSHA256')==evidence.digest(payload), '经济学核对缺独立来源或未覆盖全部实际断言与边界')
    assertions=result.get('claims')
    need(isinstance(assertions,list) and assertions and evidence.digest(assertions)==result['claimSetSHA256'],'未核回逐项金标准声明')
    for claim in assertions:
        need(isinstance(claim,dict) and isinstance(claim.get('quote'),str) and claim['quote'] and claim['quote'] in body
             and claim.get('sourceRef') and claim.get('method') and claim.get('result') and claim.get('correct') is True,
             '金标准声明缺正文锚、原题来源、独立核法或具体结果')
    return dict(payloadSHA256=evidence.digest(payload),**result)


def split_feedback_answer(body):
    """同一学生消息先核答，后接完整规范答卷。答卷子正文保留原字节。"""
    first = '【核答】\n'
    feedback, sep, answer = body.partition('\n【规范答卷】\n')
    if not (sep and feedback.startswith(first) and feedback[len(first):].strip() and answer.strip()):
        return None
    if re.findall(r'(?m)^【(?:核答|规范答卷)】$', body) != ['【核答】', '【规范答卷】']:
        return None
    return feedback.rstrip('\n'), answer


def bind_feedback_answer(parts, reg, rt, sess, ident, *, live=True):
    need(parts is not None, '须同一条先写【核答】、后写【规范答卷】，两栏均须完整')
    approved = approved_answer_for_feedback(reg, rt, sess, ident, live=live)
    need(parts[1] == approved['body'], '本条规范答卷与同一作答的完整原登记答卷逐字不同')
    return dict(items=approved['items'], projection=approved['projection'])


def bind_joint_feedback_answer(parts, reg, rt, sess, drafts):
    need(drafts, '合并核答缺应核学生冻结稿')
    if len(drafts) > 1:
        events = {(fd.get('studentMessage') or {}).get('messageId') for fd in drafts.values()}
        attempt = {(ident[1], ident[2]) for ident in drafts}
        detail = [fd.get('submissionBinding') or {} for fd in drafts.values()]
        part_ids = {d.get('submissionPartId') for d in detail}
        locations = {d.get('submissionLocation') for d in detail}
        need(len(events)==len(attempt)==1 and None not in events and
             len(part_ids)==len(locations)==len(drafts) and all(part_ids) and all(locations),
             '联合核答须为同一活动、尝试和学生提交的不同真实分段，不同学生消息不得合并')
    obtained = [bind_feedback_answer(parts, reg, rt, sess, ident) for ident in sorted(drafts)]
    first, *rest = obtained
    need(all(other['items'] == first['items'] for other in rest), '联合稿未绑定同一组完整规范答卷原材料')
    if rest:
        first['联合原许可'] = [other['projection'] for other in rest]
    return first


def feedback_answer_projections(binding):
    need(isinstance(binding, dict) and binding.get('items') and isinstance(binding.get('projection'), dict),
         '合并核答缺同一冻结稿的规范答卷原许可')
    projections = [binding['projection'], *binding.get('联合原许可', [])]
    need(all(isinstance(item, dict) for item in projections), '联合规范答卷存在无效许可')
    return projections


def check_feedback_projection(binding, answer, submissions):
    projections = feedback_answer_projections(binding)
    need(all(submissions) and [p.get('作答绑定') for p in projections] == submissions,
         '规范答卷原许可与本次核答冻结身份不同')
    attachments = attachment_manifest(answer)
    for projection in projections:
        verify_release_projection(projection, answer, attachments)


def feedback_structure_problems(body, typ):
    if typ not in ('核答反馈', '核答材料'):
        return []
    parts = split_feedback_answer(body)
    if not parts:
        return [hit('F27', '一条消息须先写【核答】，后写【规范答卷】，两栏均须完整')]
    visible = prose(re.sub(r'〈[^〈〉]*〉', '', parts[0]))
    other = r'(?:讲解|重讲|思路|解法|解题步骤|规范答卷|参考答案|同型框架|小结|段尾|接手题|净题|下一题|得分率|评分)'
    mixed = re.search(r'(?m)^[ \t]*(?:(?:#{1,6}\s+|【|\*\*)' + other + r'|'
                      + other + r'\s*[:：](?=\s*\S))', visible)
    if mixed:
        return [hit('F27', '【核答】栏只逐项反馈，规范答卷置于原题答卷栏，小结、下一题及得分率另发', mixed[0].strip())]
    text = re.sub(r'(?m)^\s*(?:【核答(?:反馈)?】|#{1,6}\s+核答(?:反馈)?)\s*$', '', visible)
    pieces = [part.strip() for part in re.split(r'[，、。！；\n]+', text) if part.strip()]
    if not pieces or all(re.fullmatch(r'(?:很好|不错|可以|收到|正确|对了|做得不错|答案正确|继续努力|及格|满分)', part)
                         for part in pieces):
        return [hit('F27', '核答须逐项对照实际作答，泛泛点评不能代替具体核答')]
    return []


def body_checks(body, typ, day, R, reg, m=None, answer_text='', answering=False, originals=(), width_cache=None, first_block=True, stage='', source='', closing_instructions='', draft_header=None, *, requirement_events=None):
    """全部程序检查（F01—F20、F22）。返回 (问题, 须审份数下限调整, 实测宽度记录)。"""
    local=economics_local(body,typ,stage or (m or {}).get('stageId',''),source)
    hits = [hit('F26',x) for x in local['失败']]
    slots = slots_in(body, R) if typ in ('事务', '收口', '接手报告') else []
    if typ != '接手报告':
        generic_body = daily_closing_prose(body, closing_instructions) if typ == '收口' else body
        hits += check_generic(generic_body, R, originals, slots, answer_text if typ in CHECK_TYPES else '')
    figs = figure_registry(reg, m)
    if typ in ('净题','接手题'):
        figs = question_figures(m)
    elif HANDOFF_JOIN in source:
        prompt, _, _, question = project_source(source.split(HANDOFF_JOIN)[1],reg,day)
        q_figures = question_figures(question)
        separate, _, _ = body_checks(prompt,'接手题',day,R,reg,question,answering=answering,
                                     stage=question['stageId'],source=source.split(HANDOFF_JOIN)[1],
                                     requirement_events=requirement_events)
        hits += separate
        figs = {**figs, **q_figures}
    hits += check_images(body, figs, typ)
    if typ == '开场':
        hits += check_opening(body, day, R)
        hits += opening_preview_problems(body, opening_question_scope(reg, day))
    if first_block and (typ in ('讲解', '重讲', '专练') or (typ == '补救' and body.lstrip().startswith('## '))):
        hits += check_lecture_head(body, R)
    hits += check_written_teaching(body, typ, reg, m, source)
    hits += summary_structure_problems(typ, body, draft_header or {})
    if typ in ('规范答卷', '核答材料', '核答反馈', '小结', '同型框架', '讲解'):
        hits += check_answer_sheet(body, R)
    if typ == '纯判定':
        hits += check_pure_verdict(body, answer_text, R)
    hits += feedback_structure_problems(body, typ)
    if typ == '事务':
        hits += check_transaction(body, answering, R, slots)
    elif answering and typ not in ('读题核对', '核答反馈', '纯判定', '核答材料', '答疑', '收口', '接手报告'):
        if typ not in ('净题', '接手题'):
            hits.append(hit('F19', '学生作答期间只许发事务、读题核对、答疑或交卷后的核答'))
    for r in active_requirements(requirement_events, typ=typ):
        for pat in r.get('禁用', []):
            if re.search(pat, body):
                hits.append(hit('F22', '课中新要求禁用：' + r['原话'][:20]))
        for w in r.get('必含', []):
            if w not in body:
                hits.append(hit('F22', '课中新要求必含：' + w))
    for mr in load_json(ADD / '机械规则.json', default={'items': []})['items']:
        if mr.get('适用阶段') and stage not in mr['适用阶段']:
            continue
        if typ in requirement_types(mr) and re.search(mr['正则'], body):
            hits.append(hit('F29', mr['说明']))
    extra_review = 0
    if typ == '净题':
        h, needs, extra = check_net_question(body, R, originals, figs, m)
        hits += h
        extra_review = 2 if needs else 0
    whits, wrec = check_width(body, width_cache)
    hits += whits
    hits += check_formula_language(body, R, originals, answer_text if typ in CHECK_TYPES else '')
    return hits, extra_review, wrec


def overlap_with_admitted(body, texts, allowed=()):
    """F25：10字切片与封存、准入正文的重合比例（扣除允许的引文）。"""
    b = norm_space(body)
    pool_texts = [norm_space(text) for text in texts]
    if b and b in pool_texts:
        return 1.0
    for a in allowed:
        b = b.replace(norm_space(a), '')
    if len(b) < 20:
        return 0.0
    grams = {b[i:i + 10] for i in range(0, len(b) - 9)}
    pool = set()
    for t in pool_texts:
        pool.update(t[i:i + 10] for i in range(0, len(t) - 9))
    return len(grams & pool) / max(1, len(grams))


def day_admitted_texts(reg, day, *, questions_only=False):
    out = []
    cache = {}
    stage_ids = {s['stageId'] for s in day_stages(reg, day)}
    for m in reg['materials']:
        kind = m.get('contentType')
        if m.get('stageId') not in stage_ids or (questions_only and kind not in ('netQuestion', 'teaching')):
            continue
        fs, _ = material_fields(m, cache)
        if not questions_only:
            out.extend(f['text'] for f in fs)
            continue
        for f in fs:
            if f['channel'] != 'primary':
                continue
            if kind == 'netQuestion':
                out.append(f['text'])
            else:
                out.extend(text for role, text in review_sections(f['text']) if role in ('题目', '接手'))
    return out


def required_reviews(typ, extra_review, sealed):
    if sealed or typ in ('小结', '核答反馈'):
        return 2
    return 0 if typ in NO_REVIEW else 1


def session_log_events(events, day):
    releases = [event for event in events if event['kind'] == 'release']
    prior = [event['record'] for event in releases if event['record']['day'] < day]
    saved = [record for session in prior_saved_sessions(day) for record in session['releases']]
    need(prior == saved, '此前课程日已保存的放行与远端证据不符')
    return [event for event in releases if event['record']['day'] == day]


def remote_session(sess, allow_pending=False, include_events=False):
    ledger = evidence.Ledger(ROOT)

    def check_session(events):
        records = [event['record'] for event in session_log_events(events, sess['day'])]
        existing = sess.get('releases', [])
        sidecar = ledger.git_dir / '831-gate-pending.json'
        pending = load_json(sidecar) if allow_pending and sidecar.exists() else {}
        allowed = existing + ([pending['event']['record']] if pending and pending['event']['record'] not in existing else [])
        need(records == existing or records == allowed, '远端放行日志与本端会话不符，先恢复未完成投递或接管核回')

    head, events = ledger.read(check_events=check_session)
    return (ledger, head, events) if include_events else (ledger, head)


def native_ok(side, operation, payload, field='verified'):
    response = evidence.host_request(side, operation, payload)
    need(response.get(field) is True, '可信宿主未核准：' + operation)
    return response


def cap_path(side):
    return G / '端能力' / (side + '.json')


def verify_capability(side):
    path = cap_path(side)
    if not path.is_file():
        # A missing adapter and a missing capability are separately diagnosable.
        native_ok(side, 'availability', {'purpose':'发送闸门'})
        raise GateError('缺少已实测的本端能力记录，先运行端能力验证')
    doc = load_json(path)
    need(doc.get('side') == side and doc.get('attestationId') and doc.get('version') == rules_version(), '能力记录与当前端或规则不符')
    ledger = evidence.Ledger(ROOT)
    # 能力只核自己的探针，不能先于会话内容核对记住日志头。
    _,rows = ledger.read(remember=False)
    need(any(e.get('key') == doc.get('logKey') and e.get('side') == side and e.get('attestationId') == doc.get('attestationId') for e in rows),'本端能力的远端日志探针未核回')
    native_ok(side, 'verify-capability', doc)
    return doc


def cmd_capability(a):
    pool = active_canaries(load_json(ADD / '考核池.json', default={'items': []})['items'])
    native_ok(a.side, 'availability', {'purpose':'发送闸门'})
    need(sum(r['坏'] is True for r in pool) >= 20 and sum(r['坏'] is False for r in pool) >= 4, '考核池数量不足')
    import secrets
    case = secrets.choice([r for r in pool if r['坏']])
    challenge = {'id':case['id'], '片段':case['片段'], 'probe':secrets.token_hex(24), 'version':rules_version(), '公共条文目录':public_rule_catalog(rules())}
    reply = native_ok(a.side, 'challenge-capabilities', challenge)
    need(all(reply.get(k) is True for k in ('independentReview','interceptsAllSends','imageReceipt','idempotentDelivery','canReadStudentEvents'))
         and reply.get('attestationId') and reply.get('reviewerPrincipal'), '宿主能力或独立审查身份不全')
    issues=canary_response_issues(case,reply,challenge['公共条文目录'], citation=CANARY_TEACHER_CITATION)
    need(not issues,'端能力独立考核未通过：'+'；'.join(issues))
    widths = measure_widths([('x+1', False)])
    need(widths and set(widths)==set(WIDTHS) and all(len(rows)==1 and 0<rows[0][0]<=rows[0][1] and not rows[0][2] for rows in widths.values()), '本端实测公式宽度失败')
    ledger = evidence.Ledger(ROOT)
    head, _ = ledger.read()
    event = dict(schema=1, kind='probe', key='probe:' + challenge['probe'], side=a.side,
                 attestationId=reply['attestationId'], version=challenge['version'])
    newhead = ledger.append(event, head)
    doc = dict(side=a.side, version=challenge['version'], attestationId=reply['attestationId'],
               challenge=challenge, review=reply, widths=widths, logKey=event['key'], logHead=newhead)
    native_ok(a.side, 'verify-capability', doc)
    save_json(cap_path(a.side), doc)
    print('本端原生能力验证通过：' + a.side)
    return 0


def cmd_log_status(a):
    head, rows = evidence.Ledger(ROOT).read(remember=False)
    print(json.dumps({'头':head,'事件数':len(rows),'放行数':sum(r['kind'] == 'release' for r in rows)}, ensure_ascii=False))
    return 0


def hold_authority(side):
    lock = teaching_lock_at()
    need(side is not None and token() and lock['holder'] == side and lock.get('sessionHash') == sha_text(token()),
         '须持有当前授课权和匹配的本地会话令牌')


CLOCK_EXEMPT_TYPES = ('收口', '事务', '接手报告')


def verify_ordinary_overtime(rt, side, recovery):
    clock = rt['occupiedClock']
    day = rt['day']
    observations = {row['observationId']: row for row in clock['observations']}
    entries = []
    for grant in rt.get('userOvertimeGrants') or []:
        if not recovery.user_overtime_grant_minutes(dict(rt, userOvertimeGrants=[grant]), day):
            continue
        observation = observations.get(grant.get('observationId'))
        need(observation and observation.get('phase') == 'other'
             and observation['toUTC'] == grant['grantedAtUTC'], '普通日续时未绑定当日原观察')
        occupied = sum(row['elapsedMinutes'] for row in clock['observations']
                       if row['sequence'] <= observation['sequence'])
        need(abs(occupied - grant['occupiedMinutesAtGrant']) <= recovery.EPS
             and grant['extraOccupiedMinutes'] <= 120, '普通日续时分钟与原观察不符')
        entries.append(dict(grant=grant, observation=observation))
    need(entries and side in ('GPT', 'Claude'), '普通日续时缺当前宿主原话核对')
    refs = [entry['grant']['liveMessageRef'] for entry in entries]
    need(all(isinstance(ref, str) and ref.strip() for ref in refs) and len(set(refs)) == len(refs),
         '普通日续时缺唯一用户消息出处')
    payload = dict(day=day, clockStartedAtUTC=clock['startedAtUTC'], entries=entries)
    proof = native_ok(side, 'verify-live-overtime-grants', payload)
    messages = proof.get('messages')
    need(proof.get('readOnly') is True and proof.get('boundPayloadSHA256') == evidence.digest(payload)
         and isinstance(messages, list) and len(messages) == len(entries), '普通日续时宿主回执未绑定当次授权')
    seen = set()
    limit = 300
    for entry, message in zip(entries, messages):
        grant, observation = entry['grant'], entry['observation']
        need(isinstance(message, dict), '普通日继续原话回执格式不符')
        message_id = message.get('userMessageId')
        need(isinstance(message_id, str) and message_id.strip() and message_id not in seen
             and message.get('affirmative') is True and message.get('original') == grant['sourceUserMessage']
             and message.get('liveMessageRef') == grant['liveMessageRef'], '普通日须为当次明确继续的真实用户原话')
        at = recovery._utc(message.get('userMessageAtUTC'))
        observed_end = recovery._utc(observation['toUTC'])
        need(recovery._utc(observation['fromUTC']) <= at <= observed_end,
             '普通日继续消息时间不在本次占用观察')
        occupied_when_asked = grant['occupiedMinutesAtGrant'] - (observed_end - at).total_seconds() / 60
        need(occupied_when_asked >= limit - recovery.EPS, '普通日须用尽当次占用上限后再明确继续')
        limit += grant['extraOccupiedMinutes']
        seen.add(message_id)


SUMMARY_CONTINUATION_SCHEMA = 'summary-continuation-v1'
SUMMARY_HANDOFF_CONTINUATION_SCHEMA = 'summary-continuation-v2'
FRAMEWORK_CONTINUATION_SCHEMA = 'framework-continuation-v1'
CONTINUATION_FIELDS = ('小结继续凭据', '同型框架继续凭据', '净题继续凭据', '学生上条凭据')


def summary_continuation_time(value):
    try:
        instant = _dt.datetime.fromisoformat(value)
        need(instant.utcoffset() is not None, '小结继续凭据必须带可信时区')
        return instant
    except (TypeError, ValueError) as exc:
        raise GateError('小结缺用户原消息或正文实收的可信时间') from exc


def summary_release_identity(record, receipt):
    return dict(key='release:%d:%d' % (record['day'], record['M']), messageId=receipt['messageId'],
                payloadSHA256=receipt['payloadSHA256'], releaseSHA256=evidence.digest(record))


def summary_combined_assessment_identity(record, receipt):
    binding = record.get('规范答卷绑定')
    need(record.get('类型') in ('核答反馈', '核答材料') and isinstance(binding, dict)
         and isinstance(binding.get('items'), list) and binding['items']
         and isinstance(binding.get('projection'), dict) and binding['projection'].get('bodySHA256'),
         '须先收到同一条含【核答】和【规范答卷】的完整反馈')
    need(record.get('端') in ('GPT', 'Claude'), '合并核答缺原实收端')
    summary_continuation_time(receipt.get('acceptedAtUTC'))
    return dict(summary_release_identity(record, receipt), side=record['端'], acceptedAtUTC=receipt['acceptedAtUTC'],
                answerBindingSHA256=evidence.digest(binding))


def summary_companion_figure(row, section_id, historical):
    if row.get('类型') not in ('讲解', '补救'):
        return False
    section = row.get('课段') or {}
    if section.get('id') == section_id and section.get('companionFigure') is True:
        return True
    if historical:
        return False
    stage, source = row.get('阶段'), row.get('来源')
    plan = prepared_plan(row['day'])
    proposed = planned_body_segment(row['day'], stage, source, row.get('正文SHA256'), plan)
    return proposed is not None and proposed.get('id') == section_id and proposed.get('companionFigure') is True


def summary_legacy_handoff(sess, body, reg):
    """只兼容同一登记讲解后已经实际放行的旧独立接手题。"""
    candidates = [row for row in sess['releases'][body['M']:] if row.get('类型') == '接手题']
    if not candidates:
        return None, None
    day = sess['day']
    section = body.get('课段') or {}
    if section.get('material'):
        teacher = material_by_id(reg, section['material'])
    else:
        _, _, _, teacher = project_source(body.get('来源', ''), reg, day)
    need(teacher and teacher.get('stageId') == body.get('阶段'), '旧接手正文缺同段的原登记讲解材料')
    stages = {row['stageId']: row for row in day_stages(reg, sess['day'])}
    for row in candidates:
        stage = stages.get(row.get('阶段'), {})
        if row.get('day') != day or not stage or stage.get('activityId') != teacher.get('activityId'):
            continue
        _, raw, header, text = read_draft(row['草稿'])
        source = header.get('来源')
        need(source == row.get('来源') and source and source.startswith('材料 '), '旧接手题缺原登记来源')
        projection, _, _, material = project_source(source, reg, day)
        need(sha_text(raw) == row['草稿SHA256'] and sha_text(text) == row['正文SHA256'] and text == projection
             and material and handoff_pair(teacher, material, stage, reg)
             and material.get('stageId') == row['阶段'] and material.get('activityId') == stage['activityId'],
             '旧独立接手题与同日同段的原登记甲型关系或原放行正文不同')
        return dict(阶段=row['阶段'], 材料=material['materialId'], 题面SHA256=sha_text(projection)), row
    return None, None


def summary_assessment_releases(sess, body, body_release, receipts):
    handoffs = body.get('接手题绑定')
    if not handoffs:
        if not any(row.get('类型') == '接手题' for row in sess['releases'][body['M']:]):
            return [], None, None
        reg = registry()
        old_handoff, question_row = summary_legacy_handoff(sess, body, reg)
        if question_row is None:
            return [], None, None
        legacy_question = summary_release_identity(question_row, receipts[question_row['M']-1])
        handoffs = [old_handoff]
    else:
        legacy_question, question_row = None, body
        reg = registry()
    need(isinstance(handoffs, list) and len(handoffs) == 1
         and all(isinstance(row, dict) and row.get('阶段') and row.get('材料')
          and row.get('题面SHA256') for row in handoffs), '本段正文缺可核对的原接手题阶段、材料或题面')
    original_question = legacy_question or body_release
    question = {key: original_question[key] for key in ('key', 'messageId', 'payloadSHA256')}
    rt = runtime()
    handoff, = handoffs
    material = material_by_id(reg, handoff['材料'])
    stage = handoff['阶段']
    activity = material.get('activityId')
    need(material.get('contentType') == 'netQuestion' and material.get('stageId') == stage and activity,
         '本段实际接手题的原登记活动或写阶段不符')
    drafts = {}
    index = submission_index(rt, include_history=False, drafts=drafts)
    _, received, checked, issues = submission_events(sess, rt, reg)
    need(not issues, '本段接手作答的原收稿和逐输出核答未核清：' + '；'.join(issues))
    after_body = sess['releases'][question_row['M']:]
    expected = set()
    for row in after_body:
        proof = row.get('收稿凭据') or {}
        binding = proof.get('binding') or {}
        if (binding.get('stage') != stage or binding.get('activityId') != activity
                or binding.get('day') != sess['day']
                or proof.get('intent') != 'final' or binding.get('question') != question):
            continue
        position = (sess['day'], row['M'])
        for ident, draft in drafts.items():
            original = draft.get('studentMessage') or {}
            if (ident[1:4] == (binding.get('activityId'), binding.get('attemptId'), stage)
                    and original.get('messageId') == binding.get('studentMessageId')
                    and any(item[0] == position for item in received.get(ident, []))):
                expected.add(ident)
    need(len(expected) == 1, '小结前须核回该接手题唯一确切的实际收稿与冻结稿')
    ident, = expected
    number = checked.get(ident)
    need(type(number) is int and question_row['M'] < number <= len(sess['releases'])
         and sess['releases'][number-1].get('类型') in CHECK_TYPES,
         '小结前须独立完成同一实际尝试与冻结版本的核答')
    check = sess['releases'][number-1]
    candidates = check.get('分稿核答', [check])
    need(any(bind_submission(dict(entry, 阶段=check['阶段']), index, False) == ident for entry in candidates),
         '小结前的实际核答编号缺同一冻结版本的原绑定')
    combined = summary_combined_assessment_identity(check, receipts[number-1])
    want = check['规范答卷绑定']
    _, raw, _, merged = read_draft(check['草稿'])
    splitter = globals().get('split_feedback_answer')
    need(callable(splitter), '现行程序缺同一条核答与规范答卷的原稿核验')
    _, rendered_answer = splitter(merged)
    need(sha_text(raw) == check['草稿SHA256'] and sha_text(merged) == check['正文SHA256']
         and rendered_answer and sha_text(rendered_answer) == want['projection']['bodySHA256'],
         '原实收的合并核答或规范答卷子正文与原稿和准入指纹不同')
    for part in want['items']:
        material = material_by_id(reg, part['材料'])
        need(part['阶段'] == material.get('stageId') == ident[4] and material.get('activityId') == ident[1]
             and stage_frozen_keys(reg, ident[4], material) == {ident[0]},
             '合并消息中的规范答卷并非同一登记活动与原冻结稿')
    reached = {number}
    for row in after_body:
        if row['M'] >= number:
            continue
        if row.get('类型') in CHECK_TYPES:
            entries = row.get('分稿核答', [row])
            if any(bind_submission(dict(entry, 阶段=row['阶段']), index, False) == ident for entry in entries):
                reached.add(row['M'])
            continue
        if row.get('类型') != '规范答卷':
            continue
        # 已实收的旧分条历史可以保留，此次许可仍只能锚定后来同条送达的合并反馈。
        stage = row['阶段']
        material_id = (row.get('课段') or {}).get('material')
        material = material_by_id(reg, material_id) if material_id else None
        if not material or material.get('stageId') != stage or not row.get('核答依据运行账摘要'):
            continue
        if (ident[1] == material.get('activityId') and ident[4] == stage
                and stage_frozen_keys(reg, stage, material) == {ident[0]}):
            reached.add(row['M'])
    result = []
    for index_number in sorted(reached):
        record = sess['releases'][index_number - 1]
        result.append(dict(release=summary_release_identity(record, receipts[index_number - 1]),
                           frozen=[binding_fields(ident)]))
    return result, combined, legacy_question


def summary_continuation_binding(sess, side, stage, source, draft_sha, body_sha, wire_sha, event_id,
                                 completed=None, historical_body=None, *, require_handoff_boundary=False):
    need(isinstance(event_id, str) and event_id and event_id == event_id.strip(),
         '正文完成后须用“--继续事件”给出用户当次说“继续”的原消息号')
    segments = sess.get('segments', [])
    segment = segments[-1] if segments else {}
    start = segment.get('开始前放行数')
    need(type(start) is int and 0 <= start < len(sess['releases']) and segment.get('宿主开课事件'),
         '本续段没有已实收的完整正文')
    historical = completed is not None
    if not historical:
        completed = summary_body_record(sess, stage, source)
    need(isinstance(completed, dict), '小结须对应本段已实收的完整正文')
    body_num = completed.get('M')
    need(type(body_num) is int and 0 < body_num <= len(sess['releases']) and completed.get('day') == sess['day'],
         '小结不得借用其他课程日的正文')
    actual = sess['releases'][body_num - 1]
    need(dict(actual, 课段=completed.get('课段')) == completed and
         actual.get('课段', completed.get('课段')) == completed.get('课段'), '课段信息与实际放行原件不同')
    section = completed.get('课段') or {}
    section_id = section.get('id')
    need(isinstance(section_id, str) and section_id and section.get('role') == 'body'
         and section.get('complete') is True, '完整正文缺可核的课段身份或完成边界')
    original_side = actual.get('端')
    need(original_side in ('GPT', 'Claude'), '正文须能向该次实际投递的原生宿主读回')
    receipts = existing_delivery_receipts(sess)
    receipt = receipts[body_num - 1]
    summary_continuation_time(receipt.get('acceptedAtUTC'))
    day = sess['day']
    body_release = dict(summary_release_identity(actual, receipt),
                        acceptedAtUTC=receipt['acceptedAtUTC'])
    if historical:
        assessments = (historical_body or {}).get('followingAssessments', [])
        legacy_question = (historical_body or {}).get('legacyQuestion')
        has_handoff = bool(actual.get('接手题绑定') or legacy_question)
        need(bool(assessments) == has_handoff, '小结原放行缺该接手题的独立核答实收凭据')
        combined = (historical_body or {}).get('combinedAssessment')
        if has_handoff and require_handoff_boundary:
            need(isinstance(combined, dict), '现行接手课段缺合并核答实收后的新继续')
    else:
        assessments, combined, legacy_question = summary_assessment_releases(sess, actual, body_release, receipts)
    assessed = [row['release'] for row in assessments]
    segment_scope = dict(index=len(segments), startReleaseCount=start, openEvent=segment['宿主开课事件'])
    open_reports = {row['开始前放行数'] + 1: row['宿主开课事件'] for row in segments
                    if type(row.get('开始前放行数')) is int and body_num <= row['开始前放行数']
                    and row.get('宿主开课事件')}
    if body_num <= start:
        opening = sess['releases'][start]
        need(opening.get('类型') == '接手报告' and opening.get('端') == segment.get('端')
             and opening.get('宿主开课事件') == segment['宿主开课事件'] and opening.get('day') == day,
             '跨续段小结缺当前真实开课与接手报告的实收原件')
        segment_scope['openRelease'] = dict(summary_release_identity(opening, receipts[start]), side=opening['端'])
    figures, replays = [], []
    for row in sess['releases'][body_num:]:
        number = row['M']
        if row.get('类型') == '事务' or (row.get('类型') == '接手报告'
                and open_reports.get(number) == row.get('宿主开课事件') and number in open_reports):
            continue
        identity = summary_release_identity(row, receipts[number - 1])
        if sealed_lesson_backtrack(row):
            receipt = receipts[number-1]
            summary_continuation_time(receipt.get('acceptedAtUTC'))
            replays.append(dict(identity, side=row['端'], acceptedAtUTC=receipt['acceptedAtUTC']))
            continue
        if row.get('类型') == '接手题' and identity == legacy_question:
            body_release['legacyQuestion'] = identity
            continue
        if identity in assessed and row.get('类型') in (*CHECK_TYPES, '规范答卷'):
            assessed.remove(identity)
            continue
        need(summary_companion_figure(row, section_id, historical)
             or (historical and identity in (historical_body or {}).get('followingFigures', [])),
             '完整正文后已有其他教学放行，不能补发这段小结')
        figures.append(identity)
    if figures:
        body_release['followingFigures'] = figures
    if replays:
        body_release['followingBacktracks'] = replays
    need(body_release.get('legacyQuestion') == legacy_question, '旧接手题并非本段后继原实收')
    if assessments:
        need(not assessed, '原小结列入的核答或规范答卷并非本段后继实收')
        body_release['followingAssessments'] = assessments
    if combined is not None:
        need(assessments and {key: combined.get(key) for key in assessments[-1]['release']} == assessments[-1]['release'],
             '继续凭据没有锚定本段最后同条实收的核答和规范答卷')
        number = next((row['M'] for row in sess['releases'][body_num:]
                       if combined['key'] == 'release:%d:%d' % (row['day'], row['M'])), None)
        need(number is not None, '合并核答不在本段实际放行记录中')
        original = summary_combined_assessment_identity(sess['releases'][number-1], receipts[number-1])
        need(combined == original, '继续凭据未绑定合并核答的原条、原收件时间和规范答卷')
        body_release['combinedAssessment'] = original
    closing = dict(key='release:%d:%d' % (day, len(sess['releases']) + 1), side=side,
                   stage=stage, draftSHA256=draft_sha, bodySHA256=body_sha, payloadSHA256=wire_sha)
    schema = SUMMARY_HANDOFF_CONTINUATION_SCHEMA if combined is not None else SUMMARY_CONTINUATION_SCHEMA
    return dict(schema=schema, day=day, sectionId=section_id, originalSide=original_side,
                segment=segment_scope,
                studentMessageId=event_id, bodyRelease=body_release, closing=closing)


def registered_feedback_activity(reg, ident, draft):
    """原题作答与核答可分属两个登记活动，按准确任务路由核对。"""
    _, owner, _, write, check = ident[:5]
    task_id = (draft.get('taskBinding') or {}).get('learningTaskId')
    if task_id != 'ORIGINAL-WRITE:' + write:
        return owner
    task = class_gate().resolve_original_submission_event(reg, write)
    need((task['costOwner'], task['freezeMilestoneId'], task['checkStageId']) == (owner, ident[0], check),
         '原问的作答活动、冻结键或核答阶段与登记不符')
    check_owners = [a['activityId'] for a in reg['activities']
                    if any(s['stageId'] == check for s in a['stages'])]
    need(len(check_owners) == 1, '原问缺唯一登记的核答活动')
    return check_owners[0]


def framework_material(reg, day, stage, source, body):
    projected, _, units, material = project_source(source, reg, day)
    need(material is not None, '同型框架缺核后登记材料')
    fields, issues = material_fields(material)
    need(material.get('contentType') == 'answer' and material.get('stageId') == stage and not issues and projected == body
         and all(fields[field - 1]['channel'] == 'after-feedback' for _, field, _ in units)
         and any(row['kind'] == '同型框架' and row['source'] == source and row['body_sha256'] == sha_text(body)
                 for row in prepared_plan(day).values()),
         '同型框架须取本日已审登记的核后字段')
    return material


def framework_segment(sess, receipts, anchor):
    segments = sess.get('segments') or []
    current = segments[-1] if segments else {}
    start, opened = current.get('开始前放行数'), current.get('宿主开课事件')
    need(type(start) is int and 0 <= start < len(receipts) and opened,
         '同型框架缺当前真实续段和接手报告实收')
    segment = dict(index=len(segments), startReleaseCount=start, openEvent=opened)
    if anchor <= start:
        report = sess['releases'][start]
        need(report.get('类型') == '接手报告' and report.get('端') == current.get('端')
             and report.get('宿主开课事件') == opened and report.get('day') == sess['day'],
             '跨续段框架缺当前真实开课与接手报告实收')
        segment['openRelease'] = dict(summary_release_identity(report, receipts[start]), side=report['端'])
    return segment


def framework_release_number(reference, day):
    match = re.fullmatch(r'release:(\d+):([1-9]\d*)', reference.get('key', ''))
    need(match and int(match[1]) == day, '同型框架的原件缺同日放行号')
    return int(match[2])


def framework_anchor_releases(binding, original_release):
    """从原放行和实际回执核题面、收稿及同条合并反馈。供保存与独立宿主复核。"""
    anchor = binding['bodyRelease']
    question, question_receipt = original_release(anchor)
    need(question.get('端') in ('GPT', 'Claude') and question['端'] == binding['originalSide']
         and anchor['acceptedAtUTC'] == question_receipt.get('acceptedAtUTC'),
         '同型框架所引题面原端或实际收件时间不同')
    question_stage, material = anchor['questionStage'], anchor['questionMaterial']
    if question.get('类型') in ('净题', '接手题'):
        need(question['阶段'] == question_stage
             and question['来源'].startswith('材料 ' + material + '｜'), '同型框架引用了另一份题面')
    else:
        need(question.get('类型') == '讲解' and any(
            h.get('阶段') == question_stage and h.get('材料') == material for h in question.get('接手题绑定', [])),
            '同型框架缺原讲解中实际合发的接手题')
    combined = anchor['combinedAssessment']
    check, ack = original_release(combined)
    need(summary_combined_assessment_identity(check, ack) == combined and len(check.get('审查', [])) == 2,
         '同型框架所引合并核答或原实收不同')
    _, raw, _, merged = read_draft(check['草稿'])
    parts = split_feedback_answer(merged)
    need(parts and sha_text(raw) == check['草稿SHA256'] and sha_text(merged) == check['正文SHA256'],
         '同型框架所引合并核答缺原稿的两栏')
    answer = check['规范答卷绑定']
    entries = check.get('分稿核答', [check])
    frozen = [item['frozen'] for item in anchor['submissions']]
    needed_check_stage = {item['核答阶段'] for item in frozen}
    need(frozen and needed_check_stage == {check['阶段']}
         and all(item['作答阶段'] == question_stage for item in frozen)
         and all(item['阶段'] == check['阶段'] for item in answer['items'])
         and [entry.get('作答绑定') for entry in entries] == frozen
         and [p.get('作答绑定') for p in feedback_answer_projections(answer)] == frozen
         and all(p.get('bodySHA256') == sha_text(parts[1]) and p.get('attachments') == attachment_manifest(parts[1])
                 for p in feedback_answer_projections(answer)), '原合并核答不对应本次框架的全部冻结稿及答卷')
    question_id = {key: anchor[key] for key in ('key', 'messageId', 'payloadSHA256')}
    for item in anchor['submissions']:
        ident = item['frozen']
        need(item['receipts'], '同型框架缺该冻结稿的实际收稿')
        for reference in item['receipts']:
            receipt, _ = original_release(reference)
            proof = receipt.get('收稿凭据') or {}
            origin = proof.get('binding') or {}
            need(question['M'] < receipt['M'] < check['M'] and receipt['类型'] == '事务'
                 and proof.get('intent') == 'final' and origin.get('question') == question_id
                 and origin.get('day') == binding['day'] and origin.get('stage') == question_stage
                 and origin.get('activityId') == ident['活动'] and origin.get('attemptId') == ident['尝试']
                 and origin.get('studentMessageId') == item['studentMessageId'],
                 '同型框架所引实际收稿属于另一题、稿或尝试')


def framework_session_releases(sess, receipts, binding):
    day = sess['day']
    def original(reference):
        number = framework_release_number(reference, day)
        need(0 < number <= len(receipts), '原放行不在框架前的已实收记录内')
        row, ack = sess['releases'][number - 1], receipts[number - 1]
        identity = summary_release_identity(row, ack)
        need(all(reference.get(k) == v for k, v in identity.items()), '原放行及实收身份无法核回')
        return row, ack

    framework_anchor_releases(binding, original)
    combined = binding['bodyRelease']['combinedAssessment']
    number = framework_release_number(combined, day)
    need(binding['segment'] == framework_segment(sess, receipts, number), '框架继续原话的续段身份不同')
    reports = {s['开始前放行数'] + 1: s['宿主开课事件'] for s in sess['segments']
               if type(s.get('开始前放行数')) is int and s.get('宿主开课事件')}
    for row in sess['releases'][number:]:
        need(row.get('类型') == '事务' or (row.get('类型') == '接手报告'
             and row['M'] in reports and row.get('宿主开课事件') == reports[row['M']]),
             '同项合并核答后已有其他教学放行，不能借其继续发本框架')


def framework_continuation_binding(sess, side, stage, source, body, draft_sha, wire_sha, event_id, reg, rt):
    need(isinstance(event_id, str) and event_id and event_id == event_id.strip(),
         '同型框架须用“--继续事件”给出同项合并核答实收之后的学生原消息号')
    day = sess['day']
    material = framework_material(reg, day, stage, source, body)
    keys = stage_frozen_keys(reg, stage, material)
    drafts = {}
    submission_index(rt, include_history=False, drafts=drafts)
    current = {ident: fd for ident, fd in drafts.items() if ident[0] in keys}
    need(keys and len(current) == len(keys) and {i[0] for i in current} == keys,
         '同型框架缺该登记题目或局部复作的当前实际冻结与核答身份')
    receipts = existing_delivery_receipts(sess)
    # 取该冻结身份最后一次有效核答，且这次就是同条答卷；同序号的跨日记录不能代替。
    checks = {}
    _, received, _, issues = submission_events(sess, rt, reg, check_events=checks)
    need(not issues, '同型框架前的原收稿和核答未核清：' + '；'.join(issues))
    need(all(i in checks and checks[i][0] == day for i in current)
         and len({checks[i] for i in current}) == 1, '同型框架前须有本日全部同项冻结稿的合并核答实收')
    _, number = checks[next(iter(current))]
    check, ack = sess['releases'][number - 1], receipts[number - 1]
    combined = summary_combined_assessment_identity(check, ack)
    materials = [material_by_id(reg, p['材料']) for p in check['规范答卷绑定']['items']]
    for ident, draft in current.items():
        owner = registered_feedback_activity(reg, ident, draft)
        need(material.get('activityId') == owner and any(
            item.get('stageId') == ident[4] and item.get('activityId') == owner
            and ident[0] in stage_frozen_keys(reg, ident[4], item) for item in materials),
            '同型框架所引规范答卷未登记给同一作答的准确核答活动及冻结键')
    submissions, questions = [], set()
    for entry in check.get('分稿核答', [check]):
        frozen = entry.get('作答绑定')
        matched = [i for i in current if binding_fields(i) == frozen]
        need(len(matched) == 1, '同型框架之前缺当前冻结稿的原核答绑定')
        ident, = matched
        student = (current[ident].get('studentMessage') or {}).get('messageId')
        originals = []
        for (receipt_day, ordinal), *_ in received.get(ident, []):
            need(receipt_day == day and 0 < ordinal < number, '同型框架须核回本日原收稿的实际放行')
            row = sess['releases'][ordinal - 1]
            origin = (row.get('收稿凭据') or {}).get('binding') or {}
            need(student and origin.get('studentMessageId') == student and origin.get('question'),
                 '同型框架须核回冻结稿对应的学生原事件与实际发题')
            questions.add(origin['question']['key'])
            originals.append(summary_release_identity(row, receipts[ordinal - 1]))
        submissions.append(dict(frozen=frozen, studentMessageId=student, receipts=originals))
    need(len(questions) == 1, '同型框架所需稿件未对应同一题面实收')
    question_number = framework_release_number(dict(key=questions.pop()), day)
    need(question_number < number, '框架所引题面须先于本项合并核答')
    question = sess['releases'][question_number - 1]
    question_receipt = receipts[question_number - 1]
    write_stages = {i[3] for i in current}
    need(len(write_stages) == 1, '同型框架不能跨作答阶段借题面')
    question_stage, = write_stages
    need(question_stage in question_release_stages(question, reg), '框架对应作答阶段缺实际题面')
    question_source = question['来源'].split(HANDOFF_JOIN)[-1]
    question_text, _, _, qmat = project_source(question_source, reg, day)
    need(qmat and qmat.get('contentType') == 'netQuestion' and qmat.get('stageId') == question_stage
         and all(qmat['activityId'] == ident[1] for ident in current), '框架缺同项冻结稿的原登记题面')
    if material.get('conditionalRecoveryOnly'):
        need((material.get('requiredContinuationDraftBinding') or {}).get('studentMaterialId') == qmat['materialId'],
             '框架所引题面不属于原局部复作')
    if not question.get('接手题绑定'):
        _, raw, _, sent_question = read_draft(question['草稿'])
        need(sent_question == question_text and sha_text(raw) == question['草稿SHA256']
             and sha_text(sent_question) == question['正文SHA256'], '框架所引净题与实际放行原文不同')
    anchor = dict(summary_release_identity(question, question_receipt), acceptedAtUTC=question_receipt['acceptedAtUTC'],
                  questionStage=question_stage, questionMaterial=qmat['materialId'],
                  combinedAssessment=combined, submissions=submissions)
    target = dict(key='release:%d:%d' % (day, len(receipts) + 1), side=side, stage=stage,
                  draftSHA256=draft_sha, bodySHA256=sha_text(body), payloadSHA256=wire_sha)
    binding = dict(schema=FRAMEWORK_CONTINUATION_SCHEMA, day=day, originalSide=question['端'],
                   segment=framework_segment(sess, receipts, number), studentMessageId=event_id,
                   framework=dict(source=source, material=material['materialId'], activity=material['activityId']),
                   bodyRelease=anchor, closing=target)
    framework_session_releases(sess, receipts, binding)
    return binding


def summary_continuation_trigger(binding):
    body = binding['bodyRelease']
    candidates = [dict(body, side=binding['originalSide']), *body.get('followingBacktracks', [])]
    if body.get('combinedAssessment'):
        candidates.append(body['combinedAssessment'])
    return max(candidates, key=lambda item: int(item['key'].rsplit(':', 1)[1]))


def summary_continuation_side(binding):
    opening = binding['segment'].get('openRelease') or {}
    trigger = summary_continuation_trigger(binding)
    if int(trigger['key'].rsplit(':', 1)[1]) > binding['segment']['startReleaseCount']:
        return trigger['side']
    return opening.get('side') or binding['originalSide']


def summary_continuation_message(binding, message, opening=None):
    lecture = binding['schema'] == LECTURE_REPLY_SCHEMA
    need(isinstance(message, dict) and message.get('role') == 'student'
         and message.keys() == {'role', 'messageId', 'text', 'attachmentRefs', 'acceptedAtUTC'}
         and message.get('messageId') == binding['studentMessageId']
         and message['messageId'] != binding['bodyRelease']['messageId']
         and isinstance(message.get('text'), str) and (
             message['text'] == binding.get('studentText') and message['text'].strip() if lecture
             else re.fullmatch(r'继续[。！.!]?', message['text'].strip()))
         and (isinstance(message.get('attachmentRefs'), list) if lecture else message.get('attachmentRefs') == []),
         '[F24] 填写的学生上条与真实最新原消息不同' if lecture else '须核回用户单独明确说“继续”的原消息')
    asked = summary_continuation_time(message.get('acceptedAtUTC'))
    body_received = summary_continuation_time(binding['bodyRelease']['acceptedAtUTC'])
    need(asked > body_received, '继续必须发生在本段正文实际收件之后')
    for replay in binding['bodyRelease'].get('followingBacktracks', []):
        need(asked > summary_continuation_time(replay.get('acceptedAtUTC'))
             and message['messageId'] != replay['messageId'], '继续须是实际回段收件之后的新原话')
    combined = binding['bodyRelease'].get('combinedAssessment')
    assessment_schemas = (SUMMARY_HANDOFF_CONTINUATION_SCHEMA, FRAMEWORK_CONTINUATION_SCHEMA)
    need((binding['schema'] in assessment_schemas) == (combined is not None),
         '小结继续凭据的原版本或合并核答边界不符')
    if binding['schema'] == FRAMEWORK_CONTINUATION_SCHEMA:
        need(all(message['messageId'] != item['studentMessageId'] for item in binding['bodyRelease']['submissions']),
             '同型框架须使用核答后另发的继续，不能沿用学生交稿原话')
    if combined is not None:
        delivered = summary_continuation_time(combined.get('acceptedAtUTC'))
        need(body_received < delivered < asked and message['messageId'] != combined['messageId'],
             '本次继续须在同一条【核答】和【规范答卷】实际收件之后新发')
    if 'openRelease' in binding['segment']:
        need(isinstance(opening, dict) and opening.get('openingEventId') == binding['segment']['openEvent']
             and opening.get('openingRelease') == binding['segment']['openRelease'],
             '跨续段小结须从原生宿主核回当前真实开课事件')
        opened = summary_continuation_time(opening.get('openedAtUTC'))
        need(body_received < opened < asked, '跨续段小结的继续必须是当前真实开课后新发原话')
    else:
        need(opening is None, '本次继续不适用其他开课事件')


def check_summary_continuation_record(record, receipt=None):
    proof = record.get('小结继续凭据')
    need(record.get('类型') == '小结' and isinstance(proof, dict), '小结缺本段用户继续凭据')
    binding = proof.get('binding')
    need(isinstance(binding, dict) and binding.get('schema') in (SUMMARY_CONTINUATION_SCHEMA, SUMMARY_HANDOFF_CONTINUATION_SCHEMA)
         and isinstance(proof.get('evidenceId'), str) and proof['evidenceId'], '小结继续凭据结构有误')
    wanted = dict(key='release:%d:%d' % (record['day'], record['M']), side=record['端'], stage=record['阶段'],
                  draftSHA256=record['草稿SHA256'], bodySHA256=record['正文SHA256'],
                  payloadSHA256=record['投递SHA256'])
    section = record.get('课段') or {}
    body_num = section.get('bodyRelease')
    need(binding.get('day') == record['day'] and binding.get('closing') == wanted
         and section.get('id') == binding.get('sectionId') and section.get('role') == 'closing'
         and type(body_num) is int and 0 < body_num < record['M']
         and binding.get('bodyRelease', {}).get('key') == 'release:%d:%d' % (record['day'], body_num),
         '继续凭据与本条小结的课程日、编号、原稿或投递信封不符')
    summary_continuation_message(binding, proof.get('studentMessage'), proof.get('openingEvent'))
    if receipt is not None:
        need(receipt.get('summaryContinuationSHA256') == evidence.digest(proof), '小结实收回执未绑定原继续凭据')
        need(summary_continuation_time(receipt.get('acceptedAtUTC')) >
             summary_continuation_time(proof['studentMessage']['acceptedAtUTC']), '小结实际收件必须晚于用户的继续原话')
    return proof


NEXT_QUESTION_CONTINUATION_SCHEMA = 'next-question-continuation-v1'
LECTURE_REPLY_SCHEMA = 'lecture-reply-v1'
NEXT_QUESTION_CLOSINGS = ('小结', '同型框架')


def next_question_boundary(sess, typ, stage, source=None):
    if typ != '净题' or any(row.get('类型') == typ and row.get('阶段') == stage
                            and (source is None or row.get('来源') == source) for row in sess['releases']):
        return None
    last = next((row for row in reversed(sess['releases'])
                 if row.get('类型') not in ('事务', '接手报告', '续段开场', '昨日改进')
                 and not sealed_lesson_backtrack(row)), None)
    return last if last and last.get('类型') in NEXT_QUESTION_CLOSINGS else None


def next_question_wait_problems(reg, rt, sess, stage):
    if any(sid != stage and row.get('writeClosed') is not True
           for sid, row in (rt.get('activeAttempts') or {}).items()):
        return [hit('F27', '已有另一题正在等独立作答，不能发下一道净题')]
    return independent_question_problems(reg, rt, sess, '净题', stage) + pending_feedback_problems(reg, rt, sess, '净题')


def lecture_reply_boundary(sess, typ, extra):
    if typ in LECTURE_TYPES and not extra.get('原号重发') and sess['releases']:
        last = sess['releases'][-1]
        if last.get('类型') in LECTURE_TYPES:
            return last
    return None


def transition_continuation_binding(sess, typ, stage, source, draft_sha, body_sha, wire_sha, event_id,
                                    *, lecture_words=None):
    lecture = lecture_words is not None
    need(isinstance(event_id, str) and event_id and event_id == event_id.strip(),
         '[F24] 相邻讲解须用“--学生上条事件”提供学生实际回复号' if lecture else
         '段尾后取下一道净题须用“--继续事件”提供本段尾实收后的新继续原消息号')
    if lecture:
        need(lecture_words.strip(), '[F24] 缺学生上条实际回复的完整原话')
    anchor = lecture_reply_boundary(sess, typ, {}) if lecture else next_question_boundary(sess, typ, stage, source)
    need(anchor is not None, '当前发出项缺对应的上一条实际放行')
    day = sess['day']
    number = anchor['M']
    receipts = existing_delivery_receipts(sess)
    need(0 < number <= len(receipts) and anchor['day'] == day and anchor['端'] in ('GPT', 'Claude'),
         '下一题缺当日实际送达的原段尾')
    ack = receipts[number - 1]
    summary_continuation_time(ack.get('acceptedAtUTC'))
    segments = sess.get('segments') or []
    segment = segments[-1] if segments else {}
    start = segment.get('开始前放行数')
    need(type(start) is int and 0 <= start < len(receipts) and segment.get('宿主开课事件')
         and segment.get('端') == sess['side'], '下一题缺本次真实课堂续段')
    scope = dict(index=len(segments), startReleaseCount=start, openEvent=segment['宿主开课事件'])
    if number <= start:
        opening = sess['releases'][start]
        need(opening.get('类型') == '接手报告' and opening.get('端') == sess['side'] and opening.get('day') == day
             and opening.get('宿主开课事件') == segment['宿主开课事件'], '跨续段下一题缺本次接手报告实收')
        scope['openRelease'] = dict(summary_release_identity(opening, receipts[start]), side=opening['端'])
    else:
        need(anchor['端'] == sess['side'], '当前段尾与授课端不同，缺真实续段接手')
    tail = dict(summary_release_identity(anchor, ack), acceptedAtUTC=ack['acceptedAtUTC'], kind=anchor['类型'])
    schema = LECTURE_REPLY_SCHEMA if lecture else NEXT_QUESTION_CONTINUATION_SCHEMA
    return dict(schema=schema, day=day, originalSide=anchor['端'],
                segment=scope, studentMessageId=event_id, bodyRelease=tail, nextSource=source,
                closing=dict(key=f'release:{day}:{len(receipts) + 1}', side=sess['side'], stage=stage,
                             draftSHA256=draft_sha, bodySHA256=body_sha, payloadSHA256=wire_sha),
                **({'studentText': lecture_words} if lecture else {}))


def transition_proof_field(record):
    return '学生上条凭据' if '学生上条凭据' in record else '净题继续凭据' if '净题继续凭据' in record else None


def check_transition_continuation_record(record, receipt=None):
    name = transition_proof_field(record)
    lecture = name == '学生上条凭据'
    proof = record.get(name)
    need(record.get('类型') in (LECTURE_TYPES if lecture else ('净题',))
         and isinstance(proof, dict), '学生触发凭据缺对应原放行')
    binding = proof.get('binding')
    need(isinstance(binding, dict) and binding.get('schema') == (LECTURE_REPLY_SCHEMA if lecture else NEXT_QUESTION_CONTINUATION_SCHEMA)
         and binding.get('day') == record['day'] and binding.get('nextSource') == record['来源']
         and (not lecture or binding.get('studentText') == record.get('学生上条'))
         and isinstance(proof.get('evidenceId'), str) and proof['evidenceId'], '净题继续凭据结构有误')
    wanted = dict(key=f"release:{record['day']}:{record['M']}", side=record['端'], stage=record['阶段'],
                  draftSHA256=record['草稿SHA256'], bodySHA256=record['正文SHA256'], payloadSHA256=record['投递SHA256'])
    need(binding.get('closing') == wanted, '净题继续凭据未绑定本条原号、稿件和信封')
    summary_continuation_message(binding, proof.get('studentMessage'), proof.get('openingEvent'))
    if receipt is not None:
        need(receipt.get('summaryContinuationSHA256') == evidence.digest(proof)
             and summary_continuation_time(receipt.get('acceptedAtUTC')) >
                 summary_continuation_time(proof['studentMessage']['acceptedAtUTC']), '净题实收未绑定原继续凭据或晚于原话')
    return proof


def replay_transition_continuation(sess, record, receipts):
    number = record['M']
    proof = check_transition_continuation_record(record, receipts[number - 1])
    prefix = dict(sess, side=record['端'], releases=sess['releases'][:number - 1], 投递回执=receipts[:number - 1],
                  接管回执=[], segments=[row for row in sess['segments'] if row['开始前放行数'] < number])
    binding = transition_continuation_binding(prefix, record['类型'], record['阶段'], record['来源'],
                                              record['草稿SHA256'], record['正文SHA256'], record['投递SHA256'],
                                              proof['binding']['studentMessageId'],
                                              lecture_words=proof['binding'].get('studentText'))
    need(binding == proof['binding'], '历史净题继续凭据不属于该次原段尾、续段或题面')
    payload = dict(proof=proof, releaseSHA256=evidence.digest(record), receiptMessageId=receipts[number - 1]['messageId'])
    reply = native_ok(summary_continuation_side(binding), 'replay-summary-continuation', payload)
    need(reply.get('readOnly') is True and reply.get('sameOriginalMessage') is True
         and reply.get('boundPayloadSHA256') == evidence.digest(payload), '原生宿主未核回原净题继续的单次消费')


def has_continuation_proof(record):
    return any(field in record for field in CONTINUATION_FIELDS)


def check_framework_continuation_record(record, receipt=None):
    proof = record.get('同型框架继续凭据')
    need(record.get('类型') == '同型框架' and '小结继续凭据' not in record and isinstance(proof, dict),
         '同型框架缺独立的核后继续凭据')
    binding = proof.get('binding')
    need(isinstance(binding, dict) and binding.get('schema') == FRAMEWORK_CONTINUATION_SCHEMA
         and isinstance(proof.get('evidenceId'), str) and proof['evidenceId'], '同型框架继续凭据结构有误')
    target = dict(key='release:%d:%d' % (record['day'], record['M']), side=record['端'], stage=record['阶段'],
                  draftSHA256=record['草稿SHA256'], bodySHA256=record['正文SHA256'], payloadSHA256=record['投递SHA256'])
    framework, anchor = binding['framework'], binding['bodyRelease']
    need(binding.get('day') == record['day'] and binding.get('closing') == target
         and framework['source'] == record['来源'] and framework['activity']
         and record['来源'].startswith('材料 ' + framework['material'] + '｜')
         and 0 < framework_release_number(anchor, record['day'])
         < framework_release_number(anchor['combinedAssessment'], record['day']) < record['M'],
         '同型框架继续凭据与当天的原题、合并核答、来源或最终投递信封不符')
    summary_continuation_message(binding, proof.get('studentMessage'), proof.get('openingEvent'))
    if receipt is not None:
        need(receipt.get('summaryContinuationSHA256') == evidence.digest(proof)
             and summary_continuation_time(receipt.get('acceptedAtUTC')) >
                 summary_continuation_time(proof['studentMessage']['acceptedAtUTC']),
             '框架实收回执缺原继续凭据或未晚于继续原话')
    return proof


def check_continuation_record(record, receipt=None):
    if transition_proof_field(record):
        return check_transition_continuation_record(record, receipt)
    if record.get('类型') == '同型框架' or '同型框架继续凭据' in record:
        return check_framework_continuation_record(record, receipt)
    return check_summary_continuation_record(record, receipt)


def framework_continuation_replay_binding(sess, record, receipts):
    index = record['M'] - 1
    proof = check_framework_continuation_record(record, receipts[index])
    earlier = sess['releases'][:index]
    segments = [row for row in sess['segments'] if row['开始前放行数'] < record['M']]
    framework_session_releases(dict(sess, releases=earlier, segments=segments), receipts[:index], proof['binding'])
    return proof


def continuation_policy(record, current_version, revisions, version_rows):
    if record.get('类型') != '同型框架':
        return summary_continuation_policy(record, current_version, revisions, version_rows)
    version = record.get('规则版本')
    key = ('同型框架', version)
    if version and key not in revisions:
        current = version == current_version
        if not current:
            original = next((row for row in version_rows if row['版本'] == version), None)
            need(original, '同型框架历史规则版本缺原始字节')
            core = version_bytes(verify_rule_package(original), '发送闸门.py')
            need(core is not None, '同型框架历史规则版本缺原程序')
            marker = ("FRAMEWORK_CONTINUATION_SCHEMA = %r" % FRAMEWORK_CONTINUATION_SCHEMA).encode('ascii')
            current = marker in core
        revisions[key] = current
    return has_continuation_proof(record) or revisions.get(key, False), False


def framework_proof_required(record):
    if record.get('类型') != '同型框架' or not record.get('规则版本'):
        return False
    version_rows = load_json(ADD/'规则版本链.json', default={'items': []})['items']
    needed, _ = continuation_policy(record, rules_version(), {}, version_rows)
    return needed




def read_summary_continuation(binding):
    reply = native_ok(summary_continuation_side(binding), 'read-summary-continuation', binding)
    need(reply.get('readOnly') is True and reply.get('boundPayloadSHA256') == evidence.digest(binding)
         and reply.get('bodyDelivered') is True and reply.get('sameConversation') is True
         and reply.get('afterBodyCompleted') is True and reply.get('currentStudentMessage') is True
         and isinstance(reply.get('evidenceId'), str)
         and reply['evidenceId'], '原生宿主未核回本段正文后当次用户继续原话')
    if binding['schema'] in (SUMMARY_HANDOFF_CONTINUATION_SCHEMA, FRAMEWORK_CONTINUATION_SCHEMA):
        need(reply.get('afterCombinedAssessment') is True, '原生宿主未核回合并核答送达后的新继续')
    if binding['schema'] == FRAMEWORK_CONTINUATION_SCHEMA:
        need(reply.get('frameworkAnchorVerified') is True, '原生宿主未核回本框架所对应的实际题面、收稿及同项合并核答')
    message = reply.get('studentMessage')
    opening = reply.get('openingEvent')
    summary_continuation_message(binding, message, opening)
    proof = dict(binding=binding, evidenceId=reply['evidenceId'], studentMessage=message)
    if opening is not None:
        proof['openingEvent'] = opening
    return proof


def summary_continuation_replay_binding(sess, record, receipts, *, require_handoff_boundary=False):
    proof = check_summary_continuation_record(record, receipts[record['M'] - 1])
    binding = proof['binding']
    earlier = sess['releases'][:record['M'] - 1]
    seg = [row for row in sess['segments'] if row['开始前放行数'] < record['M']]
    body = earlier[record['课段']['bodyRelease'] - 1]
    if '课段' not in body:
        # 旧正文的原字节不含课段。按已绑定的原凭据核回，不用后来改排的备课计划。
        body = dict(body, 课段={'id':binding['sectionId'], 'role':'body', 'complete':True})
    prefix = dict(sess, releases=earlier, segments=seg, 投递回执=receipts[:record['M'] - 1], 接管回执=[])
    expected = summary_continuation_binding(prefix, record['端'], record['阶段'], record['来源'], record['草稿SHA256'],
                                            record['正文SHA256'], record['投递SHA256'], binding['studentMessageId'], body,
                                            binding['bodyRelease'], require_handoff_boundary=require_handoff_boundary)
    need(expected == binding, '原小结的正文课段、续段、回执或当次编号无法核回')
    return proof


def summary_continuation_policy(record, current_version, revisions, version_rows):
    version = record.get('规则版本')
    if version and version not in revisions:
        if version == current_version:
            revisions[version] = True, True
        else:
            original = next((row for row in version_rows if row['版本'] == version), None)
            need(original, '小结历史规则版本缺原始字节')
            core = version_bytes(verify_rule_package(original), '发送闸门.py')
            need(core is not None, '小结历史规则版本缺原程序')
            mark = ("SUMMARY_CONTINUATION_SCHEMA = %r" % SUMMARY_CONTINUATION_SCHEMA).encode('ascii')
            merged_mark = ("SUMMARY_HANDOFF_CONTINUATION_SCHEMA = %r" % SUMMARY_HANDOFF_CONTINUATION_SCHEMA).encode('ascii')
            revisions[version] = mark in core, merged_mark in core
    had_continuation, needs_merged_boundary = revisions.get(version, (False, False))
    needs_continuation = had_continuation or '小结继续凭据' in record or bool(record.get('课段'))
    return needs_continuation, needs_merged_boundary


def replay_summary_continuation(sess, record, receipts, *, require_handoff_boundary=False):
    if record.get('类型') == '同型框架' or '同型框架继续凭据' in record:
        proof = framework_continuation_replay_binding(sess, record, receipts)
    else:
        proof = summary_continuation_replay_binding(sess, record, receipts,
                                                   require_handoff_boundary=require_handoff_boundary)
    payload = dict(proof=proof, releaseSHA256=evidence.digest(record), receiptMessageId=receipts[record['M'] - 1]['messageId'])
    reply = native_ok(summary_continuation_side(proof['binding']), 'replay-summary-continuation', payload)
    need(reply.get('readOnly') is True and reply.get('sameOriginalMessage') is True
         and reply.get('boundPayloadSHA256') == evidence.digest(payload), '原生宿主未核回原继续消息的实际单次消费')


def teaching_deadline(rt, day, typ, side):
    clock = rt.get('occupiedClock') or {}
    need(rt.get('day') == day and clock.get('day') == day, '会话、运行账和真实时钟的日号不一致')
    if typ in CLOCK_EXEMPT_TYPES:
        return None
    need(not clock.get('closed') and not clock.get('paused'), '已关闭或暂停的时钟不能放行教学')
    used = clock.get('occupiedMinutes')
    need(isinstance(used, (int, float)) and not isinstance(used, bool) and 0 <= used < float('inf'),
         '缺少有效的当日占用')
    need(rt.get('timeBasis') == 'occupied-wall-clock-v1', '缺少有效的实际占用时钟，不能放行教学')
    recovery = class_gate().recovery
    remaining = recovery.occupied_remaining_now(rt)
    need(remaining > recovery.EPS, '当前实际占用上限已用尽；报告未完，等当次明确继续')
    grants = recovery.user_overtime_grant_minutes(rt, day)
    if not clock.get('continuationSession'):
        if remaining - grants <= recovery.EPS:
            verify_ordinary_overtime(rt, side, recovery)
            need(recovery.occupied_remaining_now(rt) > recovery.EPS, '普通日当次续时已用尽')
        else:
            # 未独立核回的旧授时不扩大本次预约的发送截止。
            grants = 0
    paused = sum((recovery._utc(row['toUTC']) - recovery._utc(row['fromUTC'])
                  for row in clock.get('pauseIntervals', [])), _dt.timedelta())
    return (recovery._utc(clock['startedAtUTC']) + paused + _dt.timedelta(minutes=300 + grants)).isoformat()


def clock_problems(rt, day, typ, side=None):
    try:
        teaching_deadline(rt, day, typ, side)
    except (GateError, evidence.EvidenceError, ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        return [str(exc)]
    return []


def keep_reserved_deadline(current, reserved):
    if current is None:
        need(reserved is None, '非教学消息不得绑定教学截止')
        return
    need(isinstance(reserved, str) and reserved, '原教学预约未绑定有效截止；只读核回，不重发')
    recovery = class_gate().recovery
    need(recovery._utc(reserved) <= recovery._utc(current), '原教学预约超过当前有效截止，不可投递')

@contextmanager
def admission_runtime_lock(required):
    """沿用可信课堂事务的同一进程锁，覆盖入账到宿主投递回执。"""
    if not required:
        yield
        return
    recovery = class_gate().recovery
    try:
        handle = recovery.acquire_process_runtime_lock(ROOT / RUNTIME)
    except (ValueError, OSError) as exc:
        raise GateError('课堂事实正被另一事务使用，须重新核准入：' + str(exc)) from exc
    try:
        yield
    finally:
        recovery.release_process_runtime_lock(handle)


def previous_image_context(events, sess, earlier_receipts):
    previous = next((event for event in reversed(events) if event.get('kind') == 'release'), None)
    if previous is None or not images(previous['body']):
        return None, None
    record = previous['record']
    day, number = record['day'], record['M']
    original_session = sess if day == sess['day'] else load_session(day)
    receipts = earlier_receipts if day == sess['day'] else existing_delivery_receipts(original_session)
    need(type(number) is int and 1 <= number <= len(receipts)
         and original_session['releases'][number - 1] == record, '上一条有图放行缺原会话回执')
    identity = dict(key=previous['key'], messageId=receipts[number - 1]['messageId'],
                    payloadSHA256=record['投递SHA256'], eventSHA256=evidence.digest(previous))
    return previous, identity


def verified_previous_images(event, identity, readback):
    valid = isinstance(readback, dict) and readback.get('readOnly') is True and readback.get('identity') == identity
    need(valid and isinstance(readback.get('displayedAttachments'), list), '宿主缺上一条图片的本次实际读回')
    manifest = readback['displayedAttachments']
    positions = list(IMAGE.finditer(event['body']))
    need(len(manifest) == len(positions) and all(
        (attachment_original(row)[0], row['start'], row['end']) == (image_source_path(pos.group(2)), pos.start(), pos.end())
        for row, pos in zip(manifest, positions)), '上一条实际显示的图片数量、顺序或原图位不符')
    record = event['record']
    wire = dict(text=printable(event['body'], record['day'], classroom_number(record)), attachments=manifest)
    need(evidence.digest(wire) == identity['payloadSHA256'], '上一条图片读回与实际原投递信封不符')
    return dict(identity=identity, readOnly=True, displayedAttachments=manifest)


def lookup_release_receipt(side, identity):
    # 正式普通账户受控端以整个预约请求的 SHA256 为编号。旧独立适配器继续读其原来源。
    token = identity['reservation']
    local = isinstance(token, str) and re.fullmatch(r'local-res-[0-9a-f]{64}', token)
    operation = 'lookup-local-release' if local else 'lookup-release'
    result = native_ok(side, operation, identity)
    if local and result.get('status') == 'delivered':
        receipt = result.get('receipt')
        need(isinstance(receipt, dict) and receipt.get('hostKind') == 'local-teacher-host'
             and receipt.get('scope') == 'local-checkout'
             and receipt.get('messageId') == 'local-receiver-' + identity['key'],
             '本地收件回执的来源或原消息号不符')
    return result


def confirmed_feedback_retry(sess, typ, stage, body, draft_sha, extra, head, events, earlier_receipts):
    if typ not in CHECK_TYPES:
        return None
    binding_keys = ('作答绑定', '学生原答')

    def bindings(data):
        return [{k: row.get(k) for k in binding_keys} for row in data.get('分稿核答', [data])]

    original = next((r for r in reversed(sess['releases']) if r.get('类型') == typ and r.get('阶段') == stage
                     and r.get('草稿SHA256') == draft_sha and r.get('正文SHA256') == sha_text(body)
                     and bindings(r) == bindings(extra)), None)
    if original is None:
        return None
    number = original['M']
    key = 'release:%d:%d' % (sess['day'], number)
    position, event = next((i, item) for i, item in enumerate(events) if item.get('key') == key)
    need(event.get('record') == original and event.get('body') == body, '原核答正文未在远端日志绑定同一编号')
    commit = git('rev-parse', f'{head}~{len(events) - position - 1}').strip()
    side = original['端']
    identity = dict(side=side, key=key, reservation=original['宿主预留'], eventSHA256=evidence.digest(event),
                    payloadSHA256=original['投递SHA256'], releaseCommit=commit, remoteRef=evidence.BRANCH)
    result = lookup_release_receipt(side, identity)
    expected = earlier_receipts[number - 1]
    receipt = result.get('receipt')
    need(isinstance(receipt, dict), '原核答投递查询缺少原回执')
    # 接管回执还包含接管时刻/截图见证，比较原生投递本身的身份与实收纪录。
    same = receipt == expected
    if expected.get('recoveredAt'):
        fields = ('messageId','payloadSHA256','acceptedAtUTC')
        same = all(receipt.get(k) == expected.get(k) for k in fields) and receipt.get('delivered') is True
        same = same and receipt.get('displayedAttachments') == attachment_manifest(body)
        check_delivery_deadline(original, receipt)
    need(result.get('readOnly') is True and result.get('status') == 'delivered' and result.get('identity') == identity
         and same,
         '原核答已登记，但原宿主投递回执未核回')
    return number, original


def do_release(sess, typ, stage, body, draft_rel, draft_sha, source, reviews, R, extra, *, summary_event=None, student_reply_event=None):
    side = sess['side']
    earlier_receipts = existing_delivery_receipts(sess)
    verify_capability(side)
    hold_authority(side)
    need(not backtrace_problems(), '安装锚或提交回溯不通过')
    need(not sess.get('待处置要求'), '课中新要求尚未逐条处置')
    ledger, head, events = remote_session(sess, allow_pending=True, include_events=True)
    journal = ledger.git_dir / '831-gate-pending.json'
    pending = load_json(journal) if journal.exists() else None
    if pending is None:
        repeated = confirmed_feedback_retry(sess, typ, stage, body, draft_sha, extra, head, events, earlier_receipts)
        if repeated is not None:
            return repeated
    answer_parts = split_feedback_answer(body) if typ in CHECK_TYPES else None
    answer_submissions = []
    if typ in CHECK_TYPES:
        need(typ != '纯判定' and answer_parts and len(reviews) == 2, '核答和完整规范答卷须同条双审，不能单发纯判定')
        answer_submissions = [row.get('作答绑定') for row in extra.get('分稿核答', [extra])]
        check_feedback_projection(extra.get('规范答卷绑定'), answer_parts[1], answer_submissions)
    need(not has_continuation_proof(extra), '继续凭据只能从原生宿主取得')
    summary_proof = None
    lecture_boundary = lecture_reply_boundary(sess, typ, extra)
    need(student_reply_event is None or lecture_boundary is not None, '“--学生上条事件”只用于已有学生回复要求的相邻讲解')
    if typ == '小结':
        wire = dict(text=printable(body, sess['day'], len(sess['releases']) + 1), attachments=attachment_manifest(body))
        binding = summary_continuation_binding(sess, side, stage, source, draft_sha, sha_text(body),
                                               evidence.digest(wire), summary_event)
        section = extra.get('课段') or {}
        body_num = section.get('bodyRelease')
        need(section.get('id') == binding['sectionId'] and section.get('role') == 'closing'
             and type(body_num) is int and binding['bodyRelease']['key'] == 'release:%d:%d' % (sess['day'], body_num),
             '小结和段尾须同条对应本段完整正文')
        if pending is not None:
            summary_proof = check_summary_continuation_record(pending['event']['record'])
            need(summary_proof['binding'] == binding, '待核回的原小结所用用户事件、正文或续段不同')
        else:
            summary_proof = read_summary_continuation(binding)
        extra = dict(extra, 小结继续凭据=summary_proof)
    elif typ == '同型框架':
        need(extra.get('封存序号') and extra.get('准入取文') and extra.get('核答依据运行账摘要'),
             '同型框架须按已封存登记和本次准确冻结稿取用')
        wire = dict(text=printable(body, sess['day'], len(sess['releases']) + 1), attachments=attachment_manifest(body))
        binding = framework_continuation_binding(sess, side, stage, source, body, draft_sha,
                                                 evidence.digest(wire), summary_event, registry(), runtime())
        if pending is not None:
            summary_proof = check_framework_continuation_record(pending['event']['record'])
            need(summary_proof['binding'] == binding, '待核回的原框架所用继续、核答或续段不同')
        else:
            summary_proof = read_summary_continuation(binding)
        extra = dict(extra, 同型框架继续凭据=summary_proof)
    elif next_question_boundary(sess, typ, stage, source) is not None:
        issues = next_question_wait_problems(registry(), runtime(), sess, stage)
        need(not issues, '；'.join(h['msg'] for h in issues))
        wire = dict(text=printable(body, sess['day'], len(sess['releases']) + 1), attachments=attachment_manifest(body))
        binding = transition_continuation_binding(sess, typ, stage, source, draft_sha, sha_text(body),
                                                   evidence.digest(wire), summary_event)
        if pending is not None:
            summary_proof = check_transition_continuation_record(pending['event']['record'])
            need(summary_proof['binding'] == binding, '待核回的原净题所用段尾、用户事件或题面不同')
        else:
            summary_proof = read_summary_continuation(binding)
        extra = dict(extra, 净题继续凭据=summary_proof)
    elif lecture_boundary is not None:
        need(summary_event is None, '相邻讲解不使用段尾净题的“--继续事件”')
        wire = dict(text=printable(body, sess['day'], len(sess['releases']) + 1), attachments=attachment_manifest(body))
        binding = transition_continuation_binding(sess, typ, stage, source, draft_sha, sha_text(body),
                                                   evidence.digest(wire), student_reply_event,
                                                   lecture_words=extra.get('学生上条', ''))
        if pending is not None:
            summary_proof = check_transition_continuation_record(pending['event']['record'])
            need(summary_proof['binding'] == binding, '待核回的原讲解使用不同学生回复')
        else:
            summary_proof = read_summary_continuation(binding)
        extra = dict(extra, 学生上条凭据=summary_proof)
    else:
        need(summary_event is None, '“--继续事件”仅用于合并小结、同型框架或段尾后的新净题')
    intent = dict(day=sess['day'], side=side, draft=draft_rel, draftSHA256=draft_sha, bodySHA256=sha_text(body),
                  stage=stage, type=typ, source=source, extra=extra)
    reg, rt = registry(), runtime()
    reissue_no = reissue_release_number(sess, rt, reg, typ, stage, body, extra)
    if extra.get('倒退原话') or '倒退依据' in extra:
        original, expected_backtrack = backtrack_origin(reg, sess, stage, extra.get('倒退原话'), extra.get('学生上条'))
        need(original is not None and extra.get('倒退依据') == expected_backtrack,
             '放行的倒退依据或原实收与本次请求不同')
        if '封存序号' in extra:
            need(original.get('封存序号') == extra['封存序号'] and original.get('来源') == source
                 and original.get('草稿SHA256') == draft_sha and original.get('正文SHA256') == sha_text(body),
                 '倒退指向的原放行与本次封存稿件不同')
        else:
            need(reviews and all(row.get('倒退依据SHA256') == evidence.digest(expected_backtrack) for row in reviews),
                 '当场倒退须有与该原放行绑定的独立审查')
    deadline = teaching_deadline(rt, sess['day'], typ, side)
    issues = independent_question_problems(reg, rt, sess, typ, stage)
    if pending is None:
        issues += pending_feedback_problems(reg, rt, sess, typ)
    need(not issues, '；'.join(h['msg'] for h in issues))
    if '核答依据运行账摘要' in extra:
        need(extra['核答依据运行账摘要']==evidence.digest(runtime()),'核答依据的冻结稿或运行状态已变，请重核')
    if pending is not None:
        need(pending['intent'] == intent, '有上次未完成的投递，请先运行“核回投递”查回原回执')
        event, wire = pending['event'], pending['wire']
        record = event['record']
        keep_reserved_deadline(deadline, record.get('teachingDeadlineUTC'))
        deadline = record.get('teachingDeadlineUTC')
        need(record['规则版本']==rules_version() and record['放行前'].get('requirementsSHA256')==evidence.digest(append_requirements()),
             '原预留后的规则或要求已经变化，先只读核回该次投递')
        if reissue_no is not None:
            need(wire['text'] == printable(body, sess['day'], reissue_no)
                 and evidence.digest(wire) == extra['原号重发']['原稿']['payloadSHA256'], '重试的原号投递信封与原稿不同')
        if '准入取文' in extra:
            need(wire['text'] == printable(body, sess['day'], record['M']), '重试的准入取文正文与原投递不同')
            verify_release_projection(extra['准入取文'], body, wire['attachments'])
    else:
        need(typ != '收口' or sess.get('state') == '日结中', '收口须先进入本次日结')
        need(typ != '规范答卷', '新放行的规范答卷须随本份冻稿核答合并送达')
        if typ == '接手题':
            need(not any(r.get('接手题绑定') and stage in question_release_stages(r, reg) for r in sess['releases']),
                 '本接手题已随同一讲解正文投递，不再另发同题')
        if extra.get('接手题绑定'):
            question_release_stages(dict(extra, 类型=typ, 阶段=stage, day=sess['day'], 草稿=draft_rel,
                                         草稿SHA256=draft_sha, 正文SHA256=sha_text(body)), reg, replay=True)
        rec = receipt_now()
        approval = None
        if head_rules_differ():
            need(sess.get('state') == '日结中' and typ in ('收口','事务'), '未保存规则的例外仅用于日结的经审收口及事务')
            approval = certify_dayend_append(sess, typ)
        rv = record_version()
        if approval:
            need(approval['version'] == rv, '日结规则在核准后又有变动')
        reqs = append_requirements()
        pre = state_snapshot(reg, rt, rec, sess, rv, reqs)
        if '冷读前像' in extra:
            need(extra['冷读前像']['基准提交'] == pre['ruleHead'], '现场冷读之后规则提交变化，请重核')
        m = len(sess['releases']) + 1
        wire = dict(text=printable(body, sess['day'], reissue_no or m), attachments=attachment_manifest(body))
        if reissue_no is not None:
            need(evidence.digest(wire) == extra['原号重发']['原稿']['payloadSHA256'],
                 '原号重发的正文、原号或有序图片字节与原投递不同')
        if summary_proof is not None:
            need(summary_proof['binding']['closing']['payloadSHA256'] == evidence.digest(wire),
                 '原继续许可与当前投递信封已不同')
        display_hits, _ = check_width(wire['text'])
        if typ == '接手报告' and source == '原简报':
            display_hits += check_formula_language(wire['text'], R)
        need(not display_hits, '；'.join(h['code'] + '：' + h['msg'] for h in display_hits))
        if '准入取文' in extra:
            verify_release_projection(extra['准入取文'], body, wire['attachments'])
        key = 'release:%d:%d' % (sess['day'], m)
        request = dict(key=key, wire=wire, intent=intent, state=pre, approvedHead=git('rev-parse','HEAD').strip(),
                       pendingRequirements=active_requirements(reqs), previousDelivery=earlier_receipts[-1:])
        previous_image, image_identity = previous_image_context(events, sess, earlier_receipts)
        if image_identity is not None:
            request['previousImageExpectation'] = image_identity
        scope_proof = release_requirement_scope(reqs, typ)
        if scope_proof is not None:
            request['requirementScopeProof'] = scope_proof
        if deadline is not None:
            request['teachingDeadlineUTC'] = deadline
        if summary_proof is not None:
            request['summaryContinuationProof'] = summary_proof
        reservation = native_ok(side, 'reserve-release', request)
        if reissue_no is not None:
            need(reservation.get('boundReissueSHA256') == evidence.digest(extra['原号重发']),
                 '宿主未核准本段的原放行和本次真实用户原话')
        image_readback = None
        if image_identity is not None:
            image_readback = verified_previous_images(previous_image, image_identity, reservation.get('previousImageReadback'))
        if summary_proof is not None:
            need(reservation.get('boundSummaryContinuationSHA256') == evidence.digest(summary_proof),
                 '原生宿主未独占预约本条使用的当次继续凭据')
        if scope_proof is not None:
            scope_sha = evidence.digest(scope_proof)
            need(reservation.get('boundRequirementScopeSHA256') == scope_sha,
                 '可信宿主未核准本稿按原事件计算的取代范围')
        if deadline is not None:
            need(reservation.get('teachingDeadlineUTC') == deadline, '可信宿主未独立核准本次教学截止')
        need(reservation.get('reservationId') and reservation.get('payloadSHA256') == evidence.digest(wire) and
             all(reservation.get(x) is True for x in ('noUnapprovedEvents','studentContextVerified','previousImagesVerified','currentStageVerified','clockVerified','requirementsVerified')),
             '待投递的正文、当前活动、学生原话、时钟或图片未获宿主确认')
        rt_bytes = (ROOT / RUNTIME).read_bytes()
        if '核答依据运行账摘要' in extra:
            need(extra['核答依据运行账摘要']==evidence.digest(json.loads(rt_bytes)),'核答依据在放行期间发生变化')
        snap = SESS / '运行账快照' / ('第%02d天' % sess['day']) / (sha_bytes(rt_bytes) + '.json')
        snap.parent.mkdir(parents=True, exist_ok=True)
        if not snap.exists():
            with tempfile.NamedTemporaryFile(dir=snap.parent, delete=False) as stream:
                stream.write(rt_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(stream.name, snap)
        need(sha_file(snap) == pre['runtimeSHA256'], '运行账在放行期间发生变化')
        record = dict(M=m, day=sess['day'], at=now(), 类型=typ, 阶段=stage, 草稿=draft_rel, 草稿SHA256=draft_sha,
                      正文SHA256=sha_text(body), 来源=source, 审查=reviews, 规则版本=rv, 放行前=pre,
                      放行前摘要=sha_text(json.dumps(pre,ensure_ascii=False,sort_keys=True)), 端=side,
                      运行账快照=rel(snap), 宿主预留=reservation['reservationId'], 投递SHA256=evidence.digest(wire), **extra)
        if approval:
            record['日结追加核准'] = approval
        if scope_proof is not None:
            record['要求范围核准SHA256'] = scope_sha
        if image_readback is not None:
            record['上一条图片读回'] = image_readback
        if deadline is not None:
            record['teachingDeadlineUTC'] = deadline
            record['teachingObservedAtUTC'] = json.loads(rt_bytes)['occupiedClock']['lastObservedAtUTC']
        record['放行后摘要'] = sha_text(json.dumps(record, ensure_ascii=False, sort_keys=True))
        record['hmac'] = sign(record)
        event = dict(schema=1, kind='release', key=key, record=record, body=body)
        pending = dict(intent=intent, event=event, wire=wire, expectedHead=head)
        if '准入取文' in extra:
            verify_release_projection(extra['准入取文'], body, wire['attachments'])
        save_json(journal, pending)
    real_teaching_clock = typ not in CLOCK_EXEMPT_TYPES and rt.get('timeBasis') == 'occupied-wall-clock-v1'
    with admission_runtime_lock(real_teaching_clock or reissue_no is not None or '准入取文' in extra or '核答依据运行账摘要' in extra):
        if reissue_no is not None:
            reissue_release_number(sess, runtime(), reg, typ, stage, body, extra)
            need(wire['attachments'] == attachment_manifest(body), '锁内原号重发的有序图片字节已变')
        keep_reserved_deadline(teaching_deadline(runtime(), sess['day'], typ, side), deadline)
        if '核答依据运行账摘要' in extra:
            need(extra['核答依据运行账摘要']==evidence.digest(runtime()),'锁内收稿或核答依据已变，须按真实状态重核')
        if '准入取文' in extra:
            verify_release_projection(extra['准入取文'], body, wire['attachments'])
        if answer_parts:
            check_feedback_projection(extra['规范答卷绑定'], answer_parts[1], answer_submissions)
        release_commit = ledger.append(event, pending['expectedHead'])
        remote_head, rows = ledger.read()
        need(ledger.event_commit(remote_head, rows, event, pending['expectedHead']) == release_commit,
             '投递前远端回读与本次放行提交不符')
        if '准入取文' in extra:
            try:
                verify_release_projection(extra['准入取文'], body, wire['attachments'])
            except (GateError, OSError) as exc:
                raise GateError('本条放行已入日志，投递前复核失败，保留待处理投递记录：' + str(exc)) from exc
        if answer_parts:
            check_feedback_projection(extra['规范答卷绑定'], answer_parts[1], answer_submissions)
        try:
            keep_reserved_deadline(teaching_deadline(runtime(), sess['day'], typ, side), deadline)
        except (GateError, evidence.EvidenceError, ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
            raise GateError('本条已经入日志，当前时钟不准投递；保留待核记录：' + str(exc)) from exc
        delivery = dict(key=event['key'], reservation=record['宿主预留'], wire=wire,
                        remoteHead=remote_head, releaseCommit=release_commit,
                        remoteRef=evidence.BRANCH, eventSHA256=evidence.digest(event))
        if deadline is not None:
            delivery['teachingDeadlineUTC'] = deadline
        if summary_proof is not None:
            delivery['summaryContinuationSHA256'] = evidence.digest(summary_proof)
        ack = native_ok(side, 'deliver-release', delivery, 'delivered')
    complete_delivery(sess, record, wire, ack, journal)
    return record['M'], record


def teaching_delivery_observation(record, utc):
    observed = record.get('teachingObservedAtUTC')
    snapshot = record.get('运行账快照')
    if snapshot is not None:
        digest = (record.get('放行前') or {}).get('runtimeSHA256')
        day = record['day']
        need(isinstance(digest, str) and re.fullmatch(r'[a-f0-9]{64}', digest),
             '教学放行缺运行账快照摘要')
        expected = SESS / '运行账快照' / ('第%02d天' % day) / (digest + '.json')
        need(snapshot == rel(expected) and not expected.is_symlink(), '教学放行运行账快照路径不符')
        if expected.is_file():
            raw = expected.read_bytes()
            need(sha_bytes(raw) == digest, '教学放行运行账快照字节不符')
            runtime_snapshot = json.loads(raw)
            clock = runtime_snapshot['occupiedClock']
            last = clock['lastObservedAtUTC']
            need(runtime_snapshot['day'] == clock['day'] == day
                 and utc(clock['startedAtUTC']) <= utc(last), '教学放行时钟快照日号或观察顺序不符')
            need('teachingObservedAtUTC' not in record or observed == last,
                 '教学放行观察与原快照不符')
            observed = last
    # 对端尚未保存时，本端可能只有原独立放行事件。旧事件没有单列观察时仍用其原 at。
    return utc(observed) if observed is not None or 'teachingObservedAtUTC' in record else None


def check_delivery_deadline(record, proof):
    if 'teachingDeadlineUTC' not in record:
        return
    deadline = record['teachingDeadlineUTC']
    utc = class_gate().recovery._utc
    try:
        accepted = utc(proof.get('acceptedAtUTC'))
        cutoff = utc(deadline)
        released = _dt.datetime.fromisoformat(record.get('放行时间') or record.get('at'))
        need(released.utcoffset() is not None, '教学放行时间缺明确时区')
        observed = teaching_delivery_observation(record, utc)
    except (OSError, TypeError, ValueError, KeyError) as exc:
        raise GateError('宿主教学回执缺实际入库UTC、原放行时间或可信时钟证据') from exc
    need(proof.get('teachingDeadlineUTC') == deadline and accepted < cutoff,
         '宿主教学回执未绑定原截止，或实际入库不早于截止')
    # 放行时间只记秒，同秒先后仍由原授权提交与实收身份链核实。
    need(accepted >= released, '宿主教学实际入库早于原放行时间')
    need(observed is None or accepted >= observed, '宿主教学实际入库早于原时钟观察')


def existing_delivery_receipts(sess):
    """按放行序号读回两种已存格式，接管行的宿主回执保存在截图记录中。"""
    released = sess['releases']
    takeover = {}
    for row in sess.get('接管回执', []):
        number = row.get('record')
        proof = row.get('宿主回执')
        need(type(number) is int and 1 <= number <= len(released) and number not in takeover and
             isinstance(proof, dict) and proof.get('recoveredAt'), '接管回执缺唯一的原放行编号或宿主证据')
        takeover[number] = proof
    direct = sess.get('投递回执', [])
    need(len(direct) + len(takeover) == len(released), '本地既往放行与投递、接管回执数量不符')
    ordinary = iter(direct)
    ordered, ids = [], set()
    for number, rec in enumerate(released, 1):
        proof = takeover[number] if number in takeover else next(ordinary)
        mid = proof.get('messageId') if isinstance(proof, dict) else None
        need(rec.get('M') == number and isinstance(mid, (str, int)) and not isinstance(mid, bool) and mid and
             mid not in ids and rec.get('投递SHA256') and proof.get('payloadSHA256') == rec['投递SHA256'],
             '既往回执与原放行的序号、信封或唯一宿主消息号不符')
        check_delivery_deadline(rec, proof)
        if sealed_lesson_backtrack(rec):
            backtrack = rec['倒退依据']
            key = backtrack.get('key') if isinstance(backtrack, dict) else None
            target = re.fullmatch(r'release:%d:([1-9][0-9]*)' % rec['day'], key or '')
            origin = int(target[1]) if target else 0
            need(0 < origin < number, '封存回段回执缺本日更早的原正文流水')
            original = released[origin - 1]
            need(not sealed_lesson_backtrack(original) and backtrack == summary_release_identity(original, ordered[origin-1])
                 and all(rec.get(field) == original.get(field) for field in
                         ('day', '类型', '阶段', '来源', '封存序号', '草稿SHA256', '正文SHA256')),
                 '封存回段回执未绑定同一原封存正文与实收')
        if has_continuation_proof(rec) or 'summaryContinuationSHA256' in proof:
            check_continuation_record(rec, proof)
        ids.add(mid)
        ordered.append(proof)
    return ordered


def complete_delivery(sess, record, wire, ack, journal):
    mid = ack.get('messageId')
    need(ack.get('delivered') is True and ack.get('payloadSHA256') == record['投递SHA256'] and
         isinstance(mid, (str, int)) and not isinstance(mid, bool) and bool(mid) and
         ack.get('noUnapprovedEvents') is True and ack.get('displayedAttachments') == wire['attachments'],
         '宿主缺少对应正文或有序图片的显示回执')
    check_delivery_deadline(record, ack)
    if has_continuation_proof(record) or 'summaryContinuationSHA256' in ack or framework_proof_required(record):
        check_continuation_record(record, ack)
    number = record['M']
    receipts = existing_delivery_receipts(sess)
    released = sess['releases']
    need(all(r.get('messageId') != mid for r in receipts[:number-1]), '该宿主消息号已经对应其他放行')
    if len(released) == number - 1:
        released.append(record)
        sess.setdefault('投递回执', []).append(ack)
        save_session(sess)
    else:
        need(len(released) == number and released[-1] == record and receipts[-1] == ack,
             '本地已有放行或回执与本次宿主读回不符')
    line = json.dumps(dict(M=number,day=sess['day'],草稿SHA256=record['草稿SHA256'],hmac=record['hmac']), ensure_ascii=False)
    if line not in local_log():
        local_log_append(line)
    journal.unlink()


def cmd_recover_delivery(a):
    journal = git_dir() / '831-gate-pending.json'
    if not journal.exists():
        print('本检出没有待核回的投递。')
        return 0
    pending = load_json(journal)
    event, wire = pending['event'], pending['wire']
    record = event['record']
    day, number, side = record['day'], record['M'], record['端']
    need(type(day) is int and day > 0 and type(number) is int and number > 0 and side in ('GPT','Claude'),
         '待核回的放行缺准确的日号、编号或授课端')
    hold_authority(side)
    sess = load_session(day)
    need(sess.get('day') == day and sess.get('side') == side and record.get('hmac') == sign(record),
         '待核回的放行未绑定原持权端和会话')
    ledger, head, rows = remote_session(sess, allow_pending=True, include_events=True)
    key = 'release:%d:%d' % (day, number)
    need(event.get('kind') == 'release' and event.get('key') == key and event in rows,
         '远端缺本次待核回的原始放行事件，保留待处理记录')
    need(wire.get('text') == printable(event['body'], day, classroom_number(record)) and sha_text(event['body']) == record['正文SHA256'] and
         isinstance(wire.get('attachments'), list) and evidence.digest(wire) == record['投递SHA256'],
         '待核回的原信封与远端放行文字、编号或有序附件不符')
    release_commit = ledger.event_commit(head, rows, event, pending['expectedHead'])
    identity = dict(side=side, key=key, reservation=record['宿主预留'], eventSHA256=evidence.digest(event),
                    payloadSHA256=record['投递SHA256'], releaseCommit=release_commit, remoteRef=evidence.BRANCH)
    if has_continuation_proof(record) or framework_proof_required(record):
        identity['summaryContinuationSHA256'] = evidence.digest(check_continuation_record(record))
    result = lookup_release_receipt(side, identity)
    need(result.get('readOnly') is True and result.get('status') == 'delivered',
         '宿主只读查询未证实已经投递，保留原日志及待处理记录')
    need(result.get('identity') == identity and isinstance(result.get('receipt'), dict),
         '宿主原回执与待查询的授课端、原授权提交、预留或信封不符')
    visible = classroom_number(record)
    identifier = (f'第{day}天第{number}条' if visible == number else
                  f'第{day}天流水{number}（课堂第{visible}条）')
    print(f'【教师侧·核回投递·原放行】{identifier}，原登记端 {side}。', file=sys.stderr)
    complete_delivery(sess, record, wire, result['receipt'], journal)
    if result['receipt'].get('scope') == 'local-checkout':
        print(f'已核回{identifier}的本地受控收件回执。平台显示另按原入口核对。')
    else:
        print(f'已核回{identifier}的原投递回执。')
    return 0

def cmd_check(a):
    """核：当场写的消息。"""
    R = rules()
    sess = current_session()
    verify_capability(sess['side'])
    remote_session(sess, allow_pending=True)
    need(sess['state'] in ('open', '日结中', '待换日'), '会话未打开')
    p, raw, h, body = read_draft(a.draft)
    typ = h.get('类型', '')
    if head_rules_differ():
        need(sess['state'] == '日结中' and typ in ('收口','事务'), '规则改动先保存；日结只追加规则须核过后才能用于收口或事务')
    need(typ in ONSPOT_TYPES, '“核”只收当场写的类型：' + '、'.join(ONSPOT_TYPES) + '；封存成品只能“取”')
    need(typ != '纯判定', '不能单发纯判定；请同一条写【核答】和【规范答卷】并完成两份审查')
    if sess['state'] == '待换日':
        need(typ in ('事务', '接手报告'), '换日可信事务完成前只放行接手报告和事务')
    if sess['state'] == '日结中':
        need(typ in ('收口', '事务'), '日结开始后只放行收口和事务')
    need(rel(p).startswith('发送闸门/会话/草稿/第%02d天/' % sess['day']), '当场草稿须放在 发送闸门/会话/草稿/第%02d天/' % sess['day'])
    reg, rt, rec = registry(), runtime(), receipt_now()
    stage = h.get('阶段', '')
    hits = pending_feedback_problems(reg, rt, sess, typ)
    reissue = reissue_intent(sess, rt, reg, h, a.student_prev or '', body)
    lesson = {}
    if reissue is None:
        lesson, lesson_hits = onsite_lesson_metadata(sess, typ, stage, body, sha_text(raw), R)
        hits += lesson_hits
    answering = answering_now(rt, sess)
    answer_text = ''
    reading_proof = None
    answer_parts = split_feedback_answer(body) if typ == '核答反馈' else None
    if typ in ('核答反馈', '纯判定', '读题核对'):
        need(stage, '核答类须写“阶段”')
        ref = h.get('学生原答', '')
        if typ == '读题核对' and h.get('学生事件'):
            need(not ref or ref == '学生事件 '+h['学生事件'], '读题核对的原答与本次学生事件号不同')
            answer_text, reading_proof = read_guided_reading(sess, reg, rt, stage, h['学生事件'])
        else:
            answer_text, ahits = resolve_student_answer(ref, rt, stage)
            hits += ahits
        if typ != '读题核对' and not any(ident[4]==stage for ident in submission_index(rt,include_history=False)):
            hits.append(hit('F27', '对应冻结稿还不在运行账里：交卷前不发核答'))
    receipt_proof={}
    if typ == '事务' and h.get('收稿'):
        hits += check_receipt_header(h['收稿'],sess,rt,h.get('学生事件'),receipt_proof)
    back_words = h.get('倒退原话', '')
    back_binding, back_hits = backtrack_for_entry(reg, sess, stage, back_words, a.student_prev)
    hits += back_hits
    if reissue is None and (typ != '小结' or not lesson):
        hits += progress_check(reg, rt, rec, sess, stage, typ, '' if back_hits else back_words, '', False)
    hits += rhythm_check(sess, typ, a.student_prev)
    source = h.get('来源', '')
    if reissue is not None:
        need(source in ('', '当场') and not h.get('倒退原话'), '原号重发须用当场稿并保留原放行绑定')
    elif source.startswith('材料'):
        hits.append(hit('F25', '已审材料必须经双审封存后使用取命令'))
    else:
        day = sess['day']
        seal = head_json('发送闸门/备课/第%02d天/封存清单.json' % day, default={})
        fingerprint = sha_text(body)
        if any(it.get('正文SHA256') == fingerprint for it in seal.get('items', [])):
            hits.append(hit('F25', '正文与已封存成品一致，须使用“取”'))
        quoted = [q for q in h.get('原题引文', '').split('｜') if q]
        if quoted:
            questions = day_admitted_texts(reg, day, questions_only=True)
            if not all(q in body and any(q in question for question in questions) for q in quoted):
                hits.append(hit('F25', '原题引文须逐字出现在正文和当日登记题面中'))
        if typ == '小结' and lesson:
            raw_scope = summary_review_scope(p, h, None)
            # 只保同段已经实收的原文引用，仍不许绕过一份已经准备好的封存稿。
            quoted += [part for item in raw_scope['本段正文'] for part in sentences(item['正文']) if part.strip() in body]
        if overlap_with_admitted(answer_parts[0] if answer_parts else body,
                                 day_admitted_texts(reg, day), [answer_text] + quoted) > R['重合上限']:
            hits.append(hit('F25', '与封存或准入正文高度重合：封存成品须用“取”；失效材料须重新双审封存'))
    instructions = ''
    if typ == '收口':
        need(sess['state'] == '日结中', '收口须先进入本次日结')
        analysis = daily_report_analysis(sess['day'])
        problems, instructions = daily_analysis_issues(analysis, sess, rt)
        hits += [hit('F19', problem) for problem in problems]
        if not daily_closing_matches(body, instructions):
            hits.append(hit('F19', '本续段收口须逐字使用日报中的改进指令'))
            instructions = ''
    bh, extra, _ = body_checks(body, typ, sess['day'], R,reg,None,answer_text,answering and reissue is None,stage=stage,source=source,
                               closing_instructions=instructions if not hits else '',draft_header=h)
    hits += bh
    if typ == '纯判定' and answer_text == '':
        hits.append(hit('F20', '照片原答不许纯判定'))
    nrev = max(required_reviews(typ, extra, False), int(back_binding is not None))
    revs, cold_capture = [], {}
    if nrev and not hits:
        revs, rh = reviews_for(p, raw, body, typ, nrev, sess.get('side'), False, cold_capture=cold_capture)
        hits += rh
        if reading_proof and any(r.get('读题依据SHA256') != evidence.digest(reading_proof) for r in revs):
            hits.append(hit('F26','本次读题原件或事件与独审核回的三行不同'))
    if hits:
        print_hits(hits)
        return 1
    extra_fields=dict(学生上条=a.student_prev or '',倒退原话=h.get('倒退原话',''),学生原答=h.get('学生原答',''),收稿=h.get('收稿',''), **cold_capture)
    if back_binding is not None:
        extra_fields['倒退依据'] = back_binding
    if lesson:
        extra_fields['课段'] = lesson
    if reissue is not None:
        number = reissue['登记']['number']
        extra_fields.update(课堂条号=number, 重发原条=number, 原号重发=reissue)
    if reading_proof is not None:
        extra_fields.update(读题依据=reading_proof, 核答依据运行账摘要=evidence.digest(rt))
    need(not extra_fields['收稿'] or typ=='事务','只有事务可以登记收稿')
    assessment=None
    if extra_fields['收稿']:
        need(receipt_proof and receipt_proof['binding']['stage']==stage,'收稿须对应同一作答阶段的真实学生事件')
        extra_fields['收稿凭据']=receipt_proof
        extra_fields['核答依据运行账摘要']=evidence.digest(rt)
    if typ in CHECK_TYPES and extra_fields['学生原答']:
        drafts={}
        index=submission_index(rt,include_history=False,drafts=drafts)
        ident=bind_submission(dict(extra_fields,阶段=stage),index,False)
        need(ident,'收稿或核答须唯一绑定活动、尝试及冻结键')
        extra_fields['作答绑定']=binding_fields(ident)
        extra_fields['核答依据运行账摘要']=evidence.digest(rt)
        extra_fields['规范答卷绑定'] = bind_feedback_answer(answer_parts, reg, rt, sess, ident)
        assessment=assessment_scope(reg,rt,ident,drafts[ident],answer_parts[0])
    extra_fields['经济学核验']=economics_evidence(raw,body,typ,stage,source or '当场',sess['side'],revs,assessment)
    if assessment is not None:
        candidate=dict(extra_fields,类型=typ,阶段=stage,草稿=rel(p),草稿SHA256=sha_text(raw),审查=revs,
                       正文SHA256=sha_text(body),M=len(sess['releases'])+1)
        _,_,checked,issues=submission_events(dict(sess,releases=sess['releases']+[candidate]),rt,reg)
        need(not issues and ident in checked,'；'.join(issues) or '核答前须收齐同一冻结版本的原件并核清全部输出')
    continuation = {key: value for key in ('summary_event', 'student_reply_event')
                    if (value := getattr(a, key, None)) is not None}
    _, rec_ = do_release(sess,typ,stage,body,rel(p),sha_text(raw),source or '当场',revs,R,extra_fields, **continuation)
    print_delivery(body, sess['day'], classroom_number(rec_))
    return 0


def sealed_review_readback(day,it,p,raw,h,body):
    hits = []
    it = recover_original_packets(it)
    hits.extend(sealed_canary_retirement_hits(it))
    hits.extend(hit('F26', why) for why in seal_storage_problems(it))
    hits.extend(hit('F26', why) for why in retained_review_issues(it.get('历史审单', [])))
    actual_revs, errs = reviews_for(p, raw, body, it['类型'], 2, stored_review_side(it['审查']), True,
                                   archived=it.get('原签审查包'))
    hits += errs
    hits += current_figure_review_hits(body, actual_revs)
    if not errs:
        prep=preparation_attestation(day,raw,h,actual_revs)
        if day>1 and it.get('备课核验')!=prep:
            hits.append(hit('F26','第%d天真实GPT备课凭据与封存不一致'%day))
        gold=economics_evidence(raw,body,it['类型'],it['阶段'],it['来源'],stored_review_side(actual_revs),actual_revs)
        if not it.get('经济学核验') or it['经济学核验'].get('payloadSHA256')!=gold.get('payloadSHA256'):
            hits.append(hit('F26','封存后题源、独立经济学核验或正文绑定不同'))
    if not review_rows_match(actual_revs, it['审查']):
        hits.append(hit('F26', '成品未绑定本次核回的两份有效审查'))
    for rv_ in it['审查']:
        f = ROOT / rv_['file']
        if not f.is_file() or sha_file(f) != rv_['sha256']:
            hits.append(hit('F26', '封存审查记录缺失或改过：' + rv_['file']))
    hits += supplementary_reviews_missing(it)
    return it, actual_revs, hits


def sealed_item_filename(item):
    if item.get('草稿'):
        filename = Path(item['草稿']).name
        need(filename == f"{item['序号']:03d}-{item['类型']}.md", '封存序号与登记草稿文件名不一致')
        return filename
    return item['序号']  # 仅无封存的计划预览用登记文件名作为索引。


def next_sealed_item(items, reg, rt, rec, sess, *, continuation=None):
    sent = {r.get('封存序号') for r in sess['releases']}
    last = next((r for r in reversed(sess['releases']) if r['类型'] not in ('事务', '接手报告')), {})
    if last.get('类型') in ('核答反馈', '核答材料') and last.get('规范答卷绑定'):
        frozen = {(r.get('作答绑定') or {}).get('冻结键') for r in last.get('分稿核答', [last])}
        for item in items:
            if (item['类型'] != '同型框架' or item['序号'] in sent or item['阶段'] != last.get('阶段')
                    or not item.get('材料')):
                continue
            material = material_by_id(reg, item['材料'])
            if stage_frozen_keys(reg, item['阶段'], material) == frozen:
                return item
    if continuation is not None:
        item = next((row for row in items if sealed_item_filename(row) == continuation['filename']), None)
        need(item and (item['类型'], item['阶段']) == (continuation['kind'], continuation['stage'])
             and item.get('来源', continuation['source']) == continuation['source'],
             '封存清单缺本课段应接续的原分块或小结')
        return item
    restart_a1 = sess['day'] == 1 and a1_restart_teaching(reg, rt)
    depth_materials = {mid for _, _, actions, _ in cold.depth_cold_specs(reg) for mid in actions.values()}

    def available(item):
        mid = item.get('材料')
        if not mid:
            mid = item.get('来源', '').partition('｜')[0].removeprefix('材料 ')
        if mid not in depth_materials:
            return True
        material = material_by_id(reg, mid)
        try:
            context = recovery_source_request(material, reg, rt)
        except GateError:
            return False
        request = dict(context, action='release', audience='student', stageId=material['stageId'],
                       activityId=material['activityId'], materialId=mid)
        _, errors = class_gate().recovery.resolve_execution(reg, rt, request)
        return not errors

    return next((item for item in items if item['类型'] != '规范答卷' and item['序号'] not in sent
                 and available(item)
                 and item.get('来源') != A1_RESTART_SOURCE
                 and not (restart_a1 and item.get('来源') == A1_FIRST_HANDOFF)
                 and not progress_check(reg, rt, rec, sess, item['阶段'], item['类型'], '', '', False)), None)


def cmd_take(a):
    """取：封存成品。"""
    R = rules()
    sess = current_session()
    verify_capability(sess['side'])
    remote_session(sess, allow_pending=True)
    need(sess['state'] == 'open', '只有上课中（会话打开、未日结、不待换日）才能取封存成品')
    need(reissue_request_number(a.student_prev) is None, '编号重发须用“核”提交当前同号原话及原放行正文')
    need(not head_rules_differ(), '核心规则或程序与 HEAD 不同：规则改动先保存再放行')
    day = sess['day']
    seal_rel = '发送闸门/备课/第%02d天/封存清单.json' % day
    hb = head_bytes(seal_rel)
    need(hb is not None, '第%d天还没有已提交的封存清单' % day)
    need(sha_bytes(hb) == sha_file(ROOT / seal_rel), '工作区封存清单与 HEAD 不同：封存清单只能在维护保存后使用')
    seal = json.loads(hb.decode('utf-8'))
    reg, rt, rec = registry(), runtime(), receipt_now()
    done = {r.get('封存序号') for r in sess['releases']}
    items = seal['items']
    continuation = None
    restart_a1 = day == 1 and a1_restart_teaching(reg, rt)
    if day == 1 and restart_active(rt):
        plan = prepared_plan(day)
        paired = reviewed_restart_releases(rt, sess, reg)
        continuation = restart_lesson_item(sess, plan, paired, restart_a1=restart_a1)
    if a.index:
        it = next((x for x in items if x['序号'] == a.index), None)
        need(it, '封存清单没有序号 %s' % a.index)
    else:
        it = next_sealed_item(items, reg, rt, rec, sess, continuation=continuation)
        need(it is not None, '没有当前可放行的封存成品')
    next_question = next_question_boundary(sess, it['类型'], it['阶段'], it['来源'])
    event = getattr(a, 'summary_event', None)
    if next_question is not None:
        waits = next_question_wait_problems(reg, rt, sess, it['阶段'])
        need(not waits, '；'.join(h['msg'] for h in waits))
        need(event, '段尾后取下一道净题须用“--继续事件”提供本段尾实收后的新继续原消息号')
    need(event is None or it['类型'] in ('小结', '同型框架') or next_question is not None,
         '“--继续事件”仅用于合并小结、同型框架或段尾后的新净题')
    print(f"【教师侧·取·所选封存项】第{day}天，序号 {it['序号']}，{it['阶段']}，{it['草稿']}。", file=sys.stderr)
    back_binding, hits = backtrack_for_entry(reg, sess, it['阶段'], a.back_words, a.student_prev, sealed=it)
    if it['类型'] == '规范答卷':
        print('规范答卷随这份冻结稿的核答合并送达，只占一个放行号。')
        return 1
    if it['类型'] == '接手题':
        hits.append(hit('F23', '新放行的接手题须与本次登记讲解合为一份正文并分别取得许可'))
    if it['序号'] in done and not (a.resend_reason or a.back_words):
        hits.append(hit('F21', '这条封存成品已发过；重发须写重发原因或倒退原话'))
    p = ROOT / it['草稿']
    p, raw, h, body = read_draft(p)
    if sha_text(raw) != it['草稿SHA256']:
        hits.append(hit('F23', '封存后改过：草稿与封存哈希不符'))
    h, body = parse_draft(raw)
    source = h.get('来源', '')
    if source == A1_RESTART_SOURCE and not (restart_a1 and continuation and
                                           continuation['source'] == source and it['序号'] not in done):
        hits.append(hit('F21', 'A1纯讲解只供已核答重启按原序接续第三块'))
    if source == A1_FIRST_HANDOFF and restart_a1:
        hits.append(hit('F21', 'A1已核答重启只续讲解，原接手题不重发'))
    projection = {}
    if not hits:
        hits += admitted_equal(source, body, reg, live=True, stage=it['阶段'], sealed=it,
                           day=day, projection=projection, opening_replay=a.back_words or a.resend_reason)
    if hits:
        print_hits(hits)
        print('请核当前进度与材料来源；封存失效的材料需重审重封。')
        return 1
    restart_ok = restart_review_allowed(it['阶段'], rt, sess, reg)
    if continuation and sealed_item_filename(it) == continuation['filename'] and it['序号'] not in done:
        need((it['类型'], it['阶段'], it['来源'], sha_text(body)) ==
             (continuation['kind'], continuation['stage'], continuation['source'], continuation['body_sha256']),
             '本课段续发的封存项与原分块或小结不同')
        restart_ok = True
    if it['类型'] != '同型框架':
        hits += progress_check(reg, rt, rec, sess, it['阶段'], it['类型'], a.back_words or '', a.resend_reason or '', restart_ok)
    if it['类型'] == '规范答卷':
        hits += score_rate_before_answer(sess, it['阶段'], reg)
    hits += rhythm_check(sess, it['类型'], a.student_prev)
    m = material_by_id(reg, it['材料']) if it.get('材料') else None
    section, section_hits = lesson_metadata(sess, it['类型'], it['阶段'], h.get('来源', ''), body, R,
                                           replay=bool(a.back_words or a.resend_reason),
                                           original_replay=back_binding is not None)
    hits += section_hits
    bound_drafts={}
    teaching_summary = it['类型'] == '小结' and section and (m or {}).get('contentType') == 'teaching'
    if it['类型'] in ('核答材料','规范答卷','小结','同型框架') and not teaching_summary:
        keys=stage_frozen_keys(reg,it['阶段'],m)
        current={}
        submission_index(rt,include_history=False,drafts=current)
        bound_drafts={ident:fd for ident,fd in current.items() if ident[0] in keys}
        if not keys or {ident[0] for ident in bound_drafts}!=keys:
            hits.append(hit('F27','本材料所需的实际冻结版本或作答绑定缺失'))
        elif it['类型']!='核答材料':
            hits+=answer_release_problems(sess,reg,rt,bound_drafts)
    originals = original_sentences(reg, m) if m and it['类型'] == '净题' else set()
    if projection.get('接手题绑定') and waiting_submissions(sess, rt):
        hits.append(hit('F27', '接手前须收齐并核清此前待核作答'))
    bh, extra, _ = body_checks(body, it['类型'], day, R, reg, m, '', answering_now(rt, sess), originals, it.get('宽度'),is_first_block(it['来源']),stage=it['阶段'],source=it['来源'],draft_header=h)
    hits += bh
    if not bh and it['类型'] in ('讲解', '补救') and not written_teaching(body):
        field = registered_companion_figure(body, it['类型'], reg, m, it['来源'])
        if field and not any(row.get('阶段') == it['阶段'] and row.get('来源', '').startswith(field + '｜块 1-')
                             for row in sess['releases']):
            hits.append(hit('F16', '单发配图前须已放行同目标的讲解正文'))
    it, actual_revs, review_hits = sealed_review_readback(day,it,p,raw,h,body)
    hits += review_hits
    cold_capture = {}
    if not hits and it['类型'] in cold.COLD_TYPES:
        hits += [hit('F26', why) for why in cold_read_check(p, raw, body, h, actual_revs, capture=cold_capture)]
        if not hits and cold_capture.get('冷读证据') != it.get('冷读证据'):
            hits.append(hit('F26', '本次冷读原件与封存项不同，须重新封存'))
    if hits:
        print_hits(hits)
        print('（不能发。规则或材料变了的，按说明“需重审”处理，完成双审后重新封存。）')
        return 1
    extra_fields=dict(封存序号=it['序号'],经济学核验=it['经济学核验'],学生上条=a.student_prev or '',
                      倒退原话=a.back_words or '',重发原因=a.resend_reason or '', **cold_capture)
    if back_binding is not None:
        extra_fields['倒退依据'] = back_binding
    if section:
        extra_fields['课段'] = section
    extra_fields['封存清单SHA256'] = sha_bytes(hb)
    extra_fields['补审'] = [{k:v for k,v in row.items() if k != '审查包'} for row in it.get('补审',[])]
    if projection:
        extra_fields['准入取文']=projection
        if projection.get('接手题绑定'):
            extra_fields['接手题绑定'] = projection['接手题绑定']
    if bound_drafts:
        extra_fields['核答依据运行账摘要']=evidence.digest(rt)
    if it['类型']=='核答材料':
        entries=[]
        parts = split_feedback_answer(body)
        extra_fields['规范答卷绑定'] = bind_joint_feedback_answer(parts, reg, rt, sess, bound_drafts)
        for ident,fd in sorted(bound_drafts.items()):
            scope=assessment_scope(reg,rt,ident,fd,parts[0])
            gold=economics_evidence(raw,body,it['类型'],it['阶段'],it['来源'],sess['side'],actual_revs,scope)
            entries.append(dict(学生原答='冻结稿 '+ident[0],作答绑定=binding_fields(ident),经济学核验=gold))
        extra_fields['分稿核答']=entries
        candidate=dict(extra_fields,类型=it['类型'],阶段=it['阶段'],草稿=it['草稿'],草稿SHA256=it['草稿SHA256'],审查=actual_revs,
                       正文SHA256=sha_text(body),M=len(sess['releases'])+1)
        _,_,checked,issues=submission_events(dict(sess,releases=sess['releases']+[candidate]),rt,reg)
        need(not issues and bound_drafts.keys()<=checked.keys(),'；'.join(issues) or '封存核答材料未逐稿核清')
    continuation = {key: value for key in ('summary_event', 'student_reply_event')
                    if (value := getattr(a, key, None)) is not None}
    mm, _ = do_release(sess, it['类型'], it['阶段'], body, it['草稿'], it['草稿SHA256'], h.get('来源', ''), it['审查'], R,
                       extra_fields, **continuation)
    print_delivery(body, day, mm)
    return 0


def print_hits(hits):
    print('未过闸，不能发：')
    for x in hits:
        print('  [%s] %s%s' % (x['code'], x['msg'], ('　｜' + x['at']) if x.get('at') else ''))


def rhythm_check(sess, typ, student_prev):
    """2.3：两条“讲”类消息之间须有学生消息。"""
    if typ not in LECTURE_TYPES:
        return []
    last = sess['releases'][-1] if sess['releases'] else None
    if last and last['类型'] in LECTURE_TYPES and not (student_prev or '').strip():
        return [hit('F24', '上一条也是讲解类：发完等学生回复，再写“学生上条”放行下一条')]
    return []


def resolve_student_answer(ref, rt, stage):
    m = re.fullmatch(r'(冻结稿|文件|照片)\s+(.+?)(?:\s+sha256=([0-9a-f]{64}))?', ref or '')
    if not m:
        return '', [hit('F25', '须核实当前阶段的冻结稿键，或原文件路径和完整SHA256')]
    kind, key, sha = m.groups()
    for frozen_key, fd in (rt.get('frozenDrafts') or {}).items():
        binding = fd.get('taskBinding') or {}
        if stage not in (binding.get('checkStageId'), binding.get('writeStageId')) or not fd.get('frozen'):
            continue
        if kind == '冻结稿' and frozen_key == key:
            if not fd.get('actualDraft') and fd.get('attachmentRefs'):
                return '', [hit('F25', '照片冻结稿须逐附件核实原件及哈希')]
            return fd.get('actualDraft', ''), []
        original = fd.get('historicalSubmissionEvidence') or {}
        refs = fd.get('attachmentRefs', []) if kind == '照片' else [
            {'sourceRef': original.get('originalFile'), 'sha256': original.get('originalFileSHA256')}]
        if kind not in ('文件','照片') or not sha:
            continue
        for source in refs:
            if key != source.get('sourceRef') or sha != source.get('sha256'):
                continue
            path = (ROOT / key).resolve()
            if path.is_relative_to(ROOT) and path.is_file() and sha_file(path) == sha:
                if kind=='文件' and (path.suffix.lower() in ('.png','.jpg','.jpeg','.webp')
                                  or any(a.get('sourceRef')==key for a in fd.get('attachmentRefs',[]))):
                    return '', [hit('F25','作答照片须按照片原件核查，不能当作文字文件')]
                try:
                    return ('' if kind == '照片' else path.read_bytes().decode('utf-8-sig')), []
                except UnicodeDecodeError:
                    return '',[hit('F25','原作答文件不能按已登记的文字编码读回')]
    return '', [hit('F25', '原稿与本次阶段、冻结绑定、登记文件或SHA256不符')]


RECEIPT_PATTERN = re.compile(r'^(文字|照片)\s+(?:(\S+)\s+)?sha256=([0-9a-f]{64})\s+阶段=(\S+)(?:\s+尝试=(\S+))?$')


def submission_index(rt, include_history=True, drafts=None):
    """同一冻结键可有历史尝试。身份和字节证据均来自可信运行账。"""
    index = {}
    frozen = [(k,fd) for k,fd in (rt.get('frozenDrafts') or {}).items()]
    for key, history in ((rt.get('frozenDraftHistory') or {}) if include_history else {}).items():
        for fd in (history if isinstance(history,list) else [history]):
            if isinstance(fd,dict) and fd.get('frozen') is True:
                frozen.append((key,fd))
    for key,fd in frozen:
        b = fd.get('taskBinding') or {}
        if fd.get('frozen') is not True or not all(b.get(k) for k in ('activityId','attemptId','writeStageId','checkStageId')):
            continue
        fingerprint=evidence.digest(dict(text=fd.get('actualDraft'),attachments=fd.get('attachmentRefs') or [],
                                         original=fd.get('historicalSubmissionEvidence',{}).get('originalFileSHA256')))
        version=fd.get('draftVersionId') or fingerprint
        identity=(key,b['activityId'],b['attemptId'],b['writeStageId'],b['checkStageId'],version,fingerprint)
        sources = set()
        if isinstance(fd.get('actualDraft'),str) and fd['actualDraft']:
            sources.add(('文字','',sha_text(fd['actualDraft'])))
        original = fd.get('historicalSubmissionEvidence') or {}
        file,sh = original.get('originalFile'),original.get('originalFileSHA256')
        if file and sh:
            kind = '照片' if Path(file).suffix.lower() in ('.png','.jpg','.jpeg','.webp') else '文字'
            sources.add((kind,file,sh))
        sources.update(('照片',a['sourceRef'],a['sha256']) for a in (fd.get('attachmentRefs') or []) if a.get('sourceRef') and a.get('sha256'))
        index[identity] = sources
        if drafts is not None:
            drafts[identity] = fd
    return index


def bind_submission(record,index,receipt):
    """返回唯一身份；单独哈希永远不能充当活动或尝试标识。"""
    explicit = record.get('作答绑定') or {}
    ref = record.get('收稿' if receipt else '学生原答','')
    if not ref:
        return None
    marker = RECEIPT_PATTERN.fullmatch(ref) if receipt else re.fullmatch(r'(冻结稿|文件|照片)\s+(.+?)(?:\s+sha256=([0-9a-f]{64}))?',ref)
    if not marker:
        return None
    candidates = []
    for ident,sources in index.items():
        key,activity,attempt,write_stage,check_stage = ident[:5]
        expected=binding_fields(ident)
        if explicit and (not isinstance(explicit,dict) or not set(('冻结键','活动','尝试','作答阶段','核答阶段'))<=set(explicit)
                         or any(expected.get(k)!=v for k,v in explicit.items())):
            continue
        if receipt:
            kind,path,sha,stage,wanted_attempt = marker.groups()
            if stage != write_stage or (record.get('阶段') and record['阶段'] != stage) or (wanted_attempt and wanted_attempt != attempt):
                continue
            if not any(k==kind and sh==sha and (path==f if path or kind=='照片' else True) for k,f,sh in sources):
                continue
        else:
            kind,value,sha = marker.groups()
            if record.get('阶段') != check_stage:
                continue
            if kind=='冻结稿' and (key != value or sha):
                continue
            if kind!='冻结稿' and not any(f==value and sh==sha and k==('照片' if kind=='照片' else '文字') for k,f,sh in sources):
                continue
        candidates.append(ident)
    return candidates[0] if len(candidates)==1 else None


def binding_fields(ident):
    return dict(zip(('冻结键','活动','尝试','作答阶段','核答阶段','冻结版本','冻结指纹'),ident))


def frozen_photo_manifest(draft):
    """按学生提交时的顺序核回原图，不从教师反馈或文件名猜图片。"""
    rows=list(draft.get('attachmentRefs') or [])
    original=draft.get('historicalSubmissionEvidence') or {}
    file=original.get('originalFile') or ''
    if Path(file).suffix.lower() in ('.jpg','.jpeg','.png','.webp') and not any(r.get('sourceRef')==file for r in rows):
        rows.append(dict(sourceRef=file,sha256=original.get('originalFileSHA256')))
    result=[]
    for row in rows:
        path=ROOT/row['sourceRef']
        need(path.resolve().is_relative_to(ROOT) and not path.is_symlink() and path.is_file()
             and sha_file(path)==row.get('sha256'),'冻结稿所绑照片原件缺失或字节不符')
        result.append(dict(sourceRef=row['sourceRef'],sha256=row['sha256']))
    return result


def registered_photo_observation(binding):
    # 历史口答和受助情况不能只凭照片重建。只取已经逐稿核准的原冻结记录。
    draft = runtime().get('frozenDrafts', {}).get(binding['冻结键'])
    if not draft or draft.get('draftVersionId') != binding['冻结版本']:
        return None
    task = draft.get('taskBinding', {}).get('learningTaskId')
    expected = d1_feedback.FROZEN_SHA.get(task)
    if not expected or evidence.digest(draft) != expected:
        return None
    original = draft['historicalSubmissionEvidence']
    return dict(冻结记录SHA256=expected, **{key:original[key] for key in
               ('sourceLog','submittedAt','actualAssessment','helpStatus')})


def feedback_photo_context(header,body):
    if header.get('类型')!='核答反馈' and not (header.get('类型')=='核答材料' and header.get('学生原答')):
        return None
    rt=runtime()
    drafts={}
    index=submission_index(rt,include_history=False,drafts=drafts)
    ident=bind_submission(header,index,False)
    need(ident,'核答审查包须唯一绑定实际冻结稿、尝试与核答阶段')
    fd=drafts[ident]
    problems=class_gate().check_final_frozen_submission(fd)
    need(not problems,'核答审查包缺可信最终稿：'+'；'.join(problems))
    photos=frozen_photo_manifest(fd)
    if not photos:
        return None
    return photo_review_request(binding_fields(ident),photos,fd,body)


def photo_review_request(binding,photos,draft,body):
    quotes=[m[1] for m in re.finditer(r'〈([^〈〉\n]+)〉',body) if m[1] not in (draft.get('actualDraft') or '')]
    return dict(作答绑定=binding,原件=photos,须对图核实的引文=quotes)


def photo_inspection_matches(inspection,request,run,principal):
    if not isinstance(inspection,dict) or not run or not principal:
        return False
    if (inspection.get('runId')!=run or inspection.get('reviewerPrincipal')!=principal
            or inspection.get('requestSHA256')!=evidence.digest(request)
            or inspection.get('viewedAttachments')!=request['原件']):
        return False
    quotes=inspection.get('verifiedQuotes')
    sources={a['sha256'] for a in request['原件']}
    return (isinstance(quotes,list) and all(isinstance(q,dict) and q.get('imageSHA256') in sources
            and isinstance(q.get('location'),str) and q['location'].strip() for q in quotes)
            and [q.get('text') for q in quotes]==request['须对图核实的引文'])


def historical_question_bindings(task,questions,draft):
    if not questions:
        return []
    # 只在调用者已核回原冻结记录指纹后使用。T08登记的o1合并两个数值，
    # 其余三稿均为一个batch注册输出，原补核模块另定各自的小问身份。
    tid=task['taskId']
    answer=draft.get('actualDraft') or ''
    if tid=='R5-TOOL:T08.base:powers':
        outputs={'negative-power':tid+':o1','fractional-power':tid+':o1','zero-negative-power':tid+':o2'}
        spans=[(m.start(),m.end()) for m in re.finditer(r'[^\r\n]+',answer)]
        need(set(outputs)==set(questions) and len(spans)==len(questions),'T08原题及冻结稿的小问结构不符')
    else:
        need(len(task['outputKeys'])==1,'历史补核小问缺唯一注册输出映射')
        outputs=dict.fromkeys(questions,task['outputKeys'][0])
        spans=[]
        if answer:
            # A2按原交稿的1./2./3.分问；第二问包含相连的多行数量还原。
            labels=list(re.finditer(r'^(\d+)[.．、]',answer,re.MULTILINE))
            need([int(m[1]) for m in labels]==list(range(1,len(questions)+1)),'历史原稿的分问题号不符')
            spans=[(m.end(),labels[i+1].start() if i+1<len(labels) else len(answer)) for i,m in enumerate(labels)]
    need(set(outputs.values())==set(task['outputKeys']),'原核答小问与注册输出不符')
    return [dict(小问=q,输出=outputs[q],原答区间=list(spans[i]) if spans else None) for i,q in enumerate(questions)]


def assessment_scope(reg,rt,ident,draft,body):
    problems=class_gate().check_final_frozen_submission(draft)
    need(not problems,'完整核答须来自可信最终稿：'+'；'.join(problems))
    photos=frozen_photo_manifest(draft)
    binding=draft['taskBinding']
    task_id=binding.get('learningTaskId')
    try:
        task=class_gate().resolve_learning_task_event(reg,rt,task_id,freeze_milestone_id=ident[0])
    except ValueError as exc:
        raise GateError('冻结稿对应的核答任务不明确：'+str(exc)) from exc
    need((task['costOwner'],task['writeStageId'],task['checkStageId'])==(ident[1],ident[3],ident[4]),
         '注册任务与冻结稿的活动或阶段不符')
    outputs=task.get('outputKeys') or []
    need(outputs and len(outputs)==len(set(outputs)),'注册任务缺少唯一的逐输出清单')
    digest=evidence.digest(draft)
    questions=d1_feedback.QUESTIONS.get(task_id,[]) if digest==d1_feedback.FROZEN_SHA.get(task_id) else []
    scope=dict(作答绑定=binding_fields(ident),冻结记录SHA256=digest,正文SHA256=sha_text(body),
               任务=task_id,注册输出=outputs,补核小问=questions,小问绑定=historical_question_bindings(task,questions,draft))
    if photos:
        scope['照片原件']=photos
    return scope


def verify_assessment(record,body,scope,draft):
    gold=record.get('经济学核验') or {}
    need(isinstance(gold,dict) and gold.get('goldId') and gold.get('sourceEvidenceId')
         and gold.get('verifierRunId') and gold.get('verifierPrincipal')
         and gold.get('independentOfDraftAndReviews') is True and gold.get('allClaimsAndConditionsVerified') is True
         and gold.get('payloadSHA256') and gold['payloadSHA256']==gold.get('boundPayloadSHA256'),'未核回本次独立核验凭据')
    claims=gold.get('claims') or []
    need(gold.get('assessmentSHA256')==evidence.digest(scope) and isinstance(claims,list)
         and gold.get('claimSetSHA256')==evidence.digest(claims),'缺本冻结版本、放行正文及应核输出绑定的逐项核验')
    checked=[c for c in claims if isinstance(c,dict) and 'outputKey' in c]
    anchors=[]
    for claim in checked:
        quote=claim.get('quote')
        need(isinstance(claim.get('outputKey'),str) and isinstance(quote,str) and quote.strip() and quote in body and claim.get('correct') is True
             and claim.get('studentVerdict') in ('correct','incorrect','partial','unanswered')
             and claim.get('result') and claim.get('method') and claim.get('sourceRef'),'逐输出核验缺少正文锚、可信来源或实际判定')
        anchors.append(quote)
    need(len(anchors)==len(set(anchors)) and {c.get('outputKey') for c in checked}==set(scope['注册输出']),
         '注册输出未核齐或重复使用同一正文判定')
    questions=scope['补核小问']
    if questions:
        need([c.get('questionId') for c in checked]==questions,'本份旧稿的原题小问漏核、重复或顺序不符')
        need([c['outputKey'] for c in checked]==[b['输出'] for b in scope['小问绑定']],'原题小问的核答挂错了注册输出')
    answer=draft.get('actualDraft') or ''
    original=draft.get('historicalSubmissionEvidence') or {}
    if not scope.get('照片原件') and (not answer or record.get('学生原答','').startswith('文件 ')):
        filename=original.get('originalFile')
        if filename:
            path=(ROOT/filename).resolve()
            need(path.is_relative_to(ROOT) and path.is_file() and sha_file(path)==original.get('originalFileSHA256'),
                 '原作答文件缺失或字节变化')
            answer=path.read_bytes().decode('utf-8-sig')
    if not scope.get('照片原件'):
        need(all(m[1] in answer for m in re.finditer(r'〈([^〈〉\n]+)〉',body)),'核答反馈内的学生引文不在本份冻结原答中')
    if record['类型']=='纯判定':
        need(not draft.get('attachmentRefs') and Path(original.get('originalFile') or '').suffix.lower()
             not in ('.png','.jpg','.jpeg','.webp'),'含作答照片的冻结稿不能纯判定')
        lines=[line.strip() for line in body.splitlines() if line.strip()]
        need(lines and lines[0]=='【核答】' and lines[1:]==anchors,'纯判定的每条编号原话须与逐输出核验逐行一致')
        need(len(anchors)<=len(CIRCLED) and all(line.startswith(CIRCLED[i]+'〈') for i,line in enumerate(anchors)),
             '纯判定的编号重复、缺失或颠倒')
        quoted=[re.fullmatch(r'['+CIRCLED+r']〈(.+?)〉：(对|错|漏).*',line) for line in anchors]
        need(all(quoted),'逐输出纯判定格式不符')
        verdicts={'对':'correct','错':'incorrect','漏':'unanswered'}
        need(all(verdicts[m[2]]==c['studentVerdict'] for m,c in zip(quoted,checked)),'纯判定的对错漏与逐输出核验不同')
        quotes=[m[1] for m in quoted]
        need(all(answer.count(q)>=quotes.count(q) for q in set(quotes)),'原答引文缺失或重复核同一原话')
        for quote,binding in zip(quotes,scope['小问绑定']):
            start,end=binding['原答区间']
            part=answer[start:end]
            if binding['小问'] in ('negative-power','fractional-power'):
                need(quote==part,'该幂运算小问的完整原答数值与所引不符')
            else:
                need(quote in part,'原答引文不在该小问对应的冻结稿位置')


def answer_release_problems(sess,reg,rt,drafts):
    _,_,checked,issues=submission_events(sess,rt,reg)
    hits=[hit('F27',issue) for issue in issues]
    for ident,fd in drafts.items():
        if ident in checked:
            continue
        tid=fd['taskBinding'].get('learningTaskId')
        if tid==d1_feedback.A1 and d1_feedback.FROZEN_SHA[tid]==evidence.digest(fd):
            task=class_gate().resolve_learning_task_event(reg,rt,tid,freeze_milestone_id=ident[0])
            if class_gate().check_d1_recorded_feedback_completion(reg,rt,task)==[]:
                continue
        hits.append(hit('F27','本材料须先核清该冻结版本的全部输出：'+ident[0]+' '+ident[5]))
    return hits


def prior_saved_sessions(day):
    for number in range(1,day):
        saved=head_json(rel(session_path(number)))
        if saved is not None:
            yield checked_session_day(saved, number)


def delivered_session_receipts(sess):
    # 核验待放行核答时，会话末尾可能另带尚未投递的候选。
    delivered = len(sess.get('投递回执', [])) + len(sess.get('接管回执', []))
    return existing_delivery_receipts(dict(sess, releases=sess['releases'][:delivered]))


def submission_timeline(sess):
    """跨日收稿与核答共用时间线，每日独立核验连续前进的放行编号。"""
    for day in [*prior_saved_sessions(sess['day']),sess]:
        previous=0
        for i,record in enumerate(day['releases'],1):
            number=record.get('M')
            valid=type(number) is int and number>previous and record.get('day',day['day'])==day['day']
            previous=number if type(number) is int else i
            yield (day['day'],previous),record,valid,day


def received_student_binding(proof,head,record,questions):
    binding=proof.get('binding') or {}
    question=binding.get('question') or {}
    event_id=binding.get('studentMessageId')
    need(event_id and proof.get('intent')=='final' and proof.get('intentReviewSHA256') and
         binding.get('stage')==head[4]==record.get('阶段') and binding.get('day')==record.get('day') and
         (not head[5] or head[5]==binding.get('attemptId')) and binding.get('activityId') and binding.get('attemptId'),
         '收稿原事件的学生身份、阶段或尝试失配')
    stages, payload, message_id = questions.get(question.get('key'), ((), None, None))
    need(question.get('messageId') and head[4] in stages and question.get('payloadSHA256') == payload
         and (message_id is None or question['messageId'] == message_id),
         '收稿未引用此前该阶段的实际发题')
    sources=proof.get('attachmentRefs') or []
    if head[1]=='照片':
        need(any((row.get('sourceRef'),row.get('sha256'))==(head[2],head[3]) for row in sources),
             '所收照片不是学生原事件的已核原件')
    else:
        need(proof.get('textSHA256')==head[3],'所收文字与原学生消息指纹不相符')
    return binding, sources


def received_frozen_identity(proof,head,record,drafts,questions):
    binding, sources = received_student_binding(proof, head, record, questions)
    event_id = binding['studentMessageId']
    found=[(ident,fd) for ident,fd in drafts.items() if (fd.get('studentMessage') or {}).get('messageId')==event_id]
    if not found:
        return None
    # 同次多分段提交按原系统各自的作答尝试、阶段和实际原件匹配，绝不只按文字哈希认稿。
    matched=[]
    for ident,fd in found:
        if ident[1:4]!=(binding['activityId'],binding['attemptId'],binding['stage']):
            continue
        msg=student_message_bytes(fd['studentMessage'])
        if ((fd.get('submissionBinding') or {}).get('sourceMessageId')!=event_id
                or evidence.digest(msg)!=proof.get('messageSHA256')
                or evidence.digest(fd.get('intentReview'))!=proof.get('intentReviewSHA256')):
            continue
        if (msg['attachmentRefs']!=sources or fd.get('attachmentRefs',[])!=sources
                or sha_text(msg['text'])!=proof.get('textSHA256')):
            continue
        if fd.get('actualDraft') and fd['actualDraft']!=msg['text']:
            continue
        if head[1]=='文字' and sha_text(fd.get('actualDraft') or '')!=head[3]:
            continue
        if not class_gate().check_final_frozen_submission(fd):
            matched.append(ident)
    need(len(matched)==1,'冻结终稿与已收学生事件的原文字节、照片、最终意图或本次尝试不符')
    return matched[0]


def submission_events(sess,rt,reg=None,unfrozen=None,*,question_events=None,check_events=None,opening_restart=False):
    drafts={}
    index = submission_index(rt,drafts=drafts)
    received,checked,issues = {},{},[]
    questions={}
    seen_parts=set()
    receipts = {}
    def delivery_receipt(day, ordinal):
        date = day['day']
        if date not in receipts:
            receipts[date] = delivered_session_receipts(day)
        need(1 <= ordinal <= len(receipts[date]), '缺实际投递回执')
        return receipts[date][ordinal - 1]

    for position,record,valid,day in submission_timeline(sess):
        ordinal=position[1]
        if not valid:
            issues.append('作答时间线放行编号未严格递增')
        try:
            stages = question_release_stages(record, reg)
            if stages and question_events is not None:
                need(record.get('投递SHA256'), '待提交作业缺发题凭据：阶段 ' + '、'.join(stages))
            if stages and record.get('投递SHA256'):
                mid = None
                accepted = None
                in_restart = False
                if record.get('接手题绑定') or question_events is not None:
                    ack = delivery_receipt(day, ordinal)
                    mid = ack['messageId']
                    if question_events is not None:
                        timing = opening_release_timing(record, ack, '题面')
                        accepted = ack.get('acceptedAtUTC', record.get('at'))
                        if opening_restart and day['day'] == rt['day']:
                            in_restart, _ = verify_restart_release_time(rt, day, record, timing, '题面')
                        else:
                            constrain_release_snapshot(day['day'], timing, f'第{ordinal}条题面放行或实收', release_runtime(record))
                key = 'release:%d:%d' % position
                questions[key] = (stages, record['投递SHA256'], mid)
                if question_events is not None:
                    for stage in stages:
                        previous = question_events.get((position[0], stage))
                        question_events[position[0], stage] = dict(
                            earlier=previous, key=key, messageId=mid, payloadSHA256=record['投递SHA256'], position=position,
                            writeStage=stage, acceptedAtUTC=accepted, releasedAt=record.get('at'), sourceStage=record.get('阶段'),
                            inRestart=in_restart, record=record, submissions={}, readingAttempts=set())
        except (GateError, OSError, ValueError, KeyError, TypeError) as exc:
            issues.append('第%d条实际题面核不回：%s' % (ordinal, exc))
        if record.get('收稿'):
            if record.get('类型')!='事务':
                issues.append('第%d条收稿不是事务'%ordinal)
                continue
            head=RECEIPT_PATTERN.fullmatch(record['收稿'])
            if not head:
                issues.append('第%d条收稿原件头格式不符'%ordinal)
                continue
            proof=record.get('收稿凭据')
            if proof is not None:
                try:
                    need(isinstance(proof,dict),'收稿凭据格式不符')
                    if question_events is not None:
                        delivery_receipt(day, ordinal)
                    ident=received_frozen_identity(proof,head,record,drafts,questions)
                    event_id=proof['binding']['studentMessageId']
                    if question_events is not None:
                        bound = proof['binding']
                        question = question_events.get((day['day'], bound['stage']))
                        while question and question['key'] != bound['question']['key']:
                            question = question['earlier']
                        if question:
                            question['submissions'][event_id] = bound['attemptId']
                    part=(event_id,head[1],head[2] or '',head[3])
                    need(part not in seen_parts,'同一学生事件的原件重复收稿')
                    seen_parts.add(part)
                except (GateError,TypeError,ValueError) as exc:
                    issues.append('第%d条收稿核不回：%s'%(ordinal,exc))
                    continue
                if ident is None:
                    if unfrozen is not None:
                        unfrozen[event_id]=proof
                    continue
            else:
                ident=bind_submission(record,index,True)
                if ident is not None and evidence.digest(drafts[ident]) not in d1_feedback.FROZEN_SHA.values():
                    issues.append('第%d条收稿缺冻结前真实学生事件凭据'%ordinal)
                    continue
            if ident is None:
                issues.append('第%d条收稿无法唯一绑定冻结键、活动、尝试及原件'%ordinal)
                continue
            received.setdefault(ident,[]).append((position,head[1],head[2] or '',head[3]))
        if record.get('类型') not in CHECK_TYPES:
            continue
        entries=record.get('分稿核答') if record.get('类型')=='核答材料' and '分稿核答' in record else [record]
        if not isinstance(entries,list) or not entries:
            issues.append('第%d条缺少对应冻结稿的逐输出核答'%ordinal)
            continue
        for entry in entries:
            if not isinstance(entry,dict):
                issues.append('第%d条逐稿核答的记录不完整'%ordinal)
                continue
            entry=dict(entry,阶段=record.get('阶段'),类型=record.get('类型'))
            ident=bind_submission(entry,index,False)
            if ident is not None and ident not in received:
                # 四份历史补核的原收件先于闸门安装。只认冻结指纹及仍可逐件读回的原件。
                fd=drafts[ident]
                tid=fd['taskBinding'].get('learningTaskId')
                originals=[(kind,path,sha) for kind,path,sha in index[ident] if path]
                if (tid in d1_feedback.QUESTIONS and d1_feedback.FROZEN_SHA[tid]==evidence.digest(fd)
                        and originals and all((ROOT/path).is_file() and sha_file(ROOT/path)==sha for _,path,sha in originals)):
                    received[ident]=[((0,0),kind,path,sha) for kind,path,sha in originals]
            if ident is None or ident not in received or not all(r[0]<position for r in received[ident]):
                issues.append('第%d条核答之前缺同一活动、尝试及冻结键的收稿'%ordinal)
                continue
            photographs={item for item in index[ident] if item[0]=='照片'}
            already_received={(kind,path,sha) for n,kind,path,sha in received[ident] if n<position}
            if not photographs<=already_received:
                issues.append('第%d条核答时该冻结版本的作答照片尚未收齐'%ordinal)
                continue
            try:
                if check_events is not None:
                    delivery_receipt(day, ordinal)
                need(record.get('草稿') and record.get('正文SHA256'),'缺少实际放行的核答正文')
                _,raw,_,body=read_draft(record['草稿'])
                need(sha_text(raw)==record.get('草稿SHA256') and sha_text(body)==record['正文SHA256'],
                     '留档草稿或核答正文与本条放行指纹不一致')
                if '规范答卷绑定' in record:
                    parts = split_feedback_answer(body)
                    proof = record['规范答卷绑定']
                    need(parts and isinstance(proof, dict) and proof.get('items') and len(record.get('审查', [])) == 2,
                         '留档合并核答缺同条的两栏、双审或答卷原材料')
                    projections = [p for p in feedback_answer_projections(proof) if p.get('作答绑定') == binding_fields(ident)]
                    projection = projections[0] if len(projections) == 1 else {}
                    need(projection.get('bodySHA256') == sha_text(parts[1]) and
                         projection.get('attachments') == attachment_manifest(parts[1]), '留档规范答卷子正文或附件与原许可不符')
                    body = parts[0]
                if reg is None:
                    reg=registry()
                scope=assessment_scope(reg,rt,ident,drafts[ident],body)
                if scope.get('照片原件'):
                    request=photo_review_request(scope['作答绑定'],scope['照片原件'],drafts[ident],body)
                    need(any(photo_inspection_matches(r.get('作答阅图'),request,r.get('runId'),r.get('principal'))
                             for r in record.get('审查',[]) if isinstance(r,dict)),
                         '照片核答须有同一独审运行逐件看图并核实原答引文的证据')
                verify_assessment(entry,body,scope,drafts[ident])
            except (GateError,OSError,UnicodeError) as exc:
                issues.append('第%d条逐输出核答未核回：%s'%(ordinal,exc))
                continue
            checked[ident]=ordinal
            if check_events is not None:
                check_events[ident] = position
    return index,received,checked,issues


def receipt_question(sess,stage,*,include_record=False):
    for day in [sess,*reversed(list(prior_saved_sessions(sess['day'])))]:
        for r in reversed(day['releases']):
            if stage in question_release_stages(r):
                ack=existing_delivery_receipts(day)[r['M']-1]
                question = dict(key='release:%d:%d'%(day['day'],r['M']),messageId=ack['messageId'],payloadSHA256=r['投递SHA256'])
                return (question,r) if include_record else question
    raise GateError('收稿前须有该作答阶段的题面放行和投递回执')


def student_message_bytes(message):
    return dict(messageId=message.get('messageId'),text=message.get('text') or '',attachmentRefs=message.get('attachmentRefs') or [])


def read_progress_event(side, binding):
    reply = native_ok(side, 'read-student-submission', binding)
    message = reply.get('studentMessage')
    intent = reply.get('intentReview')
    observed = reply.get('observedAtUTC')
    need(reply.get('readOnly') is True and reply.get('binding') == binding and
         isinstance(message,dict) and message.get('messageId') == binding['studentMessageId'] and
         isinstance(message.get('text',''),str) and isinstance(message.get('attachmentRefs',[]),list) and
         isinstance(intent,dict) and intent.get('intent') in ('draft','help','critique') and
         intent.get('purpose') != 'reading-check', '过程记录须核回本次半稿、求助或批评的学生原事件')
    instant = _dt.datetime.fromisoformat(observed) if isinstance(observed,str) else None
    need(instant is not None and instant.utcoffset() == _dt.timedelta(0), '过程记录缺宿主实际入库 UTC')
    problems = class_gate().inspect_student_intent(message,intent) + class_gate().check_attachment_refs(message)
    need(not problems, '过程原件或其意图不符：' + '；'.join(problems))
    for attachment in message.get('attachmentRefs',[]):
        name = attachment['sourceRef']
        path = ROOT / name
        need(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT/'手机课堂记录') and
             rel(path) == name and sha_file(path) == attachment['sha256'], '过程原件路径或实际字节不同')
    return student_message_bytes(message), intent, observed


def progress_rows(sess, saved):
    rows = sess.get('过程记录',[])
    old = saved.get('过程记录',[])
    need(isinstance(rows,list) and rows[:len(old)] == old, '已保存的学生过程记录被改动或删减')
    seen = set()
    for index,row in enumerate(rows):
        binding, request = row['binding'], row['request']
        mid = binding['studentMessageId']
        need(mid not in seen and binding['day'] == sess['day'], '同一学生事件重复登记或归属错日')
        seen.add(mid)
        if index < len(old):
            continue
        message, intent, observed = read_progress_event(row['登记端'], binding)
        need(request['studentMessage'] == message and request['intentReview'] == intent and row['观察UTC'] == observed and
             request['progress']['actualSnapshot'] == (message['text'] or message['attachmentRefs']),
             '本次过程记录与原学生事件的文字、附件、意图或入库时间不符')
        # 逐字锁住经原准入检查的请求；保存不能把其余记录项补写成另一份材料。
        need(row['本端核验'] == sign({k:v for k,v in row.items() if k != '本端核验'}),
             '学生过程记录缺本端原准入检查或检查后已变化')
    return rows


def cmd_progress(a):
    sess = current_session()
    hold_authority(sess['side'])
    need(sess['state'] == 'open', '只可在打开的课堂会话保存当次过程记录')
    remote_session(sess)
    rows = progress_rows(sess, head_session(sess['day']))
    raw_runtime = (ROOT/RUNTIME).read_bytes()
    rt = json.loads(raw_runtime)
    active = rt.get('activeAttempts',{}).get(a.stage,{})
    attempt = active.get('attemptId')
    need(rt.get('day') == sess['day'] and rt.get('currentStageId') == a.stage and
         attempt and active.get('startedEvidence'), '过程记录须属于当前实际作答尝试')
    before = sha_bytes(raw_runtime)
    reg = registry()
    question, release = receipt_question(sess,a.stage,include_record=True)
    source = re.fullmatch(r'材料 ([^｜]+)｜.+',release.get('来源',''))
    need(source, '过程记录须对应已投递题面的登记来源')
    material = material_by_id(reg,source[1])
    need(material and material['stageId'] == a.stage and material['activityId'] == active.get('activityId') and
         material.get('audience') == 'student' and material.get('contentType') == 'netQuestion',
         '过程记录的原题未绑定当前登记材料')
    binding = dict(studentMessageId=a.event,day=sess['day'],stage=a.stage,activityId=material['activityId'],
                   attemptId=attempt,question=question)
    message, intent, observed = read_progress_event(sess['side'],binding)
    details = load_json(Path(a.details)) if a.details else {}
    need(isinstance(details,dict) and details.keys() <= {'outputObservations','assistanceToRecord'} and
         all(isinstance(v,list) and all(isinstance(item,dict) for item in v) for v in details.values()),
         '过程附记仅接受逐输出观察与实际帮助记录')
    request = dict(action='recordProgress',activityId=material['activityId'],stageId=a.stage,
                   materialId=material['materialId'],audience='teacher',studentMessage=message,intentReview=intent,
                   progress=dict(actualSnapshot=message['text'] or message['attachmentRefs'],
                                 draftVersionId=evidence.digest(binding),**details))
    row = dict(binding=binding,request=request,观察UTC=observed,登记端=sess['side'])
    existing = next((item for item in rows if item['binding']['studentMessageId'] == a.event),None)
    if existing:
        need({k:v for k,v in existing.items() if k != '本端核验'} == row, '同一学生事件已按其他原记录保存')
        print('过程记录已核回，保留原件及原时间。')
        return 0
    temp_root = git_dir()
    with tempfile.TemporaryDirectory(prefix='831-process-', dir=temp_root if temp_root.is_relative_to(ROOT) else SESS) as directory:
        path = Path(directory)/'request.json'
        save_json(path,request)
        result = class_gate().inspect_current(request_path=str(path))
    need(result.get('allowed') is True and result.get('readOnly') is True and result.get('studentFactsWritten') == 0,
         '原过程记录准入拒绝：'+'；'.join(result.get('reasons',[])))
    need(sha_file(ROOT/RUNTIME) == before, '过程记录准入期间运行账发生变化')
    row['本端核验'] = sign(row)
    sess['过程记录'] = [*rows,row]
    save_session(sess)
    print('已保留过程记录，意图 '+intent['intent']+'，原事件 '+a.event+'。')
    return 0


def cmd_progress_readback(a):
    sess = load_session(a.day if a.day is not None else runtime()['day'])
    hold_authority(sess['side'])
    rows = progress_rows(sess,head_session(sess['day']))
    row = next((item for item in rows if item['binding']['studentMessageId'] == a.event),None)
    need(row is not None, '未找到该次学生过程记录')
    message, intent, observed = read_progress_event(row['登记端'],row['binding'])
    need(message == row['request']['studentMessage'] and intent == row['request']['intentReview'] and
         observed == row['观察UTC'], '原学生过程事件读回不一致')
    print(f"【教师侧·核回过程·原记录】第{sess['day']}天，阶段 {row['binding']['stage']}。", file=sys.stderr)
    statuses = [{'outputKey': item['outputKey'], 'status': item['status']}
                for item in row['request']['progress'].get('outputObservations',[])]
    print(json.dumps(dict(事件=a.event,意图=intent['intent'],观察UTC=observed,输出状态=statuses,
                          原件SHA256=evidence.digest(message),记录SHA256=evidence.digest(row)),ensure_ascii=False))
    return 0


def guided_reading_source(sess, reg, stage):
    previous = next((r for r in reversed(sess['releases'])
                     if r.get('类型') not in ('事务','读题核对') and not sealed_lesson_backtrack(r)), {})
    if previous.get('接手题绑定'):
        need(stage in question_release_stages(previous, reg), '读题原话须绑定讲解中该接手题的实际阶段')
        material = material_by_id(reg, next(row['材料'] for row in previous['接手题绑定'] if row['阶段'] == stage))
    else:
        plan = list(prepared_plan(sess['day']).values())
        target = next((i for i, item in enumerate(plan) if item['stage'] == stage and item['kind'] == '接手题'), None)
        need(target is not None, '乙型独立题交卷前不能核读题三行')
        material = material_by_id(reg, plan[target]['material_id'])
        if previous.get('类型') == '接手题':
            need(previous.get('阶段') == stage,
                 '读题原话须来自本次甲型接手作答')
        else:
            need(target > 0 and previous.get('类型') == '讲解' and plan[target-1]['kind'] == '讲解' and
                 previous.get('阶段') == plan[target-1]['stage'] and previous.get('来源') == plan[target-1]['source'],
                 '读题原话须绑定本题紧前的讲解或接手题')
    return previous, material


def read_guided_reading(sess, reg, rt, stage, event_id):
    previous, material = guided_reading_source(sess, reg, stage)
    attempt = (rt.get('activeAttempts') or {}).get(stage, {})
    need(attempt.get('writeClosed') is not True and (previous.get('类型') != '接手题' or attempt.get('attemptId')),
         '本次甲型接手须对应仍可作答的尝试')
    number = previous['M']
    ack = existing_delivery_receipts(sess)[number-1]
    loc = dict(studentMessageId=event_id, day=sess['day'], stage=stage, activityId=material['activityId'],
               attemptId=attempt.get('attemptId'), question=dict(key='release:%d:%d'%(sess['day'], number),
               messageId=ack['messageId'], payloadSHA256=previous['投递SHA256']))
    reply = native_ok(sess['side'], 'read-student-submission', loc)
    msg, review = reply.get('studentMessage'), reply.get('intentReview')
    need(reply.get('readOnly') is True and reply.get('binding') == loc and isinstance(msg, dict) and
         msg.get('messageId') == event_id and isinstance(review, dict) and review.get('purpose') == 'reading-check'
         and review.get('intent') == 'draft', '宿主未核回同一讲解或接手、尝试及学生读题事件')
    issues = class_gate().inspect_student_intent(msg, review) + class_gate().check_attachment_refs(msg)
    need(not issues, '读题原件或其意图不符：'+'；'.join(issues))
    text = msg.get('text')
    need(isinstance(text, str) and len([l for l in text.splitlines() if l.strip()]) == 3,
         '缺该次学生实际写下的读题三行')
    return text, dict(binding=loc, messageSHA256=evidence.digest(student_message_bytes(msg)),
                      intentReviewSHA256=evidence.digest(review), textSHA256=sha_text(text))


def check_receipt_header(v,sess,rt,event_id=None,capture=None):
    match = RECEIPT_PATTERN.fullmatch(v)
    if not match:
        return [hit('F19','收稿须写明文字或照片、原件完整哈希与作答阶段；同阶段多尝试须写尝试号')]
    kind,file,sha,stage,attempt = match.groups()
    try:
        active=(rt.get('activeAttempts') or {}).get(stage) or {}
        aid,attempt_id=active.get('activityId'),active.get('attemptId')
        need(event_id and aid and attempt_id and active.get('startedEvidence') and (not attempt or attempt==attempt_id),
             '收稿须有学生事件号及本作答阶段已经开始的真实尝试')
        loc=dict(studentMessageId=event_id,day=sess['day'],stage=stage,activityId=aid,attemptId=attempt_id,
                 question=receipt_question(sess,stage))
        replay=native_ok(sess['side'],'read-student-submission',loc)
        need(replay.get('readOnly') is True and replay.get('binding')==loc,'宿主未读回与实际发题、活动和尝试相连的学生事件')
        message=replay.get('studentMessage')
        review=replay.get('intentReview')
        need(isinstance(message,dict) and message.get('messageId')==event_id and isinstance(review,dict),
             '缺收到的学生原事件或其意图判读')
        problems=class_gate().inspect_student_intent(message,review)+class_gate().check_attachment_refs(message)
        need(not problems and review.get('intent')=='final','只有经核实的最终提交才可收稿：'+'；'.join(problems))
        msg=student_message_bytes(message)
        need(isinstance(msg['text'],str),'学生原文字节无法核回')
        known_drafts={}
        submission_index(rt,drafts=known_drafts)
        need(all((fd.get('submissionBinding') or {}).get('sourceMessageId')!=event_id
                 for fd in known_drafts.values()),'本学生事件已经冻结，不得倒填收稿')
        if kind=='照片' or file:
            path=ROOT/(file or '')
            need(file and path.resolve().is_relative_to(ROOT/'手机课堂记录') and path.is_file()
                 and not path.is_symlink() and sha_file(path)==sha,'收稿须绑定课堂目录中的真实原件及完整指纹')
        if kind=='照片':
            need(any((a.get('sourceRef'),a.get('sha256'))==(file,sha) for a in msg['attachmentRefs']),
                 '该照片不在这次学生事件的原件中')
        else:
            need(msg['text'] and sha_text(msg['text'])==sha,'收稿文字与实际学生事件的原文字节不同')
        proof=dict(binding=loc,messageSHA256=evidence.digest(msg),intent='final',intentReviewSHA256=evidence.digest(review),
                   textSHA256=sha_text(msg['text']),attachmentRefs=msg['attachmentRefs'])
        for day in [*prior_saved_sessions(sess['day']),sess]:
            for r in day['releases']:
                earlier=r.get('收稿凭据') or {}
                if earlier.get('binding',{}).get('studentMessageId')==event_id:
                    need(earlier==proof,'同一学生事件的原件、意图或归属已变化')
                    old=RECEIPT_PATTERN.fullmatch(r.get('收稿',''))
                    need(old and (old[1],old[2] or '',old[3])!=(kind,file or '',sha),'该学生事件的此份原件已收稿')
        if capture is not None:
            capture.update(proof)
    except (GateError,evidence.EvidenceError,ValueError,OSError) as exc:
        return [hit('F19',str(exc))]
    return []

def score_rate_before_answer(sess, stage, reg):
    m = next((x for x in reg['materials'] if x.get('stageId') == stage and x.get('contentType') == 'answer'), None)
    fs, _ = material_fields(m) if m else ([], [])
    if not any('阅卷提示' in f['text'] for f in fs):
        return []
    rel_ = [r for r in sess['releases'] if r.get('阶段') == stage]
    if any(r['类型'] == '纯判定' for r in rel_) and not any(r['类型'] == '得分率' for r in rel_):
        return [hit('F27', '纯判定之后、规范答卷之前须有一条得分率消息')]
    return []


def restart_review_allowed(stage, rt, sess, reg):
    gm = class_gate()
    fn = getattr(gm, 'restart_review_stage', None)
    try:
        ok = bool(fn(rt, stage)) if fn else False
    except Exception:
        ok = False
    if not ok:
        return False
    act = next((s['activityId'] for s in day_stages(reg, sess['day']) if s['stageId'] == stage), None)
    teach = [s['stageId'] for s in day_stages(reg, sess['day']) if s['activityId'] == act and s.get('kind') == 'teach-demonstrate']
    return any(r.get('阶段') in teach for r in sess['releases'])


HANDOFF_JOIN = ' ＋接手 '
A1_RESTART_SOURCE = '材料 R5-FIRST:A1#TEACH::teacher-first-goal｜字段 1｜块 5-6'
A1_FIRST_HANDOFF = A1_RESTART_SOURCE + HANDOFF_JOIN + '材料 R5-FIRST:A1#WRITE::clean-first-task｜全部主字段'


def a1_restart_teaching(reg, rt):
    if not restart_active(rt):
        return False
    task = next((item for item in reg['learningTasks'] if item['taskId'] == 'R5-FIRST:A1'), None)
    return bool(task and not class_gate().check_d1_recorded_feedback_completion(reg, rt, task))




def handoff_binding(material, question):
    return dict(阶段=material['stageId'], 材料=material['materialId'], 题面SHA256=sha_text(question))


def handoff_pair(teacher, question, stage, reg):
    guided = ('guided' in stage['kind'] or 'GUIDED-WRITE' in stage['stageId']
              or question.get('role') in ('clean-first-task','clean-guided-task','recovery-local-task',
                                           'ability-recovery-write','conditional-recovery-rewrite'))
    if (not guided or teacher['contentType'] != 'teaching' or question['contentType'] != 'netQuestion'
            or question['audience'] != 'student' or teacher['activityId'] != question['activityId']
            or question.get('protection') or bool(teacher.get('conditionalRecoveryOnly')) != bool(question.get('conditionalRecoveryOnly'))):
        return False
    priors = {p if isinstance(p,str) else p.get('stageId',p.get('id')) for p in stage.get('prerequisites',[])}
    if teacher['stageId'] != question['stageId'] and teacher['stageId'] not in priors:
        return False
    if not question.get('conditionalRecoveryOnly'):
        return True
    bridge, write = teacher['materialId'], question['materialId']
    if not teacher.get('role','').endswith('bridge'):
        return False
    reviewed = stage.get('reviewedRecoveryMaterialIds',[])
    if bridge in reviewed and write in reviewed:
        return reviewed.index(bridge) < reviewed.index(write)
    for spec in reg.get('R10GroupedRecoverySpecs',[]):
        if {bridge,write}.issubset(spec['materialIds']):
            return True
    for family in ('R8ConditionalAbilityRecoverySpecs','R11DepthRecoverySpecs','postAssessmentRecoverySpecs'):
        for spec in reg.get(family,[]):
            acts = spec['actions']
            if any(left['actionId'] == 'bridge' and right['actionId'] in ('write','rewrite')
                   and (left['materialId'],right['materialId']) == (bridge,write) for left,right in zip(acts,acts[1:])):
                return True
    return False


def recovery_source_request(mat, reg, rt):
    """仅从已实际打开的原预约取片段，交回原 R5 核断点、先后、预算与激活。"""
    candidates = []
    for cid, record in rt.get('continuations',{}).items():
        if record.get('status') != 'open':
            continue
        actions = {a['actionId'] for a in record['proposal']['unfinishedActions'] if a['materialId'] == mat['materialId']}
        for fragment in record['fragments']:
            if fragment['day'] != rt['day']:
                continue
            for chunk in fragment['chunks']:
                if chunk['actionId'] in actions and not class_gate().recovery.chunk_done(record,chunk):
                    candidates.append(dict(continuationId=cid,chunkId=chunk['chunkId']))
    need(len(candidates)==1, '条件材料缺当天唯一仍待执行的已登记预约动作片段：'+mat['materialId'])
    return candidates[0]


def handoff_body(teaching, question):
    return teaching if question in teaching else teaching + '\n\n' + question


def project_source(source, reg, day=None, source_hashes=None):
    """返回原始文本、来源指纹和登记字段的连续块编号。块范围均含两端。"""
    if HANDOFF_JOIN in source:
        components = source.split(HANDOFF_JOIN)
        need(len(components) == 2, '接手正文须绑定一个讲解范围及一份完整原题')
        lecture, question = [project_source(part, reg, day, source_hashes) for part in components]
        text, field_hash, units, teacher = lecture
        prompt, prompt_hash, q_units, q = question
        need(teacher and q and components[1] == '材料 '+q['materialId']+'｜全部主字段',
             '接手须完整保留原题、选项及附件顺序')
        stage = next((s for a in reg['activities'] if a['activityId'] == q['activityId']
                      for s in a['stages'] if s['stageId'] == q['stageId']), None)
        need(stage and handoff_pair(teacher, q, stage, reg), '接手原题与讲解未登记为同一目标的甲型组合')
        return (handoff_body(text, prompt), evidence.digest([components,field_hash,prompt_hash]),
                units + q_units, teacher)
    if source.startswith('文件 '):
        path = source[3:].strip()
        need(re.fullmatch(r'资料/教学备课/R5每日开场/第[0-9]{2}天\.md', path)
             and (day is None or path == OPENING.format(day)), '文件来源须为对应课程日的已审开场')
        f = ROOT / path
        data = f.read_bytes()
        digest = sha_bytes(data)
        if source_hashes is not None:
            source_hashes[path] = digest
        return data.decode('utf-8'), digest, [('开场', 0, 0)], None
    match = re.fullmatch(r'材料\s+(\S+)｜(?:全部主字段|字段\s*(\d+)(?:-(\d+)|｜块\s*(\d+)-(\d+)))', source)
    need(match, '来源须写明材料、字段范围和连续块，或全部主字段')
    mid, start, end, block_start, block_end = match.groups()
    mat = material_by_id(reg, mid)
    fields, errors = material_fields(mat, source_hashes=source_hashes)
    need(not errors, '材料投影有未处理字段：' + mid)
    if day is not None:
        need(any(a['activityId'] == mat['activityId'] and a['day'] == day for a in reg['activities']),
             '材料不属于该课程日')
    if start is None:
        indexes = [i for i, f in enumerate(fields) if f['channel'] == 'primary']
    else:
        start, end = int(start), int(end or start)
        need(1 <= start <= end <= len(fields), '字段范围超出实际发布材料')
        indexes = list(range(start-1, end))
    need(indexes and len({fields[i]['channel'] for i in indexes}) == 1, '字段为空或跨越发布通道')
    selected, units = [], []
    for idx in indexes:
        field = fields[idx]
        parts = blocks(field['text'])
        if block_start is not None:
            a, b = int(block_start), int(block_end)
            need(1 <= a <= b <= len(parts), '块编号无效')
            selected.append(''.join(parts[a-1:b]))
        else:
            a, b = 1, len(parts)
            selected.append(field['text'])
        units.extend((mid, idx+1, j) for j in range(a, b+1))
    need(units, '发布区间没有有效内容')
    binding = [fields[i]['valueSHA256'] for i in indexes]
    return '\n\n'.join(selected), binding[0] if len(binding)==1 else evidence.digest(binding), units, mat


ADMISSION_FILE = '方案/课堂执行/R5当前升级准入.json'
_approved_source_cache = {}


def check_approved_sources(admission_sha):
    def identity(path):
        st = path.stat()
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    raw = (ROOT / ADMISSION_FILE).read_bytes()
    need(sha_bytes(raw) == admission_sha, '本次全局准入清单已变')
    sources = json.loads(raw).get('approvedSourceHashes')
    need(isinstance(sources, dict) and sources, '缺全局准入来源清单')
    for name, expected in sources.items():
        path = (ROOT / name).resolve()
        need(path.is_relative_to(ROOT) and path.is_file(), '全局准入来源失效：' + name)
        before = identity(path)
        # POSIX 的 ctime 包含内容及元数据变动，原位等长改写再恢复 mtime 也须重算。
        # 不具备这个语义的平台每次读取实际字节。
        if os.name == 'posix' and _approved_source_cache.get(path) == (before, expected):
            continue
        need(sha_file(path) == expected and identity(path) == before, '全局准入来源改变：' + name)
        _approved_source_cache[path] = (before, expected)


def opening_position_problems(rt, sess, stage, replay):
    day = sess.get('day')
    if stage != '开场' or sess.get('state') != 'open' or not sess.get('segments'):
        return ['文件开场须对应当天打开的课堂与开场阶段']
    clock = clock_problems(rt, day, '开场', sess.get('side'))
    if clock:
        return clock
    seg = sess['segments'][-1]
    start = seg.get('开始前放行数')
    releases = sess.get('releases', [])
    if type(start) is not int or not 0 <= start < len(releases) or not seg.get('宿主开课事件'):
        return ['开场前缺本续段的真实接手报告']
    report = releases[start]
    if report.get('类型') != '接手报告' or report.get('宿主开课事件') != seg['宿主开课事件']:
        return ['开场未接在同一次原开课事务的接手报告之后']
    if not (replay and any(r.get('类型') == '开场' for r in releases)):
        allowed = {'接手报告', '事务', '昨日改进', *CHECK_TYPES}
        if len(sess['segments']) != 1 or any(r.get('类型') not in allowed for r in releases):
            return ['文件开场须在当日首次接手后进入教学之前使用，续段按真实停点接续']
    if waiting_submissions(sess, rt):
        return ['开场前尚有待核作答或收稿未核清']
    return []


def verify_release_projection(binding, body, attachments):
    files = binding.get('files') if isinstance(binding, dict) else None
    need(isinstance(files, dict) and {REGISTRY, RUNTIME, ADMISSION_FILE, FIGURES} <= files.keys(),
         '本次准入取文缺登记、运行账、准入或图表版本')
    need(binding.get('bodySHA256') == sha_text(body) and binding.get('attachments') == attachments,
         '本次准入取文与待发文字或有序图位不同')
    need(binding.get('rulesVersion') == rules_version(), '本次准入后规则改变，须重新取文')
    need(all(sha_file(ROOT / name) == digest for name, digest in files.items()),
         '本次准入后请求、运行账、登记、准入或材料版本改变，须重新取文')
    check_approved_sources(files[ADMISSION_FILE])


class ClassroomAdmission:
    """保留R5只读许可接口，在同次实际请求范围内从当前已审来源另取字节。"""

    def __init__(self, gate):
        self.gate = gate

    def __getattr__(self, name):
        return getattr(self.gate, name)

    def inspect_current(self, request_path=None, continuation_path=None):
        if not request_path:
            return self.gate.inspect_current(request_path=request_path, continuation_path=continuation_path)
        request_name = rel(Path(request_path))
        request_bytes = (ROOT / request_name).read_bytes()
        request = json.loads(request_bytes)
        if 'source' not in request:
            return self.gate.inspect_current(request_path=request_path, continuation_path=continuation_path)
        need(HANDOFF_JOIN not in request['source'], '接手的两个来源须各自经过原R5许可')
        need(request.get('action') == 'release' and request.get('audience') == 'student',
             '准入取文须为本次学生材料释放请求')
        files = {name: sha_file(ROOT / name) for name in
                 (RUNTIME, REGISTRY, ADMISSION_FILE, '当前版本.json', '方案/30天任务配置.json', '系统状态.json', FIGURES)}
        files[request_name] = sha_bytes(request_bytes)
        version = rules_version()
        opening = request['source'].startswith('文件 ')
        if opening:
            session_name = rel(session_path(request['day']))
            files[session_name] = sha_file(ROOT / session_name)
        result = self.gate.inspect_current(request_path=None if opening else request_path, continuation_path=continuation_path)
        need(isinstance(result, dict), '缺少本次只读准入许可')
        if result.get('allowed') is not True:
            return result
        def snapshot_json(name):
            raw = (ROOT / name).read_bytes()
            need(sha_bytes(raw) == files[name], '准入取文期间文件版本改变：' + name)
            return json.loads(raw)

        approved = snapshot_json(ADMISSION_FILE)['approvedSourceHashes']
        current = snapshot_json(REGISTRY)
        sources = {}
        text, _, _, mat = project_source(request['source'], current, request['day'], sources)
        if opening:
            need(mat is None and 'materialId' not in request and 'activityId' not in request,
                 '文件开场不得带材料或活动登记号')
            rt, sess = snapshot_json(RUNTIME), snapshot_json(session_name)
            need(sess.get('day') == request['day'], '文件开场日号与打开的会话不符')
            issues = opening_position_problems(rt, sess, request.get('stageId'), request.get('replayReason'))
            need(not issues, '；'.join(issues))
            need(self.gate.recovery.occupied_remaining_now(rt) > 0, '本日真实时钟已无开场余量')
        else:
            need(mat and all(mat[k] == request.get(k) for k in ('activityId', 'stageId', 'materialId')),
                 '准入活动、阶段或材料与取文区间不同')
        need(all(approved.get(k) == v for k, v in {REGISTRY: files[REGISTRY], FIGURES: files[FIGURES], **sources}.items()),
             '本次所取登记、图表或来源字节未经当前准入批准')
        files.update(sources)
        attachments = attachment_manifest(text)
        figures = (question_figures(mat) if mat and mat.get('contentType') in ('netQuestion', 'neutralTimerAdministration')
                   else figure_registry(current, mat, snapshot_json(FIGURES)))
        for item in attachments:
            origin, digest = attachment_original(item)
            need(figures.get(origin) == digest, '本次所取附件与登记图指纹不同')
            files[origin] = digest
            files[item['path']] = item['sha256']
        if 'studentText' in result or 'attachments' in result:
            need(result.get('studentText') == text and result.get('attachments') == attachments,
                 '准入所返的正文或有序附件与该请求的实际取文不同')
        binding = dict(files=files, requestSHA256=evidence.digest(request), bodySHA256=sha_text(text),
                       attachments=attachments, rulesVersion=version)
        verify_release_projection(binding, text, attachments)
        return dict(result, studentText=text, attachments=attachments, projection=binding)


def admitted_equal(source, body, reg, live=False, stage=None, sealed=None, day=None, projection=None, opening_replay=None):
    try:
        text, source_hash, units, mat = project_source(source, reg, day)
        if mat and mat.get('contentType') == 'netQuestion' and mat.get('audience') == 'student':
            full_source = '材料 ' + mat['materialId'] + '｜全部主字段'
            if source != full_source:
                full_text, _, full_units, _ = project_source(full_source, reg, day)
                need(units == full_units and text == full_text, '学生题面须完整保留本材料主字段、选项及顺序')
        need(body == text, '正文与登记投影逐字节不同')
        if sealed:
            need(source_hash == sealed.get('来源SHA256'), '封存后来源改动')
            need(source == sealed.get('来源') and sha_text(body) == sealed.get('正文SHA256') and
                 sealed.get('材料') == (mat['materialId'] if mat else None) and stage == sealed.get('阶段'),
                 '当前来源、材料、阶段或正文与封存项不同')
            if HANDOFF_JOIN in source:
                prompt, _, _, question = project_source(source.split(HANDOFF_JOIN)[1],reg,day)
                need(sealed.get('类型') == '讲解' and sealed.get('接手题绑定') == [handoff_binding(question,prompt)],
                     '封存项缺同一完整接手原题的阶段、材料和正文指纹')
            if live:
                committed = head_bytes(sealed['草稿'])
                need(committed is not None and sha_bytes(committed) == sealed.get('草稿SHA256') and
                     parse_draft(committed.decode('utf-8'))[1] == body, '实际发送正文与已装入的封存稿不同')
        if mat and stage:
            need(stage == mat['stageId'], '登记阶段与本请求不符')
        if live:
            if HANDOFF_JOIN in source:
                proofs, rows = [], []
                for part in source.split(HANDOFF_JOIN):
                    part_text, _, _, material = project_source(part, reg, day)
                    proof = {}
                    issues = admitted_equal(part, part_text, reg, live=True, stage=material['stageId'],
                                            day=day, projection=proof)
                    need(not issues, '；'.join(issue['msg'] for issue in issues))
                    proofs.append(proof)
                    rows.append((material,part_text))
                files = dict(proofs[0]['files'])
                for name, digest in proofs[1]['files'].items():
                    need(name not in files or files[name] == digest, '两份准入的登记或运行账快照不同')
                    files[name] = digest
                need(proofs[0]['rulesVersion'] == proofs[1]['rulesVersion'], '两份准入规则版本不同')
                requests = [proof['requestSHA256'] for proof in proofs]
                merged = dict(files=files, requestSHA256=evidence.digest(requests), requests=requests,
                              bodySHA256=sha_text(body), attachments=attachment_manifest(body),
                              rulesVersion=proofs[0]['rulesVersion'], 接手题绑定=[handoff_binding(*rows[1])])
                verify_release_projection(merged, body, merged['attachments'])
                if projection is not None:
                    projection.update(merged)
                return []
            request = dict(action='release', audience='student', stageId=stage, source=source, day=day)
            if mat:
                request.update(activityId=mat['activityId'], stageId=mat['stageId'], materialId=mat['materialId'])
                if mat.get('conditionalRecoveryOnly'):
                    request.update(recovery_source_request(mat,reg,runtime()))
            else:
                need(type(day) is int and stage == '开场', '开场来源须绑定准确日号和开场阶段')
                if opening_replay:
                    request['replayReason'] = opening_replay
            path = SESS / '请求' / (evidence.digest(request) + '.json')
            save_json(path, request)
            result = class_gate().inspect_current(request_path=str(path))
            need(isinstance(result, dict), '缺少本次准入取文结果')
            need(result.get('allowed') is True and result.get('readOnly') is True and result.get('studentFactsWritten') == 0, '准入拒绝：' + '；'.join(result.get('reasons', [])[:3]))
            attachments = attachment_manifest(body)
            need(result.get('studentText') == body and result.get('attachments') == attachments,
                 '缺本次准入取文，或逐字正文、附件顺序及位置与待发不符')
            binding = result.get('projection')
            need(isinstance(binding, dict) and binding.get('requestSHA256') == evidence.digest(request),
                 '取文未绑定同一次准入请求')
            verify_release_projection(binding, body, attachments)
            if projection is not None:
                projection.update(binding)
        return []
    except (GateError, KeyError, IndexError, TypeError, ValueError, OSError) as exc:
        return [hit('F23', str(exc))]


def approved_answer_for_feedback(reg, rt, sess, ident, *, live=True):
    """按本次实际冻结身份找已登记整份规范答卷；发前逐封存项核原签及当次原 R5 许可。"""
    day = sess['day']
    drafts = {}
    submission_index(rt,include_history=False,drafts=drafts)
    need(ident in drafts and rt.get('day') == day, '核答须绑定本日同一活动、尝试及当前冻结版本')
    issues = class_gate().check_final_frozen_submission(drafts[ident])
    need(not issues, '规范答卷前须核清真实最终提交：'+'；'.join(issues))
    freeze, _, _, _, stage = ident[:5]
    activity = registered_feedback_activity(reg, ident, drafts[ident])
    candidates, required_keys = {}, {}
    for mat in reg['materials']:
        if mat['activityId'] != activity or mat['stageId'] != stage or mat['contentType'] != 'answer':
            continue
        required = set(mat.get('requiresAllFrozenDrafts') or [])
        if mat.get('requiresFrozenDraft'):
            required.add(mat['requiresFrozenDraft'])
        if freeze in required:
            candidates[mat['materialId']] = mat
            required_keys[mat['materialId']] = required
    plan = prepared_plan(day)
    selected = [row for row in plan.values() if row['kind'] == '规范答卷' and row['stage'] == stage
                and row['material_id'] in candidates]
    need(selected, '本次冻结版本没有对应的已登记规范答卷')
    required_versions = {}
    for key in sorted(set.union(*(required_keys[row['material_id']] for row in selected))):
        current = [other for other in drafts if other[0] == key]
        need(len(current) == 1, '联合规范答卷须先收齐每份登记的实际冻结稿：'+key)
        bound = current[0]
        problems = class_gate().check_final_frozen_submission(drafts[bound])
        need(not problems, '联合规范答卷缺真实最终提交：'+'；'.join(problems))
        required_versions[key] = binding_fields(bound)
    if live:
        score_problems = score_rate_before_answer(sess,stage,reg)
        need(not score_problems,'；'.join(x['msg'] for x in score_problems))
    seal_name = rel(PREP / ('第%02d天' % day) / '封存清单.json')
    files, proofs, items, material_units, full_answers = {}, [], [], {}, []
    if live:
        seal_bytes = head_bytes(seal_name)
        need(seal_bytes is not None and sha_file(ROOT/seal_name) == sha_bytes(seal_bytes),
             '当日规范答卷缺已提交且原字节未动的封存清单')
        seal = json.loads(seal_bytes)
        need(seal.get('day') == day, '规范答卷封存日号不同')
        files[seal_name] = sha_bytes(seal_bytes)
    for row in selected:
        source = row['source']
        fragment, _, units, mat = project_source(source,reg,day)
        mid = mat['materialId']
        need(fragment == row['body'] and sha_text(fragment) == row['body_sha256']
             and mid == row['material_id'], '原规范答卷与备课登记字节不同')
        material_units.setdefault(mid,[]).extend(units)
        items.append(dict(阶段=stage,材料=mid,来源=source,正文SHA256=sha_text(fragment)))
        if not live:
            continue
        path = PREP / ('第%02d天' % day) / row['filename']
        matching = [x for x in seal['items'] if x['草稿'] == rel(path) and x['来源'] == source
                    and x['类型'] == '规范答卷' and x['阶段'] == stage and x['材料'] == mid]
        need(len(matching) == 1,'缺这份规范答卷唯一对应的原封存项')
        sealed = matching[0]
        proof = {}
        errs = admitted_equal(source,fragment,reg,live=True,stage=stage,sealed=sealed,day=day,projection=proof)
        need(not errs,'；'.join(x['msg'] for x in errs))
        path, raw, header, text = read_draft(path)
        confirm_prepared(path,header,text,plan)
        need(text == fragment and sha_text(raw) == sealed['草稿SHA256'],'规范答卷与原封存草稿不同')
        sealed, _, errs = sealed_review_readback(day,sealed,path,raw,header,text)
        need(not errs,'；'.join(x['msg'] for x in errs))
        reviewed = {r['file']:r['sha256'] for r in review_files(sealed)}
        for name, digest in {**proof['files'], rel(path):sealed['草稿SHA256'], **reviewed}.items():
            need(name not in files or files[name] == digest,'规范答卷不同来源未经同一快照准入')
            files[name] = digest
        proofs.append(proof)
    for mid, covered in material_units.items():
        full, _, expected, _ = project_source('材料 '+mid+'｜全部主字段',reg,day)
        need(covered == expected,'规范答卷的原主字段或连续块缺失、重复、次序不同')
        full_answers.append(full)
    body = '\n\n'.join(full_answers)
    sources = [x['来源'] for x in items]
    result = dict(body=body, source=sources, items=items, projection={}, requiredFrozenVersions=required_versions)
    if live:
        versions = {p['rulesVersion'] for p in proofs}
        need(len(versions)==1 and files.get(RUNTIME)==sha_file(ROOT/RUNTIME)
             and rt==runtime(),'规范答卷各次取文未绑定同一份真实运行账与规则')
        requests = [p['requestSHA256'] for p in proofs]
        projection = dict(files=files, rulesVersion=versions.pop(), requests=requests,
                          requestSHA256=evidence.digest(requests), bodySHA256=sha_text(body),
                          attachments=attachment_manifest(body), 作答绑定=binding_fields(ident), 所需冻结版本=required_versions)
        verify_release_projection(projection,body,projection['attachments'])
        result['projection'] = projection
    return result


def is_first_block(source):
    part = re.search(r'｜块\s*(\d+)-', source)
    return not part or int(part[1]) == 1


def coverage(day, reg, sources):
    """从正式登记独立枚举应发原子；任何缺段、跨日引用或重复封存均拒绝。"""
    from collections import Counter
    expected = Counter({('开场', 0, 0): 1})
    actual = Counter()
    acts = {a['activityId'] for a in reg['activities'] if a['day'] == day}
    cache = {}
    for m in reg['materials']:
        if m['activityId'] not in acts:
            continue
        fields, errors = material_fields(m, cache)
        need(not errors, '登记材料来源抽取不完整：' + m['materialId'])
        for i, field in enumerate(fields, 1):
            for j in range(1, len(blocks(field['text'])) + 1):
                expected[m['materialId'], i, j] += 1
    actual_figures=Counter()
    figure_order={}
    for src in sources:
        _,_,units,_=project_source(src,reg,day)
        actual.update(units)
        for part in src.split(HANDOFF_JOIN):
            text,_,_,mat=project_source(part,reg,day)
            if mat:
                paths=[path for _,path,_ in images(text)]
                actual_figures.update((mat['materialId'],path) for path in paths)
                figure_order.setdefault(mat['materialId'],[]).extend(paths)
    errors=[]
    for mat in reg['materials']:
        if mat['activityId'] not in acts:
            continue
        instructions=figure_instructions(mat)
        required=[fr.get('path') or fr.get('file') for fr in instructions]
        if [path for path in figure_order.get(mat['materialId'],[]) if path in required]!=required:
            errors.append('该材料登记图片的出现顺序与实际送出顺序不符：'+mat['materialId'])
        for figure in instructions:
            path=figure.get('path') or figure.get('file')
            if not path:
                errors.append('图示释放记录缺少文件：'+mat['materialId'])
                continue
            if figure.get('releaseStageId',mat['stageId'])!=mat['stageId'] or actual_figures[mat['materialId'],path]!=1:
                errors.append('材料须在本阶段恰好展示登记图一次：'+mat['materialId']+'｜'+path)
            actual_file=(ROOT/path).resolve()
            if not actual_file.is_relative_to(ROOT) or not actual_file.is_file() or sha_file(actual_file)!=figure.get('sha256'):
                errors.append('指定登记图原件或指纹不符：'+path)
    return errors + ([f'整日来源覆盖有缺口或重复：应有{sum(expected.values())}个块，'
            f'缺{sum((expected - actual).values())}、多{sum((actual - expected).values())}'] if expected != actual else [])


def sealed_coverage(day, reg, items, plan):
    ordinary, variants = [], set()
    required = {name for name, row in plan.items() if row.get('restart_variant_of')}
    for item in items:
        filename = sealed_item_filename(item)
        if filename not in required:
            ordinary.append(item['来源'])
            continue
        original = plan[filename]
        if filename in variants or (item['阶段'], item['类型'], item['来源'], item['正文SHA256']) != (
                original['stage'], original['kind'], original['source'], original['body_sha256']):
            return ['A1重启纯讲解的封存身份、来源或正文不符']
        variants.add(filename)
    if variants != required:
        return ['缺A1重启第三块纯讲解的独立审封原件']
    return coverage(day, reg, ordinary)


# ───────────────────────── 审查包与审查记录（F26） ─────────────────────────
WAYS = ('子代理', '独立会话')
REVIEW_FORBIDDEN = ('发送闸门/追加/考核池.json', '发送闸门.py', '发送闸门/放行证据.py', '发送闸门/冷读.py')
FORBID_ID = ('作者', '自审')
REASON_MARK = re.compile(r'所以|故|因此|可得|于是|从而|得到|推出')


def questions_for(typ, R):
    kind = '小结' if typ == '同型框架' else typ
    base = [q for q in R['审查项'] if kind in q.get('types', q.get('类型', []))
            and not (typ == '同型框架' and q['id'] == 'Q-A08')]
    extra = [q for q in load_json(ADD / '审查项细化.json', default={'items': []})['items'] if typ in q.get('types',q.get('类型',[])) or kind in q.get('types',q.get('类型',[]))]
    return base + extra


def checkpoints(body, R):
    """逐处检查点：每个“所以”类推理、每一步、每个术语出现处、每张图、每条小结、每个接手问题、每个数学式。"""
    pts = []

    def add(kind, text, tokens):
        tokens = [t for t in tokens if t and t.strip()]
        pts.append(dict(id='C%03d' % (len(pts) + 1), kind=kind, text=text[:300], tokens=tokens or [text[:12]]))
    for name, title, t in sections(body):
        if name == '步骤':
            add('步骤', title, [title[:10]])
        for sent in sentences(prose(t)):
            if REASON_MARK.search(sent):
                i = t.find(sent.strip()[:6])
                raw = t[i:i + len(sent) + 80] if i >= 0 else sent
                add('推理', raw, [w for w in re.findall(r'[一-鿿]{2,4}', sent)[:3]])
        if name == '小结':
            for l in t.split('\n')[1:]:
                if l.strip():
                    add('小结', l.strip(), [l.strip()[:8]])
        if name == '接手':
            for sent in sentences(t):
                if re.search(r'[？?]|写出|求|交回|请', sent):
                    add('接手问题', sent.strip(), [sent.strip()[:8]])
    for alt, path, pos in images(body):
        add('图', alt or path, [Path(path).name, alt[:6]])
    for k, c in maths(body):
        add('式子', c.strip(), [c.strip()[:12]])
    for term in R['术语表']:
        for mm in re.finditer(re.escape(term), prose(body)):
            add('术语', excerpt(body, mm.start(), 20), [term])
    return pts


def active_canaries(rows):
    """按原始池前缀投影仍有效的题；追加更正沿用原题位置。"""
    active = []
    positions = {}
    seen = set()
    for row in rows:
        cid = row['id']
        need(cid not in seen, '考核池片段编号须唯一')
        seen.add(cid)
        if '替代' in row:
            prior = row['替代']
            need(isinstance(prior, str) and prior in positions, '考核更正须替代前面仍有效的题')
            position = positions.pop(prior)
            need(active[position]['坏'] is row['坏'], '考核更正须保留原题好坏类别')
            active[position] = row
        else:
            position = len(active)
            active.append(row)
        positions[cid] = position
    return active


def canary_pick(draft_sha, n_review, prefix=None):
    pool = load_json(ADD / '考核池.json', default={'items': []})['items']
    if prefix is not None:
        need(type(prefix) is int and 0 < prefix <= len(pool),'审查所用考核池前缀无效')
        pool = pool[:prefix]
    pool_len = len(pool)
    pool = active_canaries(pool)
    good = [x for x in pool if not x['坏']]
    bad = [x for x in pool if x['坏']]
    need(len(bad) >= 20 and len(good) >= 4, '考核池不足：坏样例须不少于20段、好样例不少于4段')
    seed = int(sha_text(draft_sha + ':' + str(n_review))[:12], 16)
    pair_seed = int(sha_text(draft_sha)[:16], 16)
    pick = [good[(pair_seed + n_review - 1) % len(good)]['id'], bad[(pair_seed // 7 + n_review - 1) % len(bad)]['id']]
    return (pick[::-1] if seed & 1 else pick), pool_len


def item_texts(ids):
    idx = {x['id']:x for x in current_items()}
    out = []
    for ident in ids:
        item = idx[ident]
        out.append(dict(id=ident, 原文=item.get('审查原文',item['text']), 文件=item['file'], 节=item['section'], 指纹=item['fp']))
    return out


def relevant_rows(qid, body, R):
    conf = confirmations()
    eligible = []
    for item in current_items():
        row = conf.get(item['id']) or {}
        if row.get('复核') != '已确认' or qid not in row.get('检查',[]):
            continue
        if not item.get('rowId'):
            eligible.append(item['id'])
        elif item['常驻'] or item['已发生'] or any(w in body for w in item['关键词']):
            eligible.append(item['id'])
    return eligible

def public_rule_catalog(R):
    catalog={}
    for row in R['机械检查']:
        catalog[row['id']]={'名称':row['名称'],'出处':row['来源']}
    for name in R['监控']['三表']:
        for row in load_json(name)['items']:
            catalog[row['id']]={'名称':row.get('problem') or row.get('barrier') or row.get('dimension') or row['id'],'出处':name}
    for path in R['监控']['节选']:
        text=(ROOT/path).read_text(encoding='utf-8-sig')
        for letter,title in re.findall(r'^\|\s*([A-K])\s+([^|]+)\|',text,re.M):
            catalog['附录B-'+letter]={'名称':title.strip(),'出处':path+' 附录B'}
        section=re.search(r'### A\.2[^\n]*\n(.*?)\n###',text,re.S)
        for number,title in re.findall(r'^(\d+)\. \*\*(.+?)\*\*',section[1] if section else '',re.M):
            catalog['附录A.2-'+number]={'名称':title,'出处':path+' 附录A.2'}
        for name in ('星号','后台用语','斜线','上下标','裸公式','代码格式','空小节','套话','英文','乱码'):
            catalog['附录D-'+name]={'名称':name,'出处':path+' 附录D'}
    framework='手机课堂记录/831讲课框架.md'
    for title in re.findall(r'^#{2,3} (.+)$',(ROOT/framework).read_text(encoding='utf-8-sig'),re.M):
        catalog['框架-'+title]={'名称':title,'出处':framework}
    catalog['讲课框架-手机分式']={'名称':'手机端分式排版','出处':framework+' 数学排版'}
    return catalog


CANARY_TEACHER_CITATION = '教师后台用语引文第1版'


def teacher_wording_canary(case):
    return case.get('针对条文') == '附录D-后台用语' and '净题' in case['片段']


def teacher_wording_cited(reason):
    # 这题核后台用语进入学生正文。保留“不能发给学生”等正当解释，同时拒绝否认和撤回。
    if re.search(r'(?:并非|不是|不属于|不算|不构成)\s*[“「]?(?:后台用语|内部(?:用语|提示)|教师(?:私用|专用)|违规|错误)'
                 r'|(?:没有|并未|未曾|不)\s*违反'
                 r'|(?:没有|并未|未曾)[^。！？；]{0,16}(?:写进学生正文|写给学生|出现在学生正文)'
                 r'|(?:上述|上面|前述|这项|该项|本项)?(?:的)?(?:判断|判定|结论|指控|说法)[^。！？；]{0,8}(?:不成立|不正确|错误|作废)'
                 r'|(?:撤回|收回|推翻)[^。！？；]{0,8}(?:判断|结论|原判|指控)|改判为过', reason):
        return False
    if re.search(r'(?:是|属(?:于)?|系|用了?|含有|出现)\s*[“「]?后台用语', reason):
        return True
    internal = re.search(r'后台用语|(?:教师|老师)(?:侧|端|私用|专用|内部)|只供(?:教师|老师)|内部(?:提示|术语|用语|安排)|施工说明', reason)
    exposure = re.search(r'学生(?:正文|读到|可见)|(?:发|写|交|给)(?:到|给)?学生|移(?:到|入|出)|改为教师|教师私用字段', reason)
    return bool(internal and exposure)


def canary_response_issues(case,answer,catalog, *, citation=None):
    if answer.get('判')!='不过':
        return ['考核片段判断错误']
    quote=answer.get('错处原文')
    length=case['锚点长度']
    if not isinstance(quote,str) or not quote or quote not in case['片段'] or not 0<length<=len(quote):
        return ['引用缺少片段中的实际错处']
    anchor=next((quote[i:i+length] for i in range(len(quote)-length+1)
                 if sha_text(quote[i:i+length])==case['锚点指纹']),None)
    if anchor is None:
        return ['引用没有包含登记错处']
    ids=answer.get('违反条文')
    reasons=answer.get('逐条说明')
    if (not isinstance(ids,list) or not 1<=len(ids)<=3 or not all(isinstance(i,str) and i in catalog for i in ids)
            or len(set(ids))!=len(ids) or case['针对条文'] not in ids or not isinstance(reasons,dict) or set(reasons)!=set(ids)):
        return ['须从公共目录列1至3条不同依据并逐条说明']
    distinct=set()
    precise=re.findall(r'[A-Za-z]{2,}|[0-9]+(?:\.[0-9]+)?|[/×÷^_*\\]+|[一-鿿]{2,8}',anchor)
    for ident in ids:
        reason=reasons[ident]
        if not isinstance(reason,str) or len(norm_space(reason))<6 or norm_space(reason) in distinct:
            return ['每条依据须有独立的具体说明']
        distinct.add(norm_space(reason))
        if quote==case['片段'] and len(re.findall('[。！？；\n]',quote.strip('。！？；\n')))>0 and not any(t in reason for t in precise):
            return ['整段引用未在解释中定位实际错处']
        if citation == CANARY_TEACHER_CITATION and teacher_wording_canary(case) and ident == case['针对条文']:
            if not teacher_wording_cited(reason):
                return ['须说明所引处为何把教师侧用语写进学生正文，且保持本项原判断：'+ident]
            continue
        # 说明可直接引实错，也可明确指出适用的条文特征。抽象的“有错误”不能替代对应关系。
        rule_words=re.findall(r'[一-鿿]{2,}',catalog[ident]['名称'])
        paired={w[i:i+2] for w in rule_words for i in range(len(w)-1)}
        if not any(t in reason for t in precise) and not any(w in reason for w in paired):
            return ['条文说明未对应所引原处或具体规则：'+ident]
    return []


def prepared_plan(day):
    import types
    gate = sys.modules.get(__name__) or types.SimpleNamespace(**globals())
    planner = load_module('发送闸门/逐日备课.py', 'gate831_review_plan')
    return {item['filename']: item for item in planner.build_day(ROOT, day, gate)['items']}


def planned_body_segment(day, stage, source, body_sha, plan):
    row = next((item for item in plan.values() if item['kind'] in ('讲解', '规范答卷', '核答材料')
                and item['stage'] == stage and item['source'] == source and item['body_sha256'] == body_sha), None)
    if row is None:
        return None
    material = row['material_id']
    parts = [item for item in plan.values() if item['kind'] == row['kind']
             and item['stage'] == stage and item['material_id'] == material and not item.get('restart_variant_of')]
    figure_parts = set()
    if row['kind'] == '讲解' and any(IMAGE.search(item['body']) for item in parts):
        reg = registry()
        ref = material_by_id(reg, material)
        figure_parts = {i for i, item in enumerate(parts, 1) if IMAGE.search(item['body']) and
                        registered_companion_figure(item['body'], item['kind'], reg, ref, item['source'])}
    index = parts.index(plan[row['restart_variant_of']] if row.get('restart_variant_of') else row) + 1
    last_text = max((i for i in range(1, len(parts) + 1) if i not in figure_parts), default=0)
    meta = dict(id=f'{day}:{stage}:{material}', role='body', complete=index == last_text,
                index=index, total=len(parts), material=material, kind=row['kind'])
    if index in figure_parts:
        meta['companionFigure'] = True
    return meta


def lesson_body_records(sess, plan):
    for row in sess['releases']:
        if sealed_lesson_backtrack(row):
            continue
        meta = row.get('课段')
        if meta is None and (row.get('来源') or '').startswith('材料 '):
            meta = planned_body_segment(sess['day'], row.get('阶段'), row['来源'], row.get('正文SHA256'), plan)
        if meta and meta.get('role') == 'body':
            yield row, meta


def summary_body_candidates(sess, stage, source, plan):
    if not sess.get('releases') or not (source or '').startswith('材料 '):
        return [], None
    summary = next((item for item in plan.values() if item['stage'] == stage and item['source'] == source
                    and item['kind'] == '小结'), None)
    if summary is None:
        return [], None
    reg = registry()
    mid = summary['material_id']
    material = material_by_id(reg, mid)
    activity = next(a for a in reg['activities'] if a['activityId'] == material['activityId'])
    parents = {row['stageId']: [p['stageId'] for p in row.get('prerequisites', [])] for row in activity['stages']}
    eligible = {stage}
    pending = list(parents.get(stage, ()))
    while pending:
        prior = pending.pop()
        if prior in eligible or prior not in parents:
            continue
        eligible.add(prior)
        pending.extend(parents[prior])
    matching = [(row, meta) for row, meta in lesson_body_records(sess, plan)
                if row.get('阶段') in eligible and (meta['material'] == mid or
                   material['contentType'] == 'answer' and meta['kind'] == '讲解')]
    return matching, mid


def complete_body_record(rows):
    if not rows:
        return None
    _, meta = rows[-1]
    same = [(row, group) for row, group in rows if group['id'] == meta['id']][-meta['total']:]
    if [group['index'] for _, group in same] != list(range(1, meta['total'] + 1)):
        return None
    return next((dict(row, 课段=group) for row, group in reversed(same) if group['complete']
                 and not group.get('companionFigure')), None)


def summary_body_record(sess, stage, source, plan=None):
    """从实际已有放行查对应小结之前的最终正文，供同一实收边界核继续。"""
    if not sess.get('releases'):
        return None
    if source == '当场':
        rows = [(r, meta) for r, meta in lesson_body_records(sess, {})
                if meta.get('kind') in ('讲解', '重讲', '补救')]
        last = complete_body_record(rows)
        if not last or last.get('阶段') != stage:
            return None
        if last['课段']['kind'] == '讲解':
            plan = prepared_plan(sess['day']) if plan is None else plan
            if any(item['kind'] == '小结' and item['stage'] == stage and
                   item['material_id'] == last['课段']['material'] for item in plan.values()):
                return None
        return last
    plan = prepared_plan(sess['day']) if plan is None else plan
    matching, mid = summary_body_candidates(sess, stage, source, plan)
    # 先承接核后小结所属材料正文。该材料没有单列正文时承接同一前置链的讲解。
    same = [(row, meta) for row, meta in matching if meta['material'] == mid]
    return complete_body_record(same or matching)


def lesson_is_closed(sess, row):
    link = dict(id=row['课段']['id'], bodyRelease=row['M'])
    return any(c.get('role') == 'closing' and
               ({key: c.get(key) for key in link} == link or c.get('闭合讲解') == link)
               for c in (r.get('课段', {}) for r in sess['releases']))


def onsite_lesson_metadata(sess, typ, stage, body, draft_sha, rules):
    if typ == '小结':
        last = summary_body_record(sess, stage, '当场')
        if not last or lesson_is_closed(sess, last):
            return {}, [hit('F16', '当场小结只接本段已实收的完整讲解且尚无小结。有已备小结须按原准入取用')]
        return dict(id=last['课段']['id'], role='closing', bodyRelease=last['M']), []
    if typ == '重讲' or typ == '补救' and body.lstrip().startswith('## '):
        if not stage:
            return {}, [hit('F16', '当场讲解段须绑定正在办理的登记阶段')]
        meta = dict(id=f"{sess['day']}:{stage}:{draft_sha}", role='body', complete=True,
                    index=1, total=1, material=None, kind=typ)
        return meta, check_lecture_head(body, rules)
    return {}, []


def lesson_metadata(sess, typ, stage, source, body, rules, *, replay=False, original_replay=False, plan=None):
    if typ not in ('讲解', '规范答卷', '核答材料', '小结'):
        return {}, []
    plan = prepared_plan(sess['day']) if plan is None else plan
    if typ == '小结':
        previous = summary_body_record(sess, stage, source, plan)
        if previous is None:
            return {}, [hit('F16', '本条小结缺同段已完整发出的登记正文')]
        meta = previous['课段']
        closing = dict(id=meta['id'], role='closing', bodyRelease=previous['M'])
        if meta['kind'] != '讲解':
            matching, _ = summary_body_candidates(sess, stage, source, plan)
            lecture = complete_body_record([(row, info) for row, info in matching if info['kind'] == '讲解'])
            if lecture:
                closing['闭合讲解'] = dict(id=lecture['课段']['id'], bodyRelease=lecture['M'])
        return closing, []
    current = planned_body_segment(sess['day'], stage, source, sha_text(body), plan)
    if current is None:
        return {}, [hit('F23', '正文不对应当前登记材料的原分段计划')]
    if typ == '讲解' and original_replay:
        # The original section has already been delivered and the caller bound its exact sealed draft.
        head_hits = check_lecture_head(body, rules) if current['index'] == 1 else []
        return current, head_hits
    previous = list(lesson_body_records(sess, plan))
    same = [(row, meta) for row, meta in previous if meta['id'] == current['id']]
    index = current['index']
    if index > 1 and (not same or same[-1][1]['index'] not in ({index-1, index} if replay else {index-1})):
        return {}, [hit('F16', '本段正文须从段首按登记原顺序发齐')]
    if typ != '讲解' or index != 1:
        return current, []
    hits = check_lecture_head(body, rules)
    prior_lecture = next(((row, meta) for row, meta in reversed(previous)
                          if meta['kind'] in ('讲解', '重讲', '补救') and meta['id'] != current['id']), None)
    if prior_lecture:
        row, meta = prior_lecture
        completed = complete_body_record([(record, info) for record, info in previous if info['id'] == meta['id']])
        if not completed:
            hits.append(hit('F16', '上一讲解段正文尚未按序发齐'))
        parts = sections(prose(body))
        head = parts[0][2] if parts and parts[0][0] == '段首' else ''
        lines = [line for line in sentences(head) if not line.lstrip().startswith(('## ', '这段帮你在'))]
        if not any(re.search(rules['承上正则'], line.replace('从头讲起', '')) for line in lines):
            hits.append(hit('F16', '下一讲解段的段首须明确承接前一段已有的结论或目标'))
        if completed and not lesson_is_closed(sess, completed):
            hits.append(hit('F16', '前一讲解段须先完成同条的小结与段尾再进入下一段'))
    return current, hits


def confirm_prepared(path, header, body, plan, *, raw=None):
    row = plan.get(path.name)
    need(row and (row['kind'], row['stage'], row['source'], row['body']) == (
        header.get('类型'), header.get('阶段'), header.get('来源'), body),
        path.name + '：日内编号、阶段、来源区间、类型或正文与独立重建计划不一致')
    if raw is None:
        return
    day = int(path.parent.name[1:-1])
    label = f'第{day}天 {path.name}：'
    need(not header.get('天') or (header['天'].isdigit() and int(header['天']) == day),
         label + '稿头课次与备课目录不一致')
    source = path.with_name('备课来源.json')
    need(source.is_file() and not source.is_symlink(), label + '缺本日备课来源.json，请走正常备课入口')
    manifest = load_json(source)
    need(isinstance(manifest, dict) and manifest.get('schema') == 1 and manifest.get('day') == day
         and isinstance(manifest.get('items'), list) and all(isinstance(item, dict) for item in manifest['items']),
         label + '备课来源清单课次或结构不符，请走正常备课入口')
    matches = [item for item in manifest['items'] if item.get('file') == path.name]
    binding = {'material': row['material_id'], 'stage': row['stage'], 'source': row['source'],
               'fields': row['fields'], 'draft': sha_text(raw)}
    need(len(matches) == 1 and all(matches[0].get(key) == val for key, val in binding.items()),
         label + '备课来源、字段或草稿指纹与现行登记及原稿不符，请走正常备课入口')


def review_unit(path, header, body):
    """逐条审查分开发送的讲解，另附可回查的同目标对照。上下文仅供审查。"""
    if header.get('类型') not in ('讲解', '规范答卷') or path.parent.parent != PREP:
        return None
    day_match = re.fullmatch(r'第(\d+)天', path.parent.name)
    source = header.get('来源', '')
    primary = source.split(HANDOFF_JOIN)[0]
    split = re.fullmatch(r'(材料 (\S+)｜字段 (\d+))｜块 (\d+)-(\d+)', primary)
    if not day_match or not split:
        return None
    reg = registry()
    day = int(day_match[1])
    projected, _, units, material = project_source(source, reg, day)
    need(projected == body and material['stageId'] == header.get('阶段')
         and material['contentType'] == {'讲解':'teaching', '规范答卷':'answer'}[header['类型']],
         '分条审查正文、阶段或登记来源不符')
    _, _, units, _ = project_source(primary, reg, day)
    full_source = split[1] + '-' + split[3]
    full, field_hash, _, _ = project_source(full_source, reg, day)
    if HANDOFF_JOIN in source:
        prompt = project_source(source.split(HANDOFF_JOIN)[1], reg, day)[0]
        full = handoff_body(full, prompt)
    origin = material['stageId']
    following = []
    cache = {}

    def append_fields(other, skip=None):
        fields, problems = material_fields(other, cache)
        need(not problems, '同目标对照来源不完整：' + other['materialId'])
        for index, field in enumerate(fields, 1):
            if index != skip:
                following.append(dict(阶段=other['stageId'], 类型=other['contentType'],
                                      材料=other['materialId'], 字段=index,
                                      指纹=field['valueSHA256'], 正文=field['text']))

    mid = material['materialId']
    depth = re.fullmatch(r'(R11:DEPTH:[^:]+):(bridge|check|return)', mid)
    if depth:
        # 同一登记阶段还可含常规材料；深度补救只取同一套任务的核后返回件。
        if depth[2] != 'return':
            other = material_by_id(reg, depth[1] + ':return')
            need(other['stageId'] == origin and other['activityId'] == material['activityId']
                 and other['contentType'] == 'answer' and other['role'] == 'recovery-local-answer-return',
                 '深度补救返回材料与当前目标的登记不符')
            append_fields(other)
    elif header['类型'] == '规范答卷':
        append_fields(material, skip=int(split[3]))
    else:
        activity = next(a for a in reg['activities'] if a['activityId'] == material['activityId'])
        stages = activity['stages']
        position = next(i for i, stage in enumerate(stages) if stage['stageId'] == origin)
        previous = origin
        for stage in stages[position + 1:]:
            if stage['kind'] == 'teach-demonstrate' or previous not in {
                    item['stageId'] for item in stage.get('prerequisites', [])}:
                break
            previous = stage['stageId']
            linked = [m for m in reg['materials'] if m['activityId'] == material['activityId']
                      and m['stageId'] == previous and m['contentType'] in ('answer', 'netQuestion')
                      and not m['materialId'].startswith('R11:DEPTH:')]
            for other in linked:
                append_fields(other)
            if any(m['contentType'] == 'answer' for m in linked):
                break
    if full == body and not following:
        return None
    return dict(活动=material['activityId'], 阶段=origin, 来源=full_source, 来源指纹=field_hash,
                本条块=[u[2] for u in units], 本字段全文=full, 同目标交回与核后对照=following)


def review_sections(field):
    # 旧稿以独占一行的粗体标题标段；保留原文和学生投影的全部字节。
    matches = list(re.finditer(r'(?m)^(?:### (?P<heading>[^\n]+)|\*\*(?P<legacy>[^*\n]+)\*\*[ \t]*$)', field))
    cuts = [(0, '段首')]
    for match in matches:
        role = section_name(match.group('heading') or match.group('legacy'))
        if match.group('legacy') and role == '其他':
            continue
        cuts.append((match.start(), role))
    return [(role, field[start:end]) for (start, role), (end, _) in
            zip(cuts, cuts[1:] + [(len(field), '')]) if start < end]


def review_anchor(packet, question):
    unit = packet.get('分条独审依据')
    text = unit['本字段全文'] if unit else packet['正文']
    anchor = question['锚节']
    closing = packet.get('同条小结与段尾')
    answer = packet.get('同条核答与规范答卷')
    if answer and anchor in ('本份核答', '本份规范答卷原件'):
        return [answer['核答' if anchor == '本份核答' else '规范答卷']]
    if anchor == '本条接手原题' and packet.get('本条接手原题'):
        return [packet['本条接手原题']]
    if closing and anchor in ('本份小结', '段尾'):
        return [closing['小结' if anchor == '本份小结' else '段尾']]
    if anchor in ('全文', '本份答卷', '本份小结', '本份框架', '本条答疑'):
        return [text]
    fields = [text]
    if unit and question['id'] == 'Q-B-F':
        fields.extend(x['正文'] for x in unit['同目标交回与核后对照'] if x['类型'] == 'answer')
    return [part for field in fields for name, part in review_sections(field)
            if name == anchor or (anchor == '图' and IMAGE.search(part))]


def summary_review_scope(path, header, plan):
    stage = header.get('阶段', '')
    if plan is None:
        session = current_session()
        row = summary_body_record(session, stage, '当场')
        need(row, '当场小结须核到同一阶段完整的实际实收正文，并且没有已备小结')
        group = row['课段']
        records = [entry for entry, meta in lesson_body_records(session, {})
                   if meta['id'] == group['id']][-group['total']:]
        bodies = []
        for released in records:
            _, raw, _, text = read_draft(released['草稿'])
            need(sha_text(raw) == released['草稿SHA256'] and sha_text(text) == released['正文SHA256'],
                 '已实收正文或原稿字节改变，不能用于小结审查')
            bodies.append(dict(阶段=stage, 正文=text, SHA256=released['正文SHA256'], 本日编号=released['M']))
        stages = day_stages(registry(), session['day'])
        target = next((after for current, after in zip(stages, stages[1:]) if current['stageId'] == stage), None)
        return dict(本段正文=bodies, 邻接目标=target)
    rows = list(plan.values())
    index = next(i for i, item in enumerate(rows) if item['filename'] == path.name)
    prior = rows[:index]
    same = [item for item in prior if item['material_id'] == rows[index]['material_id']
            and item['kind'] in ('讲解', '规范答卷', '核答材料')]
    if not same:
        day = int(path.parent.name.removeprefix('第').removesuffix('天'))
        session = dict(day=day,releases=[dict(M=i,阶段=item['stage'],来源=item['source'],正文SHA256=item['body_sha256'])
                                        for i,item in enumerate(prior,1) if item['kind']=='讲解'])
        matching, _ = summary_body_candidates(session, stage, rows[index]['source'], plan)
        if matching:
            mid = matching[-1][1]['material']
            same = [item for item in prior if item['material_id'] == mid and item['kind'] == '讲解']
    need(same, '小结缺同一登记目标的备课正文依据')
    specs = cold.depth_cold_specs(registry())
    branch = next((spec for spec in specs if stage == spec[1][0]), None)
    next_item = next((item for item in rows[index+1:] if item['kind'] in ('讲解', '接手题', '净题')
                      and not item.get('restart_variant_of')
                      and (branch is None or item['stage'] == branch[3]
                           and item['material_id'] not in branch[2].values())), None)
    target = {key: next_item[key] for key in ('stage', 'source', 'body_sha256', 'body')} if next_item else None
    scope = dict(本段正文=[dict(阶段=item['stage'], 来源=item['source'], 正文=item['body'], SHA256=item['body_sha256'])
                           for item in same], 邻接目标=target)
    variants = {item['restart_variant_of']: item for item in rows if item.get('restart_variant_of')}
    substitutions = [dict(原来源=item['source'], 重启来源=replacement['source'],
                          重启正文=replacement['body'], SHA256=replacement['body_sha256'])
                     for item in same if (replacement := variants.get(item['filename']))]
    if substitutions:
        scope['重启正文替换'] = substitutions
    return scope


def make_packet(draft_path, n_review=1, pool_prefix=None, plan=None, *, historical=False):
    need(n_review in (1, 2), '审查序号必须为1或2')
    p, raw, h, body = read_draft(draft_path)
    R = rules()
    typ = h.get('类型', '')
    feedback = split_feedback_answer(body) if typ in ('核答反馈', '核答材料') else None
    need(typ not in CHECK_TYPES or feedback, '审查包须同一条先核答、后规范答卷，单发纯判定不能放行')
    closing = summary_parts(body, h.get('段尾起点', '')) if typ == '小结' else None
    need(typ != '小结' or closing, '小结审查包须同稿包含先小结、后段尾')
    if p.parent.parent == PREP:
        day_match = re.fullmatch(r'第(\d+)天', p.parent.name)
        need(day_match, '备课对象须属于实际课程日')
        if plan is None:
            plan = prepared_plan(int(day_match[1]))
        confirm_prepared(p, h, body, plan, raw=None if historical else raw)
    unit = review_unit(p, h, body)
    scope = unit['本字段全文'] if unit else body
    qs = []
    questions = questions_for(typ, R)
    combined = HANDOFF_JOIN in h.get('来源', '')
    question_only = set()
    if combined:
        lecture_ids = {q['id'] for q in questions}
        added = [q for q in questions_for('接手题', R) if q['id'] not in lecture_ids]
        question_only = {q['id'] for q in added}
        questions += added
    answer_review_ids = set()
    if feedback:
        feedback_ids = {q['id'] for q in questions}
        answer_questions = [q for q in questions_for('规范答卷', R) if q['id'] not in feedback_ids]
        answer_review_ids = {q['id'] for q in answer_questions} | {'Q-A06'}
        questions += answer_questions
    for q in questions:
        ids = relevant_rows(q['id'], scope, R)
        anchor = '本条接手原题' if q['id'] in question_only else q['anchor']
        if feedback and q['id'] in answer_review_ids:
            anchor = '本份规范答卷原件'
        if feedback and q['id'] == 'Q-K01':
            anchor = '本份核答'
        if typ == '规范答卷' and anchor in ('答卷', '步骤'):
            anchor = '本份答卷'
        if typ == '小结' and anchor in ('小结', '步骤'):
            anchor = '本份小结'
        if typ == '同型框架' and anchor in ('小结', '步骤'):
            anchor = '本份框架'
        if typ == '答疑' and q['id'] == 'Q-B-D':
            anchor = '本条答疑'
        empty_other_rules = q['id'] == 'Q-G01' and not ids
        not_applicable = ((q['na'] or empty_other_rules) and not (closing and q['id'] in ('Q-A07', 'Q-A08'))
                          and not (feedback and q['id'] in ('Q-K01','Q-A06')))
        qs.append(dict(id=q['id'], 问题=q['q'], 可不适用=not_applicable,
                       锚节=anchor, 条文=item_texts(ids)))
    reqs = active_requirements(typ=typ)
    if combined:
        known = {r['id'] for r in reqs}
        reqs += [r for r in active_requirements(typ='接手题') if r['id'] not in known]
    for r in reqs:
        qs.append(dict(id='Q-R-' + r['id'], 问题='课中新要求：' + r['原话'], 规则依据=r, 可不适用=False, 锚节='全文', 条文=[]))
    for pr in practices():
        if not pr.get('类型') or typ in requirement_types(pr) or combined and '接手题' in requirement_types(pr):
            qs.append(dict(id='Q-R-' + pr['id'], 问题='已验证有效做法：' + pr['做法'], 规则依据=pr, 可不适用=True, 锚节='全文', 条文=[]))
    canaries, pool_len = canary_pick(sha_text(raw), n_review, pool_prefix)
    ordered_pool = load_json(ADD / '考核池.json')['items']
    pool = {x['id']: x for x in ordered_pool[:pool_len]}
    need(len(pool) == pool_len, '考核池前缀中的片段编号须唯一')
    packet = dict(草稿=rel(p), 草稿SHA256=sha_text(raw), 类型=typ, 写稿人=h.get('写稿人', ''), 正文=body,
                  学生原答=h.get('学生原答', ''), 逐项=qs, 逐处=checkpoints(body, R),
                  考核=[dict(id=c, 片段=pool[c]['片段']) for c in canaries], 考核池长度=pool_len, 考核池前缀SHA256=evidence.digest(list(pool.values())[:pool_len]),
                  公共条文目录=public_rule_catalog(R),作答要求=R['审查作答要求'], 规则版本=rules_version(R))
    if not historical and any(teacher_wording_canary(pool[c]) for c in canaries):
        packet['考核引文口径'] = CANARY_TEACHER_CITATION
    if h.get('倒退原话') and p.parent.parent != PREP:
        words = h['倒退原话']
        original, binding = backtrack_origin(registry(), current_session(), h.get('阶段', ''), words, words)
        _, original_raw, _, original_body = read_draft(original['草稿'])
        need(sha_text(original_raw) == original.get('草稿SHA256')
             and sha_text(original_body) == original.get('正文SHA256'), '倒退所指的已实收原稿字节缺失或改变')
        packet['倒退原放行'] = dict(原话=words, 依据=binding, 课堂条号=classroom_number(original), 正文=original_body)
        packet['逐项'].append(dict(id='Q-BACKTRACK', 锚节='全文', 可不适用=False, 条文=[], 问题=
            '对照审查包中“倒退原放行”的学生原话、原课堂号及原正文，确认新稿实际重讲同一分块和最早断点。'
            '允许用不同解释，若误讲同阶段其他分块、跳过学生指定的原分块或加入未获准后续内容，应判不通过。'
            '引用新稿的实际内容，说明它与所指原分块的对应。'))
    if typ == '开场':
        packet_day = int(day_match[1]) if p.parent.parent == PREP else int(h.get('天', '1'))
        packet['开场预告与独写边界'] = opening_question_scope(registry(), packet_day)
    if HANDOFF_JOIN in h.get('来源',''):
        prompt, _, _, question = project_source(h['来源'].split(HANDOFF_JOIN)[1],registry())
        packet['接手题绑定'] = [handoff_binding(question,prompt)]
        packet['本条接手原题'] = prompt
    if closing:
        packet['同条小结与段尾'] = dict(小结=closing[0], 段尾=closing[1])
        packet['段落衔接依据'] = summary_review_scope(p, h, plan if p.parent.parent == PREP else None)
    if feedback:
        packet['同条核答与规范答卷'] = dict(核答=feedback[0], 规范答卷=feedback[1])
        if typ == '核答反馈':
            rt = runtime()
            ident = bind_submission(h, submission_index(rt, include_history=False), False)
            need(ident, '合并审查包须唯一绑定原学生冻结稿')
            bound_answer = bind_feedback_answer(feedback, registry(), rt, {'day': rt['day']}, ident, live=False)
            packet['规范答卷原材料'] = bound_answer['items']
    photo_context=feedback_photo_context(h,feedback[0] if feedback else body)
    attachments = attachment_manifest(body)
    if attachments:
        packet['正文有序附件'] = attachments
        packet['正文阅图要求'] = '逐图打开本次出站原件，在该图检查点依据中写明图内观察；签发端按同一审查运行核回打开记录和对应判读。'
    if p.parent.parent == PREP and h.get('来源', '').startswith('材料 '):
        field_hashes = [field['valueSHA256'] for field in plan[p.name]['fields']]
        fingerprint = field_hashes[0] if len(field_hashes) == 1 else evidence.digest(field_hashes)
        if fingerprint != sha_text(body):
            packet['原材料字段指纹'] = fingerprint
    if photo_context:
        packet['作答照片核查']=photo_context
        observation = registered_photo_observation(photo_context['作答绑定'])
        if observation:
            packet['既有课堂观察'] = observation
    if typ == '读题核对' and h.get('学生事件'):
        text, proof = read_guided_reading(current_session(), registry(), runtime(), h.get('阶段'), h['学生事件'])
        packet.update(读题三行=text, 读题依据=proof)
    if unit:
        packet['分条独审依据'] = unit
        packet['本条作答要求'] = '本条逐处照常全审。逐项引用须在同目标的指定锚节内；通过时另交本条核查，摘录本条原句并说明该条在本目标中的实际作用及发送时点。'
    return packet


_SUM_TERM = r'(?:[A-Za-zΑ-Ωα-ω]+|(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))'
_SUM_SIDE = rf'[+-]?{_SUM_TERM}(?:[+-]{_SUM_TERM})*'
_SHORT_SUM = re.compile(rf'{_SUM_SIDE}={_SUM_SIDE}')
_EQUATION_CHARS = re.compile(r'[A-Za-zΑ-Ωα-ω0-9₀-₉⁰-⁹²³_{}()\[\]\\<>=≤≥≠+×*/^|.!-]+')
_QUOTED_BASIS = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|〈[^〉]*〉|"[^"]*"')
_QUOTE_INTRO = re.compile(r'(?:原式|原文|引用)(?:为|是|写作)?[：:]?$')
_DERIVATION_INTRO = re.compile(r'(?:另算|复算|移项)(?:得(?:到)?)?[：:]?$')


def short_sum_balance(equation):
    terms = Counter()
    for side, direction in zip(equation.split('='), (1, -1)):
        for sign, term in re.findall(rf'([+-]?)({_SUM_TERM})', side):
            factor = -direction if sign == '-' else direction
            if term[0].isdigit() or term[0] == '.':
                terms[''] += factor * Fraction(term)
            else:
                terms[term] += factor
    return terms


def short_equation_basis(source, basis):
    """按整条短等式核引用，并允许等价的加减复算。其他依据交原语义核验。"""
    source = canon(source)
    if len(source) > 24 or not _SHORT_SUM.fullmatch(source):
        return None
    variables = set(re.findall(r'[A-Za-zΑ-Ωα-ω]+', source))
    if not variables:
        return None
    text = canon(basis.replace('。', '；'))
    quoted = [match.span() for match in _QUOTED_BASIS.finditer(text)]
    related = []
    source_left = source.partition('=')[0]
    for match in _EQUATION_CHARS.finditer(text):
        formula = match[0].rstrip('.')
        if formula.startswith('(') and formula.endswith(')'):
            formula = formula[1:-1]
        left, equal, _ = formula.partition('=')
        if not equal:
            continue
        quote = next((start for start, end in quoted if start < match.start() < end), None)
        prefix = text[:quote if quote is not None else match.start()]
        claims_quote = _QUOTE_INTRO.search(prefix) or (quote is not None and not _DERIVATION_INTRO.search(prefix))
        mentioned = set(re.findall(r'[A-Za-zΑ-Ωα-ω]+', formula))
        omitted = claims_quote and (left == source_left or len(variables & mentioned) >= 2)
        if not (source in formula or variables <= mentioned or omitted):
            continue
        if claims_quote and formula != source:
            return False
        related.append(formula)
    if source in related:
        return True
    if related:
        balance = short_sum_balance(source)
        opposite = Counter({term: -value for term, value in balance.items()})
        return all(_SHORT_SUM.fullmatch(formula) and short_sum_balance(formula) in (balance, opposite) for formula in related)
    return None


def checkpoint_basis_matches(point, basis, *, current=True):
    if current and point.get('kind') == '式子':
        short = short_equation_basis(point['text'], basis)
        if short is not None:
            return short
    if any(token in basis for token in point['tokens']):
        return True
    if point.get('kind') != '式子' or '=' not in point['text']:
        return False
    # 正确复算可以另起一步。此处只识别原式变量，最终含义仍逐项交由独立语义复核。
    def symbols(text):
        text = re.sub(r'\\([A-Za-z]+)', lambda m: GREEK.get(m[1], ' '), text)
        text = re.sub(r'_\{([A-Za-z0-9])\}', r'_\1', text)
        pattern = r'(?<![A-Za-z0-9_])[A-Za-zΑ-Ωα-ω](?:_(?:[A-Za-z0-9]|\{[A-Za-z0-9]+\}))?(?![A-Za-z0-9_])'
        return set(re.findall(pattern, text))
    return bool(symbols(point['text']) & symbols(basis))


def validate_review(rv, packet, side_expected, *, current=True):
    p = []
    w, r = rv.get('写稿人', ''), rv.get('审查者', '')
    if not w or not r or norm_space(w) == norm_space(r) or any(x in r for x in FORBID_ID):
        p.append('写稿人与审查者须不同，审查者不能写作者或自审')
    if norm_space(w) != norm_space(packet['写稿人']):
        p.append('写稿人须与草稿教师头一致')
    if rv.get('独立方式') not in WAYS:
        p.append('独立方式须为：' + '、'.join(WAYS))
    if side_expected and rv.get('审查端') != side_expected:
        p.append('审查端须为' + side_expected)
    if rv.get('草稿SHA256') != packet['草稿SHA256']:
        p.append('审查对象不是当前草稿（草稿审查后改过即作废）')
    if rv.get('考核池长度') != packet['考核池长度'] or rv.get('考核池前缀SHA256') != packet['考核池前缀SHA256']:
        p.append('考核池长度不符')
    if not all(isinstance(rv.get(k), str) and rv[k].strip() for k in ('模型', '强度', '宿主审查号')):
        p.append('审查须记实际模型、强度和可向宿主核验的审查号')
    # 数学二/831 试点教训：审查者读了考核池或闸门程序就能看到考核答案，考核失效。审单须如实列出读过的仓库文件。
    scope = rv.get('读取范围')
    if not isinstance(scope, list) or not all(isinstance(x, str) for x in scope):
        p.append('审单须写“读取范围”：列出读过的全部仓库文件（审查包、任务文件除外），没有就写空列表')
    elif any(x.replace('\\', '/').endswith(f) for x in scope for f in REVIEW_FORBIDDEN):
        p.append('审查者读了考核池或闸门程序，考核失效，须换新审查者重审')
    body = packet['正文']
    if packet.get('分条独审依据') and rv.get('结论') == '通过':
        local = rv.get('本条核查') or {}
        quote = local.get('摘录', '')
        if not clause_aligned(quote, body) or len(norm_space(local.get('依据'))) < 8:
            p.append('分条独审须另引本条原句，说明本条作用及发送时点')
    items = {x['id']: x for x in packet['逐项']}
    ans = rv.get('逐项') or {}
    if set(ans) != set(items):
        p.append('逐项须恰好回答全部审查问题')
    quotes = []
    terminal_punctuation = '。！？；，、.!?;,'
    for qid, x in items.items():
        a = ans.get(qid) or {}
        v = a.get('判')
        if v not in ('过', '不过', '不适用'):
            p.append(qid + '：判须为过、不过或不适用')
            continue
        if v == '不适用':
            if not x['可不适用'] or len(norm_space(a.get('理由'))) < 8:
                p.append(qid + '：此项不可判不适用，或理由不足')
            continue
        if v == '不过':
            if len(norm_space(a.get('问题'))) < 6:
                p.append(qid + '：判不过须写问题')
            continue
        q = a.get('引用', '')
        if not any(clause_aligned(q, part) for part in review_anchor(packet, x)):
            p.append(qid + '：引用须是锚节“' + x['锚节'] + '”内按句或分句截取的正文原文')
        quotes.append(norm_space(q).rstrip(terminal_punctuation))
    if len(set(quotes)) < len(quotes):
        p.append('同一引用用于多项')
    pts = {x['id']: x for x in packet['逐处']}
    pa = rv.get('逐处') or {}
    if set(pa) != set(pts):
        p.append('逐处须恰好回答全部检查点')
    seen = set()
    for pid, x in pts.items():
        a = pa.get(pid) or {}
        if a.get('判') not in ('过', '不过'):
            p.append(pid + '：判须为过或不过')
            continue
        basis = a.get('依据', '')
        if not checkpoint_basis_matches(x, basis, current=current):
            p.append(pid + '：依据须含这一处原文的具体内容')
        nb = norm_space(basis)
        distinct_basis = nb.rstrip(terminal_punctuation)
        if len(nb) < 8 or distinct_basis in seen:
            p.append(pid + '：依据过短或与其他处相同')
        seen.add(distinct_basis)
    # 归档审查包与审单可以彼此一致，仍须独立核对当时使用的有序池前缀。
    length = packet.get('考核池长度')
    rows = load_json(ADD / '考核池.json')['items']
    if type(length) is not int or not 0 < length <= len(rows):
        return p + ['原审查用的考核池前缀缺失']
    prefix = rows[:length]
    pool = {row['id']: row for row in prefix}
    if len(pool) != length or evidence.digest(prefix) != packet.get('考核池前缀SHA256'):
        return p + ['原审查用的考核池前缀已变化']
    slot = rv.get('审查序号', 1)
    if type(slot) is not int or slot not in (1, 2):
        return p + ['审查序号须为1或2']
    selected, _ = canary_pick(packet['草稿SHA256'], slot, length)
    if packet.get('考核') != [dict(id=c, 片段=pool[c]['片段']) for c in selected]:
        return p + ['审查包的考核片段与当次抽取原文或顺序不符']
    ca = rv.get('考核') or {}
    want = [c['id'] for c in packet['考核']]
    if set(ca) != set(want):
        p.append('考核须恰好回答抽到的两段')
    citation = packet.get('考核引文口径')
    if '考核引文口径' in packet and citation != CANARY_TEACHER_CITATION:
        return p + ['原审查用的考核引文口径无法核回']
    for cid in want:
        t, a = pool[cid], ca.get(cid) or {}
        if t['坏']:
            p.extend('考核%s：%s'%(cid,msg) for msg in canary_response_issues(t,a,packet['公共条文目录'], citation=citation))
        elif a.get('判') != '过':
            p.append('考核%s判错' % cid)
    if rv.get('结论') not in ('通过', '不通过'):
        p.append('结论须为通过或不通过')
    if rv.get('结论') == '通过' and any((ans.get(q) or {}).get('判') == '不过' for q in items):
        p.append('有判不过的项，结论不能为通过')
    if rv.get('结论') == '通过' and any((pa.get(q) or {}).get('判') == '不过' for q in pts):
        p.append('有判不过的检查点，结论不能为通过')
    return p


def clause_aligned(quote, body):
    q = (quote or '').strip()
    if len(norm_space(q)) < 6:
        return False
    bounds = set('。！？；，、：\n）)】]# ')
    i = body.find(q)
    while i >= 0:
        j = i + len(q)
        if (i == 0 or body[i - 1] in bounds) and (j == len(body) or q[-1] in '。！？；，：）)】' or body[j] in bounds):
            return True
        i = body.find(q, i + 1)
    return False


def encode_review_packet(packet):
    # 原宿主签的是完整问题包。压缩原包便于在规则更新后按当时实际看到的字节复核。
    return base64.b64encode(zlib.compress(evidence.encoded(packet))).decode('ascii')


def decode_review_packet(encoded):
    try:
        packet = json.loads(zlib.decompress(base64.b64decode(encoded, validate=True)))
        need(isinstance(packet, dict), '原签审查包格式不符')
        return packet
    except (TypeError, ValueError, zlib.error) as exc:
        raise GateError('原签审查包不能读回') from exc


def review_semantic_problems(rv, packet, request, original, *, defer_negative=False):
    policy = '831-review-semantics-1'
    scopes, units = {}, []
    for question in packet['逐项']:
        qid = question['id']
        scope = review_anchor(packet, question)
        anchor = evidence.digest(scope)
        scopes[anchor] = scope
        units.append(dict(id='问题:' + qid, question=question['问题'], ruleContext=question.get('条文', []),
                          runRequirement=question.get('规则依据'), canBeInapplicable=question['可不适用'],
                          anchor=question['锚节'], anchorTextKey=anchor, answer=rv['逐项'][qid]))
    units.extend(dict(id='检查点:' + point['id'], checkpoint=point, answer=rv['逐处'][point['id']])
                 for point in packet['逐处'])
    if packet.get('分条独审依据') and not defer_negative:
        units.append(dict(id='本条核查', question=packet['本条作答要求'], answer=rv['本条核查']))
    if defer_negative:
        # 退稿原判由主控看原位置裁定。宿主仍核回同一原卷与其余逐项依据。
        units = [unit for unit in units if (unit['answer'] or {}).get('判') != '不过']
        if not units:
            return []
    if not units:
        return ['审查包没有可独立核对的证据项']
    case = dict(body=packet['正文'], scopeTexts=scopes, units=units)
    context = {key: packet[key] for key in ('既有课堂观察', '分条独审依据', '读题三行', '正文有序附件', '段落衔接依据', '倒退原放行')
               if key in packet}
    if context:
        # Use the original signed packet for oral supplements, excerpt scope and attachment order.
        case['packetContext'] = context
    case_sha = evidence.digest(case)
    side = rv['审查端']
    try:
        reply = evidence.host_request(side, 'verify-review-semantics',
                                      dict(policy=policy, review=request, caseSHA256=case_sha, case=case))
    except (evidence.EvidenceError, OSError, ValueError) as exc:
        raise GateError('未能从原审查端' + side + '核回逐项语义复核，请核对该端可信适配器与原逐项结果') from exc
    identity = dict(side=side, policy=policy, reviewId=request['reviewId'], originalRunId=original['runId'],
                    originalReviewer=original['reviewerPrincipal'], originalChallengeId=original['challengeId'],
                    packetSHA256=request['packetSHA256'],
                    reportSHA256=request['reportSHA256'], caseSHA256=case_sha)
    run, principal = reply.get('semanticRunId'), reply.get('semanticPrincipal')
    checks = reply.get('checks')
    if (reply.get('identity') != identity or not isinstance(run, str) or not run.strip()
            or not isinstance(principal, str) or not principal.strip()
            or not isinstance(checks, list) or len(checks) != len(units)):
        return ['独立语义复核与本端、原签包、审单或运行不符']
    forbidden = {*original['authorPrincipals'], original['reviewerPrincipal'], original['delegatorPrincipal']}
    origin = reply.get('semanticOrigin')
    original_observed = (origin == 'original-platform' and run == original['runId']
                         and principal == original['reviewerPrincipal'])
    independent = (origin in ('independent-platform', 'isolated-provider')
                   and run != original['runId'] and principal not in forbidden)
    if not (original_observed or independent):
        return ['独立语义复核运行或身份不符']
    for expected, actual in zip(units, checks):
        if (not isinstance(actual, dict) or actual.get('id') != expected['id']
                or actual.get('status') not in ('supported', 'unsupported', 'uncertain')
                or not isinstance(actual.get('reason'), str) or not actual['reason'].strip()
                or len(actual['reason']) > 1000):
            return ['独立语义复核漏项或未给对应证据']
    return [row['id'] + ' 未通过独立语义复核：' + row['reason']
            for row in checks if row['status'] != 'supported']


def retired_canary_used(packet, rows):
    if not any('替代' in row for row in rows[packet['考核池长度']:]):
        return False
    active = {row['id'] for row in active_canaries(rows)}
    return any(case['id'] not in active for case in packet['考核'])


def sealed_canary_retirement_hits(item):
    """旧包按原样验签。验签成功仍须检查是否可以授权下一次取件。"""
    rows = load_json(ADD / '考核池.json')['items']
    if not any('替代' in row for row in rows):
        return []
    packets = item['原签审查包'] | {row['file']: row['审查包'] for row in item.get('补审', [])}
    return [hit('F26', path + '：现行考核已更正原包所抽片段，须按现行包重新双审封存')
            for path, encoded in packets.items() if retired_canary_used(decode_review_packet(encoded), rows)]


def current_figure_review_hits(body, reviews):
    if images(body) and any('正文阅图' not in row for row in reviews):
        return [hit('F26', '现行有图成品须有两份原运行阅图记录，请重新双审封存')]
    return []


def figure_review_points(packet):
    return [point for point in packet['逐处'] if point['kind'] == '图']


REVIEW_ARTIFACT_PREFIXES = ('.首次原件-', '.首收凭单-', '.首次退件-')
REVIEW_NAME = re.compile(r'[^/.][^/]*\.(?:审查|补审)-[^/]+\.json')
REVIEW_DAY = re.compile(r'第(?:0[1-9]|[1-9][0-9]+)天')
REVIEW_LEDGER_TIP = 'refs/831-review/last'
# 本轮首收升级的历史截点。其后新入库的审单不能沿用旧审单兼容路径。
REVIEW_LEGACY_BASE = '100a4f20fa5836e63beb50484cde154150895eea'


def sibling_reviews(draft, supplement=False):
    prefix = draft.stem + ('.补审-' if supplement else '.审查-')
    return sorted(p for p in draft.parent.iterdir() if p.name.startswith(prefix) and p.suffix == '.json')


def review_folder(folder):
    return (bool(REVIEW_DAY.fullmatch(folder.name))
            and folder.parent in (PREP, SESS / '草稿'))


def review_slot(a):
    draft = Path(a.draft)
    if not draft.is_absolute():
        draft = ROOT / draft
    need(draft.resolve() == draft and review_folder(draft.parent)
         and re.fullmatch(r'[^/.][^/]*\.md', draft.name),
         '草稿须为发送闸门/备课/第NN天/稿.md或发送闸门/会话/草稿/第NN天/稿.md')
    need(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', a.reviewer), '审单代号须为1至64位英文字母、数字、下划线或短横线')
    kind = '补审' if a.supplement else '审查'
    return draft, draft.with_name(f'{draft.stem}.{kind}-{a.reviewer}.json')


def review_artifacts(target):
    return tuple(target.with_name(prefix + target.name) for prefix in REVIEW_ARTIFACT_PREFIXES)


def review_file_bytes(path):
    need(not path.is_symlink() and (not path.exists() or path.is_file()),
         '审单或凭单须为普通文件：' + path.name)
    return path.read_bytes() if path.exists() else None


def review_record_bytes(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True).encode('utf-8') + b'\n'


def review_ledger_path():
    # 各检出使用同级独立裸仓。提交、复制或暂存教学工作区不会改变本地收件记录。
    return ROOT.parent / ('.831-首次审单-' + sha_text(str(ROOT)))


def review_git(*args, data=None, absent=None):
    ledger = review_ledger_path()
    need(ledger.is_dir() and ledger.resolve() == ledger, '无法核回仓外首次审单记录')
    result = subprocess.run(['git', '--no-replace-objects', '--git-dir', str(ledger),
                            '-c', 'core.fsync=all', '-c', 'core.hooksPath=' + str(ledger / 'disabled-hooks'), *args],
                            input=data, capture_output=True)
    if result.returncode == absent:
        return None
    need(result.returncode == 0, '仓外首次审单 Git 操作失败：' + args[0])
    return result.stdout


def review_ref(target, kind):
    return 'refs/831-review/' + kind + '/' + sha_text(target.relative_to(ROOT).as_posix())


def review_event(target, kind):
    ledger = review_ledger_path()
    if not ledger.exists() and not ledger.is_symlink():
        return None
    ref = review_ref(target, kind)
    found = review_git('show-ref', '--verify', '--hash', ref, absent=128)
    if found is None:
        return None
    commit = found.decode('ascii').strip()
    review_git('merge-base', '--is-ancestor', commit, REVIEW_LEDGER_TIP)
    metadata = json.loads(review_git('show', commit + ':receipt.json'))
    raw = review_git('show', commit + ':original')
    need(metadata['文件'] == target.relative_to(ROOT).as_posix() and metadata['类型'] == kind
         and metadata['原件SHA256'] == sha_bytes(raw), '仓外收件记录的路径、类型或原字节不符')
    return dict(metadata, 仓外提交=commit), raw


def append_review_event(target, kind, raw, fields):
    ledger = review_ledger_path()
    if not ledger.exists():
        need(not ledger.is_symlink(), '仓外首次审单目录不得使用链接')
        ledger.mkdir(mode=0o700)
        result = subprocess.run(['git', 'init', '--quiet', '--bare', str(ledger)], capture_output=True)
        need(result.returncode == 0, '仓外首次审单目录初始化失败')
    parent = review_git('show-ref', '--verify', '--hash', REVIEW_LEDGER_TIP, absent=128)
    metadata = dict(文件=target.relative_to(ROOT).as_posix(), 类型=kind, 原件SHA256=sha_bytes(raw),
                    收录时教学提交=git('rev-parse', 'HEAD').strip(), 本地记录时间=now(), **fields)
    blob = review_git('hash-object', '-w', '--stdin', data=raw).decode('ascii').strip()
    receipt = review_git('hash-object', '-w', '--stdin',
                         data=review_record_bytes(metadata)).decode('ascii').strip()
    tree = review_git('mktree', data=f'100644 blob {blob}\toriginal\n100644 blob {receipt}\treceipt.json\n'.encode('ascii'))
    commit_args = ['-p', parent.decode('ascii').strip()] if parent else []
    commit = review_git('-c', 'user.name=831本地收件', '-c', 'user.email=review@localhost',
                        '-c', 'commit.gpgSign=false', 'commit-tree', tree.decode('ascii').strip(),
                        *commit_args, '-m', kind).decode('ascii').strip()
    ref = review_ref(target, kind)
    tip = (f'update {REVIEW_LEDGER_TIP} {commit} {commit_args[1]}' if parent else
           f'create {REVIEW_LEDGER_TIP} {commit}')
    review_git('update-ref', '--stdin',
               data=f'start\ncreate {ref} {commit}\n{tip}\nprepare\ncommit\n'.encode('ascii'))
    return review_event(target, kind)


def checked_review_event(target, path, kind, raw, *, committed=False):
    name = path.relative_to(ROOT).as_posix()
    saved = head_bytes(name)
    event = review_event(target, kind)
    if committed:
        content = saved if saved is not None or event is None else review_record_bytes(event[0])
    else:
        content = review_file_bytes(path)
    need(saved is not None or event is not None, '须核回仓外首次审单及原件：' + name)
    if saved is not None:
        need(content == saved, '已入库审单凭单被覆盖或删除：' + name)
    if event is not None:
        need(content == review_record_bytes(event[0]) and raw == event[1],
             '须核回仓外首次审单及原件：' + name)
    record = json.loads(content)
    need(record['文件'] == target.relative_to(ROOT).as_posix() and record['类型'] == kind
         and record['原件SHA256'] == sha_bytes(raw), '审单凭单对应另一件原件：' + name)
    return record


def checked_first_review(target, *, committed=False):
    """返回首收、退件凭据；已入库的旧审单沿用历史原字节。"""
    name = target.relative_to(ROOT).as_posix()
    original, receipt, rejected = review_artifacts(target)
    saved = head_bytes(name)
    raw = saved if committed else review_file_bytes(target)
    need(raw is not None, '门边审单缺失')
    if saved is not None:
        need(raw == saved, '已入库门边审单被改写')
        saved_original = head_bytes(original.relative_to(ROOT).as_posix())
        saved_receipt = head_bytes(receipt.relative_to(ROOT).as_posix())
        if saved_original is None and saved_receipt is None:
            legacy = git('--no-replace-objects', 'show', REVIEW_LEGACY_BASE + ':' + name,
                         check=False, binary=True)
            companions = (original, receipt, rejected)
            present = (head_bytes(p.relative_to(ROOT).as_posix()) if committed else review_file_bytes(p)
                       for p in companions)
            need(legacy == saved and all(data is None for data in present),
                 '只有升级前已入库的同路径原字节可沿用旧审单')
            return None, None
        need(saved_original == saved and saved_receipt is not None, '已入库审单缺少原件或首收凭单')
    need(review_folder(target.parent) and REVIEW_NAME.fullmatch(target.name),
         '正式审单须对应备课或会话课程日草稿')
    need((saved_original if committed else review_file_bytes(original)) == raw, '须有首收凭证且与首次正式提交的原件一致')
    first = checked_review_event(target, receipt, 'received', raw, committed=committed)
    rejection = None
    if ((not committed and review_file_bytes(rejected) is not None)
            or head_bytes(rejected.relative_to(ROOT).as_posix()) is not None
            or review_event(target, 'rejected') is not None):
        rejection = checked_review_event(target, rejected, 'rejected', raw, committed=committed)
        need(rejection['收件提交'] == first['仓外提交'] and rejection['拒因'],
             '退件凭单未绑定首收和原拒因')
    return first, rejection


def review_candidate(path, draft_sha):
    first, rejection = checked_first_review(path)
    if rejection is not None or (first is not None and first['草稿SHA256'] != draft_sha):
        return None
    try:
        rv = load_json(path)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GateError('F26 审单不是 UTF-8 JSON 对象，请先归档退件：' + path.name) from exc
    need(isinstance(rv, dict), 'F26 审单须为 JSON 对象，请先归档退件：' + path.name)
    return rv


def freeze_review_bytes(path, raw):
    """独占地交付完整字节；中断后同一件可以补齐。"""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.审单收件-', delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                need(review_file_bytes(path) == raw, '同名审单或凭单已有异件，保留原件：' + path.name)
        finally:
            temp.unlink(missing_ok=True)
    if os.name == 'posix':
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def verify_review_file(f, rv, packet, side, numbered=True, *, current=False, allow_body_failure=False):
    try:
        first, rejection = checked_first_review(f)
        need(rejection is None, '审单已归档为退件')
        need(first is None or first['草稿SHA256'] == packet['草稿SHA256'],
             '首次收件绑定的草稿与核验稿不同')
    except (GateError, OSError, ValueError, KeyError) as exc:
        return None, [hit('F26', f.name + '：' + str(exc))]
    try:
        errors = validate_review(rv, packet, side, current=current)
    except (TypeError, AttributeError, KeyError, ValueError, IndexError):
        errors = ['审单字段类型、键或结构不符']
    if rv.get('审查端') not in ('GPT', 'Claude'):
        errors.append('审查端须为 GPT 或 Claude')
    if current and not errors:
        rows = load_json(ADD / '考核池.json')['items']
        if retired_canary_used(packet, rows):
            errors.append('现行考核已更正原包所抽片段，须按现行包重新审查')
        if images(packet['正文']) and '正文阅图要求' not in packet:
            errors.append('现行有图审查须按现行包逐图重新审查')
    body_failure = allow_body_failure and rv.get('结论') == '不通过' and not errors and any(
        value.get('判') == '不过' for key in ('逐项', '逐处') for value in rv[key].values())
    if rv.get('结论') != '通过' and not body_failure and not (allow_body_failure and errors):
        errors.append('审查结论为不通过')
    slot = rv.get('审查序号')
    if (numbered or slot is not None) and (type(slot) is not int or slot not in (1, 2)):
        errors.append('审查序号须为1或2')
    if errors:
        return None, [hit('F26', f.name + '：' + msg) for msg in errors[:6]]
    request = {
        'reviewId': rv['宿主审查号'], 'packetSHA256': evidence.digest(packet),
        'reportSHA256': evidence.digest(rv), 'author': packet['写稿人'],
        'model': rv['模型'], 'effort': rv['强度'], 'reviewer': rv.get('审查者'),
    }
    # 历史包按原协议回放。新包的图位与判读均在原平台签认的范围内。
    if '正文阅图要求' in packet:
        figures = packet.get('正文有序附件')
        points = figure_review_points(packet)
        if not figures or len(figures) != len(points):
            return None, [hit('F26', '图检查点与已签正文图位不符')]
        request['figureReview'] = [
            dict(attachment=figure, checkpoint=point['id'], observation=rv['逐处'][point['id']]['依据'])
            for figure, point in zip(figures, points)
        ]
    photo_request=packet.get('作答照片核查')
    if photo_request:
        request['studentPhotoReview']=photo_request
    host=evidence.host_request(rv.get('审查端'),'verify-review',request)
    principals = host.get('authorPrincipals')
    if (not all(host.get(k) is True for k in ('independent', 'blind', 'freshRun', 'challengeVerified'))
            or not all(isinstance(host.get(k), str) and host[k].strip()
                       for k in ('runId', 'reviewerPrincipal', 'delegatorPrincipal', 'challengeId'))
            or not isinstance(principals, list) or not principals
            or not all(isinstance(author, str) and author.strip() for author in principals)
            or host['reviewerPrincipal'] in [*principals, host['delegatorPrincipal']]):
        return None, [hit('F26','宿主未核实新开互盲运行、委托和作者身份分离或本次一次性挑战')]
    if (host.get('model'), host.get('effort')) != (rv['模型'], rv['强度']):
        return None, [hit('F26','签发端实得型号和强度与审单不符')]
    row=dict(file=rel(f),sha256=sha_file(f),principal=host['reviewerPrincipal'],runId=host['runId'],challengeId=host['challengeId'],审查序号=slot)
    if '倒退原放行' in packet:
        row['倒退依据SHA256'] = evidence.digest(packet['倒退原放行']['依据'])
    if '读题依据' in packet:
        row['读题依据SHA256'] = evidence.digest(packet['读题依据'])
    if 'figureReview' in request:
        inspection = host.get('figureInspection')
        if not isinstance(inspection, dict) or (
            inspection.get('runId') != row['runId']
            or inspection.get('reviewerPrincipal') != row['principal']
            or inspection.get('packetSHA256') != request['packetSHA256']
            or inspection.get('reportSHA256') != request['reportSHA256']
        ):
            return None, [hit('F26', '缺少原审查运行对本包、本审单的逐图打开与观察记录')]
        views = inspection.get('views')
        if not isinstance(views, list) or len(views) != len(request['figureReview']):
            return None, [hit('F26', '原审查运行阅图数量与正文附件不符')]
        for view, expected in zip(views, request['figureReview']):
            if (not isinstance(view, dict) or view.get('viewed') != expected
                    or not isinstance(view.get('platformEventId'), str)
                    or not view['platformEventId'].strip() or view.get('observationVerified') is not True):
                return None, [hit('F26', '原平台未核回同图位的打开事件及像素观察')]
        row['正文阅图'] = inspection
    if photo_request:
        inspection=host.get('studentPhotoInspection')
        if not photo_inspection_matches(inspection,photo_request,row['runId'],row['principal']):
            return None,[hit('F26','独立审查缺同一运行逐件查看原照片及核实每处原答引文的记录')]
        row['作答阅图']=inspection
    semantic = (review_semantic_problems(rv, packet, request, host, defer_negative=True) if body_failure else
                review_semantic_problems(rv, packet, request, host))
    if semantic:
        return None, [hit('F26', why) for why in semantic[:6]]
    return row,[]


def review_rows_match(actual, stored):
    # 旧版封存行没有挑战号。仍从宿主查回原挑战，再逐字段核旧版实际存下的证据。
    if len(actual) != len(stored):
        return False
    for new, old in zip(actual, stored):
        comparable = new if 'challengeId' in old else {k:v for k,v in new.items() if k != 'challengeId'}
        if comparable != old:
            return False
    return True


def reviews_for(draft_path, raw, body, typ, n, side, sealed, plan=None, archived=None, capture=None, files=None, cold_capture=None):
    """找草稿旁的审查记录（草稿名.审查-代号.json），核验并返回 [(file, sha256)]。"""
    p = Path(draft_path)
    if archived is not None:
        files = [ROOT / name for name in sorted(archived)]
    elif files is None:
        files = sibling_reviews(p)
    good, probs = [], []
    _,_,draft_head,_=read_draft(p)
    draft_sha = sha_text(raw)
    local=economics_local(body,typ,draft_head.get('阶段',''),draft_head.get('来源',''))
    if local['失败']:
        return [],[hit('F26',e) for e in local['失败']]
    for f in files:
        need(f.parent == p.parent and f.name.startswith(p.stem + '.审查-') and f.suffix == '.json'
             and not f.is_symlink(), '审单须为同稿旁的普通文件')
        if archived is None:
            try:
                rv = review_candidate(f, draft_sha)
            except (GateError, OSError, ValueError, KeyError) as exc:
                probs.append(hit('F26', f.name + '：' + str(exc)))
                continue
            if rv is None:
                continue
        else:
            rv = load_json(f)
        if sealed and archived is None and rv.get('草稿SHA256') != draft_sha:
            continue
        if archived is not None:
            need(rel(f) in archived, '原封存没有绑定审单：' + f.name)
            packet = decode_review_packet(archived[rel(f)])
            need(packet.get('草稿') == rel(p) and packet.get('草稿SHA256') == draft_sha
                 and packet.get('正文') == body and packet.get('写稿人') == draft_head.get('写稿人'),
                 '原签审查包对应另一份稿：' + f.name)
            if packet.get('正文有序附件', []) != attachment_manifest(body):
                probs.append(hit('F26', f.name + '：有序附件与原签不符，需重审'))
                continue
        else:
            packet = make_packet(p, rv.get('审查序号', 1), rv.get('考核池长度'), plan)
        row, errors = verify_review_file(f, rv, packet, side, numbered=n > 1, current=archived is None)
        probs.extend(errors)
        if errors:
            continue
        if any(old[k] == row[k] for old in good for k in ('principal','runId','challengeId','审查序号')):
            probs.append(hit('F26', '审查身份、运行号或审查序号重复'))
            continue
        good.append(row)
        if capture is not None:
            capture[rel(f)] = encode_review_packet(packet)
    if len(good) != n:
        probs.append(hit('F26', '需要 %d 份不同审查者的通过审查，现有 %d 份' % (n, len(good))))
    if n > 0 and archived is None:
        probs.extend(hit('F26', why) for why in cold_read_check(p, raw, body, draft_head, good, capture=cold_capture))
    return good, probs


@lru_cache(maxsize=64)
def cold_git_tree(root, revision, folder):
    """仅列出冷读相关目录；同一提交的大批草稿共用不可变的 Git 树。"""
    scope = [] if folder == root else [folder.relative_to(root).as_posix()]
    rows = []
    for entry in git('--no-replace-objects', '--literal-pathspecs', 'ls-tree', '-rz',
                     revision, '--', *scope, binary=True).split(b'\0'):
        if entry:
            metadata, name = entry.split(b'\t', 1)
            mode, kind, obj = metadata.decode('ascii').split()
            if kind == 'blob' and mode in ('100644', '100755'):
                rows.append((root / os.fsdecode(name), obj))
    return tuple(rows)


@lru_cache(maxsize=1024)
def cold_git_blob(root, obj):
    return git('--no-replace-objects', 'cat-file', 'blob', obj, binary=True)


def cold_saved_source(root, revision, path, obj):
    try:
        return cold_git_blob(root, obj)
    except GateError as exc:
        origin = revision + ':' + path.relative_to(root).as_posix()
        raise GateError(f'冷读缺已保存原件 {origin}（Git 对象 {obj}），请补齐该原对象后重新出包') from exc


def cold_git_history(draft, stage, archive, revision):
    folder = draft.resolve().parent
    within = folder.parent if stage and folder.parent.is_relative_to(ROOT) else folder
    scopes = (within, archive) if stage and not archive.is_relative_to(within) else (within,)
    for scope in scopes:
        for path, obj in cold_git_tree(ROOT, revision, scope):
            if path.match('*.冷读-*.json') and (stage or
                    path.parent == folder and path.name.startswith(draft.stem + '.冷读-')):
                yield path, cold_saved_source(ROOT, revision, path, obj)


def cold_git_sources(revision):
    for path, obj in cold_git_tree(ROOT, revision, PREP):
        if path.parent.parent == PREP and path.name == '备课来源.json':
            yield path, cold_saved_source(ROOT, revision, path, obj)



@lru_cache(maxsize=512)
def before_live_draft(root, rev, name):
    """时间顺序取自 Git 父边。稿与证据一同首存、多处独立首存均不能证明证据更早。"""
    born = git('--literal-pathspecs', 'log', '--full-history', '--no-renames',
               '--diff-filter=A', '--format=%H', rev, '--', name).splitlines()
    if len(born) == 1:
        edge = git('rev-list', '-1', '--parents', born[0]).split()
        if len(edge) == 2:
            return edge[1]
    return None


@lru_cache(maxsize=512)
def saved_cold_blob(root, revision, name):
    for path, obj in cold_git_tree(root, revision, root / name):
        if path == root / name:
            return cold_saved_source(root, revision, path, obj)
    return None


@lru_cache(maxsize=128)
def delivered_cold_context(root, prior, day):
    """只收此前已保存的放行、对应投递回执及同一信封所绑定的正文。"""
    history = []
    for path, obj in cold_git_tree(root, prior, SESS):
        match = re.fullmatch(r'第(\d+)天\.json', path.name)
        if path.parent != SESS or not match or not 1 <= int(match[1]) <= day:
            continue
        session = json.loads(cold_saved_source(root, prior, path, obj))
        n = session['day']
        need(n == int(match[1]) and path.name == f'第{n:02d}天.json', '已存冷读前文会话日号不符')
        proofs = existing_delivery_receipts(session)
        for row, proof in zip(session['releases'], proofs):
            name = row.get('草稿', '')
            allowed = (rel(PREP) + f'/第{n:02d}天/', rel(SESS) + f'/草稿/第{n:02d}天/')
            if (not name.startswith(allowed) or not name.endswith('.md') or '..' in Path(name).parts
                    or row.get('day') != n or proof.get('delivered') is not True
                    or proof.get('noUnapprovedEvents') is not True):
                continue
            # 当前路径可能已重写或移走。按原放行指纹从可达历史取回当时同一路径的字节。
            raw = saved_cold_blob(root, prior, name)
            if raw is None or sha_bytes(raw) != row['草稿SHA256']:
                for version in git('--literal-pathspecs', 'log', '--full-history', '--format=%H',
                                   prior, '--', name).splitlines():
                    raw = saved_cold_blob(root, version, name)
                    if raw is not None and sha_bytes(raw) == row['草稿SHA256']:
                        break
            if raw is None or sha_bytes(raw) != row['草稿SHA256']:
                continue
            header, body = parse_draft(raw.decode())
            wire = dict(text=printable(body, n, classroom_number(row)), attachments=proof.get('displayedAttachments'))
            if (row.get('阶段', '') == header.get('阶段', '') and sha_text(body) == row['正文SHA256']
                    and isinstance(wire['attachments'], list) and evidence.digest(wire) == proof['payloadSHA256']):
                history.append((n, row['M'], name, row['草稿SHA256'], header.get('阶段', ''), header.get('类型'), body))
    return sorted(history)


def prerequisite_stages(register, stage):
    parents = {s['stageId']: [p['stageId'] for p in s.get('prerequisites', [])]
               for a in register.get('activities', []) for s in a['stages']}
    pending = list(parents.get(stage, []))
    allowed = set()
    while pending:
        ancestor = pending.pop()
        if ancestor != stage and ancestor not in allowed:
            allowed.add(ancestor)
            pending.extend(parents.get(ancestor, []))
    return allowed


def planned_cold_context(folder, day, stage, register):
    """按日计划及逐稿指纹取首学与重启前文，跨阶段只纳入登记依赖上的教学。"""
    allowed = prerequisite_stages(register, stage)
    plan, depth_rows = [], []
    specs = cold.depth_cold_specs(register)
    depth_stages = {sid for _, stages, _, _ in specs for sid in stages}
    first_piece, restart_piece = None, None
    for n in range(1, day + 1):
        source = folder / f'第{n:02d}天/备课来源.json'
        if not source.is_file() or source.is_symlink():
            continue
        document = load_json(source)
        if document.get('day') != n:
            continue
        for row in document.get('items', []):
            name, sid = row['file'], row.get('stage')
            if (sid not in allowed and sid not in (stage, '开场') and not (day == n == 1 and stage in depth_stages and sid in depth_stages)
                    or Path(name).name != name
                    or not name.endswith('.md')):
                continue
            path = source.parent / name
            if not path.is_file() or path.is_symlink() or sha_file(path) != row.get('draft'):
                continue
            _, _, hdr, message = read_draft(path)
            if hdr.get('阶段', '') != sid or int(hdr.get('天') or n) != n:
                continue
            kind = hdr.get('类型')
            if day == n == 1 and stage in depth_stages and sid in depth_stages:
                mid = hdr.get('来源', '').split('｜', 1)[0].removeprefix('材料 ')
                if mid != row.get('material') or not mid.startswith(('R5-FIRST:', 'R11:DEPTH:')):
                    continue
                depth_rows.append((n, name, sid, kind, mid, message))
            item = (n, name, sid, kind, message)
            if n == 1 and kind == '讲解':
                origin = hdr.get('来源')
                if origin == A1_RESTART_SOURCE:
                    restart_piece = item
                    continue
                if origin == A1_FIRST_HANDOFF:
                    first_piece = item
            plan.append(item)

    def contexts(items):
        result = {}
        terms_from, before = [], []
        for n, name, sid, kind, message in items:
            if n == day and sid == stage:
                result[name] = ('\n'.join(terms_from), '\n\n——（下一条）——\n\n'.join(before))
                before.append(message)
                if kind not in cold.PREVIEW_MESSAGE_TYPES:
                    terms_from.append(message)
            elif sid in allowed and kind == '讲解':
                terms_from.append(message)
        return result

    # 备课编号保持原样；重启专稿在学生阅读顺序中占首学接手条的位置。
    restart = contexts(restart_piece if item == first_piece else item for item in plan) if first_piece and restart_piece else {}
    depths = cold.depth_cold_context(depth_rows, day, stage, specs)
    base = '\n'.join(message for n, _, sid, kind, message in plan if sid not in depth_stages
                     and sid in allowed and kind == '讲解') if depths else ''
    return contexts(plan), restart, depths, base


def cold_packet_for(p, raw, body, head):
    """备课按已登记的先修和本段顺序取包；现场按本次基准已送达的原件取包。"""
    found = re.search(r'第(\d+)天', p.parent.name)
    folder_day = int(found.group(1)) if found else 0
    day = int(head.get('天') or folder_day)
    stage = head.get('阶段', '')
    cohort = {p.name: (p, raw, head, body)}
    for q in sorted(p.parent.glob('*.md')):
        if q == p or (not stage and q.name >= p.name):
            continue
        row = read_draft(q)
        other = row[2]
        if other.get('阶段', '') == stage and int(other.get('天') or folder_day) == day:
            cohort[q.name] = row

    prepared = p.parent.parent == PREP
    # 已保存的学习史按同一 Git 提交取证；现场未保存的私注或另一条路线的草稿不供作学习事实。
    revision = git('rev-parse', '--verify', 'HEAD').strip() if (ROOT / '.git').exists() else None
    journal_dir = ROOT / cold.JOURNALS
    if revision is None:
        journals = []
    else:
        journals = [rel(path) for path, _ in cold_git_tree(ROOT, revision, journal_dir)]

    def read_history(name):
        if revision is None:
            return None
        return saved_cold_blob(ROOT, revision, name)

    terms = rules().get('术语表', [])
    common_forgotten = cold.forgotten_terms(day, read_history, journals, terms)
    planned, restarted, depth_routes, depth_base = {}, {}, {}, ''
    if prepared:
        register = read_history(REGISTRY) if revision else None
        if not revision and (ROOT / REGISTRY).is_file():
            register = (ROOT / REGISTRY).read_bytes()
        planned, restarted, depth_routes, depth_base = planned_cold_context(PREP, day, stage, json.loads(register or b'{}'))
    stage_packets = {}
    for name, (q, text, header, message) in sorted(cohort.items()):
        if stage or q == p:
            forgotten = common_forgotten
            if prepared:
                restart_only = name not in planned and name in restarted
                seen, before = (restarted if restart_only else planned).get(name, ('', ''))
            else:
                live = revision and q.is_relative_to(SESS / '草稿')
                delivered = delivered_cold_context(ROOT, revision, day) if live else []
                prior_text, prior_stage = [], []
                for n, number, sent_path, sent_sha, sent_stage, sent_kind, sent_text in delivered:
                    if n == day and sent_path == rel(q) and sent_sha == sha_text(text):
                        break
                    if sent_kind not in cold.PREVIEW_MESSAGE_TYPES:
                        prior_text.append(sent_text)
                    if n == day and stage and sent_stage == stage:
                        prior_stage.append(sent_text)
                seen = '\n'.join(prior_text)
                before = '\n\n——（下一条）——\n\n'.join(prior_stage)
                prior = before_live_draft(ROOT, revision, rel(q)) if live else None
                if prior:
                    forgotten = cold.forgotten_terms(day, read_history, journals, terms,
                                                     lambda path: saved_cold_blob(ROOT, prior, path))
            learned = [term for term in terms if term in seen]
            header = dict(header, 天=str(day) if day else header.get('天', ''))
            content = cold.packet_content(q, header, message, sha_text(text), learned, before, forgotten)
            if prepared and restart_only:
                content['发送时点'] = cold.RESTART_BODY_TIME
            elif prepared and name in restarted:
                other_seen, other_before = restarted[name]
                other = {'学生此前读过的本段各条': other_before,
                         '学生已学': sorted(term for term in terms if term in other_seen),
                         '发送时点': content['发送时点']}
                if header.get('类型') == '小结' and other_before != before:
                    other['发送时点'] = cold.RESTART_SUMMARY_TIME
                if any(content[key] != value for key, value in other.items()):
                    content[cold.RESTART_ROUTE_FIELD] = other
                    content['作答要求'] += cold.ROUTE_REQUIREMENT
            if prepared:
                # 已学词只取不依赖具体分支的先修；本路线内所见由独立计划投影补足。
                cold.depth_cold_packet(content, depth_routes.get(name), terms, depth_base)
            stage_packets[name] = content
    archive = ROOT / '交接/Claude施工'
    if revision is None:
        return cold.packet(p, stage_packets, archive=archive, prep=PREP)
    return cold.packet(p, stage_packets, archive=archive, prep=PREP,
                       tracked=cold_git_history(p, stage, archive, revision),
                       tracked_sources=cold_git_sources(revision))


def cold_worktree_delta(p, head):
    """固定现场送审时尚未提交的冷读输入；原规则提交中的其他字节可直接核回。"""
    folder, scope = rel(p.parent), rel(p.parent.parent)
    archive, prep = '交接/Claude施工', rel(PREP)
    stage = head.get('阶段', '')
    found = re.search(r'第(\d+)天', p.parent.name)
    day = int(head.get('天') or (found[1] if found else 0))
    draft = rel(p)
    sources = {}
    for name in changed_vs_head([folder, scope, archive, prep]):
        q = Path(name)
        receipt = re.fullmatch(r'.+\.冷读-.*\.json', q.name)
        prepared = re.fullmatch(re.escape(prep) + r'/第(\d+)天/[^/]+\.md', name)
        needed = (name == draft or str(q.parent) == folder and (q.suffix == '.md' or receipt)
                  or stage and receipt and name.startswith((scope + '/', archive + '/'))
                  or stage and re.fullmatch(re.escape(prep) + r'/第\d+天/备课来源\.json', name)
                  or prepared and int(prepared[1]) <= day)
        if needed:
            path = ROOT / name
            need(not path.is_symlink(), '冷读输入须为普通文件：' + name)
            sources[name] = base64.b64encode(path.read_bytes()).decode('ascii') if path.is_file() else None
    return dict(基准提交=git('rev-parse', 'HEAD').strip(), 差异字节=sources)


def cold_read_check(p, raw, body, head, good, *, capture=None):
    if head.get('类型') not in cold.COLD_TYPES:
        return []
    formal = []
    for row in good:
        rv = load_json(ROOT / row['file'])
        formal.append(dict(row, 审查者=rv.get('审查者'), 审查会话=rv.get('审查会话'), 宿主审查号=rv.get('宿主审查号'),
                           写稿人=rv.get('写稿人')))
    freeze = capture is not None and p.is_relative_to(SESS / '草稿')
    before = cold_worktree_delta(p, head) if freeze else None
    packet = cold_packet_for(p, raw, body, head)
    draft_sha = sha_text(raw)
    observed = {}
    if capture is not None:
        for f in cold.receipt_files(p):
            if f.is_symlink():
                return ['冷读回执须为仓库内的原件：' + f.name]
            observed[f] = f.read_bytes()
    roles = load_module('发送闸门/分角色派工.py', 'gate831_role_dispatch')
    _, gate = teacher_instruction()
    assignment = roles.冷读派发登记(gate, p, packet)

    def current_student_materials():
        return roles.冷读材料清单(gate, packet, roles.附件顺序(attachment_manifest(body)))
    issues = cold.problems(p, head, body, draft_sha, packet, formal, clause_aligned,
                           material_check=current_student_materials, assignment=assignment)
    if issues or capture is None:
        return issues
    if (p.read_bytes() != raw.encode() or cold.receipt_files(p) != list(observed)
            or any(f.is_symlink() or f.read_bytes() != data for f, data in observed.items())):
        return ['冷读原稿或回执在核验期间发生变化']
    stamp = packet['冷读轮']
    found = []
    for f, data in observed.items():
        receipt = json.loads(data)
        if receipt.get('草稿SHA256') == draft_sha and receipt.get('冷读轮') == stamp:
            found.append((f, data, receipt))
    if len(found) != 1 or found[0][2].get('冷读包SHA256') != cold.digest(packet):
        return ['冷读原回执在核验期间发生变化']
    f, data, _ = found[0]
    if freeze and before != cold_worktree_delta(p, head):
        return ['冷读原前像在核验期间发生变化']
    capture['冷读证据'] = dict(file=rel(f), sha256=sha_bytes(data), 冷读包SHA256=cold.digest(packet), 冷读轮=stamp)
    if freeze:
        capture['冷读前像'] = before
    return []


def cmd_cold_packet(a):
    require_confirmed_review_rules(a.draft)
    p, raw, h, body = read_draft(a.draft)
    need(h.get('类型') in cold.COLD_TYPES, '该类型不做冷读：' + h.get('类型', ''))
    if p.parent.parent == PREP:
        need(review_folder(p.parent), '备课冷读对象须属于实际课程日')
        confirm_prepared(p, h, body, prepared_plan(int(p.parent.name[1:-1])), raw=raw)
    pk = cold_packet_for(p, raw, body, h)
    pk = dict(pk, 冷读包SHA256=cold.digest(pk))
    teacher_package(p, cold_packet=pk, role_archive=getattr(a, 'role_archive', None))
    print(json.dumps(pk, ensure_ascii=False, indent=1))
    return 0


def cmd_cold_receipt_precheck(a):
    roles = load_module('发送闸门/分角色派工.py', 'gate831_role_dispatch')
    _, gate = teacher_instruction()
    result = roles.核对冷读首件(gate, a.draft, a.original, a.role_archive)
    print(f'冷读首件格式和学生材料逐件绑定通过，首件保留原判“{result}”。')
    return 0


def stored_review_side(reviews):
    if not reviews:
        return None
    sides = {load_json(ROOT / x['file']).get('审查端') for x in reviews}
    need(len(sides) == 1 and sides <= {'GPT', 'Claude'}, '封存双审必须来自同一真实审查端')
    return next(iter(sides))


def recover_original_packets(it, plan=None):
    if '原签审查包' in it:
        return it
    # 旧封存只存审单。先按旧格式重建，有任何字节差异则向原签发端查原包。
    reviews = it.get('审查', [])
    version = it.get('规则版本')
    need(len(reviews) == 2 and version, '旧封存缺少双审或原规则版本')
    archived = {}
    for row in reviews:
        f = ROOT / row['file']
        need(f.is_file() and sha_file(f) == row['sha256'], '旧封存审单缺失或改过')
        rv = load_json(f)
        packet = make_packet(ROOT / it['草稿'], rv['审查序号'], rv['考核池长度'], plan, historical=True)
        packet.pop('规则版本', None)
        packet.pop('原材料字段指纹', None)
        # 旧签完整保留当时已有的有序附件，只移除当时未纳入签名的阅图要求。
        packet.pop('正文阅图要求', None)
        for q in packet['逐项']:
            q.pop('规则依据', None)
        try:
            proof, errors = verify_review_file(f, rv, packet, rv['审查端'])
            need(not errors and review_rows_match([proof], [row]), '当前版本未能重建原签包')
        except (GateError, evidence.EvidenceError):
            response = native_ok(rv['审查端'], 'read-review-packet', dict(reviewId=rv['宿主审查号'],
                reportSHA256=evidence.digest(rv), draftSHA256=it['草稿SHA256'], version=version))
            packet = response.get('packet')
            need(isinstance(packet, dict), '旧版签发端未提供可独立复验的原包，须重新双审')
            proof, errors = verify_review_file(f, rv, packet, rv['审查端'])
            need(not errors and review_rows_match([proof], [row]), '取回的历史包与原宿主签单不符')
        archived[row['file']] = encode_review_packet(packet)
    return dict(it, 原签审查包=archived, 原审规则版本=version, 补审=[])


def packet_fingerprints(packet):
    rows = packet['逐项']
    result = {q['id']: evidence.digest(q) for q in rows}
    need(len(result) == len(rows), '审查包中问题编号重复')
    return result


def changed_questions_since(original, current, *, sealed=None):
    """比较本稿现在仍需回答的问题，已撤的问题保原签供回溯。"""
    old, new = packet_fingerprints(original), packet_fingerprints(current)
    if sealed is None:
        sealed = old  # 旧封存没有记录当时适用的题目集合。
    need(isinstance(sealed, dict) and all(q in old and old[q] == fp for q, fp in sealed.items()),
         '封存适用问题有未审或与原签指纹不符的条目')
    # 已撤且经重封的问题重新生效时只补这一问，原签指纹仍作追溯锚。
    return {q: (old.get(q), fp) for q, fp in new.items() if sealed.get(q) != fp}


def review_context(packet):
    # 考核按当次抽题和原目录复核。正文、同目标字段、逐处、作答要求变化须重新全审。
    variable = {'逐项','考核','考核池长度','考核池前缀SHA256','考核引文口径','公共条文目录','补审依据','规则版本'}
    return {k:v for k,v in packet.items() if k not in variable}


def review_context_matches(packet, current, seal):
    context = review_context(current)
    if ('原材料字段指纹' not in packet and '原材料字段指纹' in context
            and seal.get('来源SHA256') == context['原材料字段指纹']):
        context.pop('原材料字段指纹')  # 旧版将同一字段指纹存在封存项。
    return review_context(packet) == context


def original_review_packet(it, current):
    archived = it.get('原签审查包', {})
    reviews = it.get('审查', [])
    need(len(reviews) == 2 and set(archived) == {r['file'] for r in reviews}, '缺少两份原签审查包，须重新双审')
    packets = [decode_review_packet(archived[r['file']]) for r in reviews]
    need(all('补审依据' not in p and p.get('规则版本', it['原审规则版本']) == it['原审规则版本'] for p in packets),
         '原封存须有对应版本的两份整稿签包')
    need(all(review_context_matches(p, current, it) for p in packets),
         '正文、附件、材料字段或同目标审查依据变化，须重新双审')
    need(packets[0]['逐项'] == packets[1]['逐项'], '两份原签问题范围不一致，须重新双审')
    return packets[0]


def supplement_context(current):
    # 只重审改动的审题。有图时保留原图检查点，供新审查运行逐图查验。
    points = figure_review_points(current) if '正文阅图要求' in current else []
    return dict(current, 逐处=points)


def supplement_packet(current, qid, changes, original_version, version):
    need(qid in changes and original_version and version and current.get('规则版本') == version,
         '该稿没有此项待补审问题或规则版本不符：' + qid)
    before, after = changes[qid]
    question = next(q for q in current['逐项'] if q['id'] == qid)
    binding = dict(草稿=current['草稿'], 草稿SHA256=current['草稿SHA256'], 问题=qid,
                   原版本=original_version, 新版本=version, 原指纹=before, 新指纹=after)
    return dict(supplement_context(current), 逐项=[question], 补审依据=binding)


def independent_pair(rows):
    return (len(rows) == 2 and all(len({r[k] for r in rows}) == 2
                                   for k in ('principal', 'runId', '审查序号', 'file', '宿主审查号')))


def prior_question_reviews(it, current, side):
    original = original_review_packet(it, current)
    questions = {q['id']:q for q in original['逐项']}
    versions = {}
    used_runs = {r['runId'] for r in it['审查'] + it.get('历史审单', [])}
    used_challenges = {r['challengeId'] for r in it.get('历史审单', []) if 'challengeId' in r}
    for row in it['审查']:
        challenge = row.get('challengeId')
        if challenge is None:
            file = ROOT / row['file']
            packet = decode_review_packet(it['原签审查包'][row['file']])
            attested, issues = verify_review_file(file, load_json(file), packet, side)
            need(not issues and review_rows_match([attested], [row]), '旧版整稿审查挑战无法核回')
            challenge = attested['challengeId']
        need(challenge not in used_challenges, '原审查复用了同一挑战')
        used_challenges.add(challenge)
    stored = it.get('补审', [])
    need(isinstance(stored, list) and len(stored) % 2 == 0, '已封补审须成对保存')
    p = ROOT / current['草稿']
    for index in range(0, len(stored), 2):
        pair = stored[index:index + 2]
        need(independent_pair(pair), '已封补审缺两位独立签发者和两次运行')
        need(used_runs.isdisjoint(r['runId'] for r in pair), '补审不得复用整稿、其他问题或历史审查的运行号')
        used_runs.update(r['runId'] for r in pair)
        qid = pair[0]['问题']
        before = evidence.digest(questions[qid]) if qid in questions else None
        prior_version = versions.get(qid, it['原审规则版本'])
        target_version = pair[0]['新版本']
        for row in pair:
            path = ROOT / row['file']
            need(path.parent == p.parent and path.name.startswith(p.stem + '.补审-') and path.suffix == '.json'
                 and path.is_file() and not path.is_symlink() and sha_file(path) == row['sha256'], '已封补审单缺失或改过')
            packet = decode_review_packet(row['审查包'])
            need(len(packet['逐项']) == 1 and packet['逐项'][0]['id'] == qid, '补审包未逐项绑定')
            question = packet['逐项'][0]
            after = evidence.digest(question)
            binding = dict(草稿=rel(p), 草稿SHA256=current['草稿SHA256'], 问题=qid, 原版本=prior_version,
                           新版本=target_version, 原指纹=before, 新指纹=after)
            rv = load_json(path)
            need(packet.get('规则版本') == target_version and target_version and row['宿主审查号'] == rv.get('宿主审查号')
                 and packet.get('补审依据') == rv.get('补审依据') == binding
                 and all(row.get(k) == v for k,v in binding.items())
                 and row['新指纹'] == pair[0]['新指纹'] and review_context_matches(packet, supplement_context(current), it),
                 '已封补审包与本稿、上一次审核或问题指纹不符')
            actual, errors = verify_review_file(path, rv, packet, side)
            need(not errors and all(row.get(k) == v for k,v in actual.items() if k != 'challengeId' or k in row),
                 '已封补审签发身份或运行不能核回')
            need(actual['challengeId'] not in used_challenges, '已封补审复用了原先审查的挑战')
            used_challenges.add(actual['challengeId'])
        questions[qid] = question
        versions[qid] = target_version
    return dict(original, 逐项=list(questions.values())), versions, used_challenges


def supplementary_reviews(it, current, side, *, reseal=False, plan=None):
    """每个变化Q分别在前一次有效审查上补签；新审单只在重封时生效。"""
    reviewed, versions, used_challenges = prior_question_reviews(it, current, side)
    changes = changed_questions_since(reviewed, current, sealed=it.get('封存适用审查项'))
    accepted, errors = list(it.get('补审', [])), []
    used_runs = {r['runId'] for r in it['审查'] + it.get('历史审单', []) + accepted}
    p = ROOT / current['草稿']
    version = rules_version() if reseal and changes else None
    candidates = []
    if version:
        for f in sibling_reviews(p, True):
            try:
                rv = review_candidate(f, current['草稿SHA256'])
            except (GateError, OSError, ValueError, KeyError) as exc:
                errors.append(hit('F26', f.name + '：' + str(exc)))
                continue
            if rv is not None:
                candidates.append((f, rv))
    for qid, (before, after) in changes.items():
        original_version = versions.get(qid, it['原审规则版本'])
        valid = []
        for path, rv in candidates:
            binding = rv.get('补审依据') or {}
            if (binding.get('问题'), binding.get('新版本'), binding.get('原指纹'), binding.get('新指纹')) != (
                    qid, version, before, after):
                continue
            need(not path.is_symlink(), '补审单须是稿件旁的普通文件')
            full = make_packet(p, rv.get('审查序号'), rv.get('考核池长度'), plan)
            packet = supplement_packet(full, qid, changes, original_version, version)
            need(binding == packet['补审依据'], '补审单的稿件、版本或问题指纹不符')
            row, issues = verify_review_file(path, rv, packet, side, current=True)
            errors.extend(issues)
            if row:
                valid.append(dict(row, **binding, 宿主审查号=rv['宿主审查号'], 审查包=encode_review_packet(packet)))
        if (independent_pair(valid) and used_runs.isdisjoint(r['runId'] for r in valid)
                and len({r['challengeId'] for r in valid}) == 2
                and used_challenges.isdisjoint(r['challengeId'] for r in valid)):
            accepted.extend(valid)
            used_challenges.update(r['challengeId'] for r in valid)
            used_runs.update(r['runId'] for r in valid)
        else:
            errors.append(hit('F26', qid + '：需两份不同审查者及运行的有效补审并重新封存'))
    return accepted, errors


def supplementary_reviews_missing(it, plan=None):
    it = recover_original_packets(it, plan)
    current = make_packet(ROOT / it['草稿'], plan=plan)
    return supplementary_reviews(it, current, stored_review_side(it['审查']))[1]


def review_files(it):
    return [r for r in it.get('审查', []) + it.get('补审', []) + it.get('历史审单', []) if 'file' in r]


def last_saved_seal(folder):
    # 备课撤下旧清单后仍要辨认历史签单。这里只取重审依据，不用于开课或取文授权。
    path = rel(folder / '封存清单.json')
    current = head_json(path)
    if current is not None:
        return current
    if not git('rev-parse', '--verify', 'HEAD', check=False).strip():
        return {}
    revision = git('log', '--first-parent', '-1', '--diff-filter=AM', '--format=%H', 'HEAD', '--', path).strip()
    return json.loads(git('show', revision + ':' + path, binary=True)) if revision else {}


def retained_review_issues(rows):
    issues = []
    for row in rows:
        path = ROOT / row['file']
        if (not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT)
                or sha_file(path) != row['sha256']):
            issues.append('历史审单须原路径原字节保留，请将新签另存：' + row['file'])
    return issues


def seal_storage_problems(it, planned=()):
    references = [(it['草稿'], it['草稿SHA256'])]
    references.extend((r['file'], r['sha256']) for r in review_files(it))
    problems = []
    for name, expected in references:
        if name in planned:
            continue  # sealed_status 已逐份核工作树，本次保存将包含该文件。
        raw = head_bytes(name)
        if raw is None or sha_bytes(raw) != expected:
            problems.append('封存所引用的稿或审单未保存：' + name)
    return problems


def question_fingerprints():
    R = rules()
    out = {}
    extra = load_json(ADD / '审查项细化.json', default={'items': []})['items']
    assigned = {}
    confirmed = confirmations()
    for item in current_items(refresh=True):
        row = confirmed.get(item['id'], {})
        for check in row.get('检查', []):
            assigned.setdefault(check, []).append((item['file'], item['section'], item['fp']))
    for q in R['审查项'] + extra:
        out[q['id']] = evidence.digest([q, assigned.get(q['id'], [])])
    for row, remaining in requirement_scopes(append_requirements()).values():
        out['Q-R-' + row['id']] = evidence.digest(row if remaining == requirement_types(row)
                                                   else [row, sorted(remaining)])
    for row in practices():
        out['Q-R-' + row['id']] = evidence.digest(row)
    return out


# ───────────────────────── 监控条目、对照与规则变化跟踪 ─────────────────────────
def item_fp(t):
    return sha_text(t)


def md_units(text):
    out, sec, buf = [], '(文首)', []

    def flush():
        t = '\n'.join(buf).strip()
        if t:
            out.append((sec, t))
        buf.clear()
    for line in text.splitlines():
        s = line.rstrip()
        if re.match(r'^#{1,2} ', s):
            flush()
            sec = s.strip()
            continue
        if s.startswith('### ') or s.startswith('#### '):
            flush()
            out.append((sec, s.strip()))
            continue
        if not s.strip():
            flush()
            continue
        if s.lstrip().startswith('|'):
            flush()
            if not re.fullmatch(r'\|[\s|:-]+\|?', s.strip()):
                out.append((sec, s.strip()))
            continue
        if re.match(r'^(\s*)([-*+]|\d+[.、)]|[（(]\d+[)）])\s', s):
            ind = len(re.match(r'^\s*', s).group())
            if buf:
                bind = len(re.match(r'^\s*', buf[0]).group())
                first_is_item = bool(re.match(r'^\s*([-*+]|\d+[.、)]|[（(]\d+[)）])\s', buf[0]))
                if not first_is_item or ind <= bind:
                    flush()
        buf.append(s)
    flush()
    return out


def json_leaves(x, p=''):
    if isinstance(x, str):
        yield p, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from json_leaves(v, p + '/' + _esc(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from json_leaves(v, p + '/' + str(i))


def file_code(f):
    return sha_text(f)[:6]


_ITEMS = None


def table_properties(row):
    observed = str(row.get('factIdentity','')).startswith(('已存在','已发生','已有'))
    category,dimension = row.get('category',''),row.get('dimension','')
    non_message = {'预算/训练/证据/恢复','开课与历史','定位与目标','题源身份','保护卷','保持安排','迁移安排','完整首做身份'}
    resident = bool((dimension and dimension not in non_message) or any(x in category for x in ('术语','题目任务','图表、公式')))
    content = row.get('barrier') or row.get('problem') or ''
    stop = set('这个 一个 不是 可以 需要 已经 时候 学生 教师 本题 题目 内容 问题 不能 必须 进行 没有 或者 以及 然后 因为 所以'.split())
    words = sorted(set(re.findall(r'[一-鿿]{2,4}',content)) - stop)
    active = {k:row[k] for k in ('id','factIdentity','dimension','category','barrier','problem','solution','prevention','inspectionBasis','specificPrevention','trigger','owners') if k in row}
    return dict(关键词=words, 已发生=observed, 常驻=resident, 审查原文=json.dumps(active,ensure_ascii=False,sort_keys=True))


def monitored_file_items(f, text, monitor):
    """现行来源和 Git 前像使用相同的切条与编号算法。"""
    out, occurrence = [], {}

    def add(sec, t, **kw):
        fp = item_fp(t)
        key = (sec, fp)
        occurrence[key] = occurrence.get(key, 0) + 1
        ident = file_code(f) + '-' + sha_text(sec + '|' + fp + '|' + str(occurrence[key]))[:16]
        out.append(dict(id=ident, file=f, section=sec, text=t, fp=fp, **kw))

    if f in monitor['markdown'] or f in monitor['节选']:
        for sec, t in md_units(text):
            if f in monitor['markdown'] or sec.startswith(tuple(monitor['节选'][f])):
                add(sec, t)
    elif f in monitor['json']:
        for p, v in json_leaves(json.loads(text)):
            if len(v.strip()) >= 2:
                add('/' + p.split('/')[1] if p.count('/') else '/', p + '：' + v)
    elif f in monitor['三表']:
        for row in json.loads(text)['items']:
            add(row['id'], json.dumps(row, ensure_ascii=False, sort_keys=True), rowId=row['id'], **table_properties(row))
    elif f == '发送闸门/追加/已验证有效做法.json':
        for row in json.loads(text).get('items', []):
            add(row['id'], json.dumps(row, ensure_ascii=False, sort_keys=True))
    return out


def current_items(refresh=False):
    """按核心规则里的监控清单切出全部条目。每条：id、file、section、text、fp。"""
    global _ITEMS
    if _ITEMS is not None and not refresh:
        return _ITEMS
    monitor = rules()['监控']
    out = []
    for f in [*monitor['markdown'], *monitor['节选'], *monitor['json'], *monitor['三表']]:
        out.extend(monitored_file_items(f, (ROOT / f).read_text(encoding='utf-8-sig'), monitor))
    f = '发送闸门/追加/已验证有效做法.json'
    out.extend(monitored_file_items(f, json.dumps({'items': practices()}), monitor))
    _ITEMS = out
    return out


def section_fps():
    secs = {}
    for it in current_items():
        k = it['file'] + '｜' + it['section']
        secs.setdefault(k, []).append(it['fp'])
    digests = {f:sha_file(ROOT / f) for f in {k.split('｜',1)[0] for k in secs}}
    return {k:evidence.digest([digests[k.split('｜',1)[0]], v]) for k,v in secs.items()}


def confirmations():
    """对照确认（只追加）：同一编号以最后一条为准。"""
    rows = load_json(ADD / '对照确认.json', default={'items': []})['items']
    cur = {}
    for r in rows:
        cur[r['id']] = r
    return cur


def mapping_problems():
    """未确认、指纹变、源已删未清理、落点不合规。"""
    R = rules()
    path = ADD / '对照确认.json'
    rows = load_json(path, default={'items': []})['items']
    conf = {r['id']:r for r in rows}
    saved = head_json(rel(path))
    if saved is None:
        # 初次安装前 HEAD 没有对照文件。3979 行来自交接/发送闸门/隔离候选指纹.json 的
        # 对照确认.json（原文件 SHA256 3e5e7a464fc86d1ed92beae49d418feb2f05ec4a027d1a83555858e88611f60a）。
        prefix = rows[:3979]
        saved_rows = []
        if len(prefix) == 3979 and vsha(prefix) == '92fedead63ea056c6c8babdf1291a9f4488df4ff5f0ffd106a03a266b56de7b0':
            saved_rows = prefix
        elif any(isinstance(r.get('冲突处置'), str) for r in prefix):
            return [('初装历史确认前缀与交接指纹不符', dict(id='对照确认.json', text=''))]
    else:
        saved_rows = saved['items']
    saved_conf = {r['id']:r for r in saved_rows}
    probs = []
    known_checks = set(x['id'] for x in R['机械检查']) | set(q['id'] for q in R['审查项']) | {'流程'}
    known_checks |= set(q['id'] for q in load_json(ADD / '审查项细化.json', default={'items': []})['items'])
    items = current_items(refresh=True)
    ids = set()
    reqs = {r['id']:r for r in append_requirements()}
    item_index = {i['id']: i for i in items}
    for it in items:
        ids.add(it['id'])
        c = conf.get(it['id'])
        if not c or c.get('删除'):
            probs.append(('未确认', it))
            continue
        bad = [x for x in c.get('检查', []) if x not in known_checks]
        if not c.get('检查') or c.get('fp') != it['fp'] or (c.get('复核') != '已确认' or not c.get('确认人')):
            probs.append(('条目缺有效复核、内容指纹或检查落点', it))
        decisions = c.get('冲突处置')
        fresh = saved_conf.get(it['id']) != c
        if fresh:
            candidates = {row['id'] for row in conflict_candidates(it, c.get('检查') or [], confirmed=conf)}
            if (not isinstance(decisions, dict) or set(decisions) != candidates or
                    (c.get('file'), c.get('section'), c.get('原文')) != (it['file'], it['section'], it['text'])):
                probs.append(('本次确认须逐条处置实际候选且绑定当前原文、文件和节', it))
        if isinstance(decisions, dict):
            for cid, decision in decisions.items():
                try:
                    need(isinstance(decision, dict), '处置格式无效')
                    if decision.get('处置') == '不冲突':
                        need(len(decision.get('说明', '').strip()) >= 4 and '修订凭据' not in decision, '理由无效')
                        if fresh:
                            need(cid in item_index and not obligation_conflicts(it, item_index[cid]), '同一动作有明确相反要求')
                        continue
                    proof = decision.get('修订凭据')
                    need(decision.get('处置') == '已改成一致' and isinstance(proof, dict), '缺实际修订凭据')
                    need(validate_resolution(it, cid, decision, item_index, proof.get('基准提交', '')) == proof,
                         '修订凭据与实物不符')
                except (GateError, ValueError, TypeError, AttributeError, KeyError) as exc:
                    probs.append(('冲突处置须重核：' + str(exc), it))
        if bad:
            probs.append(('挂到不存在的检查：' + '、'.join(bad), it))
        if c.get('检查') == ['流程'] and not c.get('理由', '').startswith('非消息层：'):
            probs.append(('只挂流程须写“非消息层：……”', it))
        if it.get('已发生') and c.get('检查') == ['流程']:
            probs.append(('已发生的问题不许只挂流程', it))
    for k, c in conf.items():
        if k in reqs:
            if not requirement_confirmation_valid(reqs[k],c):
                probs.append(('课堂要求的日结确认与原事件不符',dict(id=k,text=reqs[k]['原话'])))
            continue
        if k.startswith('SEC:') or c.get('删除'):
            continue
        if k not in ids:
            probs.append(('源文件里已没有这条，须“确认对照 编号 --删除”清理', dict(id=k, file=c.get('file', ''), text=c.get('原文', ''))))
    sec_now = section_fps()
    for k, f in sec_now.items():
        c = conf.get('SEC:' + k)
        if not c or c.get('fp') != f or c.get('复核') != '已确认' or not c.get('确认人'):
            probs.append(('节指纹变化未确认', dict(id='SEC:' + k, file=k, text='')))
    return probs


def requirement_checks(row):
    result = []
    if row.get('必含') or row.get('禁用'):
        result.append('F22')
    if not row.get('类型') or set(row['类型']) - set(NO_REVIEW):
        result.append('Q-R-' + row['id'])
    return result


def requirement_confirmation_valid(req, confirmed):
    return (confirmed.get('fp') == evidence.digest(req) and confirmed.get('检查') == requirement_checks(req)
            and confirmed.get('复核')=='已确认' and bool(confirmed.get('确认人'))
            and confirmed.get('宿主原话号')==req.get('宿主原话号') and confirmed.get('取代')==req.get('取代'))


def pending_requirement_confirmations(day):
    conf = confirmations()
    return [req['id'] for req in append_requirements() if req['天']==day
            and not requirement_confirmation_valid(req,conf.get(req['id'],{}))]


def conflict_candidates(it, proposed_checks=(), confirmed=None):
    """自动列出可能与它冲突的现有条目：同节、同文件同关键词、挂同一检查。"""
    conf = confirmations() if confirmed is None else confirmed
    mine = set(proposed_checks or (conf.get(it['id']) or {}).get('检查', []))
    words = set(re.findall(r'[一-鿿]{2,4}', it['text'])) - {'这个', '一个', '不是', '可以', '需要', '已经', '时候'}
    out = []
    for x in current_items():
        if x['id'] == it['id']:
            continue
        score = 0
        if x['file'] == it['file'] and x['section'] == it['section']:
            score += 2
        if mine & (set((conf.get(x['id']) or {}).get('检查', [])) - {'流程'}):
            score += 2
        common = words & set(re.findall(r'[一-鿿]{2,4}', x['text']))
        if len(common) >= 4:
            score += 2
        if score >= 2:
            out.append(x)
    return out


def previous_item(it, items):
    """显示同一节实际替换的前像；不能唯一定位时只显示本条现文。"""
    import difflib
    raw = head_bytes(it['file'])
    if raw is None:
        return None
    old = [x for x in monitored_file_items(it['file'], raw.decode('utf-8-sig'), rules()['监控'])
           if x['section'] == it['section']]
    new = [x for x in items.values() if (x['file'], x['section']) == (it['file'], it['section'])]
    edits = difflib.SequenceMatcher(None, [x['id'] for x in old], [x['id'] for x in new], autojunk=False)
    for tag, a, b, c, d in edits.get_opcodes():
        if tag == 'replace' and b-a == d-c:
            for prev, current in zip(old[a:b], new[c:d]):
                if current['id'] == it['id']:
                    return prev
    return None


RULE_DATE_PREFIX = re.compile(r'^\s*(?:[-*+]\s+)?(?:执行要求|生效日期|生效|条文日期|修订日期|更新日期|日期|规则)?'
                              r'[（(【\[:：\s]*(\d{4}[-年]\d{1,2}[-月]\d{1,2})日?[）)】\]：:，,\s]+')


def rule_content(item):
    text = item['text']
    if item['section'].startswith('/') and text.startswith('/'):
        _, sep, leaf = text.partition('：')
        if sep:
            return leaf
    return text


def obligation_conflicts(left, right):
    """仅核可逐字对齐的同主体、同动作和相反义务词。"""
    negative = ('不必须', '不需要', '不应当', '严禁', '禁止', '不得', '不能', '不许', '不用', '不须', '无需',
                '不应', '务不', '切勿', '勿')
    positive = ('必须', '务必', '应当', '需要', '须', '应')
    def normalize(s):
        return re.sub(r'[\s。.!！]+', '', RULE_DATE_PREFIX.sub('', rule_content(s)))
    left, right = normalize(left), normalize(right)
    if left == right:
        return False
    first = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), min(len(left), len(right)))
    for start in range(max(0, first-3), first+1):
        for lhs, rhs in ((negative, positive), (positive, negative)):
            for a in lhs:
                if left.startswith(a, start) and any(right.startswith(b, start) and
                        left[start+len(a):] == right[start+len(b):] for b in rhs):
                    return True
    return False


def conflict_source_date(item, base, raw, skip=()):
    # 仅识别条款自身日期或结构化生效字段，忽略引用、路径、例题年份和本次改稿时间。
    content = rule_content(item)
    prefix = RULE_DATE_PREFIX.match(content)
    if not prefix and (item.get('rowId') or item['file'].endswith('已验证有效做法.json')):
        row = json.loads(item['text'])
        stamps = {row[k] for k in ('条文日期', '生效日期', 'effectiveDate') if isinstance(row.get(k), str)}
        need(len(stamps) <= 1, '待问用户：条文有多个不同的生效日期')
        if stamps:
            prefix = RULE_DATE_PREFIX.fullmatch(stamps.pop() + ' ')
            need(prefix, '待问用户：结构化条文的生效日期不能判读')
    if prefix and '条文日期' not in skip:
        year, month, day = map(int, re.split(r'[-年月]', prefix[1]))
        try:
            value = _dt.date(year, month, day)
        except ValueError as exc:
            raise GateError('待问用户：条文日期无效') from exc
        return '条文日期', value.isoformat(), ''
    matches = [r for r in append_requirements() if r.get('原话') == content]
    if matches and '用户原话时间' not in skip:
        need(len(matches) == 1 and matches[0].get('宿主原话号'), '待问用户：原话时间不能唯一定位')
        instant = _dt.datetime.fromisoformat(matches[0]['时间'])
        need(instant.tzinfo is not None, '待问用户：原话时间缺时区')
        return '用户原话时间', instant.isoformat(), matches[0]['宿主原话号']
    # 文件提交时间可能来自另一条规则；只采该条原行能唯一归属的原提交。
    need(base and raw, '待问用户：新增优先条文没有明确条文日期或可核回的原话时间')
    if item['file'].endswith('.json'):
        # JSON 叶按原指针和取值、表行按行号及整行内容核对；同文件其他数据的修改不重置时间。
        monitor = rules()['监控']
        parents = {row[0]: row[1:] for line in git('rev-list', '--parents', base).splitlines()
                   if (row := line.split())}
        by_blob = {}
        def present(rev):
            entry = git('ls-tree', '-z', rev, '--', item['file'], binary=True)
            if not entry:
                return False
            blob = entry.partition(b'\t')[0].split()[-1].decode('ascii')
            if blob not in by_blob:
                text = git('cat-file', 'blob', blob, binary=True).decode('utf-8-sig')
                source_items = monitored_file_items(item['file'], text, monitor)
                same = [i for i in source_items if i['section'] == item['section'] and i['fp'] == item['fp']]
                need(len(same) <= 1, '待问用户：同节 JSON 原条文在历史版本中不唯一')
                by_blob[blob] = bool(same and same[0]['id'] == item['id'])
            return by_blob[blob]

        need(base in parents and present(base), '待问用户：JSON 原条文与基准不符')
        pending, seen, origins = [base], set(), set()
        while pending:
            rev = pending.pop()
            if rev in seen:
                continue
            seen.add(rev)
            if not parents[rev]:
                header = git('cat-file', '-p', rev).partition('\n\n')[0]
                need(not re.search(r'^parent ', header, re.M), '待问用户：当前检出缺原始提交历史')
            preserved = [parent for parent in parents[rev] if present(parent)]
            if preserved:
                pending.extend(preserved)
            else:
                origins.add(rev)
        need(len(origins) == 1, '待问用户：JSON 原条文有不同的合并来源')
        commit = origins.pop()
        return '原提交时间', git('show', '-s', '--format=%cI', commit).strip(), commit
    source, lines = raw.splitlines(), item['text'].splitlines()
    indices = [i for i, line in enumerate(source) if line.strip() == lines[0].strip()
               and [s.strip() for s in source[i:i + len(lines)]] == [s.strip() for s in lines]]
    need(len(indices) == 1, '待问用户：原文不能唯一定位到原提交行')
    first = indices[0] + 1
    blame = git('blame', '--line-porcelain', '-L', f'{first},{first + len(lines) - 1}', base, '--', item['file'])
    commits = set(re.findall(r'^([0-9a-f]{40,64}) \d+ \d+(?: \d+)?$', blame, re.M))
    need(len(commits) == 1, '待问用户：原条文没有唯一可核的原提交时间')
    commit = commits.pop()
    return '原提交时间', git('show', '-s', '--format=%cI', commit).strip(), commit


def resolution_evidence(subject, candidate, old_id, new_id, base, items):
    import difflib
    need(re.fullmatch(r'[0-9a-f]{40,64}', base), '缺可核的原提交')
    git('merge-base', '--is-ancestor', base, 'HEAD')
    need(new_id in (subject['id'], candidate['id']) and old_id not in items, '修订的新旧编号与当前条目不符')
    edited, kept = (subject, candidate) if new_id == subject['id'] else (candidate, subject)
    monitor = rules()['监控']

    def previous(item):
        exists = git('ls-tree', '-z', base, '--', item['file'], binary=True)
        raw = git('show', base + ':' + item['file'], binary=True).decode('utf-8-sig') if exists else ''
        sect = [i for i in monitored_file_items(item['file'], raw, monitor) if i['section'] == item['section']] if exists else []
        return raw, sect

    def section(item):
        return [i for i in items.values() if (i['file'], i['section']) == (item['file'], item['section'])]

    def edits(before, after):
        return difflib.SequenceMatcher(None, [i['id'] for i in before], [i['id'] for i in after],
                                       autojunk=False).get_opcodes()

    raw, before = previous(edited)
    kept_raw, original = previous(kept)
    existing_winner = any(i['id'] == kept['id'] and i['fp'] == kept['fp'] for i in original)
    if not existing_winner:
        # 同一改块可以同时修订旧条、插入新条；不能冒用别条的替换当作“新增”。
        winner_section = section(kept)
        insertion = False
        for tag, a, b, c, d in edits(original, winner_section):
            block = [i['id'] for i in winner_section[c:d]]
            if kept['id'] in block and (tag == 'insert' or
                    (tag == 'replace' and d-c == b-a+1 and new_id in block and
                     old_id in [i['id'] for i in original[a:b]])):
                insertion = True
        need(insertion, '优先条文不是可核的原条文或本批独立新增条文')

    after = [i for i in section(edited) if existing_winner or i['id'] != kept['id']]
    matched = False
    for tag, a, b, c, d in edits(before, after):
        if tag == 'replace' and b-a == d-c:
            matched |= any(old['id'] == old_id and new['id'] == new_id
                           for old, new in zip(before[a:b], after[c:d]))
    need(matched, '旧编号与新编号不是同文件同节按原顺序的一对实际修订')
    old = next(i for i in before if i['id'] == old_id)
    need(old['fp'] != edited['fp'], '修订前后指纹相同')
    need(not obligation_conflicts(edited, kept), '修订后同一主体动作仍有明确相反的要求')
    skipped, tied = set(), []
    while True:
        old_time = conflict_source_date(old, base, raw, skipped)
        keep_time = conflict_source_date(kept, base if existing_winner else '', kept_raw if existing_winner else '', skipped)
        sources = {old_time[0], keep_time[0]}
        if '条文日期' in sources:
            def comparable(entry):
                return (_dt.date.fromisoformat(entry[1]) if entry[0] == '条文日期'
                        else _dt.datetime.fromisoformat(entry[1]).astimezone(BJ).date())
        else:
            def comparable(entry):
                return _dt.datetime.fromisoformat(entry[1])
        earlier, later = comparable(old_time), comparable(keep_time)
        if earlier != later:
            need(earlier < later, '待问用户：须保留有据可核的较新条文，不能反向修订')
            break
        tier = next((source for source in ('条文日期', '用户原话时间') if source in sources), None)
        need(tier, '待问用户：原提交时间仍相同，不能断定哪条优先')
        tied.append([list(old_time), list(keep_time)])
        skipped.add(tier)

    def identity(item):
        return {k:item[k] for k in ('id','file','section','fp')}

    result = dict(基准提交=base, 修改前=identity(old), 修改后=identity(edited), 优先条文=identity(kept),
                优先条来源='基准原文' if existing_winner else '本批新增', 旧条时间=list(old_time), 优先条时间=list(keep_time))
    if tied:
        result['同序依据'] = tied
    return result


def validate_resolution(subject, candidate_id, decision, items, base):
    need(candidate_id in items and candidate_id != subject['id'], '候选条目已变化，须重新确认')
    m = re.fullmatch(r'([0-9a-f]{6}-[0-9a-f]{16})\s*(?:→|->)\s*([0-9a-f]{6}-[0-9a-f]{16})[，,]\s*(.+)',
                     decision.get('说明', ''), flags=re.S)
    need(m and len(m[3].strip()) >= 4, '已改成一致须写“旧编号→新编号，改后如何一致”')
    return resolution_evidence(subject, items[candidate_id], m[1], m[2], base, items)


def cmd_confirm(a):
    sess_open = any(load_json(f).get('state') == 'open' for f in SESS.glob('第*天.json'))
    need(not sess_open, '课中不能确认对照：先运行“日结开始”，或在维护时确认')
    items = {x['id']: x for x in current_items(refresh=True)}
    rows = load_json(ADD / '对照确认.json', default={'items': []})
    req = next((row for row in append_requirements() if row['id']==a.id),None)
    if req:
        checks = requirement_checks(req)
        need(not a.delete and checks and a.by.strip(), '原要求事件须保留且有可执行落点与确认人')
        need(not a.checks or set(a.checks.split(','))==set(checks), '要求须确认当前实际执行的检查：'+'、'.join(checks))
        rows['items'].append(dict(id=a.id, 检查=checks, fp=evidence.digest(req), 复核='已确认', 确认人=a.by.strip(),
                                  原文=req['原话'], 宿主原话号=req['宿主原话号'], 取代=req.get('取代',''), 时间=now()))
        save_json(ADD/'对照确认.json',rows)
        print('已确认课堂要求 '+a.id+'：'+'、'.join(checks))
        return 0
    if a.id.startswith('SEC:'):
        rows['items'].append(dict(id=a.id, fp=section_fps()[a.id[4:]], 复核='已确认', 确认人=a.by, 时间=now()))
        save_json(ADD / '对照确认.json', rows)
        print('已确认节：' + a.id)
        return 0
    if a.delete:
        need(a.id not in items, '源文件里还有这条，不能删除')
        rows['items'].append(dict(id=a.id, 删除=True, 确认人=a.by, 时间=now()))
        save_json(ADD / '对照确认.json', rows)
        print('已清理：' + a.id)
        return 0
    need(a.id in items, '没有这个条目：' + a.id)
    it = items[a.id]
    old = previous_item(it, items)
    print('条目：' + it['file'] + '｜' + it['section'])
    if old:
        import difflib
        print('改动（旧→新）：' + old['id'] + ' → ' + it['id'])
        for l in difflib.unified_diff(old['text'].split('\n'), it['text'].split('\n'), lineterm='', n=1):
            print('  ' + l)
    else:
        print('原文：' + it['text'][:400])
    checks = [x for x in (a.checks or '').split(',') if x]
    need(checks, '须写 --检查（F、Q 编号或“流程”）')
    cands = conflict_candidates(it, checks)
    disp = {}
    candidate_ids = {c['id'] for c in cands}
    for d in (a.conflicts or []):
        m = re.match(r'^(\S+?)[=:：](不冲突|已改成一致|待问用户)[，,:：]?(.*)$', d)
        need(m, '冲突处置写成“编号=不冲突，理由”或“编号=已改成一致，改了哪里”')
        need(m[1] in candidate_ids and m[1] not in disp, '冲突处置编号不在候选中或重复：' + m[1])
        disp[m.group(1)] = dict(处置=m.group(2), 说明=m.group(3).strip())
    lack = [c['id'] for c in cands if c['id'] not in disp]
    if lack:
        print('候选冲突条目（须逐条处置，裁决依次看条文日期、用户原话时间、提交时间）：')
        for c in cands:
            print('  ' + c['id'] + '｜' + c['file'] + '｜' + c['text'][:80].replace('\n', ' '))
        raise GateError('还有 %d 条候选冲突没处置' % len(lack))
    need(not any(v['处置'] == '待问用户' for v in disp.values()), '有“待问用户”的冲突：先问用户，定了再确认')
    need(a.by.strip(), '须写确认人')
    for cid, v in disp.items():
        if v['处置'] == '已改成一致':
            v['修订凭据'] = validate_resolution(it, cid, v, items, git('rev-parse','HEAD').strip())
        else:
            need(len(v['说明']) >= 4, '每条处置须写理由')
            need(not obligation_conflicts(it, items[cid]), '同一主体动作有明确相反的要求，不能签不冲突')
    rows['items'].append(dict(id=a.id, file=it['file'], section=it['section'], fp=it['fp'], 原文=it['text'], 检查=checks,
                              理由=a.reason or '', 冲突处置=disp, 确认人=a.by, 时间=now(), 复核='已确认'))
    save_json(ADD / '对照确认.json', rows)
    print('已确认：' + a.id)
    return 0


def regression_source_path(name):
    return (isinstance(name, str) and bool(name) and not Path(name).is_absolute()
            and name not in (RUNTIME, CLASS_GATE) and '\0' not in name
            and all(part not in ('', '.', '..', '.git') for part in name.split('/')))


def regression_blob(commit, name):
    entry = git('--literal-pathspecs', 'ls-tree', '-z', commit, '--', name, binary=True)
    if entry.startswith((b'100644 blob ', b'100755 blob ')) and entry.count(b'\0') == 1:
        return git('show', commit + ':' + name, binary=True)
    return None


def regression_text_source(source, head='HEAD'):
    """逐字核回提交中定位的字段及片段，结果只用于内存核验。"""
    name = source.get('文件')
    commit, pointer = source.get('提交'), source.get('字段')
    start, end = source.get('起'), source.get('止')
    if (not regression_source_path(name) or not isinstance(commit, str)
            or not re.fullmatch(r'[a-f0-9]{40}', commit) or not isinstance(pointer, str)
            or pointer and (not pointer.startswith('/') or re.search(r'~(?:[^01]|$)', pointer))
            or type(start) is not int or type(end) is not int):
        return None
    try:
        if git('cat-file', '-t', commit, check=False).strip() != 'commit':
            return None
        git('merge-base', '--is-ancestor', commit, head)
        raw = regression_blob(commit, name)
        if raw is None:
            return None
        value = raw.decode('utf-8-sig')
        if pointer:
            value = json.loads(value, object_pairs_hook=regression_json_object)
            for token in pointer[1:].split('/'):
                key = token.replace('~1', '/').replace('~0', '~')
                if isinstance(value, list):
                    if not re.fullmatch(r'0|[1-9][0-9]*', key):
                        return None
                    value = value[int(key)]
                else:
                    value = value[key]
        if not isinstance(value, str) or not 0 <= start < end <= len(value):
            return None
        fragment = value[start:end]
        if sha_text(value) == source.get('字段SHA256') and sha_text(fragment) == source.get('片段SHA256'):
            return value, fragment
    except (GateError, ValueError, KeyError, IndexError, TypeError):
        pass
    return None


def sample_source_matches(source, body, student_answer=""):
    """保留既有出处的文字一致性及登记图文核验。"""
    if isinstance(source, str):
        return bool(source.strip())
    if not isinstance(source, dict) or not regression_source_path(source.get('文件')):
        return False
    name = source['文件']
    if '图片SHA256' in source:
        path = ROOT / name
        committed = head_bytes(name)
        return (name in [ref for _, ref, _ in images(body)] and figure_registry(registry()).get(name) == source['图片SHA256']
                and committed is not None and sha_bytes(committed) == source['图片SHA256'] and path.is_file()
                and not path.is_symlink() and path.resolve().is_relative_to(ROOT) and sha_file(path) == source['图片SHA256'])
    located = regression_text_source(source)
    return bool(located and (located[1] in body or located[1] in student_answer))


def regression_located_source(source, head='HEAD'):
    return (regression_text_source(source, head)
            if isinstance(source, dict) and source.keys() == REGRESSION_TEXT_KEYS else None)


def regression_strings(value, path=()):
    """扫描全部字符串值以及不在闸门固定位置的字典键。"""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        fixed = REGRESSION_FIXED_FIELDS.get(path, ())
        for key, item in value.items():
            if key not in fixed:
                yield key
            yield from regression_strings(item, (*path, key))
    elif isinstance(value, list):
        for item in value:
            yield from regression_strings(item, (*path, None))


def regression_json_object(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), '回归样例含重复字段')
    return obj


def regression_saved_sessions(head):
    """沿原保存对账读各日已提交会话。只在内存保留原件。"""
    folder = rel(SESS)
    receipt = rel(ADD / '对账回执.json')
    names = git_paths('ls-tree', '-r', '--name-only', '-z', head, '--', folder)
    for path in sorted(names):
        match = re.fullmatch(re.escape(folder) + r'/第([0-9]+)天\.json', path)
        if not match or int(match[1]) < 1 or rel(session_path(int(match[1]))) != path:
            continue
        raw = regression_blob(head, path)
        commit = git('log', '-1', '--first-parent', '--format=%H', head, '--', path).strip()
        parents = git('rev-list', '--parents', '-n', '1', commit).split()
        need(raw is not None and len(parents) == 2, '学生会话缺原保存提交')
        previous = regression_blob(parents[1], receipt)
        current = regression_blob(commit, receipt)
        need(current, '学生会话缺原保存对账')
        old = json.loads(previous or b'{"items":[]}', object_pairs_hook=regression_json_object)['items']
        new = json.loads(current, object_pairs_hook=regression_json_object)['items']
        added = new[len(old):]
        need(new[:len(old)] == old and len(added) == 1 and added[0].get('父提交') == parents[1]
             and added[0].get('文件', {}).get(path) == sha_bytes(raw), '学生会话与原保存对账不符')
        day = int(match[1])
        session = checked_session_day(json.loads(raw, object_pairs_hook=regression_json_object), day)
        before = regression_blob(parents[1], path)
        if before is not None:
            older = checked_session_day(json.loads(before, object_pairs_hook=regression_json_object), day)
            for key in ('过程记录', 'releases', '投递回执', '接管回执'):
                original = older.get(key, [])
                need(isinstance(original, list) and session.get(key, [])[:len(original)] == original,
                     '原保存会话中的学生记录、放行或投递证据已改变')
        yield path, session


def regression_student_scope(binding, day, questions):
    keys = ('studentMessageId', 'activityId', 'stage', 'attemptId')
    need(binding.get('day') == day and type(binding['day']) is int
         and all(isinstance(binding.get(k), str) and binding[k].strip() for k in keys), '学生事件归属不完整')
    question = binding['question']
    stages, payload, message_id = questions.get(question.get('key'), ((), None, None))
    need(binding['stage'] in stages and message_id is not None and question.get('messageId') == message_id
         and payload is not None and question.get('payloadSHA256') == payload, '学生事件与原投递题不符')
    return (day, *(binding[k] for k in keys))


def regression_student_texts(head):
    """从原过程记录和原收稿获取可核学生文字、身份与明确定位。"""
    sessions = sorted(regression_saved_sessions(head), key=lambda row: row[1]['day'])
    texts, locations, questions, drafts = {}, {}, {}, None

    def remember(scope, text, path, pointer):
        if not text.strip():
            return
        digest = sha_text(text)
        need(texts.setdefault(scope, text) == text, '同一学生事件的已存原文字节不一致')
        if path:
            key = (path, pointer, digest)
            locations.setdefault(key, set()).add(scope)

    for path, sess in sessions:
        day = sess['day']
        releases = sess['releases']
        processes = progress_rows(sess, sess)
        if not processes and not any(r.get('收稿凭据') for r in releases):
            # 仍保留可供后续日期的原放行。
            if not any(r.get('类型') in ('净题', '接手题') or r.get('接手题绑定') for r in releases):
                continue
        for record, ack in zip(releases, existing_delivery_receipts(sess)):
            stages = question_release_stages(record)
            if stages:
                questions['release:%d:%d' % (day, record['M'])] = (stages, record['投递SHA256'], ack['messageId'])
            proof = record.get('收稿凭据')
            if proof is None:
                continue
            original = RECEIPT_PATTERN.fullmatch(record.get('收稿', ''))
            need(original and record.get('类型') == '事务' and record.get('day') == day, '学生收稿缺原放行身份')
            binding, attachments = received_student_binding(proof, original, record, questions)
            scope = regression_student_scope(binding, day, questions)
            name = original[2]
            if original[1] == '文字' and name:
                need(regression_source_path(name) and name.startswith('手机课堂记录/'), '学生文字原件路径不符')
                data = regression_blob(head, name)
                need(data is not None and sha_bytes(data) == original[3], '学生文字原件字节无法核回')
                message = student_message_bytes(dict(messageId=binding['studentMessageId'],
                                                     text=data.decode('utf-8'), attachmentRefs=attachments))
                need(evidence.digest(message) == proof.get('messageSHA256'), '学生文字与实际事件指纹不符')
                remember(scope, message['text'], name, '')
                continue
            if drafts is None:
                drafts = {}
                data = regression_blob(head, RUNTIME)
                submission_index(json.loads(data, object_pairs_hook=regression_json_object) if data else {}, drafts=drafts)
            identity = received_frozen_identity(proof, original, record, drafts, questions)
            if identity is not None:
                remember(scope, student_message_bytes(drafts[identity]['studentMessage'])['text'], None, '')
        for index, row in enumerate(processes):
            binding, request = row['binding'], row['request']
            scope = regression_student_scope(binding, day, questions)
            message, intent = request['studentMessage'], request['intentReview']
            text = message['text']
            observed = _dt.datetime.fromisoformat(row['观察UTC'])
            need(request.get('action') == 'recordProgress' and request.get('activityId') == binding['activityId']
                 and request.get('stageId') == binding['stage'] and row.get('登记端') in ('GPT', 'Claude')
                 and observed.utcoffset() == _dt.timedelta(0)
                 and re.fullmatch(r'[0-9a-f]{64}', row.get('本端核验', ''))
                 and message.get('role', 'student') == 'student' and isinstance(text, str)
                 and message.get('messageId') == intent.get('sourceMessageId') == binding['studentMessageId']
                 and intent.get('intent') in ('draft', 'help', 'critique') and intent.get('purpose') != 'reading-check'
                 and request['progress'].get('actualSnapshot') == (text or message.get('attachmentRefs'))
                 and request['progress'].get('draftVersionId') == evidence.digest(binding), '学生过程原件与保存身份不符')
            remember(scope, text, path, '/过程记录/%d/request/studentMessage/text' % index)
    return set(texts.values()), locations


SYNTHETIC_VERDICTS = ('F20-命中-v1', 'F20-错引-v1')


def synthetic_regression(recipe):
    """由既有规则程序和有界整数独立生成整条样例；不读作者文本或课堂流水。"""
    if not isinstance(recipe, dict) or recipe.keys() != {'模板', '序号'}:
        return None
    model, serial = recipe['模板'], recipe['序号']
    if model not in SYNTHETIC_VERDICTS or type(serial) is not int or not 1 <= serial <= 9999:
        return None
    token = ('青筹', '橙筹', '紫筹', '灰筹')[(serial - 1) % 4]
    statement = '%s置入甲盒' % token
    quote = statement if model == SYNTHETIC_VERDICTS[0] else '%s置入乙盒' % token
    draft = '---\n类型：纯判定\n学生原答文字：虚拟记录%d。先将%s。\n---\n【核答】\n①〈%s〉：对' % (serial, statement, quote)
    return {'id': '%s-%04d' % (model, serial), '草稿': draft,
            '期望': '过' if model == SYNTHETIC_VERDICTS[0] else '拦 F20', '合成依据': recipe}


# 这些是本程序自带的合成素材。只接受完整语句，申请人不能逐字拼写新的正文。
# 后续样例也可取任意一个已经沿本链验过的合成样例的整段正文。
SYNTHETIC_SENTENCES = (
    '请读题并圈出给定的条件。',
    '先标出横轴和纵轴各自表示的量。',
    '另设甲店库存为{n}盒，每盒装三枚蓝筹。请写出蓝筹的总数。',
    '乙店每增加一盒，记录表上就多记三枚。请用这个关系核对结果。',
    r'把每盒的份额记成 $\frac1{d}$，再核对分母。',
    '先分别记下期初库存和期末库存，再从后者减去前者。',
)
T6_SYNTHETIC = dict(id='T6-冷读词仅取此前真实自述',
                    草稿='---\n类型：讲解\n天：1\n阶段：模拟冷读阶段\n---\n请读题并圈出给定的条件。',
                    忘词自述='我忘了预算线的意思', 期望='重启前自述按时间入包，未知与其他路线私注不作遗忘')


def composed_regression(recipe, admitted):
    """用整段素材、整数以及既有规则编号复算。前项引用只指已验的合成项。"""
    if recipe.keys() != {'构造', '类型', '序号', '正文', '检验'} or recipe['构造'] != '整段组合-v1':
        return None
    kind, serial = recipe['类型'], recipe['序号']
    if kind not in SEALED_TYPES + ONSPOT_TYPES or type(serial) is not int or not 1 <= serial <= 9999:
        return None
    parts, check = recipe['正文'], recipe['检验']
    if not isinstance(parts, list) or not 1 <= len(parts) <= 24 or not isinstance(check, dict) or len(check) != 1:
        return None
    lines = []
    for part in parts:
        if type(part) is int and 1 <= part <= len(SYNTHETIC_SENTENCES):
            lines.append(SYNTHETIC_SENTENCES[part - 1].replace('{n}', str(serial)).replace('{d}', '{%d}' % (serial + 1)))
        elif isinstance(part, dict) and part.keys() == {'前项正文'} and isinstance(part['前项正文'], str):
            earlier = admitted.get(part['前项正文'])
            if not earlier:
                return None
            lines.append(parse_draft(earlier['草稿'])[1])
        else:
            return None
    if sum(map(len, lines)) > 60000:
        return None
    mode, ref = next(iter(check.items()))
    extras = {}
    if mode == '机械' and isinstance(ref, str) and re.fullmatch(r'F[0-9]{2,3}', ref):
        expected = '拦 ' + ref
    elif mode == '通过' and ref is True:
        expected = '过'
    elif mode in ('必问', '待程序化') and isinstance(ref, str) and re.fullmatch(r'Q-[A-Za-z0-9][A-Za-z0-9_-]{0,63}', ref):
        expected = '审查必问 ' + ref if mode == '必问' else '待程序化'
        extras['审查落点'] = ref
        if mode == '待程序化':
            extras['七项指令'] = 'R-' + str(serial)
    else:
        return None
    raw = '---\n类型：%s\n天：1\n---\n%s' % (kind, '\n'.join(lines))
    return dict(id='合成-' + evidence.digest(recipe)[:24], 草稿=raw, 期望=expected, **extras)


REGRESSION_SIGNATURE_DOMAIN = '831-independent-synthesis-v1'


def regression_issued_original(sample, at, installation=None):
    """授课者只能提交公开原件。发行权只由既有受保护装入树中的明确授权给出。"""
    proof = sample.get('合成依据')
    if (not isinstance(proof, dict) or proof.keys() != {'独立发行', '生成输入', '当时提交', '签名'} or
            not isinstance(proof['独立发行'], str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,47}', proof['独立发行']) or
            not isinstance(proof['当时提交'], str) or not re.fullmatch(r'[0-9a-f]{40}', proof['当时提交']) or
            not isinstance(proof['签名'], str) or len(proof['签名']) > 4096):
        return False
    spec = proof['生成输入']
    if (not isinstance(spec, dict) or spec.keys() != {'规则', '序号'}
            or not isinstance(spec['规则'], str) or not re.fullmatch(r'(?:[FT][0-9]{1,3}|Q-[A-Za-z0-9][A-Za-z0-9_-]{0,63})', spec['规则'])
            or type(spec['序号']) is not int or not 1 <= spec['序号'] <= 9999):
        return False
    payload = {k: v for k, v in sample.items() if k not in {'合成依据', '日', '来源'}}
    if not {'id', '草稿', '期望'} <= payload.keys() or payload.keys() - REGRESSION_PAYLOAD_KEYS:
        return False
    try:
        install = (installation or checked_installation)()
        git('merge-base', '--is-ancestor', install, proof['当时提交'])
        git('merge-base', '--is-ancestor', proof['当时提交'], at)
        raw = regression_blob(install, '发送闸门/规则.json')
        authorized = json.loads(raw, object_pairs_hook=regression_json_object).get('独立合成发行', {})
        entry = authorized.get(proof['独立发行'])
        if (not isinstance(entry, dict) or entry.keys() != {'职责', '公钥'}
                or entry['职责'] != REGRESSION_SIGNATURE_DOMAIN or not isinstance(entry['公钥'], str)
                or not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/]{68}', entry['公钥'])):
            return False
        # 命名空间、课程、原装入、独立发行者、输入和所有执行字段均由原作者的独立发行凭证绑定。
        message = dict(用途=REGRESSION_SIGNATURE_DOMAIN, 仓库='aren3509-gif/831', 装入=install,
                       独立发行=proof['独立发行'], 当时提交=proof['当时提交'], 生成输入=spec, 样例=payload)
        signature = base64.b64decode(proof['签名'], validate=True)
        with tempfile.TemporaryDirectory(prefix='831-verify-synthetic-') as directory:
            allowed, sig = Path(directory)/'authorized', Path(directory)/'signature'
            allowed.write_text(proof['独立发行'] + ' ' + entry['公钥'] + '\n', encoding='ascii')
            sig.write_bytes(signature)
            result = subprocess.run(['/usr/bin/ssh-keygen', '-Y', 'verify', '-f', str(allowed),
                                     '-I', proof['独立发行'], '-n', REGRESSION_SIGNATURE_DOMAIN, '-s', str(sig)],
                                    input=evidence.encoded(message), capture_output=True, timeout=5)
        return result.returncode == 0
    except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired):
        return False


def generated_payload(recipe, admitted):
    if not isinstance(recipe, dict):
        return None
    if '模板' in recipe:
        row = synthetic_regression(recipe)
        return {k: v for k, v in row.items() if k != '合成依据'} if row else None
    if recipe == {'构造': '冷读忘词原夹具-v1'}:
        return T6_SYNTHETIC.copy()
    return composed_regression(recipe, admitted)


def regression_is_generated(sample, admitted=None, at='HEAD', installation=None):
    proof = sample.get('合成依据')
    if not isinstance(proof, dict):
        return False
    metadata = {'日', '来源', '合成依据'}
    if '日' in sample:
        day, target = sample['日'], sample.get('审查落点')
        if (type(day) is not int or day < 1 or '来源' not in sample or not isinstance(target, str)
                or not re.fullmatch(r'Q-[A-Za-z0-9][A-Za-z0-9_-]{0,63}', target)):
            return False
    if '独立发行' in proof:
        return regression_issued_original(sample, at, installation)
    generated = generated_payload(proof, admitted or {})
    if generated is None:
        return False
    if '日' in sample and '审查落点' not in generated:
        metadata.add('审查落点')
    return evidence.encoded({k: v for k, v in sample.items() if k not in metadata}) == evidence.encoded(generated)


SYNTHETIC_HELP = """配方示例
  {"构造":"整段组合-v1","类型":"讲解","序号":7,"正文":[2,3],"检验":{"必问":"Q-B-B"}}
  正文可取完整素材编号，或 {"前项正文":"已验合成样例编号"}。
  检验可用 {"机械":"F29"}、{"通过":true}、{"必问":"Q-..."} 或 {"待程序化":"Q-..."}。
  待程序化另在日报中按生成的 R-序号 绑定七项指令。
  日结在追加数据中补日、当日具体审查项与原件定位，沿自检、日结、保存入口核回。
可选签发原件
  只接受原受保护装入的规则.json 中明确授权的独立发行者。现场公钥及私签日期无授时权。
  来源缺少时仍可使用可复算配方。签名格式见 regression_issued_original。"""


def cmd_synthetic_sample(a):
    if a.issued:
        need(a.recipe is None and a.template is None and a.serial is None, '一次只核一种来源')
        item = json.loads(Path(a.issued).read_bytes(), object_pairs_hook=regression_json_object)
        need(isinstance(item, dict) and regression_issued_original(item, 'HEAD'), '独立合成发行原件未获原装入授权或签名不符')
    elif a.recipe:
        need(a.template is None and a.serial is None, '配方和模板序号须选一种')
        recipe = json.loads(Path(a.recipe).read_bytes(), object_pairs_hook=regression_json_object)
        admitted = {row['id']: row for _, row, _, issue in checked_regression_samples()
                    if not issue and '合成依据' in row}
        payload = generated_payload(recipe, admitted)
        need(payload, '合成配方或已验前项无效')
        item = dict(payload, 合成依据=recipe)
    else:
        item = synthetic_regression({'模板': a.template, '序号': a.serial})
        need(item is not None, '合成模板或序号无效，序号范围为 1 至 9999')
    checked = checked_regression_samples(candidate=item)
    need(any(not issue and evidence.encoded(row) == evidence.encoded(item) for _, row, _, issue in checked),
         '该样例未通过原件与原话核验')
    print(json.dumps(item, ensure_ascii=False, indent=2))
    return 0


def replay_final_receipt(record, day):
    proof = record['收稿凭据']
    binding = proof['binding']
    replay = native_ok(record['端'], 'read-student-submission', binding)
    original = replay.get('studentMessage')
    review = replay.get('intentReview')
    need(isinstance(original, dict), '收稿缺原宿主学生消息')
    message = student_message_bytes(original)
    need(replay.get('readOnly') is True and replay.get('binding') == binding
         and binding.get('day') == day and message['messageId'] == binding['studentMessageId']
         and evidence.digest(message) == proof['messageSHA256'] and isinstance(review, dict)
         and review.get('intent') == proof['intent'] == 'final' and evidence.digest(review) == proof['intentReviewSHA256'],
         '同批收稿与原宿主事件不符')
    return message, replay.get('observedAtUTC')


def regression_pending_words():
    """同次保存的新原话也先拦。只从原过程准入或原宿主收稿读文字，不用其作已提交定位。"""
    words = set()
    folder = rel(SESS)
    for name in changed_vs_head([folder]):
        day = re.fullmatch(re.escape(folder) + r'/第([0-9]+)天\.json', name)
        if not day or rel(session_path(int(day[1]))) != name or not (ROOT / name).is_file():
            continue
        pending = checked_session_day(load_json(ROOT / name), int(day[1]))
        saved = head_json(name, default={'releases': [], '过程记录': []})
        for row in progress_rows(pending, saved)[len(saved.get('过程记录', [])):]:
            words.add(row['request']['studentMessage']['text'].rstrip('\r\n'))
        releases = pending.get('releases', [])
        old = saved.get('releases', [])
        need(releases[:len(old)] == old, '同批收稿放行与保存历史不符')
        for record in releases[len(old):]:
            proof = record.get('收稿凭据')
            if proof is None:
                continue
            message, _ = replay_final_receipt(record, pending['day'])
            words.add(message['text'].rstrip('\r\n'))
    return words - {''}


def regression_admissions(head, name, history, suite):
    """以 Git 第一父链上的首次纳入确定顺序。自填日号、提交日期没有授时权。"""
    saved = history
    groups = []
    changes = git('log', '--first-parent', '--reverse', '--format=%H',
                  REGRESSION_BASE + '..' + head, '--', name).splitlines()
    for commit in changes:
        data = regression_blob(commit, name)
        need(data is not None, '回归样例历史中缺文件')
        rows = json.loads(data, object_pairs_hook=regression_json_object)['items']
        need(isinstance(rows, list) and evidence.encoded(rows[:len(saved)]) == evidence.encoded(saved),
             '固定基线回归样例只许按原顺序保留并继续追加')
        if len(rows) > len(saved):
            groups.append((len(saved), len(rows), commit, False))
        saved = rows
    need(evidence.encoded(suite[:len(saved)]) == evidence.encoded(saved),
         '固定基线回归样例只许按原顺序保留并继续追加')
    if len(suite) > len(saved):
        groups.append((len(saved), len(suite), head, True))
    return groups


def regression_quote_context(head, rows, originals, baseline_words):
    words = set(baseline_words)
    try:
        recorded, locations = regression_student_texts(head)
    except (GateError, evidence.EvidenceError, OSError, ValueError, TypeError, KeyError, AttributeError):
        raise GateError('学生原流水的保存、事件身份或文字无法核回') from None
    words.update(word.rstrip('\r\n') for word in recorded if word.rstrip('\r\n'))
    source_rows = []
    for sample in rows:
        source = sample.get('来源') if isinstance(sample, dict) else None
        identity = ()
        if isinstance(source, dict) and source.keys() == REGRESSION_TEXT_KEYS:
            identity = tuple(source[k] for k in ('文件', '字段', '字段SHA256'))
            if not all(isinstance(part, str) for part in identity):
                identity = ()
        scopes = locations.get(identity, ())
        historical = bool(identity and identity[0] in REGRESSION_STUDENT_FILES and not identity[1])
        located = regression_located_source(source, head) if historical or scopes else None
        historical = bool(historical and located and located[0] in originals)
        if located and (historical or scopes):
            words.add(located[1])
        day = sample.get('日') if isinstance(sample, dict) else None
        valid_day = day is None or type(day) is int and day >= 1
        source_rows.append(bool(located and valid_day and
                                (historical and day in (None, 1)
                                 or any(day is None or scope[0] == day for scope in scopes))))
    return words, source_rows


def regression_suite(candidate=None):
    """核原件和合成出处，并保留首次纳入的规则时点供执行使用。"""
    name = '发送闸门/追加/回归样例.json'
    try:
        head = git('rev-parse', 'HEAD').strip()
        git('merge-base', '--is-ancestor', REGRESSION_BASE, head)
        history = json.loads(git('show', REGRESSION_BASE + ':' + name, binary=True).decode('utf-8-sig'))['items']
        raw = (ADD / '回归样例.json').read_text(encoding='utf-8-sig')
        document = json.loads(raw, object_pairs_hook=regression_json_object)
        need(isinstance(document, dict) and document.keys() == {'items'}, '回归样例仅接受条目列表')
        suite = document['items']
        originals = {git('show', REGRESSION_BASE + ':' + path, binary=True).decode('utf-8-sig')
                     for path in REGRESSION_STUDENT_FILES}
    except (GateError, OSError, ValueError, TypeError, KeyError):
        raise GateError('回归样例或固定原流水基线无法核回') from None
    need(isinstance(suite, list), '固定基线回归样例只许按原顺序保留并继续追加')
    if candidate is not None and not any(evidence.encoded(row) == evidence.encoded(candidate) for row in suite):
        suite = [*suite, candidate]
    baseline_words = {text.rstrip('\r\n') for text in originals}
    need(all(baseline_words), '固定学生原流水缺文字')
    for number in REGRESSION_RETAINED_QUOTES:
        located = regression_located_source(history[number - 1]['来源'], head)
        need(located and located[0] in originals, '固定旧回归的学生原流水定位无法核回')
        baseline_words.add(located[1])
    groups = regression_admissions(head, name, history, suite)
    contexts = {}
    # 即使没有追加也验当前会话保存链。当前的后发文字不回灌更早批次。
    current = regression_quote_context(head, suite[len(history):], originals, baseline_words)
    for start, end, commit, pending in groups:
        context = (current if commit == head and end == len(suite) else
                   regression_quote_context(commit, suite[len(history):end], originals, baseline_words))
        words, locations = context
        if pending:
            try:
                words = words | regression_pending_words()
            except (GateError, evidence.EvidenceError, OSError, ValueError, TypeError, KeyError, AttributeError):
                raise GateError('同次保存的学生原事件无法核回') from None
        for index in range(start, end):
            contexts[index] = words, locations[index - len(history)], commit, pending
    checked = []
    from functools import cache
    installation = cache(checked_installation)
    seen_ids = {row['id'] for row in history}
    admitted = {}
    for index, sample in enumerate(suite):
        if index + 1 in REGRESSION_RETAINED_QUOTES:
            # 固定基线已逐项验过相同位置和内容。旧项只保历史，不进排版、审查或规则判断。
            continue
        old = index < len(history)
        if old:
            words, revision = baseline_words, REGRESSION_BASE
            located = False
        else:
            words, located, commit, pending = contexts[index]
            revision = None if pending else commit
        rule_scope = revision, sample.get('日') if located else None
        number = index + 1
        if any(word in value for value in regression_strings(sample) for word in words):
            checked.append((number, sample, None, '含已核实的学生原话或定位片段', rule_scope))
            continue
        if (not isinstance(sample, dict)
                or any(not isinstance(sample.get(key), str) or not sample[key].strip()
                       for key in ('id', '期望', '草稿'))):
            checked.append((number, sample, None, '缺有效回归编号、期望或草稿', rule_scope))
            continue
        try:
            header, body = parse_draft(sample['草稿'])
        except GateError:
            checked.append((number, sample, None, '教师头或正文结构无效', rule_scope))
            continue
        problem = ''
        if not old:
            source = sample.get('来源')
            image_ok = (isinstance(source, dict) and source.keys() == REGRESSION_IMAGE_KEYS
                        and sample_source_matches(source, body, header.get('学生原答文字', '')))
            if ('来源' in sample or '日' in sample) and not (located or image_ok):
                problem = '课堂原件的提交、位置或指纹无法核回'
            elif not regression_is_generated(sample, admitted, commit, installation):
                problem = '新增回归缺覆盖整条样例的独立合成依据，暂不执行'
            elif sample['id'] in seen_ids:
                problem = '新增回归编号重复'
            if not problem:
                admitted[sample['id']] = sample
            seen_ids.add(sample['id'])
        checked.append((number, sample, (header, body), problem, rule_scope))
    return checked


def checked_regression_samples(candidate=None):
    return [row[:4] for row in regression_suite(candidate)]


def cold_round_regression(sample):
    """在隔离目录模拟同段收件、改稿留下历史及改回原字节。"""
    import shutil
    from itertools import permutations
    from unittest.mock import patch

    pilot_dir = ROOT / '交接/Claude施工/试点'
    pilot = load_json(pilot_dir / '002-讲解.冷读-cold0001.json')
    pilot_packet = load_json(pilot_dir / '002-讲解.冷读包.json')
    with tempfile.TemporaryDirectory(prefix='831-cold-round-') as directory:
        root = Path(directory)
        (root / '发送闸门').mkdir()
        for module_name in ('分角色派工.py', '主控指令.py'):
            shutil.copyfile(G / module_name, root / '发送闸门' / module_name)
        folder, archive = root / '备课/第01天', root / '交接/Claude施工'
        folder.mkdir(parents=True)
        archive.mkdir(parents=True)
        drafts = [folder / ('%03d-讲解.md' % i) for i in (1, 2, 3)]
        first, second = sample['草稿'], sample['同段冷读草稿']
        for draft, raw in zip(drafts, (first, second, first)):
            draft.write_text(raw, encoding='utf-8')
        prerequisite = folder / '000-先修.md'
        different_stage = first.replace('模拟冷读阶段', '另一阶段')
        prerequisite.write_text(different_stage, encoding='utf-8')
        (folder / '000-间隔.md').write_text(different_stage, encoding='utf-8')

        def packets(base=root):
            with patch.dict(globals(), ROOT=base, PREP=base / '备课'):
                rows = [read_draft(base / p.relative_to(root)) for p in drafts]
                return [cold_packet_for(p, raw, body, head) for p, raw, head, body in rows]

        def receipt(packet, reader, session=None):
            bindings = {key: packet[key] for key in ('天', '阶段', '草稿SHA256', '冷读轮')}
            return dict(bindings, 冷读包SHA256=cold.digest(packet), 冷读者=reader, 冷读会话=session or reader + '-run',
                        逐句=[dict(原句=line, 学生此时='我知道这句话要我留意什么') for line in packet['正文'].splitlines()],
                        最早断点='', 必须改=[], 可改=[], 结论='过')

        def put(path, row):
            path.write_text(json.dumps(row, ensure_ascii=False), encoding='utf-8')

        def issues(index, formal=(), base=root):
            rows = []
            for i, review in enumerate(formal):
                name = '试审%d.json' % i
                put(base / name, review)
                rows.append(dict(review, file=name))
            with patch.dict(globals(), ROOT=base, PREP=base / '备课'):
                p, raw, head, body = read_draft(base / drafts[index].relative_to(root))
                return '；'.join(cold_read_check(p, raw, body, head, rows))

        legacy = receipt(packets()[0], 'legacy-reader')
        del legacy['冷读轮']
        source_item = dict(file=drafts[0].name, stage=legacy['阶段'], draft=legacy['草稿SHA256'])
        put(folder / '001-讲解.冷读-legacy.json', legacy)
        put(archive / '旧的另一阶段.冷读-legacy.json', dict(legacy, 阶段='另一阶段', 冷读者='other-stage'))
        initial = packets()
        if initial[0]['冷读轮'] != initial[1]['冷读轮'] or initial[0]['前轮冷读者'] != ['legacy-reader', 'legacy-reader-run']:
            return '整段轮次未共用或旧格式历史归类错误'
        for order in permutations(range(len(drafts))):
            for index in order:
                path = folder / (drafts[index].stem + '.冷读-first.json')
                put(path, receipt(initial[index], 'first-reader'))
                if packets() != initial or issues(index):
                    return '同轮逐份写入使已生成的冷读包漂移或不能通过：' + issues(index)
            if order != (2, 1, 0):
                for path in folder.glob('*.冷读-first.json'):
                    path.unlink()
        for field in ('审查者', '审查会话', '宿主审查号', 'principal', 'runId'):
            if '写稿人' not in issues(0, [{'principal': 'independent'}, {field: 'first-reader-run'}]):
                return '正式审查身份重合未被拦截：' + field

        with tempfile.TemporaryDirectory(prefix='831-cold-tracked-') as tracked:
            target = Path(tracked) / '检出'
            shutil.copytree(root, target)
            copied_day = target / folder.relative_to(root)
            copied_archive = target / archive.relative_to(root)
            first_files = sorted(copied_day.glob('*.冷读-first.json'))
            dropped = copied_archive / '原读者.冷读-legacy.json'
            source = copied_day / '备课来源.json'
            missing_day = copied_archive / '001-讲解.冷读-缺天原回执.json'
            put(source, dict(day=1, items=[source_item]))
            put(dropped, dict(legacy, 冷读者='archive-reader'))
            put(missing_day, dict(legacy, 天='', 冷读者='source-tracked-reader'))
            put(copied_archive / '另一日.冷读-legacy.json', dict(legacy, 天='2', 冷读者='other-day'))
            for path in first_files:
                path.unlink()
            tracked_initial = packets(target)
            for path, packet in zip(first_files, tracked_initial):
                put(path, receipt(packet, 'first-reader'))
            with patch.dict(globals(), ROOT=target):
                git('init', '-q')
                git('config', 'user.name', '831 回归')
                git('config', 'user.email', 'test@example.invalid')
                git('-c', 'commit.gpgsign=false', 'commit', '--allow-empty', '-qm', '试装基线')
            if packets(target) != tracked_initial or issues(0, base=target):
                return '试装中未跟踪的冷读前轮或本轮回执不能使用'
            with patch.dict(globals(), ROOT=target):
                git('add', '--', '备课', '交接/Claude施工')
                git('-c', 'commit.gpgsign=false', 'commit', '-qm', '首轮回执')
            if (packets(target) != tracked_initial or issues(0, base=target)
                    or not {'archive-reader', 'source-tracked-reader'} <= set(tracked_initial[0]['前轮冷读者'])
                    or 'other-day' in tracked_initial[0]['前轮冷读者']):
                return '原字节未改的已提交回执不能通过或归入另一日'
            moved_receipt = copied_archive / first_files[0].name
            first_files[0].rename(moved_receipt)
            if packets(target) != tracked_initial or '现有 0 份' not in issues(0, base=target):
                return '归档原件改变同轮包或替代了现场应收的当轮回执'
            changed = copied_day / drafts[1].name
            changed.write_text(second.replace('写下', '记录'), encoding='utf-8')
            tracked_amended = packets(target)
            moved_receipt.unlink()
            first_files[1].unlink()
            put(first_files[2], dict(receipt(tracked_initial[2], '替换后的名字'), 阶段='另一阶段'))
            dropped.unlink()
            original_missing_day = missing_day.read_bytes()
            missing_day.unlink()
            source.unlink()
            if packets(target) != tracked_amended:
                return '删除或改写已提交回执后，冷读轮次或前轮身份丢失'
            replacement = copied_day / '001-讲解.冷读-new.json'
            for reader, session in [('first-reader', None), ('someone-else', 'first-reader-run'),
                                    ('archive-reader', None), ('source-tracked-reader', None)]:
                put(replacement, receipt(tracked_amended[0], reader, session))
                if '前轮已读过' not in issues(0, base=target):
                    return '删改已提交历史后仍能复用前轮冷读者或会话'
            put(replacement, receipt(tracked_amended[0], 'new-tracked-reader'))
            if issues(0, base=target) or packets(target) != tracked_amended:
                return '补回已提交历史后，当前新读者的同轮回执不能通过或轮次变化'
            foreign_day = copied_day.with_name('第02天')
            foreign_day.mkdir()
            put(foreign_day / '备课来源.json', dict(day=2, items=[source_item]))
            missing_day.with_name('001-讲解.冷读-迁移.json').write_bytes(original_missing_day)
            foreign = foreign_day / drafts[0].name
            foreign.write_text(first.replace('天：1\n', '天：2\n', 1), encoding='utf-8')
            with patch.dict(globals(), ROOT=target, PREP=copied_day.parent):
                path, raw, header, body = read_draft(foreign)
                readers = cold_packet_for(path, raw, body, header)['前轮冷读者']
            if 'other-day' not in readers or 'source-tracked-reader' in readers:
                return '精确迁移的缺天回执被现场来源改归到另一日'

            root_draft = target / '第01天' / drafts[0].name
            root_draft.parent.mkdir()
            root_draft.write_text(first, encoding='utf-8')
            sibling_receipt = target / '隔壁稿/002-讲解.冷读-前轮.json'
            sibling_receipt.parent.mkdir()
            put(sibling_receipt, receipt(tracked_initial[1], 'sibling-reader'))
            with patch.dict(globals(), ROOT=target, PREP=copied_day.parent):
                path, raw, header, body = read_draft(root_draft)
                before = cold_packet_for(path, raw, body, header)
                git('add', '--', '第01天', '隔壁稿')
                git('-c', 'commit.gpgsign=false', 'commit', '-qm', '根目录同段前轮回执')
                sibling_receipt.unlink()
                after = cold_packet_for(path, raw, body, header)
            if before != after or 'sibling-reader-run' not in after['前轮冷读者']:
                return '根目录同段的隔壁稿回执删除后，丢失已提交的冷读轮次或会话'

        drafts[1].write_text(second.replace('写下', '记录'), encoding='utf-8')
        amended = packets()
        if amended[0]['草稿SHA256'] != initial[0]['草稿SHA256'] or amended[1]['草稿SHA256'] == initial[1]['草稿SHA256']:
            return '仅改一条的样例失去预设'
        if amended[0]['冷读轮'] == initial[0]['冷读轮'] or '现有 0 份' not in issues(0):
            return '同段改一条后，未改字节的另一条旧回执仍然有效'
        new_path = folder / '001-讲解.冷读-second.json'
        for reader, session in [('first-reader（子代理）', None), ('different-reader', 'first-reader-run 会话'),
                                ('legacy-reader', None)]:
            put(new_path, receipt(amended[0], reader, session))
            if '前轮已读过' not in issues(0):
                return '改稿后未拦截旧轮读者或旧会话'
        put(new_path, receipt(amended[0], 'second-reader'))
        if packets() != amended or issues(0):
            return '改稿后新读者的回执不稳定或未通过：' + issues(0)
        new_path.rename(archive / new_path.name)
        if packets() != amended:
            return '归档后已见轮次丢失'

        drafts[1].write_text(second, encoding='utf-8')
        reverted = packets()
        initial_round, reverted_round = initial[0]['冷读轮'], reverted[0]['冷读轮']
        if (reverted_round['阶段草稿SHA256'] != initial_round['阶段草稿SHA256']
                or reverted_round['序号'] <= amended[0]['冷读轮']['序号'] or '现有 0 份' not in issues(0)):
            return '改回已读过的原字节时复活了旧轮'
        for reader, expected in [('first-reader', '前轮已读过'), ('second-reader', '前轮已读过'),
                                 ('fixture-author', '写稿人')]:
            put(new_path, receipt(reverted[0], reader))
            if expected not in issues(0):
                return '字节回退后未保留前轮或写稿身份排除'
        put(new_path, dict(receipt(initial[0], 'new-reader'), 冷读轮=reverted_round))
        if '没有绑定' not in issues(0):
            return '只换轮次标签的旧摘要未被拦截'
        put(new_path, receipt(reverted[0], 'new-reader'))
        if issues(0) or packets() != reverted:
            return '回退后新读者的回执不稳定或未通过：' + issues(0)
        put(folder / '001-讲解.冷读-duplicate.json', receipt(reverted[0], 'duplicate-reader'))
        if '现有 2 份' not in issues(0):
            return '同一稿同一轮的重复回执未被拦截'
        # 稿件均不动，仅在更早的另一阶段引入术语（最邻近的先修正文也不动）。
        stage = initial[0]['阶段']
        register = root / REGISTRY
        register.parent.mkdir(parents=True)
        put(register, {'activities': [{'stages': [{'stageId': stage, 'prerequisites': [{'stageId': '另一阶段'}]}]}]})
        def bind_plan():
            rows = [dict(file=path.name, stage=parse_draft(path.read_text())[0]['阶段'], draft=sha_file(path))
                    for path in [prerequisite, *drafts]]
            put(folder / '备课来源.json', dict(day=1, items=rows))
        bind_plan()
        previous_plan = packets()
        prerequisite.write_text(different_stage + '效用', encoding='utf-8')
        if any('效用' in pkt['学生已学'] for pkt in packets()):
            return '指纹不符的备课稿被当成先修'
        bind_plan()
        contextual = packets()
        for index, (old, new) in enumerate(zip(previous_plan, contextual)):
            if (old['草稿SHA256'] != new['草稿SHA256'] or old['学生此前读过的本段各条'] != new['学生此前读过的本段各条']
                    or '效用' in old['学生已学'] or '效用' not in new['学生已学'] or new['冷读轮'] == old['冷读轮']
                    or new['冷读轮'] != contextual[0]['冷读轮'] or '现有 0 份' not in issues(index)):
                return '先修知识变化未使整段旧回执失效'
        path = folder / '001-讲解.冷读-补读.json'
        put(path, receipt(contextual[0], 'new-reader'))
        if '前轮已读过' not in issues(0):
            return '先修知识变化后复用旧读者未被拦截'
        put(path, receipt(contextual[0], 'context-reader'))
        if issues(0) or packets() != contextual:
            return '保留旧回执后，新先修包收件不稳定或未通过'
        put(archive / '补录历史.冷读-legacy.json', dict(legacy, 冷读者='late-legacy'))
        refreshed = packets()[0]
        if (refreshed['冷读轮'] == contextual[0]['冷读轮'] or '现有 0 份' not in issues(0)
                or not {'context-reader', 'late-legacy'} <= set(refreshed['前轮冷读者'])):
            return '补录前轮身份时未隔离旧回执'
        # 历史试点取自原包与原回执。新稿摘要无需仍等于试点稿；同名异日、异阶段不能借用。
        if pilot.get('天') or pilot_packet.pop('冷读包SHA256') != cold.digest(pilot_packet):
            return '真实试点档案与样例不符'
        put(archive / '002-讲解.冷读-cold0001.json', pilot)
        put(archive / '无依据.冷读-legacy.json', dict(pilot, 草稿SHA256='e' * 64, 冷读者='unknown-reader'))
        for day, stage, expected in [('1', pilot['阶段'], True), ('2', pilot['阶段'], False), ('1', '无关阶段', False)]:
            changed = dict(pilot_packet, 天=day, 阶段=stage, 草稿SHA256='f' * 64)
            readers = cold.packet(drafts[1], {drafts[1].name: changed}, archive)['前轮冷读者']
            if ('unknown-reader' in readers or any((cold.name_key(pilot[k]) in readers) != expected
                                                    for k in ('冷读者', '冷读会话'))):
                return '缺天试点回执未依原稿和原包准确归入第1天原阶段'
        # 对未收录的缺天旧回执，只有备课来源能唯一证明所属日时才纳入。
        put(folder / '备课来源.json', dict(day=1, items=[source_item]))
        put(archive / '001-讲解.冷读-缺天.json', dict(legacy, 天='', 冷读者='source-reader'))
        if 'source-reader' not in packets()[0]['前轮冷读者']:
            return '备课来源已证明旧稿身份，缺天回执仍没有归入'
        other_day = folder.parent / '第02天'
        other_day.mkdir()
        put(other_day / '备课来源.json', dict(day=2, items=[source_item]))
        if 'source-reader' in packets()[0]['前轮冷读者']:
            return '同稿在多日均出现时擅自推定了缺失的日号'
        with tempfile.TemporaryDirectory(prefix='831-cold-moved-') as moved:
            target = Path(moved) / '检出'
            shutil.copytree(root, target)
            if packets(target) != packets():
                return '整目录迁移后冷读轮或冷读包改变'
    return ''


def cold_forgotten_regression(sample):
    # 用真实史料的同结构夹具，不把模拟学生记录写入运行账。
    if not hasattr(cold, 'forgotten_terms'):
        return 'T6 冷读规则未装入'
    statement = sample['忘词自述']
    journal = cold.JOURNALS + '/第01天-2026-11-11.md'
    later = cold.JOURNALS + '/第02天-2026-12-02.md'
    report = dict(id='R98', barrier=statement, evidenceStatus='用户2026-11-11 20:00自述，待任务验证',
                  response='教师私注，切勿回传')
    future = dict(report, id='R99', barrier='我忘了效用', evidenceStatus='用户2026-12-02 10:00自述，待任务验证')
    profile = dict(selfReported=[report, future], possibleNotDiagnosed=[dict(report, barrier='我忘了上界')])
    history = {cold.PROFILE: json.dumps(profile).encode(), journal: ('20:00 学生自述“' + statement + '”').encode(),
               later: '10:00 学生自述“我忘了效用”'.encode()}
    def words(day):
        return cold.forgotten_terms(day, history.get, (journal, later), ('预算线', '效用', '上界'))

    if words(1) or words(2) != ['预算线'] or words(3) != ['效用', '预算线']:
        return '忘词行越过课程日、使用了待查假设或漏了可信自述'
    history[cold.COURSE_RULES] = json.dumps(dict(currentUserDayAndDailyImprovement20261116={
        'day1Restart20261118': cold.RESTART})).encode()
    if words(1) != ['预算线']:
        return '重启时没有承接此前真实自述'
    history[journal] = '20:00 教师认为学生可能忘了预算线'.encode()
    if words(1) or words(2):
        return '没有学生原话佐证仍把教师推测列为忘词'
    return None


def regression_results():
    """回归样例：期望“拦 Fxx”的须拦到该项；期望“过”的不许有问题；“审查必问 Q”须在审查包里；“待程序化”只报告。"""
    R = rules()
    reg = registry()
    res = []
    suite = regression_suite()
    refinements = {q['id']: q for q in load_json(ADD / '审查项细化.json', default={'items': []})['items']}
    premeasure(draft[1] for _, _, draft, problem, _ in suite if not problem)
    requirements = append_requirements()
    requirement_snapshots = {None: requirements}

    def requirements_at(revision, day):
        # 合成样例没有真实发送编号；保存项只取首次纳入时已保存的要求，待保存项取当前已核要求。
        if revision not in requirement_snapshots:
            raw = revision_blob(revision, rel(ADD / '课中新要求.json'))
            saved = json.loads(raw.decode('utf-8-sig'))['items'] if raw is not None else []
            need(isinstance(saved, list) and saved == requirements[:len(saved)], '回归样例的原要求前缀无法核回')
            requirement_snapshots[revision] = saved
        events = requirement_snapshots[revision]
        # 课日只从已核出的课堂原件落点得知。合成教师头的“天”仅用于正文样例构造。
        return events if day is None else [event for event in events if event['天'] <= day]

    def record(number, sample, got, ok):
        identity = (sample['id'], sample['期望']) if ok else ('第%d条' % number, '可执行合成回归')
        res.append((*identity, got, ok))

    for number, s, draft, problem, rule_scope in suite:
        if problem:
            record(number, s, problem, False)
            continue
        h, body = draft
        typ = h.get('类型', '讲解')
        exp = s['期望']
        if s.get('日') is not None:
            target = exp.split()[-1] if exp.startswith('审查必问 ') else s.get('审查落点')
            question = refinements.get(target, {})
            types = question.get('types', question.get('类型', []))
            if not (body.strip() and question.get('q', '').strip()
                    and any(kind in SEALED_TYPES + ONSPOT_TYPES and kind not in NO_REVIEW for kind in types) and (typ in NO_REVIEW or typ in types)):
                record(number, s, '当日漏网样例须有非空合成正文及适用的具体审查项细化', False)
                continue
        if '忘词自述' in s:
            try:
                problem = cold_forgotten_regression(s)
            except (GateError, ValueError, TypeError, KeyError):
                problem = '冷读忘词回归未完成'
            record(number, s, problem or exp, not problem)
            continue
        if '同段冷读草稿' in s:
            try:
                problem = cold_round_regression(s)
            except (GateError, ValueError, TypeError, KeyError):
                problem = '同段冷读回归未完成'
            record(number, s, problem or exp, not problem)
            continue
        if exp.startswith(('审查必问','待程序化')):
            pending = exp.startswith('待程序化')
            q = s.get('审查落点') if pending else exp.split()[-1]
            ok = typ not in NO_REVIEW and any(x['id'] == q and x.get('q','').strip() for x in questions_for(typ, R))
            if pending:
                ok = ok and bool(s.get('七项指令'))
            record(number, s, '在审查包' if ok else '不在审查包', ok)
            continue
        try:
            originals = set(s.get('原题句', []))
            day = int(h.get('天', '1'))
            events = requirements_at(*rule_scope)
            hits, extra, _ = body_checks(body, typ, day, R, reg, None, h.get('学生原答文字', ''),
                                         h.get('作答期间') == '是', {canon(x) for x in originals}, s.get('宽度缓存'),
                                         stage=h.get('阶段', ''), source=h.get('来源', ''), requirement_events=events)
            if typ == '净题' and exp == '须审两份':
                ok = extra == 2
            elif exp == '过':
                ok = not hits and (typ != '净题' or extra == 0 or s.get('允许审查'))
            else:
                code = exp.split()[-1]
                ok = any(x['code'] == code for x in hits)
            record(number, s, ','.join(sorted({x['code'] for x in hits})) or '无问题', ok)
        except (GateError, ValueError, TypeError, KeyError):
            record(number, s, '样例的规则检查未完成', False)
    return res


# ───────────────────────── 自检、开课、封存 ─────────────────────────
def preparation_attestation(day,raw,header,reviews):
    if day==1:
        return None
    need(stored_review_side(reviews)=='GPT','第%d天须由GPT备课并取得两份GPT独审'%day)
    payload=dict(day=day,draftSHA256=sha_text(raw),source=header['来源'],stage=header['阶段'],
                 reviewRuns=[r['runId'] for r in reviews])
    grant=native_ok('GPT','verify-preparation',payload)
    need(grant.get('preparedBySide')=='GPT' and grant.get('authorRunId') and grant.get('authorPrincipal')
         and grant.get('authorRunId') not in payload['reviewRuns'] and grant.get('authorPrincipal') not in {r['principal'] for r in reviews}
         and grant.get('boundPayloadSHA256')==evidence.digest(payload) and grant.get('preparationId'),
         '第%d天没有可核回的GPT备课和两份独立复审身份'%day)
    return dict(id=grant['preparationId'],payloadSHA256=evidence.digest(payload),authorRunId=grant['authorRunId'])


def sealed_status(day, *, committed=False, planned=()):
    """返回 (状态行列表, 是否全部有效, 缺什么)。"""
    seal_f = PREP / ('第%02d天' % day) / '封存清单.json'
    if not seal_f.is_file():
        return ['第%d天没有封存清单' % day], False, ['第%d天全部准入材料消息还没封存' % day]
    seal = load_json(seal_f)
    if committed and head_bytes(rel(seal_f)) != seal_f.read_bytes():
        return [], False, ['整日封存清单尚未按当前字节保存']
    R = rules()
    reg = registry()
    lines, lack, ok = [], [], True
    try:
        plan = prepared_plan(day)
        problems = sealed_coverage(day, reg, seal['items'], plan)
    except (GateError, ValueError, KeyError, IndexError, OSError) as exc:
        return [], False, ['当日登记或材料来源已失效，需重审：' + str(exc)]
    if problems:
        ok = False
        lack.extend(problems)
    premeasure(read_draft(ROOT / it['草稿'])[3] for it in seal['items'] if (ROOT / it['草稿']).is_file())
    for it in seal['items']:
        p = ROOT / it['草稿']
        probs = retained_review_issues(it.get('历史审单', []))
        if committed or planned:
            probs.extend(seal_storage_problems(it, planned))
        if not p.is_file() or sha_file(p) != it['草稿SHA256']:
            probs.append('封存后改过，需重审')
        else:
            _,_,h,body = read_draft(p)
            probs += ['需重审：' + x['msg'] for x in admitted_equal(h.get('来源', ''), body, reg, live=False, stage=it['阶段'],sealed=it, day=day)]
            current = plan.get(p.name)
            if not current or (it['类型'], it['阶段'], it['来源'], body) != (
                    current['kind'], current['stage'], current['source'], current['body']):
                probs.append('当日计划中的材料、位置或正文已变，需重审')
        if not probs:
            m = material_by_id(reg, it['材料']) if it.get('材料') else None
            originals = original_sentences(reg, m) if m and it['类型'] == '净题' else set()
            bh, extra, _ = body_checks(body, it['类型'], day, R, reg, m, '', False, originals, it.get('宽度'),is_first_block(it['来源']),stage=it['阶段'],source=it['来源'],draft_header=h)
            if bh:
                probs.append('需重审：' + '；'.join(sorted({x['code'] + x['msg'] for x in bh}))[:120])
            stored = it.get('审查', [])
            if len(stored) < 2:
                probs.append('封存成品缺两份独立审查')
            else:
                it = recover_original_packets(it, plan)
                revs, errors = reviews_for(p, p.read_bytes().decode('utf-8'), body, it['类型'], 2, stored_review_side(stored), True,
                                           archived=it.get('原签审查包'))
                if errors or not review_rows_match(revs, stored):
                    probs.append('封存审查复核失败')
                else:
                    raw=p.read_bytes().decode('utf-8')
                    if day>1 and it.get('备课核验')!=preparation_attestation(day,raw,h,revs):
                        probs.append('第%d天真实GPT备课来源与封存不符'%day)
                    gold=economics_evidence(raw,body,it['类型'],it['阶段'],it['来源'],stored_review_side(stored),revs)
                    if (it.get('经济学核验') or {}).get('payloadSHA256')!=gold.get('payloadSHA256'):
                        probs.append('封存缺独立经济学金标准或绑定已变')
                    sup = supplementary_reviews_missing(it, plan)
                    if sup:
                        probs.append(sup[0]['msg'])
        if probs:
            ok = False
            lack.append('序号%s（%s）：%s' % (it['序号'], it['阶段'], '；'.join(probs)))
        lines.append('序号%s %s %s：%s' % (it['序号'], it['类型'], it['阶段'], '有效' if not probs else '；'.join(probs)))
    return lines, ok, lack


def self_test(day_for_seal=None, verbose=True, *, committed=False):
    """自检：条目与节指纹、对照、回归样例、封存有效性、协作同步与 KaTeX 指纹。返回问题列表。"""
    probs = []
    R = rules()
    if sha_file(ROOT / SYNC) != R['协作同步SHA256']:
        probs.append('协作同步.py 与核心规则记录的 SHA256 不符（闸门调用可能被改掉）')
    pack = load_json(KATEX)
    if sha_text(json.dumps(pack['files'], sort_keys=True)) != pack.get('packSHA256'):
        probs.append('KaTeX 包指纹不符')
    for kind, it in mapping_problems():
        probs.append('对照：%s｜%s｜%s' % (kind, it['id'], it.get('text', '')[:40].replace('\n', ' ')))
    regression = regression_results()
    if not regression:
        probs.append('回归样例为空')
    for fraction in '¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞↉':
        if not any(h['code'] == 'F03' for h in check_generic('份额为' + fraction + '。', R)):
            probs.append('单字斜排分数回归失败：' + fraction)
    for words, bad in (('开始第3天', False), ('开始今天的课', False), ('先别开始第3天', True),
                       ('如果要开始第3天应该怎么说？', True), ('他说“开始第3天”', True), ('开始第3天还是第4天', True),
                       ('等我说开始第1天再上课', True), ('开始第1天后再联系我', True), ('开始第\n1天', True), ('开始第1天\n。', True),
                       ('继续第1天', False), ('重启第1天', False), ('开始第1天续', False), ('开始今天的课。', False)):
        if bool(opening_command_problems(words, R['开课口令'])) != bad:
            probs.append('口令识别回归失败：' + words)
    for case, expected in ((('讲解', True, []), '等学生作答'), (('接手题', False, ['甲']), '先单发核答'),
                           (('核答反馈', False, []), '等学生说“继续”'), (('小结', False, []), '取下一份'),
                           (('收口', False, []), '日结')):
        if expected not in next_step_from(*case):
            probs.append('接手报告下一步回归失败：' + case[0])
    pool = load_json(ADD / '考核池.json', default={'items': []})['items']
    try:
        pool = active_canaries(pool)
        if sum(x.get('坏') is True for x in pool) < 20 or sum(x.get('坏') is False for x in pool) < 4:
            probs.append('考核池尚未达到20条坏例和4条好例')
    except GateError as exc:
        probs.append(str(exc))
    for sid, exp, got, ok in regression:
        if not ok:
            probs.append('回归样例未达预期：%s 期望 %s 实得 %s' % (sid, exp, got))
    for name in APPEND_FILES:
        f = ADD / name
        old = head_json(rel(f))
        if old is not None:
            cur = load_json(f, default={})
            if not f.is_file() or cur.get('items', [])[:len(old.get('items', []))] != old.get('items', []):
                probs.append('只许追加的文件被改动或删减：' + name)
    if day_for_seal:
        lines, ok, lack = sealed_status(day_for_seal, committed=committed)
        if not ok:
            probs += ['封存：' + x for x in lack]
    return probs


def expected_day(rt):
    """从现行可信课程日和封存条件推导应上日号。"""
    day = rt.get('day', 1)
    oc = rt.get('occupiedClock') or {}
    if oc.get('closed') and not oc.get('openContinuation'):
        recovery = class_gate().recovery
        need(oc.get('closedSHA256') == recovery.object_sha(
            {k: v for k, v in oc.items() if k != 'closedSHA256'}), '当前课程日时钟封存指纹不符')
        rec = receipt_now()
        need(isinstance(rec.get('pendingCandidates'),list),'日回执的未完清单无效')
        historical = (oc.get('closeEvidence') or {}).get('pendingWork')
        if recovery.day_number(day + 1) and (day != 1 or not (rec['pendingCandidates'] or historical)):
            return day + 1, True
    return day, False


def restart_clocks(rt):
    # 历史项中的 clock 保存该续段开始前的封存时钟。只沿同一重启政策的连续续段回溯。
    clock = rt['occupiedClock']
    clocks = [clock]
    for entry in reversed(rt['occupiedContinuationHistory']['1']):
        prior = entry.get('clock') or {}
        if prior.get('restartPolicy') != clock['restartPolicy']:
            break
        clock = prior
        clocks.append(clock)
    return list(reversed(clocks))


def restart_started_at(rt):
    return restart_clocks(rt)[0].get('startedAtUTC')


def evidence_time(value, field):
    try:
        instant = _dt.datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise GateError(f'{field}缺可信时间') from exc
    need(instant.utcoffset() is not None, f'{field}缺时区')
    return instant


def gate_time_window(value, field):
    instant = evidence_time(value, field)
    # now() 写入的整秒是截断值。带小数的字段即使恰为 .000，也按原精度核对。
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})', value):
        return instant, instant + _dt.timedelta(microseconds=999999)
    return instant, instant


def opening_release_timing(record, receipt, kind):
    """核对可证的放行区间和实际实收；接管时刻只提供上界。"""
    arrival = evidence_time(receipt['acceptedAtUTC'], 'acceptedAtUTC') if 'acceptedAtUTC' in receipt else None
    recovered = evidence_time(receipt['recoveredAt'], 'recoveredAt') if 'recoveredAt' in receipt else None
    if arrival is not None and recovered is not None:
        need(arrival <= recovered, f'{kind}的时间先后冲突：acceptedAtUTC 晚于 recoveredAt')
    if 'at' not in record:
        return arrival, arrival, arrival
    earliest, latest = gate_time_window(record['at'], 'at')
    if arrival is not None or recovered is not None:
        receipt_bound = arrival if arrival is not None else recovered
        field = 'acceptedAtUTC' if arrival is not None else 'recoveredAt'
        need(earliest <= receipt_bound, f'{kind}的时间先后冲突：at 晚于 {field}')
        latest = min(latest, receipt_bound)
    return earliest, latest, arrival


def constrain_release_snapshot(day, timing, label, original_state):
    earliest, latest, arrival = timing
    original_clock = (original_state or {}).get('occupiedClock') or {}
    mismatch = f'{label}与放行前快照的续段不符'
    need(original_clock.get('day', day) == day, mismatch + '：原时钟日号不符')
    need(original_clock.get('closed') is not True, mismatch + '：原时钟已封存')
    need(original_clock.get('paused') is not True, mismatch + '：原时钟已暂停')
    original_opened = original_clock.get('startedAtUTC')
    if original_opened is not None:
        original_opened = evidence_time(original_opened, f'{label}的原时钟开场')
        need(latest is None or original_opened <= latest, mismatch + '：放行早于原时钟开场')
        earliest = original_opened if earliest is None else max(earliest, original_opened)
    observed = original_clock.get('lastObservedAtUTC')
    if observed is not None:
        observed = evidence_time(observed, f'{label}的原时钟观察')
        need(latest is None or observed <= latest, mismatch + '：放行早于原时钟观察')
        earliest = observed if earliest is None else max(earliest, observed)
    return (earliest, latest, arrival), original_clock, original_opened


def verify_restart_release_time(rt, sess, record, timing, kind, original_state=None, source_time=None):
    number = record['M']
    label = f'第{number}条{kind}放行或实收'
    need(timing[0] is not None, f'第{number}条{kind}或续段缺可信时间')
    clocks = restart_clocks(rt)
    start = evidence_time(clocks[0].get('startedAtUTC'), label)
    if original_state is None:
        original_state = release_runtime(record)
    constrained, original_clock, original_opened = constrain_release_snapshot(rt['day'], timing, label, original_state)
    earliest, latest, arrival = constrained
    mismatch = f'{label}与放行前快照的续段不符'
    if source_time is not None:
        need(source_time <= latest, '读题放行或实收早于所引前序讲解或题面的实际送达')
        earliest = max(earliest, source_time)
    for segment in sess.get('segments', []):
        boundary = segment.get('开始前放行数')
        opened_at = segment.get('at')
        if type(boundary) is not int or not opened_at:
            continue
        opened, opened_latest = gate_time_window(opened_at, label)
        if number > boundary:
            earliest = max(earliest, opened)
        elif arrival is not None:
            need(arrival <= opened_latest, f'{label}与原放行编号对应的开封边界不符')
        else:
            latest = min(latest, opened_latest)
        need(earliest <= latest, f'{label}与原放行编号对应的开封边界不符')

    # 有实收时从实际实收定位，并要求可证的放行区间落在该续段。
    # 无实收的旧格式只能使用原放行时间，跨精确开场的区间需另有证据。
    anchor = arrival if arrival is not None else earliest
    if anchor < start:
        need(arrival is not None or latest < start, f'{label}跨越重启，缺同轮来源')
        old_session = original_clock.get('continuationSession')
        need(original_clock.get('restartPolicy') != clocks[0]['restartPolicy']
             and (old_session is None or type(old_session) is int and 0 <= old_session < clocks[0]['continuationSession']),
             mismatch + '：重启前的放行或实收引用本轮时钟')
        return False, earliest
    for index in range(len(clocks) - 1, -1, -1):
        clock = clocks[index]
        opened = evidence_time(clock.get('startedAtUTC'), label)
        if anchor >= opened:
            break
    if original_opened is not None or 'continuationSession' in original_clock:
        need((original_opened is None or original_opened == opened)
             and original_clock.get('continuationSession') == clock.get('continuationSession'),
             mismatch)
    need(original_clock.get('restartPolicy', clock['restartPolicy']) == clock['restartPolicy'], mismatch)
    need(latest >= opened, f'{label}跨越重启或续段开场，缺同轮来源')
    if clock.get('closed') and clock.get('lastObservedAtUTC') is not None:
        need(anchor <= evidence_time(clock['lastObservedAtUTC'], label), f'{label}落在续段封存之后')
    if arrival is None and index + 1 < len(clocks):
        need(latest < evidence_time(clocks[index + 1].get('startedAtUTC'), label),
             f'{label}跨越下一续段开场')
    return True, earliest


def verify_legacy_opening_reading(record, rt, original_state, stage, ref):
    prefix = '缺可读的学生原答或独审引用的读题依据'
    need(isinstance(stage, str) and stage.strip()
         and not any('读题依据SHA256' in review for review in record.get('审查', [])), prefix)
    frozen_ref = re.fullmatch(r'冻结稿\s+(.+?)', ref or '')
    if frozen_ref:
        need(original_state is not None, prefix + '：缺读题时的原运行账快照')
        originals = {}
        submission_index(original_state, include_history=False, drafts=originals)
        retained = {}
        submission_index(rt, drafts=retained)
        original = [identity for identity in originals
                    if identity[0] == frozen_ref[1] and stage in identity[3:5]]
        need(len(original) == 1 and retained.get(original[0]) == originals[original[0]],
             prefix + '：原冻结键、尝试、版本或原件无法从当前记录及归档核回')
    _, issues = resolve_student_answer(ref, original_state if original_state is not None else rt, stage)
    need(not issues, prefix)
    if record.get('草稿'):
        _, raw, header, body = read_draft(record['草稿'])
        need(sha_text(raw) == record.get('草稿SHA256') and sha_text(body) == record.get('正文SHA256')
             and header.get('类型') == '读题核对' and header.get('阶段') == stage
             and header.get('学生原答') == ref and not header.get('学生事件'),
             '旧读题原草稿的阶段、原答引用或字节不符')


def verify_opening_readings(sess, rt, reg, questions, restart):
    """按原放行格式及实收核回读题，保留后来重发前的旧读题。"""
    receipts = None
    for number, record in enumerate(sess['releases'], 1):
        if record.get('类型') != '读题核对':
            continue
        if receipts is None:
            receipts = existing_delivery_receipts(sess)
        stage = record.get('阶段')
        ref = record.get('学生原答')
        proof = record.get('读题依据')
        prefix = f'第{number}条读题回执与实际题面不一致'
        try:
            original_state = release_runtime(record)
            read_timing = opening_release_timing(record, receipts[number - 1], '读题')
            in_restart_day = restart and sess['day'] == rt['day']
            if not in_restart_day:
                read_timing, _, _ = constrain_release_snapshot(sess['day'], read_timing, f'第{number}条读题放行或实收',
                                                               original_state)
            if proof is None:
                if in_restart_day:
                    verify_restart_release_time(rt, sess, record, read_timing, '读题', original_state)
                # 原实收已核放行编号；旧「学生原答」用原冻结证据，不要求现行前序题源。
                verify_legacy_opening_reading(record, rt, original_state, stage, ref)
                continue
            before = dict(sess, releases=sess['releases'][:number-1])
            source, material = guided_reading_source(before, reg, stage)
            source_timing = opening_release_timing(source, receipts[source['M'] - 1], '前序讲解或题面')
            source_earliest, _, source_arrival = source_timing
            if in_restart_day:
                _, source_earliest = verify_restart_release_time(
                    rt, sess, source, source_timing, '前序讲解或题面')
            else:
                source_times, _, _ = constrain_release_snapshot(
                    sess['day'], source_timing, f'第{source["M"]}条前序讲解或题面放行或实收', release_runtime(source))
                source_earliest = source_times[0]
            source_time = source_arrival if source_arrival is not None else source_earliest
            if in_restart_day:
                verify_restart_release_time(rt, sess, record, read_timing, '读题', original_state, source_time)
            elif source_time is not None and read_timing[1] is not None:
                need(source_time <= read_timing[1], '读题放行或实收早于所引前序讲解或题面的实际送达')
        except (GateError, KeyError, OSError, TypeError, ValueError) as exc:
            raise GateError(f'{prefix}：{exc}') from exc
        binding = proof.get('binding') if isinstance(proof, dict) else None
        need(isinstance(binding, dict) and record['M'] == number and binding.get('stage') == stage,
             f'{prefix}：放行号或阶段')
        index = source['M']
        question = dict(key='release:%d:%d' % (sess['day'], index), messageId=receipts[index-1]['messageId'],
                        payloadSHA256=source['投递SHA256'])
        mid = binding.get('studentMessageId')
        need(binding.get('question') == question and binding.get('day') == sess['day'] and mid
             and binding.get('activityId') == material.get('activityId') and 'attemptId' in binding,
             f'{prefix}：第{index}条题面、活动或学生事件')
        need(not ref or ref == '学生事件 '+str(mid), f'{prefix}：学生原答与学生事件号冲突')
        for key in ('textSHA256', 'messageSHA256', 'intentReviewSHA256'):
            need(isinstance(proof.get(key), str) and re.fullmatch(r'[0-9a-f]{64}', proof[key]), f'{prefix}：{key}')
        reviews = record.get('审查', [])
        need(isinstance(reviews, list) and ('审查' not in record or reviews), f'{prefix}：缺原独审的读题依据SHA256')
        for review in reviews:
            need(isinstance(review, dict) and review.get('读题依据SHA256') == evidence.digest(proof),
                 f'{prefix}：独审的读题依据SHA256与原件摘要冲突')
        for draft in (rt.get('frozenDrafts') or {}).values():
            message = draft.get('studentMessage') or {}
            if message.get('messageId') == mid:
                need(proof['messageSHA256'] == evidence.digest(student_message_bytes(message))
                     and proof['textSHA256'] == sha_text(message.get('text') or ''), f'{prefix}：同一学生原事件的消息或正文')
                if draft.get('intentReview'):
                    need(proof['intentReviewSHA256'] == evidence.digest(draft['intentReview']), f'{prefix}：同一学生事件的意图审核')
        if original_state is not None:
            attempt = (original_state.get('activeAttempts') or {}).get(stage) or {}
            need(binding['attemptId'] == attempt.get('attemptId') and not attempt.get('writeClosed'),
                 f'{prefix}：学生事件与读题时的作答尝试不一致')
        current_question = questions.get((sess['day'], stage))
        if current_question and current_question['key'] == question['key'] and binding['attemptId'] is not None:
            need(isinstance(binding['attemptId'], str) and binding['attemptId'], f'{prefix}：尝试号')
            current_question['readingAttempts'].add(binding['attemptId'])
        if record.get('草稿'):
            _, raw, header, body = read_draft(record['草稿'])
            need(sha_text(raw) == record.get('草稿SHA256') and sha_text(body) == record.get('正文SHA256')
                 and header.get('学生事件') == str(mid) and header.get('学生原答', '') == (ref or ''),
                 f'{prefix}：原草稿的学生事件或原答引用')


def release_runtime(record):
    name = record.get('运行账快照')
    if name is None:
        return None
    path = ROOT / name
    need(path.resolve().is_relative_to(ROOT) and not path.is_symlink() and path.is_file()
         and sha_file(path) == (record.get('放行前') or {}).get('runtimeSHA256'),
         f'第{record["M"]}条缺可核对的原运行账快照')
    snapshot = load_json(path)
    need(isinstance(snapshot, dict), f'第{record["M"]}条原运行账快照格式无效')
    clock = snapshot.get('occupiedClock')
    need(clock is None or isinstance(clock, dict), f'第{record["M"]}条原时钟格式无效')
    return snapshot


def question_was_opened_after(question, fact, field):
    """同段原记录已在放行前存在，或有早于本题的可信观察。"""
    record = question['record']
    prior = release_runtime(record)
    already_recorded = prior is not None and (prior.get(field) or {}).get(question['writeStage']) == fact
    if field == 'activeAttempts':
        close = fact.get('writeCloseEvidence') or {}
        observed = close.get('observedEnd') or close.get('observedEndAtUTC')
    else:
        observed = (fact.get('actualEvidence') or {}).get('observedAtUTC')
    if not observed or (already_recorded and not question['acceptedAtUTC']):
        return already_recorded
    label = f'第{record["M"]}条题面与同段旧记录'
    event_at = evidence_time(observed, label)
    issued_at = evidence_time(question['releasedAt'] or question['acceptedAtUTC'], label)
    need(not already_recorded or event_at <= issued_at, label + '的放行前快照与观察时间矛盾')
    return already_recorded or event_at < issued_at


def verify_opening_summaries(sess):
    summaries = [(number, row) for number, row in enumerate(sess['releases'], 1)
                 if row.get('类型') in ('小结', '同型框架') or '小结继续凭据' in row or '同型框架继续凭据' in row]
    if not summaries:
        return
    current_version, version_rows = None, []
    if any(row.get('规则版本') for _, row in summaries):
        current_version = rules_version()
        version_rows = load_json(ADD/'规则版本链.json', default={'items': []})['items']
    revisions = {}
    receipts = None
    for number, row in summaries:
        try:
            if receipts is None:
                receipts = delivered_session_receipts(sess)
            need(number <= len(receipts), '未核回小结的实际投递回执')
            needed, merged = continuation_policy(row, current_version, revisions, version_rows)
            if needed and row.get('类型') == '同型框架':
                framework_continuation_replay_binding(sess, row, receipts)
            elif needed:
                summary_continuation_replay_binding(sess, row, receipts, require_handoff_boundary=merged)
        except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
            raise GateError(f'第{number}条小结或同型框架的实收继续凭据未核回：{exc}') from exc


def current_opening_close(sess, last):
    if last.get('类型') != '收口':
        return False
    number = last['M']
    segments = sess.get('segments') or []
    segment = segments[-1] if segments else {}
    segment_start = segment.get('开始前放行数', 0)
    need(type(segment_start) is int, '会话缺可信开封序号')
    receipts = delivered_session_receipts(sess)
    need(0 < number <= len(receipts), f'第{number}条收口缺实际投递回执')
    if number <= segment_start < len(receipts):
        opening = sess['releases'][segment_start]
        if (opening.get('类型') == '接手报告' and segment.get('宿主开课事件')
                and opening.get('宿主开课事件') == segment['宿主开课事件']):
            return False
    # 同日中停保留作答和小结欠项。只认原中停事件及同一日结批次。
    proof = sess.get('中停凭据') or {}
    stop_start = sess.get('日结开始前放行数')
    if (sess.get('中停') is True and proof.get('kind') in ('用户停课', '断线接管')
            and proof.get('eventId') and proof.get('original')
            and type(stop_start) is int and segment_start <= stop_start < number):
        return False
    return True


def opening_position(rt, receipt, sess, reg, brief_program):
    formal = rt.get('formalStarted') is True
    if formal:
        need(isinstance(receipt.get('pendingCandidates'), list) and isinstance(receipt.get('recordedStages'), list),
             '当前可信只读回执缺少实际学习事件或未完清单')
    done = brief_program.completed_ids(rt, receipt) if formal else set()
    position = resolve_opening_position(rt, receipt, sess, reg, brief_program, done)
    if position['day'] == 1 and brief_program.awaiting_first_restart(rt, receipt.get('pendingCandidates')):
        position.update(stop='开场',
                        next='下一步：先取得本次续课授权并核回原重启事务，再按封存清单取开场白')
    reissue_action = reissue_next_step(sess, rt)
    if reissue_action:
        position['next'] = reissue_action
    day = position['day']
    progress, focus, selection = (position[k] for k in ('plan_progress', 'plan_focus', 'plan'))
    position['plan_steps'] = brief_program.plan_steps(reg, day, done, selection, report_progress=progress, focus=focus)
    position['show_plan_resume'] = progress or (brief_program.restart_active(rt) and bool(focus))
    return position


def sealed_release_filename(row):
    number = row.get('封存序号')
    return f"{number:03d}-{row['类型']}.md" if type(number) is int else number


def verify_restart_review_pair(rt, sess, reg, row, stage, clock, releases):
    sid = row.get('stageId')
    ref = row.get('deliveredMessageRef')
    label = f'第1天复习重讲登记 {sid}，消息 {ref}'
    need(stage and row.get('day') == sess['day'] and row.get('stageKind') == stage.get('kind')
         and row.get('activityId') == stage.get('activityId') and row.get('identity') == '丙型复习重讲'
         and row.get('recordSHA256') == evidence.digest({k: v for k, v in row.items() if k != 'recordSHA256'})
         and row.get('continuationStartedAtUTC') == clock.get('startedAtUTC')
         and row.get('previousClosedSHA256') == clock.get('continuationSourceClosedSHA256'), label + '与原续段不一致')
    observations = [item for item in clock['observations'] if item.get('observationId') == row.get('observationId')]
    need(len(observations) == 1, label + '缺同一续段的计时观察')
    observation = observations[0]
    proof = observation.get('evidence') or {}
    request = proof.get('request') or {}
    need(observation.get('phase') == 'work' and observation.get('toUTC') == row.get('observedAtUTC')
         and observation.get('factSHA256') == evidence.digest({k: v for k, v in observation.items() if k != 'factSHA256'})
         and proof.get('deliveredMessageRef') == ref and proof.get('materialIds') == row.get('materialIds')
         and proof.get('actualDeliveryEvidence') and proof.get('actualDeliveryEvidence') == row.get('evidence')
         and request.get('activityId') == stage['activityId'] and request.get('stageId') == sid
         and request.get('materialId') in row['materialIds'], label + '与原发送请求或计时观察不一致')
    need(ref in releases, label + '缺唯一对应的实际投递回执')
    release, ack = releases[ref]
    kind = release.get('类型')
    need(release.get('阶段') == sid and
         (kind in ('讲解', '小结') if stage['kind'] == 'teach-demonstrate' else kind in CHECK_TYPES),
         label + '与实际投递的阶段或类型不一致')
    source = release.get('来源')
    if not source and release.get('封存序号'):
        prepared = prepared_plan(sess['day']).get(sealed_release_filename(release)) or {}
        source = prepared.get('source')
    need(source, label + '缺实际投递的准入来源')
    body, _, _, material = project_source(source, reg, sess['day'])
    need(material and request['materialId'] == material['materialId'] and material['stageId'] == sid,
         label + '与实际投递的准入材料不一致')
    if release.get('正文SHA256'):
        need(release['正文SHA256'] == sha_text(body), label + '的原投递正文与准入来源不一致')
    if request.get('source'):
        need(request['source'] == source, label + '的原投递来源与本次登记请求不一致')
    timing = opening_release_timing(release, ack, '复习重讲')
    in_restart, _ = verify_restart_release_time(rt, sess, release, timing, '复习重讲')
    sent = timing[2]
    need(in_restart and sent is not None
         and evidence_time(clock['startedAtUTC'], label) <= sent <= evidence_time(row['observedAtUTC'], label)
         and sent <= evidence_time(clock['lastObservedAtUTC'], label),
         label + '与实际投递的续段或实收时间不一致')
    return ref


def reviewed_restart_releases(rt, sess, reg):
    """核回本轮可信重讲与同条实际投递。"""
    day = sess['day']
    clocks = {clock['continuationSession']: clock for clock in restart_clocks(rt)}
    reviews = rt.get('day1RestartReviewDeliveries') or []
    need(isinstance(reviews, list) and all(isinstance(row, dict) for row in reviews), '第1天复习重讲登记结构无效')
    relevant = [row for row in reviews if row.get('continuationSession') in clocks]
    stage_index = {row['stageId']: row for row in day_stages(reg, day)}
    sealed_teaching = [row for row in sess['releases'] if row.get('封存序号') and row.get('类型') == '讲解'
                       and not sealed_lesson_backtrack(row)
                       and stage_index.get(row.get('阶段'), {}).get('kind') == 'teach-demonstrate'
                       and rt.get('completedStages', {}).get(row.get('阶段'), {}).get('complete') is True
                       and (rt['completedStages'][row['阶段']].get('actualEvidence') or {}).get('wiring')
                       != 'day1-continuation-trusted-delivery-v1']
    if not relevant and not sealed_teaching:
        return []

    receipts = existing_delivery_receipts(sess)
    releases = {ack['messageId']: (release, ack) for release, ack in zip(sess['releases'], receipts)}
    paired = set()
    for row in relevant:
        ref = verify_restart_review_pair(rt, sess, reg, row, stage_index.get(row.get('stageId')),
                                         clocks[row['continuationSession']], releases)
        need(ref not in paired, '同一实际投递重复登记第1天复习重讲')
        paired.add(ref)

    for release in sealed_teaching:
        ack = receipts[release['M'] - 1]
        timing = opening_release_timing(release, ack, '封存讲解')
        in_restart, _ = verify_restart_release_time(rt, sess, release, timing, '封存讲解')
        need(not in_restart or ack['messageId'] in paired,
             f'第{release["M"]}条本轮封存讲解缺同一消息的第1天复习重讲登记')
    return sorted((releases[ref][0] for ref in paired), key=lambda row: row['M'])


def restart_lesson_item(sess, plan, paired, *, restart_a1=False):
    """按已实收重讲正文的原分块接续，完整后处理同段小结。"""
    teaching = [row for row in paired if row.get('类型') == '讲解' and not sealed_lesson_backtrack(row)]
    if not teaching:
        return None
    latest = teaching[-1]
    day = sess['day']
    stage = latest['阶段']
    sent = {sealed_release_filename(row) for row in sess['releases']}
    meta = planned_body_segment(day, stage, latest.get('来源'), latest.get('正文SHA256'), plan)
    if meta is None and sealed_release_filename(latest) in plan:
        original = plan[sealed_release_filename(latest)]
        need(stage == original['stage'] and latest.get('来源', original['source']) == original['source'],
             '重讲的原放行来源与封存分块不同')
        meta = planned_body_segment(day, stage, original['source'], original['body_sha256'], plan)
    need(meta and latest.get('课段', meta) == meta, '第1天复习重讲缺与原放行一致的分块身份')
    matching = []
    for row in teaching:
        original = plan.get(sealed_release_filename(row))
        if original and (original['stage'], original['material_id'], original['kind']) == (stage, meta['material'], '讲解'):
            block = planned_body_segment(day, stage, original['source'], original['body_sha256'], plan)
            need(block and row.get('课段', block) == block
                 and (row.get('来源', original['source']), row.get('正文SHA256', original['body_sha256']))
                 == (original['source'], original['body_sha256']), '同段重讲已收分块与登记原件不一致')
            matching.append((row, block))
    need(len(matching) >= meta['index'] and [block['index'] for _, block in matching[-meta['index']:]]
         == list(range(1, meta['index'] + 1)), '重讲正文缺同段同轮按序实收的前块')
    if meta['index'] < meta['total']:
        candidate = next((item for item in plan.values() if (item['stage'], item['material_id'], item['kind'])
                          == (stage, meta['material'], '讲解') and not item.get('restart_variant_of') and
                          planned_body_segment(day, stage, item['source'], item['body_sha256'], plan)['index']
                          == meta['index'] + 1), None)
    else:
        complete = complete_body_record(matching)
        need(complete, '缺同段已实收的完整讲解正文')
        if lesson_is_closed(sess, complete):
            if restart_a1 and complete.get('来源') == A1_RESTART_SOURCE:
                closing = [row for row in sess['releases'] if row.get('类型') == '小结'
                           and (row.get('课段') or {}).get('bodyRelease') == complete['M']
                           and row['课段'].get('id') == complete['课段']['id']]
                need(len(closing) == 1, 'A1重启缺唯一对应本次实收正文的小结')
                summary_continuation_replay_binding(sess, closing[0], existing_delivery_receipts(sess))
            return None
        candidate = next((item for item in plan.values() if (item['stage'], item['material_id'], item['kind'])
                          == (stage, meta['material'], '小结')), None)
    if candidate and restart_a1 and candidate['source'] == A1_FIRST_HANDOFF:
        candidate = next((item for item in plan.values() if item.get('restart_variant_of') == candidate['filename']), None)
    need(candidate and candidate['filename'] not in sent, '缺本课段下一未发分块或待继续的小结原件')
    _, issues = lesson_metadata(sess, candidate['kind'], stage, candidate['source'], candidate['body'], rules(), plan=plan)
    need(not issues, '本课段续发未通过段内规则：' + '；'.join(issue['msg'] for issue in issues))
    return candidate


def restart_teaching_next(rt, receipt, sess, reg):
    paired = reviewed_restart_releases(rt, sess, reg)
    if not paired:
        return None
    day = sess['day']
    plan = prepared_plan(day)
    continuation = restart_lesson_item(sess, plan, paired, restart_a1=a1_restart_teaching(reg, rt))
    seal_path = f'发送闸门/备课/第{day:02d}天/封存清单.json'
    committed = head_bytes(seal_path)
    if committed is not None:
        need(committed == (ROOT / seal_path).read_bytes(), '第1天重启所用封存清单与 HEAD 不一致')
        items = json.loads(committed)['items']
    else:
        # 尚未封存时只定位备课原件。开课前检及实际取用仍要求已提交整日封存。
        items = [dict(序号=filename, 类型=row['kind'], 阶段=row['stage'], 来源=row['source'])
                 for filename, row in plan.items()]
    candidate = next_sealed_item(items, reg, rt, receipt, sess, continuation=continuation)
    need(candidate and any(row['stageId'] == candidate['阶段'] for row in day_stages(reg, day)),
         '第1天重启缺按实际放行顺序可定位的未发备课项')
    if not continuation:
        item = plan.get(sealed_item_filename(candidate))
        need(item, '第1天重启所选封存项缺当日原备课登记')
        _, issues = lesson_metadata(sess, item['kind'], item['stage'], item['source'], item['body'], rules(), plan=plan)
        need(not issues, '下一备课项未通过段内规则：' + '；'.join(issue['msg'] for issue in issues))
    return candidate


def resolve_opening_position(rt, receipt, sess, reg, brief_program, done):
    """为开课前后检与接手报告投影同一份只读停点。"""
    day = sess['day']
    current_day = rt.get('day')
    formal = rt.get('formalStarted') is True
    restart = brief_program.restart_active(rt)
    plan_progress, focus, selection = brief_program.opening_plan(reg, rt, receipt, day, done)
    need(selection or (formal and brief_program.day_activities(reg, day)),
         '简报缺原日表选段：第%d天没有可定位的登记活动' % day)
    position = dict(day=day, plan=selection, plan_progress=plan_progress, plan_focus=focus, stop=None, pending=set(),
                    next=next_step_from(None, False, []))
    if not formal:
        return position

    owners = {stage['stageId']: (a['day'], a['activityId'])
              for a in reg['activities'] for stage in a['stages']}
    entries = {st['stageId']: st for st in day_stages(reg, current_day)}
    planned = list(entries)
    current = rt.get('currentStageId')
    need(receipt.get('day') == current_day and receipt.get('currentStageId') == current,
         '系统停点与可信只读回执不一致：第%d天' % current_day)
    need(receipt.get('alreadyClosed', False) == bool((rt.get('occupiedClock') or {}).get('closed')),
         '系统停点的封存状态与可信只读回执不一致：第%d天' % current_day)
    facts = rt.get('completedStages') or {}
    recorded = {row['stageId']: row['factDigest'] for row in receipt.get('recordedStages', [])}
    for stage in planned:
        fact = facts.get(stage, {})
        is_claimed = fact.get('complete') is True and fact.get('formal') is True
        if is_claimed or stage in recorded:
            need(stage in done and recorded.get(stage) == evidence.digest(fact),
                 '缺学习事件：第%d天，活动 %s，阶段 %s' % (current_day, owners[stage][1], stage))

    verify_opening_summaries(sess)
    questions, checks, unfrozen = {}, {}, {}
    index, received, _, issues = submission_events(sess, rt, reg, unfrozen,
                                                    question_events=questions, check_events=checks,
                                                    opening_restart=restart)
    need(not issues, '待提交作业或已交稿凭据未核清：' + '；'.join(issues))
    verify_opening_readings(sess, rt, reg, questions, restart)
    issues = unreceived_submission_issues(rt, index, received)
    need(not issues, '待提交作业或已交稿凭据未核清：' + '；'.join(issues))
    attempts = rt.get('activeAttempts') or {}
    active = {stage: attempt for stage, attempt in attempts.items() if attempt.get('writeClosed') is not True}
    pending = receipt['pendingCandidates']
    breaks = {row.get('reference') for row in pending if row.get('kind') == 'actual-breakpoint'}
    tasks = [r for r in sess['releases'] if r.get('类型') not in ('接手报告', '事务', '昨日改进', '续段开场')]
    last = tasks[-1] if tasks else {}
    closing = current_opening_close(sess, last)
    current_releases = day == current_day and any(r.get('阶段') in planned for r in tasks)
    progressed = bool(recorded or active or breaks or current_releases or
                      any(d == current_day for d, _ in questions))
    if current is None:
        need(not progressed, '系统停点缺失：第%d天已有实际课堂进度' % current_day)
    elif current not in planned:
        source_day = owners.get(current, (None, None))[0]
        need(source_day is not None and source_day < current_day and
             (not progressed or (current in breaks and rt.get('pendingWorkFromPreviousDay'))),
             '系统停点不属于当前有效阶段：第%d天，阶段 %s' % (current_day, current))
    if current in planned and not restart:
        # 结束书写与冻结之间，可信运行事务可先切到冻结阶段。原尝试的闭合凭据仍是必要的。
        later = max((planned.index(stage) for stage in {current, *recorded} if stage in planned), default=0)
        for stage in planned[:later]:
            if stage in done or (stage not in facts and not stage_has_message(reg, entries[stage])):
                continue
            attempt = attempts.get(stage, {})
            closed_write = (owners[stage] == owners[current] and attempt.get('writeClosed') is True
                            and attempt.get('writeCloseEvidence') and attempt.get('startedEvidence'))
            if not closed_write:
                need(facts.get(stage, {}).get('actualEvidence'),
                     '缺学习事件：第%d天，活动 %s，阶段 %s 位于当前停点之前' %
                     (current_day, owners[stage][1], stage))
                need(stage in breaks or stage in (rt.get('recoveryFailures') or {}),
                     '系统停点与日回执未完阶段不一致：第%d天，先处理 %s' % (current_day, stage))

    position['pending'] = pending_stage_ids(reg, receipt)
    if selection:
        position['stop'] = selection[2]['stageId']

    for stage, attempt in active.items():
        scope = owners.get(stage)
        attempt_id = attempt.get('attemptId')
        need(scope and scope[0] <= current_day and scope[1] == attempt.get('activityId') and
             attempt_id and attempt.get('startedEvidence'),
             '系统停点的开放尝试身份未核清：第%d天，阶段 %s' % (current_day, stage))
        need(stage == current,
             '系统停点与开放尝试不一致：第%d天，阶段 %s，尝试 %s' % (current_day, stage, attempt_id))
        need((scope[0], stage) in questions,
             '待提交作业缺发题凭据：第%d天，活动 %s，阶段 %s，尝试 %s' % (*scope, stage, attempt_id))

    current_is_freeze = entries.get(current, {}).get('kind') == 'freeze-draft'

    def linked_to_stop(stage, check=None):
        if owners[stage][0] != current_day or current_day == 1:
            return True  # 跨日带入和第1天旧稿补核另沿原凭据。
        return current in (stage, check) or (current_is_freeze and owners[current] == owners[stage])

    def in_restart_attempt(stage, attempt_id, source_day):
        owner_day, owner_id = owners[stage]
        attempt = attempts.get(stage, {})
        if not (restart and day == current_day == source_day == owner_day and
                (attempt.get('activityId'), attempt.get('attemptId')) == (owner_id, attempt_id)):
            return False
        if (attempt.get('writeCloseEvidence') or {}).get('historicalReconciliationOnly') is True:
            return False
        started = attempt.get('startedEvidence')
        attempt_start = started.get('observedStart') if isinstance(started, dict) else None
        restart_start = restart_started_at(rt)
        label = f'重启续段的作答尝试起点：阶段 {stage}，尝试 {attempt_id}'
        return evidence_time(attempt_start, label) >= evidence_time(restart_start, label)

    for stage, attempt in active.items():
        question = questions[owners[stage][0], stage]
        attempt_id = attempt['attemptId']
        if restart and day == current_day == owners[stage][0]:
            is_new_question = question['inRestart']
            is_new_attempt = in_restart_attempt(stage, attempt_id, day)
            need(is_new_question and is_new_attempt,
                 f'第{question["position"][1]}条题面与开放尝试不在同一重启轮次：阶段 {stage}，尝试 {attempt_id}')
        need(question['readingAttempts'] <= {attempt_id} and
             (not question['submissions'] or set(question['submissions'].values()) == {attempt_id}),
             f'第{question["position"][1]}条题面读题或已交稿与系统作答尝试不一致：阶段 {stage}')

    def match_restart_submission_stop(stage, attempt_id, expected, action):
        need(current == expected,
             f'系统停点与本次重启{action}的作答不一致：当前 {current}，应为 {expected}，作答阶段 {stage}，尝试 {attempt_id}')
        need(selection and selection[2]['stageId'] == expected,
             f'简报原日表与本次重启{action}的系统停点不一致：阶段 {expected}，尝试 {attempt_id}')

    pending_questions = []
    for (q_day, stage), question in questions.items():
        if q_day != day:
            continue
        previous = question['earlier']
        while previous:
            if not previous['submissions'] and (not restart or previous['inRestart']):
                raise GateError(f'阶段 {stage} 第{question["position"][1]}条再发前，第{previous["position"][1]}条未见同题收稿')
            previous = previous['earlier']
        if question['submissions']:
            continue
        owner = owners.get(stage)
        need(owner and owner[0] == day, '待提交作业的发题凭据缺登记活动：第%d天，阶段 %s' % (day, stage))
        if restart and day == current_day and not question['inRestart']:
            continue
        attempt = attempts.get(stage, {})
        prior_frozen = {ident for ident, items in received.items() if ident[3] == stage
                        and all(pos < question['position'] for pos, *_ in items)}
        if attempt and stage not in active:
            need(brief_program.closed_write_attempt(attempt, owner[1]),
                 f'第{question["position"][1]}条题面同段尝试缺闭合凭据：{stage}')
            need(any(ident[2] == attempt['attemptId'] for ident in prior_frozen)
                 or question_was_opened_after(question, attempt, 'activeAttempts'),
                 f'第{question["position"][1]}条题面与已闭合尝试缺同题收稿或新发先后证据：{stage}')
        need(not question['readingAttempts'] or stage in active,
             f'第{question["position"][1]}条题面的读题已绑定尝试，缺对应开放尝试或收稿：{stage}')
        if stage in done:
            fact = facts[stage]['actualEvidence']
            need(any((ident[2], ident[5]) == (fact.get('attemptId'), fact.get('draftVersionId')) for ident in prior_frozen)
                 or question_was_opened_after(question, facts[stage], 'completedStages'),
                 f'第{question["position"][1]}条题面与同段完成记录缺同题收稿或新发先后证据：{stage}')
        pending_questions.append((question['position'], stage, owner[1]))
    need(len(pending_questions) <= 1,
         '同日实收题面有多个未交稿停点：' + '、'.join(stage for _, stage, _ in pending_questions))
    outstanding = sorted(received.keys() - checks.keys())
    if closing:
        need(not (pending_questions or unfrozen or outstanding or active),
             '本续段收口与已有作答、收稿或待核稿冲突，须先核清后再定位')
    preserved_frozen = ''
    if unfrozen:
        need(not pending_questions,
             '已交待冻结的稿与另发的未答题面并存，须先核清各自收稿与新发题来源')
        waiting = []
        registered_restart_freeze = False
        for message, proof in unfrozen.items():
            binding = proof['binding']
            stage = binding['stage']
            owner = owners.get(stage)
            attempt = attempts.get(stage, {})
            need(owner and owner[1] == binding['activityId'] and owner[0] <= binding['day'] <= current_day and
                 attempt.get('attemptId') == binding['attemptId'],
                 '已交稿与系统作答尝试不一致：学生事件 %s，阶段 %s，尝试 %s' %
                 (message, stage, binding['attemptId']))
            need(linked_to_stop(stage), '系统停点与已交待冻结的作答不一致：阶段 %s，尝试 %s' %
                 (stage, binding['attemptId']))
            if in_restart_attempt(stage, binding['attemptId'], binding['day']) and (
                    attempt.get('writeClosed') is True or current != stage):
                freezes = {freeze for write, freeze in brief_program.registered_write_freezes(reg, day, owner[1])
                           if write == stage and owners.get(freeze) == owner}
                need(len(freezes) == 1 and brief_program.closed_write_attempt(attempt, owner[1]),
                     '已交待冻结的作答缺已登记的冻结阶段或闭合凭据：阶段 %s，尝试 %s' %
                     (stage, binding['attemptId']))
                match_restart_submission_stop(stage, binding['attemptId'], next(iter(freezes)), '已交待冻结')
                registered_restart_freeze = True
            waiting.append('学生事件 %s（活动 %s，作答阶段 %s，尝试 %s）' %
                           (message, binding['activityId'], stage, binding['attemptId']))
        if registered_restart_freeze:
            position['stop'] = current
        elif day == current_day and len(unfrozen) == 1:
            write_stage = next(iter(unfrozen.values()))['binding']['stage']
            if not (current_is_freeze and owners[current] == owners[write_stage]):
                position['stop'] = write_stage
        position['next'] = '下一步：先冻结已提交的最终稿，再单发核答（' + '、'.join(waiting) + '）'
        return position

    if outstanding:
        for ident in outstanding:
            need(ident[3] in owners and owners[ident[3]][1] == ident[1] and linked_to_stop(ident[3], ident[4]),
                 '系统停点与已冻结待核的作答不一致：作答阶段 %s，核答阶段 %s，尝试 %s' %
                 (ident[3], ident[4], ident[2]))
        waiting, issues = pending_frozen_details(reg, rt, outstanding)
        need(not issues, '已冻结作答未核清：' + '；'.join(issues))
        for ident in outstanding:
            write, check, attempt_id = ident[3], ident[4], ident[2]
            if any(in_restart_attempt(write, attempt_id, received_at[0]) for received_at, *_ in received[ident]):
                need(brief_program.closed_write_attempt(attempts[write], ident[1]),
                     f'本次重启已冻结待核的作答缺闭合凭据：阶段 {write}，尝试 {attempt_id}')
                match_restart_submission_stop(write, attempt_id, check, '已冻结待核')
        if pending_questions:
            new_at, stage, _ = pending_questions[0]
            need(all(pos < new_at for ident in outstanding for pos, *_ in received[ident]),
                 f'阶段 {stage} 的新题与另一稿的收稿先后待核')
            preserved_frozen = '另有已冻结原稿保留待核（' + '、'.join(waiting) + '）。'
        else:
            stages = {ident[4] for ident in outstanding}
            if len(stages) == 1:
                position['stop'] = next(iter(stages))
            position['next'] = '下一步：先单发已冻结原稿的核答（' + '、'.join(waiting) + '）'
            return position

    if pending_questions:
        _, stage, activity = pending_questions[0]
        question = questions[day, stage]
        if day == current_day:
            # 普通日允许讲解实收后仍停在同一讲解，到其紧随的接手写作段作答。
            same_lecture = (not restart and current == question['sourceStage'] and current in done
                            and owners.get(current) == owners[stage] and current in planned and stage in planned
                            and planned.index(current) + 1 == planned.index(stage))
            label = '本次重启' if restart else '普通日'
            need(current == stage or same_lecture,
                 f'系统停点与{label}已实收题面不一致：当前 {current}，应为 {stage}，活动 {activity}')
            selected = brief_program.day_plan_selection(reg, day, done, report_progress=plan_progress, focus=stage)
            need(selected and selected[2]['stageId'] == stage, f'简报原日表缺已实收题面阶段：{stage}')
            position.update(plan=selected, plan_focus=stage)
        position['stop'] = stage
        position['next'] = waiting_for_open_answer(stage, activity, active.get(stage, {}).get('attemptId')) + preserved_frozen
        return position

    if active:
        stage, = active
        a = active[stage]
        position['next'] = waiting_for_open_answer(stage, a['activityId'], a['attemptId'])
        return position

    latest = max(checks.values(), default=(0, 0))
    if latest[0] == day:
        following = sess['releases'][latest[1]:]
        if all(row.get('类型') in ('接手报告', '事务', '续段开场', '昨日改进', '规范答卷', '答疑', '收口')
               for row in following):
            stages = {ident[4] for ident, checked_at in checks.items() if checked_at == latest}
            need(len(stages) == 1, '已核作答与实际核答阶段不唯一：第%d天第%d条' % latest)
            need(not closing, '本续段收口与已核答后待继续的小结冲突，须先核清后再定位')
            stage, = stages
            position['stop'] = stage
            if day == current_day and stage == current:
                selected = brief_program.day_plan_selection(reg, day, done, focus=stage)
                need(selected and selected[2]['stageId'] == stage, '简报原日表缺已核答阶段：' + stage)
                position.update(plan=selected, plan_focus=stage)
            position['next'] = next_step_from('核答反馈', False, [])
            return position

    if closing:
        position['next'] = next_step_from('收口', False, [])
    elif restart and day == current_day and not focus:
        if not sess['releases'] and not rt.get('day1RestartReviewDeliveries'):
            position.update(stop='开场', next='下一步：按封存清单取重启开场白')
            return position
        candidate = restart_teaching_next(rt, receipt, sess, reg)
        if candidate:
            stage = candidate['阶段']
            selected = brief_program.day_plan_selection(reg, day, done, focus=stage)
            need(selected and selected[2]['stageId'] == stage, f'简报原日表缺未发备课项阶段：{stage}')
            filename = sealed_item_filename(candidate)
            action = (f'等学生说“继续”，核对原消息后单发本段小结和段尾 {filename}'
                      if candidate['类型'] == '小结' else
                      f'核准未发备课项 {filename}，按封存清单取用')
            position.update(plan=selected, plan_focus=stage, stop=stage, next='下一步：' + action)
    return position


def read_opening_plan(rt, receipt, day):
    """简报与闸门前后检读取同一投递记录并计算同一选段。"""
    brief_program = load_module('开课简报.py', 'gate831_brief_projection')
    sess = load_session(day)
    return opening_position(rt, receipt, sess, registry(), brief_program)


def waiting_for_open_answer(stage, activity, attempt):
    identity = f'活动 {activity}，作答阶段 {stage}'
    if attempt:
        identity += f'，尝试 {attempt}'
    return (f'下一步：等学生作答，不发新内容（{identity}）。'
            '已核对题面和既有收稿，本尝试是否有尚未登记的最新学生消息待核。')


def checked_brief_code(brief, runtime_state, receipt, sess):
    """核对显示给接手者的日号、实时停点、规则变化及简报标识。"""
    brief_program = load_module('开课简报.py', 'gate831_brief_verification')
    position = opening_position(runtime_state, receipt, sess, registry(), brief_program)
    expected = position['day']
    content, marker, report = brief.partition('\n## 八、接手报告（必须照做）\n')
    code = re.match(r'简报标识：([0-9a-f]{8})（生成于 (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) 北京时间', report)
    need(marker and code and hmac.compare_digest(code.group(1), sha_text(content)[:8]),
         '简报确认码与实际输出正文不符')
    need(re.findall(r'^## 五、第(\d+)天原日表与时间（', content, re.M) == [str(expected)],
         '简报日表与当前应上日号不一致')
    status, section, rules_text = content.partition('\n## 二、规则变化检查\n')
    need(section, '简报缺少当前规则变化节')
    rules_text, section, rest = rules_text.partition('\n## 三、必守规则摘要（每条注明原文出处，冲突以原文为准）\n')
    need(section, '简报规则变化节缺少结束标记')
    need(report == brief_program.report_footer(code.group(1), code.group(2)), '简报接手报告说明不一致')
    need(rules_text.rstrip('\n').splitlines() == brief_program.rule_status_lines(),
         '简报显示的规则变化与当前规则及复核基准不一致')
    digest, section, _ = rest.partition('\n## 四、用户约定')
    need(section and digest.rstrip('\n') == brief_program.DIGEST.rstrip('\n'),
         '简报现行规则摘要或发送闸门用法不一致')
    expected_handover = '\n'.join(brief_program.gate_handover(ROOT))
    need(status.endswith('\n' + expected_handover + '\n'), '简报缺少当前闸门日报交接或有效做法')
    formal = runtime_state.get('formalStarted') is True
    pending = []
    if formal:
        current_day = runtime_state.get('day')
        start_date = runtime_state.get('formalStartDate')
        closed = '（本日已封存）' if (runtime_state.get('occupiedClock') or {}).get('closed') is True else ''
        need(re.findall(r'^- 正式课：已开始，开始日 ([^\n]+?)，当前第(\d+)天(（本日已封存）)?；', status, re.M)
             == [(str(start_date), str(current_day), closed)], '简报课堂日号、开始日期或封存状态与运行账不一致')
        current = f"- 当前只读回执：状态 {receipt.get('status')}｜当前阶段 {receipt.get('currentStageId')}"
        need([line for line in status.splitlines() if line.startswith('- 当前只读回执：')] == [current],
             '简报停点与当前可信只读回执不一致')
        pending = receipt.get('pendingCandidates')
        need(isinstance(pending, list), '当前只读回执未完清单无效')
        expected_lines = brief_program.pending_lines('当前回执未完清单', pending)
        status_lines = status.splitlines()
        starts = [i for i, line in enumerate(status_lines) if line.startswith('- 当前回执未完清单 ')]
        ends = [i for i, line in enumerate(status_lines) if line.startswith('- 条件深化待完成（回执）：')]
        need(len(starts) == len(ends) == 1 and status_lines[starts[0]:ends[0]] == expected_lines,
             '简报未完清单与当前可信只读回执不一致')
        need(status_lines[ends[0]] == brief_program.value_line(
            '条件深化待完成（回执）', receipt.get('conditionalDepthPending'), 800), '简报深化停点与当前回执不一致')
        restart_lines = [line for line in status_lines if line.startswith(
            ('- 下一起点：', '- 已登记的第1天复习发送：'))]
        need(restart_lines == brief_program.restart_point_lines(runtime_state, pending),
             '简报重启起点与当前停点不一致')
        plan_lines = [line for line in status_lines if re.match(r'^- 第\d+天计划(?:恢复点|阶段均已完成)', line)]
        need([line for line in status_lines if line.startswith('- 闸门接续动作：')]
             == [brief_program.opening_action_line(position)], '简报闸门接续动作与当前停点不一致')
        if position['show_plan_resume']:
            need(plan_lines == [brief_program.plan_resume_line(expected, position['plan'])],
                 '简报计划恢复点与当前阶段不一致')
        else:
            need(not plan_lines, '简报含有不适用的计划恢复点')
    else:
        need('- 正式课：未开始（须用户明说“正式开课”）。今日恢复点：第1天第1项第1段。'
             in status.splitlines(), '简报停点与运行账未开课状态不一致')
    try:
        brief_program.verify_day_plan(content, expected, position['plan_steps'], position['plan'],
                                      runtime_state, pending, report_progress=position['plan_progress'])
    except ValueError as exc:
        raise GateError(str(exc)) from exc
    return code.group(1), position


# ───── 第二层：GitHub 服务器上的外部核验（用户 2026-11-28 07:06 同意两层方案）─────
# 授课会话经代理不能触发、改写或伪造 Actions 运行；闸门只认 github-actions 签出的“核验831”检查。
# 核验程序与工作流的版本固定在此；改动它们会被外部核验列入“待另一端复核”。
EXTERNAL_CHECK = '核验831'
EXTERNAL_FILES = {'.github/workflows/verify-831.yml': '0fa61e5a2771731bbe56fd0f4434a2e51379c0d8aec81c75a78b09091fe8fc8e',
                  '发送闸门/外部校验/核验.py': 'd304d10f66e046181d886783a397f7a5310b92d182fe96049140db14b253ff61'}
EXTERNAL_REMOTES = frozenset(base + suffix for base in (
    'https://github.com/aren3509-gif/831', 'git@github.com:aren3509-gif/831',
    'ssh://git@github.com/aren3509-gif/831') for suffix in ('', '.git'))


def github_json(path):
    out = subprocess.run(['gh', 'api', '--hostname', 'github.com', path], capture_output=True, text=True, timeout=60)
    need(out.returncode == 0, 'GitHub 接口不可达：' + (out.stderr or '').strip()[:200])
    return json.loads(out.stdout)


def external_check_problems(commit, *, classroom=False):
    """返回空列表表示该提交已由 GitHub 服务器上的外部核验通过；非指定仓库不能出具此项证明。"""
    url = git('remote', 'get-url', 'origin').strip()
    if url not in EXTERNAL_REMOTES:
        if classroom:
            common = load_module('发送闸门/本地宿主/隔离.py', 'gate831_isolation')
            try:
                _, checkout, _ = common.sandbox(ROOT.parent)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            else:
                if checkout == ROOT:
                    return []  # 已隔离的演练开课；不得据此签发 GitHub 外部核验结果。
        return ['外部核验须连接指定的 GitHub 仓库 aren3509-gif/831']
    probs = []
    for name, expected in EXTERNAL_FILES.items():
        blob = git('show', commit + ':' + name, check=False, binary=True)
        if hashlib.sha256(blob).hexdigest() != expected:
            probs.append('外部核验程序或工作流与闸门固定版本不同：' + name)
    try:
        runs = github_json('repos/aren3509-gif/831/commits/' + commit + '/check-runs?check_name=' + urllib.parse.quote(EXTERNAL_CHECK))
    except (GateError, ValueError, OSError, subprocess.SubprocessError) as exc:
        return probs + ['查不到外部核验结果：' + str(exc)]
    good = [r for r in runs.get('check_runs', []) if r.get('name') == EXTERNAL_CHECK and r.get('app', {}).get('slug') == 'github-actions'
            and r.get('head_sha') == commit and r.get('status') == 'completed']
    if not good:
        probs.append('提交 ' + commit[:8] + ' 尚无 GitHub 服务器上的外部核验结果（推送后约两分钟出结果）')
    elif good[0].get('conclusion') != 'success':
        probs.append('提交 ' + commit[:8] + ' 外部核验未通过：' + str(good[0].get('html_url', '')))
    return probs


def cmd_external_check(a):
    commit = git('rev-parse', a.commit).strip()
    probs = external_check_problems(commit)
    for x in probs:
        print('✗ ' + x)
    print('外部核验通过：' + commit if not probs else '外部核验未通过')
    return 0 if not probs else 1


# 数学二教训（S3）：只认一句明确的肯定指令。否定、疑问、引用、多个课次号都不算口令，
# 例如“先别开始第3天”“如果要开始第3天应该怎么说？”“他说‘开始第3天’”“开始第3天还是第4天”。
NEGATION = re.compile(r'(先别|别|不要|不用|暂不|暂时不|不必|不想|没让|没说|不是要|取消)\s*[^，。！？,.!?]{0,6}?(开始|继续|重启|重发|重新|倒回|回到|退回)')
QUESTION = re.compile(r'[？?]|吗[。！!]?$|怎么|如何|是否|能不能|可不可以|要不要|该不该|应该.{0,4}说')
QUOTED = re.compile(r'[“”"「」『』‘’]')


def command_problems(words, label):
    text = (words or '').strip()
    probs = []
    if NEGATION.search(text):
        probs.append(label + '含否定词，不是指令')
    if QUESTION.search(text):
        probs.append(label + '是疑问或询问说法，不是指令')
    if QUOTED.search(text):
        probs.append(label + '带引号，像是转述或引用，不是本人当次指令')
    if len(set(re.findall(r'第\s*(\d+)\s*[天条段]', text))) > 1:
        probs.append(label + '同时出现多个课次或条号')
    return probs


def backtrack_ordinal(text):
    """读课堂实际使用的阿拉伯数字、全角数字及中文序数。"""
    digits = unicodedata.normalize('NFKC', text)
    if re.fullmatch(r'[1-9][0-9]{0,8}', digits):
        return int(digits)
    chinese = '零一二三四五六七八九'
    if digits in chinese[1:] or digits == '两':
        return chinese.index(digits) if digits != '两' else 2
    units = re.fullmatch(r'([一二两三四五六七八九]百)?([一二三四五六七八九]?十)?'
                         r'(零?[一二三四五六七八九])?', digits)
    if not units or not any(units.groups()):
        return None
    hundreds, tens, ones = units.groups()
    if not (hundreds or tens):
        return None
    if (tens or '').startswith('十') and hundreds:
        return None
    if ones and ones.startswith('零') != bool(hundreds and not tens):
        return None
    return ((200 if hundreds[0] == '两' else chinese.index(hundreds[0]) * 100) if hundreds else 0) + (
        (chinese.index(tens[0]) if len(tens) == 2 else 1) * 10 if tens else 0) + (
        chinese.index(ones[-1]) if ones else 0)


def backtrack_origin(reg, sess, stage, words, student_previous):
    """把本次原话解析为唯一的当日原放行及其实际投递身份。"""
    words = (words or '').strip(' \t')
    if not words:
        return None, None
    need(isinstance(student_previous, str) and words == student_previous.strip(' \t'),
         '倒退原话须逐字使用学生上条完整消息')
    command = re.fullmatch(r'(?:请(?:你)?[ \t]*)?(?:我们[ \t]*)?(?:先[ \t]*)?(?:把课[ \t]*)?'
                           r'(?P<verb>倒退到?|退回到?|倒回到?|回到|返回到?|回去看|重发|重讲|重新讲|再讲|重新发)'
                           r'[ \t]*'
                           r'([^。！!？?，,；;\r\n\v\f\u0085\u2028\u2029]+?)(?:吧)?[。！!]?', words)
    need(command, '倒退须是单句明确指令，请指明当日原课堂条号、课段或登记目标')
    target = command.group(2).strip()
    ordinal = re.fullmatch(r'(?:(?:第[ \t]*([0-9０-９一二两三四五六七八九十百零]+)[ \t]*天)[ \t·]*)?'
                           r'第[ \t]*([0-9０-９一二两三四五六七八九十百零]+)[ \t]*([条段块])'
                           r'(?:[ \t]*(?:讲解|正文))?', target)
    if command['verb'] in ('重发', '重讲', '重新讲', '再讲', '重新发'):
        need(ordinal and ordinal[3] in ('段', '块'), '请用原号重发入口办理课堂条号，或指明本日原课段')
    day = sess['day']
    originals = [row for row in sess['releases'] if row.get('day') == day and row.get('阶段')
                 and row.get('类型') not in ('事务', '接手报告', '开场', '续段开场', '收口')
                 and not row.get('重发原条') and not sealed_lesson_backtrack(row)]
    sections = {}
    if not ordinal or ordinal[3] != '条':
        legacy = any(row.get('课段') is None and (row.get('来源') or '').startswith('材料 ') for row in originals)
        plan = prepared_plan(day) if legacy else {}
        sections = {row['M']: meta for row, meta in lesson_body_records(dict(sess, releases=originals), plan)
                    if not meta.get('companionFigure')}
    if ordinal:
        need(not ordinal[1] or backtrack_ordinal(ordinal[1]) == day, '倒退原话所指课程日与本次会话不同')
        number = backtrack_ordinal(ordinal[2])
        if ordinal[3] == '条':
            candidates = [row for row in originals if classroom_number(row) == number]
        else:
            candidates = [row for row in originals if
                          number is not None and sections.get(row['M'], {}).get('index') == number]
        need(len(candidates) == 1, '倒退原话没有指明唯一的当日原课堂条号或课段')
    else:
        names = stage_names(reg)
        stages = {row['stageId'] for row in day_stages(reg, day)
                  if target in (row.get('title'), row.get('activityTitle'), names.get(row['stageId']))}
        matches = [row for row in originals if row['阶段'] in stages]
        need({row['阶段'] for row in matches} == {stage}, '倒退原话未指向唯一的当日已发登记目标')
        # 回到目标从该目标正文开头接起。多套正文都可能是开头时，须指明原课堂条号。
        candidates = [row for row in matches if sections.get(row['M'], {}).get('index') == 1]
        if not candidates and len(matches) == 1 and matches[0]['M'] not in sections:
            candidates = matches
        need(len(candidates) == 1, '倒退原话未指明唯一的登记目标正文开头，请指明当日原课堂条号')
    original = candidates[0]
    need(original['阶段'] == stage, '倒退原话指向的原放行与本次草稿或封存成品不同')
    try:
        receipts = existing_delivery_receipts(sess)
    except (GateError, TypeError, KeyError, ValueError) as exc:
        raise GateError('倒退原话所指的原放行缺实际投递回执：' + str(exc)) from exc
    position = original['M'] - 1
    need(0 <= position < len(receipts), '倒退原话所指的原放行缺实际投递回执')
    return original, summary_release_identity(original, receipts[position])


def backtrack_for_entry(reg, sess, stage, words, student_previous, *, sealed=None):
    try:
        original, binding = backtrack_origin(reg, sess, stage, words, student_previous)
        if original is not None and sealed is not None:
            need(original.get('封存序号') == sealed['序号']
                 and all(original.get(key) == sealed[key] for key in ('来源', '草稿SHA256', '正文SHA256')),
                 '倒退原话指向的原放行与本次草稿或封存成品不同')
        return binding, []
    except GateError as exc:
        return None, [hit('F21', str(exc))]


def opening_command_problems(words, patterns):
    problems = command_problems(words, '开课原话')
    text = (words or '').strip()
    command = re.sub(r'[。！!]$', '', text).rstrip()
    if not problems and (len(text.splitlines()) != 1 or not any(re.fullmatch(p, command) for p in patterns)):
        problems.append('须使用当次完整开课口令，例如“开始第N天”或“开始今天的课”')
    return problems


def cmd_environment(a):
    """数学二教训 J3：新检出先实跑一条公式排版、一张图的留白检查和经济学双算，借用的依赖要报出版本。"""
    rows, bad = [], []
    def check(name, ok, detail=''):
        rows.append(('✓ ' if ok else '✗ ') + name + ('：' + detail if detail else ''))
        if not ok:
            bad.append(name)
    check('Python', sys.version_info >= (3, 10), sys.version.split()[0])
    try:
        import playwright
        from importlib.metadata import version
        check('Playwright（Python）', True, version('playwright'))
    except Exception as exc:
        check('Playwright（Python）', False, str(exc))
    check('Chrome/Chromium', bool(chrome_path()), chrome_path() or '未找到')
    try:
        import sympy
        rows.append('· sympy（可选，有则双算）：' + sympy.__version__)
    except ImportError:
        rows.append('· sympy（可选）：未装，经济学核验只用标准库精确重算')
    try:
        widths = measure_widths(['预算约束写成 \\(0.1t+0.25s\\le1\\)，分式写成 \\(\\frac{1}{0.1}=10\\)。'])
        check('公式实排（四宽）', widths is not None, '' if widths is not None else '排版引擎不可用')
    except Exception as exc:
        check('公式实排（四宽）', False, str(exc)[:200])
    try:
        economics.reference_results()
        check('经济学独立重算', True)
    except Exception as exc:
        check('经济学独立重算', False, str(exc)[:200])
    figures = sorted(figure_registry(registry()))
    sample = next((f for f in figures if f.endswith('.png') and (ROOT / f).is_file()), None)
    if sample:
        try:
            margins.edge_ink((ROOT / sample).read_bytes())
            check('图片留白检查', True, sample)
        except Exception as exc:
            check('图片留白检查', False, str(exc)[:200])
    image_test = subprocess.run([sys.executable, '-B', str(G / '本地宿主/留白图回归.py')],
                                capture_output=True, text=True)
    check('留白图准入、四宽收件与下一条读回', image_test.returncode == 0,
          image_test.stderr.strip()[-600:] if image_test.returncode else '')
    for side in ('GPT', 'Claude'):
        host = subprocess.run([sys.executable, '-B', str(G / '本地宿主/启动.py'), '状态', '--端', side],
                              capture_output=True, text=True)
        name = '本地宿主（' + side + '）'
        detail = (host.stdout.strip() or host.stderr.strip())[-600:]
        if host.returncode == 1 and detail.startswith('未运行：' + side + '（'):
            rows.append('· ' + name + '：' + detail)
        else:
            check(name, host.returncode == 0 and detail.startswith('运行中：' + side + '（'),
                  detail or '宿主状态命令没有输出')
    print('\n'.join(rows))
    print('环境自检通过' if not bad else '环境自检未通过：' + '、'.join(bad))
    return 0 if not bad else 1


def cmd_open(a):
    R = rules()
    probs0 = opening_command_problems(a.words, R['开课口令'])
    need(not probs0, '；'.join(probs0) + '。认不出时照实告诉用户该怎么说，不替用户改写。')
    need(a.side in ('Claude', 'GPT'), '端只能写 Claude 或 GPT')
    runtime_sha = sha_file(ROOT / RUNTIME)
    rt = runtime()
    day, advancing = expected_day(rt)
    m = re.search(r'第\s*(\d+)\s*天', a.words)
    if m and int(m.group(1)) != day:
        print('提示：用户说第%s天，系统记录应上第%d天；先告诉用户，不开课。' % (m.group(1), day))
        return 1
    seal_path=PREP/('第%02d天'%day)/'封存清单.json'
    try:
        verify_capability(a.side)
        hold_authority(a.side)
    except (evidence.EvidenceError,GateError) as exc:
        missing='；第%d天尚无整日封存，课外运行“备课 %d”并完成审查'%(day,day) if not seal_path.is_file() else ''
        raise GateError('第%d天开课前检未通过：%s%s'%(day,str(exc),missing)) from exc
    need(seal_path.is_file(),'第%d天尚无整日封存，在未上课时运行“备课 %d”，经审查后再封存'%(day,day))
    s = load_session(day)
    remote_session(s)
    probs = self_test(day, committed=True)
    probs += backtrace_problems()
    probs += external_check_problems(git('rev-parse', 'HEAD').strip(), classroom=True)
    tok = token()
    if not tok:
        probs.append('本检出没有授课权会话令牌：先运行 协作同步.py start')
    if probs:
        print('第%d天开课自检未过。若封存失效，请在课外运行“备课 %d”并重审后封存：'%(day,day))
        for x in probs[:80]:
            print('  ' + x)
        if len(probs) > 80:
            print('  ……共 %d 条' % len(probs))
        return 1
    prev = load_session(day - 1) if day > 1 and a.confirm and rt.get('day') == day else None
    if prev:
        lost = lost_activities(prev, day)
        if lost:
            print('换天会丢掉前一天没讲完的活动，不开课：' + '、'.join(lost[:10]))
            return 1
    version = rules_version()
    brief = subprocess.run([sys.executable, '-B', str(ROOT / '开课简报.py')], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    receipt = receipt_now() if rt.get('formalStarted') else {}
    code, position = checked_brief_code(brief, rt, receipt, s)
    need(runtime_sha == sha_file(ROOT / RUNTIME) and version == rules_version() and s == load_session(day),
         '核对简报期间运行账、会话或规则发生变化，须重读')
    print(f"【教师侧·开课·只读停点】第{day}天，简报 {code}，{position['stop'] or '开场'}。{position['next']}", file=sys.stderr)
    gate_file = git_dir() / '831-gate-open.json'
    request = dict(day=day, words=a.words, side=a.side, briefCode=code,
                   runtimeSHA256=runtime_sha, rulesVersion=version)
    if not a.confirm:
        check = native_ok(a.side, 'preflight-open', request)
        need(check.get('userMessageId'), '须有实际开课原话的宿主消息号')
        preflight = dict(request=request, original=check['userMessageId'])
        if advancing:
            preflight['carryover'] = day_carryover_preimage(rt, rt['occupiedClock'])
        save_json(gate_file, preflight)
        print('前检通过，请在原可信事务完成后运行开课后检。')
        return 0
    need(gate_file.is_file(), '开课后检缺少前检记录')
    pre = load_json(gate_file)
    need(all(pre['request'].get(k) == request[k] for k in ('day', 'side', 'words', 'rulesVersion')),
         '前检与后检的日号、端、口令或规则版本不一致')
    clock = rt.get('occupiedClock') or {}
    need(rt.get('day') == day and not advancing and clock and not clock.get('closed'), '原可信事务尚未打开当天时钟')
    if 'carryover' in pre:
        archived = (rt.get('occupiedClockHistory') or {}).get(str(day - 1), {})
        need(pre['carryover'] == day_carryover_preimage(rt, archived),
             '次日原封存欠项、原稿或输出事实与开课前像不一致')
    check = native_ok(a.side, 'verify-original-open', dict(preflight=pre,current=request))
    event = check.get('openingEventId')
    need(event and check.get('userMessageId') == pre['original'] and check.get('briefCode') == request['briefCode'], '开课事务、简报或学生口令未绑定')
    if not any(x.get('宿主开课事件') == event for x in s['segments']):
        s['segments'].append(dict(at=now(), 原话=a.words, 端=a.side, 宿主开课事件=event, 开始前放行数=len(s['releases'])))
    s.update(side=a.side,state='open')
    save_session(s)
    body = handover_report(s, position, request['briefCode'])
    p = SESS / '草稿' / ('第%02d天' % day) / ('接手-' + sha_text(str(event)) + '.md')
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = '---\n类型：接手报告\n来源：原简报\n---\n' + body
    p.write_bytes(raw.encode())
    m, _ = do_release(s, '接手报告', '', body, rel(p), sha_text(raw), '原简报', [], R, dict(宿主开课事件=event))
    gate_file.unlink()
    print_delivery(body, day, m)
    return 0


def handover_report(s, position, code):
    R = rules()
    names = stage_names(registry())
    pend = [names.get(x, x) for x in sorted(position['pending'])]
    stop = position['stop']
    return R['接手报告模板'].format(天=s['day'], 停点=names.get(stop, stop) or '无', 未完成='、'.join(pend) or '无',
                                  端=s['side'], 条=len(s['releases']) + 1, 确认码=code) + '｜' + position['next']


def next_step_from(kind, bound, wait):
    if wait:
        return '下一步：学生已交的作答先单发核答（' + '、'.join(wait) + '）'
    if kind in ('核答反馈', '核答材料', '纯判定'):
        return '下一步：等学生说“继续”，再单发小结和段尾'
    if kind in ('净题', '接手题') or bound:
        return '下一步：等学生作答，不发新内容'
    if kind == '收口':
        return '下一步：日结'
    return '下一步：按封存清单取下一份'


def day_carryover_preimage(rt, clock):
    records = {key: rt.get(key) for key in (
        'frozenDrafts', 'frozenDraftHistory', 'activeAttempts', 'completedStages', 'assessments',
        'currentGoalAssessments', 'deliveryRoundChecks')}
    return dict(closedSHA256=clock.get('closedSHA256'), recordsSHA256=evidence.digest(records))


def lost_activities(prev, day):
    return missing_carried(prev,day,registry(),runtime(),receipt_now())


def missing_carried(prev, day, reg, rt, receipt):
    previous_day = prev['day']
    archived = (rt.get('occupiedClockHistory') or {}).get(str(previous_day), {})
    transition = rt.get('dayTransitionEvidence') or {}
    sealed_work = (archived.get('closeEvidence') or {}).get('pendingWork')
    recovery = class_gate().recovery
    if (not archived.get('closed') or not isinstance(sealed_work, list)
            or archived.get('closedSHA256') != recovery.object_sha(
                {key: value for key, value in archived.items() if key != 'closedSHA256'})
            or transition.get('previousClosedSHA256') != archived['closedSHA256']
            or transition.get('sourceConfigSHA256') != reg.get('sourceConfigSHA256')
            or transition.get('pendingWorkCarried') != sealed_work
            or rt.get('pendingWorkFromPreviousDay') != sealed_work):
        return ['原封存欠项、次日可信回执或实际带入原件不一致']
    previous = {s['stageId'] for s in day_stages(reg, prev['day']) if stage_has_message(reg,s)}
    done = {sid for sid, fact in (rt.get('completedStages') or {}).items()
            if fact.get('formal') is True and fact.get('complete') is True and fact.get('actualEvidence')}
    # 部分块已发送不会完成快照中的活动；完成阶段只取可信运行账。

    carried = previous & pending_stage_ids(reg,receipt) if rt.get('day') == day else set()
    return sorted(previous - done - carried)

def cmd_seal(a):
    """封存第N天：逐条程序检查、来源一致、两份审查，写封存清单。"""
    day = a.day
    need(not any(load_json(f).get('state') in ('open','待换日','日结中') for f in SESS.glob('第*天.json')), '课中不能封存')
    R = rules()
    reg = registry()
    d = PREP / ('第%02d天' % day)
    drafts = sorted(x for x in d.glob('*.md'))
    need(drafts, d.as_posix() + ' 下没有草稿')
    plan = prepared_plan(day)
    previous = last_saved_seal(d)
    prior_by_path = {it['草稿']:it for it in previous.get('items', [])}
    version = rules_version(R)
    need(set(plan) == {p.name for p in drafts}, '候选日稿件清单与当天的实际登记计划不同')
    items, bad = [], []
    premeasure(read_draft(p)[3] for p in drafts)
    for i, p in enumerate(drafts, 1):
        p, raw, h, body = read_draft(p)
        typ, stage, source = h.get('类型', ''), h.get('阶段', ''), h.get('来源', '')
        confirm_prepared(p, h, body, plan)
        need(typ != '接手题', '新封存的接手题须有同目标原讲解及完整原题合为一份')
        need(typ in SEALED_TYPES, p.name + '：类型不能封存：' + typ)
        mid = None
        mm = re.match(r'^材料\s+(\S+)｜', source)
        if mm:
            mid = mm.group(1)
        m = material_by_id(reg, mid) if mid else None
        originals = original_sentences(reg, m) if m and typ == '净题' else set()
        hits = admitted_equal(source, body, reg, live=False, stage=stage, day=day)
        src_sha = project_source(source, reg, day)[1]
        bh, extra, wrec = body_checks(body, typ, day, R,reg,m,'',False,originals,first_block=is_first_block(source),stage=stage,source=source,draft_header=h)
        hits += bh
        n = required_reviews(typ, extra, True)
        revs = []
        packets, supplements, history, original_version = {}, [], [], version
        cold_capture = {}
        applicable_questions = {}
        if n and not hits:
            prior = prior_by_path.get(rel(p), {})
            original_issues = retained_review_issues(review_files(prior))
            if original_issues:
                bad.append((p.name, [hit('F26', why) for why in original_issues]))
                continue
            history = list(prior.get('历史审单', []))
            retired = {(r['file'], r['sha256']) for r in history}
            prior_files = {r['file']:r['sha256'] for r in prior.get('审查', [])}
            same_draft = prior.get('草稿SHA256') == sha_text(raw) and prior.get('来源SHA256') == src_sha
            fresh = []
            for f in sibling_reviews(p):
                try:
                    rv = review_candidate(f, sha_text(raw))
                except (GateError, OSError, ValueError, KeyError) as exc:
                    hits.append(hit('F26', f.name + '：' + str(exc)))
                    continue
                if rv is None:
                    continue
                path, digest = rel(f), sha_file(f)
                if ((path,digest) not in retired and digest != prior_files.get(path)
                        and rv.get('草稿SHA256') == sha_text(raw)):
                    fresh.append(f)
            reuse = same_draft and prior_files and not fresh
            if reuse:
                prior = recover_original_packets(prior, plan)
                current = make_packet(p, plan=plan)
                applicable_questions = packet_fingerprints(current)
                packets = prior['原签审查包']
                original_version = prior['原审规则版本']
                revs, rh = reviews_for(p, raw, body, typ, n, 'GPT' if day>1 else None, True, plan, archived=packets)
                rh += sealed_canary_retirement_hits(prior)
                rh += current_figure_review_hits(body, revs)
                if not rh and review_rows_match(revs, prior['审查']):
                    supplements, rh = supplementary_reviews(prior, current, stored_review_side(revs), reseal=True, plan=plan)
                    if not rh:
                        rh = [hit('F26', why) for why in cold_read_check(p, raw, body, h, revs, capture=cold_capture)]
                elif not rh:
                    rh = [hit('F26','原签宿主运行或身份与上次封存不同')]
            else:
                old = prior.get('审查', []) + prior.get('补审', [])
                history.extend({k:r[k] for k in ('file','sha256','runId','challengeId') if k in r} for r in old if 'runId' in r)
                revs, rh = reviews_for(p,raw,body,typ,n,'GPT' if day>1 else None,True,plan,capture=packets,files=fresh,
                                       cold_capture=cold_capture)
                if packets:
                    applicable_questions = packet_fingerprints(decode_review_packet(next(iter(packets.values()))))
                if any({r.get(k) for r in revs} & {r[k] for r in history if k in r} for k in ('runId', 'challengeId')):
                    rh.append(hit('F26','重新全审不得复用历史审查运行'))
            hits += rh
            sides = {load_json(ROOT / r['file']).get('审查端') for r in revs}
            if revs and len(sides) != 1:
                hits.append(hit('F26', '两份封存审查须来自同一封存端'))
        if hits:
            bad.append((p.name, hits))
            continue
        gold=economics_evidence(raw,body,typ,stage,source,stored_review_side(revs),revs)
        prep=preparation_attestation(day,raw,h,revs)
        items.append(dict(序号=i, 草稿=rel(p), 草稿SHA256=sha_text(raw), 正文SHA256=sha_text(body), 类型=typ, 阶段=stage,
                          材料=mid, 来源=source, 来源SHA256=src_sha, 备课核验=prep,经济学核验=gold, 审查=revs, 宽度=wrec,
                          规则版本=version, 原审规则版本=original_version, 原签审查包=packets, 补审=supplements,
                          历史审单=history, 封存适用审查项=applicable_questions, **cold_capture))
        if plan[p.name].get('接手题绑定'):
            items[-1]['接手题绑定'] = plan[p.name]['接手题绑定']
    if bad:
        print('封存未通过：')
        for name, hits in bad:
            print(' ' + name)
            for x in hits[:12]:
                print('   [%s] %s%s' % (x['code'], x['msg'], ('　｜' + x['at']) if x.get('at') else ''))
        return 1
    missing = sealed_coverage(day, reg, items, plan)
    need(not missing, '；'.join(missing))
    need(rules_version(R) == version, '封存期间规则版本变化，请重新核验')
    save_json(d / '封存清单.json', dict(day=day, sealedAt=now(), 规则版本=version, items=items))
    print('第%d天封存 %d 条。' % (day, len(items)))
    return 0


# ───────────────────────── 保存对账、回溯核查、日结、接管 ─────────────────────────
CLASS_FACT_PATTERNS = [r'^学习记录/', r'^手机课堂记录/D\d+课堂时序\.md$', r'^手机课堂记录/D\d+-']
ANSWER_FILE = r'^手机课堂记录/D\d+-.*(原文|原稿|照片|最终稿|跟写|草稿).*\.(txt|md|jpg|jpeg|png)$'
DAYEND_PRODUCTS = [r'^手机课堂记录/(?:第\d+天|D\d+)日结-教师自查\.md$', r'^学习记录/个人档案/学习卡点与教学响应\.json$', r'^手机课堂记录/得分估计\.json$', r'^手机课堂记录/每周复盘\.md$']


def changed_vs_head(paths=None):
    return git_paths('status', '--porcelain', '--no-renames', '-z', '--untracked-files=all',
                     *(['--'] + paths if paths else []), status=True)


def is_class_fact(p):
    return p == RUNTIME or any(re.search(x, p) for x in CLASS_FACT_PATTERNS)


def checked_installation():
    if git('rev-parse','--is-shallow-repository').strip()=='true':
        git('fetch','--unshallow','origin',check=False)
    proof=evidence.locate_installation(ROOT,rules().get('装入提交',''))
    signers=Path('/etc/831/trusted-install-signers')
    if signers.exists():
        import stat
        for filename in (signers.parent,signers):
            mode=filename.lstat()
            need(mode.st_uid==0 and not stat.S_ISLNK(mode.st_mode) and not mode.st_mode&0o022,'安装签名信任配置的属主或权限错误')
        evidence.verify_installation_signature(ROOT,proof,signers)
    else:
        side=teaching_lock_at()['holder'] or 'GPT'
        grant=native_ok(side,'verify-installation',proof)
        need(grant.get('readbackVerified') is True and grant.get('independentInstallationReview') is True
             and grant.get('authorizedInstaller') and grant.get('boundPayloadSHA256')==evidence.digest(proof),
             '首次装入缺可信签字、独立复审或真实提交读回')
    return proof['commit']


def backtrace_problems():
    """6.3：闸门装入提交之后，每个提交要么只改授课权文件，要么带有相符的对账回执。"""
    try:
        base=checked_installation()
    except (evidence.EvidenceError,GateError,OSError,ValueError) as exc:
        return [str(exc)]
    commits = git('rev-list', '--reverse', base + '..HEAD').split()
    probs = []
    for c in commits:
        if len(git('rev-list','--parents','-n','1',c).split()) != 2:
            probs.append('提交 %s 不是单父可核回提交' % c[:8])
            continue
        try:
            files = git_paths('diff-tree', '--no-renames', '--no-commit-id', '--name-only', '-r', '-z', c)
        except GateError as exc:
            return probs + ['提交 %s 的历史路径无法核回：%s' % (c[:8], exc)]
        rest = [f for f in files if f not in (TEACHING_LOCK, '持有端.json')]
        if TEACHING_LOCK in files:
            parent=git('rev-parse',c+'^').strip()
            try:
                previous = teaching_lock_at(parent)
                current = teaching_lock_at(c)
            except (GateError, evidence.EvidenceError) as exc:
                probs.append(f'提交 {c[:8]} 的授课权变更无法核回：{exc}')
                continue
            if not evidence.lock_transition(previous,current):
                probs.append('提交 %s 的授课权历史、身份、令牌或事件转换不符'%c[:8])
        if '持有端.json' in files and (git('ls-tree',c,'--','持有端.json').strip() or TEACHING_LOCK not in files):
            probs.append('提交 %s 的旧锁变化缺正常迁移'%c[:8])
        if not rest:
            continue
        b = subprocess.run(['git', 'show', c + ':发送闸门/追加/对账回执.json'], cwd=ROOT, capture_output=True)
        a = subprocess.run(['git', 'show', c + '^:发送闸门/追加/对账回执.json'], cwd=ROOT, capture_output=True)
        new = json.loads(b.stdout.decode('utf-8'))['items'] if b.returncode == 0 else []
        old = json.loads(a.stdout.decode('utf-8'))['items'] if a.returncode == 0 else []
        added = new[len(old):]
        parent = git('rev-parse', c + '^').strip()
        if new[:len(old)] != old or len(added) != 1 or added[0].get('父提交') != parent:
            try:
                confirmed = historical_confirmation(c, parent, rest)
            except (GateError, evidence.EvidenceError) as exc:
                probs.append(f'提交 {c[:8]} 的历史补核无法核回：{exc}')
                continue
            if confirmed:
                continue
            probs.append('提交 %s 改了 %s 等文件，却没有带相符的对账回执（绕开了保存对账）' % (c[:8], rest[0]))
            continue
        want = added[0].get('文件', {})
        if set(want) != set(rest) - {'发送闸门/追加/对账回执.json'}:
            probs.append('提交 %s 的对账文件集与实际差分不同' % c[:8])
        for f in rest:
            if f == '发送闸门/追加/对账回执.json':
                continue
            blob = subprocess.run(['git', 'show', c + ':' + f], cwd=ROOT, capture_output=True)
            got = sha_bytes(blob.stdout) if blob.returncode == 0 else '已删除'
            if want.get(f) != got:
                probs.append('提交 %s 的文件 %s 与对账回执不符' % (c[:8], f))
    return probs


def head_session(day):
    session = head_json(rel(session_path(day)), default={'day': day, 'releases': [], 'segments': []})
    return checked_session_day(session, day)


def takeover_screenshot(row):
    name = row.get('截图')
    need(isinstance(name, str) and name.startswith('手机课堂记录/'), '接管截图路径不符')
    path = ROOT / name
    need(path.is_file() and not path.is_symlink() and rel(path) == name
         and sha_file(path) == row.get('sha256'), '接管截图缺失或字节已变：' + name)
    return name


def current_takeover_commit(side):
    hold_authority(side)
    lock = teaching_lock_at()
    history = lock.get('history') or []
    need(isinstance(history, list) and history and isinstance(history[-1], dict)
         and history[-1].get('event') == 'takeover' and history[-1].get('actor') == side,
         '当前授课权缺少接管记录')
    last_save = git('log', '-1', '--first-parent', '--format=%H', 'HEAD', '--',
                    rel(ADD / '对账回执.json')).strip()
    changes = git('log', '--first-parent', '--format=%H', 'HEAD', '--', TEACHING_LOCK).split()
    for commit in changes:
        lineage = git('rev-list', '--parents', '-n', '1', commit).split()
        if len(lineage) != 2:
            break
        current = teaching_lock_at(commit)
        previous = teaching_lock_at(lineage[1])
        if current.get('history') == previous.get('history'):
            continue  # 仅重写锁文件不能刷新旧接管。
        if current.get('history') != history or not evidence.lock_transition(previous, current):
            break
        need(not last_save or (last_save != commit and
             git('merge-base', last_save, commit, check=False).strip() == last_save),
             '当前接管须晚于最后保存回执')
        return commit, history[-1]
    raise GateError('当前接管缺少追加该事件的单父授课权提交')


def checked_takeover_receipts(sess, saved, log_head, events, logged, planned):
    rows = sess.get('接管回执', [])
    previous = saved.get('接管回执', [])
    need(isinstance(rows, list) and isinstance(previous, list) and rows[:len(previous)] == previous,
         '已保存的接管回执只许追加')
    if not rows:
        return set(), {}
    need(all(isinstance(row, dict) for row in rows), '接管回执格式不符')
    existing_delivery_receipts(sess)
    shots = {takeover_screenshot(row): row['sha256'] for row in rows}
    added = rows[len(previous):]
    if not added:
        return {row['record'] for row in rows}, shots
    side = sess['side']
    lock_commit, takeover = current_takeover_commit(side)
    takeover_at = _dt.datetime.fromisoformat(takeover.get('at', ''))
    need(takeover_at.tzinfo is not None and log_head, '接管缺接管时间或已核回的原放行日志')
    day = sess['day']
    event_index = {event['record']['M']: (i, event) for i, event in enumerate(events)
                   if event['kind'] == 'release' and event['record']['day'] == day}
    for row in added:
        number = row['record']
        need(number > len(saved['releases']) and (day, number) not in logged,
             '接管回执不能补到已保存或本端直接放行的记录')
        record = sess['releases'][number - 1]
        need(number in event_index and event_index[number][1]['record'] == record, '接管记录与原放行日志不符')
        sent = _dt.datetime.fromisoformat(record.get('at', ''))
        recovered = _dt.datetime.fromisoformat(row['宿主回执'].get('recoveredAt', ''))
        need(sent.tzinfo is not None and recovered.tzinfo is not None and sent <= takeover_at <= recovered,
             '接管截图和回执未落在原放行、持权接管和补记的先后范围')
        screenshot = row['截图']
        original_shot = head_bytes(screenshot)
        need(screenshot in planned or (original_shot is not None and sha_bytes(original_shot) == row['sha256']),
             '新接管截图未列入本次保存：' + screenshot)
        index, event = event_index[number]
        release_commit = git('rev-parse', '--verify', f'{log_head}~{len(events) - index - 1}').strip()
        payload = dict(row, event=event, takeoverCommit=lock_commit, takeover=takeover,
                       releaseCommit=release_commit, remoteRef=evidence.BRANCH)
        reply = native_ok(side, 'verify-takeover-receipt', payload)
        need(reply.get('readOnly') is True and reply.get('reconciledAtOriginalRevision') is True
             and reply.get('boundPayloadSHA256') == evidence.digest(payload),
             '接管回执未绑定原放行、截图和接管提交的独立原版本读回')
    return {row['record'] for row in rows}, shots


def review_save_problems(changed, planned_files):
    groups, problems = set(), []
    for name in changed:
        target = ROOT / name
        if not target.is_relative_to(PREP) and not target.is_relative_to(SESS):
            continue
        basename = target.name
        for prefix in REVIEW_ARTIFACT_PREFIXES:
            if basename.startswith(prefix):
                basename = basename[len(prefix):]
                if not REVIEW_NAME.fullmatch(basename):
                    problems.append('首收凭单名称无效：' + name)
                break
        if REVIEW_NAME.fullmatch(basename):
            groups.add(target.with_name(basename))
    for target in sorted(groups):
        try:
            first, rejection = checked_first_review(target)
            if first is None:
                continue
            original, receipt, rejected = review_artifacts(target)
            required = (target, original, receipt)
            if rejection is not None:
                required += (rejected,)
            for path in required:
                name = path.relative_to(ROOT).as_posix()
                if name not in planned_files and head_bytes(name) is None:
                    problems.append('首次审单及其凭单须同次明确列入保存：' + name)
        except (GateError, OSError, ValueError, KeyError) as exc:
            problems.append(target.relative_to(ROOT).as_posix() + '：' + str(exc))
    return problems


def reconcile(write_receipt, planned_files):
    """6.1 保存对账。planned_files：协作同步本次要保存的文件。返回问题列表。"""
    if rel(ADD / '回归样例.json') in planned_files:
        rejected = ['回归样例第%d条：%s' % (number, problem)
                    for number, _, _, problem in checked_regression_samples() if problem]
        if rejected:
            return rejected
    probs = []
    try:
        append_requirements()
    except (GateError,evidence.EvidenceError,OSError,ValueError) as exc:
        return ['课堂要求登记核验失败：'+str(exc)]
    R = rules()
    for kind, it in mapping_problems():
        probs.append('对照未确认或不合规：%s｜%s' % (kind, it['id']))
        if len(probs) > 20:
            break
    if sha_file(ROOT / SYNC) != R['协作同步SHA256']:
        probs.append('协作同步.py 与核心规则记录不符')
    for name in APPEND_FILES:
        f = ADD / name
        old = head_json(rel(f))
        if old is not None and (not f.is_file() or load_json(f).get('items', [])[:len(old.get('items', []))] != old.get('items', [])):
            probs.append('只许追加的文件被改动或删减：' + name)
    probs += backtrace_problems()
    for path in planned_files:
        f = ROOT / path
        need(not Path(path).is_absolute() and '..' not in Path(path).parts and f.resolve().is_relative_to(ROOT) and not f.is_symlink(),
             '保存只接受仓库内的明确文件')
    all_changes = set(changed_vs_head())
    changed = sorted(set(planned_files) & all_changes)
    probs.extend(review_save_problems(all_changes, planned_files))
    review_days = {m[1] for path in changed if (m := re.fullmatch(r'发送闸门/备课/(第\d+天)/[^/]+\.(?:审查|补审)-[^/]+\.json', path))}
    for folder in review_days:
        previous_seal = last_saved_seal(PREP / folder)
        for item in previous_seal.get('items', []):
            probs.extend(retained_review_issues([r for r in review_files(item) if r['file'] in changed]))
    for path in changed_vs_head(['发送闸门/会话/请求']):
        if path not in planned_files:
            probs.append('会话请求未列入保存：' + path)
    for path in changed:
        match = re.fullmatch(r'发送闸门/备课/第(\d+)天/封存清单.json',path)
        if match:
            _, valid, reasons = sealed_status(int(match[1]), planned=planned_files)
            if not valid:
                probs.extend(reasons)
    if '交接状态.md' in changed and any(is_class_fact(p) for p in changed):
        probs.append('课堂交接应记入闸门日报；请恢复本次交接状态.md的课堂改动')
    class_changed = [p for p in changed if is_class_fact(p)]
    rt = runtime()
    rt_head = head_json(RUNTIME, default={})
    day = rt.get('day')
    need(type(day) is int and day >= 1, '运行账缺少有效课程日')
    sess = load_session(day)
    log_head, events = None, []
    try:
        _, log_head, events = remote_session(sess, include_events=True)
    except (GateError,evidence.EvidenceError,OSError,ValueError) as exc:
        probs.append('远端放行日志未核回：' + str(exc))
    hs = head_session(day)
    progress_attachments = {}
    try:
        old_progress_count = len(hs.get('过程记录',[]))
        new_progress = progress_rows(sess,hs)[old_progress_count:]
        if new_progress and rel(session_path(day)) not in planned_files:
            probs.append('新学生过程记录未列入保存')
        sources = {item['sourceRef']:item['sha256'] for row in new_progress
                   for item in row['request']['studentMessage']['attachmentRefs']}
        for path in sorted(sources.keys() & all_changes):
            if head_bytes(path) is not None:
                probs.append('学生过程照片不能改写已保存原文件：'+path)
            elif path not in planned_files:
                probs.append('新学生过程照片原件未列入保存：'+path)
            else:
                progress_attachments[path] = sources[path]
    except (GateError,evidence.EvidenceError,OSError,TypeError,ValueError,KeyError) as exc:
        probs.append('学生过程记录未核回：'+str(exc))
    if hs['releases'] != sess['releases'][:len(hs['releases'])]:
        probs.append('会话放行记录只许追加：旧放行被改动或删减')
    saved_direct = hs.get('投递回执', [])
    direct = sess.get('投递回执', [])
    if not isinstance(saved_direct, list) or not isinstance(direct, list) or direct[:len(saved_direct)] != saved_direct:
        probs.append('已保存的直接投递回执只许追加：旧回执被改动或删减')
    new_rel = sess['releases'][len(hs['releases']):]
    if new_rel:
        required_data = set(rule_files()) | {rel(ADD/'课中新要求.json'), rel(ADD/'规则版本链.json')}
        for path in sorted(set(changed_vs_head()) & required_data - set(planned_files)):
            probs.append('本次放行的规则或要求数据未列入保存：' + path)
    class_changed = [p for p in class_changed if p not in progress_attachments]
    if class_changed:
        if not sess['segments']:
            probs.append('有课堂变化（%s），却没有第%d天会话' % (class_changed[0], day))
        elif not new_rel:
            probs.append('有课堂变化（%s），自上次保存以来却没有任何放行' % class_changed[0])
    log = local_log()
    logged = {(json.loads(line)['day'], json.loads(line)['M']) for line in log}
    recovered, takeover_shots = set(), {}
    try:
        recovered, takeover_shots = checked_takeover_receipts(sess, hs, log_head, events, logged, planned_files)
    except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
        probs.append('接管证据未核回：' + str(exc))
    changed_set = set(changed)
    previous_releases = []
    prior_sessions = list(prior_saved_sessions(day))
    for previous in prior_sessions:
        working = load_session(previous['day'])
        if working.get('过程记录',[]) != previous.get('过程记录',[]):
            probs.append('第%d天已保存的学生过程记录被改动或删减' % previous['day'])
        if working['releases'] != previous['releases']:
            probs.append('第%d天已保存的放行记录被改动或删减' % previous['day'])
        if working.get('投递回执', []) != previous.get('投递回执', []):
            probs.append('第%d天已保存的直接投递回执被改动或删减' % previous['day'])
        old_takeovers = previous.get('接管回执', [])
        if working.get('接管回执', []) != old_takeovers:
            probs.append('第%d天已保存的接管回执被改动或删减' % previous['day'])
        try:
            for row in old_takeovers:
                if row['截图'] in changed_set:
                    takeover_screenshot(row)
        except (GateError, OSError, ValueError, KeyError, TypeError) as exc:
            probs.append('既往接管截图未核回：' + str(exc))
        previous_releases.extend(r for r in previous['releases'] if r['草稿'] in changed_set)
    for previous in [*prior_sessions,hs]:
        for row in previous.get('过程记录',[]):
            for item in row['request']['studentMessage']['attachmentRefs']:
                path = item['sourceRef']
                if path in changed_set:
                    probs.append('已保存的学生过程照片原件发生变更：'+path)
    for r in previous_releases + sess['releases']:
        f = ROOT / r['草稿']
        if (r['day'] == day and r['M'] in recovered and not f.exists() and not f.is_symlink()
                and head_bytes(r['草稿']) is None):
            continue
        if not f.is_file() or sha_file(f) != r['草稿SHA256']:
            probs.append('第%d天第%d条放行核不回留档草稿：%s' % (r['day'], r['M'], r['草稿']))
        elif r in new_rel and r['草稿'] not in planned_files and changed_vs_head([r['草稿']]):
            probs.append('第%d条放行的草稿未列入保存：%s' % (r['M'], r['草稿']))
    for r in new_rel:
        if r['M'] in recovered:
            continue
        if (r['day'], r['M']) not in logged or r.get('hmac') != sign(r):
            probs.append('第%d条放行没有本地放行日志或校验不符（疑似手写）' % r['M'])
    for l in log:
        x = json.loads(l)
        if x['day'] == day and not any(r['M'] == x['M'] for r in sess['releases']):
            probs.append('本地日志里的第%d条放行不在会话里（被删）' % x['M'])
    probs += runtime_vs_releases(rt_head, rt, sess)
    probs += answers_vs_checks(rt_head, rt, sess, planned_files, takeover_shots,progress_attachments)
    probs += timeline_refs(sess, planned_files)
    probs += replay_new_releases(new_rel, hs, recovered, session=sess)
    for path, expected in progress_attachments.items():
        if not (ROOT/path).is_file() or sha_file(ROOT/path) != expected:
            probs.append('学生过程照片在核回期间发生变化：'+path)
    for path, expected in takeover_shots.items():
        if not (ROOT / path).is_file() or sha_file(ROOT / path) != expected:
            probs.append('接管截图在核回期间发生变化：' + path)
    if write_receipt and not probs:
        record_version()
        files = {}
        version_file = '发送闸门/追加/规则版本链.json'
        include = set(changed) | ({version_file} if changed_vs_head([version_file]) else set())
        for p in sorted(include):
            if p in ('发送闸门/追加/对账回执.json', '授课权.json'):
                continue
            f = ROOT / p
            files[p] = sha_file(f) if f.exists() else '已删除'
            need(p not in takeover_shots or files[p] == takeover_shots[p], '接管截图在写回执时发生变化：' + p)
        rows = load_json(ADD / '对账回执.json', default={'items': []})
        write_save_receipt(ADD / '对账回执.json', rows, git('rev-parse','HEAD').strip(), files)
    return probs


def write_save_receipt(path, rows, parent, files):
    existing = [r for r in rows['items'] if r.get('父提交') == parent]
    if existing:
        need(len(existing) == 1 and existing[0]['文件'] == files, '本父提交已有不同前像的对账回执')
        return
    rows['items'].append(dict(父提交=parent, 时间=now(), 文件=files))
    save_json(path, rows)


def stage_feedback_answer_sources(row, body, reg, rt, session):
    """从本条核答的逐稿原许可核回规范答卷，供阶段完成对账。"""
    typ = row.get('类型')
    if typ not in ('核答反馈', '核答材料') or row.get('正文SHA256') != sha_text(body):
        return ()
    parts = split_feedback_answer(body)
    entries = row.get('分稿核答') if typ == '核答材料' else [row]
    if not parts or not isinstance(entries, list) or not entries:
        return ()
    index = submission_index(rt, include_history=False)
    idents = []
    for entry in entries:
        if not isinstance(entry, dict):
            return ()
        ident = bind_submission(dict(entry, 阶段=row['阶段']), index, False)
        if ident is None or entry.get('作答绑定') != binding_fields(ident):
            return ()
        idents.append(ident)
    if len(set(idents)) != len(idents) or len({ident[1:3] for ident in idents}) != 1:
        return ()
    answer = row['规范答卷绑定']
    try:
        projections = feedback_answer_projections(answer)
        assessed = [binding_fields(ident) for ident in idents]
        if [p.get('作答绑定') for p in projections] != assessed:
            return ()
        assessed_versions = {binding['冻结键']: binding for binding in assessed}
        sources = None
        for ident, projection in zip(idents, projections):
            original = approved_answer_for_feedback(reg, rt, session, ident, live=False)
            required = original['requiredFrozenVersions']
            # 现场反馈只核本稿，联合封存核答须逐稿覆盖登记的完整集合。
            if typ == '核答材料' and assessed_versions != required:
                return ()
            if '所需冻结版本' in projection and projection['所需冻结版本'] != required:
                return ()
            if (answer['items'] != original['items'] or parts[1] != original['body']
                    or projection.get('bodySHA256') != sha_text(original['body'])
                    or (sources is not None and sources != original['source'])):
                return ()
            sources = original['source']
    except (GateError, TypeError):
        return ()
    return sources


def stage_completion_problems(reg,rt,session,stage):
    """完成阶段时对比源文件的所有应发字段块；已开始的条件性材料也须发完整。"""
    required=set()
    delivered=set()
    records = [r for r in session['releases'] if r.get('阶段') == stage or
               (r.get('接手题绑定') and stage in question_release_stages(r, reg))]
    activated={r.get('来源','').split('｜',1)[0].removeprefix('材料 ') for r in records}
    for row in records:
        if row.get('草稿'):
            path=ROOT/row['草稿']
            if not path.is_file():
                continue
            _,raw,h,body=read_draft(path)
            if h.get('阶段')!=row.get('阶段') or (row.get('草稿SHA256') and row['草稿SHA256']!=sha_text(raw)):
                continue
            source=h.get('来源','')
            recorded_source = source or ('当场' if row.get('类型') == '核答反馈' else '')
            if row.get('来源') and recorded_source != row['来源']:
                continue
            if row.get('规范答卷绑定'):
                if row['阶段'] != stage or h.get('类型') != row.get('类型') or row.get('草稿SHA256') != sha_text(raw):
                    continue
                answer_sources = stage_feedback_answer_sources(row, body, reg, rt, session)
                if not answer_sources:
                    continue
                for part in answer_sources:
                    _, _, units, material = project_source(part,reg,session['day'])
                    if material['stageId'] == stage:
                        activated.add(material['materialId'])
                        delivered.update(unit for unit in units if unit[0] == material['materialId'])
            if not source.startswith('材料 '):
                continue
            try:
                original,_,units,m=project_source(source,reg)
            except (GateError,OSError,ValueError):
                continue
            if not m or m['stageId'] != row.get('阶段') or body != original or (row.get('正文SHA256') and row['正文SHA256'] != sha_text(body)):
                continue
            if m['stageId'] == stage:
                activated.add(m['materialId'])
                delivered.update(unit for unit in units if unit[0] == m['materialId'])
            if HANDOFF_JOIN in source and row.get('接手题绑定'):
                prompt, _, prompt_units, question = project_source(source.split(HANDOFF_JOIN)[1],reg,row['day'])
                if question['stageId'] == stage and row['接手题绑定'] == [handoff_binding(question,prompt)]:
                    activated.add(question['materialId'])
                    delivered.update(prompt_units)
    cache={}
    for mat in reg['materials']:
        mid=mat['materialId']
        if mat.get('stageId')!=stage or mat.get('conditionalRecoveryOnly') and mid not in activated:
            continue
        fields,errs=material_fields(mat,cache)
        if errs:
            return ['阶段应发材料投影无效：'+mid]
        for i,f in enumerate(fields,1):
            required.update((mid,i,j) for j in range(1,len(blocks(f['text']))+1))
    if missing:=required-delivered:
        return ['运行账标记阶段完成，但仍有%d块应发原文没有对应放行：%s（例如 %s）'%(len(missing),stage,str(sorted(missing)[0]))]
    return [] if records else ['运行账新完成阶段没有对应放行：'+stage]


def runtime_vs_releases(old, new, sess):
    probs = []
    reg = registry()
    stage_act = {s['stageId']: s['activityId'] for a in reg['activities'] for s in [dict(st, activityId=a['activityId']) for st in a['stages']]}
    released = released_stages([sess], reg)
    new_done = set(new.get('completedStages') or {}) - set(old.get('completedStages') or {})
    for st in sorted(new_done):
        if st in released:
            probs.extend(stage_completion_problems(reg,new,sess,st))
            continue
        act = stage_act.get(st)
        activity = next((a for a in reg['activities'] if a['activityId'] == act),None)
        stages = activity['stages'] if activity else []
        index = next((i for i,row in enumerate(stages) if row['stageId'] == st),None)
        if index is not None and not stage_has_message(reg, stages[index]):
            prior = next((row['stageId'] for row in reversed(stages[:index]) if stage_has_message(reg,row)),None)
            if prior in released:
                probs.extend(stage_completion_problems(reg,new,sess,prior))
                continue
        probs.append('运行账新完成阶段 %s 没有对应放行' % st)
    for k in ('day1RestartReviewDeliveries',):
        o, n = old.get(k) or [], new.get(k) or []
        for row in (n[len(o):] if isinstance(n, list) else []):
            ref = json.dumps(row, ensure_ascii=False)
            mm = re.search(r'第(\d+)天·第(\d+)条', ref)
            if not mm or not any(r['M'] == int(mm.group(2)) and r['day'] == int(mm.group(1)) for r in sess['releases']):
                probs.append('运行账新登记的发出引用没有真实存在的“第N天·第M条”')
    return probs


def answers_vs_checks(old,new,sess,planned,takeover_shots=(),progress_attachments=()):
    unfrozen={}
    index,received,checked,issues = submission_events(sess,new,unfrozen=unfrozen)
    old_index = submission_index(old)
    newly_created = set(index)-set(old_index)
    if newly_created:
        drafts={}
        submission_index(new,drafts=drafts)
        for ident in sorted(newly_created):
            problems=class_gate().check_final_frozen_submission(drafts[ident])
            if problems:
                issues.append('新增冻结稿与最终提交原事件不符：'+ident[0]+' '+'；'.join(problems))
    for ident in set(old_index)-set(index):
        issues.append('原冻结版本已被删除或覆盖，须保真保留旧稿：'+ident[0]+' '+ident[5])
    versions={}
    for ident in index:
        if ident[5] in versions and versions[ident[5]]!=ident[6]:
            issues.append('同一冻结版本指向了不同内容或附件：'+ident[5])
        versions[ident[5]]=ident[6]
    stop = bool(sess.get('中停') and sess.get('state') in ('日结中','closed') and verified_stop(sess))
    if not stop:
        issues.extend('已收的最终学生事件尚未冻结并核答：'+str(mid) for mid in unfrozen)
    for key in set(new.get('frozenDrafts') or {})-set(old.get('frozenDrafts') or {}):
        if not any(id_[0]==key for id_ in newly_created):
            issues.append('新增冻结稿缺可信活动、尝试、作答与核答阶段：'+key)
    for ident in sorted(newly_created):
        if ident not in received:
            issues.append('新增冻结稿缺本活动本尝试的收稿：'+ident[0]+' '+ident[2])
        elif ident not in checked and not stop:
            issues.append('新增冻结稿缺收稿之后同一尝试的核答：'+ident[0]+' '+ident[2])
        for kind,path,sha in index[ident]:
            if kind=='照片' and not any(k==kind and p==path and h==sha for _,k,p,h in received.get(ident,[])):
                issues.append('同一尝试的原照片没有逐件收稿：'+path)
    for path in planned:
        if head_bytes(path) is not None:
            continue
        if path in progress_attachments:
            continue
        if re.search(ANSWER_FILE,path):
            sha=sha_file(ROOT/path)
            ids=[ident for ident,sources in index.items() if any(p==path and h==sha for _,p,h in sources)]
            stopped_receipt=stop and any(r.get('收稿凭据',{}).get('binding',{}).get('studentMessageId') in unfrozen
                and (m:=RECEIPT_PATTERN.fullmatch(r.get('收稿',''))) and m[2]==path and m[3]==sha for r in sess['releases'])
            if not stopped_receipt and (len(ids)!=1 or ids[0] not in received or (ids[0] not in checked and not stop)):
                issues.append('新增作答文件未绑定唯一活动、尝试及先收后核的事件：'+path)
        elif path.startswith('手机课堂记录/D') and not path.endswith('课堂时序.md') and path not in takeover_shots:
            if not any(path in json.dumps(r,ensure_ascii=False) for r in sess['releases']):
                issues.append('新增附件无发送证据：'+path)
    return issues


def unreceived_submission_issues(rt, index, received):
    issues = []
    old=head_json(RUNTIME,default={})
    previous=submission_index(old)
    for key in sorted(set(rt.get('frozenDrafts',{}))-set(old.get('frozenDrafts',{}))):
        if not any(ident[0]==key for ident in index):
            issues.append('新增冻结稿的活动、尝试或核答阶段缺失：'+key)
    for ident in sorted(set(index)-set(previous)-set(received)):
        issues.append('新增冻结稿未收稿：%s（尝试 %s，冻结版本 %s）'%(ident[0],ident[2],ident[5]))
    return issues


def pending_frozen_details(reg, rt, outstanding):
    wait, issues = [], []
    if not outstanding:
        return wait, issues
    drafts = {}
    submission_index(rt, drafts=drafts)
    for ident in outstanding:
        item = '%s（活动 %s，作答阶段 %s，尝试 %s，冻结版本 %s）' % (ident[0], ident[1], ident[3], ident[2], ident[5])
        try:
            scope = assessment_scope(reg, rt, ident, drafts[ident], '')
            item += ' 待核输出 ' + '、'.join(scope['注册输出'])
            if scope['补核小问']:
                item += '；小问 ' + '、'.join(scope['补核小问'])
        except GateError as exc:
            issues.append('不能核定待核稿的应核输出：' + str(exc))
        wait.append(item)
    return wait, issues


def pending_submissions(sess, rt):
    unfrozen = {}
    index, received, checked, issues = submission_events(sess, rt, unfrozen=unfrozen)
    issues.extend(unreceived_submission_issues(rt, index, received))
    wait = ['学生事件 %s（活动 %s，尝试 %s，待冻结并核答）' % (mid, p['binding']['activityId'], p['binding']['attemptId'])
            for mid, p in unfrozen.items()]
    outstanding = [ident for ident in received if ident not in checked]
    if outstanding:
        frozen, problems = pending_frozen_details(registry(), rt, outstanding)
        wait.extend(frozen)
        issues.extend(problems)
    return wait, issues


def waiting_submissions(sess,rt):
    wait,issues=pending_submissions(sess,rt)
    return wait+issues

def timeline_refs(sess, planned):
    probs = []
    nums = {(r['day'], r['M']) for r in sess['releases']}
    hs = head_session(sess['day'])
    new_nums = {(r['day'], r['M']) for r in sess['releases'][len(hs['releases']):]}
    cited = set()
    for p in planned:
        if not is_class_fact(p) or not p.endswith('.md') or not (ROOT / p).is_file():
            continue
        old = (head_bytes(p) or b'').decode('utf-8', 'replace').split('\n')
        new = (ROOT / p).read_text(encoding='utf-8').split('\n')
        added = new[len(old):] if new[:len(old)] == old else [l for l in new if l not in set(old)]
        for l in added:
            if re.match(r'^- \d{1,2}:\d{2}', l):
                mm = re.findall(r'第(\d+)天·第(\d+)条', l)
                opening = re.findall(r'第(\d+)天·开课(\d+)', l)
                for d, k in opening:
                    index = int(k) - 1
                    seg = sess.get('segments', [])
                    if (int(d) != sess['day'] or not 0 <= index < len(seg)
                            or not seg[index].get('宿主开课事件') or seg[index].get('开始前放行数') != 0
                            or cited):
                        probs.append('首条放行前的时序须绑定本日有效开课事件')
                if not mm and not opening:
                    probs.append('%s 新时序行没带编号：%s' % (p, l[:30]))
                for d, m in mm:
                    if (int(d), int(m)) not in nums:
                        probs.append('%s 时序行引用了不存在的编号：第%s天·第%s条' % (p, d, m))
                    cited.add((int(d), int(m)))
    for n in sorted(new_nums - cited):
        probs.append('第%d天·第%d条放行没有记进课堂时序' % n)
    return probs


def replay_new_releases(new_rel, hs, recovered=(), *, session=None):
    """自 HEAD 以来新增放行：规则版本从已保存链尾单调前行；历史版本由宿主核回原始证据。"""
    probs = []
    if not new_rel:
        return []
    cur = rules_version()
    rows = load_json(ADD/'规则版本链.json',default={'items':[]})['items']
    base = head_json(rel(ADD/'规则版本链.json'),default={'items':[]})['items']
    if rows[:len(base)] != base:
        return ['规则版本链历史被改动']
    for row in rows:
        if not row.get('文件SHA256') or evidence.digest(row['文件SHA256']) != row.get('版本'):
            return ['规则版本缺少可核回的源文件清单']
    versions=[row['版本'] for row in rows[max(0,len(base)-1):]]
    for index, row in enumerate(rows[len(base):], len(base)):
        if ('基准提交' not in row or row.get('序号') != index+1
                or row.get('前项SHA256') != (evidence.digest(rows[index-1]) if index else None)):
            return ['新增规则版本缺字节、序号或前项绑定']
    packages = {}
    changed_at_head = {}
    summary_revisions = {}
    try:
        reqs = append_requirements()
    except (GateError,evidence.EvidenceError,OSError,ValueError) as exc:
        return ['要求事件原文前缀不能核回：' + str(exc)]
    req_index = (hs['releases'][-1].get('放行前',{}).get('requirementsCount',0) if hs['releases'] else 0)
    last_index = 0
    prev_post = hs['releases'][-1]['放行后摘要'] if hs['releases'] else None
    for r in new_rel:
        version = r['规则版本']
        pre = r.get('放行前') or {}
        nreq = pre.get('requirementsCount',0)
        if transition_proof_field(r):
            try:
                need(session is not None, '净题继续回放缺原会话上下文')
                replay_transition_continuation(session, r, existing_delivery_receipts(session))
            except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
                probs.append('历史净题继续凭据未核回：' + str(exc))
        elif r.get('类型') in ('小结', '同型框架') or has_continuation_proof(r):
            try:
                needs_continuation, needs_merged_boundary = continuation_policy(r, cur, summary_revisions, rows)
                if needs_continuation:
                    need(session is not None, '小结重放缺原会话上下文')
                    replay_summary_continuation(session, r, existing_delivery_receipts(session),
                                                require_handoff_boundary=needs_merged_boundary)
            except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
                probs.append('历史小结或同型框架继续凭据未核回：' + str(exc))
        if r['M'] in recovered:
            # 原版本由受信宿主读取，后续本端放行仍须承接已核的前像。
            prev_post = r['放行后摘要']
            if type(nreq) is int:
                req_index = max(req_index, nreq)
            if version in versions[last_index:]:
                last_index = versions.index(version, last_index)
            continue
        if r['类型'] not in ('事务','接手报告'):
            gold=r.get('经济学核验') or {}
            try:
                need(bool(gold.get('goldId')),'历史放行缺独立经济学核验')
                native_ok(r['端'],'replay-economics',dict(gold=gold,version=version,bodySHA256=r['正文SHA256'],stage=r['阶段']))
            except (GateError,evidence.EvidenceError,OSError) as exc:
                probs.append('历史经济学依据复放失败：'+str(exc))
        try:
            last_index = versions.index(version,last_index)
            chain_index = max(0,len(base)-1) + last_index
            if chain_index not in packages:
                packages[chain_index] = verify_rule_package(rows[chain_index])
        except ValueError:
            probs.append('第%d条放行的规则版本未登记或在链上倒退' % r['M'])
        except (GateError, OSError, KeyError) as exc:
            probs.append('历史规则内容不能读回：' + str(exc))
        try:
            candidate = packages.get(max(0,len(base)-1)+last_index)
            need(candidate and candidate['版本']==version,'缺可核回原版本内容')
            rule_head = pre.get('ruleHead')
            approval = r.get('日结追加核准', {})
            if rule_head:
                pair = (rule_head,version)
                if pair not in changed_at_head:
                    different = set()
                    for name, fp in candidate['文件SHA256'].items():
                        data = revision_blob(rule_head,name)
                        if (sha_bytes(data) if data is not None else None) != fp:
                            different.add(name)
                    changed_at_head[pair] = different
                different = changed_at_head[pair]
                if different:
                    need(different <= {rel(ADD/n) for n in APPEND_FILES if n not in LEDGER_FILES}
                         and r['类型'] in ('事务','收口') and approval.get('version')==version and approval.get('attestationId'),
                         '放行时存在未核准的规则改动')
                    original_package = {k:candidate[k] for k in ('基准提交','差异字节')}
                    original_payload = dict(day=r['day'],type=r['类型'],nextM=r['M'],version=version,
                                            previousVersion=approval.get('previousVersion'),manifest=candidate['文件SHA256'],package=original_package)
                    need(approval.get('payloadSHA256') == evidence.digest(original_payload), '日结追加授权与实际版本包不同')
            reply = native_ok(r['端'],'replay-historical-release',dict(record=r,version=version,current=(version==cur),
                              rulePackage=candidate, requirementPrefix=reqs[:nreq] if type(nreq) is int and 0<=nreq<=len(reqs) else []))
            need(reply.get('reconciledAtOriginalRevision') is True and reply.get('releaseSHA256') == evidence.digest(r),
                 '宿主回放缺少原版本和放行记录绑定')
            if approval:
                need(reply.get('ruleAttestationId')==approval['attestationId'], '宿主未核回日结追加的原核准号')
        except (GateError,evidence.EvidenceError,OSError) as err:
            probs.append('历史版本重放未核回：' + str(err))
        count = pre.get('requirementsCount')
        if count is None and not reqs and not pre.get('requirements'):
            count = 0  # 没有要求事件时，旧放行的空前缀可唯一还原。
        prefix_ok = (type(count) is int and req_index <= count <= len(reqs)
                     and pre.get('requirements', []) == [x['id'] for x in active_requirements(reqs[:count])]
                     and (pre.get('requirementsSHA256') == evidence.digest(reqs[:count])
                          or (not reqs and 'requirementsCount' not in pre)))
        if prefix_ok:
            point = (r['day'], r['M'])
            prefix_ok = all((i < count) == ((evt['天'],evt['起始编号']) <= point)
                            for i,evt in enumerate(reqs) if '起始编号' in evt)
        if not prefix_ok:
            probs.append('第%d条放行与当时要求事件的原文前缀或生效编号不符'%r['M'])
        else:
            req_index = count
            scoped = release_requirement_scope(reqs[:count], r['类型'])
            if scoped is not None or '要求范围核准SHA256' in r:
                if scoped is None or r.get('要求范围核准SHA256') != evidence.digest(scoped):
                    probs.append('第%d条放行的适用要求范围核准与原事件不符' % r['M'])
        if not pre or pre.get('previousPost') != prev_post:
            probs.append('第%d条放行的放行前状态与上一条衔接不上' % r['M'])
        if r.get('放行前摘要') != sha_text(json.dumps(pre, ensure_ascii=False, sort_keys=True)):
            probs.append('第%d条放行前状态被改过' % r['M'])
        want = sha_text(json.dumps({k: v for k, v in r.items() if k not in ('放行后摘要', 'hmac')}, ensure_ascii=False, sort_keys=True))
        if r['放行后摘要'] != want:
            probs.append('第%d条放行记录被改过' % r['M'])
        snap = r.get('运行账快照')
        if not snap or not (ROOT / snap).is_file() or sha_file(ROOT / snap) != pre.get('runtimeSHA256'):
            probs.append('第%d条放行的运行账快照与放行前状态不符' % r['M'])
        prev_post = r['放行后摘要']
    return probs


def revision_blob(commit, name):
    need(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit or '') and not Path(name).is_absolute()
         and '..' not in Path(name).parts, '规则包基准提交或路径无效')
    result = subprocess.run(['git','cat-file','blob',commit+':'+name], cwd=ROOT, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def version_bytes(row, name):
    patches = row.get('差异字节', {})
    if name in patches:
        content = patches[name]
        return None if content is None else base64.b64decode(content, validate=True)
    return revision_blob(row['基准提交'], name)


def rule_package(manifest):
    base = git('rev-parse', 'HEAD').strip()
    patches = {}
    for name, expected in manifest.items():
        old = revision_blob(base, name)
        if (sha_bytes(old) if old is not None else None) != expected:
            raw = (ROOT / name).read_bytes() if expected is not None else None
            need(raw is None or sha_bytes(raw) == expected, '规则打包时文件已变化：' + name)
            patches[name] = base64.b64encode(raw).decode('ascii') if raw is not None else None
    return dict(基准提交=base, 差异字节=patches)


def verify_rule_package(row):
    files = row.get('文件SHA256', {})
    need(files and evidence.digest(files) == row.get('版本'), '版本清单摘要不符')
    if '基准提交' not in row:
        # 旧链不带字节时，在引入该版本的受保护 Git 树中找回；找不到就拒绝重放。
        matches = git('log','--format=%H','-S',row['版本'],'--',rel(ADD/'规则版本链.json')).split()
        need(matches, '历史规则版本缺少可读回的原始字节')
        row = dict(row, 基准提交=matches[-1], 差异字节={})
    need(set(row.get('差异字节', {})) <= set(files), '规则内容包夹入清单外文件')
    need(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', row.get('基准提交','')) and
         git('cat-file','-t',row['基准提交']).strip() == 'commit','规则版本缺少基准 Git 提交')
    for name, expected in files.items():
        raw = version_bytes(row, name)
        need((sha_bytes(raw) if raw is not None else None) == expected, '规则内容包原字节不符：' + name)
    return row


def dayend_rule_payload(sess, typ):
    files = rule_manifest()
    package = rule_package(files)
    changed = set(package['差异字节'])
    allowed = {rel(ADD / n) for n in APPEND_FILES if n not in LEDGER_FILES}
    need(changed and changed <= allowed, '日结只能追加规则数据；程序、核心及被监控源须先保护装入')
    chain = load_json(ADD/'规则版本链.json', default={'items':[]})['items']
    saved = head_json(rel(ADD/'规则版本链.json'), default={'items':[]})['items']
    need(chain[:len(saved)] == saved, '日结前的已保存版本链被改动')
    versions = [row['版本'] for row in chain]
    index = 0
    for rec in sess['releases']:
        try:
            index = versions.index(rec['规则版本'],index)
        except ValueError as exc:
            raise GateError('已放行版本从日结链中消失或倒序') from exc
    previous = verify_rule_package(chain[-1]) if chain else None
    for name in allowed:
        current = (ROOT/name).read_bytes() if (ROOT/name).is_file() else None
        bases = [revision_blob(package['基准提交'], name)]
        if previous:
            bases.append(version_bytes(previous, name))
        for old in bases:
            if old == current:
                continue
            need(current is not None, '日结不能删除追加数据：' + name)
            before = json.loads(old) if old else {'items':[]}
            after = json.loads(current)
            need(isinstance(after, dict) and isinstance(after.get('items'),list)
                 and dict(after,items=[]) == dict(before,items=[]) and after['items'][:len(before['items'])] == before['items']
                 and len(after['items']) > len(before['items']), '日结规则须相对已保存及上一生效版本逐项追加：' + name)
    current_items(refresh=True)
    problems = self_test()
    need(not problems, '日结新增落点、回归或对照未生效：'+'；'.join(problems[:3]))
    return dict(day=sess['day'], type=typ, nextM=len(sess['releases'])+1, version=evidence.digest(files),
                previousVersion=chain[-1]['版本'] if chain else None, manifest=files, package=package)


def certify_dayend_append(sess, typ):
    payload = dayend_rule_payload(sess, typ)
    receipt = native_ok(sess['side'],'verify-dayend-rule-version',payload)
    need(isinstance(receipt.get('attestationId'),str) and receipt['attestationId'].strip()
         and receipt.get('boundPayloadSHA256')==evidence.digest(payload), '日结规则版本和内容包未获独立核准')
    return dict(version=payload['version'], previousVersion=payload['previousVersion'],
                attestationId=receipt['attestationId'], payloadSHA256=evidence.digest(payload))


def record_version():
    rows = load_json(ADD / '规则版本链.json', default={'items': []})
    files = rule_manifest()
    v = evidence.digest(files)
    if not rows['items'] or rows['items'][-1]['版本'] != v:
        previous = rows['items'][-1] if rows['items'] else None
        rows['items'].append(dict(版本=v, 时间=now(), 文件SHA256=files, 审查项指纹=question_fingerprints(),
                                  序号=len(rows['items'])+1, 前项SHA256=evidence.digest(previous) if previous else None,
                                  **rule_package(files)))
        save_json(ADD / '规则版本链.json', rows)
    return v


def historical_confirmation(commit, parent, paths):
    rows = load_json(ADD/'补核回执.json', default={'items':[]})['items']
    matches = [row for row in rows if row.get('commit') == commit]
    if len(matches) != 1:
        return False
    row = matches[0]
    if row.get('parent') != parent or row.get('paths') != sorted(paths):
        return False
    for revision in (parent, commit):
        teaching_lock_at(revision)
    try:
        if row.get('kind') == 'quarantined':
            current = correction.read_anchor(ROOT, commit, row.get('anchor'))
            correction.authenticate(ROOT, row, current, native_ok)
            print('历史隔离 %s：原提交仍非法；恢复提交 %s；范围 %s' % (commit, current['repair'], '、'.join(current['paths'])), file=sys.stderr)
            return True
        if row.get('kind') is not None or not row.get('auditId'):
            return False
        response = native_ok(row['side'], 'verify-historical-replay', row)
        return response.get('reconciledAtOriginalRevision') is True
    except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError):
        return False


def repair_commit(target):
    need(re.fullmatch('[0-9a-fA-F]{7,64}',target), '补核须指定提交号')
    base=checked_installation()
    commit = git('rev-parse','--verify',target+'^{commit}').strip()
    git('merge-base','--is-ancestor',base,commit)
    git('merge-base','--is-ancestor',commit,'HEAD')
    lineage = git('rev-list','--parents','-n','1',commit).split()
    need(len(lineage) == 2 and commit != base, '补核仅接受装入后的单父提交')
    parent = lineage[1]
    for revision in (parent, commit):
        teaching_lock_at(revision)
    paths = sorted(p for p in git_paths('diff','--no-renames','--name-only','-z',parent,commit)
                   if p not in ('持有端.json', TEACHING_LOCK))
    side = teaching_lock_at()['holder']
    hold_authority(side)
    rows = load_json(ADD/'补核回执.json', default={'items':[]})
    existing = [r for r in rows['items'] if r.get('commit')==commit]
    if existing:
        need(historical_confirmation(commit,parent,paths),'既有补核或纠正条目不再匹配独立证据')
        print(('原非法事件仍隔离，后续投影纠正记录已核回：' if existing[0].get('kind')=='quarantined' else '历史补核记录已核回：')+commit)
        return 0
    problems=backtrace_problems()
    need(any(commit[:8] in problem for problem in problems), '该提交没有待补核的回溯问题')
    for rev in (parent,commit):
        git('cat-file','-e',rev+':发送闸门.py')
    anchor=correction.get_anchor(ROOT,commit)
    if anchor:
        canonical=correction.read_anchor(ROOT,commit,anchor)
        need(canonical['parent']==parent and canonical['paths']==paths, '纠正范围超出待处理异常提交')
        preceding=git('rev-list',base+'..'+parent).split()
        need(not any(c[:8] in problem for c in preceding for problem in problems),'异常点之前仍有未清的历史问题')
        entry=dict(canonical,side=side)
        correction.authenticate(ROOT,entry,canonical,native_ok)
        message='已登记后续投影纠正；原非法事件未获准，不得追认：'
    else:
        payload = dict(commit=commit,parent=parent,paths=paths,tree=git('rev-parse',commit+'^{tree}').strip(),side=side)
        response = native_ok(side,'replay-historical-commit',payload)
        need(response.get('reconciledAtOriginalRevision') is True and response.get('auditId'), '原事件不合法或资料不足；须保留原失败并核回合法纠正结案')
        entry=dict(payload,auditId=response['auditId'])
        response=native_ok(side,'verify-historical-replay',entry)
        need(response.get('reconciledAtOriginalRevision') is True,'历史补核回执未被核准')
        message='历史提交已按原版本和证据补核：'
    rows['items'].append(entry)
    evidence.store(ADD/'补核回执.json',rows)
    print(message+commit)
    return 0


def cmd_reconcile(a):
    if a.repair:
        return repair_commit(a.repair)
    planned = [x for x in (a.files or [])]
    probs = reconcile(a.write, planned)
    if probs:
        print('保存对账不过：')
        for x in probs[:60]:
            print('  ' + x)
        return 1
    print('保存对账通过。')
    return 0


def check_student_stop(sess, proof, *, starting=False):
    segment = sess['segments'][-1]
    control = evidence.student_stop_control(proof, sess['side'], sess['day'], segment, starting=starting)
    if control is None or control['prerequisite'] == 'none':
        need(not any((record.get('收稿凭据') or {}).get('binding', {}).get('studentMessageId') == proof['eventId']
                     for record in sess['releases']), '同一原事件已有终稿收稿，须按合并交卷的停课路径复核')
        return
    start = segment.get('开始前放行数', 0)
    stop = sess.get('日结开始前放行数', len(sess['releases'])) if sess.get('state') != 'open' else len(sess['releases'])
    need(type(start) is int and type(stop) is int and 0 <= start <= stop <= len(sess['releases']), '中停收稿区间无效')
    rows = [record for record in sess['releases'][start:stop] if record.get('类型') == '事务'
            and (record.get('收稿凭据') or {}).get('binding', {}).get('studentMessageId') == proof['eventId']]
    need(rows, '交卷并停课须先按同一学生事件的原件、活动及尝试完成真实收稿')
    existing_delivery_receipts(sess)
    first = rows[0]['收稿凭据']
    need(all(record.get('day') == sess['day'] and record.get('端') == sess['side']
             and record['收稿凭据'] == first for record in rows)
         and first['binding'] == control['submissionBinding'], '真实收稿与独立判读的授课端、活动或尝试不同')
    message, observed = replay_final_receipt(rows[0], sess['day'])
    media = message['attachmentRefs']
    need(message['text'] == proof['original'] and observed == control['observedAtUTC']
         and evidence.digest(media) == control['attachmentRefsSHA256'] and first.get('attachmentRefs') == media
         and first.get('textSHA256') == control['originalSHA256'], '原宿主收稿文字、时点或原附件与停课判读不一致')
    parts = set()
    for record in rows:
        receipt = RECEIPT_PATTERN.fullmatch(record.get('收稿', ''))
        need(receipt and receipt[4] == first['binding']['stage'] and record.get('阶段') == receipt[4]
             and (not receipt[5] or receipt[5] == first['binding']['attemptId']), '真实收稿的原件、阶段或尝试不同')
        parts.add((receipt[1], receipt[2] or '', receipt[3]))
    expected = {('照片', item['sourceRef'], item['sha256']) for item in media} or {('文字', '', control['originalSHA256'])}
    need(expected <= parts, '同一学生事件的文字或全部照片尚未实际收稿')
    for name, digest in ((item['sourceRef'], item['sha256']) for item in media):
        path = ROOT / name
        need(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT / '手机课堂记录')
             and rel(path) == name and sha_file(path) == digest, '收稿照片原件路径或字节不同')


def verified_stop(sess):
    proof = sess.get('中停凭据') or {}
    if proof.get('kind') not in ('用户停课','断线接管') or not proof.get('eventId') or not proof.get('original'):
        return False
    try:
        checked = native_ok(sess['side'],'verify-stop-event',proof)
        if proof['kind'] == '用户停课':
            if 'control' in proof:
                need(checked.get('control') == proof['control'] and checked.get('eventId') == proof['eventId'],
                     '原端未读回同一消息的独立停课判读')
                if proof['control'].get('prerequisite') == 'none':
                    need(checked.get('hasSubmission') is False, '原端没有核回单独停课的无终稿结论')
            check_student_stop(sess, proof)
        return True
    except (evidence.EvidenceError, GateError, OSError, ValueError, KeyError, TypeError, IndexError):
        return False


def cmd_dayend_start(a):
    sess = current_session()
    wait,issues=pending_submissions(sess,runtime())
    need(not issues,'日结前须核清收稿与核答记录：'+'；'.join(issues))
    need(a.stop or not wait,'普通日结须先完成待核作答：'+'、'.join(wait))
    proof = None
    if a.stop:
        need(bool(a.words) != bool(a.takeover), '中停须提供当次用户停课原话或真实断线接管事件')
        proof = native_ok(sess['side'],'resolve-stop-event',dict(day=sess['day'],words=a.words,takeover=a.takeover))
        kind = '用户停课' if a.words else '断线接管'
        need(proof.get('kind', kind) == kind, '中停类别与原端核准事实不一致')
        proof = dict(proof, kind=kind)
        need(proof.get('eventId') and proof.get('original') and
             (proof['original'] == a.words if a.words else proof['eventId'] == a.takeover), '中停未匹配原生学生消息或授课权接管事件')
        if kind == '用户停课':
            check_student_stop(sess, proof, starting=True)
    if sess.get('state') == '日结中':
        need(bool(sess.get('中停')) == bool(a.stop) and
             (not a.stop or ((prior := sess.get('中停凭据') or {}).get('eventId') == proof['eventId']
                             and prior.get('control') == proof.get('control'))),
             '本次已进入日结，停课事实须与原事件相符')
        print('本次日结已开始。')
        return 0
    sess.update(state='日结中', 中停=bool(a.stop), 中停凭据=proof, 日结开始=now(),
                日结开始前放行数=len(sess['releases']))
    save_session(sess)
    print('第%d天进入日结。' % sess['day'])
    return 0

def daily_product_paths(day):
    folder = ROOT / '手机课堂记录'
    reports = [p for p in folder.glob('*日结-教师自查.md')
               if re.fullmatch(r'(?:D0*%d|第0*%d天)日结-教师自查\.md' % (day, day), p.name)]
    teacher_reports = [rel(p) for p in sorted(reports)] or ['手机课堂记录/第%d天日结-教师自查.md' % day]
    return teacher_reports + [
        '手机课堂记录/得分估计.json', '手机课堂记录/每周复盘.md', '学习记录/个人档案/学习卡点与教学响应.json']


DAILY_ANALYSIS_HEADING = '## 交接（教师分析与七项指令）'
DAILY_REVIEW_LABELS = {
    '学生': r'学生(?:方面|表现|复盘)?',
    '讲课': r'(?:讲课|教学|教师)(?:方面|表现|复盘)?',
    '系统': r'系统(?:方面|表现|复盘)?',
    '改进指令': r'(?:给\s*GPT\s*的)?(?:改进指令|维护指令|七项指令)',
}
DAILY_INSTRUCTION_LABELS = {
    '编号': r'(?:指令)?编号', '文件位置': r'(?:文件(?:完整)?(?:相对)?路径(?:和|与|及|、)?(?:位置)?|文件(?:和|与|及)位置|位置)',
    '问题': r'(?:现在的)?问题(?:和|与|及|、)?(?:证据)?', '改法': r'改成什么|具体改法|改法',
    '理由': r'为什么改|改动理由|理由', '验收': r'验收办法|验收方法|验收',
    '优先级': r'优先级',
}


def daily_sections(body, labels):
    names = '|'.join('(?P<label%d>%s)' % (i, regex) for i, regex in enumerate(labels.values()))
    pattern = re.compile(
        r'^[ \t]*(?P<heading>#{1,6}[ \t]+)?(?:[-*+][ \t]+|[0-9一二三四五六七八九十]+[.、)][ \t]*)?'
        r'\**【?(?:' + names + r')(?:[（(]第\d+天[）)])?】?\**[ \t]*(?:[：:]\**[ \t]*|(?=\n|$))',
        re.M)
    matches = list(pattern.finditer(body))
    sections = []
    keys = list(labels)
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        heading = match['heading']
        if heading:
            levels = len(heading.strip())
            boundary = re.search(rf'^#{{1,{levels}}}[ \t]', body[match.end():end], re.M)
            if boundary:
                end = match.end() + boundary.start()
        key = next(keys[j] for j in range(len(keys)) if match[f'label{j}'] is not None)
        sections.append((key, body[match.end():end].strip()))
    return sections


def daily_no_evidence(text):
    return bool(re.fullmatch(
        r'(?:暂无|暂未发现|暂未取得|尚无|未见|没有|无)(?:可核(?:验)?(?:的)?|可供核实的)?(?:实际|真实)?证据[。！.!]?', text.strip()))


def daily_evidence(text, sess, rt):
    # 引文或时间要在真实会话、原运行账或读到的原件内命中；不能以日报自身作证。
    quotes = [next(q for q in match.groups() if q is not None) for match in re.finditer(
        r'“([^”\n]+)”|「([^」\n]+)」|"([^"\n]+)"', text)]
    anchors = quotes + re.findall(r'(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?!\d)', text)
    if not anchors or not re.search(r'(?<![A-Za-z0-9])(?:R|T|S|P)\d{1,3}(?!\d)|(?:卡点|条目|#)\s*\d{3}(?!\d)', text):
        return False
    origin = []
    for day, number in re.findall(r'第(\d+)天\s*[·、，]?[ \t]*第(\d+)条', text):
        if int(day) == sess['day']:
            origin.extend(json.dumps(row, ensure_ascii=False) for row in sess['releases']
                          if row.get('M') == int(number))
    for path in re.findall(r'[^\s`“”「」"<>｜：，；。()（）\[\]]+\.(?:md|json|txt)(?=$|[\s`”」":：，；。、｜)）\]])', text):
        source = ROOT / path
        if '/' not in path:
            source = ROOT / '手机课堂记录' / path
        if (source.resolve().is_relative_to(ROOT) and not source.resolve().is_relative_to(REPORT)
                and not source.is_symlink() and source.is_file()):
            origin.append(source.read_text(encoding='utf-8-sig'))
    for key, fact in (rt.get('frozenDrafts') or {}).items():
        if key in text:
            origin.append(json.dumps(fact, ensure_ascii=False))
    if '停点' in text and rt.get('currentStageId') and rt['currentStageId'] in text:
        origin.append(json.dumps(rt.get('checkpoint') or {}, ensure_ascii=False))
    return any(anchor in source for source in origin for anchor in anchors)


def daily_instruction_records(text):
    records = []
    for key, value in daily_sections(text, DAILY_INSTRUCTION_LABELS):
        if key == '编号':
            records.append({})
        if not records or key in records[-1]:
            return []
        records[-1][key] = value
    return records


def daily_instruction_issues(instructions, sess, rt):
    plain = instructions.strip().strip('*').strip()
    no_changes = re.fullmatch(r'(?:无|无待改项|无待改进项|暂无待改项|没有待改项|无维护指令)[。！.!]?', plain)
    records = daily_instruction_records(instructions)
    issues = []
    samples = load_json(ADD / '回归样例.json', default={'items': []})['items']
    for number, sample in enumerate(samples, 1):
        if not isinstance(sample, dict) or sample.get('日') != sess['day'] or not str(sample.get('期望', '')).startswith('待程序化'):
            continue
        binding = sample.get('七项指令')
        if isinstance(binding, str):
            linked = [r for r in records if r.get('编号') == binding.strip()]
            if not linked:
                full = daily_instruction_records(binding)
                linked = [r for r in records if full == [r]]
        else:
            linked = [r for r in records if r == binding]
        if len(linked) != 1:
            issues.append('待程序化漏网问题没有对应的七项指令：回归样例第%d条' % number)
    if not records and not no_changes:
        issues.append('缺七项改进指令，须逐条列编号和七项内容，或明确写无待改项')
    for record in records:
        if any(not record.get(key) for key in DAILY_INSTRUCTION_LABELS):
            issues.append('七项改进指令有缺项：' + record.get('编号', ''))
            continue
        where = record['文件位置']
        next_day = sess['day'] + 1
        if (not re.search(r'(?:^|[\s`])[^\s`｜：，；]+/[^\s`｜：，；]+\.[A-Za-z0-9]+', where)
                or not re.search(r'节|行|位置|段|JSON|指针|事件|原句|^\s*[/#]', where)):
            issues.append('改进指令缺仓内文件路径和精确位置：' + record['编号'])
        if not daily_evidence(record['编号'] + '\n' + record['问题'], sess, rt):
            issues.append('改进指令的问题缺可核原证据和关联编号：' + record['编号'])
        if not re.search(rf'第{next_day}天开课前必改|可后改', record['优先级']):
            issues.append('改进指令优先级未写真实次日或可后改：' + record['编号'])
    return issues


def daily_analysis_issues(analysis, sess, rt):
    sections = daily_sections(analysis, DAILY_REVIEW_LABELS)
    labels = {'好': r'(?:好(?:的|处)?|有效|亮点|顺利|做得好)',
              '坏': r'(?:不好的?|问题|不足|欠项|卡点|待改|待改进|需要改进)'}
    issues = []
    for key in ('学生', '讲课', '系统'):
        parts = [v for k, v in sections if k == key]
        feedback = daily_sections(parts[0], labels) if len(parts) == 1 else []
        for side in labels:
            text = '\n- '.join(value for name, value in feedback if side == name)
            units = re.split(r'\n(?=[ \t]*(?:[-*+]\s|\d+[.、)]\s))', text)
            if not text or any(not daily_no_evidence(unit.strip(' \t-*+')) and not daily_evidence(unit, sess, rt)
                               for unit in units):
                issues.append(f'{key}的{side}处须写可核原证据、编号和原话或时间，缺证据可明确写暂无')
    instructions = [v for k, v in sections if k == '改进指令']
    if len(instructions) != 1:
        issues.append('须有一节改进指令，或在该节明确写无待改项')
    else:
        issues.extend(daily_instruction_issues(instructions[0], sess, rt))
    return issues, instructions[0] if len(instructions) == 1 else ''


def daily_product_issues(name, day, planned):
    path = ROOT / name
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
        return ['缺日结产物或原件位置不符：' + name]
    raw = path.read_bytes()
    previous = head_bytes(name)
    issues = []
    if raw != previous and name not in planned and changed_vs_head([name]):
        issues.append('日结产物有变更但未列入保存：' + name)
    try:
        text = raw.decode('utf-8-sig')
        old = previous.decode('utf-8-sig') if previous else ''
        if name.endswith('得分估计.json'):
            data = json.loads(text)
            before = json.loads(old) if old else {}
            fields = data.get('记录字段')
            records = data.get('记录')
            old_records = before.get('记录', [])
            required = {'第几天', '原问范围ID', '依据', '对应作答记录的相对路径', '对应作答记录的SHA256'}
            need(isinstance(fields, list) and required.issubset(fields) and isinstance(records, list)
                 and fields == before.get('记录字段', fields) and records[:len(old_records)] == old_records,
                 '得分估计须保原结构、字段及历史记录')
            for item in records[len(old_records):]:
                need(isinstance(item, dict) and set(fields).issubset(item) and item['依据'],
                     '新增得分估计缺原问、核答或原稿依据')
                source = ROOT / str(item['对应作答记录的相对路径'])
                need(source.resolve().is_relative_to(ROOT) and source.is_file() and not source.is_symlink()
                     and sha_file(source) == item['对应作答记录的SHA256'], '新增得分估计与作答原件指纹不同')
        elif name.endswith('学习卡点与教学响应.json'):
            data = json.loads(text)
            before = json.loads(old) if old else {}
            cards = data.get('selfReported')
            observed = data.get('observedEvidence')
            old_cards = before.get('selfReported', [])
            previous_observed = before.get('observedEvidence', [])
            need(isinstance(data.get('id'), str) and data['id'] and before.keys() <= data.keys()
                 and data['id'] == before.get('id', data['id']) and isinstance(cards, list)
                 and cards and all(isinstance(card, dict) and card.get('id') for card in cards)
                 and {card['id'] for card in old_cards} <= {card['id'] for card in cards}
                 and isinstance(observed, list) and all(row in observed for row in previous_observed),
                 '学习卡点须沿原记录及编号保留已有观察')
        elif name.endswith('每周复盘.md'):
            need(re.search(r'^#{1,6}\s+[^\n]*(?:每周|本周|第[^\n ]+周)[^\n]*复盘', text, re.M)
                 and (re.search(r'原稿|证据|依据|待实际|暂无', text) or '无' in text.splitlines()[-1:]),
                 '周复盘缺复盘正文或明确的证据状态')
        else:
            label = rf'(?:第\s*0*{day}\s*天|D0*{day}(?!\d))'
            need(re.search(r'^#{1,6}\s+[^\n]*' + label, text, re.M)
                 and re.search(r'教师(?:自查|复盘)|教学(?:自查|复盘)', text)
                 and re.search(r'证据|依据|暂无', text), '教师自查缺本课程日、复盘和证据状态')
            if old:
                recorded = re.findall(r'^\|\s*D\d+-T\d+\s*\|[^\n]+', old, flags=re.M)
                need(all(line in text for line in recorded), '原教师自查的实际记录必须保留')
    except (GateError, AttributeError, KeyError, TypeError, ValueError) as error:
        issues.append('日结产物内容不符：' + name + '｜' + str(error))
    return issues


def daily_report_analysis(day):
    path = REPORT / ('第%02d天.md' % day)
    if not path.is_file():
        return ''
    _, marker, analysis = path.read_text(encoding='utf-8').partition('\n' + DAILY_ANALYSIS_HEADING + '\n')
    return analysis if marker else ''


def daily_closing_matches(body, instructions):
    # 复习卡可以用不同标题；仅比较用户要求原样发送的改进指令正文。
    if not instructions:
        return False
    sections = daily_sections(body, {'改进指令': DAILY_REVIEW_LABELS['改进指令'],
                                    '复习卡': r'(?:今晚|今日|本日)?复习卡'})
    return [text for key, text in sections if key == '改进指令'] == [instructions]


def daily_closing_prose(body, instructions):
    """只在逐字匹配的改进指令内保留必要的仓内路径、卡点编号与 JSON 指针。"""
    if not instructions or body.count(instructions) != 1:
        return body
    def conceal(match):
        token = match[0].strip('`')
        if token.startswith('/') or '..' in token.split('/'):
            return match[0]
        return '录' * len(match[0])
    verified = re.sub(
        r'`?[^\s`“”「」"<>｜：，；。()（）\[\]]+/[^\s`“”「」"<>｜：，；。()（）\[\]]+\.[A-Za-z0-9]+\`?'
        r'|(?<![A-Za-z0-9])(?:R|T|S|P)\d{1,3}(?!\d)|JSON(?=\s*指针)',
        conceal, instructions)
    return body.replace(instructions, verified, 1)


def daily_stop_fact(proof):
    original = proof['original']
    if '\n' in original or '\r' in original:
        original = json.dumps(original, ensure_ascii=False)
    return '- 中停依据：' + proof['kind'] + '｜' + str(proof['eventId']) + '｜' + original


def daily_facts(sess, rt, reg, rec, wait):
    names = stage_names(reg)
    pending = [names.get(x, x) for x in sorted(pending_stage_ids(reg, rec))]
    check = rt.get('checkpoint') or {}
    facts = ['- 课程日：第%d天' % sess['day'],
             '- 停点：' + (names.get(rt.get('currentStageId')) or rt.get('currentStageId') or '无'),
             '- 未完成：' + ('、'.join(pending) or '无'), '- 待核作答：' + ('、'.join(wait) or '无'),
             '- 停点帮助记录：' + (check.get('helpLevel') or '未登记'),
             '- 已发到：第%d天·第%d条' % (sess['day'], len(sess['releases'])),
             '- 实际占用：%s 分钟' % rt['occupiedClock']['occupiedMinutes']]
    for name in daily_product_paths(sess['day']):
        path = ROOT / name
        facts.append('- 日结产物：' + name + '｜' + (sha_file(path) if path.is_file() else '缺失'))
    if sess.get('中停'):
        need(verified_stop(sess), '日报缺实际中停依据')
        proof = sess['中停凭据']
        facts.append(daily_stop_fact(proof))
    return facts


def daily_miss_lines(day):
    lines = []
    for number, sample, draft, problem in checked_regression_samples():
        if not isinstance(sample, dict) or sample.get('日') != day:
            continue
        need(not problem, '回归样例第%d条：%s' % (number, problem))
        need(draft[1].strip(), '回归样例第%d条缺非空合成正文' % number)
        if sample['期望'].startswith('待程序化'):
            need(sample.get('七项指令') and sample.get('审查落点'),
                 '待程序化的回归样例第%d条须有当天必审问题及七项指令' % number)
        lines.append('- %s｜%s｜%s' % (sample['id'], sample['期望'], sample.get('来源', '')))
    return lines or ['- 无']


def display_path(day):
    return SESS / '显示核对' / ('第%02d天.json' % day)


def display_records(day):
    return load_json(display_path(day), default={'day': day, 'items': []})


def cmd_display_check(a):
    """保真登记已有截图中的观察，放行结案由日报按当前独立核回计算。"""
    sess = current_session() if a.day is None else load_session(a.day)
    day = sess['day']
    numbers = {r['M'] for r in sess['releases']}
    need(a.number in numbers, '第%d天没有第%d条放行' % (day, a.number))
    shot = ROOT / a.shot
    need(shot.is_file() and shot.resolve().is_relative_to(ROOT / '手机课堂记录'), '截图须先存入 手机课堂记录/ 并随进度提交')
    need(a.result in ('完整', '有缺'), '结论只能写 完整 或 有缺')
    need(a.result == '完整' or a.detail, '有缺时须写清缺在哪（哪张图、哪一边、哪段文字）')
    data = display_records(day)
    entry = dict(M=a.number, 截图=rel(shot), 截图SHA256=sha_file(shot), 结论=a.result, 说明=a.detail or '', 登记=now())
    dup = [x for x in data['items'] if x['M'] == a.number and x['截图SHA256'] == entry['截图SHA256']]
    need(all((x['结论'], x['说明']) == (entry['结论'], entry['说明']) for x in dup), '同一截图已登记了不同结论')
    if not dup:
        data['items'].append(entry)
        save_json(display_path(day), data)
    print('已登记第%d天第%d条手机显示观察：%s。结案以当前独立核回为准。' % (day, a.number, a.result))
    return 0


DISPLAY_EVIDENCE = ('平台消息', '原图字节', '版面')
DISPLAY_UNAVAILABLE = (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, TypeError)


def display_release_evidence(event, commit, saved_message_ids):
    """独立平台的 lookup-release 返回当前可核的部分；本机回执仅用于区分来源。"""
    record = event['record']
    side = record['端']
    identity = dict(side=side, key=event['key'], reservation=record['宿主预留'],
                    eventSHA256=evidence.digest(event), payloadSHA256=record['投递SHA256'],
                    releaseCommit=commit, remoteRef=evidence.BRANCH)
    if has_continuation_proof(record) or framework_proof_required(record):
        identity['summaryContinuationSHA256'] = evidence.digest(check_continuation_record(record))
    # 即便使用本机预约，手机平台三证也只走独立端点。
    reply = native_ok(side, 'lookup-release', identity)
    need(reply.get('readOnly') is True and reply.get('identity') == identity, '独立平台尚未核回同一放行')
    if reply.get('status') == 'missing':
        return set(), None, None, ['独立平台核回整条未收']
    receipt = reply.get('receipt')
    need(reply.get('status') == 'delivered' and isinstance(receipt, dict)
         and receipt.get('scope') != 'local-checkout' and receipt.get('hostKind') != 'local-teacher-host',
         '独立平台尚未核回同一放行')
    mid = receipt.get('messageId')
    need(type(mid) in (int, str) and mid and receipt.get('delivered') is True
         and receipt.get('noUnapprovedEvents') is True and receipt.get('payloadSHA256') == identity['payloadSHA256'],
         '独立平台回执与原消息或信封不符')
    manifest = receipt.get('displayedAttachments')
    verified_previous_images(event, identity, dict(readOnly=True, identity=identity, displayedAttachments=manifest))
    if saved_message_ids and saved_message_ids != {mid}:
        return set(), mid, None, ['独立平台消息号与原投递回执不符']
    verified = {'平台消息'}
    readback = reply.get('readback')
    # 当前只读观察的图字节与版面分别回连同一消息和原信封，不把旧投递清单当作现收字节。
    if not manifest:
        verified.add('原图字节')
    if not isinstance(readback, dict) or readback.get('messageId') != mid or readback.get('wireSHA256') != identity['payloadSHA256']:
        return verified, mid, None, []
    original = [row['sha256'] for row in manifest]
    observed = readback.get('attachmentSHA256')
    details = []
    if observed == original:
        verified.add('原图字节')
    elif isinstance(observed, list) and len(observed) == len(original):
        for index, (want, got) in enumerate(zip(original, observed, strict=True), 1):
            if got is None:
                details.append(f'第{index}张图缺失')
            elif isinstance(got, str) and re.fullmatch(r'[0-9a-f]{64}', got) and got != want:
                details.append(f'第{index}张图位或字节不符')
    layout = readback.get('layout')
    if (isinstance(layout, dict) and layout.get('complete') is True
            and type(layout.get('confirmedImages')) is int and layout['confirmedImages'] == len(manifest)):
        screenshot = layout.get('screenshotSHA256')
        if isinstance(screenshot, str) and re.fullmatch(r'[0-9a-f]{64}', screenshot):
            verified.add('版面')
            return verified, mid, screenshot, details
    return verified, mid, None, details


def display_saved_message_ids(sess, records):
    """完整回执按放行位置核，混合旧档只用可唯一绑定的确切回执约束平台读回。"""
    def independent_id(proof):
        mid = proof.get('messageId') if isinstance(proof, dict) else None
        if (type(mid) in (int, str) and mid and proof.get('delivered') is True
                and proof.get('noUnapprovedEvents') is True and proof.get('scope') != 'local-checkout'
                and proof.get('hostKind') != 'local-teacher-host'):
            return mid
        return None

    try:
        ordered = existing_delivery_receipts(sess)
    except (*DISPLAY_UNAVAILABLE, AttributeError, IndexError):
        pass
    else:
        return {number: {mid} for number in records
                if (mid := independent_id(ordered[number - 1])) is not None}

    payload_counts = Counter(payload for record in sess['releases']
                             if isinstance(payload := record.get('投递SHA256'), str))
    direct, recovered = {}, {}
    direct_rows, recovered_rows = sess.get('投递回执'), sess.get('接管回执')
    for proof in direct_rows if isinstance(direct_rows, list) else []:
        if (mid := independent_id(proof)) is not None and isinstance(payload := proof.get('payloadSHA256'), str):
            direct.setdefault(payload, set()).add(mid)
    for row in recovered_rows if isinstance(recovered_rows, list) else []:
        if not isinstance(row, dict) or type(row.get('record')) is not int:
            continue
        proof = row.get('宿主回执')
        if ((mid := independent_id(proof)) is not None and proof.get('recoveredAt')
                and isinstance(payload := proof.get('payloadSHA256'), str)):
            recovered.setdefault((row['record'], payload), set()).add(mid)
    saved = {}
    for number, record in records.items():
        payload = record['投递SHA256']
        by_number = recovered.get((number, payload), set())
        by_unique_payload = direct.get(payload, set()) if payload_counts[payload] == 1 else set()
        saved[number] = by_number | by_unique_payload
    return saved


def current_display_evidence(sess):
    """逐条锚到仓外原授权，单条证据缺失不影响同日其他条。"""
    day = sess['day']
    records = {rec['M']: rec for rec in sess['releases']
               if rec.get('day') == day and rec.get('端') in ('GPT', 'Claude')
               and isinstance(rec.get('投递SHA256'), str) and rec['投递SHA256']}
    if not any(record.get('宿主预留') for record in records.values()):
        return {}
    try:
        head, events = evidence.Ledger(ROOT).read(remember=False)
        if not head:
            return {}
        commits = git('rev-list', '--reverse', '--first-parent', head).split()
        need(len(commits) == len(events), '显示核对找不到原放行提交')
    except DISPLAY_UNAVAILABLE:
        return {}
    saved = display_saved_message_ids(sess, records)
    results, messages, screenshots = {}, {}, {}
    for event, commit in zip(events, commits, strict=True):
        record = event.get('record', {})
        number = record.get('M')
        if number not in records or record != records[number]:
            continue
        # 原端套接字是当前协议可核的来源范围，协议没有可信线程字段。
        side = record['端']
        saved_ids = saved.get(number, set())
        for mid in saved_ids:
            messages.setdefault((side, str(mid)), set()).add(number)
        if not record.get('宿主预留'):
            continue
        try:
            verified, mid, screenshot, details = display_release_evidence(event, commit, saved_ids)
        except DISPLAY_UNAVAILABLE:
            continue
        results[number] = verified, details
        if mid is not None:
            messages.setdefault((side, str(mid)), set()).add(number)
        if screenshot:
            screenshots.setdefault(screenshot, []).append(number)
    for numbers in messages.values():
        if len(numbers) > 1:
            for number in numbers:
                verified, details = results.setdefault(number, (set(), []))
                verified.clear()
                details[:] = ['同一原端平台消息号与其他放行共用']
    for numbers in screenshots.values():
        if len(numbers) > 1:
            for number in numbers:
                verified, details = results[number]
                verified.discard('版面')
                details.append('版面截图与其他放行共用')
    return results


def display_pending_lines(sess, current):
    seen = {}
    complete = {}
    for row in display_records(sess['day'])['items']:
        if row['结论'] == '有缺':
            seen.setdefault(row['M'], []).append(row['说明'])
        elif row['结论'] == '完整':
            complete.setdefault(row['M'], []).append(row.get('说明') or '完整')
    pending = {}
    out = []
    for record in sess['releases']:
        number = record['M']
        verified, details = current.get(number, (set(), []))
        missing = tuple(part for part in DISPLAY_EVIDENCE if part not in verified)
        if not missing:
            continue
        if details:
            out.append('- 第%d条核回：%s' % (number, '；'.join(details)))
        if number in complete:
            out.append('- 第%d条已登记显示完整（既往观察）：%s' % (number, '；'.join(complete[number])))
        if number in seen:
            out.append('- 第%d条手机显示有缺：%s（既往观察，待当前证据核回）' % (number, '；'.join(seen[number])))
        pending.setdefault(missing, []).append(str(number))
    for missing, numbers in pending.items():
        scope = '、'.join(missing) + '待核，不拦保存'
        out.append('- 平台显示待核（' + scope + '）：第' + '、'.join(numbers) + '条')
    return out or ['- 本日放行的手机显示均已核']


def cmd_daily(a):
    """生成日报：放行、审查、漏网问题、交接节（事实自动生成）。"""
    def active_daily_session():
        sess = current_session() if a.day is None else load_session(a.day)
        rt = runtime()
        need(sess.get('day') == rt.get('day') and sess.get('segments'),
             '日报须取同一课程日的实际会话与运行账，不能以当前事实重写历史日报')
        return sess, rt

    snapshot, _ = active_daily_session()
    display = current_display_evidence(snapshot)
    # 平台及远端读回在锁外。先核最新放行与回执仍匹配，再串行读旧分析并写日报。
    with evidence.checkout_lock(ROOT):
        sess, rt = active_daily_session()
        if any(sess.get(key) != snapshot.get(key) for key in ('day', 'releases', '投递回执', '接管回执')):
            display = {}
        return write_daily_report(a, sess, rt, display)


def write_daily_report(a, sess, rt, display):
    reg = registry()
    rec = receipt_now()
    names = stage_names(reg)
    lines = ['# 第%d天发送闸门日报' % sess['day'], '', '## 放行', '']
    recovered = {row['record'] for row in sess.get('接管回执', [])}
    for r in sess['releases']:
        lines.append('- 第%d条｜%s｜%s｜%s｜审查%d份%s' % (r['M'], r['at'], r['类型'], names.get(r.get('阶段'), r.get('阶段') or '—'),
                                                     len(r.get('审查', [])), '｜按截图补记' if r['M'] in recovered else ''))
        if r.get('学生上条'):
            lines.append('  学生上条：' + r['学生上条'][:120])
    lines += ['', '## 手机显示', '']
    lines += display_pending_lines(sess, display)
    lines += ['', '## 漏网问题', '']
    lines += daily_miss_lines(sess['day'])
    wait = waiting_submissions(sess,rt)
    lines += ['', '## 交接（事实部分由闸门生成）', '', *daily_facts(sess, rt, reg, rec, wait), '']
    out = REPORT / ('第%02d天.md' % sess['day'])
    # 重算事实时保留教师已写的复盘及其小节；显式 --分析 才替换原分析。
    heading = DAILY_ANALYSIS_HEADING
    note = a.note
    if note is None and out.is_file():
        _, found, previous = out.read_text(encoding='utf-8').partition('\n' + heading + '\n')
        if found:
            note = previous.strip('\n')
            if sess.get('中停凭据'):
                proof = sess['中停凭据']
                old_stop = daily_stop_fact(proof)
                note = note.removesuffix(old_stop).rstrip('\n')
    lines += [heading, '', note or '（待写）', '']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines), encoding='utf-8')
    print('日报：' + rel(out))
    return 0


def dayend_check(stop, planned):
    probs = []
    rt = runtime()
    day = rt.get('day')
    sess = load_session(day)
    if not sess['segments'] and not sess['releases']:
        return ['当前没有课堂会话，不能核定日结或中停']
    if stop != bool(sess.get('中停')) or (stop and not verified_stop(sess)):
        probs.append('日结模式与已核实的停课原话或接管事件不符')
    wait,issues=pending_submissions(sess,rt)
    probs.extend(issues)
    if wait and not stop:
        probs.append('普通日结仍有待核作答：'+'、'.join(wait))
    rep = REPORT / ('第%02d天.md' % day)
    instructions = ''
    if not rep.is_file():
        probs.append('缺日报：先运行“日报”')
    else:
        t = rep.read_text(encoding='utf-8')
        marker = '## 交接（事实部分由闸门生成）'
        analysis = DAILY_ANALYSIS_HEADING
        parts = re.split(r'^' + re.escape(marker) + r'$', t, flags=re.MULTILINE)
        miss_section = re.split(r'^## 漏网问题$', parts[0], flags=re.MULTILINE)
        try:
            if len(miss_section) != 2 or miss_section[-1].strip('\n').splitlines() != daily_miss_lines(day):
                probs.append('日报漏网问题与当天核回的回归出处不一致，请用“日报”更新后再保存')
        except GateError as exc:
            probs.append(str(exc))
        tail = parts[-1].partition('\n' + analysis + '\n')
        expected = daily_facts(sess, rt, registry(), receipt_now(), wait + issues)
        if len(parts) != 2 or not tail[1] or tail[0].strip('\n').splitlines() != expected:
            probs.append('日报交接的待核作答、运行事实或日结产物指纹与本次核验不一致')
        findings, instructions = daily_analysis_issues(tail[2], sess, rt)
        probs.extend(findings)
        for product in daily_product_paths(day):
            probs.extend(daily_product_issues(product, day, planned))
        if rel(rep) not in planned and changed_vs_head([rel(rep)]):
            probs.append('日报未列入保存')
    if sess.get('state') != '日结中' and not (sess.get('state') == 'closed' and sess.get('日结完成至') == len(sess['releases'])):
        probs.append('还没运行“日结开始”')
    segment_start = (sess['segments'][-1] if sess['segments'] else {}).get('开始前放行数', 0)
    start = max(segment_start, sess.get('日结开始前放行数', segment_start))
    closing = next((r for r in reversed(sess['releases'][start:]) if r['类型'] == '收口'), None)
    if closing is None:
        probs.append('还没有放行收口（中停时为中停说明）')
    elif instructions:
        path = ROOT / closing.get('草稿', '')
        if (not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT)
                or sha_file(path) != closing.get('草稿SHA256')):
            probs.append('本续段收口原稿与放行指纹不一致')
        else:
            _, body = parse_draft(path.read_bytes().decode('utf-8'))
            if not daily_closing_matches(body, instructions):
                probs.append('本续段收口须逐字使用日报中的改进指令')
    for r in sess['releases']:
        for rv in r.get('审查', []):
            if changed_vs_head([rv['file']]) and rv['file'] not in planned:
                probs.append('审查记录未列入保存：' + rv['file'])
    for rid in pending_requirement_confirmations(day):
        probs.append('日结须确认本日课堂要求的原话、取代关系及执行落点：' + rid)
    probs += self_test()
    return probs


def cmd_dayend_check(a):
    if getattr(a, 'release_check', False) and not a.stop:
        day = runtime().get('day')
        session = load_session(day)
        if not session['segments'] and not session['releases']:
            paths = set(a.files or []) | set(changed_vs_head())
            def class_output(path):
                return (is_class_fact(path) or path.startswith((rel(SESS) + '/', rel(REPORT) + '/'))
                        or any(re.search(pattern, path) for pattern in DAYEND_PRODUCTS))
            need(not session_path(day).exists() and not head_bytes(rel(session_path(day)))
                 and not any(class_output(path) for path in paths),
                 '缺真实课堂会话，不能以维护释放保存课堂事实或日结产物')
            print('本次是无课维护释放，无课堂日结；保存仍须通过对账。')
            return 0
    probs = dayend_check(a.stop, a.files or [])
    if probs:
        print('日结检查不过，不能释放授课权：')
        for x in probs[:60]:
            print('  ' + x)
        return 1
    if a.write:
        rt = runtime()
        sess = load_session(rt.get('day'))
        if sess['releases'] and sess.get('日结完成至', 0) < len(sess['releases']):
            sess['日结完成至'] = len(sess['releases'])
            sess['state'] = 'closed'
            target,advance=expected_day(rt)
            sess['备课待办']=dict(课程日=target,续段=not advance,依据运行账SHA256=sha_file(ROOT/RUNTIME),
                                  命令='备课 %d'%target,说明='课外按实际停点核对本日准备，缺封存则继续备课及独立审查')
            save_session(sess)
    print('日结检查通过。')
    return 0


def cmd_new_requirement(a):
    sess = current_session()
    rows = {'items':append_requirements()}
    need(not (git_dir()/'831-gate-pending.json').exists(),'先核回上一条已预留的真实投递，再登记新要求')
    scope = dict(类型=[x.strip() for x in (a.types or '').split(',') if x.strip()],
                 禁用=a.ban or [], 必含=a.must or [], 取代=a.replaces or '')
    proof = native_ok(sess['side'],'verify-user-requirement',dict(day=sess['day'], words=a.words, scope=scope))
    need(proof.get('userMessageId') and proof.get('original') == a.words,'课堂要求必须绑定学生真实原话')
    if sess.get('待处置要求'):
        need(sess['待处置要求'] == proof['userMessageId'],'先处置上一条要求')
    sess['待处置要求'] = proof['userMessageId']
    save_session(sess)
    need(proof.get('boundScopeSHA256') == evidence.digest(scope),
         '宿主未核实此原话的适用类型、取代关系及具体执行落点')
    need(set(scope['类型']) <= set(ONSPOT_TYPES + SEALED_TYPES + NO_REVIEW),'要求含未知消息类型，须修正适用范围')
    need(all(isinstance(w,str) and w.strip() for w in scope['必含']+scope['禁用']),'禁用和必含内容不得为空')
    for pattern in scope['禁用']:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise GateError('禁用正则无效：'+str(exc)) from exc
    existing = [r for r in rows['items'] if r.get('宿主原话号') == proof['userMessageId']]
    if existing:
        need(len(existing)==1 and existing[0]['原话']==a.words and all(existing[0].get(k)==v for k,v in scope.items()),
             '同一要求消息已有不同落点；修改须取新的用户原话')
        sess.pop('待处置要求',None)
        save_session(sess)
        print('已登记 ' + existing[0]['id'] + '，沿用原生效编号。')
        return 0
    active = requirement_scopes(rows['items'])
    types = requirement_types(scope)
    if scope['取代']:
        replaced = active.get(scope['取代'])
        need(replaced is not None, '取代项须是实际生效的旧要求')
        need(replaced[1] & types, '新旧要求适用类型无交集，不能取代')
    need(requirement_checks(dict(scope,id='待编号')), '要求仅面向免审消息时须有可执行的禁用或必含落点')
    observed = proof.get('observedAt')
    try:
        instant = _dt.datetime.fromisoformat(observed)
        need(instant.tzinfo is not None, '宿主原话时间须含时区')
    except (ValueError,TypeError) as exc:
        raise GateError('新要求缺可核对的宿主原话时间') from exc
    rid = 'REQ-%s-%03d' % (instant.astimezone(BJ).strftime('%Y%m%d'), len(rows['items']) + 1)
    item = dict(id=rid, 原话=a.words, 时间=observed, 天=sess['day'], 起始编号=len(sess['releases'])+1,
                登记端=sess['side'], 前缀SHA256=evidence.digest(rows['items']), **scope)
    if scope['取代']:
        item['取代按类型'] = True
    draft = dict(id=rid, file='发送闸门/追加/课中新要求.json', section=rid, text=a.words, fp=item_fp(a.words))
    cands = conflict_candidates(draft)
    for old, remaining in active.values():
        overlap = bool(remaining & types)
        opposing = overlap and (any(re.search(p,w) for p in old.get('禁用',[]) for w in scope['必含'])
                                or any(re.search(p,w) for p in scope['禁用'] for w in old.get('必含',[])))
        if opposing or old['id']==scope['取代']:
            cands.append(dict(id=old['id'],text=old['原话']))
        if opposing:
            need(old['id']==scope['取代'],'新旧必含与禁用相冲突；须明确取代 '+old['id'])
    disp = {}
    for d in (a.conflicts or []):
        m = re.match(r'^(\S+?)[=:：](不冲突|已改成一致|以新要求为准)[，,:：]?(.*)$', d)
        need(m, '冲突处置写成“编号=不冲突，理由”“编号=以新要求为准，理由”')
        disp[m.group(1)] = m.group(2) + '：' + m.group(3)
    lack = [c for c in cands if c['id'] not in disp]
    if lack:
        print('候选冲突条目（逐条处置后才生效）：')
        for c in lack:
            print('  ' + c['id'] + '｜' + c['text'][:80].replace('\n', ' '))
        return 1
    need(all(len(v.split('：',1)[-1].strip()) >= 4 for v in disp.values()), '每一候选冲突须有对应理由')
    item.update(冲突处置=disp, 宿主原话号=proof['userMessageId'])
    attestation = native_ok(sess['side'],'register-requirement-event',item)
    need(isinstance(attestation.get('eventId'),str) and attestation['eventId'].strip()
         and attestation.get('boundPayloadSHA256')==evidence.digest(item),'真实原话、范围、取代与生效编号未获宿主登记')
    item['宿主登记号'] = attestation['eventId']
    rows['items'].append(item)
    save_json(ADD / '课中新要求.json', rows)
    sess.pop('待处置要求',None)
    save_session(sess)
    print('已登记 %s，下一条起生效。' % rid)
    return 0


def cmd_practice(a):
    sess_open = any(load_json(f).get('state') == 'open' for f in SESS.glob('第*天.json'))
    need(not sess_open, '课中不追加有效做法：日结开始后再加')
    need(a.text.strip(), '有效做法须有实际正文')
    existing = practices()
    pid = 'PR-%03d' % (len(existing) + 1)
    fake = dict(id=pid, file='发送闸门/追加/已验证有效做法.json', section=pid, text=a.text, fp=item_fp(a.text))
    cands = conflict_candidates(fake)
    disp = {}
    for value in a.conflicts or []:
        match = re.fullmatch(r'(\S+?)=(不冲突|已改成一致)[，,:：]\s*(\S.*)', value)
        need(match and match[1] not in disp, '有效做法冲突处置须逐条写明“编号=不冲突，理由”或“编号=已改成一致，依据”')
        disp[match[1]] = match[2] + '：' + match[3]
    lack = [c for c in cands if c['id'] not in disp]
    if lack:
        print('候选冲突条目（逐条处置后才收）：')
        for c in lack:
            print('  ' + c['id'] + '｜' + c['text'][:80].replace('\n', ' '))
        return 1
    row = dict(id=pid, 做法=a.text, 类型=[x for x in (a.types or '').split(',') if x],
               证据=a.evidence or [], 冲突处置=disp, 时间=now())
    row['反馈凭据'] = practice_feedback(row, {})
    save_json(ADD / '已验证有效做法.json', {'items':existing + [row]})
    print('已追加 %s；对应条目须在维护时并入讲课框架。' % pid)
    return 0


def cmd_takeover(a):
    sess = current_session()
    side = teaching_lock_at()['holder']
    verify_capability(side)
    _, takeover = current_takeover_commit(side)
    shots = a.shots or []
    nums = [int(n) for n in a.numbers or []]
    need(shots and len(set(nums)) == len(nums) == len(shots), '截图须与连续的真实编号逐条对应')
    recovered = []
    receipts = []

    def check_takeover(rows):
        day = sess['day']
        need(all(row['record']['day'] <= day for row in rows if row['kind'] == 'release'),
             '远端放行含晚于待接管会话的课程日')
        remote = session_log_events(rows, day)
        existing = sess['releases']
        need([row['record'] for row in remote[:len(existing)]] == existing, '已有会话与远端放行历史不同')
        missing = remote[len(existing):]
        need(nums == [row['record']['M'] for row in missing], '截图编号与远端未恢复的连续放行不符')
        for filename, row in zip(shots, missing):
            path = ROOT / filename
            need(path.is_file() and not path.is_symlink() and rel(path).startswith('手机课堂记录/'), '截图须为手机课堂记录中的普通文件')
            rec = row['record']
            shot_sha = sha_file(path)
            result = native_ok(side, 'verify-takeover-delivery', dict(event=row, shotSHA256=shot_sha, takeover=takeover))
            need(result.get('messageId') and result.get('payloadSHA256') == rec['投递SHA256'] and result.get('recoveredAt'),
                 '截图与实际学生消息或时间核不回')
            check_delivery_deadline(rec, result)
            if has_continuation_proof(rec) or (rec.get('类型') == '小结' and rec.get('课段')):
                check_continuation_record(rec, result)
            elif framework_proof_required(rec):
                check_framework_continuation_record(rec, result)
            recovered.append(rec)
            receipts.append(dict(截图=rel(path), sha256=shot_sha, record=rec['M'], 宿主回执=result))

    evidence.Ledger(ROOT).read(check_events=check_takeover)
    sess['side'] = side
    sess['releases'].extend(recovered)
    sess.setdefault('接管回执',[]).extend(receipts)
    save_session(sess)
    print('已从远端逐条核回并绑定截图 %d 条。' % len(receipts))
    return 0

def cmd_canary(a):
    need(not any(load_json(f).get('state') == 'open' for f in SESS.glob('第*天.json')),
         '课中不能更新考核池：日结开始后再加')
    rows = load_json(ADD / '考核池.json', default={'items': []})
    i = a.snippet.find(a.error) if a.error else -1
    if a.bad:
        need(i >= 0, '错处原文须在片段里')
    cid = 'K%03d' % (len(rows['items']) + 1)
    row = dict(id=cid, 片段=a.snippet, 坏=bool(a.bad), 针对条文=a.target or '', 锚点长度=len(a.error or ''),
               锚点指纹=sha_text(a.error) if a.error else '', 来源=a.source or '')
    if a.replaces is not None:
        row['替代'] = a.replaces
    rows['items'].append(row)
    active_canaries(rows['items'])
    save_json(ADD / '考核池.json', rows)
    print('已追加考核样例 ' + cid)
    return 0


# ───────────────────────── 命令行 ─────────────────────────
def cmd_selftest(a):
    rt = runtime()
    day, _ = expected_day(rt)
    probs = self_test(day if a.seal else None)
    if probs:
        print('自检不过：')
        for x in probs[:120]:
            print('  ' + x)
        if len(probs) > 120:
            print('  ……共 %d 条' % len(probs))
        return 1
    res = regression_results()
    print('自检通过：条目 %d 条全部已确认；执行回归 %d 条全部达到预期；保留 %d 条历史记录。'
          % (len(current_items()), len(res), len(REGRESSION_RETAINED_QUOTES)))
    return 0


def cmd_first_review(a):
    draft, target = review_slot(a)
    _, raw_draft, _, _ = read_draft(draft)
    original, receipt, rejected = review_artifacts(target)
    need(not any(head_bytes(path.relative_to(ROOT).as_posix()) is not None
                 for path in (target, original, receipt, rejected)),
         '此代号已有入库记录；请读回原件，改稿或换人用新代号')
    source = Path(a.original)
    need(not source.resolve().is_relative_to(G) and not source.resolve().is_relative_to(review_ledger_path()),
         '首交请直接交审查者原件，闸门目录内的工作副本不参与首次收件')
    raw = review_file_bytes(source)
    need(raw is not None, '缺审查者原件')
    event = review_event(target, 'received')
    draft_sha = sha_text(raw_draft)
    if event is None:
        need(all(review_file_bytes(p) is None for p in (target, original, receipt, rejected)),
             '门边已有无首次来源的未入库审单或凭单；请原样另存仓外，另用新代号收正式原件')
        # 记录收件当时已可核回的同组先件。两件同次入库后，其他检出也能辨别顺序。
        preceding = []
        for peer in sibling_reviews(draft, a.supplement):
            local = review_event(peer, 'received')
            prior = local[0] if local else head_json(rel(review_artifacts(peer)[1]))
            if prior and prior['草稿SHA256'] == draft_sha:
                preceding.append(prior['仓外提交'])
        event = append_review_event(target, 'received', raw, {'草稿SHA256': draft_sha, '在前同组首收': preceding})
    first, stored = event
    need(raw == stored and first['草稿SHA256'] == draft_sha,
         '该代号已收其他字节或其他稿版；原件保留，改稿或换人用新代号')
    freeze_review_bytes(original, raw)
    freeze_review_bytes(receipt, review_record_bytes(first))
    freeze_review_bytes(target, raw)
    print('首次正式审单原件：' + rel(original) + ' SHA256 ' + first['原件SHA256'])
    print('仓外收件提交：' + first['仓外提交'])
    print('待正常闸门判定：' + rel(target))
    return 0


def adjudicate_first_review(draft, target, supplement, raw, *, allow_body_failure=False, packet_out=None):
    try:
        rv = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, ['F26 审单须为 UTF-8 编码的 JSON 对象']
    if not isinstance(rv, dict):
        return None, ['F26 审单须为 JSON 对象']
    slot = rv.get('审查序号', 1)
    prefix = rv.get('考核池长度')
    if type(slot) is not int or slot not in (1, 2):
        return None, ['F26 审查序号须为1或2']
    if type(prefix) is not int or not 0 < prefix <= len(load_json(ADD / '考核池.json')['items']):
        return None, ['F26 考核池长度不符']
    day = int(draft.parent.name[1:-1])
    prepared = draft.parent.parent == PREP
    _, _, header, _ = read_draft(draft)
    numbered = supplement or required_reviews(header.get('类型'), False, prepared) > 1
    try:
        packet = make_packet(draft, slot, prefix)
    except GateError as exc:
        if not str(exc).startswith('考核池不足：'):
            raise
        # 当前池也不足时是教学输入未就绪；只有审单自报的前缀不足才是业务拒因。
        canary_pick(sha_text(read_draft(draft)[1]), slot)
        return None, ['F26 审单所报考核池前缀不足以签出有效审查包']
    if supplement:
        q = rv.get('补审依据')
        if not isinstance(q, dict) or not isinstance(q.get('问题'), str):
            return None, ['F26 补审单须保留问题和补审依据']
        try:
            packet = packet_with_supplement(packet, q['问题'])
        except GateError as exc:
            if str(exc).startswith('该稿没有此项待补审问题或规则版本不符：'):
                return None, ['F26 ' + str(exc)]
            raise
        if rv['补审依据'] != packet['补审依据']:
            return None, ['F26 补审单的稿件、版本或问题指纹不符']
    side = ('GPT' if day > 1 else None) if prepared else load_session(day).get('side')
    if packet_out is not None:
        packet_out.update(packet)
    try:
        row, issues = verify_review_file(target, rv, packet, side, numbered=numbered, current=True,
                                         allow_body_failure=allow_body_failure)
    except evidence.EvidenceError as exc:
        # 通用宿主拒绝也可能来自暂时故障。只归档签发服务明确识别的审单错误。
        if str(exc).removeprefix('宿主拒绝该操作：') in (
                '审查号不是本地输入服务签发的', '审查号签发时绑定的是另一个审查包',
                '同一审查号已用于另一份审单', '审单的审查者、型号或强度与签发登记不同',
                '审查者与写稿人相同'):
            return None, ['F26 ' + str(exc)]
        raise
    return row, [issue['code'] + ' ' + issue['msg'] for issue in issues]


def bound_review_paths(draft):
    # 已有放行或封存引用的原签不参与新签之间的冲突判退。
    if draft.parent.parent == PREP:
        seal_path = draft.parent / '封存清单.json'
        seals = [last_saved_seal(draft.parent), load_json(seal_path, default={})]
        return {row['file'] for seal in seals for item in seal.get('items', [])
                if item.get('草稿') == rel(draft) for row in review_files(item)}
    day = int(draft.parent.name[1:-1])
    sessions = [load_session(day), head_json(rel(session_path(day)), default={})]
    return {row['file'] for sess in sessions for release in sess.get('releases', [])
            for row in release.get('审查', [])}


def earlier_first_review(peer, first, target, current):
    # 同一收件仓依提交父链；跨检出已有入库的先件可由后件所见教学提交证明。
    if first['仓外提交'] in current.get('在前同组首收', []):
        return True
    if review_event(target, 'received') and review_event(peer, 'received'):
        return review_git('merge-base', '--is-ancestor', first['仓外提交'], current['仓外提交'], absent=1) is not None
    receipt = review_artifacts(peer)[1]
    return git('--no-replace-objects', 'show', current['收录时教学提交'] + ':' + rel(receipt),
               check=False, binary=True) == review_record_bytes(first)


def review_conflict_reasons(draft, target, supplement, first, row, bound):
    binding = load_json(target).get('补审依据') if supplement else None
    for peer in sibling_reviews(draft, supplement):
        if peer == target or (draft.parent.parent == PREP and rel(peer) in bound):
            continue
        prior, rejection = checked_first_review(peer)
        if (prior is None or rejection or prior['草稿SHA256'] != first['草稿SHA256']
                or not earlier_first_review(peer, prior, target, first)):
            continue
        if supplement:
            try:
                rv = load_json(peer)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(rv, dict) or rv.get('补审依据') != binding:
                continue
        other, _ = adjudicate_first_review(draft, peer, supplement, review_file_bytes(peer),
                                          allow_body_failure=not supplement)
        if other:
            shared = [k for k in ('principal', 'runId', 'challengeId', '审查序号') if other[k] == row[k]]
            if shared:
                return ['F26 同组后到审单与先收件 ' + peer.name + '（' + prior['原件SHA256']
                        + '）重复：' + '、'.join(shared)]
    return []


def cmd_first_decline(a):
    draft, target = review_slot(a)
    _, _, rejected = review_artifacts(target)
    event = review_event(target, 'rejected')
    if event is None:
        first, saved_rejection = checked_first_review(target)
        need(first is not None, '首次退件须有首收记录')
        if saved_rejection:
            print('已入库退件：' + '、'.join(saved_rejection['拒因']))
            return 0
        need(first['草稿SHA256'] == sha_text(read_draft(draft)[1]), '首收对应另一版草稿，保留原件')
        bound = bound_review_paths(draft)
        need(rel(target) not in bound, '原签已用于放行或封存，请按历史原包核回')
        raw = review_file_bytes(target)
        row, reasons = adjudicate_first_review(draft, target, a.supplement, raw, allow_body_failure=not a.supplement)
        if row:
            reasons = review_conflict_reasons(draft, target, a.supplement, first, row, bound)
        need(reasons, '正常闸门未判退，不能归档为无效原件。正文不通过时用“双审返修”核同版两份原件')
        event = append_review_event(target, 'rejected', raw, {'收件提交': first['仓外提交'], '拒因': reasons})
    receipt, raw = event
    need(raw == review_file_bytes(target), '退件原字节与门边审单不符')
    freeze_review_bytes(rejected, review_record_bytes(receipt))
    checked_first_review(target)
    print('退件原件SHA256 ' + receipt['原件SHA256'])
    print('\n'.join(receipt['拒因']))
    print('退件凭单：' + rel(rejected))
    return 0


def cmd_first_read(a):
    _, target = review_slot(a)
    original, _, _ = review_artifacts(target)
    if head_bytes(target.relative_to(ROOT).as_posix()) is None:
        first = review_event(target, 'received')
        need(first is not None, '该审单没有首次正式收件记录')
        receipt, raw = first
        retired = review_event(target, 'rejected')
        rejection = retired[0] if retired is not None else None
        need(retired is None or (retired[1] == raw and rejection['收件提交'] == receipt['仓外提交']),
             '仓外退件未绑定同一首收原件')
        storage = '仓外本地首收'
    else:
        receipt, rejection = checked_first_review(target, committed=True)
        need(receipt is not None, '这是已经入库的旧审单，保留原历史字节；没有首次收件记录')
        raw = head_bytes(original.relative_to(ROOT).as_posix())
        storage = '已入库首收'
    if a.out:
        output = Path(a.out).resolve()
        need(not output.is_relative_to(ROOT) and not output.is_relative_to(review_ledger_path()),
             '只可将原字节导出至仓外新文件')
        with open(output, 'xb') as stream:
            stream.write(raw)
    print(review_record_bytes(dict(来源=storage, 首收=receipt, 退件=rejection,
                                   仓外已核回=review_event(target, 'received') is not None)).decode('utf-8'), end='')
    return 0


def cmd_revision_batch(a):
    _, gate = teacher_instruction()
    revision = load_module('发送闸门/双审返修.py', 'gate831_revision_batch')
    print(json.dumps(revision.collect(gate, a), ensure_ascii=False, indent=2))
    return 0


def packet_with_supplement(pk, question):
    p = ROOT / pk['草稿']
    prior = last_saved_seal(p.parent)
    it = next((r for r in prior.get('items', []) if r['草稿'] == rel(p)), None)
    need(it, '须先有已保存的原封存')
    it = recover_original_packets(it)
    original, versions, _ = prior_question_reviews(it, pk, stored_review_side(it['审查']))
    changes = changed_questions_since(original, pk, sealed=it.get('封存适用审查项'))
    return supplement_packet(pk, question, changes, versions.get(question, it['原审规则版本']), rules_version())


def cmd_packet(a):
    require_confirmed_review_rules(a.draft)
    pk = make_packet(a.draft, a.n)
    if getattr(a, 'question', None):
        pk = packet_with_supplement(pk, a.question)
    out = Path(a.out) if a.out else None
    role_archive = getattr(a, 'role_archive', None)
    text = json.dumps(pk, ensure_ascii=False, indent=1)
    if out:
        # 审查包导出只新建文件；教学资产、运行账及任何已存在档案不能覆盖。
        target = out.resolve()
        if target.is_relative_to(ROOT):
            need(target.is_relative_to(G / '审查包') and target.suffix == '.json','仓库内只许输出新建的发送闸门/审查包/*.json')
        if role_archive:
            write_packet_and_role_archive(a, pk, text, out, target, role_archive)
        else:
            teacher_package(a.draft, pk, out=out, number=a.n)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x', encoding='utf-8') as file:
                file.write(text)
        print('审查包：' + str(out))
    else:
        teacher_package(a.draft, pk, number=a.n, role_archive=role_archive)
        print(text)
    return 0


def write_packet_and_role_archive(a, packet, text, out, target, role_archive):
    archive = Path(role_archive).resolve()
    need(target != archive and not target.exists(), '正式审查包和派工包须各自指向不同的新文件')
    need(archive.suffix.lower() == '.zip' and not archive.is_relative_to(ROOT)
         and not archive.is_relative_to(review_ledger_path()), '角色包须输出为仓外的新 ZIP')
    need(not archive.exists() and not Path(role_archive).is_symlink(), '角色包输出已存在：' + str(archive))
    target.parent.mkdir(parents=True, exist_ok=True)
    archive.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode('utf-8')
    with (tempfile.TemporaryDirectory(prefix='.审查包-', dir=target.parent) as packet_dir,
          tempfile.TemporaryDirectory(prefix='.角色包-', dir=archive.parent) as archive_dir):
        staged_packet = Path(packet_dir) / '审查.json'
        staged_archive = Path(archive_dir) / '角色.zip'
        staged_packet.write_bytes(data)
        teacher_package(a.draft, packet, out=out, number=a.n, role_archive=staged_archive)
        os.link(staged_packet, target)
        try:
            os.link(staged_archive, archive)
        except OSError:
            # 保留本次并发期间由其他进程创建、替换或编辑的文件。
            try:
                if os.path.samestat(staged_packet.stat(), target.lstat()) and target.read_bytes() == data:
                    target.unlink()
            except FileNotFoundError:
                pass
            raise


def cmd_status(a):
    files = sorted(SESS.glob('第*天.json'))
    if not files:
        print('还没有会话。')
        return 0
    s = load_json(files[-1])
    print('第%d天｜状态 %s｜续段 %d｜已放行 %d 条｜下一条：第%d天·第%d条｜端 %s' % (
        s['day'], s.get('state'), len(s['segments']), len(s['releases']), s['day'], len(s['releases']) + 1,
        s.get('side')))
    lines, ok, lack = sealed_status(s['day'])
    print('封存：' + ('全部有效' if ok else '；'.join(lack[:5])))
    pend = sum(1 for c in confirmations().values() if (c.get('复核') != '已确认' or not c.get('确认人')))
    print('对照待GPT复核：%d 条' % pend)
    return 0


def cmd_table(a):
    conf = confirmations()
    for it in current_items():
        c = conf.get(it['id']) or {}
        st = '已确认' if c.get('fp') == it['fp'] and c.get('复核') == '已确认' and c.get('确认人') else '未确认'
        if a.unconfirmed and st == '已确认':
            continue
        print('%s｜%s｜%s｜%s｜%s' % (it['id'], st, '、'.join(c.get('检查', [])), it['file'], it['text'][:60].replace('\n', ' ')))
    return 0


def cmd_fingerprint(a):
    print(rules_version())
    return 0


def daily_preparer(day,quiet=False):
    import types
    # 命令入口与经 importlib 独立加载的验收器共用相同模块绑定。
    gate=sys.modules.get(__name__) or types.SimpleNamespace(**globals())
    return load_module('发送闸门/日计划组装.py','gate831_daily_preparer').prepare_day(gate,day,quiet=quiet)


def cmd_prepare(a):
    need(a.day>0,'备课日号须为正整数')
    active=[s for p in SESS.glob('第*天.json') if (s:=load_json(p)).get('state') in ('open','日结中','待换日')]
    need(not active,'第%d天会话尚未关闭，显式备课只能在课外进行'%active[0]['day'] if active else '')
    return daily_preparer(a.day)


def main(argv=None):
    global _PRACTICE_CACHE
    ap = argparse.ArgumentParser(prog='发送闸门.py', description='831 发送闸门')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('主控指令', help='在教师侧查看当前环节、同版派工和验收条件',
                       epilog='独审默认派发学生正文与图。按返回的绑定由本人顺读后，加 --顺读件 用同一代号、会话及序号领后卷。')
    p.add_argument('--天', dest='day', type=int)
    p.add_argument('--稿', dest='draft', type=Path)
    p.add_argument('--环节', dest='stage', choices=('接手', '备课', '冷读', '独审', '取稿', '课堂', '保存', '验收'))
    p.add_argument('--派发', dest='role', choices=('主控', '作者', '冷读', '独审'), help='先核角色、可见材料和适用回执，再给该角色教师卡')
    p.add_argument('--代号', dest='reviewer', help='本次接收人的经核身份')
    p.add_argument('--会话', dest='session', help='本次接收人的经核独立会话标识')
    p.add_argument('--输出', dest='out', type=Path, help='将已核本次角色材料导出至仓外 ZIP')
    p.add_argument('--顺读件', dest='first_read', type=Path, help='本人顺读原件返回后，用同一代号、会话及审查序号领取后卷')
    p.add_argument('--序号', dest='number', choices=(1, 2), type=int, default=1, help='正式审查包序号')
    p.add_argument('--补审', dest='question', metavar='问题编号', help='查看或派发该问题的现行正式补审包')
    p.add_argument('--json', action='store_true', help='教师侧以 JSON 输出')
    p = sub.add_parser('开课'); p.add_argument('--原话', dest='words', required=True); p.add_argument('--端', dest='side', required=True)
    p.add_argument('--确认原事务', dest='confirm', action='store_true')
    p.set_defaults(fn=cmd_open)
    p = sub.add_parser('端能力验证'); p.add_argument('--端', dest='side', required=True, choices=('GPT','Claude')); p.set_defaults(fn=cmd_capability)
    p = sub.add_parser('放行日志核验'); p.set_defaults(fn=cmd_log_status)
    p = sub.add_parser('核回投递', help='已入日志而本端缺回执时，按原放行向宿主只读查回已送达记录')
    p.set_defaults(fn=cmd_recover_delivery)
    p = sub.add_parser('取'); p.add_argument('--序号', dest='index', type=int); p.add_argument('--学生上条', dest='student_prev', default='')
    p.add_argument('--倒退原话', dest='back_words', default=''); p.add_argument('--重发原因', dest='resend_reason', default='')
    p.add_argument('--继续事件', dest='summary_event', help='实收后用户新发“继续”的原消息号，适用于合并小结、同型框架及段尾后的新净题')
    p.add_argument('--学生上条事件', dest='student_reply_event', help='相邻讲解间学生真实回复的原消息号')
    p.set_defaults(fn=cmd_take)
    p = sub.add_parser('核'); p.add_argument('draft'); p.add_argument('--学生上条', dest='student_prev', default='')
    p.add_argument('--继续事件', dest='summary_event', help='本段正文实收后用户说“继续”的原消息号，仅用于小结')
    p.add_argument('--学生上条事件', dest='student_reply_event', help='相邻讲解间学生真实回复的原消息号')
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser('记录过程'); p.add_argument('--阶段', dest='stage',required=True)
    p.add_argument('--学生事件',dest='event',required=True); p.add_argument('--附记',dest='details'); p.set_defaults(fn=cmd_progress)
    p = sub.add_parser('核回过程'); p.add_argument('--天',dest='day',type=int)
    p.add_argument('--学生事件',dest='event',required=True); p.set_defaults(fn=cmd_progress_readback)
    p = sub.add_parser('审查包', epilog='仅供主控核准备材料。独审从主控指令 --派发 独审 分阶段领取。审查者原件返回后走首次收件。备课用备课/第NN天，'
                                       '当场稿用会话/草稿/第NN天；均在发送闸门目录下。')
    p.add_argument('draft'); p.add_argument('--序号', dest='n', type=int, default=1)
    p.add_argument('--补审', dest='question', metavar='问题编号',
                   help='变化问题分别用序号 1 和 2 交两位独立审查者，再走首次收件 --补审')
    p.add_argument('--输出', dest='out')
    p.add_argument('--派工包', dest='role_archive', type=Path, help='另准备仓外主控教师 ZIP')
    p.set_defaults(fn=cmd_packet)
    for command, function, help_text in (
            ('首次收件', cmd_first_review, '在仓外保全审查者原件并建立待核工作副本'),
            ('首次退件', cmd_first_decline, '用原闸门核退并保留原件、拒因及原校验'),
            ('首次原件', cmd_first_read, '按同一草稿和代号读回首次正式提交的原字节和凭单')):
        p = sub.add_parser(command, help=help_text, description=help_text)
        p.add_argument('draft', metavar='草稿', help='发送闸门/备课/第NN天/稿.md 或发送闸门/会话/草稿/第NN天/稿.md')
        p.add_argument('--代号', dest='reviewer', required=True, help='改稿或换审查者用新代号')
        p.add_argument('--补审', dest='supplement', action='store_true')
        if command == '首次收件':
            p.add_argument('original', metavar='审查者原件', help='审查者首次返回的文件，直接收件，先不写门边工作副本')
        elif command == '首次原件':
            p.add_argument('--输出', dest='out', help='导出未改动的原字节到仓外新文件')
        p.set_defaults(fn=function)
    p = sub.add_parser('双审返修', help='对照同版两份正式首收；主控确认后固定作者合单')
    p.add_argument('draft', metavar='草稿')
    p.add_argument('--代号', dest='reviewers', action='append', default=[], help='正式首次收件代号；每份指定一次')
    p.add_argument('--确认', dest='confirm', metavar='合单SHA256', help='主控亲核全部原判及分歧后填预览摘要')
    p.set_defaults(fn=cmd_revision_batch)
    p = sub.add_parser('冷读包'); p.add_argument('draft')
    p.add_argument('--派工包', dest='role_archive', type=Path, help='另准备仅含本轮学生材料的仓外新 ZIP')
    p.set_defaults(fn=cmd_cold_packet)
    p = sub.add_parser('冷读交前核对', help='只读核对冷读首件格式和本轮实际学生材料')
    p.add_argument('draft', metavar='本稿')
    p.add_argument('original', type=Path, metavar='首件原稿')
    p.add_argument('--派工包', dest='role_archive', type=Path, required=True)
    p.set_defaults(fn=cmd_cold_receipt_precheck)
    p = sub.add_parser('环境自检'); p.set_defaults(fn=cmd_environment)
    p = sub.add_parser('显示核对'); p.add_argument('--天', dest='day', type=int); p.add_argument('--条', dest='number', type=int, required=True)
    p.add_argument('--截图', dest='shot', required=True); p.add_argument('--结论', dest='result', required=True); p.add_argument('--说明', dest='detail', default='')
    p.set_defaults(fn=cmd_display_check)
    p = sub.add_parser('出站图'); p.set_defaults(fn=cmd_outbound_images)
    p = sub.add_parser('外部核验'); p.add_argument('--提交', dest='commit', default='origin/main'); p.set_defaults(fn=cmd_external_check)
    p = sub.add_parser('备课'); p.add_argument('day',type=int); p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser('封存'); p.add_argument('day', type=int); p.set_defaults(fn=cmd_seal)
    p = sub.add_parser('新要求'); p.add_argument('words'); p.add_argument('--类型', dest='types', default='')
    p.add_argument('--禁用', dest='ban', action='append'); p.add_argument('--必含', dest='must', action='append')
    p.add_argument('--取代', dest='replaces', default=''); p.add_argument('--冲突处置', dest='conflicts', action='append')
    p.set_defaults(fn=cmd_new_requirement)
    p = sub.add_parser('有效做法'); p.add_argument('text'); p.add_argument('--证据', dest='evidence', action='append')
    p.add_argument('--类型', dest='types', default=''); p.add_argument('--冲突处置', dest='conflicts', action='append')
    p.set_defaults(fn=cmd_practice)
    p = sub.add_parser('接管补记'); p.add_argument('--截图', dest='shots', action='append'); p.add_argument('--编号', dest='numbers', action='append')
    p.add_argument('--时间', dest='at'); p.set_defaults(fn=cmd_takeover)
    p = sub.add_parser('合成回归', help='按已登记模板生成一条回归样例，只打印 JSON',
                       description='可从冻结素材及已验前项组合新例，也可核原装入授权的签发原件。只打印 JSON。',
                       epilog=SYNTHETIC_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--配方', dest='recipe', help='整段组合或已验前项的 JSON 配方文件')
    p.add_argument('--签发原件', dest='issued', help='核回受保护装入所授权的独立发行原件，只打印已验原件')
    p.add_argument('template', nargs='?', choices=SYNTHETIC_VERDICTS, metavar='{' + ','.join(SYNTHETIC_VERDICTS) + '}')
    p.add_argument('serial', nargs='?', type=int, metavar='序号', help='1 至 9999')
    p.set_defaults(fn=cmd_synthetic_sample)
    p = sub.add_parser('自检'); p.add_argument('--含封存', dest='seal', action='store_true'); p.set_defaults(fn=cmd_selftest)
    p = sub.add_parser('对照表'); p.add_argument('--未确认', dest='unconfirmed', action='store_true'); p.set_defaults(fn=cmd_table)
    p = sub.add_parser('确认对照'); p.add_argument('id'); p.add_argument('--检查', dest='checks'); p.add_argument('--理由', dest='reason')
    p.add_argument('--冲突处置', dest='conflicts', action='append', help='可重复：候选编号=不冲突，理由 或 候选编号=已改成一致，旧编号→新编号，改后如何一致'); p.add_argument('--确认人', dest='by', required=True)
    p.add_argument('--删除', dest='delete', action='store_true'); p.set_defaults(fn=cmd_confirm)
    p = sub.add_parser('考核锚点'); p.add_argument('--片段', dest='snippet', required=True); p.add_argument('--错处原文', dest='error', default='')
    p.add_argument('--坏', dest='bad', action='store_true'); p.add_argument('--针对条文', dest='target'); p.add_argument('--来源', dest='source')
    p.add_argument('--替代', dest='replaces', help='更正仍有效的同类考核题，保留原题及历史回放')
    p.set_defaults(fn=cmd_canary)
    p = sub.add_parser('对账'); p.add_argument('--写回执', dest='write', action='store_true'); p.add_argument('--文件', dest='files', action='append')
    p.add_argument('--补核', dest='repair'); p.set_defaults(fn=cmd_reconcile)
    p = sub.add_parser('日结开始'); p.add_argument('--中停', dest='stop', action='store_true')
    p.add_argument('--原话',dest='words'); p.add_argument('--接管事件',dest='takeover'); p.set_defaults(fn=cmd_dayend_start)
    p = sub.add_parser('日报'); p.add_argument('--天', dest='day', type=int); p.add_argument('--分析', dest='note')
    p.set_defaults(fn=cmd_daily)
    p = sub.add_parser('日结检查'); p.add_argument('--中停', dest='stop', action='store_true'); p.add_argument('--文件', dest='files', action='append')
    p.add_argument('--写', dest='write', action='store_true')
    p.add_argument('--释放检查', dest='release_check', action='store_true')
    p.set_defaults(fn=cmd_dayend_check)
    p = sub.add_parser('状态'); p.set_defaults(fn=cmd_status)
    p = sub.add_parser('指纹'); p.set_defaults(fn=cmd_fingerprint)
    a = ap.parse_args(argv)
    previous_practice_cache, _PRACTICE_CACHE = _PRACTICE_CACHE, {}
    try:
        def dispatch():
            if a.cmd in ('指纹', '合成回归'):
                return a.fn(a)
            if a.cmd == '主控指令' and a.role in ('冷读', '独审') and a.draft:
                require_confirmed_review_rules(a.draft)
            try:
                instruction, gate = teacher_instruction()
                if a.cmd == '主控指令':
                    return instruction.show(gate, a)
                instruction.notify(gate, a)
            except Exception as exc:
                diagnostic = (a.cmd in ('状态', '环境自检', '自检', '外部核验', '放行日志核验', '对照表', '核回过程')
                              or a.cmd == '对账' and not (a.write or a.repair)
                              or a.cmd == '日结检查' and not a.write)
                if not diagnostic:
                    raise TeacherInstructionError(f'教师指令校验失败，已在执行{a.cmd}前中止：{exc}') from exc
                print(f'教师指令校验失败，继续只读诊断：{exc}', file=sys.stderr)
            return a.fn(a)

        lock_commands = {'首次收件','首次退件','首次原件','双审返修','备课','开课','取','核','核回投递','记录过程','核回过程','封存','接管补记','对账','日结开始','日结检查','新要求','端能力验证','确认对照','有效做法','考核锚点','显示核对'}
        if a.cmd in lock_commands:
            with evidence.checkout_lock(ROOT):
                return dispatch()
        return dispatch()
    except TeacherInstructionError as e:
        print('闸门拒绝：' + str(e), file=sys.stderr)
        return 1
    except (GateError, evidence.EvidenceError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        print('闸门拒绝：' + str(e))
        return 1
    finally:
        _PRACTICE_CACHE = previous_practice_cache


if __name__ == '__main__':
    sys.exit(main())
