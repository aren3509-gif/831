"""831 手机包的接收、只读定位、进度导出和跨聊天读回。仅 Python 标准库。"""
import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
VERSION = '831-R11-20261110'
SYSTEM = '831-DIRECT-LEARNING'
BASE = '831-base-manifest.json'
PROGRESS = '831-progress-manifest.json'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
GATE = '方案/课堂执行/课堂准入核验R5.py'
INDEX = '方案/课堂执行/当前任务只读索引R6.py'
H = '方案/会话交接/20261110-模型切换规则补充/核验模型策略接续.py'
MOBILE = '手机课堂记录/'
LOCK = '.runtime-lock-v2'
EMPTY_REASON = '正式学习尚未开始；不自动建立日期和学习结果'
PARENT = '.831-last-checkpoint.json'
LIMIT = 768_000_000


def demand(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def name_ok(rel):
    parts = rel.split('/')
    device = re.compile(r'(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)')
    demand(len(rel) <= 1024 and all(p and p not in ('.', '..') and
           not p.endswith(('.', ' ')) and not device.match(p) and
           not any(c in p for c in '\\:<>|?*"') and all(ord(c) >= 32 for c in p)
           for p in parts), '不安全的相对路径：' + repr(rel))
    return PurePosixPath(rel)


def inside(root, rel):
    p = root
    for part in name_ok(rel).parts:
        p = p / part
        demand(not p.is_symlink(), f'拒绝符号链接：{rel}')
    demand(p.resolve().is_relative_to(root.resolve()), f'路径越根：{rel}')
    return p


def entries(z):
    items = {}
    folded = set()
    total = 0
    for i in z.infolist():
        rel = i.filename
        name_ok(rel)
        kind = stat.S_IFMT(i.external_attr >> 16)
        demand(not i.is_dir() and kind in (0, stat.S_IFREG) and not i.flag_bits & 1,
               f'拒绝目录、链接或加密成员：{rel}')
        demand(i.orig_filename == rel and rel.casefold() not in folded, f'重复或歧义文件：{rel}')
        folded.add(rel.casefold())
        items[rel] = i
        total += i.file_size
    demand(total <= LIMIT and len(items) <= 10000, '解包大小或文件数超过上限')
    return items


def member(z, i, f):
    demand(i.file_size == f['bytes'], f'文件长度不匹配：{i.filename}')
    raw = z.read(i)
    demand(digest(raw) == f['sha256'], f'文件摘要不匹配：{i.filename}')
    return raw


def file_meta(raw):
    return {'bytes': len(raw), 'sha256': digest(raw)}


def base_manifest(doc):
    demand(doc['format'] == '831-mobile-base-v1' and doc['systemId'] == SYSTEM
           and doc['executionVersion'] == VERSION, '归档并非本版831手机基线')
    demand(doc['baseId'] == digest(encoded(doc['files'])), '基线标识不符')
    return doc


def module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify_tree(root, mutable=False):
    m = base_manifest(load(inside(root, BASE)))
    for rel, info in m['files'].items():
        p = inside(root, rel)
        demand(p.is_file(), f'基线文件丢失：{rel}')
        if mutable and rel == RUNTIME:
            continue
        demand(p.stat().st_size == info['bytes'] and sha(p) == info['sha256'],
               f'基线文件已变：{rel}')
    return m


def index(root, activity, step):
    m = base_manifest(load(inside(root, BASE)))
    path = inside(root, INDEX)
    raw = path.read_bytes()
    demand(file_meta(raw) == m['files'][INDEX], '索引基线字节不符')
    src = raw.decode('utf-8-sig')
    old = 'SYSTEM_ROOT = Path("D:/ChatGPT/831手册/带学系统")'
    demand(src.count(old) == 1, '索引根适配与版本不符')
    scope = {'__file__': str(path), '__name__': 'mobile_teacher_index'}
    exec(compile(src.replace(old, 'SYSTEM_ROOT = Path(__file__).resolve().parents[2]'), str(path), 'exec'), scope)
    return scope['build'](activity, step, 'teacher')


def state_receipt(root, m):
    state = load(inside(root, RUNTIME))
    gate = module(inside(root, GATE), 'mobile_current_gate').inspect_current()
    formal = state.get('formalStarted') is True
    demand(state.get('formalStarted') in (True, False), '正式状态不明确')
    demand((formal and gate['allowed']) or
           (not formal and gate['reasons'] == [EMPTY_REASON] and
            sha(inside(root, RUNTIME)) == m['files'][RUNTIME]['sha256']),
           '运行状态或课堂门异常：' + '；'.join(gate['reasons']))
    if formal:
        auth = state.get('authorization', {})
        demand(auth.get('explicitFormalStart') is True and auth.get('grantedAfterUpgrade') is True
               and auth.get('sourceUserMessage') and type(state.get('day')) is int and 1 <= state['day'] <= 30
               and state.get('formalStartDate') and state.get('occupiedClock'),
               '已开课状态缺真实授权、日期、日号或原课堂时钟')
        mod = module(inside(root, GATE), 'mobile_runtime_validation')
        reg = load(inside(root, REGISTRY))
        errors = mod.recovery.check_runtime_schedule(reg, state) + mod.recovery.check_clock(state, allow_overrun=True)
        demand(not errors, '正式运行账校验失败：' + '；'.join(errors))
    for rel in state.get('trialHistoryRefs', []):
        demand(rel in m['files'] and inside(root, rel).is_file(), '试课历史来源不在基线')
    demand(state.get('trialHistoryRefs') == m['initialTrialHistoryRefs'], '既有试课引用不能改写或删减')
    return {'formalStarted': formal, 'formalStartDate': state.get('formalStartDate'),
            'formalEndDate': state.get('formalEndDate'), 'day': state.get('day'),
            'formalResultsCount': len(state.get('formalResults', [])),
            'trialHistoryRefs': state.get('trialHistoryRefs', []), 'gate': gate}


def verify_initial(root, m):
    p = module(inside(root, H), 'mobile_policy_verify')
    result = p.inspect()
    demand(result['passed'] and result['formalStarted'] is False,
           '原系统当前准入/模型/完整交接核验失败：' +
           ', '.join(i['name'] for i in result['checks'] if not i['passed']))
    registry = load(inside(root, REGISTRY))
    plan = load(inside(root, '方案/30天任务配置.json'))
    stages = sum(len(a['stages']) for a in registry['activities'])
    opening = sorted((a for a in registry['activities'] if a['day'] == 1), key=lambda a: a.get('order', 0))[0]
    loc = index(root, opening['activityId'], 1)
    demand(loc['formalStarted'] is False and loc['plannedDay'] == 1, '只读开场定位失败')
    return {'sourcePolicyVerified': True, 'approvedSources': len(load(root / '方案/课堂执行/R5当前升级准入.json')['approvedSourceHashes']),
            'planDays': len(plan['days']), 'plannedOccupiedMinutes': sum(d['capacityMinutes'] for d in plan['days']),
            'activities': len(registry['activities']), 'stages': stages, 'materials': len(registry['materials']),
            'firstDayLocator': {'activityId': opening['activityId'], 'stageId': loc['stage']['stageId'],
                                'materialsReleased': False}, **state_receipt(root, m)}


def load_progress(path, m):
    with zipfile.ZipFile(path) as z:
        items = entries(z)
        demand(PROGRESS in items and items[PROGRESS].file_size <= 2_000_000, '缺进度清单或清单过大')
        doc = json.loads(z.read(PROGRESS))
        demand(doc['format'] == '831-mobile-progress-v1' and doc['systemId'] == SYSTEM and
               doc['executionVersion'] == VERSION and doc['baseId'] == m['baseId'], '进度包不是同一831基线')
        check = {k: v for k, v in doc.items() if k != 'checkpointId'}
        demand(doc['checkpointId'] == digest(encoded(check)), '进度清单标识不符')
        files = doc['files']
        demand(set(items) == {PROGRESS, *files} and RUNTIME in files, '进度包实际成员与清单不符')
        for rel in files:
            demand(rel == RUNTIME or (rel.startswith(MOBILE) and rel not in m['files']), f'进度包试图覆盖冻结文件：{rel}')
        return doc, {rel: member(z, items[rel], f) for rel, f in files.items()}


def receive(archive, want_sha, root, progress=None):
    demand(re.fullmatch(r'[0-9a-f]{64}', want_sha) is not None and sha(archive) == want_sha, '基础ZIP摘要不符')
    demand(not root.exists() and not root.is_symlink(), '接收或恢复必须使用全新的空目标路径')
    demand(root.parent.is_dir(), '目标的父目录不存在')
    with tempfile.TemporaryDirectory(prefix='.831-receive-', dir=root.parent) as d:
        staging = Path(d)
        with zipfile.ZipFile(archive) as z:
            items = entries(z)
            demand(BASE in items and items[BASE].file_size <= 2_000_000, '缺基线清单或清单过大')
            manifest_bytes = z.read(BASE)
            m = base_manifest(json.loads(manifest_bytes))
            demand(set(items) == {BASE, *m['files']}, '基础包实际成员与清单不符')
            for rel, info in m['files'].items():
                dst = inside(staging, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(member(z, items[rel], info))
            (staging / BASE).write_bytes(manifest_bytes)
        verify_tree(staging)
        # 初次接收只接受未开课基包；跨聊天的已开课记录随独立进度包恢复。
        initial_state = load(inside(staging, RUNTIME))
        demand(initial_state.get('formalStarted') is not True,
               '基础包运行账已开课，禁止用初次接收重开课程。')
        initial = verify_initial(staging, m)
        restored = None
        if progress:
            restored, records = load_progress(progress, m)
            for rel, raw in records.items():
                dst = inside(staging, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)
                demand(sha(dst) == restored['files'][rel]['sha256'], f'进度读回失败：{rel}')
            (staging / PARENT).write_bytes(encoded({'checkpointId': restored['checkpointId']}))
        current = state_receipt(staging, m)
        os.replace(staging, root)
    return {'passed': True, 'action': 'restore' if progress else 'receive', 'systemId': SYSTEM,
            'executionVersion': VERSION, 'platform': platform.platform(), 'python': platform.python_version(),
            'baseZipSHA256': want_sha, 'baseId': m['baseId'], 'verifiedBaseFiles': len(m['files']),
            'checkpointId': restored['checkpointId'] if restored else None,
            'restoredProgressFiles': len(restored['files']) if restored else 0,
            'initial': initial, 'current': current, 'studentFactsCreatedByTransfer': False}


def checkpoint(root, output):
    demand(not output.exists() and not output.resolve().is_relative_to(root), '进度ZIP应使用工作目录外的新文件名')
    m = verify_tree(root, mutable=True)
    recovery = module(inside(root, GATE), 'mobile_checkpoint_gate').recovery
    lock = recovery.acquire_process_runtime_lock(inside(root, RUNTIME))
    try:
        current = state_receipt(root, m)
        paths = [RUNTIME]
        record_dir = inside(root, MOBILE[:-1])
        for p in record_dir.rglob('*'):
            demand(not p.is_symlink(), '不允许导出链接记录')
            if p.is_file():
                paths.append(p.relative_to(root).as_posix())
        raw = {rel: inside(root, rel).read_bytes() for rel in sorted(paths)}
        parent = inside(root, PARENT)
        previous = load(parent)['checkpointId'] if parent.exists() else None
        doc = {'format': '831-mobile-progress-v1', 'systemId': SYSTEM, 'executionVersion': VERSION,
               'baseId': m['baseId'], 'parentCheckpointId': previous,
               'files': {rel: file_meta(b) for rel, b in raw.items()}}
        doc['checkpointId'] = digest(encoded(doc))
        with tempfile.TemporaryDirectory(prefix='.831-export-', dir=output.parent) as d:
            candidate = Path(d) / 'progress.zip'
            with zipfile.ZipFile(candidate, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                z.writestr(PROGRESS, encoded(doc))
                for rel, b in raw.items():
                    z.writestr(rel, b)
            demand(candidate.stat().st_size < 28_000_000, '进度包超过单附件保守上限；先保留全部原记录，不能丢附件')
            readback, _ = load_progress(candidate, m)
            demand(readback == doc, '导出ZIP读回不一致')
            os.replace(candidate, output)
        parent.write_bytes(encoded({'checkpointId': doc['checkpointId']}))
        return {'passed': True, 'action': 'checkpoint', 'baseId': m['baseId'],
                'checkpointId': doc['checkpointId'], 'parentCheckpointId': previous,
                'progressSHA256': sha(output), 'savedFiles': len(raw), 'current': current}
    finally:
        recovery.release_process_runtime_lock(lock)


def start_formal_from_live_user(root, *, user_message, live_message_ref, opening_evidence, expected_runtime_sha):
    """教师私用。先人工确认新消息是当前真实授权；接收、续接与导出永不调用。"""
    demand(user_message.strip().strip('。！!') == '正式开课' and
           isinstance(live_message_ref, str) and live_message_ref.strip() and
           isinstance(opening_evidence, str) and opening_evidence.strip(),
           '仅接受当前聊天新收到的明确正式开课口令、消息出处和真实第1日开场依据')
    root = Path(root).resolve()
    manifest = verify_tree(root, mutable=True)
    gate = module(inside(root, GATE), 'mobile_formal_start')
    recovery = gate.recovery
    rt = inside(root, RUNTIME)
    first_source = '资料/教学备课/首段/首课教师执行稿-R5.md'
    demand(first_source in manifest['files'], '首课教师稿缺失')
    handle = recovery.acquire_process_runtime_lock(rt)
    try:
        prior = sha(rt)
        demand(prior == expected_runtime_sha == manifest['files'][RUNTIME]['sha256'],
               '运行账已变化或已有正式状态，不能重开第1天')
        demand(state_receipt(root, manifest)['formalStarted'] is False, '已开课，不得重开')
        old = load(rt)
        now = datetime.now(timezone.utc)
        current_date = now.astimezone(timezone(timedelta(hours=8))).date().isoformat()
        proposed = dict(old, formalStarted=True, day=1, formalStartDate=current_date,
                        authorization={'explicitFormalStart': True, 'grantedAfterUpgrade': True,
                                       'sourceUserMessage': user_message, 'liveMessageRef': live_message_ref})
        registry = load(inside(root, REGISTRY))
        proposed = recovery.start_occupied_day(registry, proposed, now.isoformat(), opening_evidence)
        errors = recovery.check_runtime_schedule(registry, proposed) + recovery.check_clock(proposed)
        demand(not errors, '第1日原运行账校验失败：' + '；'.join(errors))
        with tempfile.TemporaryDirectory(prefix='.831-open-', dir=rt.parent) as td:
            new = Path(td) / 'next.json'
            with new.open('xb') as f:
                f.write(encoded(proposed))
                f.flush()
                os.fsync(f.fileno())
            demand(sha(rt) == prior, '运行账变化，须重新核验')
            os.replace(new, rt)
        return {'beforeSHA256': prior, 'afterSHA256': sha(rt), 'current': state_receipt(root, manifest)}
    finally:
        recovery.release_process_runtime_lock(handle)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='command', required=True)
    for action in ('receive', 'restore'):
        a = sub.add_parser(action)
        a.add_argument('zip', type=Path)
        a.add_argument('sha256')
        a.add_argument('root', type=Path)
        if action == 'restore':
            a.add_argument('progress', type=Path)
        a.add_argument('--receipt', type=Path, required=True)
    a = sub.add_parser('checkpoint')
    a.add_argument('root', type=Path)
    a.add_argument('output', type=Path)
    a.add_argument('--receipt', type=Path)
    a = sub.add_parser('locate')
    a.add_argument('root', type=Path)
    a.add_argument('activity')
    a.add_argument('step', type=int)
    args = p.parse_args()
    if args.command in ('receive', 'restore'):
        demand(not args.receipt.exists() and not args.receipt.resolve().is_relative_to(args.root.resolve()),
               '回执须使用工作目录外的新文件名')
        result = receive(args.zip.resolve(), args.sha256, args.root.resolve(), getattr(args, 'progress', None))
    elif args.command == 'checkpoint':
        result = checkpoint(args.root.resolve(), args.output.resolve())
    else:
        result = index(args.root.resolve(), args.activity, args.step)
    out = encoded(result)
    if getattr(args, 'receipt', None):
        with args.receipt.open('xb') as f:
            f.write(out)
    sys.stdout.buffer.write(out)


if __name__ == '__main__':
    main()
