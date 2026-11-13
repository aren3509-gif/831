"""第12轮方法主干维护的装入工具（仅标准库）。

用法（在仓库根目录）：
  python3 -I -B 方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py apply 补丁.json
  python3 -I -B .../R12装入.py rebind            # 以 git HEAD 为改前基准，按哈希连锁重绑当前文件
  python3 -I -B .../R12装入.py fixrt 证据.json    # 运行账配置绑定修复（只改一个字段）
  python3 -I -B .../R12装入.py admit 说明.json    # 准入清单与手机基线清单整体重绑
  python3 -I -B .../R12装入.py verify 输出.json [改前回放.json]

原则：只改“当前绑定”文件；方案/系统维护、方案/会话交接、学习记录、手机课堂记录 下的历史证据不改；
JSON 内路径含 histor 的字段视为历史，不改其中的哈希；运行账除 sourceConfigSHA256 外逐字节不动。
"""
import hashlib
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path.cwd().resolve()
BASE = '831-base-manifest.json'
GATE_FILE = '方案/课堂执行/R5当前升级准入.json'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
CONFIG = '方案/30天任务配置.json'
REMOVALS = '手机删除记录.json'
HISTORY_PREFIXES = ('方案/系统维护/', '方案/会话交接/', '学习记录/', '手机课堂记录/')
SPECIAL = {BASE, GATE_FILE, RUNTIME, REMOVALS, CONFIG}
HEX = re.compile(r'^[0-9a-f]{64}$')
BJ = timezone(timedelta(hours=8))


def demand(ok, msg):
    if not ok:
        raise SystemExit('停止：' + msg)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha(rel):
    return sha_bytes((ROOT / rel).read_bytes())


def value_hash(v):
    if isinstance(v, str):
        return sha_bytes(v.encode('utf-8'))
    return sha_bytes(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8'))


VARIANTS = [dict(ensure_ascii=False, indent=2), dict(ensure_ascii=False, indent=2, sort_keys=True),
            dict(ensure_ascii=False, indent=1), dict(ensure_ascii=False), dict(ensure_ascii=False, separators=(',', ':')),
            dict(indent=2), dict(ensure_ascii=False, indent=4)]


def fmt_of(raw):
    bom = raw.startswith(b'\xef\xbb\xbf')
    txt = raw.decode('utf-8-sig')
    obj = json.loads(txt)
    for kw in VARIANTS:
        s = json.dumps(obj, **kw)
        for tail in ('\n', ''):
            for newline in ('\n', '\r\n'):
                if (s + tail).replace('\n', newline) == txt:
                    return obj, (kw, tail, bom, newline)
    raise SystemExit('无法确定原序列化格式，拒绝改写以免整文件重排')


def dump(obj, fmt):
    kw, tail, bom, newline = fmt
    b = (json.dumps(obj, **kw) + tail).replace('\n', newline).encode('utf-8')
    return (b'\xef\xbb\xbf' + b) if bom else b


def load_json(rel):
    raw = (ROOT / rel).read_bytes()
    return fmt_of(raw)


def save_json(rel, obj, fmt):
    (ROOT / rel).write_bytes(dump(obj, fmt))


def unesc(p):
    return p.replace('~1', '/').replace('~0', '~')


def walk_pointer(obj, pointer):
    if pointer in ('', '/'):
        return obj
    cur = obj
    for part in pointer.lstrip('/').split('/'):
        part = unesc(part)
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def set_pointer(obj, pointer, value, create=True):
    parts = [unesc(p) for p in pointer.lstrip('/').split('/')]
    cur = obj
    for part in parts[:-1]:
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        if last == '-':
            cur.append(value)
        else:
            cur[int(last)] = value
    else:
        demand(create or last in cur, f'目标字段不存在：{pointer}')
        cur[last] = value


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, check=True).stdout


def head_bytes(rel):
    p = subprocess.run(['git', 'show', 'HEAD:' + rel], cwd=ROOT, capture_output=True)
    return p.stdout if p.returncode == 0 else None


def changed_vs_head():
    out = git('status', '--porcelain', '-z', '--untracked-files=all').decode('utf-8').split('\0')
    rels = set()
    for item in out:
        if len(item) > 3:
            rels.add(item[3:])
    return rels


def frozen_source_refs():
    """课表定稿时的53单元构造来源；当前课堂来源另由活动登记封签。"""
    try:
        cfg = json.loads((ROOT / CONFIG).read_text(encoding='utf-8-sig'))
        units = cfg['R5NecessaryUnits']
        demand(isinstance(units, list) and bool(units), '冻结课表缺必要单元构造来源')
        refs = []
        for unit in units:
            ref = unit['sourceRef']
            demand(isinstance(ref, dict) and isinstance(ref.get('file'), str)
                   and isinstance(ref.get('jsonPointer'), str)
                   and isinstance(ref.get('sha256'), str) and HEX.fullmatch(ref['sha256'])
                   and isinstance(ref.get('valueSHA256'), str) and HEX.fullmatch(ref['valueSHA256']),
                   '冻结构造来源结构/指纹异常')
            physical = (ROOT / ref['file']).resolve()
            demand(physical.is_relative_to(ROOT) and ref['file'].endswith('.json'), '冻结构造来源越界或非JSON')
            refs.append(ref)
        return refs
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit('停止：无法读取冻结构造来源：' + str(exc))


def frozen_source_files():
    return {r['file'] for r in frozen_source_refs()}


def demand_frozen_config():
    original = head_bytes(CONFIG)
    demand(original is not None and (ROOT / CONFIG).read_bytes() == original,
           "R12内容维护不得改变冻结课表；当前发布来源看活动登记，排程变更须另走审查")
    cache = {}
    refs = frozen_source_refs()
    for ref in refs:
        rel = ref['file']
        try:
            if rel not in cache:
                raw = (ROOT / rel).read_bytes()
                cache[rel] = (sha_bytes(raw), json.loads(raw.decode('utf-8-sig')))
            digest, source = cache[rel]
            demand(digest == ref['sha256'], '冻结构造源整文件已变：' + rel)
            value = walk_pointer(source, ref['jsonPointer'])
            demand(value_hash(value) == ref['valueSHA256'], '冻结构造源指针值已变：' + rel + ref['jsonPointer'])
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise SystemExit('停止：冻结构造来源不可核验：' + rel + '：' + str(exc))
    return {'configurationSHA256': sha(CONFIG), 'sourceRefs': len(refs), 'sourceFiles': len(cache)}


def binding_set():
    demand_frozen_config()
    base = json.loads((ROOT / BASE).read_text(encoding='utf-8'))
    gate = json.loads((ROOT / GATE_FILE).read_text(encoding='utf-8'))
    rels = set(base['files']) | set(gate['approvedSourceHashes'])
    frozen = {(ROOT / f).resolve() for f in frozen_source_files()}
    keep = set()
    for r in rels:
        if (r in SPECIAL or (ROOT / r).resolve() in frozen
                or r.startswith(HISTORY_PREFIXES) or not (ROOT / r).is_file()):
            continue
        if r.endswith(('.json', '.md')):
            keep.add(r)
    return sorted(keep)


def typed_pointer_path(obj, pointer):
    """按实际父对象区分list索引和dict字符串键，保持旧walk_pointer的root兼容。"""
    if pointer in ('', '/'):
        return ()
    current, parts = obj, []
    for raw in pointer.lstrip('/').split('/'):
        key = unesc(raw)
        if isinstance(current, list):
            index = int(key)
            if index < 0:
                index += len(current)
            if index < 0 or index >= len(current):
                raise IndexError(key)
            parts.append(index)
            current = current[index]
        else:
            parts.append(key)
            current = current[key]
    return tuple(parts)


def protected_frontiers(obj, path=()):
    """只收最外层旧史/退役/签字容器；原字符串与整个子树都要逐值保留。"""
    found = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = path + (key,)
            if is_hist(child):
                found[child] = value
            else:
                found.update(protected_frontiers(value, child))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found.update(protected_frontiers(value, path + (i,)))
    return found


def demand_protected_unchanged(before, after, allowed_archives=None):
    """before/after为frontier快照。仅真实rewrite记录的R12归档新键可增加。"""
    allowed_archives = allowed_archives or {}
    for path, old in before.items():
        demand(path in after, f'补丁删除旧历史/退役/签字：{path}')
        new = after[path]
        if path and path[-1] == 'R12HistoricalBeforeRewrite' and isinstance(old, dict) and isinstance(new, dict):
            demand(all(k in new and new[k] == v for k, v in old.items()), f'补丁改变既有R12历史：{path}')
            extra = set(new) - set(old)
            allowed = allowed_archives.get(path, {})
            demand(all(k in allowed and new[k] == allowed[k] for k in extra), f'补丁伪造R12归档新增键：{path}')
        else:
            demand(new == old, f'补丁改变旧历史/退役/签字：{path}')
    for path in set(after) - set(before):
        new = after[path]
        allowed = allowed_archives.get(path, {})
        demand(path and path[-1] == 'R12HistoricalBeforeRewrite' and isinstance(new, dict)
               and set(new) == set(allowed) and all(new[k] == v for k, v in allowed.items()),
               f'普通补丁新增未经核定历史/签字：{path}')


# ---------------- apply ----------------
def cmd_apply(patch_path):
    demand_frozen_config()
    frozen = {(ROOT / f).resolve() for f in frozen_source_files()}
    patch = json.loads(Path(patch_path).read_text(encoding='utf-8'))
    ops = patch['ops']
    # 全部操作先预演；不能先写MD，再发现后续父对象补丁损坏历史。
    staged, originals, cache, physicals, archives = {}, {}, {}, {}, {}
    touched, rewrites = [], []

    def select(rel):
        physical = (ROOT / rel).resolve()
        demand(physical.is_relative_to(ROOT), f'补丁路径越界：{rel}')
        key = physical.relative_to(ROOT).as_posix()
        demand(not key.startswith('学习记录/') and key not in {RUNTIME, CONFIG}
               and physical not in frozen, f'补丁不得改学习记录、运行账、冻结课表或构造源：{rel}')
        if key not in originals:
            originals[key] = physical.read_bytes() if physical.is_file() else None
            staged[key] = originals[key]
            physicals[key] = physical
        return key

    def flush(key):
        if key in cache:
            obj, fmt = cache.pop(key)
            staged[key] = dump(obj, fmt)

    def json_target(key):
        if key not in cache:
            demand(staged[key] is not None, '补丁JSON目标不存在：' + key)
            cache[key] = list(fmt_of(staged[key]))
        return cache[key][0]

    for op in ops:
        key = select(op['file'])
        kind = op['op']
        if kind in ('set', 'set-new', 'append', 'rewrite'):
            target_path = tuple(unesc(p) for p in op['pointer'].lstrip('/').split('/'))
            demand(not is_hist(target_path), '普通补丁不得改历史、退役或旧签字字段：' + op['pointer'])
            obj = json_target(key)
            if kind == 'rewrite':
                parent_ptr, last = op['pointer'].rsplit('/', 1)
                parent = walk_pointer(obj, parent_ptr)
                last = unesc(last)
                demand(isinstance(parent, dict) and last in parent, f'rewrite目标须为对象中已有字段：{op["pointer"]}')
                hist = parent.setdefault('R12HistoricalBeforeRewrite', {})
                demand(isinstance(hist, dict), '既有R12历史结构异常')
                if last not in hist:
                    old = copy.deepcopy(parent[last])
                    hist[last] = old
                    hp = typed_pointer_path(obj, parent_ptr)
                    archives.setdefault(key, {}).setdefault(hp + ('R12HistoricalBeforeRewrite',), {})[last] = copy.deepcopy(old)
                rewrites.append({'old': parent[last], 'new': op['value']})
                parent[last] = copy.deepcopy(op['value'])
            elif kind == 'set':
                walk_pointer(obj, op['pointer'])
                set_pointer(obj, op['pointer'], copy.deepcopy(op['value']), create=False)
            elif kind == 'set-new':
                parent_ptr, last = op['pointer'].rsplit('/', 1)
                parent = walk_pointer(obj, parent_ptr)
                last = unesc(last)
                demand(isinstance(parent, dict) and last not in parent, f'set-new目标已存在：{op["pointer"]}')
                parent[last] = copy.deepcopy(op['value'])
            else:
                walk_pointer(obj, op['pointer']).append(copy.deepcopy(op['value']))
        elif kind == 'md_replace':
            flush(key)
            demand(staged[key] is not None, '文本目标不存在：' + key)
            text = staged[key].decode('utf-8')
            demand(text.count(op['old']) == op.get('count', 1), f'{key}原文出现次数不符')
            staged[key] = text.replace(op['old'], op['new']).encode('utf-8')
        elif kind == 'write':
            flush(key)
            demand(op.get('overwrite') or staged[key] is None, f'write目标已存在：{key}')
            staged[key] = op['content'].encode('utf-8')
        else:
            raise SystemExit('未知操作：' + kind)
        touched.append(key)
    for key in list(cache):
        flush(key)
    for key, raw in staged.items():
        if key.endswith('.json'):
            after = json.loads(raw.decode('utf-8-sig'))
            if originals[key] is not None:
                before = json.loads(originals[key].decode('utf-8-sig'))
                demand_protected_unchanged(protected_frontiers(before), protected_frontiers(after), archives.get(key))
    # 所有目标读取版本一起比较后才发生源文件写入；预演失败不产生MD或其他前项副作用。
    pairs_fd = None
    pairs_path = Path(patch_path).with_suffix('.pairs.json') if rewrites else None
    try:
        if pairs_path is not None:
            # 补丁伴随产物同样不得经既存symlink/hardlink覆盖运行账或旧证据。
            pairs_fd = os.open(pairs_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        for key, original in originals.items():
            physical = physicals[key]
            demand((physical.read_bytes() if physical.is_file() else None) == original, '补丁预演期间目标已变：' + key)
        for key, raw in staged.items():
            physicals[key].parent.mkdir(parents=True, exist_ok=True)
            physicals[key].write_bytes(raw)
        if pairs_fd is not None:
            with os.fdopen(pairs_fd, 'w', encoding='utf-8') as output:
                pairs_fd = None
                output.write(json.dumps([r for r in rewrites if isinstance(r['old'], str) and isinstance(r['new'], str)],
                                        ensure_ascii=False, indent=1))
    finally:
        if pairs_fd is not None:
            os.close(pairs_fd)
    print(json.dumps({'applied': len(ops), 'files': sorted(set(touched)), 'rewrites': len(rewrites)}, ensure_ascii=False))


# ---------------- rebind ----------------
_TARGET_JSON_CACHE = {}


def current_target_json(rel):
    """同一owner使用本次实读的目标字节快照；下一owner开始前清空。"""
    cached = _TARGET_JSON_CACHE.get(rel)
    if cached is not None:
        return cached[1]
    raw = (ROOT / rel).read_bytes()
    digest = sha_bytes(raw)
    obj = json.loads(raw.decode('utf-8-sig'))
    _TARGET_JSON_CACHE[rel] = (digest, obj)
    return obj


def current_target_value(rel, pointer):
    """JSON取指针值；非JSON空/root指针取UTF8原文，保持既有文本来源封签语义。"""
    if rel.endswith('.json'):
        return walk_pointer(current_target_json(rel), pointer)
    demand(pointer in ('', '/'), '非JSON来源只允许空/root指针：' + rel)
    key = (rel, 'UTF8-text')
    cached = _TARGET_JSON_CACHE.get(key)
    if cached is None:
        raw = (ROOT / rel).read_bytes()
        cached = (sha_bytes(raw), raw.decode('utf-8-sig'))
        _TARGET_JSON_CACHE[key] = cached
    return cached[1]


def is_hist(path):
    return any('histor' in str(p).lower() or 'retired' in str(p).lower() or str(p) in {'authorLineChecks', 'R2NormativeAnswerRefs', 'sourceNormativeRefs'} for p in path)


def current_ref_pointer(obj, path=()):
    """当前来源兼容 pointer/jsonPointer；双写冲突或类型异常拒绝，旧证据不解析。"""
    if is_hist(path) or not isinstance(obj, dict):
        return None
    if not isinstance(obj.get('file') or obj.get('path'), str):
        return None
    present = [k for k in ('jsonPointer', 'pointer') if k in obj]
    for key in present:
        demand(isinstance(obj[key], str), f'当前来源指针非字符串：{path}/{key}')
        demand(obj[key] == '' or obj[key].startswith('/'), f'当前来源指针须为空或以/开头：{path}/{key}')
        demand(not re.search(r'~(?:[^01]|$)', obj[key]), f'当前来源指针含非法~转义：{path}/{key}')
    demand(len(present) < 2 or obj[present[0]] == obj[present[1]],
           f'当前来源 pointer/jsonPointer 冲突：{path}')
    return obj[present[0]] if present else None


def validate_current_ref_aliases(obj, path=()):
    """全文件写前预检：不能在较早文件已写后才发现别名冲突。"""
    if is_hist(path):
        return
    if isinstance(obj, dict):
        current_ref_pointer(obj, path)
        for key, value in obj.items():
            validate_current_ref_aliases(value, path + (key,))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            validate_current_ref_aliases(value, path + (i,))


def rebind_json(obj, mapping, changed_now, path=()):
    """返回替换次数。mapping: 旧哈希->新哈希；changed_now: 当前树已变文件->新哈希"""
    protected_before = copy.deepcopy(protected_frontiers(obj)) if not path else None
    if not path:
        # 同一owner内仅解析一次实际目标快照；本owner落盘后下一个owner重新读取。
        _TARGET_JSON_CACHE.clear()
    n = 0
    if isinstance(obj, dict):
        hist = is_hist(path)
        for k in list(obj):
            if is_hist(path + (k,)):
                continue
            v = obj[k]
            if isinstance(v, str) and not hist and v in mapping and HEX.match(v):
                obj[k] = mapping[v]
                n += 1
            else:
                n += rebind_json(v, mapping, changed_now, path + (k,))
        # 指针值哈希
        f = obj.get('file') or obj.get('path')
        pointer = current_ref_pointer(obj, path)
        if (not hist and isinstance(f, str) and f in changed_now):
            # 路径决定本对象的指纹；只有值封签的当前索引也须跟随实际指针值。
            if isinstance(obj.get('sha256'), str) and HEX.fullmatch(obj['sha256']) and obj['sha256'] != changed_now[f]:
                obj['sha256'] = changed_now[f]
                n += 1
            if isinstance(obj.get('valueSHA256'), str):
                demand(pointer is not None, f'当前来源值封签缺指针：{f} {path}')
                try:
                    nv = value_hash(current_target_value(f, pointer))
                    if nv != obj['valueSHA256']:
                        obj['valueSHA256'] = nv
                        n += 1
                except (OSError, KeyError, IndexError, ValueError, TypeError) as exc:
                    raise SystemExit(f'停止：当前来源指针值不可读：{f}{pointer}：{exc}')
    elif isinstance(obj, list):
        hist = is_hist(path)
        for i, v in enumerate(obj):
            if isinstance(v, str) and not hist and v in mapping and HEX.match(v):
                obj[i] = mapping[v]
                n += 1
            else:
                n += rebind_json(v, mapping, changed_now, path + (i,))
    if not path:
        demand_protected_unchanged(protected_before, protected_frontiers(obj))
    return n


def cmd_rebind(_depth=0):
    files = binding_set()
    # 当前JSON统一先解析并预检所有别名；格式不能保真者拒绝，不做绕过历史保护的文本替换。
    for rel in files:
        if rel.endswith('.json'):
            obj = json.loads((ROOT / rel).read_text(encoding='utf-8-sig'))
            validate_current_ref_aliases(obj)
    frozen = frozen_source_files() | {CONFIG}
    log = []
    # 文件 -> 自 HEAD 以来出现过的全部哈希（HEAD 及各次中间态），全部映射到最新；跨次调用保存在 .git 内（不入库）
    seen_path = ROOT / '.git' / 'r12-rebind-seen.json'
    head = git('rev-parse', 'HEAD').decode().strip()
    stored = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    seen = {k: set(v) for k, v in stored.get(head, {}).items()}
    for rnd in range(30):
        changed = [r for r in changed_vs_head() if r not in frozen and (ROOT / r).is_file()]
        mapping, changed_now = {}, {}
        for r in changed:
            before, new = head_bytes(r), sha(r)
            old = sha_bytes(before) if before is not None else None
            hs = seen.setdefault(r, set())
            if old is not None:
                hs.add(old)
            # 新文件同样进入目标与seen；已观察到的中间版本以后能跟随最新字节。
            if old is None or old != new:
                for o in hs:
                    if o != new:
                        demand(mapping.get(o, new) == new, f'哈希冲突：{o[:12]} 对应多个新文件')
                        mapping[o] = new
                changed_now[r] = new
            hs.add(new)
        total = 0
        for rel in files:
            raw = (ROOT / rel).read_bytes()
            text = raw.decode('utf-8-sig', errors='replace')
            if not any(o in text for o in mapping) and not any(f in text for f in changed_now):
                continue
            if rel.endswith('.json'):
                try:
                    obj, fmt = fmt_of(raw)
                except SystemExit:
                    raise SystemExit(f'停止：{rel} 格式不可保真，拒绝绕过历史字段保护')
                n = rebind_json(obj, mapping, changed_now)
                if n:
                    new = dump(obj, fmt)
                    if new != raw:
                        (ROOT / rel).write_bytes(new)
                        total += n
                        log.append((rnd, rel, n))
            else:
                t = (ROOT / rel).read_text(encoding='utf-8')
                t2 = t
                for o, nw in mapping.items():
                    t2 = t2.replace(o, nw)
                if t2 != t:
                    (ROOT / rel).write_text(t2, encoding='utf-8')
                    total += 1
                    log.append((rnd, rel, 'md'))
        d = derive_once()
        if d:
            log.append((rnd, 'derived', d))
            total += d
        for r in changed_vs_head():
            if r not in frozen and (ROOT / r).is_file():
                seen.setdefault(r, set()).add(sha(r))
        seen_path.write_text(json.dumps({head: {k: sorted(v) for k, v in seen.items()}}))
        if total == 0:
            break
    else:
        raise SystemExit('重绑30轮未收敛，疑有循环引用')
    fixed = repair_against_head(files)
    if fixed:
        log.append(('repair', fixed))
        demand(_depth < 3, f'回修后重绑3次仍未收敛：{fixed}')
        return cmd_rebind(_depth + 1)
    print(json.dumps({'rounds': rnd + 1, 'updates': log}, ensure_ascii=False, indent=1))


def repair_against_head(files):
    """与 HEAD 并行对照：HEAD 中某位置是“已变文件的 HEAD 哈希”，现在却既非该文件当前哈希的，改为当前哈希（修中间态残留）。"""
    head_hash, cur_hash = {}, {}
    frozen = frozen_source_files() | {CONFIG}
    for r in changed_vs_head():
        if r in frozen:
            continue
        hb = head_bytes(r)
        if hb is not None and (ROOT / r).is_file():
            head_hash[sha_bytes(hb)] = r
            cur_hash[r] = sha(r)
    total = {}

    def owner(d):
        for key in ('file', 'path'):
            v = d.get(key)
            if isinstance(v, str):
                return v
        return None

    def par(h, c, path):
        n = 0
        if isinstance(h, dict) and isinstance(c, dict):
            if is_hist(path):
                return 0
            cur_owner = owner(c)
            for k in c:
                if is_hist(path + (k,)):
                    continue
                if k in h:
                    hv, cv = h[k], c[k]
                    if isinstance(hv, str) and hv in head_hash and isinstance(cv, str) and HEX.match(cv) and cv != cur_hash[head_hash[hv]]:
                        src = head_hash[hv]
                        if cur_owner is not None and cur_owner != src:
                            continue  # 引用已迁到别的来源，不能按 HEAD 旧位置回修
                        c[k] = cur_hash[src]
                        n += 1
                    else:
                        n += par(hv, cv, path + (k,))
        elif isinstance(h, list) and isinstance(c, list) and len(h) == len(c):
            for i in range(len(c)):
                hv, cv = h[i], c[i]
                if isinstance(hv, str) and hv in head_hash and isinstance(cv, str) and HEX.match(cv) and cv != cur_hash[head_hash[hv]]:
                    c[i] = cur_hash[head_hash[hv]]
                    n += 1
                else:
                    n += par(hv, cv, path + (i,))
        return n
    for rel in files:
        if rel in frozen or not rel.endswith('.json'):
            continue
        hb = head_bytes(rel)
        if hb is None:
            continue
        raw = (ROOT / rel).read_bytes()
        if raw == hb:
            continue
        try:
            cur, fmt = fmt_of(raw)
        except SystemExit:
            continue
        protected_before = copy.deepcopy(protected_frontiers(cur))
        n = par(json.loads(hb.decode('utf-8-sig')), cur, ())
        demand_protected_unchanged(protected_before, protected_frontiers(cur))
        if n:
            (ROOT / rel).write_bytes(dump(cur, fmt))
            total[rel] = n
    return total


# ---------------- 正文副本同步 ----------------
def cmd_propagate(pairs_path):
    """把同一段旧正文在全部当前文件里的副本一起换成新正文：JSON 只换完全相等的字符串值（histor 字段不动），md 换子串。
    pairs: [{"old":..., "new":...}]；只处理长度≥40的旧文，避免误伤短语。"""
    demand_frozen_config()
    pairs = [p for p in json.loads(Path(pairs_path).read_text(encoding='utf-8')) if len(p['old']) >= 40 and p['old'] != p['new']]
    table = {p['old']: p['new'] for p in pairs}
    hits = {}
    for rel in binding_set():
        raw = (ROOT / rel).read_bytes()
        text = raw.decode('utf-8-sig', errors='replace')
        if rel.endswith('.md'):
            t2 = text
            for o, n in table.items():
                if o in t2:
                    t2 = t2.replace(o, n)
            if t2 != text:
                (ROOT / rel).write_text(t2, encoding='utf-8')
                hits[rel] = 'md'
            continue
        # JSON 内字符串转义后才出现在文本里，先粗筛
        if not any(json.dumps(o, ensure_ascii=False)[1:41] in text for o in table):
            continue
        try:
            obj, fmt = fmt_of(raw)
        except SystemExit:
            continue
        n = [0]

        def walk(o, path):
            if isinstance(o, dict):
                if is_hist(path):
                    return
                for k in o:
                    if is_hist(path + (k,)):
                        continue
                    if isinstance(o[k], str) and o[k] in table:
                        o[k] = table[o[k]]
                        n[0] += 1
                    else:
                        walk(o[k], path + (k,))
            elif isinstance(o, list):
                for i in range(len(o)):
                    if isinstance(o[i], str) and o[i] in table:
                        o[i] = table[o[i]]
                        n[0] += 1
                    else:
                        walk(o[i], path + (i,))
        protected_before = copy.deepcopy(protected_frontiers(obj))
        walk(obj, ())
        demand_protected_unchanged(protected_before, protected_frontiers(obj))
        if n[0]:
            (ROOT / rel).write_bytes(dump(obj, fmt))
            hits[rel] = n[0]
    print(json.dumps({'pairs': len(table), 'files': hits}, ensure_ascii=False, indent=1))


# ---------------- 由登记导出的契约摘要 ----------------
REGCOPY = '资料/教学备课/R5完整复验/活动与子阶段登记.json'
CATALOG = '资料/教学备课/R11条件深化/十单元条件深化.json'


def obj_digest(v):
    return sha_bytes(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8'))


def derive_walk(o, reg, counter, path=()):
    if is_hist(path):
        return
    protected_before = copy.deepcopy(protected_frontiers(o)) if not path else None
    if isinstance(o, dict):
        if isinstance(o.get('stageContractSHA256'), str) and isinstance(o.get('stageRegistryPointer'), str):
            t = walk_pointer(reg, o['stageRegistryPointer'])
            demand(t.get('stageId') == o.get('originStageId'), '阶段契约指针错位：' + o['stageRegistryPointer'])
            nv = obj_digest(t)
            if nv != o['stageContractSHA256']:
                o['stageContractSHA256'] = nv
                counter[0] += 1
        for key, idkey in (('sourceTaskViewSHA256', 'taskId'), ('sourceRouteViewSHA256', 'scopeId')):
            if isinstance(o.get(key), str) and isinstance(o.get('sourceRegistryPointer'), str):
                t = walk_pointer(reg, o['sourceRegistryPointer'])
                demand(t.get(idkey) == o.get(idkey), '视图指针错位：' + o['sourceRegistryPointer'])
                nv = obj_digest(t)
                if nv != o[key]:
                    o[key] = nv
                    counter[0] += 1
        for key, value in o.items():
            derive_walk(value, reg, counter, path + (key,))
    elif isinstance(o, list):
        for i, value in enumerate(o):
            derive_walk(value, reg, counter, path + (i,))

    if not path:
        demand_protected_unchanged(protected_before, protected_frontiers(o))


def derive_once():
    total = 0
    reg, rfmt = load_json(REGISTRY)
    c = [0]
    derive_walk(reg.get('R11ConditionalDepthUnits'), reg, c)
    units_digest = obj_digest(reg.get('R11ConditionalDepthUnits'))
    if reg['R11ConditionalDepthBinding'].get('unitsSHA256') != units_digest:
        reg['R11ConditionalDepthBinding']['unitsSHA256'] = units_digest
        c[0] += 1
    if c[0]:
        b = dump(reg, rfmt)
        (ROOT / REGISTRY).write_bytes(b)
        total += c[0]
    if (ROOT / REGCOPY).read_bytes() != (ROOT / REGISTRY).read_bytes():
        (ROOT / REGCOPY).write_bytes((ROOT / REGISTRY).read_bytes())
    cat, cfmt = load_json(CATALOG)
    c2 = [0]
    derive_walk(cat, reg, c2)
    if c2[0]:
        save_json(CATALOG, cat, cfmt)
        total += c2[0]
    return total


def cmd_attest_r11cond(report_rel, reviewer='执行端自审（实际身份见本轮交付与证据）'):
    """条件深化目录：正文/费用与R11非作者审查版逐字相同，只因上游哈希重绑而字节变化时，出具第12轮重绑核验并改指向。"""
    reg, rfmt = load_json(REGISTRY)
    b = reg['R11ConditionalDepthBinding']
    old_ref = b.get('historicalR11ReportRef') or b['reportRef']
    old_rep = json.loads((ROOT / old_ref['file']).read_text(encoding='utf-8-sig'))
    # 证明：目录除哈希/契约摘要外与审查时（git HEAD）相同
    head_cat = json.loads(head_bytes(CATALOG).decode('utf-8-sig'))
    cur_cat = json.loads((ROOT / CATALOG).read_text(encoding='utf-8-sig'))

    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if not (k.endswith('SHA256') or k == 'sha256')}
        if isinstance(o, list):
            return [strip(v) for v in o]
        return o
    demand(strip(head_cat) == strip(cur_cat), '条件深化目录正文有非哈希变化，不能只做重绑核验')
    figs = [x for x in old_rep['constructedPublicationBindings'] if x['file'] != CATALOG]
    for f in figs:
        demand(sha(f['file']) == f['sha256'], '教师桥图已变：' + f['file'])
    rep = {'schemaVersion': 'r12-rebind-attestation-v1', 'reviewer': reviewer,
           'reviewDate': datetime.now(BJ).date().isoformat(), 'passed': True, 'contentApproved': True, 'staticFeesApproved': True,
           'runtimeApproved': False, 'wholeSystemAdmissionApproved': False, 'formalClassAuthorized': False, 'requiredFixes': [],
           'scope': '只核第12轮哈希重绑：十单元条件深化目录正文、22轮66角色、费用与分钟与R11非作者审查版逐字相同（去掉哈希与契约摘要字段后全等），仅上游文件哈希与由登记导出的阶段契约摘要重算。内容批准仍以R11非作者审查为依据。',
           'contentApprovalBasis': old_ref,
           'constructedPublicationBindings': figs + [{'file': CATALOG, 'sha256': sha(CATALOG)}],
           'mechanicalProof': {'catalogBeforeSHA256': sha_bytes(head_bytes(CATALOG)), 'catalogAfterSHA256': sha(CATALOG),
                               'nonHashContentEqual': True, 'figuresUnchanged': [f['file'] for f in figs]},
           'conclusion': '第12轮重绑后目录在R11审查范围内内容不变，绑定指向本核验；运行与整系统准入另取当前准入。'}
    rp = ROOT / report_rel
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if 'historicalR11ReportRef' not in b:
        b['historicalR11ReportRef'] = b['reportRef']
    b['reportRef'] = {'file': report_rel, 'sha256': sha(report_rel)}
    b['r12RebindNote'] = 'reportRef 指向第12轮重绑核验；内容批准依据为 historicalR11ReportRef 所指非作者审查（independentReview 指该审查）。'
    save_json(REGISTRY, reg, rfmt)
    (ROOT / REGCOPY).write_bytes((ROOT / REGISTRY).read_bytes())
    print(json.dumps({'report': report_rel, 'catalog': sha(CATALOG)}, ensure_ascii=False))


# ---------------- runtime binding ----------------
def load_gate_module():
    spec = importlib.util.spec_from_file_location('r12_gate', ROOT / '方案/课堂执行/课堂准入核验R5.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cmd_fixrt(evidence_rel):
    demand_frozen_config()
    gate = load_gate_module()
    rt_path = ROOT / RUNTIME
    handle = gate.recovery.acquire_process_runtime_lock(rt_path)
    try:
        raw = rt_path.read_bytes()
        before = sha_bytes(raw)
        rt, fmt = fmt_of(raw)
        cfg = sha(CONFIG)
        reg = json.loads((ROOT / REGISTRY).read_text(encoding='utf-8-sig'))
        demand(reg.get('sourceConfigSHA256') == cfg, '登记并非当前配置字节')
        old = rt.get('sourceConfigSHA256')
        demand(old != cfg, '运行账已是当前配置绑定，无需修复')
        attempts = {k: v.get('sourceConfigSHA256') for k, v in rt.get('activeAttempts', {}).items()}
        demand(attempts and all(v == cfg for v in attempts.values()), '进行中尝试的配置绑定不全是当前配置，不能作连续性证据')
        demand(head_bytes(CONFIG) is not None and sha_bytes(head_bytes(CONFIG)) == cfg, '配置文件在本轮已改，不能用旧证据')
        new = dict(rt)
        new['sourceConfigSHA256'] = cfg
        out = dump(new, fmt)
        # 只允许这一字段变化
        a, b = json.loads(raw.decode('utf-8-sig')), json.loads(out.decode('utf-8'))
        diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        demand(diff == ['sourceConfigSHA256'], '修复会改到其他字段：' + ','.join(diff))
        demand(sha_bytes(rt_path.read_bytes()) == before, '运行账在锁内变化')
        tmp = rt_path.with_name(rt_path.name + '.r12tmp')
        tmp.write_bytes(out)
        os.replace(tmp, rt_path)
        evidence = {
            'format': '831-R12-runtime-binding-repair-v1',
            'at': datetime.now(BJ).isoformat(timespec='seconds'),
            'authorization': '用户2026-11-11 23:01/23:06“把整个系统都改了，所有联动的地方都要一起改”、22:58“你自己审自己改”；2026-11-12 04:03“不用确认，直接改，改完后审”。执行说明第二节：装入时同时修复运行账配置绑定，保留第1天全部真实事实，留连续性证据。',
            'field': 'sourceConfigSHA256', 'from': old, 'to': cfg,
            'runtimeSHA256Before': before, 'runtimeSHA256After': sha_bytes(out),
            'changedTopLevelKeys': diff,
            'continuityEvidence': {
                'currentConfigSHA256': cfg,
                'registrySourceConfigSHA256': reg.get('sourceConfigSHA256'),
                'activeAttemptBindingsRecordedOnDay1': attempts,
                'configUnchangedSinceR11Install': True,
                'meaning': '第1天开课时 start_formal_from_live_user 以 dict(old, …) 沿用了R11安装前空运行账里的旧配置哈希；第1天真实发生的尝试在当时登记的正是当前配置哈希，登记与配置自R11安装后未改。故只改该绑定字段，学习事实、时钟、尝试、完成阶段逐字节不变。'},
            'notChanged': '除 sourceConfigSHA256 外运行账全部字段不变；未补写、未改写任何学习或计时事实。'}
        ep = ROOT / evidence_rel
        ep.parent.mkdir(parents=True, exist_ok=True)
        ep.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(evidence, ensure_ascii=False, indent=1))
    finally:
        gate.recovery.release_process_runtime_lock(handle)


# ---------------- admit ----------------
def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def cmd_admit(spec_path):
    demand_frozen_config()
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    # 1 准入：已列来源全部取当前字节；新增来源按说明加入
    gate, gfmt = load_json(GATE_FILE)
    hist_key = spec['historyKey']
    if hist_key not in gate:
        gate[hist_key] = {k: gate.get(k) for k in spec['historyFields']}
    for rel in list(gate['approvedSourceHashes']):
        p = ROOT / rel
        demand(p.is_file(), '已准入来源缺失：' + rel)
        gate['approvedSourceHashes'][rel] = sha(rel)
    for rel in spec.get('addApproved', []):
        demand((ROOT / rel).is_file(), '新增来源不存在：' + rel)
        gate['approvedSourceHashes'][rel] = sha(rel)
    for k, v in spec['gateFields'].items():
        gate[k] = v
    save_json(GATE_FILE, gate, gfmt)
    # 2 手机基线：除运行账外全部取当前字节；新增文件加入
    base, bfmt = load_json(BASE)
    old_base_id = base['baseId']
    for rel in list(base['files']):
        if rel == RUNTIME:
            continue
        p = ROOT / rel
        if not p.is_file():
            continue  # 用户已删除的历史恢复包，按删除记录核
        b = p.read_bytes()
        base['files'][rel] = {'bytes': len(b), 'sha256': sha_bytes(b)}
    for rel in spec.get('addBase', []) + [GATE_FILE]:
        b = (ROOT / rel).read_bytes()
        base['files'][rel] = {'bytes': len(b), 'sha256': sha_bytes(b)}
    base['files'] = dict(sorted(base['files'].items()))
    base['baseId'] = sha_bytes(encoded(base['files']))
    save_json(BASE, base, bfmt)
    # 3 删除记录的基线标识随新基线（删除内容不变）
    rem, rfmt = load_json(REMOVALS)
    if rem.get('baseId') == old_base_id:
        rem.setdefault('baseIdHistory', []).append({'baseId': old_base_id, 'replacedBy': base['baseId'],
                                                   'reason': '第12轮方法主干装入改基线清单；删除项与其原清单条目不变'})
        rem['baseId'] = base['baseId']
        save_json(REMOVALS, rem, rfmt)
    print(json.dumps({'oldBaseId': old_base_id, 'baseId': base['baseId'], 'approved': len(gate['approvedSourceHashes']),
                      'baseFiles': len(base['files'])}, ensure_ascii=False))


# ---------------- verify ----------------
def replay(gate):
    reg = json.loads((ROOT / REGISTRY).read_text(encoding='utf-8-sig'))
    rt = json.loads((ROOT / RUNTIME).read_text(encoding='utf-8-sig'))
    base = gate.inspect_current()
    rt['upgradeFullyAdmitted'] = base['allowed']
    res = {}
    for m in reg['materials']:
        for aud in ('student', 'teacher'):
            q = dict(action='release', audience=aud, activityId=m.get('activityId'), stageId=m.get('stageId'),
                     materialId=m['materialId'])
            try:
                e = gate.check_request(reg, json.loads(json.dumps(rt)), q)
            except Exception as ex:  # noqa
                e = ['EXC:' + type(ex).__name__ + ':' + str(ex)[:200]]
            res[m['materialId'] + '|' + aud] = sorted(set(e))
    return base, res


def cmd_verify(out_rel, before_path=None):
    report = {'at': datetime.now(BJ).isoformat(timespec='seconds'), 'checks': {}}
    try:
        detail = demand_frozen_config()
        report['checks']['冻结课表及构造来源'] = {'passed': True, **detail}
    except (SystemExit, OSError, ValueError, KeyError, TypeError) as exc:
        report['checks']['冻结课表及构造来源'] = {'passed': False, 'error': str(exc)}
    p = subprocess.run([sys.executable, '-I', '-B', '手机仓库核验.py', str(ROOT)], cwd=ROOT, capture_output=True, text=True)
    ok = p.returncode == 0 and json.loads(p.stdout).get('passed') is True
    report['checks']['手机仓库核验'] = {'passed': ok, 'detail': (json.loads(p.stdout) if ok else p.stderr[-800:])}
    if ok:
        report['checks']['手机仓库核验']['detail'] = {k: report['checks']['手机仓库核验']['detail'][k] for k in ('baseId', 'checkedFiles')}
    gate = load_gate_module()
    base, res = replay(gate)
    report['checks']['课堂准入当前'] = {'passed': base['allowed'], 'reasons': base['reasons']}
    try:
        receipt = gate.read_r11_day_receipt()
        report['checks']['第1天日结回执'] = {'passed': True, 'status': receipt.get('status'), 'day': receipt.get('day'),
                                        'pending': len(receipt.get('pendingCandidates', []))}
    except Exception as ex:  # noqa
        report['checks']['第1天日结回执'] = {'passed': False, 'error': str(ex)[:300]}
    allowed = sorted(k for k, v in res.items() if not v)
    report['checks']['全部材料准入回放'] = {'requests': len(res), 'allowed': len(allowed), 'allowedKeys': allowed}
    if before_path:
        before = json.loads(Path(before_path).read_text(encoding='utf-8'))['results']
        diffs = {}
        for k in sorted(set(before) | set(res)):
            if before.get(k) != res.get(k):
                diffs[k] = {'before': before.get(k), 'after': res.get(k)}
        report['checks']['全部材料准入回放']['differences'] = diffs
        lost = [k for k, v in diffs.items() if v['before'] == [] and v['after'] != []]
        exc = [k for k, v in diffs.items() if any(str(x).startswith('EXC:') for x in (v['after'] or []))]
        missing = [k for k, v in diffs.items() if v['after'] is None]
        report['checks']['全部材料准入回放'].update(
            passed=not lost and not exc and not missing, lostAllowed=lost, exceptions=exc, removedRequests=missing)
    # 只读定位（教师私用索引）对当前第1天剩余阶段可用
    try:
        spec = importlib.util.spec_from_file_location('m831', ROOT / '831_mobile.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        reg = json.loads((ROOT / REGISTRY).read_text(encoding='utf-8-sig'))
        locs = {}
        for a in reg['activities']:
            if a['activityId'] in ('TEACH:W-M01-L01',):
                for i, s in enumerate(a['stages'], 1):
                    loc = m.index(ROOT, a['activityId'], i)
                    locs[s['stageId']] = bool(loc)
        report['checks']['只读定位'] = {'passed': all(locs.values()), 'stages': locs}
    except Exception as ex:  # noqa
        report['checks']['只读定位'] = {'passed': False, 'error': str(ex)[:300]}
    out = ROOT / out_rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    short = {k: {kk: vv for kk, vv in v.items() if kk not in ('allowedKeys', 'differences', 'stages', 'detail')}
             for k, v in report['checks'].items()}
    if before_path:
        short['全部材料准入回放']['differenceCount'] = len(report['checks']['全部材料准入回放']['differences'])
    print(json.dumps(short, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    {'apply': cmd_apply, 'rebind': cmd_rebind, 'fixrt': cmd_fixrt, 'admit': cmd_admit, 'verify': cmd_verify,
     'attest-r11cond': cmd_attest_r11cond, 'propagate': cmd_propagate}[cmd](*args)
