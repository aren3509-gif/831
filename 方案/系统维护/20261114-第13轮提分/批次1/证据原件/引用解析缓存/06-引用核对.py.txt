"""核对当前绑定文件中 {file, sha256[, jsonPointer, valueSHA256]} 引用是否与实际字节一致；与 git HEAD 对比新增失配。
用法：python3 -I -B 本文件 [--head]   （--head 时对 HEAD 树统计，作改前基准）"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
HIST = ('方案/系统维护/', '方案/会话交接/', '学习记录/', '手机课堂记录/')
USE_HEAD = '--head' in sys.argv


def read(rel):
    if USE_HEAD:
        p = subprocess.run(['git', 'show', 'HEAD:' + rel], cwd=ROOT, capture_output=True)
        return p.stdout if p.returncode == 0 else None
    p = ROOT / rel
    return p.read_bytes() if p.is_file() else None


def vh(v):
    if isinstance(v, str):
        return hashlib.sha256(v.encode()).hexdigest()
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def ptr(o, p):
    for part in [x.replace('~1', '/').replace('~0', '~') for x in p.lstrip('/').split('/')] if p not in ('', '/') else []:
        o = o[int(part)] if isinstance(o, list) else o[part]
    return o


base = json.loads(read('831-base-manifest.json'))
gate = json.loads(read('方案/课堂执行/R5当前升级准入.json'))
files = sorted(r for r in set(base['files']) | set(gate['approvedSourceHashes'])
               if r.endswith('.json') and not r.startswith(HIST))
cache = {}
text_cache, json_cache = {}, {}


def target(rel):
    if rel not in cache:
        b = read(rel)
        cache[rel] = (hashlib.sha256(b).hexdigest(), b) if b is not None else (None, None)
    return cache[rel]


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


bad = {}


def walk(o, path, rel):
    if isinstance(o, dict):
        if any('histor' in str(x).lower() or 'retired' in str(x).lower() for x in path):
            return
        f = o.get('file')
        if isinstance(f, str) and isinstance(o.get('sha256'), str) and not f.startswith(('D:', '/')):
            h, b = target(f)
            if h is not None:
                key = None
                if o['sha256'] != h:
                    key = 'file'
                elif isinstance(o.get('jsonPointer'), str) and isinstance(o.get('valueSHA256'), str):
                    try:
                        value = decoded_target(f) if f.endswith('.md') and o['jsonPointer'] == '' else ptr(decoded_target(f, True), o['jsonPointer'])
                        if vh(value) != o['valueSHA256']:
                            key = 'value'
                    except Exception:
                        key = 'pointer'
                if key:
                    bad.setdefault(rel, []).append((key, f, o.get('jsonPointer'), '/'.join(map(str, path))[:120]))
        for k, v in o.items():
            walk(v, path + (k,), rel)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            walk(v, path + (i,), rel)


for rel in files:
    b = read(rel)
    if b is None:
        continue
    try:
        walk(json.loads(b.decode('utf-8-sig')), (), rel)
    except ValueError:
        pass
summary = {rel: len(v) for rel, v in bad.items()}
print(json.dumps({'tree': 'HEAD' if USE_HEAD else 'worktree', 'mismatchedRefs': sum(summary.values()), 'byFile': summary,
                  'sample': {rel: v[:3] for rel, v in bad.items()}}, ensure_ascii=False, indent=1))
