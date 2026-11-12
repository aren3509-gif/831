"""列出某些活动（或某天全部活动）的各阶段、材料实际指向的正文位置，供改写代理定位。只读。
用法（仓库根）：python3 -I -B 本文件 --day 4  或  python3 -I -B 本文件 TEACH:W-M04-L01 [更多活动ID]
输出 JSON：activities[{activityId, day, minutes, stages[{stageId, kind, minutes, refs[{file, jsonPointer, type, chars}]}],
materials[{materialId, stageId, role, audience, contentType, refs}]}]；另列 originalScopes（本日首写的原问）。"""
import json
import sys
from pathlib import Path

ROOT = Path.cwd()
reg = json.loads((ROOT / '方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
cache = {}


def ptr(o, p):
    for part in [x.replace('~1', '/').replace('~0', '~') for x in p.lstrip('/').split('/')] if p not in ('', '/') else []:
        o = o[int(part)] if isinstance(o, list) else o[part]
    return o


def describe(ref):
    f = ref.get('file') or ref.get('path')
    out = {'file': f, 'jsonPointer': ref.get('jsonPointer')}
    try:
        if f not in cache:
            cache[f] = json.loads((ROOT / f).read_text(encoding='utf-8-sig')) if f.endswith('.json') else None
        if cache[f] is not None and ref.get('jsonPointer') is not None:
            v = ptr(cache[f], ref['jsonPointer'])
            out['type'] = type(v).__name__
            out['chars'] = len(v) if isinstance(v, str) else len(json.dumps(v, ensure_ascii=False))
            if isinstance(v, dict):
                out['keys'] = list(v)[:30]
    except Exception as ex:  # noqa
        out['error'] = str(ex)[:120]
    return out


args = sys.argv[1:]
if args[:1] == ['--day']:
    day = int(args[1])
    ids = [a['activityId'] for a in sorted(reg['activities'], key=lambda a: a.get('order', 0)) if a.get('day') == day]
else:
    ids = args
acts = {a['activityId']: a for a in reg['activities']}
mats = {}
for m in reg['materials']:
    mats.setdefault(m.get('activityId'), []).append(m)
res = []
for aid in ids:
    a = acts[aid]
    res.append({'activityId': aid, 'day': a.get('day'), 'order': a.get('order'), 'minutes': a.get('minutes'),
                'stages': [{'stageId': s['stageId'], 'kind': s['kind'], 'minutes': s['minutes'],
                            'learningTaskIds': s.get('learningTaskIds', []), 'scopeIds': s.get('scopeIds', []),
                            'refs': [describe(r) for r in s.get('sourceRefs', [])]} for s in a['stages']],
                'materials': [{'materialId': m['materialId'], 'stageId': m.get('stageId'), 'role': m.get('role'),
                               'audience': m.get('audience'), 'contentType': m.get('contentType'),
                               'protection': m.get('protection'), 'conditionalRecoveryOnly': m.get('conditionalRecoveryOnly'),
                               'refs': [describe(r) for r in m.get('sourceRefs', [])]} for m in mats.get(aid, [])]})
first = [r['scopeId'] for r in reg['scopeRoutes'] if r.get('originalFirst', {}).get('activityId') in ids]
print(json.dumps({'activities': res, 'originalScopesFirstWrittenHere': first}, ensure_ascii=False, indent=1))
