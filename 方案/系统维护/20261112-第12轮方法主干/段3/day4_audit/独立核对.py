#!/usr/bin/env python3
"""第4天及priority非作者只读核对。仅stdout；不装入、不写源文件。"""
import copy
import hashlib
import importlib.util
import json
import math
import tempfile
from collections import Counter, defaultdict
from fractions import Fraction as F
from pathlib import Path

ROOT = Path('/workspace/831')
BASE = ROOT / '方案/系统维护/20261112-第12轮方法主干/待装入候选'

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def tokens(ptr):
    assert ptr.startswith('/')
    return [t.replace('~1', '/').replace('~0', '~') for t in ptr[1:].split('/')]

def resolve(obj, ts):
    for t in ts:
        obj = obj[int(t)] if isinstance(obj, list) else obj[t]
    return obj

def parent_key(obj, ptr):
    ts = tokens(ptr)
    parent = resolve(obj, ts[:-1])
    return parent, int(ts[-1]) if isinstance(parent, list) else ts[-1]

patchfile = BASE / 'macro/day4.patch.json'
patch = read(patchfile)
ops = patch['ops']
assert len(ops) == 42
assert len({(o['file'], o['pointer']) for o in ops}) == len(ops)
sources = {o['file']: read(ROOT / o['file']) for o in ops}
source_hashes = {f: digest(ROOT / f) for f in sources}
after = copy.deepcopy(sources)
allowed = {'actualTeachingText', 'teacherKey', 'teacherLanguage', 'teacherCheck',
           'teacherText', 'teacherAnswer', 'answerMarkdown', 'R12ReadingGuide',
           'teacherAnswerForFeedback'}
rewrites = set()
added = set()
for o in ops:
    assert o['op'] in {'rewrite', 'set-new'}
    ts = tokens(o['pointer'])
    assert ts[-1] in allowed
    assert not any('histor' in t.lower() or '历史' in t for t in ts)
    p, k = parent_key(after[o['file']], o['pointer'])
    if o['op'] == 'rewrite':
        assert k in p if isinstance(p, dict) else 0 <= k < len(p)
        assert type(p[k]) is type(o['value']), (o['file'], o['pointer'])
        rewrites.add((o['file'], o['pointer']))
    else:
        assert isinstance(p, dict) and k not in p
        assert ts[-1] == 'R12ReadingGuide'
        added.add((o['file'], o['pointer']))
    p[k] = copy.deepcopy(o['value'])

# 将所有授权教师叶子恢复，再比整个文件：所有其他身份、净题、阶段、分钟、
# 输出键、保护闸、学习事实及历史子树均必须完全不变。
restored = copy.deepcopy(after)
for o in ops:
    p, k = parent_key(restored[o['file']], o['pointer'])
    if o['op'] == 'set-new':
        del p[k]
    else:
        p[k] = copy.deepcopy(resolve(sources[o['file']], tokens(o['pointer'])))
assert restored == sources

full = '资料/教学备课/R5完整复验/非保护完整基线.json'
proj = '资料/教学备课/R5完整复验/既有主课与补桥逐段投影.json'
macro = '资料/教学备课/宏观课程实施候选.json'
answers = '资料/教学备课/规范答卷逐问审定R3.json'
safe = '资料/教学备课/R5完整复验/保护范围安全基线.json'
assert after[full]['plans'][37]['lessonId'] == 'W-A01-L05'
for i in range(4):
    a = after[full]['plans'][37]['teachingRounds'][i]
    b = after[macro]['lessons'][5]['goals'][i]
    assert a['actualTeachingText'] == b['teacherLanguage']
    assert a['teacherKey'] == b['studentHandoff']['teacherCheck']
    a = after[proj]['goals'][32 + i]
    b = after[macro]['lessons'][7]['goals'][i]
    # 原字段列表类型保留，段4镜像按段落拆成列表。
    mirror = b['teacherLanguage']
    assert a['teacherText'] == ('\n\n'.join(mirror) if isinstance(mirror, list) else mirror)
    assert a['teacherAnswer'] == b['studentHandoff']['teacherCheck']
for i in range(3):
    a = after[answers]['answers'][f'index-2021-macro-1:scope-{i + 1}']
    b = after[full]['plans'][37]['formalCompleteBaseline']['teacherChecks'][i]
    assert a['answerMarkdown'] == b['answerMarkdown']
    assert isinstance(a['R12ReadingGuide'], dict)
assert {o['pointer'] for o in ops if o['file'] == safe} == {'/tasks/11/teacherAnswerForFeedback'}
assert after[safe]['tasks'][11]['sameOriginalRecoveryClaim'] is False

# 按直接货币流量及购买力独立复算，不以字符串包含某答案为检验。
assert F(112, 104) - 1 == F(1, 13)
assert F(110, 104) - 1 == F(3, 52)
assert F(1, 13) != F(8, 100)
assert F(3, 52) != F(6, 100)
assert math.isclose(math.log(1.12 / 1.04), math.log(1.12) - math.log(1.04), abs_tol=1e-14)
for gm in [F(-1, 3), F(0), F(1, 10), F(3, 2)]:
    for gy in [F(-1, 4), F(0), F(1, 25), F(2)]:
        for theta in [F(-1, 2), F(0), F(1, 10), F(2)]:
            m0, v0, y0 = F(3), F(7), F(11)
            p0 = m0 * v0 / y0
            p1 = m0 * (1 + gm) * v0 * (1 + theta) / (y0 * (1 + gy))
            assert p1 / p0 - 1 == (1 + gm) * (1 + theta) / (1 + gy) - 1
            k0, k1 = 1 / v0, 1 / (v0 * (1 + theta))
            assert k1 / k0 - 1 == -theta / (1 + theta)
            assert theta != 0 or k1 == k0
            assert math.isclose(math.log(float(p1 / p0)),
                                math.log(float(1 + gm)) + math.log(float(1 + theta))
                                - math.log(float(1 + gy)), abs_tol=1e-14)
# 幂函数/指数路径满足需求函数，时间增速各项分别保留。
for gy, gi in [(0.04, 0.0), (0.1, -0.02), (-0.1, 0.03)]:
    t = 1.7
    Y, interest, lam = 9 * math.exp(gy*t), 2 * math.exp(gi*t), 3
    m = math.sqrt(Y) / (interest * lam)
    v = Y / m
    assert math.isclose(m, 0.5 * math.exp((gy/2-gi)*t), abs_tol=1e-13)
    assert math.isclose(v, 18 * math.exp((gy/2+gi)*t), abs_tol=1e-12)
pretax_real, inflation, tax = F(2, 100), F(1, 10), F(1, 4)
nominal_final = (1 + pretax_real) * (1 + inflation)
nominal_interest = nominal_final - 1
tax_payment = tax * nominal_interest
assert nominal_interest == F(61, 500)
assert nominal_final - tax_payment == F(2183, 2000)
assert (nominal_final - tax_payment) / (1 + inflation) - 1 == F(-17, 2200)
assert (1 + pretax_real * (1 - tax)) - 1 == F(3, 200)
actual_debt = F(105) / F(11, 10)
assert actual_debt == F(1050, 11)
creditor_change = actual_debt - 105
debtor_change = 105 - actual_debt
assert debtor_change == F(105, 11) and creditor_change + debtor_change == 0
assert F(11, 10) / F(11, 10) - 1 == 0

reg = read(ROOT / '方案/课堂执行/已审课堂活动登记R5.json')
expected_bindings = {
    'TEACH:W-A01-L05': (full, '/plans/37/teachingRounds/'),
    'TEACH:W-A01-L07': (proj, '/goals/'),
}
for aid, (file, prefix) in expected_bindings.items():
    act = next(a for a in reg['activities'] if a['activityId'] == aid)
    teachrefs = [(ref['file'], ref.get('jsonPointer', ''))
                 for s in act['stages'] if s['kind'] == 'teach-demonstrate'
                 for ref in s.get('sourceRefs', [])]
    assert len(teachrefs) == 4
    assert all(f == file and ptr.startswith(prefix) for f, ptr in teachrefs)

# priority另以当前主登记/索引/题源底表逐项重建；仅输出是否需刷新哈希。
priorityfile = ROOT / '方案/课堂执行/第12轮教师优先级/分值优先级表.json'
priority = read(priorityfile)
idx = read(ROOT / '资料/教学备课/教师全量训练任务索引.json')['members']
questions = read(ROOT / '资料/考情与真题分析/原问分析/原题身份与范围底表.json')['questions']
acts = {a['activityId']: a for a in reg['activities']}
rows = {a['activityId']: a for a in priority['activities']}
assert len(rows) == len(priority['activities']) == len(acts) == 343
assert rows.keys() == acts.keys()
stage_owner = {s['stageId']: aid for aid, a in acts.items() for s in a['stages']}
incoming = {}
for aid, act in acts.items():
    deps = {p['id'] for p in act.get('prerequisites', []) if p.get('id') in acts}
    for stage in act['stages']:
        for p in stage.get('prerequisites', []):
            owner = stage_owner.get(p.get('stageId'), p.get('activityId', p.get('id')))
            if owner in acts and owner != aid:
                deps.add(owner)
    incoming[aid] = deps
outgoing = {aid: {dest for dest, deps in incoming.items() if aid in deps} for aid in acts}
scopes = defaultdict(set)
for route in reg['scopeRoutes']:
    entries = [route.get('originalFirst', {}), route.get('completeBaseline', {})]
    entries.extend(route.get('retentionEvents', []))
    for entry in entries:
        if entry.get('activityId') in acts:
            scopes[entry['activityId']].add(route['scopeId'])
for aid, act in acts.items():
    scopes[aid].update(sid for stage in act['stages'] for sid in stage.get('scopeIds', []))
member = {m['scopeId']: m for m in idx}
question = {q['id']: q for q in questions}
by_course = defaultdict(set)
for m in idx:
    by_course[m['courseId']].add(m['parentId'])
timed = {a for g in reg['timedGroups'] for a in g['activityIds']}
window_kinds = {'keep', 'complete-retention-after-protected-paper', 'mixed-timed-write',
                'mixed-unprompted-continuation-reserve', 'mixed-check',
                'joint-retention-transfer', 'delay', 'full-delayed-rebuild',
                'complete-delayed-ability-task', 'full-independent-assessment'}
for aid, row in rows.items():
    act = acts[aid]
    assert (row['day'], row['order'], row['minutes']) == (act['day'], act['order'], act['minutes'])
    assert row['postponableWithoutNewApproval'] is False
    assert row['scopeIds'] == sorted(scopes[aid])
    related = sorted(m['scopeId'] for m in idx if m.get('courseId') and aid == 'TEACH:' + m['courseId'])
    assert row['relatedTeachingScopeIds'] == related
    allscopes = set(scopes[aid]) | set(related)
    assert allscopes <= member.keys()
    parents = {member[s]['parentId'] for s in allscopes}
    known = {p: question[p]['marks'] for p in parents if question[p]['marks'] is not None}
    assert row['wholeQuestionMarks'] == known
    assert row['unknownWholeQuestionMarks'] == sorted(parents - known.keys())
    courses = {member[s]['courseId'] for s in allscopes if member[s].get('courseId')}
    assert row['sampleCoverage'] == {c: len(by_course[c]) for c in courses}
    assert row['directDependentIds'] == sorted(outgoing[aid])
    assert row['directDependents'] == len(outgoing[aid])
    reached = set()
    frontier = set(outgoing[aid])
    while frontier:
        reached |= frontier
        frontier = {n for f in frontier for n in outgoing[f]} - reached - {aid}
    reached.discard(aid)
    assert row['transitiveDependents'] == len(reached)
    if aid in timed or act['kind'] in window_kinds:
        band = '保留A：复验/限时证据窗口'
    elif scopes[aid]:
        band = '保留A：原问及其完整输出'
    elif reached:
        band = '保留A：有后继依赖的前置'
    else:
        band = '保留B：必要教学/工具'
    assert row['priority'] == band
assert priority['knownMarksAreWholeQuestionsOnly'] is True
assert priority['unknownMarksAreNotZero'] is True
assert sum(a['minutes'] for a in acts.values()) == sum(a['minutes'] for a in rows.values())
hash_refresh = [f for f, h in priority['sourceHashes'].items() if digest(ROOT / f) != h]

# 查询源按模块导入不执行main，不运行生成器；临时异常夹具只写scratch。
queryfile = priorityfile.parent / '查询.py'
spec = importlib.util.spec_from_file_location('r13_priority_readonly_query', queryfile)
querymod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(querymod)
if not hash_refresh:
    day2 = querymod.query(day=2)
    assert len(day2['activities']) == sum(a['day'] == 2 for a in acts.values())
    assert all(a['day'] == 2 for a in day2['activities'])
    one = querymod.query(activity='TEACH:W-A01-L05')
    assert [a['activityId'] for a in one['activities']] == ['TEACH:W-A01-L05']
    assert one['teacherOnly'] is True and one['readOnly'] is True
    assert one['classroomAdmissionGranted'] is False
with tempfile.TemporaryDirectory(prefix='query-fixture-', dir=Path(__file__).parent) as tmp:
    temp = Path(tmp)
    src = temp / 'source.json'
    src.write_text('{}', encoding='utf-8')
    fixture = {'sourceHashes': {'source.json': digest(src)},
               'activities': [{'activityId': 'fixture', 'day': 2}]}
    table = temp / '分值优先级表.json'
    table.write_text(json.dumps(fixture), encoding='utf-8')
    querymod.HERE = temp
    querymod.ROOT = temp
    assert len(querymod.query(day=2)['activities']) == 1
    for action in ['no_match', 'changed_source', 'missing_source']:
        if action == 'changed_source':
            src.write_text('{"changed":true}', encoding='utf-8')
        elif action == 'missing_source':
            src.unlink()
        try:
            querymod.query(day=3 if action == 'no_match' else 2)
        except ValueError:
            pass
        else:
            raise AssertionError('查询未按预期停止：' + action)
assert all(digest(ROOT / f) == h for f, h in source_hashes.items()), '审查期间教师源实物发生变化；请复跑'
print(json.dumps({
    'passed': True,
    'day4': {'ops': len(ops), 'newTeacherGuides': len(added), 'teacherRounds': 8,
             'actualBindings': list(expected_bindings), 'wholeFilePreservation': True,
             'sourceHashes': source_hashes, 'patchSHA256': digest(patchfile)},
    'priority': {'activities': len(rows), 'dependencyEdges': sum(map(len, outgoing.values())),
                 'rowDataMatchesCurrentSources': True,
                 'wholeQuestionMarkCounts': dict(Counter(str(q['marks']) for q in questions)),
                 'priorities': dict(Counter(a['priority'] for a in rows.values())),
                 'unassignedCourseRowsNeedingCleanup': [aid for aid, row in rows.items()
                                                        if 'null' in row['sampleCoverage']],
                 'sourceHashRefreshRequired': hash_refresh},
    'query': {'boundedDayActivityChecked': not hash_refresh,
              'failsOnChangedOrMissingSource': True,
              'failsOnNoMatchedActivity': True},
}, ensure_ascii=False, indent=2))
