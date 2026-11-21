"""第13轮精确已审输入的一键事务；在现有仓库根运行，不提交、不推送、不写课堂事实。

所有源输入为仓库相对路径；--out必须是新的仓库外目录。原工具链先在内部独立检出
运行，全通过后才CAS回写显式publishPaths。失败不reset/clean，不覆盖未知并发内容。
"""
import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
os.environ['GIT_OPTIONAL_LOCKS'] = '0'
SCHEMA = '831-r13-reviewed-edit-bundle-v1'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
CONFIG = '方案/30天任务配置.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
CLASS_GATE = '方案/课堂执行/课堂准入核验R5.py'
REMOVALS = '手机删除记录.json'
FIXED_TOOLS = {
    'r12': '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py',
    'reference': '方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py',
    'extractor': '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py',
    'continuity': '方案/课堂执行/核验R12当前接续.py',
    'phone': '手机仓库核验.py', 'sync': '协作同步.py',
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def relative(value):
    need(isinstance(value, str) and value and '\\' not in value, '源路径须为非空POSIX相对路径')
    p = PurePosixPath(value)
    need(not p.is_absolute() and all(x not in ('', '.', '..') for x in p.parts)
         and '.git' not in p.parts and p.as_posix() == value, '源路径越界或不规范：' + value)
    return value


def source(root, rel):
    rel = relative(rel)
    p = root / rel
    need(p.resolve().is_relative_to(root), '源路径越界：' + rel)
    for part in [p, *p.parents]:
        if part == root:
            break
        need(not part.is_symlink(), '拒绝源路径中的符号链接：' + rel)
    return p


def git(root, *args):
    return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=root)


def load_module(root, rel, name):
    with contextlib.chdir(root):
        spec = importlib.util.spec_from_file_location(name, source(root, rel))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def file_state(root, rel):
    p = source(root, rel)
    if not p.exists():
        return None
    st = p.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, '源必须为独立普通文件：' + rel)
    return {'sha256': digest(p.read_bytes()), 'mode': stat.S_IMODE(st.st_mode)}


def names(root, extra=()):
    listed = git(root, 'ls-files', '--cached', '--others', '--exclude-standard', '-z').decode('utf-8').split('\0')
    return sorted({relative(f) for f in listed if f} | {relative(f) for f in extra})


def ignored_names(root):
    # 仅worker隔离树调用；不扫描或复制真实根的ignored缓存。
    listed = git(root, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').decode('utf-8').split('\0')
    return {relative(f) for f in listed if f}


def snapshot(root, extra=()):
    return {f: file_state(root, f) for f in names(root, extra)}


def changed(before, after):
    return sorted(f for f in set(before) | set(after) if before.get(f) != after.get(f))


def forbidden(rel, frozen):
    return rel.startswith('学习记录/') or rel in {RUNTIME, CONFIG, CLASS_GATE, '授课权.json', '持有端.json'} or rel in frozen


class Products:
    def __init__(self, requested, root):
        p = Path(requested).absolute()
        need(not os.path.lexists(p), '--out必须是新目录')
        self.root = p.resolve()
        need(not self.root.is_relative_to(root) and not root.is_relative_to(self.root), '--out须在仓库外且不能是仓库祖先')
        self.root.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.events = []
        self.created = {}
    def write(self, name, value):
        p = self.root / name
        need(p.resolve().is_relative_to(self.root), '产物路径越界')
        p.parent.mkdir(parents=True, exist_ok=True)
        raw = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        temporary = p.with_name('.' + p.name + '.r13-product-' + uuid.uuid4().hex)
        installed = False
        identity = None
        try:
            with temporary.open('xb') as out:
                st = os.fstat(out.fileno())
                identity = (st.st_dev, st.st_ino)
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            # link的EEXIST原子拒绝覆盖旧产物；完整字节准备好后才发布最终名字。
            os.link(temporary, p, follow_symlinks=False)
            installed = True
            self.created[name] = (identity, digest(raw))
        except BaseException:
            if installed and p.exists() and (p.stat().st_dev, p.stat().st_ino) == identity:
                p.unlink()
            raise
        finally:
            temporary.unlink(missing_ok=True)
        return p
    def withdraw_success(self):
        # finish落盘后又失败时撤下本事务自己的成功草稿，留作失败追溯，不保留假成功入口。
        name = 'transaction.json'
        p = self.root / name
        record = self.created.get(name)
        if not p.exists():
            return True
        if not record or (p.stat().st_dev, p.stat().st_ino) != record[0] or digest(p.read_bytes()) != record[1]:
            return False  # 未知并发产物不覆盖。
        p.rename(self.root / ('aborted-success-' + uuid.uuid4().hex + '.json'))
        self.created.pop(name, None)
        return True
    def run(self, root, label, argv):
        p = subprocess.run([sys.executable, '-I', '-B', *argv], cwd=root, capture_output=True)
        self.write(label + '.stdout.txt', p.stdout)
        self.write(label + '.stderr.txt', p.stderr)
        self.events.append({'step': label, 'argv': argv, 'returncode': p.returncode})
        need(p.returncode == 0, label + '执行失败；见外置原始日志')
        return p.stdout


def check_ref(root, ref):
    need(isinstance(ref, dict) and set(ref) == {'file', 'sha256'}, '精确引用必须恰为file/sha256')
    p = source(root, ref['file'])
    need(p.is_file() and digest(p.read_bytes()) == ref['sha256'], '输入字节不符：' + ref['file'])
    return ref['file']


# 单日补图沿用原R13的独立前批、隔离工作树和原子回写。只处理本次已经逐图审定的显示副本。
DISPLAY_CATALOG = '资料/教学备课/课堂图示实际取用.json'
DISPLAY_TARGETS = {
    '资料/教学备课/R13学生显示/第01天最低开支与余款.png': (
        'CHECK:index-2018-micro-1:early#CURRENT-COMPLETE::original-answer',
        'eaf3053078a14f4583650f1cbad601d85cbc023df7b0352e6085f208eee21996'),
    '资料/教学备课/R13学生显示/第01天两种货币加总.png': (
        'TEACH:W-A01-L06#R5-SAFE-TEACH-1#EXPLAIN::teacher-goal',
        '52151f56c1cfc408d20d85d77d859c279606771972c688f997a06dd98d80eddd'),
}


def require_installed_display_runner(root, bundle):
    own = Path(__file__).resolve().relative_to(root).as_posix()
    runner_sha = digest(Path(__file__).read_bytes())
    approved = json.loads(git(root, 'show', 'HEAD:方案/课堂执行/R5当前升级准入.json'))['approvedSourceHashes']
    manifest = json.loads(git(root, 'show', 'HEAD:831-base-manifest.json'))['files']
    need(own not in bundle['publishPaths'] and digest(git(root, 'show', 'HEAD:' + own)) == runner_sha
         and approved.get(own) == runner_sha and manifest.get(own, {}).get('sha256') == runner_sha,
         '显示附件入口必须已经单独审定并装入HEAD及两处基线')


def stage_display_images(stage, bundle):
    import base64
    records = json.loads(source(stage, bundle['studentDisplayPNGs']['file']).read_bytes())['items']
    need(isinstance(records, dict) and set(records) == set(DISPLAY_TARGETS), '本批只接纳指定的两个新显示文件')
    materials = json.loads(source(stage, REGISTRY).read_bytes())['materials']
    catalog_file = source(stage, DISPLAY_CATALOG)
    catalog_raw = catalog_file.read_bytes()
    catalog = json.loads(catalog_raw)
    validated = []
    for name, (material_id, expected) in DISPLAY_TARGETS.items():
        target = source(stage, name)
        need(not os.path.lexists(target) and name in bundle['publishPaths']
             and name in bundle['preconditions'] and bundle['preconditions'][name] is None,
             '显示附件只准从不存在创建，不能替换历史附件：' + name)
        row = records[name]
        need(set(row) == {'sha256', 'base64'} and row['sha256'] == expected, '未审定的PNG摘要：' + name)
        raw = base64.b64decode(row['base64'], validate=True)
        need(digest(raw) == expected, 'PNG实际字节和批准摘要不一致：' + name)
        found = [m for m in materials if m['materialId'] == material_id]
        need(len(found) == 1, '活动登记无唯一准入材料：' + material_id)
        material = found[0]
        links = [v for v in material['figureReleaseInstructions']
                 if v.get('file') == name and v.get('path') == name and v.get('sha256') == expected
                 and v.get('releaseStageId') == material['stageId']]
        need(len(links) == 1, '图像没有绑定到正确材料、阶段及字节：' + name)
        ref = links[0]['sourceRef']
        need(ref['file'] == DISPLAY_CATALOG and ref['sha256'] == digest(catalog_raw),
             '图像目录引用的来源或版本不符：' + name)
        ids = re.fullmatch(r'/items/(0|[1-9][0-9]*)/displayFiles/(0|[1-9][0-9]*)',ref['jsonPointer'])
        need(ids, '图像目录引用不是现行显示条目：' + name)
        entry = catalog['items'][int(ids[1])]['displayFiles'][int(ids[2])]
        actual_ref = digest(json.dumps(entry, ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
        need(entry['path'] == name and entry['sha256'] == expected and actual_ref == ref['valueSHA256'],
             '图像显示目录中的目标、指纹或条目摘要失配：' + name)
        field_file, field_path = (
            ('资料/教学备课/R12学生显示/第一周其余原问核后完整框架.json', ('items', 1, 'dayOneAfterAnswerExample'))
            if material['contentType'] == 'answer' else
            ('资料/教学备课/R5完整复验/既有主课与补桥逐段投影.json', ('goals', 4, 'teacherText')))
        field = json.loads(source(stage, field_file).read_bytes())
        for key in field_path:
            field = field[key]
        need(isinstance(field, str) and '](' + name + ')' in field, '题源正文未引用经审显示图：' + name)
        validated.append((target, raw))
    for path, raw in validated:
        with path.open('xb') as output:
            output.write(raw)
    readback = {name: digest(source(stage, name).read_bytes()) for name in DISPLAY_TARGETS}
    need(all(readback[name] == data[1] for name, data in DISPLAY_TARGETS.items()), 'PNG装后字节读回不一致')
    return readback


def read_bundle(root, bundle_rel, review_rel):
    bundle_raw = source(root, bundle_rel).read_bytes()
    bundle = json.loads(bundle_raw)
    review = json.loads(source(root, review_rel).read_bytes())
    need(bundle.get('schema') == SCHEMA, 'bundle schema不符')
    need(review.get('passed') is True and review.get('nonAuthor') is True and review.get('errors') == []
         and review.get('bundleSHA256') == digest(bundle_raw)
         and review.get('runnerSHA256') == digest(Path(__file__).read_bytes()), '缺精确bundle/入口代码非作者实审')
    need(bundle.get('actor') == 'GPT', '本轮维护只授权GPT；Claude持权时停止，不接管')
    need(git(root, 'rev-parse', 'HEAD').decode().strip() == bundle['baseCommit'], 'HEAD与已审基准不符')
    tools = bundle['tools']
    need(set(tools) == set(FIXED_TOOLS) | {'acceptance'}, 'tools需列原工具及acceptance的精确引用')
    for key, path in FIXED_TOOLS.items():
        need(tools[key]['file'] == path, '不允许替换为历史安装器：' + key)
    refs = list(tools.values()) + bundle['patches'] + bundle.get('propagate', []) + [bundle[k] for k in ('admitSpec', 'baseline', 'numericReview', 'slashReview')]
    if bundle.get('originalTermReview'):
        refs.append(bundle['originalTermReview'])
    refs.append(bundle['studentDisplayPNGs'])
    require_installed_display_runner(root, bundle)
    for ref in refs:
        check_ref(root, ref)
    publish = [relative(f) for f in bundle['publishPaths']]
    need(len(set(publish)) == len(publish) and set(bundle['preconditions']) == set(publish), 'publishPaths及preconditions须逐文件完整对应')
    for f, expected in bundle['preconditions'].items():
        observed = file_state(root, f)
        need((observed['sha256'] if observed else None) == expected, '写入前置SHA不符：' + f)
    immutable = {bundle_rel: digest(bundle_raw), review_rel: digest(source(root, review_rel).read_bytes())}
    immutable.update({ref['file']: ref['sha256'] for ref in refs})
    return bundle, immutable


def auth_and_sentinels(root, bundle):
    sync = load_module(root, bundle['tools']['sync']['file'], 'r13_original_collaboration')
    head = git(root, 'rev-parse', 'HEAD').decode().strip()
    lock = sync.lock_at(head)
    need(sync.mine(lock, bundle['actor']), '授课权不在本检出；先按原流程start，不接管')
    gitdir = Path(git(root, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    token = sync.SESSION_FILE.resolve()
    need(token.is_relative_to(gitdir), '授课权凭据不在本检出Git目录')
    watch = {'index': gitdir / 'index', 'session': token}
    values = {name: digest(p.read_bytes()) if p.is_file() else None for name, p in watch.items()}
    return gitdir, watch, values


def sentinel_values(paths):
    return {name: digest(p.read_bytes()) if p.is_file() else None for name, p in paths.items()}


def guard_immutable(root, immutable):
    for f, expected in immutable.items():
        need(file_state(root, f) is not None and digest(source(root, f).read_bytes()) == expected, '流水线修改了已审输入/工具：' + f)


def protected_check(stage, before, frozen, acceptance, old_protected, allowed):
    current = snapshot(stage, before)
    delta = changed(before, current)
    need(set(delta) <= set(allowed), '原工具产出了未批准路径：' + ', '.join(sorted(set(delta) - set(allowed))))
    for f in delta:
        need(not forbidden(f, frozen), '流水线触碰禁止文件：' + f)
        if f in old_protected:
            new = acceptance.protected_spans(source(stage, f).read_bytes()) if current.get(f) else {}
            need(all(path in new and new[path] == value for path, value in old_protected[f].items()),
                 '旧历史/退役/签字值或原片段字节变化：' + f)
    return current


def preserve_admit_history(stage, r12_rel, before_raw):
    # 沿已审B1封装，仅恢复命令前原史；新baseId仍取原admit结果，过渡另存新回执。
    helper = load_module(stage, r12_rel, 'r13_history_preserving_admit')
    old = json.loads(before_raw.decode('utf-8-sig'))
    with contextlib.chdir(stage):
        new, fmt = helper.load_json(REMOVALS)
        new_base = new['baseId']
        if 'baseIdHistory' in old:
            new['baseIdHistory'] = old['baseIdHistory']
        else:
            new.pop('baseIdHistory', None)
        helper.save_json(REMOVALS, new, fmt)
    need({k: v for k, v in old.items() if k != 'baseId'} == {k: v for k, v in new.items() if k != 'baseId'}, 'admit除baseId外修改了手机删除记录')
    return {'previousBaseId': old['baseId'], 'newBaseId': new_base, 'oldHistoryValueRestored': True,
            'meaning': '现有历史保持命令前值；本次真实新基线过渡仅在这个新回执记载。'}


def atomic_write(root, rel, data, mode, created=None):
    p = source(root, rel)
    missing = []
    parent = p.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for directory in reversed(missing):
        directory.mkdir()
        if created is not None:
            created.append(directory)
    need(p.parent.resolve().is_relative_to(root) and not p.is_symlink(), '回写路径发生变化：' + rel)
    temp = p.with_name('.' + p.name + '.r13-' + uuid.uuid4().hex)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, mode)
        os.replace(temp, p)
    finally:
        temp.unlink(missing_ok=True)
    return missing


def publish(root, stage, before, after, allowed, products, finish=None):
    delta = changed(before, after)
    need(set(delta) <= set(allowed), '原工具产出了未批准路径：' + ', '.join(sorted(set(delta) - set(allowed))))
    journal, directories = [], []
    try:
        for f in delta:
            need(file_state(root, f) == before.get(f), '回写前发现未知并发变化：' + f)
            p = source(root, f)
            old = p.read_bytes() if before.get(f) else None
            if p.exists():
                need(p.stat().st_nlink == 1, '拒绝回写硬链接：' + f)
            new = source(stage, f).read_bytes() if after.get(f) else None
            need(new is None or digest(new) == after[f]['sha256'], '隔离产物在验证后发生变化：' + f)
            record = {'file': f, 'before': before.get(f), 'after': after.get(f), 'old': old}
            journal.append(record)
            if old is not None:
                products.write('preimages/' + f, old)
            if new is None:
                p.unlink()
            else:
                atomic_write(root, f, new, after[f]['mode'], directories)
            need(file_state(root, f) == after.get(f), '回写读回发现并发变化：' + f)
        completed = finish(delta) if finish else delta
    except BaseException as error:
        try:
            products.withdraw_success()
        except OSError:
            pass
        conflicts = []
        for item in reversed(journal):
            f = item['file']
            try:
                observed = file_state(root, f)
                if observed != item['after']:
                    # 未知内容不覆盖；旧字节保在外置preimages，其他本命令产物仍继续回滚。
                    if observed != item['before']:
                        conflicts.append(f)
                    continue
                if item['old'] is None:
                    source(root, f).unlink(missing_ok=True)
                else:
                    atomic_write(root, f, item['old'], item['before']['mode'])
            except (OSError, ValueError):
                conflicts.append(f)
        for p in directories:
            try:
                p.rmdir()
            except OSError:
                pass
        try:
            products.write('rollback.json', {'passed': not conflicts, 'conflictsPreserved': conflicts,
                                             'error': type(error).__name__ + ': ' + str(error), 'preimagesRetained': True})
        except OSError:
            pass
        raise
    return completed


def tighten_templates(acceptance):
    # 新runner按用户点名语干检查，不让分号或无句号躲过旧B1整句模式；不改原helper文件。
    acceptance.TEMPLATES = tuple(dict.fromkeys(t.rstrip('。；;') for t in acceptance.TEMPLATES))


def run_chain(stage, bundle, immutable, before, products):
    tools = bundle['tools']
    frozen = {u['sourceRef']['file'] for u in json.loads(source(stage, CONFIG).read_bytes())['R5NecessaryUnits']}
    acceptance = load_module(stage, tools['acceptance']['file'], 'r13_reviewed_acceptance')
    old_protected = {f: acceptance.protected_spans(source(stage, f).read_bytes())
                     for f in bundle['publishPaths'] if before.get(f) and f.endswith('.json')}
    initial_ignored = ignored_names(stage)
    def checkpoint():
        unapproved_ignored = ignored_names(stage) - initial_ignored - set(bundle['publishPaths'])
        need(not unapproved_ignored, '隔离工具新增未批准ignored产物：' + ', '.join(sorted(unapproved_ignored)))
        guard_immutable(stage, immutable)
        return protected_check(stage, before, frozen, acceptance, old_protected, bundle['publishPaths'])
    for i, ref in enumerate(bundle['patches'], 1):
        products.run(stage, '01-apply-' + str(i), [tools['r12']['file'], 'apply', ref['file']])
        checkpoint()
    for i, ref in enumerate(bundle.get('propagate', []), 1):
        products.run(stage, '02-propagate-' + str(i), [tools['r12']['file'], 'propagate', ref['file']])
        checkpoint()
    products.run(stage, '03-rebind', [tools['r12']['file'], 'rebind'])
    checkpoint()
    installed = stage_display_images(stage, bundle)
    products.write('03-png-readback.json', installed)
    checkpoint()
    removal_before = source(stage, REMOVALS).read_bytes()
    products.run(stage, '04-admit', [tools['r12']['file'], 'admit', bundle['admitSpec']['file']])
    transition = preserve_admit_history(stage, tools['r12']['file'], removal_before)
    products.write('04-base-transition.json', transition)
    checkpoint()
    readback = products.root / '05-real-readback.json'
    products.run(stage, '05-verify', [tools['r12']['file'], 'verify', str(readback), bundle['baseline']['file']])
    rb = json.loads(readback.read_bytes())
    baseline = json.loads(source(stage, bundle['baseline']['file']).read_bytes())['results']
    reg = json.loads(source(stage, REGISTRY).read_bytes())
    schema = acceptance.compare_results(baseline, baseline, [m['materialId'] for m in reg['materials']])
    replay = rb['checks']['全部材料准入回放']
    need(schema['passed'] and replay.get('requests') == 3546 and replay.get('differences') == {}
         and all(v.get('passed') is True for v in rb['checks'].values()), '3546逐key/errors严格零差分或原verify检查失败')
    products.write('05-strict-replay.json', {'passed': True, 'baselineSchema': schema,
                   'actualRequests': replay['requests'], 'differences': replay['differences'],
                   'proof': '强基线schema加已审原verify对union键集逐list零差分；只运行一次verify，不声称保存raw after。'})
    extract = products.root / 'students'
    products.run(stage, '06-extract', [tools['extractor']['file'], '--root', '.', '--out', str(extract), '--days', '1:30'])
    need(not json.loads((extract / 'unknown-containers.json').read_bytes())
         and not json.loads((extract / 'extraction-errors.json').read_bytes()), '实际发送提取有未知容器或错误')
    rows = json.loads((extract / 'published-fields.json').read_bytes())
    need(isinstance(rows, list) and bool(rows), '未取得实际发布字段，不能以空扫描冒验收通过')
    reader = acceptance.Reader(stage)
    tighten_templates(acceptance)
    scan = acceptance.scan_publication(reader, rows, bundle['slashReview']['file'],
                                      bundle.get('originalTermReview', {}).get('file'))
    products.write('06-display.json', scan)
    need(scan['passed'], '学生可见扫描未清零')
    numeric = acceptance.numeric_review(reader, rows, bundle['numericReview']['file'])
    products.write('06-numerics.json', numeric)
    need(numeric['passed'], '逐字段数值非作者审查覆盖/绑定失败')
    a = json.loads(products.run(stage, '07-reference-current', [tools['reference']['file']]))
    b = json.loads(products.run(stage, '07-reference-head', [tools['reference']['file'], '--head']))
    actual, old = acceptance.reference_positions(reader, False), acceptance.reference_positions(reader, True)
    key = lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True)
    old_keys = {key(r) for r in old}
    added = [r for r in actual if key(r) not in old_keys]
    refs = {'passed': a['mismatchedRefs'] == len(actual) <= len(old) == b['mismatchedRefs'] and not added,
            'current': actual, 'head': old, 'newPositions': added}
    products.write('07-references.json', refs)
    need(refs['passed'], '引用有新增失配位置或数量增加')
    preserved = acceptance.preservation(reader)
    products.write('08-preservation.json', preserved)
    need(preserved['passed'] and not reader.changed(), '最终保真或只读输入稳定性失败')
    continuity = json.loads(products.run(stage, '08-continuity', [tools['continuity']['file']]))
    need(continuity.get('passed') is True, '当前接续核验失败')
    after = checkpoint()
    need(not reader.changed(), '最终只读核验观察到的源发生变化')
    return after


def worker_preflight(stage, bundle_rel, review_rel, requested_out, fd):
    # 全部能力/路径校验先于Products创建，错误worker调用不能先在真实根mkdir。
    need(stat.S_ISFIFO(os.fstat(fd).st_mode), 'worker必须由父入口的一次性管道启动')
    with os.fdopen(fd, 'rb') as stream:
        packet = stream.read(65537)
    need(len(packet) <= 65536, 'worker管道上下文过大')
    cap = json.loads(packet)
    need(cap.get('schema') == '831-r13-isolated-worker-v1' and cap['parentPID'] == os.getppid(), 'worker父进程上下文无效')
    st = stage.stat()
    need(cap['stageIdentity'] == [st.st_dev, st.st_ino], 'worker不是父入口建立的独立检出')
    origin_path = Path(cap['originPath']).resolve()
    need(origin_path.is_dir(), 'worker来源根不存在')
    origin_st = origin_path.stat()
    need(cap['originIdentity'] == [origin_st.st_dev, origin_st.st_ino], 'worker来源根身份不符')
    need(stage == Path(cap['stagePath']).resolve() and stage != origin_path, 'worker根路径不符')
    need(not stage.parent.is_relative_to(origin_path) and not origin_path.is_relative_to(stage.parent), '隔离运行目录不能位于真实根内或包含真实根')
    need(Path(requested_out).absolute().resolve() == stage.parent / 'worker-logs', 'worker只能写本次隔离运行的worker-logs')
    context_path = Path(cap['contextFile']).absolute()
    need(context_path == stage.parent / 'worker-context.json' and not context_path.is_symlink(), 'worker上下文不在本次运行目录')
    origin = Path(git(stage, 'remote', 'get-url', 'origin').decode().strip()).resolve()
    need(origin == origin_path, 'worker不是指定来源的新clone')
    gitdir = Path(git(stage, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    need(gitdir.is_relative_to(stage) and not os.path.lexists(gitdir / '831-teaching-session'), 'worker不能携带真实授课凭据')
    context_raw = context_path.read_bytes()
    need(digest(context_raw) == cap['contextSHA256'], 'worker上下文字节失配')
    context = json.loads(context_raw)
    bundle, immutable = read_bundle(stage, bundle_rel, review_rel)
    runner_rel = Path(__file__).resolve().relative_to(stage).as_posix()
    immutable[runner_rel] = digest(Path(__file__).read_bytes())
    need(cap['runnerSHA256'] == immutable[runner_rel] and cap['bundleSHA256'] == digest(source(stage, bundle_rel).read_bytes()), 'worker代码/bundle绑定失配')
    before = context['before']
    need(not changed(before, snapshot(stage, before)), 'worker初始树不等于命令前工作树')
    return cap, bundle, immutable, before


def worker_execute(stage, validated, products):
    # 只执行隔离工具链；没有真实根发布函数或授课权写入调用。
    cap, bundle, immutable, before = validated
    after = run_chain(stage, bundle, immutable, before, products)
    return {'passed': True, 'isolatedWorker': True, 'contextSHA256': cap['contextSHA256'],
            'runnerSHA256': cap['runnerSHA256'], 'bundleSHA256': cap['bundleSHA256'],
            'credentialCopied': False, 'formalRootPublished': False, 'after': after}


def execute(root, bundle_rel, review_rel, products):
    bundle, immutable = read_bundle(root, bundle_rel, review_rel)
    runner = Path(__file__).resolve()
    need(runner.is_relative_to(root), '主入口必须先作为仓库相对文件装入，不能从外部脚本冒运行')
    runner_rel = runner.relative_to(root).as_posix()
    immutable[runner_rel] = digest(runner.read_bytes())
    gitdir, sentinels, sentinel_before = auth_and_sentinels(root, bundle)
    lock_fd = os.open(gitdir / 'r13-oneclick.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        lock_stat = os.fstat(lock_fd)
        need(stat.S_ISREG(lock_stat.st_mode) and lock_stat.st_nlink == 1, '本地互斥锁不能是链接或其他文件类型')
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        extra = set(immutable) | set(bundle['publishPaths'])
        before = snapshot(root, extra)
        frozen = {u['sourceRef']['file'] for u in json.loads(source(root, CONFIG).read_bytes())['R5NecessaryUnits']}
        need(not any(forbidden(f, frozen) for f in bundle['publishPaths']), 'publishPaths含禁止文件')
        stage = products.root / 'checkout'
        p = subprocess.run(['git', '--no-optional-locks', 'clone', '--quiet', '--no-hardlinks', '--no-checkout', '--', str(root), str(stage)], capture_output=True)
        products.write('clone.stderr.txt', p.stderr)
        need(p.returncode == 0, '内部独立检出创建失败')
        git(stage, 'checkout', '--quiet', '--detach', bundle['baseCommit'])
        for f, initial in before.items():
            original, dest = source(root, f), source(stage, f)
            if initial is None:
                dest.unlink(missing_ok=True)
            elif file_state(stage, f) is None or digest(dest.read_bytes()) != initial['sha256']:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(original, dest)
            else:
                os.chmod(dest, initial['mode'])
        need(not changed(before, snapshot(stage, extra)), '复制期间工作树变化或检出未精确接续')
        context_file = products.write('worker-context.json', {'before': before})
        st = stage.stat()
        origin_st = root.stat()
        cap = {'schema': '831-r13-isolated-worker-v1', 'parentPID': os.getpid(),
               'originPath': str(root), 'originIdentity': [origin_st.st_dev, origin_st.st_ino],
               'stagePath': str(stage), 'stageIdentity': [st.st_dev, st.st_ino],
               'contextFile': str(context_file), 'contextSHA256': digest(context_file.read_bytes()),
               'runnerSHA256': immutable[runner_rel], 'bundleSHA256': digest(source(root, bundle_rel).read_bytes())}
        read_fd, write_fd = os.pipe()
        child = None
        try:
            argv = [sys.executable, '-I', '-B', runner_rel, '--bundle', bundle_rel, '--review', review_rel,
                    '--out', str(products.root / 'worker-logs'), '--worker-fd', str(read_fd)]
            child = subprocess.Popen(argv, cwd=stage, stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(read_fd,))
            os.close(read_fd)
            read_fd = None
            with os.fdopen(write_fd, 'wb') as pipe:
                write_fd = None
                pipe.write(json.dumps(cap, ensure_ascii=False).encode('utf-8'))
            stdout, stderr = child.communicate()
        finally:
            if read_fd is not None:
                os.close(read_fd)
            if write_fd is not None:
                os.close(write_fd)
        products.write('worker.stdout.txt', stdout)
        products.write('worker.stderr.txt', stderr)
        products.events.append({'step': 'isolated-worker', 'relativeEntry': runner_rel, 'returncode': child.returncode})
        need(child.returncode == 0, '隔离worker失败；见worker-logs及原始日志，真实根未回写')
        worker = json.loads(stdout)
        need(worker.get('passed') is True and worker.get('isolatedWorker') is True
             and worker.get('contextSHA256') == cap['contextSHA256']
             and worker.get('runnerSHA256') == cap['runnerSHA256']
             and worker.get('bundleSHA256') == cap['bundleSHA256'], 'worker回执绑定失配')
        after = worker['after']
        need(not changed(after, snapshot(stage, set(before) | set(after))), '隔离产物在验收后变化')
        need(not changed(before, snapshot(root, extra)), '真实工作树出现未知并发变化，未回写')
        need(git(root, 'rev-parse', 'HEAD').decode().strip() == bundle['baseCommit']
             and sentinel_values(sentinels) == sentinel_before, 'HEAD/索引/授课凭据变化，未回写')
        auth_and_sentinels(root, bundle)
        def finalize(delta):
            need(not changed(after, snapshot(root, set(before) | set(after))), '发布后发现未知并发变化')
            need(git(root, 'rev-parse', 'HEAD').decode().strip() == bundle['baseCommit']
                 and sentinel_values(sentinels) == sentinel_before, '完成前HEAD/索引/授课凭据发生未知变化')
            report = {'passed': True, 'publishedFiles': delta, 'sourceCommit': bundle['baseCommit'],
                      'bundleSHA256': cap['bundleSHA256'], 'runnerSHA256': cap['runnerSHA256'],
                      'indexAndCredentialBytesUnchanged': True, 'formalFactsWritten': False,
                      'committed': False, 'pushed': False, 'sandboxChecksPassed': True,
                      'freshCheckoutRelativeEntryExecuted': runner_rel, 'workerCredentialCopied': False}
            products.write('transaction.json', report)
            return report
        return publish(root, stage, before, after, bundle['publishPaths'], products, finalize)
    finally:
        os.close(lock_fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True)
    parser.add_argument('--review', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--worker-fd', type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = Path.cwd().resolve()
    need((root / '协作入口.md').is_file(), '必须在仓库根目录运行')
    validated = None
    if args.worker_fd is not None:
        validated = worker_preflight(root, relative(args.bundle), relative(args.review), args.out, args.worker_fd)
    products = Products(args.out, root)
    try:
        if args.worker_fd is None:
            report = execute(root, relative(args.bundle), relative(args.review), products)
        else:
            report = worker_execute(root, validated, products)
            products.write('transaction.json', report)
    except (Exception, SystemExit) as exc:
        report = {'passed': False, 'failed': type(exc).__name__ + ': ' + str(exc),
                  'stepLog': products.events, 'committed': False, 'pushed': False,
                  'meaning': '检查外置日志/rollback.json；未覆盖未知并发内容，不把未通过结果当准入。'}
    if not report['passed']:
        try:
            report['oldSuccessDraftWithdrawn'] = products.withdraw_success()
            products.write('transaction.json', report)
        except (OSError, ValueError):
            # 外置日志本身不可写或被未知内容占用时仍打印失败，不伪称最终回执已落盘。
            report['failureReceiptWritten'] = False
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as error:
        print(json.dumps({'passed': False, 'failed': type(error).__name__ + ': ' + str(error)}, ensure_ascii=False))
        raise SystemExit(1)
