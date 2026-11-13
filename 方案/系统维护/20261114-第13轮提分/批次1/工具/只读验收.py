"""第13轮批次1只读验收；在仓库根运行，所有产物仅写新的外置 --out。

本程序汇集第十节1—7的实测和精确人审绑定，不造人审、课堂事实或第8节的新检出证据。
第8节须在另一个新检出里运行同一命令，由外层记录检出与该次实际输出。
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
REG = '方案/课堂执行/已审课堂活动登记R5.json'
REGCOPY = '资料/教学备课/R5完整复验/活动与子阶段登记.json'
CFG = '方案/30天任务配置.json'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
CLASS_GATE = '方案/课堂执行/课堂准入核验R5.py'
ROOT_BATCH = '方案/系统维护/20261114-第13轮提分/批次1'
HELPER = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
REFCHECK = '方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py'
EXTRACTOR = '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py'
SNAPSHOT = '方案/系统维护/20261113-首周复审暂停快照/未准入成果完整快照.zip'
RETIRE_BASE = 'af74c9cb67f33c5b593308e2f5e61ed42e512f43'
HISTORY_PREFIXES = ('方案/系统维护/', '方案/会话交接/', '学习记录/', '手机课堂记录/')
TEMPLATES = ('这是交付清单，不是解题顺序。', '这是核漏清单，不是解题顺序。',
             '这是清单，不是解题顺序。', '这不是解题顺序。', '这是要交清单，不是解题顺序。',
             '本轮净题逐项要求的余额、关系、条件与判断', '该题原文逐问要求的结果与依据')
BACKEND_WORDS = ('历史字段', 'jsonPointer', '运行账', '准入', '候选稿', '教师备注',
                 '主控', '非作者', '装入', '作者重算', '原配方', '安全自编', '安全题', '保护卷')
BACKEND_PATTERN = re.compile('|'.join(map(re.escape, BACKEND_WORDS)) + r'|(?<![A-Za-z0-9_])R(?:[5-9]|1[0-2])(?!\d)')
UNICODE_SCRIPTS = re.compile(r'[\u2070-\u209f\u1d2c-\u1d6a\u2c7c¹²³ˢ]')
HEADING = re.compile(r'^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
SHA = re.compile(r'^[0-9a-f]{64}$')


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def value_sha(value):
    raw = value.encode('utf-8') if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return sha(raw)


def at(value, pointer):
    need(isinstance(pointer, str) and (pointer == '' or pointer.startswith('/')), '非法JSON指针')
    if pointer == '':
        return value
    for token in pointer[1:].split('/'):
        token = token.replace('~1', '/').replace('~0', '~')
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def is_protected(path):
    return any('histor' in str(k).lower() or 'retired' in str(k).lower()
               or str(k) in {'authorLineChecks', 'R2NormativeAnswerRefs', 'sourceNormativeRefs'} for k in path)


def protected_spans(raw):
    """保留原始JSON片段字节；不是重新序列化后比较，也不把新增容器冒旧容器。"""
    text = raw.decode('utf-8-sig')
    dec = json.JSONDecoder()
    found = {}
    def ws(i):
        while i < len(text) and text[i] in ' \r\n\t':
            i += 1
        return i
    def parse(i, path):
        i = ws(i)
        if is_protected(path):
            value, end = dec.raw_decode(text, i)
            found[path] = (value, text[i:end].encode('utf-8'))
            return end
        if text[i] == '{':
            i = ws(i + 1)
            if text[i] == '}':
                return i + 1
            while True:
                key, i = dec.raw_decode(text, i)
                need(isinstance(key, str), 'JSON键非字符串')
                i = ws(i)
                need(text[i] == ':', 'JSON对象缺冒号')
                i = ws(parse(i + 1, path + (key,)))
                if text[i] == '}':
                    return i + 1
                need(text[i] == ',', 'JSON对象缺逗号')
                i = ws(i + 1)
        if text[i] == '[':
            i = ws(i + 1)
            if text[i] == ']':
                return i + 1
            n = 0
            while True:
                i = ws(parse(i, path + (n,)))
                n += 1
                if text[i] == ']':
                    return i + 1
                need(text[i] == ',', 'JSON数组缺逗号')
                i = ws(i + 1)
        return dec.raw_decode(text, i)[1]
    end = parse(0, ())
    need(not text[end:].strip(), 'JSON尾部非空')
    return found


class Reader:
    def __init__(self, root):
        self.root = root
        self.observed = {}
        self.cache = {}
        self.git_cache = {}
    def path(self, rel):
        need(isinstance(rel, str) and rel and not Path(rel).is_absolute(), '源路径必须为仓库相对路径')
        p = (self.root / rel).resolve()
        need(p.is_relative_to(self.root), '源路径越界：' + rel)
        return p
    def raw(self, rel):
        if rel not in self.cache:
            raw = self.path(rel).read_bytes()
            self.cache[rel] = raw
            self.observed[rel] = sha(raw)
        return self.cache[rel]
    def load(self, rel):
        return json.loads(self.raw(rel).decode('utf-8-sig'))
    def git_raw(self, rel, ref='HEAD'):
        key = (ref, rel)
        if key not in self.git_cache:
            p = subprocess.run(['git', 'show', ref + ':' + rel], cwd=self.root, capture_output=True)
            self.git_cache[key] = p.stdout if p.returncode == 0 else None
        return self.git_cache[key]
    def changed(self):
        return [rel for rel, old in self.observed.items()
                if not self.path(rel).is_file() or sha(self.path(rel).read_bytes()) != old]


class Output:
    def __init__(self, requested, root):
        requested = Path(requested).absolute()
        need(not os.path.lexists(requested), '--out必须为新目录')
        self.path = requested.resolve()
        need(not self.path.is_relative_to(root), '--out不得位于仓库内')
        self.path.mkdir(parents=True, mode=0o700, exist_ok=False)
    def path_for(self, name):
        need(Path(name).name == name and name not in ('', '.', '..'), '产物名必须是单层文件名')
        p = self.path / name
        need(not os.path.lexists(p), '产物已存在：' + name)
        return p
    def write(self, name, value):
        raw = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        p = self.path_for(name)
        with p.open('xb') as stream:
            stream.write(raw)
        return p


def command(root, output, name, argv):
    p = subprocess.run([sys.executable, '-I', '-B', *argv], cwd=root, capture_output=True, text=True)
    output.write(name + '.stdout.txt', p.stdout.encode('utf-8'))
    output.write(name + '.stderr.txt', p.stderr.encode('utf-8'))
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = None
    return {'returncode': p.returncode, 'json': data}


def reference_positions(rd, use_head):
    def read(f):
        return rd.git_raw(f) if use_head else rd.raw(f)
    base = json.loads(read('831-base-manifest.json').decode('utf-8-sig'))
    gate = json.loads(read('方案/课堂执行/R5当前升级准入.json').decode('utf-8-sig'))
    files = sorted(f for f in set(base['files']) | set(gate['approvedSourceHashes'])
                   if f.endswith('.json') and not f.startswith(HISTORY_PREFIXES))
    cache, bad = {}, []
    text_cache, json_cache = {}, {}
    def target(f):
        if f not in cache:
            try:
                raw = read(f)
            except FileNotFoundError:
                raw = None
            cache[f] = (sha(raw), raw) if raw is not None else (None, None)
        return cache[f]
    def decoded_target(rel, as_json=False):
        # 与target使用同一份已缓存字节；按文件分别缓存解码/JSON解析，异常仍由原调用处分为pointer。
        memo = json_cache if as_json else text_cache
        if rel not in memo:
            try:
                value = json.loads(decoded_target(rel)) if as_json else target(rel)[1].decode('utf-8-sig')
                memo[rel] = (True, value)
            except Exception as exc:
                memo[rel] = (False, exc)
        ok, value = memo[rel]
        if not ok:
            raise value
        return value
    def walk(value, path, owner):
        if isinstance(value, dict):
            if any('histor' in str(k).lower() or 'retired' in str(k).lower() for k in path):
                return
            f, claimed = value.get('file'), value.get('sha256')
            if isinstance(f, str) and isinstance(claimed, str) and not f.startswith(('D:', '/')):
                digest, raw = target(f)
                if digest is not None:
                    error = None
                    if claimed != digest:
                        error = 'file'
                    elif isinstance(value.get('jsonPointer'), str) and isinstance(value.get('valueSHA256'), str):
                        try:
                            observed = decoded_target(f) if f.endswith('.md') and value['jsonPointer'] == '' else (decoded_target(f, True) if value['jsonPointer'] in ('', '/') else at(decoded_target(f, True), value['jsonPointer']))
                            if value_sha(observed) != value['valueSHA256']:
                                error = 'value'
                        except (ValueError, KeyError, IndexError, TypeError):
                            error = 'pointer'
                    if error:
                        bad.append({'owner': owner, 'path': list(path), 'kind': error,
                                    'target': f, 'pointer': value.get('jsonPointer')})
            for k, child in value.items():
                walk(child, path + (k,), owner)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, path + (i,), owner)
    for f in files:
        raw = read(f)
        if raw is None:
            continue
        try:
            obj = json.loads(raw.decode('utf-8-sig'))
        except ValueError:
            continue  # 与获授权的引用核对工具同语义；不把其未覆盖的内容冒已覆盖。
        walk(obj, (), f)
    return bad


def read_review(rd, rel, kind):
    doc = rd.load(rel)
    need(doc.get('passed') is True and doc.get('nonAuthor') is True and doc.get('errors') == [],
         kind + '必须为明确通过、无错误的非作者审单')
    need(isinstance(doc.get('entries' if kind != '数值审查' else 'coveredFields'), list), kind + '缺少逐项列表')
    return doc


def slash_review_map(rd, rel):
    doc = read_review(rd, rel, '非除法审查')
    result = {}
    for row in doc['entries']:
        need(row.get('division') is False and row.get('token') == '/' and isinstance(row.get('reason'), str)
             and row['reason'].strip(), '非除法条目必须明确division=false并说明语义')
        need(SHA.fullmatch(row.get('valueSHA256', '')) and type(row.get('offset')) is int, '非除法条目缺精确值指纹/偏移')
        key = (row['file'], row['pointer'], row['valueSHA256'], row['offset'], '/')
        need(key not in result, '非除法条目重复')
        result[key] = row
    return result


def original_word_map(rd, rel):
    if not rel:
        return {}
    doc = read_review(rd, rel, '原题原词审查')
    result = {}
    for row in doc['entries']:
        need(row.get('kind') == 'original-wording' and isinstance(row.get('reason'), str) and row['reason'].strip(), '原题原词条目未说明依据')
        source = row['originalSourceRef']
        need(set(source) == {'file', 'sha256', 'jsonPointer'}, '原题原词依据必须精确到原文件、指纹与指针')
        raw = rd.raw(source['file'])
        need(sha(raw) == source['sha256'], '原词证据源指纹失配')
        value = at(json.loads(raw.decode('utf-8-sig')), source['jsonPointer'])
        need(isinstance(value, str) and row['token'] in value, '原词证据未包含该原词')
        key = (row['file'], row['pointer'], row['valueSHA256'], row['offset'], row['token'])
        need(key not in result, '原题原词条目重复')
        result[key] = row
    return result


def masked_link_destinations(text):
    chars, excluded = list(text), []
    for match in re.finditer(r'!?\[[^\]\n]*\]\(([^)\n]*)\)', text):
        start, end = match.span(1)
        chars[start:end] = ' ' * (end - start)
        excluded.append({'start': start, 'end': end, 'destination': text[start:end]})
    return ''.join(chars), excluded


def empty_sections(text):
    lines = text.splitlines()
    headings = [(i, len(m.group(1)), m.group(2)) for i, line in enumerate(lines) if (m := HEADING.match(line))]
    errors = []
    for i, depth, title in headings:
        end = next((n for n, other_depth, _ in headings if n > i and other_depth <= depth), len(lines))
        substantive = False
        for line in lines[i + 1:end]:
            line = line.strip()
            if not line or HEADING.match(line) or re.fullmatch(r'[-*_]{3,}', line) or line in (r'\[', r'\]', '$$', '```'):
                continue
            substantive = True
            break
        if not substantive:
            errors.append({'line': i + 1, 'depth': depth, 'title': title})
    return errors


def scan_publication(rd, rows, slash_rel, original_rel):
    slashes = slash_review_map(rd, slash_rel)
    originals = original_word_map(rd, original_rel)
    used_slashes, used_originals = set(), set()
    failures, exemptions, ignored = [], [], []
    kinds = {'后台用语': 0, 'Unicode上下标': 0, '未审斜线': 0, '空小节': 0, '套话': 0}
    for row in rows:
        f, ptr, text = row['file'], row['pointer'], row['text']
        actual = at(rd.load(f), ptr)
        need(actual == text and row['valueSHA256'] == value_sha(text), '提取后源值漂移：' + f + ptr)
        digest = row['valueSHA256']
        prose, link_destinations = masked_link_destinations(text)
        if link_destinations:
            ignored.append({'file': f, 'pointer': ptr, 'valueSHA256': digest, 'destinations': link_destinations})
        for match in BACKEND_PATTERN.finditer(prose):
            key = (f, ptr, digest, match.start(), match.group())
            if key in originals:
                used_originals.add(key)
                exemptions.append(originals[key])
            else:
                kinds['后台用语'] += 1
                failures.append({'kind': '后台用语', 'file': f, 'pointer': ptr, 'offset': match.start(), 'token': match.group(), 'valueSHA256': digest})
        for match in UNICODE_SCRIPTS.finditer(prose):
            kinds['Unicode上下标'] += 1
            failures.append({'kind': 'Unicode上下标', 'file': f, 'pointer': ptr, 'offset': match.start(), 'token': match.group(), 'valueSHA256': digest})
        for match in re.finditer('/', prose):
            key = (f, ptr, digest, match.start(), '/')
            if key in slashes:
                used_slashes.add(key)
            else:
                kinds['未审斜线'] += 1
                failures.append({'kind': '未审斜线', 'file': f, 'pointer': ptr, 'offset': match.start(), 'token': '/', 'valueSHA256': digest})
        for token in TEMPLATES:
            for match in re.finditer(re.escape(token), prose):
                kinds['套话'] += 1
                failures.append({'kind': '套话', 'file': f, 'pointer': ptr, 'offset': match.start(), 'token': token, 'valueSHA256': digest})
        for issue in empty_sections(text):
            kinds['空小节'] += 1
            failures.append({'kind': '空小节', 'file': f, 'pointer': ptr, 'valueSHA256': digest, **issue})
    unused_slashes = [slashes[k] for k in set(slashes) - used_slashes]
    unused_originals = [originals[k] for k in set(originals) - used_originals]
    # 陈旧处置不能悄悄留着充当未来豁免；精确条目须与这次实际扫描完全对应。
    return {'passed': not failures and not unused_slashes and not unused_originals,
            'days': [1, 30], 'publishedFields': len(rows), 'counts': kinds,
            'failures': failures, 'reviewedNonDivisionSlashCount': len(used_slashes),
            'originalWordingExemptions': exemptions, 'ignoredLinkDestinations': ignored,
            'unusedSlashDispositions': unused_slashes, 'unusedOriginalDispositions': unused_originals}


def numeric_review(rd, rows, rel):
    doc = read_review(rd, rel, '数值审查')
    covered = {}
    for entry in doc['coveredFields']:
        need(SHA.fullmatch(entry.get('valueSHA256', '')), '数值审查缺少精确值指纹')
        key = (entry['file'], entry['pointer'])
        need(key not in covered, '数值审查字段重复')
        value = at(rd.load(entry['file']), entry['pointer'])
        need(value_sha(value) == entry['valueSHA256'], '数值审查绑定的当前值已变：' + str(key))
        consistent = entry.get('resultConsistent') is True
        correction = entry.get('intentionalCorrection')
        corrected = isinstance(correction, dict) and all(isinstance(correction.get(k), str) and correction[k].strip() for k in ('before', 'after', 'reason'))
        need(consistent or corrected, '数值审查未明确一致或逐条解释有意更正')
        need(isinstance(entry.get('basis'), str) and entry['basis'].strip(), '数值审查缺少该字段的审查依据')
        covered[key] = entry
    needed = {}
    for row in rows:
        if 'R12ReadingGuide' in row['pointer'].split('/'):
            continue  # 读题释义另由内容实审覆盖，不把释义当计算结果。
        if not any(m.get('publicationChannel') in ('primary:teaching', 'primary:answer') for m in row['materials']):
            continue
        old = rd.git_raw(row['file'])
        try:
            old_value = at(json.loads(old.decode('utf-8-sig')), row['pointer']) if old is not None else None
        except (ValueError, KeyError, IndexError, TypeError):
            old_value = None
        if old_value != row['text']:
            needed[(row['file'], row['pointer'])] = row['valueSHA256']
    missing = [{'file': f, 'pointer': p, 'valueSHA256': digest} for (f, p), digest in needed.items() if (f, p) not in covered]
    return {'passed': not missing, 'modifiedTeacherBodyFields': len(needed), 'boundReviewedFields': len(covered),
            'missingFields': missing, 'intentionalCorrections': [v for v in covered.values() if v.get('intentionalCorrection')],
            'boundary': '本程序只核独立逐字段审单与实际当前值的绑定及覆盖，不把字符串或数值抽样冒数学证明。'}


def compare_results(before, after, expected_material_ids=None):
    """只收完整、规范的两份真实回放；不把宽松passed或相同数量冒逐请求相同。"""
    problems = []
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {'passed': False, 'schemaErrors': ['before/after必须为results对象'], 'differences': {}}
    roles = {}
    for label, results in (('before', before), ('after', after)):
        if len(results) != 3546:
            problems.append(label + ':请求数不是3546')
        material_roles = {}
        for key, errors in results.items():
            if not isinstance(key, str) or '|' not in key:
                problems.append(label + ':请求键格式错误:' + repr(key))
                continue
            material, role = key.rsplit('|', 1)
            if not material or role not in ('student', 'teacher'):
                problems.append(label + ':材料/角色键错误:' + key)
            material_roles.setdefault(material, set()).add(role)
            if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
                problems.append(label + ':errors不是字符串列表:' + key)
            elif errors != sorted(set(errors)):
                problems.append(label + ':errors不是排序去重的原始错误列表:' + key)
            elif any(e.startswith('EXC:') for e in errors):
                problems.append(label + ':出现异常代替实际准入判定:' + key)
        if len(material_roles) != 1773 or any(v != {'student', 'teacher'} for v in material_roles.values()):
            problems.append(label + ':不是1773材料各student/teacher双角色')
        if expected_material_ids is not None and set(material_roles) != set(expected_material_ids):
            problems.append(label + ':材料集合与当前登记不完全相同')
        roles[label] = len(material_roles)
    before_keys, after_keys = set(before), set(after)
    missing, added = sorted(before_keys - after_keys), sorted(after_keys - before_keys)
    differences = {key: {'before': before.get(key), 'after': after.get(key)}
                   for key in sorted(before_keys | after_keys) if before.get(key) != after.get(key)}
    return {'passed': not problems and not missing and not added and not differences,
            'baselineRequests': len(before), 'currentRequests': len(after), 'materialCounts': roles,
            'schemaErrors': problems, 'removedKeys': missing, 'addedKeys': added, 'differences': differences}


def preservation(rd):
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=rd.root).decode('utf-8').split('\0')
    tracked = [f for f in tracked if f]
    differences, byte_differences, new_protected, retired = [], [], [], []
    checked, unchanged_json = 0, 0
    # 指令明确要求的恢复必须无条件核查：不能被未改文件的快速路径或HEAD缺字段绕过。
    for f in (REG, REGCOPY):
        original = rd.git_raw(f, RETIRE_BASE)
        need(original is not None, '缺指定退役恢复原件：' + f)
        original_fields = protected_spans(original)
        current_fields = protected_spans(rd.raw(f))
        path = ('retiredMonolithicToolBindings',)
        need(path in original_fields, '指定提交缺23条退役原字段：' + f)
        af_value, af_raw = original_fields[path]
        observed = current_fields.get(path)
        ok = (isinstance(af_value, list) and len(af_value) == 23 and observed is not None
              and isinstance(observed[0], list) and len(observed[0]) == 23
              and observed[0] == af_value and observed[1] == af_raw)
        checked += 1
        retired.append({'file': f, 'count': len(af_value) if isinstance(af_value, list) else None,
                        'matchesSpecifiedOriginalValueAndBytes': ok, 'originalCommit': RETIRE_BASE})
        if not ok:
            differences.append({'file': f, 'path': list(path), 'reason': '指定23条退役恢复未逐字匹配af74c9c'})
    for f in tracked:
        if not f.endswith('.json'):
            continue
        old = rd.git_raw(f)
        if old is None:
            continue
        try:
            current = rd.raw(f)
        except FileNotFoundError:
            differences.append({'file': f, 'reason': '原JSON文件被删除'})
            continue
        if old == current:
            unchanged_json += 1
            continue
        before, after = protected_spans(old), protected_spans(current)
        for path, (value, raw) in before.items():
            checked += 1
            if f in (REG, REGCOPY) and path == ('retiredMonolithicToolBindings',):
                continue  # 已在循环外无条件逐值、逐字节检查；没有跳过恢复要求。
            if path not in after or after[path][0] != value:
                differences.append({'file': f, 'path': list(path), 'reason': '原受保护值变化或删除'})
            elif after[path][1] != raw:
                byte_differences.append({'file': f, 'path': list(path), 'reason': '原受保护值序列化片段字节变化'})
        new_protected.extend({'file': f, 'path': list(p)} for p in set(after) - set(before))
    with zipfile.ZipFile(rd.path(SNAPSHOT)) as z:
        manifest = json.loads(z.read('manifest.json'))
    runtime_ok = sha(rd.raw(RUN)) == manifest['unchangedRuntimeSHA256']
    config_ok = sha(rd.raw(CFG)) == manifest['unchangedConfigSHA256']
    old_learning = {f for f in tracked if f.startswith('学习记录/')}
    actual_learning = {p.relative_to(rd.root).as_posix() for p in rd.path('学习记录').rglob('*') if p.is_file() or p.is_symlink()}
    learning_bad = [{'file': f, 'reason': '学习记录新增或删除'} for f in sorted(old_learning ^ actual_learning)]
    for f in sorted(old_learning & actual_learning):
        if rd.path(f).is_symlink() or rd.raw(f) != rd.git_raw(f):
            learning_bad.append({'file': f, 'reason': '学习记录字节变化或改成符号链接'})
    old_reg = json.loads(rd.git_raw(REG).decode('utf-8-sig'))
    current_reg = rd.load(REG)
    def activity_contract(reg):
        return [(a['activityId'], a.get('ownerActivityId'), a['day'], a['order'], a['minutes'], a['kind'],
                 [(s['stageId'], s['kind'], s['minutes'], s.get('ownerActivityId'), s.get('scopeIds'), s.get('learningTaskIds')) for s in a['stages']]) for a in reg['activities']]
    stages_ok = len(current_reg['activities']) == len(old_reg['activities']) == 343 and activity_contract(current_reg) == activity_contract(old_reg)
    tasks_ok = [(t['taskId'], t['outputKeys']) for t in current_reg['learningTasks']] == [(t['taskId'], t['outputKeys']) for t in old_reg['learningTasks']]
    scopes_ok = [(t['scopeId'], t['outputKeys']) for t in current_reg['scopeRoutes']] == [(t['scopeId'], t['outputKeys']) for t in old_reg['scopeRoutes']]
    cfg = rd.load(CFG)
    capacity = [d['capacityMinutes'] for d in cfg['days']]
    budget_ok = len(capacity) == 30 and all(x == 300 for x in capacity) and sum(capacity) == 9000
    class_gate_ok = rd.raw(CLASS_GATE) == rd.git_raw(CLASS_GATE)
    copies_ok = rd.raw(REG) == rd.raw(REGCOPY)
    return {'passed': not differences and not byte_differences and runtime_ok and config_ok and not learning_bad
            and stages_ok and tasks_ok and scopes_ok and budget_ok and class_gate_ok and copies_ok,
            'checks': {'existingProtectedValues': not differences, 'existingProtectedRawBytes': not byte_differences,
                       'runtimeSnapshotSHA256': runtime_ok, 'configurationSnapshotSHA256': config_ok,
                       'allLearningBytes': not learning_bad, 'activityStageContract': stages_ok,
                       'taskOutputKeys': tasks_ok, 'scopeOutputKeys': scopes_ok,
                       'dailyAndTotalMinutes': budget_ok, 'classroomGateBytes': class_gate_ok, 'registryCopies': copies_ok},
            'changedJSONProtectedFrontiersCompared': checked, 'unchangedJSONFilesByBytes': unchanged_json,
            'protectedDifferences': differences, 'protectedRawByteDifferences': byte_differences,
            'newProtectedFieldsReportedSeparately': new_protected, 'specifiedRetiredRestoration': retired,
            'learningFiles': len(old_learning), 'learningDifferences': learning_bad,
            'runtimeSHA256': sha(rd.raw(RUN)), 'configurationSHA256': sha(rd.raw(CFG)),
            'activities': len(current_reg['activities']), 'stageCount': sum(len(a['stages']) for a in current_reg['activities']),
            'dailyCapacityMinutes': capacity, 'totalCapacityMinutes': sum(capacity)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True)
    ap.add_argument('--baseline', default=ROOT_BATCH + '/改前回放.json')
    ap.add_argument('--slash-review', default=ROOT_BATCH + '/非除法逐项审查.json')
    ap.add_argument('--numeric-review', default=ROOT_BATCH + '/数值逐字段审查.json')
    ap.add_argument('--original-term-review')
    args = ap.parse_args()
    root = Path.cwd().resolve()
    need((root / '协作入口.md').is_file() and (root / '.git').exists(), '必须在仓库根目录运行')
    rd, output = Reader(root), Output(args.out, root)
    checks = {}
    def check(name, fn):
        try:
            checks[name] = fn()
        except (Exception, SystemExit) as exc:
            checks[name] = {'passed': False, 'error': type(exc).__name__ + ': ' + str(exc)}
        output.write(name + '.json', checks[name])
    # 在运行子进程前观察实际执行代码、真实账、配置及学习记录，末尾再次核当前字节。
    code_files = {HELPER, REFCHECK, EXTRACTOR, '手机仓库核验.py',
                  '方案/课堂执行/核验R12当前接续.py', '831_mobile.py', CLASS_GATE}
    code_files.update(f for f in rd.load('方案/课堂执行/R5当前升级准入.json')['approvedSourceHashes']
                      if f.endswith('.py'))
    entry = Path(__file__).resolve()
    if entry.is_relative_to(root):
        entry_relative = entry.relative_to(root).as_posix()
        code_files.add(entry_relative)
        entry_identity = {'file': entry_relative, 'insideRepository': True, 'sha256': sha(rd.raw(entry_relative))}
    else:
        entry_identity = {'file': entry.name, 'insideRepository': False, 'sha256': sha(entry.read_bytes())}
    executed_code = {f: sha(rd.raw(f)) for f in sorted(code_files)}
    for f in (RUN, CFG, REG, CLASS_GATE):
        rd.raw(f)
    for p in rd.path('学习记录').rglob('*'):
        if p.is_file():
            rd.raw(p.relative_to(root).as_posix())
    def simple(argv, product):
        result = command(root, output, product, argv)
        return {'passed': result['returncode'] == 0 and isinstance(result['json'], dict) and result['json'].get('passed') is True, **result}
    check('01-phone', lambda: simple(['手机仓库核验.py', '.'], '01-phone-command'))
    check('02-continuity', lambda: simple(['方案/课堂执行/核验R12当前接续.py'], '02-continuity-command'))
    def replay_check():
        baseline = rd.load(args.baseline)['results']
        report_path = output.path_for('03-original-verify.json')
        result = command(root, output, '03-verify-command', [HELPER, 'verify', str(report_path), args.baseline])
        need(report_path.is_file(), 'verify未生成原始回执')
        report = json.loads(report_path.read_text())
        replay = report['checks']['全部材料准入回放']
        # 基线拒None/非列表等歧义。已审verify在before与实际res的union键集上逐list比较。
        # 故其完整differences={}连同该强schema，足以证明实际keys/errors完全相同；不重复回放。
        material_ids = [m['materialId'] for m in rd.load(REG)['materials']]
        baseline_validation = compare_results(baseline, baseline, material_ids)
        original_checks = {k: v.get('passed') for k, v in report['checks'].items()}
        ok = (result['returncode'] == 0 and replay.get('requests') == 3546
              and replay.get('differences') == {} and replay.get('passed') is True
              and replay.get('lostAllowed') == [] and replay.get('exceptions') == []
              and replay.get('removedRequests') == [] and baseline_validation['passed']
              and bool(original_checks) and all(v is True for v in original_checks.values()))
        return {'passed': ok, 'baselineSHA256': sha(rd.raw(args.baseline)),
                'originalVerifierSHA256': sha(rd.raw(HELPER)),
                'baselineSchemaValidation': {'passed': baseline_validation['passed'],
                    'requests': len(baseline), 'materialCount': baseline_validation.get('materialCounts', {}).get('before'),
                    'schemaErrors': baseline_validation.get('schemaErrors', []),
                    'definition': '1773登记材料各student/teacher；3546键；errors为排序去重字符串列表且无EXC。'},
                'originalVerifyRequests': replay.get('requests'), 'originalVerifyDifferences': replay.get('differences'),
                'actualResultsIdentityByZeroDifferenceProof': ok,
                'rawAfterResultsCollected': False,
                'originalCheckResults': original_checks,
                'strictDefinition': '基线强schema＋已审verify对union键集逐错误列表比较得到完整零差分，证明实际keys/errors完全一致；不是仅不丢放行，不宣称保存raw after。'}
    check('03-strict-replay', replay_check)
    def refs_check():
        current_cmd = command(root, output, '04-current-command', [REFCHECK])
        head_cmd = command(root, output, '04-head-command', [REFCHECK, '--head'])
        current, old = reference_positions(rd, False), reference_positions(rd, True)
        encode = lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True)
        old_set = {encode(r) for r in old}
        added = [r for r in current if encode(r) not in old_set]
        counts_agree = current_cmd['json'] is not None and head_cmd['json'] is not None and current_cmd['json'].get('mismatchedRefs') == len(current) and head_cmd['json'].get('mismatchedRefs') == len(old)
        return {'passed': current_cmd['returncode'] == head_cmd['returncode'] == 0 and counts_agree and len(current) <= len(old) and not added,
                'headMismatchCount': len(old), 'currentMismatchCount': len(current), 'newMismatchPositions': added,
                'headFullPositions': old, 'currentFullPositions': current, 'commandAndFullPositionCountsAgree': counts_agree,
                'positionDefinition': '完整owner/JSON路径/kind/target/pointer；补充遍历不截断120字符。'}
    check('04-references', refs_check)
    rows = []
    def display_check():
        nonlocal rows
        extract = output.path / 'publication'
        need(not extract.exists(), 'publication产物目录已存在')
        result = command(root, output, '05-extractor-command', [EXTRACTOR, '--root', '.', '--out', str(extract), '--days', '1:30'])
        need(result['returncode'] == 0, '实际发布字段提取失败')
        errors = json.loads((extract / 'extraction-errors.json').read_text())
        unknown = json.loads((extract / 'unknown-containers.json').read_text())
        need(not errors and not unknown, '实际出站存在提取错误或未知容器')
        rows = json.loads((extract / 'published-fields.json').read_text())
        scan = scan_publication(rd, rows, args.slash_review, args.original_term_review)
        scan['extractorSummary'] = result['json']
        return scan
    check('05-student-display', display_check)
    check('06-numerics', lambda: numeric_review(rd, rows, args.numeric_review) if rows else {'passed': False, 'error': '未取得真实实际发布字段，不能判断数值审查覆盖'})
    check('07-preservation', lambda: preservation(rd))
    changed = rd.changed()
    checks['readOnlyObservedInputs'] = {'passed': not changed, 'observedFiles': len(rd.observed), 'changed': changed}
    report = {'passed': all(v.get('passed') is True for v in checks.values()), 'readOnly': True,
              'sourceFilesWritten': False, 'studentFactsWritten': False, 'authorizationCreated': False,
              'executionCommit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
              'checks': checks, 'entryCode': entry_identity, 'observedPythonCodeHashes': executed_code,
              'coversTenthItems': [1, 2, 3, 4, 5, 6, 7],
              'eighthItemRequiresSeparateFreshCheckoutExecution': True,
              'boundary': '只读实测和精确人审绑定；本程序不审改稿、不批准新课堂、不自称新检出已运行。'}
    output.write('acceptance.json', report)
    print(json.dumps({'passed': report['passed'], 'checks': {k: v.get('passed') for k, v in checks.items()},
                      'out': str(output.path), 'freshCheckoutExecutionClaimed': False}, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        print(json.dumps({'passed': False, 'error': type(exc).__name__ + ': ' + str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
