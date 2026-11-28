"""在独立临时 Git 库中重放正式格式。服务器时间来自固定夹具，所有 SQLite 文件使用宿主实际建表入口。"""
from contextlib import closing, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(HERE.parent / '本地宿主')]
import 核验 as verifier
import 受控收件 as receiver
import 本地输入服务 as provider

AT = '2026-11-28T15:00:00+00:00'
K = 'release:1:1'
SESSION = verifier.SESSIONS + '第01天.json'
QUOTES = ['第一句确定性测试。', '第二句确定性测试。', '第三句确定性测试。']
REPO, BRANCH = 'fixture/831', 'candidate/verify'
REF = 'refs/heads/' + BRANCH
PUBLISHED = 'c282103fad9673d5ff29f99681dc77cad24c9d45'


class GitHubReply(io.BytesIO):
    def __init__(self, data, next_url=None):
        super().__init__(data if isinstance(data, bytes) else verifier.encoded(data))
        self.headers = {'Link': f'<{next_url}>; rel="next"'} if next_url else {}


def teaching_gate():
    spec = importlib.util.spec_from_file_location('cold_fixture_gate', ROOT / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


class Verification(unittest.TestCase):
    def git(self, *args, data=None):
        return subprocess.run(['git', '-C', str(self.root), *args], input=data, capture_output=True, check=True).stdout.decode().strip()

    def store(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(value if isinstance(value, bytes) else verifier.encoded(value))
        return target

    def tree(self, *parents):
        self.git('add', '-A')
        args = ['commit-tree', self.git('write-tree')]
        for parent in parents:
            args.extend(('-p', parent))
        return self.git(*args, '-m', 'fixture')

    def log(self, event, parent=None):
        oid = self.git('hash-object', '-w', '--stdin', data=verifier.encoded(event))
        tree = self.git('mktree', data=f'100644 blob {oid}\tevent.json\n'.encode())
        head = self.git('commit-tree', tree, *(['-p', parent] if parent else []), '-m', 'fixture')
        self.git('update-ref', 'refs/remotes/origin/' + verifier.LOG, head)
        self.times[head] = AT
        self.edges[head] = (parent or verifier.ZERO) + head
        return head

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'fixture')
        self.git('config', 'user.email', 'fixture@localhost')
        for path in verifier.PROTECTED:
            self.store(path, (ROOT / path).read_bytes())
        self.base = self.tree()
        self.config = {'受保护': dict(verifier.PROTECTED), '已复核程序提交': self.base}
        self.store(verifier.CONFIG, self.config)
        self.base = self.tree(self.base)
        self.times, self.edges = {}, {}
        self.real_push_times = verifier.push_times
        self.time_api = self.enterContext(patch.object(verifier, 'push_times', side_effect=self.fixture_times))
        self.wire = dict(text='登记\n\n✅ 第1天·第1条', attachments=[])
        self.record = dict(day=1, M=1, at=AT, 类型='事务', 端='GPT', 阶段='', 审查=[], 宿主预留='local-res-fixture',
                           正文SHA256=verifier.sha('登记'.encode()), 投递SHA256=verifier.sha(verifier.encoded(self.wire)))
        self.event = dict(schema=1, kind='release', key=K, record=self.record, body='登记')
        self.receipt = dict(delivered=True, noUnapprovedEvents=True, messageId='test-receiver-' + K,
                            payloadSHA256=self.record['投递SHA256'], displayedAttachments=[], environment='受控Chromium',
                            readbackScreenshotSHA256='4' * 64)
        self.session = dict(day=1, releases=[self.record], 投递回执=[self.receipt])
        self.host = self.root / verifier.HOST / 'GPT'
        self.db = self.host / '收件.sqlite3'
        self.inputs = self.host / '本地输入服务.sqlite3'

    def fixture_times(self, repo, branch, prior):
        times = dict(prior['首推边'])
        for oid, at in self.times.items():
            verifier.earliest(times, self.edges[oid], at)
        return dict(prior, 首推边=times)

    def verify(self, commit, *, bad=None, last=None, before=None):
        result = verifier.verify(self.root, 'fixture', self.config, last, commit, before=before)
        if bad is None:
            self.assertTrue(result['通过'], result['问题'])
        else:
            self.assertFalse(result['通过'])
            self.assertIn(bad, str(result['问题']))
        return result

    def init_host(self):
        self.host.mkdir(parents=True)
        receiver.prepare(self.db)
        with closing(sqlite3.connect(self.inputs)) as con:
            con.executescript(provider.SCHEMA)

    def write_delivery(self, head, *, pending=False):
        wire = verifier.encoded(self.wire)
        identity = dict(key=K, side='GPT', releaseCommit=head, remoteRef='refs/heads/' + verifier.LOG,
                        eventSHA256=verifier.sha(verifier.encoded(self.event)), reservation=self.record['宿主预留'],
                        payloadSHA256=self.record['投递SHA256'])
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('insert into reservation values(?,?,?)', (K, identity['reservation'], wire))
            con.execute('insert into delivery values(?,?,?,?,?)',
                        (K, verifier.encoded(identity), wire, AT, None if pending else verifier.encoded(self.receipt)))

    def test_empty_and_protection(self):
        self.verify(self.base)
        self.time_api.assert_not_called()
        for path in verifier.PROTECTED:
            with self.subTest(path=path):
                self.config['受保护'].pop(path)
                self.verify(self.base, bad='配置')
                self.config['受保护'][path] = '0' * 64
                self.verify(self.base, bad='配置')
                self.config['受保护'][path] = verifier.PROTECTED[path]
        self.store(next(iter(verifier.PROTECTED)), b'changed')
        self.verify(self.tree(self.base), bad='字节改变')

    def test_pending_coverage(self):
        files = ('发送闸门/图片边距.py', '发送闸门/逐日备课.py', '发送闸门/本地宿主/新增.py',
                 '发送闸门/外部校验/核验配置.json', '.github/workflows/verify-831.yml')
        self.config['说明'] = '新增说明'
        for name in files:
            self.store(name, self.config if name == verifier.CONFIG else b'example')
        # 已复核基准还早于配置文件首次加入，全部程序差异应列出。
        result = self.verify(self.tree(self.base))
        self.assertEqual(set(result['待另一端复核']), set(files))

    def test_server_evidence(self):
        self.store(SESSION, self.session)
        rev = self.tree(self.base)
        self.verify(rev, bad='已保存放行与日志不一致')
        head = self.log(self.event)
        self.verify(self.base)  # 日志领先，尚未保存
        self.times.clear()
        self.verify(self.base, bad='服务器推送时间')
        self.times[head] = '2026-11-28T14:59:00Z'
        self.verify(self.base, bad='晚于')
        self.time_api.side_effect = OSError('server unavailable')
        self.verify(self.base, bad='server unavailable')

    def test_saved_missing_db_and_wrong_session(self):
        self.log(self.event)
        self.store(SESSION, self.session)
        self.verify(self.tree(self.base), bad='缺正式宿主库或投递')
        self.store(SESSION, dict(self.session, releases=[dict(self.record, 端='Claude')]))
        self.verify(self.tree(self.base), bad='已保存放行与日志不一致')

    def test_terminal_receipt(self):
        head = self.log(self.event)
        self.init_host()
        self.write_delivery(head, pending=True)
        before = self.tree(self.base)
        self.verify(before)
        self.store(SESSION, self.session)
        self.verify(self.tree(before), bad='缺最终投递回执')
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('update delivery set receipt=?', (verifier.encoded(self.receipt),))
        done = self.tree(before)
        self.verify(done)
        self.time_api.assert_called()
        self.store(SESSION, dict(self.session, 投递回执=[dict(self.receipt, messageId='other')]))
        self.verify(self.tree(done), bad='删改已保存的会话放行或回执')
        self.store(SESSION, self.session)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('update delivery set receipt=NULL')
        self.verify(self.tree(done), bad='历史行被修改')

    def test_takeover_and_foreign_receipt(self):
        head = self.log(self.event)
        self.init_host()
        self.write_delivery(head)
        proof = dict(recoveredAt=AT, messageId=self.receipt['messageId'], payloadSHA256=self.receipt['payloadSHA256'])
        recovered = dict(self.session, 投递回执=[], 接管回执=[dict(record=1, 宿主回执=proof)])
        self.store(SESSION, recovered)
        self.verify(self.tree(self.base))
        proof['messageId'] = 'other'
        self.store(SESSION, recovered)
        self.verify(self.tree(self.base), bad='接管回执与实际收件不符')
        recovered['投递回执'] = [self.receipt]
        self.store(SESSION, recovered)
        self.verify(self.tree(self.base), bad='回执数量不同')

    def test_committed_config_and_ledger_reference(self):
        (self.root / verifier.CONFIG).unlink()
        self.verify(self.tree(self.base), bad='配置')
        self.store(verifier.CONFIG, self.config)
        self.init_host()
        head = self.log(self.event)
        self.write_delivery(head)
        self.git('update-ref', '-d', 'refs/remotes/origin/' + verifier.LOG)
        self.verify(self.tree(self.base), bad='实际投递缺原放行日志')

    def test_wrong_delivery_key_and_side(self):
        self.log(self.event)
        self.init_host()
        self.write_delivery('0' * 40)
        self.verify(self.tree(self.base), bad='绑定原日志提交')
        self.db.rename(self.host.parent / 'wrong.sqlite3')
        self.host.rename(self.host.parent / 'Claude')
        (self.host.parent / 'wrong.sqlite3').rename(self.host.parent / 'Claude/收件.sqlite3')
        self.verify(self.tree(self.base), bad='预约与日志不一致')

    def test_appended_db_rows_and_lost_rows(self):
        self.init_host()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('insert into student values(?,?,?)', ('student-one', AT, b'one'))
        with closing(sqlite3.connect(self.inputs)) as con, con:
            con.execute('insert into review_number values(?,?,?,?,?,?,?,?,NULL)', ('id','p','draft','r','m','e','a',AT))
        before = self.tree(self.base)
        self.verify(before)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('insert into student values(?,?,?)', ('student-two', AT, b'two'))
        with closing(sqlite3.connect(self.inputs)) as con, con:
            con.execute('update review_number set used=?', ('c' * 64,))
        after = self.tree(before)
        self.verify(after)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("delete from student where id='student-one'")
        self.verify(self.tree(after), bad='旧行被删')
        self.db.unlink()
        self.verify(self.tree(after), bad='宿主库被删除')

    def test_all_parent_edges_reject_intermediate_loss_and_restore(self):
        self.init_host()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('DROP TABLE IF EXISTS reservation_rollback')
            con.execute('INSERT INTO student VALUES (?,?,?)', ('student-one', AT, b'one'))
        before = self.tree(self.base)
        previous = self.verify(before, before=self.base)
        raw = self.db.read_bytes()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('CREATE TABLE reservation_rollback(key TEXT PRIMARY KEY, student_id TEXT UNIQUE NOT NULL, proof BLOB NOT NULL)')
            con.execute('INSERT INTO student VALUES (?,?,?)', ('student-two', AT, b'two'))
        after = self.tree(before)
        self.verify(after, last=previous, before=before)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("DELETE FROM student WHERE id='student-one'")
        hidden_loss = self.tree(after)
        self.store('ordinary.txt', b'next push')
        self.verify(self.tree(hidden_loss), bad='旧行被删', last=previous, before=hidden_loss)
        self.verify(self.tree(hidden_loss), bad='旧行被删', before=hidden_loss)
        self.store(verifier.HOST + 'GPT/收件.sqlite3', raw)
        merged = self.tree(before, hidden_loss)
        self.verify(merged, bad='旧行被删', last=previous, before=before)
        self.verify(self.tree(before), bad='本次推送前', last=previous, before=hidden_loss)

    def test_final_receipt_requires_original_blob_encoding(self):
        head = self.log(self.event)
        self.init_host()
        self.write_delivery(head, pending=True)
        before = self.tree(self.base)
        self.store(SESSION, self.session)
        same_values = json.dumps(self.receipt, ensure_ascii=True, indent=1).encode()
        for value in (same_values, verifier.encoded(self.receipt).decode()):
            self.assertEqual(json.loads(value), self.receipt)
            with closing(sqlite3.connect(self.db)) as con, con:
                con.execute('UPDATE delivery SET receipt=?', (value,))
            self.verify(self.tree(before), bad='规范 BLOB 原字节')
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('UPDATE delivery SET receipt=?', (receiver.encoded(self.receipt),))
        self.verify(self.tree(before))

    def test_1001st_github_activity_supplies_original_server_time(self):
        target = self.log(self.event)
        ref = 'refs/heads/' + verifier.LOG
        legitimate = dict(id=1, ref=ref, before=verifier.ZERO, after=target, timestamp=AT, activity_type='branch_creation')
        decoy = dict(legitimate, activity_type='force_push')
        payload = [decoy] * 1000 + [legitimate]
        calls = []

        def response(_repo, path):
            cursor = path.split('before=')[-1] if 'before=' in path else '0'
            page = int(cursor)
            calls.append(page)
            next_url = f'https://api.github.com/repositories/1/activity?before={page + 1}' if page < 10 else None
            return GitHubReply(payload[page * 100:(page + 1) * 100], next_url=next_url)

        with patch.object(verifier, 'github_response', side_effect=response), \
             patch.object(verifier, 'push_times', self.real_push_times):
            self.assertEqual(self.verify(self.base)['日志推送时间'], {target: AT})
        self.assertEqual(calls, list(range(11)))

    def test_first_push_survives_deletion_and_recreation_across_pages(self):
        head = self.log(self.event)
        row = dict(ref='refs/heads/' + verifier.LOG, before=verifier.ZERO, after=head, activity_type='branch_creation')
        earlier = '2026-11-28T14:59:00Z'
        late = '2026-11-28T15:01:00Z'
        recreated = dict(row, id=3, timestamp=late)
        deleted = dict(row, id=2, before=head, after=verifier.ZERO, activity_type='branch_deletion', timestamp=AT)
        first = dict(row, id=1, timestamp=earlier)
        more = 'https://api.github.com/repositories/1/activity?before=second'
        with patch.object(verifier, 'github_response', side_effect=[
            GitHubReply([recreated, deleted], next_url=more), GitHubReply([first]),
        ]) as api, patch.object(verifier, 'push_times', self.real_push_times):
            result = self.verify(self.base, bad='放行晚于 GitHub 推送')
        self.assertEqual(result['日志活动前像']['首推边'], {self.edges[head]: earlier})
        self.assertEqual(api.call_args_list[1].args, ('fixture', more))

    def test_incremental_activity_requires_exact_checked_anchor(self):
        first = self.log(self.event)
        ref = 'refs/heads/' + verifier.LOG
        anchor = dict(id=1, ref=ref, before=verifier.ZERO, after=first, activity_type='branch_creation', timestamp=AT)
        with patch.object(verifier, 'github_response', return_value=GitHubReply([anchor])), \
             patch.object(verifier, 'push_times', self.real_push_times):
            prior = self.verify(self.base)
        second = self.log(dict(self.event, key='release:1:2', record=dict(self.record, M=2)), first)
        later = '2026-11-28T15:01:00Z'
        newest = dict(anchor, id=3, before=first, after=second, activity_type='push', timestamp=later)
        recreated = dict(anchor, id=2, timestamp=later)
        more = 'https://api.github.com/repositories/1/activity?before=anchor'
        unused = 'https://api.github.com/repositories/1/activity?before=old'
        with patch.object(verifier, 'github_response', side_effect=[
            GitHubReply([newest, recreated], next_url=more), GitHubReply([anchor], next_url=unused),
        ]) as api, patch.object(verifier, 'push_times', self.real_push_times):
            result = self.verify(self.base, last=prior)
        self.assertEqual(api.call_count, 2)
        self.assertEqual(api.call_args_list[1].args, ('fixture', more))
        self.assertEqual(result['日志推送时间'], {first: AT, second: later})
        self.assertEqual(result['日志活动前像']['活动锚'][0], 3)

    def test_checked_activity_retains_earlier_edge_outside_current_head(self):
        log_ref = 'refs/remotes/origin/' + verifier.LOG
        first_event = dict(self.event, record=dict(self.record, at='2026-11-28T14:58:00Z'))
        first = self.log(first_event)
        second = self.log(dict(self.event, key='release:1:2', record=dict(self.record, M=2)), first)
        created = dict(id=1, ref='refs/heads/' + verifier.LOG, before=verifier.ZERO, after=first,
                       activity_type='branch_creation', timestamp=first_event['record']['at'])
        pushed = dict(created, id=2, before=first, after=second, activity_type='push', timestamp='2026-11-28T14:59:00Z')
        self.git('update-ref', log_ref, first)
        with patch.object(verifier, 'github_response', return_value=GitHubReply([pushed, created])), \
             patch.object(verifier, 'push_times', self.real_push_times):
            prior = self.verify(self.base)
        self.assertEqual(prior['日志推送时间'], {first: created['timestamp']})
        self.assertEqual(prior['日志活动前像']['首推边'][self.edges[second]], pushed['timestamp'])
        self.git('update-ref', log_ref, second)
        self.times[second] = '2026-11-28T15:01:00Z'
        self.verify(self.base, last=prior, bad='放行晚于 GitHub 推送')
        self.time_api.assert_not_called()

    def action_tree(self, parent, label, *, legacy=False):
        for path in (verifier.WORKFLOW, verifier.VERIFIER):
            data = (verifier.git(ROOT, 'show', f'{PUBLISHED}:{path}', binary=True) if legacy
                    else (ROOT / path).read_bytes())
            self.store(path, data)
        self.store('label.txt', label.encode())
        return self.tree(parent)

    def action_run(self, number, target, **changes):
        identity = dict(id=100 + number, workflow_id=831, head_branch=BRANCH, head_sha=target,
                        run_number=number, run_attempt=1, event='push', path=verifier.WORKFLOW + '@' + REF,
                        head_repository={'full_name': REPO}, status='completed', conclusion='success')
        return dict(identity, **changes)

    def action(self, current, before, pages=((),), *, archives=None, attempts=None):
        archives, attempts = archives or {}, attempts or {}
        requested = []
        current_id, target = current['id'], current['head_sha']

        def response(full_name, path):
            self.assertEqual(full_name, REPO)
            parts = urlsplit(path)
            query = parse_qs(parts.query)
            route = parts.path.removeprefix('/repos/' + REPO + '/')
            if route == 'actions/workflows/831/runs':
                self.assertNotIn('status', query)
                self.assertNotIn('branch', query)
                page = int(query.get('page', ['1'])[0])
                following = (f'https://api.github.com/repos/{REPO}/{route}?per_page=100&page={page + 1}'
                             if page < len(pages) else None)
                return GitHubReply({'workflow_runs': pages[page - 1]}, next_url=following)
            if route == f'actions/runs/{current_id}':
                return GitHubReply(current)
            if route.startswith('actions/runs/') and '/attempts/' in route:
                _, _, run_id, _, attempt = route.split('/')
                return GitHubReply(attempts[int(run_id), int(attempt)])
            if route.startswith('actions/runs/') and route.endswith('/artifacts'):
                run_id = int(route.split('/')[2])
                name = query['name'][0]
                attempt = int(name.split('-')[2]) if name.count('-') == 2 else 1
                requested.append((run_id, attempt))
                if (run_id, attempt) not in archives:
                    return GitHubReply({'artifacts': []})
                return GitHubReply({'artifacts': [dict(id=run_id * 100 + attempt, name=name,
                                                      expired=archives[run_id, attempt] is None)]})
            if route.startswith('actions/artifacts/') and route.endswith('/zip'):
                run, attempt = divmod(int(route.split('/')[2]), 100)
                data = archives[run, attempt]
                binary = io.BytesIO()
                with zipfile.ZipFile(binary, 'w') as archive:
                    archive.writestr('最新.json', verifier.encoded(data))
                    archive.writestr(data['目标提交'] + '.json', verifier.encoded(data))
                return GitHubReply(binary.getvalue())
            self.fail(f'未考虑的 GitHub 查询：{path}')

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output / '最新.json').write_text('无可信来源', encoding='utf-8')
            event = output / 'event.json'
            event.write_bytes(verifier.encoded(dict(ref=REF, before=before, after=target, deleted=False,
                                                    repository={'full_name': REPO})))
            args = ['核验.py', '--目标', str(self.root), '--提交', target, '--结果目录', str(output),
                    '--配置', str(self.root / verifier.CONFIG), '--仓库', REPO]
            env = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='push', GITHUB_EVENT_PATH=str(event), GITHUB_REF=REF,
                       GITHUB_SHA=target, RUN_ID=str(current_id), GITHUB_RUN_NUMBER=str(current['run_number']),
                       GITHUB_RUN_ATTEMPT=str(current['run_attempt']))
            with patch.dict(os.environ, env), patch.object(sys, 'argv', args), redirect_stdout(io.StringIO()), \
                 patch.object(verifier, 'github_response', side_effect=response):
                status = verifier.main()
            return status, json.loads((output / '最新.json').read_bytes()), requested

    def test_actions_cli_carries_forward_verified_independent_log(self):
        empty = self.action_tree(self.base, 'empty')
        first = self.action_run(1, empty)
        status, one, _ = self.action(first, verifier.ZERO, ([first],))
        self.assertEqual((status, one['通过'], one['日志推送时间']), (0, True, {}))
        head = self.log(self.event)
        observed = self.action_tree(empty, 'observed')
        second = self.action_run(2, observed)
        status, two, _ = self.action(second, empty, ([first],), archives={(101, 1): one})
        self.assertEqual((status, two['日志头'], two['日志推送时间']), (0, head, {head: AT}))
        self.time_api.assert_called_once_with(REPO, verifier.LOG, one['日志活动前像'])

        event = dict(self.event, key='release:1:2', record=dict(self.record, M=2))
        new_head = self.log(event, head)
        del self.times[head]  # 更早的活动已不可重取。
        appended = self.action_tree(observed, 'appended')
        third = self.action_run(3, appended)
        status, three, requested = self.action(third, observed, ([second, first],), archives={(102, 1): two})
        self.assertEqual((status, three['日志推送时间'], requested), (0, {head: AT, new_head: AT}, [(102, 1)]))
        self.time_api.assert_called_with(REPO, verifier.LOG, two['日志活动前像'])

        self.git('update-ref', 'refs/remotes/origin/' + verifier.LOG, head)
        fourth = self.action_run(4, self.action_tree(appended, 'latest'))
        status, result, _ = self.action(fourth, appended, ([third],), archives={(103, 1): three})
        self.assertEqual(status, 1)
        self.assertIn('日志删除或改写了已核过的历史', str(result['问题']))
        status, result, _ = self.action(fourth, appended, ([third],), archives={(103, 1): dict(three, 运行='777')})
        self.assertEqual(status, 1)
        self.assertIn('未绑定同一真实运行', str(result['问题']))

    def test_parallel_successes_cover_both_completion_orders(self):
        legacy = self.action_tree(self.base, 'legacy', legacy=True)
        observed = self.action_tree(legacy, 'earlier push')
        empty = self.action_tree(observed, 'later push')
        merged = self.action_tree(empty, 'merge observations')
        later = self.action_tree(merged, 'after sufficient coverage')
        old, two, three, four, five = [self.action_run(n, oid) for n, oid in
                                     enumerate((legacy, observed, empty, merged, later), 1)]
        old_result = dict(目标提交=legacy, 运行='101', 日志头=None, 通过=True, 问题=[])
        old_archive = {(101, 1): old_result}
        log_ref = 'refs/remotes/origin/' + verifier.LOG
        for weaker_first in (True, False):
            with self.subTest(weaker_first=weaker_first):
                self.git('update-ref', '-d', log_ref)
                if weaker_first:
                    status, weak, _ = self.action(three, observed, ([old],), archives=old_archive)
                    self.assertEqual((status, weak['日志头']), (0, None))
                head = self.log(self.event)
                status, strong, _ = self.action(two, legacy, ([three, old],),
                                                archives={**old_archive, (103, 1): weak} if weaker_first else old_archive)
                self.assertEqual((status, strong['日志头']), (0, head))
                self.git('update-ref', '-d', log_ref)
                if not weaker_first:
                    # #3 已读到 #2 仍在运行的列表，检查结果可以在 #2 完成后才上传。
                    unfinished = dict(two, status='in_progress', conclusion=None)
                    status, weak, _ = self.action(three, observed, ([unfinished, old],), archives=old_archive)
                    self.assertEqual((status, weak['日志头']), (0, None))
                candidates = ([three], [two, old])
                archives = {**old_archive, (102, 1): strong, (103, 1): weak}
                status, result, requested = self.action(four, empty, candidates, archives=archives)
                self.assertEqual((status, requested), (1, [(103, 1), (102, 1)]))
                self.assertIn('日志删除或改写', str(result['问题']))

                self.git('update-ref', log_ref, head)
                new_head = self.log(dict(self.event, key='release:1:2', record=dict(self.record, M=2)), head)
                status, combined, requested = self.action(four, empty, candidates, archives=archives)
                self.assertEqual((status, requested, combined['日志头'], combined['已承接成功运行']),
                                 (0, [(103, 1), (102, 1)], new_head, [[101, 1], [102, 1], [103, 1]]))
                status, successor, requested = self.action(five, merged, ([four, three, two, old],),
                                                           archives={(104, 1): combined, (102, 1): None})
                self.assertEqual((status, requested, successor['日志推送时间']),
                                 (0, [(104, 1)], {head: AT, new_head: AT}))

    def test_uncovered_expired_foreign_and_legacy_observations(self):
        legacy = self.action_tree(self.base, 'legacy', legacy=True)
        old = self.action_run(1, legacy)
        a = self.action_tree(legacy, 'a')
        two = self.action_run(2, a)
        current = self.action_run(3, self.action_tree(a, 'b'))
        head = self.log(self.event)
        original = dict(目标提交=legacy, 运行='101', 日志头=head, 通过=True, 问题=[])
        old_archive = {(101, 1): original}
        status, observed, _ = self.action(two, legacy, ([old],), archives=old_archive)
        self.assertEqual((status, observed['日志头']), (0, head))
        self.git('update-ref', '-d', 'refs/remotes/origin/' + verifier.LOG)
        for candidates, archives, reason in (
            (([two, old],), {**old_archive, (102, 1): None}, '归档缺失、过期或重复'),
            (([dict(two, head_repository={'full_name': 'other/831'}), old],),
             {**old_archive, (102, 1): observed}, '核验运行身份不符'),
            (([old],), old_archive, '日志删除或改写'),
        ):
            with self.subTest(reason=reason):
                status, failed, _ = self.action(current, a, candidates, archives=archives)
                self.assertEqual(status, 1)
                self.assertIn(reason, str(failed['问题']))

    def test_parallel_time_minimum_and_success_before_failed_retry(self):
        a = self.action_tree(self.base, 'a')
        b = self.action_tree(a, 'b')
        c = self.action_tree(b, 'c')
        two, three, four = [self.action_run(i, oid) for i, oid in enumerate((a, b, c), 2)]
        head = self.log(self.event)
        status, earlier, _ = self.action(two, self.base)
        self.assertEqual((status, earlier['日志推送时间']), (0, {head: AT}))
        late = '2026-11-28T15:01:00Z'
        self.times[head] = late
        status, later, _ = self.action(three, a, ([dict(two, status='in_progress', conclusion=None)],))
        self.assertEqual((status, later['日志推送时间']), (0, {head: late}))
        failed_retry = dict(two, run_attempt=2, conclusion='failure')
        status, merged, requested = self.action(four, b, ([three, failed_retry],),
                                               archives={(103, 1): later, (102, 1): earlier}, attempts={(102, 1): two})
        self.assertEqual((status, merged['日志推送时间'], requested), (0, {head: AT}, [(103, 1), (102, 1)]))
        self.git('update-ref', '-d', 'refs/remotes/origin/' + verifier.LOG)
        status, rejected, _ = self.action(dict(two, run_attempt=2), self.base, archives={(102, 1): earlier},
                                         attempts={(102, 1): two})
        self.assertEqual(status, 1)
        self.assertIn('日志删除或改写', str(rejected['问题']))

    def cold_fixture(self, *, sealed=False):
        self.sealed = sealed
        self.gate = teaching_gate()
        for name, value in dict(ROOT=self.root, PREP=self.root / verifier.PREP, SESS=self.root / verifier.SESSIONS,
                                RULES=self.root / '发送闸门/规则.json').items():
            self.enterContext(patch.object(self.gate, name, value))
        self.store('发送闸门/规则.json', {'术语表': ['先修概念']})
        folder = verifier.draft_folder(1, sealed)
        self.a, self.b = [folder + f'/{i:03d}-测试.md' for i in (1, 2)]
        self.draft(self.a)
        self.draft(self.b)
        self.head = self.tree(self.base)
        self.git('update-ref', 'HEAD', self.head)

    def draft(self, name, suffix=''):
        kind = '讲解' if self.sealed else '重讲'
        return self.store(name, (f'---\n天：1\n阶段：阶段一\n类型：{kind}\n写稿人：one\n---\n' + '\n'.join(QUOTES) + suffix).encode())

    def packet(self, name):
        p, raw, header, body = self.gate.read_draft(name)
        return self.gate.cold_packet_for(p, raw, body, header)

    def cold_receipt(self, name, reader, *, packet=None, legacy=False):
        packet = self.packet(name) if packet is None else packet
        receipt = {k: packet[k] for k in ('草稿SHA256', '天', '阶段', '冷读轮')}
        if legacy:
            receipt.pop('冷读轮')
        receipt.update(冷读包SHA256=self.gate.cold.digest(packet), 冷读者=reader, 冷读会话=reader + '-run',
                       必须改=[], 结论='过', 逐句=[dict(原句=q, 学生此时='正在逐句检查记录') for q in QUOTES])
        path = name.removesuffix('.md') + f'.冷读-{reader}.json'
        self.store(path, receipt)
        return path, receipt

    def binding(self, path, receipt):
        return dict(file=path, sha256=verifier.sha((self.root / path).read_bytes()),
                    冷读包SHA256=receipt['冷读包SHA256'], 冷读轮=receipt['冷读轮'])

    def cold_record(self, name, *, capture=True, number=1):
        p, raw, header, body = self.gate.read_draft(name)
        rv = dict(结论='通过', 写稿人='one', 草稿SHA256=verifier.sha(raw.encode()))
        reviews = []
        for reviewer in ('two', 'three') if self.sealed else ('two',):
            path = name.removesuffix('.md') + f'.审查-{reviewer}.json'
            self.store(path, dict(rv, 审查者=reviewer))
            reviews.append(dict(file=path, sha256=verifier.sha((self.root / path).read_bytes())))
        proof = {}
        if capture:
            self.assertEqual(self.gate.cold_read_check(p, raw, body, header, reviews, capture=proof), [])
        return dict(self.record, M=number, 草稿=name, 草稿SHA256=rv['草稿SHA256'], 正文SHA256=verifier.sha(body.encode()),
                    类型=header['类型'], 阶段=header['阶段'], 审查=reviews, 宿主预留='fixture', 放行前={'ruleHead': self.head}, **proof)

    def save_cold(self, *records, parent=None):
        releases, receipts, log_head = [], [], None
        for record in records:
            body = self.gate.read_draft(record['草稿'])[3]
            number = record['M']
            k = f'release:1:{number}'
            wire = dict(text=body + f'\n\n✅ 第1天·第{number}条', attachments=[])
            record = dict(record, 投递SHA256=verifier.sha(verifier.encoded(wire)))
            log_head = self.log(dict(self.event, key=k, body=body, record=record), log_head)
            releases.append(record)
            receipts.append(dict(self.receipt, messageId=k, payloadSHA256=record['投递SHA256']))
        self.store(SESSION, dict(day=1, releases=releases, 投递回执=receipts))
        return self.tree(parent or self.head)

    def test_chinese_cold_history(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'first-a')
        self.cold_receipt(self.b, 'first-b')
        first = self.cold_record(self.a)
        self.verify(self.save_cold(first))
        self.draft(self.b, '\n同段另一稿正文发生变化。')
        self.cold_receipt(self.b, 'second-b')
        # 新鲜工作区的 A 只拿旧回执会失败。原先实际过闸的 A 仍能在同一保存复放。
        _, raw, hdr, body = self.gate.read_draft(self.a)
        self.assertIn('现有 0 份', str(self.gate.cold_read_check(self.root / self.a, raw, body, hdr, first['审查'])))
        changed_snapshot = self.gate.cold_worktree_delta(self.root / self.a, hdr)
        self.verify(self.save_cold(dict(first, 冷读前像=changed_snapshot)), bad='恰有一份冷读回执')
        second = self.cold_record(self.b, number=2)
        self.verify(self.save_cold(first, second))
        path, result = self.cold_receipt(self.a, 'second-a')
        amended = self.cold_record(self.a)
        self.verify(self.save_cold(amended))
        self.verify(self.save_cold(dict(amended, 冷读证据=second['冷读证据'])), bad='条目绑定')
        self.store(path.replace('second-a', '重复'), result)
        _, _, hdr, _ = self.gate.read_draft(self.a)
        self.verify(self.save_cold(dict(amended, 冷读前像=self.gate.cold_worktree_delta(self.root / self.a, hdr))),
                    bad='恰有一份冷读回执')

    def test_fabricated_cold_round_and_formal_identity(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'first-a')
        path, _ = self.cold_receipt(self.b, 'first-b')
        base = self.packet(self.a)
        prior = sorted(['first-a', 'first-a-run', 'first-b', 'first-b-run'])
        _, _, header, _ = self.gate.read_draft(self.a)
        for number, issue in [(2, '虚增'), (99, '不连续')]:
            mark = dict(base['冷读轮'], 序号=number, 前轮名单SHA256=self.gate.cold.digest(prior))
            forged = dict(base, 冷读轮=mark, 前轮冷读者=prior)
            forged_path, receipt = self.cold_receipt(self.a, 'forged', packet=forged)
            record = self.cold_record(self.a, capture=False)
            record.update(冷读证据=self.binding(forged_path, receipt),
                          冷读前像=self.gate.cold_worktree_delta(self.root / self.a, header))
            self.verify(self.save_cold(record), bad=issue)
            (self.root / forged_path).unlink()
        # 冷读回执可以引用新身份，复用已参与正式审查的身份仍须拒收。
        raw_receipt = dict(json.loads((self.root / path).read_bytes()), 冷读者='two')
        self.store(path, raw_receipt)
        record = self.cold_record(self.b, capture=False)
        record.update(冷读证据=self.binding(path, raw_receipt), 冷读前像=self.gate.cold_worktree_delta(self.root / self.b, header))
        self.verify(self.save_cold(record), bad='冷读身份')

    def test_cold_prerequisites_and_late_archived_reader(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'first-a')
        first = self.cold_record(self.a)
        self.verify(self.save_cold(first))
        _, _, header, _ = self.gate.read_draft(self.a)
        prereq = verifier.draft_folder(1, True) + '/000-术语.md'
        self.draft(prereq, '\n该段已经介绍先修概念。')
        new_context = self.gate.cold_worktree_delta(self.root / self.a, header)
        self.assertIn('先修概念', self.packet(self.a)['学生已学'])
        self.verify(self.save_cold(dict(first, 冷读前像=new_context)), bad='先修或前轮名单')
        self.cold_receipt(self.a, 'second-a')
        second = self.cold_record(self.a)
        self.verify(self.save_cold(second))
        archive = verifier.ARCHIVE + '/返工/001-测试.冷读-补登.json'
        self.store(archive, dict(阶段='阶段一', 天='1', 冷读者='older archive', 冷读会话='older archive run'))
        newer = self.packet(self.a)
        self.assertEqual(newer['冷读轮']['阶段草稿SHA256'], second['冷读证据']['冷读轮']['阶段草稿SHA256'])
        self.assertEqual(newer['冷读轮']['序号'], 3)
        self.cold_receipt(self.a, 'third-a')
        self.verify(self.save_cold(self.cold_record(self.a)))

    def test_original_seal_item_and_historical_release(self):
        self.cold_fixture(sealed=True)
        self.cold_receipt(self.a, 'first-a')
        self.cold_receipt(self.b, 'first-b')
        a, b = [self.cold_record(name) for name in (self.a, self.b)]
        seal = dict(day=1, sealedAt=AT, items=[dict(a, 序号=1), dict(b, 序号=2)])
        path = verifier.seal_path(1)
        data = self.store(path, seal).read_bytes()
        self.head = self.tree(self.head)
        self.git('update-ref', 'HEAD', self.head)
        record = dict(a, 放行前={'ruleHead': self.head}, 封存序号=1, 封存清单SHA256=verifier.sha(data))
        saved = self.save_cold(record)
        self.verify(saved)
        self.verify(self.save_cold(dict(record, 封存序号=2)), bad='原封存条目')
        self.verify(self.save_cold(dict(record, 封存清单SHA256='0' * 64)), bad='封存清单摘要')
        self.save_cold(record)
        self.draft(self.b, '\n后来改写的同段稿。')
        self.cold_receipt(self.b, 'second-b')
        later = self.tree(saved)
        self.verify(later)
        attempt = dict(record, M=2, 放行前={'ruleHead': later})
        self.verify(self.save_cold(record, attempt, parent=later), bad='恰有一份冷读回执')
        (self.root / path).unlink()
        self.verify(self.save_cold(record, parent=later))

    def test_confirmed_old_release_and_no_legacy_downgrade(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'archived-a', legacy=True)
        old = self.cold_record(self.a, capture=False)
        first = self.save_cold(old)
        self.verify(first, bad='新放行缺冷读原件绑定')
        cutover = self.tree(first)
        with patch.object(verifier, 'T9', cutover):
            verifier.legacy_commit.cache_clear()
            self.addCleanup(verifier.legacy_commit.cache_clear)
            self.verify(cutover)
            self.draft(self.b, '\n旧放行之后改写。')
            self.cold_receipt(self.a, 'modern-a')
            self.verify(self.tree(cutover))
            self.verify(self.save_cold(old, parent=self.head), bad='新放行缺冷读原件绑定')

    def test_cold_first_save_parent_and_merge(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'fresh')
        first = self.cold_record(self.a)
        saved = self.save_cold(first)
        self.verify(saved)
        # 从另一父边继承已经保存的条目，首存仍应定位到原来的保存。
        merged = self.tree(self.head, saved)
        self.assertEqual(verifier.cold_save_origins(self.root, merged, 1), [(saved, {self.head})])
        self.verify(merged, before=self.head)
        # 未落入另一支的会话不继承这一首存。GitHub 实际推送前像决定边界。
        other_tree = self.git('rev-parse', self.head + '^{tree}')
        other = self.git('commit-tree', other_tree, '-p', self.head, '-m', 'parallel')
        joined = self.tree(other, saved)
        self.verify(joined, before=other, bad='已核分支基准')
        self.verify(self.tree(joined), before=joined, bad='已核分支基准')
        reversed_join = self.tree(saved, other)
        self.verify(self.tree(reversed_join), before=reversed_join, bad='已核分支基准')
        self.verify(self.save_cold(dict(first, 放行前={'ruleHead': self.base})), bad='唯一直接父提交')

    def test_cold_tracked_context_requires_saved_bytes(self):
        self.cold_fixture()
        self.draft(self.b, '\n本次工作区改稿。')
        self.cold_receipt(self.a, 'fresh')
        first = self.cold_record(self.a)
        self.verify(self.save_cold(first))
        self.draft(self.b, '\n首次保存的另一版本。')
        self.verify(self.save_cold(first), bad='首存字节佐证')
        self.git('update-ref', 'HEAD', self.head)
        (self.root / self.b).unlink()
        delta = dict(first['冷读前像']['差异字节'])
        delta[self.b] = None
        self.draft(self.b)
        supplied = dict(first, 冷读前像=dict(基准提交=self.head, 差异字节=delta))
        self.verify(self.save_cold(supplied), bad='首存字节佐证')

    def test_cold_tracked_stage_needs_its_own_round(self):
        self.cold_fixture()
        self.cold_receipt(self.a, 'first-a')
        self.cold_receipt(self.b, 'first-b')
        first = self.cold_record(self.a)
        self.draft(self.b, '\n已提交的同段改动。')
        self.head = self.tree(self.head)
        self.git('update-ref', 'HEAD', self.head)
        self.verify(self.save_cold(first), bad='唯一直接父提交')
        self.draft(self.b)
        _, _, header, _ = self.gate.read_draft(self.a)
        first.update(放行前={'ruleHead': self.head}, 冷读前像=self.gate.cold_worktree_delta(self.root / self.a, header))
        self.verify(self.save_cold(first), bad='既有冷读轮不能覆盖')
        self.draft(self.b, '\n已提交的同段改动。')
        self.cold_receipt(self.a, 'second-a')
        self.verify(self.save_cold(self.cold_record(self.a)))

    def test_cold_archived_reader_survives_git_removal(self):
        self.cold_fixture()
        archive = verifier.ARCHIVE + '/返工/001-测试.冷读-早期.json'
        item = dict(阶段='阶段一', 天='1', 冷读者='early', 冷读会话='early-run')
        path = self.store(archive, item)
        archived = self.tree(self.head)
        self.git('update-ref', 'HEAD', archived)
        packet = self.packet(self.a)
        path.unlink()
        self.head = self.tree(archived)
        self.git('update-ref', 'HEAD', self.head)
        tree = verifier.ColdTree(self.root, self.head, self.a, 1, '阶段一')
        self.assertEqual(list(tree.receipts()), [item])
        for reader in ('fresh', 'early'):
            with self.subTest(reader=reader):
                path, receipt = self.cold_receipt(self.a, reader, packet=packet)
                record = self.cold_record(self.a, capture=False)
                _, _, header, _ = self.gate.read_draft(self.a)
                record.update(冷读证据=self.binding(path, receipt),
                              冷读前像=self.gate.cold_worktree_delta(self.root / self.a, header))
                self.verify(self.save_cold(record), bad='冷读身份' if reader == 'early' else None)
                (self.root / path).unlink()

    def test_cold_history_keeps_prior_logged_original(self):
        self.cold_fixture()
        archive = verifier.ARCHIVE + '/返工/001-测试.冷读-早期.json'
        path = self.store(archive, dict(阶段='阶段一', 天='1', 冷读者='early', 冷读会话='early-run'))
        self.cold_receipt(self.a, 'fresh-a')
        first = self.cold_record(self.a)
        self.draft(self.b, '\n此条在第一条放行后改动。')
        self.cold_receipt(self.b, 'fresh-b')
        second = self.cold_record(self.b, number=2)
        # 仅第一条的独立放行日志还留有补登原件。
        path.unlink()
        second['冷读前像']['差异字节'].pop(archive)
        self.verify(self.save_cold(first, second))


if __name__ == '__main__':
    unittest.main()
