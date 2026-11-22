"""Use the ordinary 831 commands in one disposable Git/SQLite rehearsal."""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from 仓外占用时钟 import clock_runtime

_fixture_spec = importlib.util.spec_from_file_location('scoped_review_fixture', Path(__file__).with_name('仓外审单逐项回读.py'))
_review_fixture = importlib.util.module_from_spec(_fixture_spec)
_fixture_spec.loader.exec_module(_review_fixture)

MATERIAL = 'TEACH:W-A01-L01#R5-FULL-WRITE::clean-task'
SOURCE = '资料/教学备课/第3条隔离题面.json'
WORDS = '以后事务不要说好的'
RESTRICTED = '好的'
OPEN_WORDS = '开始第2天'
OPENING = """【第2天：比较两种方案】

今天要拿下的考试任务
- 从给定条件中找出比较所需的信息。
- 写出两种方案各自的投入。

从题目倒推的主线
先看比较目标，再核对各方案的实际投入。
所以今天按这个顺序学：①列出条件。②写出比较结论。

每部分为什么学
- ①学完能在方案比较题里交出已知条件和比较对象。
- ②学完能在同一道题里交出有条件的比较结论。

今天要交的东西
- 交回两项条件和对应的比较记录。
计划时长：约10分钟
"""
QUESTION = ('请写出第一种方案的实际投入。请写出两种方案的共同限制。'
            '请说明每种方案需要记录的材料。请比较两种方案的用途。'
            '请列出本题中还需要核对的条件。请用一句话概括比较对象。')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return digest(path.read_bytes())


def facts(root):
    paths = ('学习记录', '手机课堂记录')
    return {p.relative_to(root).as_posix(): sha(p)
            for name in paths for p in sorted((root / name).rglob('*')) if p.is_file()}


def protected(root, runtime):
    return {'学习文件': facts(root), '运行账': sha(root / runtime)}


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


class Fixture:
    def __init__(self, source, tmp):
        self.root = tmp / '测试检出'
        self.bare = tmp / '收件日志.git'
        self.db = tmp / '收件.sqlite'
        self.tests = []
        self.bodies = {}
        self.scoped_reviews = {}
        self.preflight = []
        self.requests = set()
        shutil.copytree(source, self.root, ignore=shutil.ignore_patterns('.git', '__pycache__'))
        self.git('init', '--bare', '--quiet', str(self.bare))
        self.git('init', '--quiet')
        self.git('config', 'user.name', '831第3条隔离夹具')
        self.git('config', 'user.email', '831-clause3@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('remote', 'add', 'origin', str(self.bare))
        spec = importlib.util.spec_from_file_location('clause3_gate', self.root / '发送闸门.py')
        self.g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.g)
        with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript('CREATE TABLE delivery(key TEXT PRIMARY KEY, oid TEXT, wire BLOB);'
                               'CREATE TABLE requirement(id TEXT PRIMARY KEY, body BLOB);'
                               'CREATE TABLE review(id TEXT PRIMARY KEY, packet_sha TEXT, report_sha TEXT);')
        self.day = 1
        self.clocks = {}
        self.g.evidence.host_request = self.host
        # 安装权属、原课堂时钟切换和简报校验属于其他条款。这些夹具常量不写运行账或学习档案。
        self.g.verify_capability = lambda _side: None
        self.g.hold_authority = lambda _side: None
        self.g.backtrace_problems = lambda: []
        self.g.token = lambda: '只属于本仓外夹具'
        self.g.runtime = self.runtime
        self.g.receipt_now = lambda: {'pendingCandidates': []}
        self.g.checked_brief_code = lambda _brief, _rt, _receipt, day: f'仓外简报第{day}天'

    def runtime(self):
        if self.day not in self.clocks:
            self.clocks[self.day] = clock_runtime(self.g.class_gate().recovery, self.g.registry(), self.day, 2)
        return self.clocks[self.day]

    def git(self, *args):
        return subprocess.run(['git', '--no-optional-locks', *args], cwd=self.root, check=True,
                              capture_output=True).stdout

    def commit(self, title):
        self.git('add', '-A')
        self.git('commit', '--quiet', '-m', title)

    def entry(self, label, args, ok=True, reason='', save=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.g.main(args)
        text = out.getvalue()
        valid = (code == 0) == ok and reason in text
        if not valid:
            raise AssertionError((label, args, code, text))
        if save:
            self.tests.append({'用例': label, '退出码': code, '输出': text.strip()})
        return text

    def host(self, side, op, payload):
        assert side == 'GPT' and self.root.is_relative_to(self.bare.parent)
        self.requests.add(op)
        g = self.g
        if op == 'verify-user-requirement':
            assert payload['day'] == 1 and payload['words'] == WORDS
            return {'verified': True, 'userMessageId': '仓外学生原话-1', 'original': WORDS,
                    'observedAt': '2026-11-22T10:00:00+08:00', 'boundScopeSHA256': g.evidence.digest(payload['scope'])}
        if op == 'register-requirement-event':
            assert payload['宿主原话号'] == '仓外学生原话-1' and payload['原话'] == WORDS
            tag = '仓外要求-1'
            raw = g.evidence.encoded(payload)
            with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
                conn.execute('INSERT INTO requirement VALUES (?,?)', (tag, raw))
            return {'verified': True, 'eventId': tag, 'boundPayloadSHA256': digest(raw)}
        if op == 'read-requirement-event':
            raw = g.evidence.encoded(payload['event'])
            with contextlib.closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as conn:
                assert conn.execute('SELECT body FROM requirement WHERE id=?', (payload['eventId'],)).fetchone() == (raw,)
            return {'verified': True, 'readOnly': True, 'eventId': payload['eventId'], 'boundPayloadSHA256': digest(raw)}
        if op == 'verify-preparation':
            assert payload['day'] == 2 and len(set(payload['reviewRuns'])) == 2
            return {'verified': True, 'preparedBySide': 'GPT', 'authorRunId': '仓外备课', 'authorPrincipal': '仓外教师',
                    'boundPayloadSHA256': g.evidence.digest(payload), 'preparationId': '仓外备课-'+payload['draftSHA256']}
        if op == 'verify-economics':
            assert not payload['独立复算']['失败']
            body = self.bodies[payload['草稿SHA256']]
            claims = [{'quote': next(line.strip() for line in body.splitlines() if line.strip()),
                       'sourceRef': payload['题源'], 'method': '合成材料登记逐句对照',
                       'result': '合成材料字面一致', 'correct': True}]
            return {'verified': True, 'goldId': '仓外金标准', 'sourceEvidenceId': '仓外题源',
                    'verifierRunId': '仓外金标准独立运行', 'verifierPrincipal': '仓外学科核对者',
                    'independentOfDraftAndReviews': True, 'allClaimsAndConditionsVerified': True,
                    'boundPayloadSHA256': g.evidence.digest(payload), 'claims': claims,
                    'claimSetSHA256': g.evidence.digest(claims)}
        if op == 'verify-review-semantics':
            ref = payload['review']
            packet, report = self.scoped_reviews[ref['reviewId']]
            return _review_fixture.read_test_verdict(g, side, payload, self.host(side,'verify-review',ref), packet, report)
        if op == 'verify-review':
            key = payload['reviewId']
            with contextlib.closing(sqlite3.connect(self.db.as_uri()+'?mode=ro', uri=True)) as conn:
                assert conn.execute('SELECT packet_sha, report_sha FROM review WHERE id=?', (key,)).fetchone() == (
                    payload['packetSHA256'], payload['reportSHA256'])
            return {'independent': True, 'blind': True, 'freshRun': True, 'challengeVerified': True,
                    'runId': key, 'reviewerPrincipal': '仓外主体-'+key, 'authorPrincipals': ['仓外教师'],
                    'delegatorPrincipal': '仓外调度', 'challengeId': '仓外挑战-'+key,
                    'model': payload['model'], 'effort': payload['effort']}
        if op == 'preflight-open':
            assert payload['day'] == 2 and payload['words'] == OPEN_WORDS
            self.preflight.append(payload.copy())
            return {'verified': True, 'userMessageId': '仓外开课口令-2'}
        if op == 'reserve-release':
            return {'verified': True, 'reservationId': '预留'+payload['key'], 'payloadSHA256': g.evidence.digest(payload['wire']),
                    **dict.fromkeys(('noUnapprovedEvents', 'studentContextVerified', 'previousImagesVerified',
                                     'currentStageVerified', 'clockVerified', 'requirementsVerified'), True)}
        if op == 'deliver-release':
            raw = self.git('--git-dir', str(self.bare), 'show', payload['releaseCommit']+':event.json')
            event = json.loads(raw)
            assert event['key'] == payload['key'] and g.evidence.digest(event) == payload['eventSHA256']
            wire = g.evidence.encoded(payload['wire'])
            assert digest(wire) == event['record']['投递SHA256']
            with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
                conn.execute('INSERT INTO delivery VALUES (?,?,?)', (event['key'], payload['releaseCommit'], wire))
            return {'verified': True, 'delivered': True, 'messageId': event['key'], 'payloadSHA256': digest(wire),
                    'noUnapprovedEvents': True, 'displayedAttachments': payload['wire']['attachments']}
        raise AssertionError(f'未约定的仓外宿主操作：{op}')

    def configure_day(self):
        g = self.g
        reg = g.registry()
        material = next(m for m in reg['materials'] if m['materialId'] == MATERIAL)
        activity = next(a for a in reg['activities'] if a['activityId'] == material['activityId'])
        assert activity['day'] == 2 and material['contentType'] == 'netQuestion'
        activity['stages'] = [s for s in activity['stages'] if s['stageId'] == material['stageId']]
        old_day = {a['activityId'] for a in reg['activities'] if a['day'] == 2}
        reg['activities'] = [a for a in reg['activities'] if a['day'] != 2 or a is activity]
        reg['materials'] = [m for m in reg['materials'] if m['activityId'] not in old_day or m is material]
        path = self.root / SOURCE
        put(path, {'studentPrompt': QUESTION})
        material['sourceRefs'] = [{'file': SOURCE, 'jsonPointer': '/studentPrompt', 'sha256': sha(path),
                                   'valueSHA256': g.vsha(QUESTION)}]
        material['sourceProjection'] = ['studentPrompt']
        (self.root / g.OPENING.format(2)).write_text(OPENING, encoding='utf-8')
        put(self.root / g.REGISTRY, reg)
        pool = [dict(id=f'B{i}', 片段=f'这一段含错处。题面第{i}行。', 坏=True, 锚点长度=2,
                     锚点指纹=digest('错处'.encode()), 针对条文='F01') for i in range(20)]
        pool += [dict(id=f'G{i}', 片段=f'明示的隔离正常片段第{i}行。', 坏=False) for i in range(4)]
        put(g.ADD / '考核池.json', {'items': pool})
        self.commit('隔离日2最小登记和测试考核基线')

    def sign(self, draft, edition):
        g = self.g
        for slot in (1, 2):
            packet = json.loads(self.entry('审查包', ['审查包', g.rel(draft), '--序号', str(slot)], save=False))
            assert all(not q['id'].startswith('Q-R-REQ') for q in packet['逐项'])
            self.bodies[packet['草稿SHA256']] = packet['正文']
            used, assessed = set(), {}
            for q in packet['逐项']:
                if q['可不适用']:
                    assessed[q['id']] = {'判': '不适用', '理由': '隔离题面未出现该问所列的其他情形'}
                    continue
                parts = g.review_anchor(packet, q)
                candidates = [line.strip() for part in parts for line in re.split(r'(?<=[。！？；])|\n', part)]
                quote = next((x for x in candidates if x and g.norm_space(x) not in used
                              and any(g.clause_aligned(x, part) for part in parts)), None)
                assert quote, (draft.name, q['id'], q['锚节'])
                used.add(g.norm_space(quote))
                assessed[q['id']] = {'判':'过','引用':quote,'依据':'隔离材料实际送审范围的逐字条件'}
            checks = {row['id']: {'判':'过','依据':f"隔离逐处核对{row['id']}原处为{row['tokens'][0]}"}
                      for row in packet['逐处']}
            canaries = {x['id']: ({'判': '不过', '错处原文': '错处', '违反条文': ['F01'],
                                   '逐条说明': {'F01': '实际这句错处违反对应条文'}}
                                  if x['id'].startswith('B') else {'判':'过'}) for x in packet['考核']}
            key = f'{edition}-{draft.stem}-{slot}'
            report = dict(写稿人=packet['写稿人'], 审查者='仓外核人'+key, 审查端='GPT', 审查序号=slot, 独立方式='独立会话',
                          草稿SHA256=packet['草稿SHA256'], 考核池长度=packet['考核池长度'], 考核池前缀SHA256=packet['考核池前缀SHA256'],
                          模型='仓外测试', 强度='仓外测试', 宿主审查号=key, 逐项=assessed, 逐处=checks, 结论='通过', 考核=canaries)
            self.scoped_reviews[key] = (packet,report)
            problems = g.validate_review(report, packet, 'GPT')
            assert not problems, (draft.name, problems)
            put(draft.with_name(draft.stem + '.审查-' + key + '.json'), report)
            with contextlib.closing(sqlite3.connect(self.db)) as conn, conn:
                conn.execute('INSERT INTO review VALUES (?,?,?)', (key, g.evidence.digest(packet), g.evidence.digest(report)))

    def lesson_state(self, day, state):
        self.day = day
        session = self.g.load_session(day)
        session.update(state=state, side='GPT', segments=[{'端':'GPT'}])
        self.g.save_session(session)

    def transaction(self, day, body, name):
        path = self.g.SESS / '草稿' / f'第{day:02d}天' / (name+'.md')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('---\n类型：事务\n写稿人：隔离教师\n---\n'+body, encoding='utf-8')
        return self.g.rel(path)


def verify(source, formal, temp):
    sandbox = Fixture(source, temp)
    g, root = sandbox.g, sandbox.root
    before = protected(root, g.RUNTIME)
    outside = {str(path): protected(path, g.RUNTIME) for path in (source, formal) if path}
    source_paths = (g.REGISTRY, g.OPENING.format(2), g.CLASS_GATE)
    outside_materials = {repo: {name: sha(Path(repo) / name) for name in source_paths} for repo in outside}
    sandbox.configure_day()
    folder = g.PREP / '第02天'
    manifest = folder / '封存清单.json'
    sandbox.entry('真实逐日备课入口组装两条', ['备课', '2'], reason='共2份')
    drafts = sorted(folder.glob('*.md'))
    assert len(drafts) == 2
    for draft in drafts:
        sandbox.sign(draft, '原审')
    sandbox.entry('课前完成初版封存', ['封存', '2'], reason='封存 2 条')
    sandbox.commit('仓外初版封存及四份原审')
    old_seal = json.loads(manifest.read_bytes())
    old_reviews = {g.ROOT / r['file']: r['sha256'] for row in old_seal['items'] for r in row['审查']}
    old_asset = (root / SOURCE).read_bytes()
    sandbox.lesson_state(1, 'open')
    first = sandbox.transaction(1, RESTRICTED+'。', '原规则')
    good = sandbox.transaction(1, '收到。', '不受课件影响')
    sandbox.entry('最初规则下真实核对并交付第一条', ['核', first], reason='第1天·第1条')
    sandbox.entry('用户逐字原话只登记到事务范围', ['新要求', WORDS, '--类型', '事务', '--禁用', RESTRICTED], reason='下一条起生效')
    sandbox.entry('下一条违反新要求被拒', ['核', first], ok=False, reason='F22')
    active = g.active_requirements()
    assert len(active) == 1 and active[0]['类型'] == ['事务'] and active[0]['起始编号'] == 2
    first_asset = old_asset.decode('utf-8')
    edited = first_asset.replace('第一种', '第二种', 1)
    assert len(first_asset) == len(edited) and sum(a != b for a, b in zip(first_asset, edited)) == 1
    (root / SOURCE).write_bytes(edited.encode('utf-8'))
    sandbox.entry('课程中改了次日来源，合法独立事务仍正常交付', ['核', good], reason='第1天·第2条')

    sandbox.lesson_state(1, 'closed')
    sandbox.entry('课外按正常入口确认课中原话和执行落点', ['确认对照', active[0]['id'], '--检查','F22','--确认人','仓外维护夹具'], reason='已确认课堂要求')
    sandbox.git('add', '--', g.rel(g.session_path(1)), g.rel(g.ADD/'课中新要求.json'), g.rel(g.ADD/'对照确认.json'))
    sandbox.git('commit', '--quiet', '-m', '仓外测试宿主持久保存第一天会话和新要求')
    sandbox.day = 2
    assert not sandbox.preflight
    sandbox.entry('次日旧封存因权威来源改一字拒绝开课', ['开课','--原话',OPEN_WORDS,'--端','GPT'],
                  ok=False, reason='需重审')
    assert not sandbox.preflight
    updated_reg = g.registry()
    updated_material = next(m for m in updated_reg['materials'] if m['materialId'] == MATERIAL)
    updated_ref = updated_material['sourceRefs'][0]
    updated_ref['sha256'] = sha(root / SOURCE)
    updated_ref['valueSHA256'] = g.vsha(json.loads(edited)['studentPrompt'])
    put(root / g.REGISTRY, updated_reg)
    sandbox.entry('次日先按新来源备课', ['备课', '2'], reason='更新1份')
    sandbox.entry('未给两份新签时重封被拒', ['封存', '2'], ok=False, reason='需要 2')
    net = next(p for p in folder.glob('*.md') if '净题' in p.name)
    sandbox.sign(net, '重审')
    sandbox.entry('本次受影响材料重新两审，整日重封恢复', ['封存', '2'], reason='封存 2 条')
    new_seal = json.loads(manifest.read_bytes())
    assert old_seal['items'][0]['审查'] == new_seal['items'][0]['审查']
    assert old_seal['items'][1]['来源SHA256'] != new_seal['items'][1]['来源SHA256']
    assert len(new_seal['items'][1]['历史审单']) == 2
    assert all(sha(path) == expected for path, expected in old_reviews.items())
    sandbox.commit('仓外重封保留全部历史审单')
    sandbox.entry('重封提交后次日开课前检恢复', ['开课','--原话',OPEN_WORDS,'--端','GPT'], reason='前检通过')
    assert len(sandbox.preflight) == 1

    sandbox.lesson_state(2, 'open')
    forbidden = sandbox.transaction(2, RESTRICTED+'。', '次日违反')
    allowed = sandbox.transaction(2, '收到。', '次日合规')
    sandbox.entry('次日仍拒绝违反前日要求的普通事务', ['核', forbidden], ok=False, reason='F22')
    sandbox.entry('次日满足前日要求的事务可交付', ['核', allowed], reason='第2天·第1条')
    with contextlib.closing(sqlite3.connect(sandbox.db.as_uri()+'?mode=ro', uri=True)) as conn:
        deliveries = conn.execute('SELECT key, oid, wire FROM delivery ORDER BY rowid').fetchall()
        stored = json.loads(conn.execute('SELECT body FROM requirement').fetchone()[0])
    _, log = g.evidence.Ledger(root).read()
    assert [x[0] for x in deliveries] == ['release:1:1', 'release:1:2', 'release:2:1']
    for (key, oid, wire), event in zip(deliveries, log, strict=True):
        assert key == event['key'] and digest(wire) == event['record']['投递SHA256']
        assert json.loads(sandbox.git('--git-dir', str(sandbox.bare), 'show', oid+':event.json')) == event
    assert stored['原话'] == WORDS and stored['类型'] == ['事务'] and stored['起始编号'] == 2
    prefixes = [event['record']['放行前']['requirementsCount'] for event in log]
    assert prefixes == [0, 1, 1]
    assert protected(root, g.RUNTIME) == before
    assert all(protected(Path(path), g.RUNTIME) == state for path, state in outside.items())
    assert all(sha(Path(repo) / name) == value for repo, hashes in outside_materials.items() for name, value in hashes.items())
    return {'条款': 3, '范围': '仓外正常程序入口、同一临时裸Git与可独立只读的SQLite。宿主、授权、课堂时钟和简报是隔离夹具。',
            '候选程序SHA256': sha(root / '发送闸门.py'), '用例': sandbox.tests,
            '需求原话作用域': stored['类型'], '生效放行': stored['起始编号'], '投递前缀长度': prefixes,
            '三条投递的SQLite正文与Git日志逐字节一致': True,
            '旧审单保持': len(old_reviews), '受影响稿两次新签': len(new_seal['items'][1]['审查']),
            '开课前检次数': len(sandbox.preflight), '学习文件字节一致数量': len(before['学习文件']),
            '运行账SHA256': before['运行账'], '仓外源核验根数量': len(outside),
            '副本外源及准入核验文件数': sum(len(group) for group in outside_materials.values()), '正式远端写入': 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('候选库', type=Path)
    parser.add_argument('--正式库', type=Path)
    args = parser.parse_args()
    os.environ['GIT_ALLOW_PROTOCOL'] = 'file'
    os.environ['GIT_OPTIONAL_LOCKS'] = '0'
    source = args.候选库.resolve(strict=True)
    formal = args.正式库.resolve(strict=True) if args.正式库 else None
    with tempfile.TemporaryDirectory(prefix='831-clause3-') as tmp:
        result = verify(source, formal, Path(tmp))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
