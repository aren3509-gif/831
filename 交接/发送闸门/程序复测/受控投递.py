#!/usr/bin/env python3
"""831 第7条仓外传输程序复测。仅使用本地 Git、SQLite 和回环网络。"""
import argparse
import contextlib
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import html
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from unittest.mock import patch
import zlib

from 仓外占用时钟 import candidate_clock

sys.dont_write_bytecode = True
BRANCH = 'refs/heads/发送闸门放行日志'
FILES = ('发送闸门.py', '发送闸门/放行证据.py', '发送闸门/历史纠正.py',
         '发送闸门/经济学核验.py', '方案/课堂执行/第1天原稿补核答可信接线.py')
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
TEST_DAY = 1
TEST_STAGE = 'TEST-TRANSPORT'
DRAFT = 'test-draft.md'
LIMITS = ('仅为无学生数据的本地传输程序试验',
          '跳过已安装基线与原生端能力前置，日回执与规则版本由试验夹具提供',
          '独立审查、正式准入与课堂开课命令未运行',
          '截图来自仓外Chromium，非GPT或Claude原生学生端')
BODY = '传输试验，逐字读回。\n\n![测试图甲](images/a.png)\n\n第二段。\n\n![测试图乙](images/b.png)\n'


def check(condition, detail):
    if not condition:
        raise AssertionError(detail)


def read_native_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(root, *args):
    cp = subprocess.run(['git', *args], cwd=root, capture_output=True, check=True)
    return cp.stdout.decode().strip()


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def png(width, height, rgb):
    def chunk(kind, data):
        payload = kind + data
        return struct.pack('>I', len(data)) + payload + struct.pack('>I', zlib.crc32(payload))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    pixels = (b'\x00' + bytes(rgb) * width) * height
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def connect(db):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    return con


def receiver_log(checkout, database):
    evidence = read_native_module(checkout / '发送闸门/放行证据.py', 'receiver_evidence')
    gate = read_native_module(checkout / '发送闸门.py', 'receiver_gate')
    ledger = evidence.Ledger(checkout)
    with contextlib.closing(connect(database)) as con, con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS reservation(
                release_key TEXT PRIMARY KEY, wire TEXT NOT NULL, reservation_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reservation_clock(
                release_key TEXT PRIMARY KEY, deadline_utc TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS delivery_clock(
                release_key TEXT PRIMARY KEY, accepted_utc TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS delivery(
                message_id INTEGER PRIMARY KEY, release_key TEXT NOT NULL UNIQUE,
                text BLOB NOT NULL, wire TEXT NOT NULL, head TEXT NOT NULL);
        """)

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, template, *args):
            return

        def send_payload(self, code, data, content_type='application/json; charset=utf-8'):
            body = data if isinstance(data, bytes) else dumps(data)
            self.send_response(code)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            try:
                with contextlib.closing(connect(database)) as con, con:
                    if self.path == '/test/reserve-release':
                        result = self.reserve(con, payload)
                    elif self.path == '/test/deliver-release':
                        result = self.deliver(con, payload)
                    elif self.path == '/test/lookup-release':
                        result = self.lookup(con, payload)
                    else:
                        raise ValueError('测试操作不存在')
            except (ValueError, gate.GateError, evidence.EvidenceError, KeyError, OSError, TypeError) as exc:
                self.send_payload(409, {'error': str(exc)})
            else:
                self.send_payload(200, result)

        def reserve(self, con, payload):
            key, wire = payload['key'], payload['wire']
            con.execute('BEGIN IMMEDIATE')
            wire_json = dumps(wire).decode()
            kind = payload['intent']['type']
            deadline = payload.get('teachingDeadlineUTC')
            if kind in ('事务', '收口', '接手报告'):
                if 'teachingDeadlineUTC' in payload:
                    raise ValueError('事务或收口不得绑定教学截止')
            else:
                if not isinstance(deadline, str) or payload['state']['runtimeSHA256'] != sha((checkout / RUNTIME).read_bytes()):
                    raise ValueError('教学预约缺与受控原账绑定的截止')
                if gate.teaching_deadline(gate.runtime(), gate.runtime()['day'], kind, 'GPT') != deadline:
                    raise ValueError('教学截止与受控原时钟不同')
            reservation_id = 'TEST-' + sha(dumps(payload))
            prior = con.execute('SELECT * FROM reservation WHERE release_key=?', (key,)).fetchone()
            if prior is not None and (prior['wire'], prior['reservation_id']) != (wire_json, reservation_id):
                raise ValueError('同编号预约了不同载荷')
            if prior is None:
                con.execute('INSERT INTO reservation VALUES (?, ?, ?)', (key, wire_json, reservation_id))
                if deadline is not None:
                    con.execute('INSERT INTO reservation_clock VALUES (?, ?)', (key, deadline))
            result = dict(reservationId=reservation_id, payloadSHA256=sha(dumps(wire)),
                          noUnapprovedEvents=True, studentContextVerified=True, previousImagesVerified=True,
                          currentStageVerified=True, clockVerified=True, requirementsVerified=True)
            if deadline is not None:
                result['teachingDeadlineUTC'] = deadline
            return result

        def deliver(self, con, payload):
            key, wire = payload['key'], payload['wire']
            con.execute('BEGIN IMMEDIATE')
            prior = con.execute('SELECT * FROM reservation WHERE release_key=?', (key,)).fetchone()
            if prior is None or prior['reservation_id'] != payload['reservation']:
                raise ValueError('未找到本编号的有效预约')
            if prior['wire'] != dumps(wire).decode():
                raise ValueError('正文或附件与预约原样不同')
            head, rows = ledger.read()
            event = next((row for row in rows if row['key'] == key), None)
            if event is None:
                raise ValueError('独立 Git 读回没有授权')
            if head != payload['remoteHead'] or payload['remoteRef'] != BRANCH or sha(dumps(event)) != payload['eventSHA256']:
                raise ValueError('远端读回锚或授权摘要不符')
            record = event['record']
            footer = '\n\n✅ 第%d天·第%d条' % (record['day'], record['M'])
            attachments = wire['attachments']
            if wire['text'].encode() != event['body'].encode() + footer.encode():
                raise ValueError('投递正文与授权原字节不同')
            if record['投递SHA256'] != sha(dumps(wire)) or record['宿主预留'] != payload['reservation']:
                raise ValueError('授权未绑定预约载荷')
            if gate.attachment_manifest(event['body']) != attachments:
                raise ValueError('有序附件、图位或文件摘要不符')
            saved = con.execute('SELECT deadline_utc FROM reservation_clock WHERE release_key=?', (key,)).fetchone()
            deadline = payload.get('teachingDeadlineUTC')
            if record['类型'] in ('事务', '收口', '接手报告'):
                if saved is not None or 'teachingDeadlineUTC' in payload or 'teachingDeadlineUTC' in record:
                    raise ValueError('事务或收口不得绑定教学截止')
                cutoff = None
            else:
                if saved is None or saved['deadline_utc'] != deadline or record.get('teachingDeadlineUTC') != deadline:
                    raise ValueError('教学投递截止与预约或原日志不同')
                cutoff = datetime.fromisoformat(deadline)
            row = con.execute('SELECT * FROM delivery WHERE release_key=?', (key,)).fetchone()
            if row is None:
                if cutoff is not None and datetime.now(timezone.utc) >= cutoff:
                    raise ValueError('教学截止已到，未写入收件')
                con.execute('INSERT INTO delivery(release_key,text,wire,head) VALUES (?, ?, ?, ?)',
                            (key, wire['text'].encode(), dumps(wire).decode(), head))
                if cutoff is not None:
                    accepted = datetime.now(timezone.utc)
                    if accepted >= cutoff:
                        raise ValueError('教学截止已到，收件事务回滚')
                    con.execute('INSERT INTO delivery_clock VALUES (?, ?)', (key, accepted.isoformat()))
                row = con.execute('SELECT * FROM delivery WHERE release_key=?', (key,)).fetchone()
            return self.delivery_receipt(con, row)

        def delivery_receipt(self, con, row):
            key = row['release_key']
            wire = json.loads(row['wire'])
            receipt = dict(delivered=True, messageId=row['message_id'], payloadSHA256=sha(dumps(wire)),
                           noUnapprovedEvents=True, displayedAttachments=wire['attachments'])
            clock = con.execute('SELECT deadline_utc,accepted_utc FROM reservation_clock '
                                'JOIN delivery_clock USING(release_key) WHERE release_key=?', (key,)).fetchone()
            if clock is not None:
                receipt.update(teachingDeadlineUTC=clock['deadline_utc'], acceptedAtUTC=clock['accepted_utc'])
            return receipt

        def lookup(self, con, payload):
            key = payload['key']
            row = con.execute('SELECT * FROM delivery WHERE release_key=?', (key,)).fetchone()
            if row is None:
                return dict(verified=True, readOnly=True, status='unknown')
            head, events = ledger.read(remember=False)
            event = next((event for event in events if event['key'] == key), None)
            if event is None:
                raise ValueError('原投递未在独立日志读回')
            commits = git(checkout, 'rev-list', '--reverse', head).splitlines()
            record = event['record']
            identity = dict(side='GPT', key=key, reservation=record['宿主预留'], eventSHA256=sha(dumps(event)),
                            payloadSHA256=record['投递SHA256'], releaseCommit=commits[events.index(event)], remoteRef=BRANCH)
            if dumps(payload) != dumps(identity):
                raise ValueError('只读查询与原授权身份不同')
            return dict(verified=True, readOnly=True, status='delivered',
                        identity=identity, receipt=self.delivery_receipt(con, row))

        def do_GET(self):
            if self.path.startswith('/test/attachment/'):
                name = self.path.rsplit('/', maxsplit=1)[1]
                if name not in ('a.png', 'b.png'):
                    self.send_payload(404, {'error': '没有测试附件'})
                    return
                self.send_payload(200, (checkout / 'images' / name).read_bytes(), 'image/png')
                return
            if self.path != '/test/readback':
                self.send_payload(404, {'error': '没有测试页面'})
                return
            with contextlib.closing(connect(database)) as con:
                rows = con.execute('SELECT * FROM delivery ORDER BY message_id').fetchall()
            articles = []
            for row in rows:
                wire = json.loads(row['wire'])
                text = wire['text']
                pieces, start = [], 0
                for item in wire['attachments']:
                    pieces.append(html.escape(text[start:item['start']]))
                    name = Path(item['path']).name
                    pieces.append(f'<img src="/test/attachment/{name}" alt="{name}">')
                    start = item['end']
                pieces.append(html.escape(text[start:]))
                articles.append(f'<article data-key="{row["release_key"]}">{"".join(pieces)}</article>')
            page = ('<!doctype html><meta charset=utf-8><meta name="viewport" content="width=device-width">'
                    '<title>仓外传输试验</title><style>article{white-space:pre-wrap;font:16px sans-serif;'
                    'margin:10px;padding:10px;border:1px solid #aaa}img{display:inline-block}</style>'
                    + ''.join(articles))
            self.send_payload(200, page.encode(), 'text/html; charset=utf-8')

    with HTTPServer(('127.0.0.1', 0), Receiver) as server:
        print(server.server_port, flush=True)
        server.serve_forever()


@contextlib.contextmanager
def local_receiver(checkout, db, log):
    with log.open('ab') as errors:
        proc = subprocess.Popen([sys.executable, '-B', __file__, '--serve', str(checkout), str(db)],
                                stdout=subprocess.PIPE, stderr=errors, text=True)
        try:
            port = int(proc.stdout.readline().strip())
            yield f'http://127.0.0.1:{port}'
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            proc.stdout.close()


def post(address, operation, payload):
    req = Request(f'{address}/test/{operation}', data=dumps(payload),
                  headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        with exc:
            return exc.code, json.load(exc)


def rejected(call, exc_type, message):
    try:
        call()
    except exc_type as exc:
        check(message in str(exc), str(exc))
        return str(exc)
    raise AssertionError(f'应被拦下：{message}')


def browser_readback(address, run_dir, wire, second_text):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('chromium'), headless=True,
                                             args=['--no-sandbox', '--disable-dev-shm-usage'])
        page = browser.new_page(viewport={'width': 390, 'height': 740}, device_scale_factor=1)
        downloaded = {}
        for name in ('a.png', 'b.png'):
            result = page.request.get(address + '/test/attachment/' + name)
            check(result.ok, f'图片 HTTP 状态异常 {result.status}')
            downloaded[name] = sha(result.body())
        page.goto(address + '/test/readback', wait_until='networkidle')
        found = page.locator('article').evaluate_all('''articles => articles.map(article => ({
            key: article.dataset.key,
            parts: [...article.childNodes].map(node => node.nodeType === Node.TEXT_NODE ? node.textContent :
                   {alt: node.alt, loaded: node.complete && node.naturalWidth > 0,
                    width: node.naturalWidth, height: node.naturalHeight})
        }))''')
        shot = run_dir / 'Chromium-390px.png' if second_text is not None else None
        if shot is not None:
            page.screenshot(path=shot, full_page=True)
        browser.close()

    keys = ['release:1:1'] if second_text is None else ['release:1:1', 'release:1:2']
    check([item['key'] for item in found] == keys, '浏览器的条目顺序错误')
    cursor, expected = 0, []
    for item, (width, height) in zip(wire['attachments'], [(64, 36), (42, 62)], strict=True):
        text = wire['text'][cursor:item['start']]
        if text:
            expected.append(text)
        name = Path(item['path']).name
        check(downloaded[name] == item['sha256'], f'浏览器下载图摘要错误 {name}')
        expected.append(dict(alt=name, loaded=True, width=width, height=height))
        cursor = item['end']
    expected.append(wire['text'][cursor:])
    check(found[0]['parts'] == expected, '浏览器正文、图位、顺序或图尺寸与授权不同')
    if shot is None:
        return downloaded
    check(found[1]['parts'] == [second_text], '续段消息正文与授权不同')
    return dict(viewport=390, screenshot=str(shot), screenshotSHA256=sha(shot.read_bytes()),
                downloaded=downloaded, rendered=found)


def main(candidate):
    run_dir = Path(tempfile.mkdtemp(prefix='831-controlled-delivery-'))
    print(f'隔离复测目录 {run_dir}', flush=True)
    fixture, receiver, witness, bare = (run_dir / name for name in ('sender', 'receiver', 'witness', 'origin.git'))
    git(run_dir, 'init', '--bare', str(bare))
    git(run_dir, 'init', '--initial-branch=main', str(fixture))
    git(fixture, 'config', 'user.name', '831 Local Transport Test')
    git(fixture, 'config', 'user.email', 'transport-test@example.invalid')
    git(fixture, 'config', 'commit.gpgsign', 'false')
    original_clock_modules = tuple(path.relative_to(candidate).as_posix()
                                   for path in sorted((candidate / '方案/课堂执行').glob('*.py')))
    layout = tuple(str(path.relative_to(candidate)) for glob in ('发送闸门/完整正文排版.py', '发送闸门/katex.json')
                   for path in candidate.glob(glob))
    sources = {name: sha(put(fixture, name, (candidate / name).read_bytes()).read_bytes())
               for name in dict.fromkeys((*FILES, *layout, '发送闸门/规则.json', *original_clock_modules))}
    put(fixture, 'images/a.png', png(64, 36, (43, 103, 151)))
    put(fixture, 'images/b.png', png(42, 62, (230, 154, 68)))
    put(fixture, DRAFT, BODY.encode())
    put(fixture, RUNTIME, dumps(candidate_clock(candidate, TEST_DAY, 3, currentStageId=TEST_STAGE)))
    put(fixture, '方案/课堂执行/已审课堂活动登记R5.json', dumps({}))
    test_token = 'only-this-local-transport-fixture'
    put(fixture, '授课权.json', dumps({'holder': 'GPT', 'sessionHash': sha(test_token.encode())}))
    git(fixture, 'add', '.')
    git(fixture, 'commit', '-m', 'Test fixture only')
    git(fixture, 'remote', 'add', 'origin', str(bare))
    git(fixture, 'push', 'origin', 'HEAD:refs/heads/main')
    git(bare, 'symbolic-ref', 'HEAD', 'refs/heads/main')
    git(run_dir, 'clone', str(bare), str(receiver))
    git(run_dir, 'clone', str(bare), str(witness))
    put(fixture, '.git/831-teaching-session', test_token.encode())
    gate = read_native_module(fixture / '发送闸门.py', 'sender_gate')
    evidence = gate.evidence
    ledger = evidence.Ledger(fixture)
    external = evidence.Ledger(witness)
    runtime_before = sha((fixture / RUNTIME).read_bytes())
    status = {}
    delivery_requests = []
    db = run_dir / 'receiver.sqlite3'
    receiver_errors = run_dir / 'receiver.stderr'
    initial = dict(day=TEST_DAY, side='GPT', state='open', segments=[{'test': 1}], releases=[])
    gate.save_session(initial)
    journal = fixture / '.git/831-gate-pending.json'
    second_body = '续段传输试验。'
    first_wire = dict(text=BODY + '\n\n✅ 第1天·第1条', attachments=gate.attachment_manifest(BODY))

    # The unmodified default host entry must fail without the real adapter.
    if not (Path('/run/831-native') / 'GPT.sock').exists():
        status['原生缺失时拒发'] = rejected(lambda: gate.do_release(
            initial, '事务', TEST_STAGE, BODY, DRAFT, sha(BODY.encode()), '', [], {}, {}),
            evidence.EvidenceError, '缺少本端可信原生课堂适配器')
        check(external.read() == (None, []) and not journal.exists(), '无宿主时误写授权')
    else:
        status['原生缺失时拒发'] = '跳过：存在原生端点，本脚本隔离域不会访问'

    with local_receiver(receiver, db, receiver_errors) as address:
        direct = dict(key='release:1:1', reservation='NO-RESERVATION', wire=first_wire)
        code, reply = post(address, 'deliver-release', direct)
        check(code == 409 and '预约' in reply['error'], reply)
        status['测试收件端直发拦截'] = reply['error']

        bad_ack = True

        def adapter(side, operation, payload, field='verified'):
            nonlocal bad_ack
            check(side == 'GPT', '意外的端名')
            previous = payload.get('previousImageExpectation') if operation == 'reserve-release' else None
            if previous is not None:
                _, events = external.read()
                event = events[-1]
                with contextlib.closing(connect(db)) as con:
                    stored = con.execute('SELECT * FROM delivery WHERE release_key=?', (event['key'],)).fetchone()
                previous_wire = json.loads(stored['wire'])
                check(previous == dict(key=event['key'], messageId=stored['message_id'],
                                       payloadSHA256=sha(dumps(previous_wire)), eventSHA256=sha(dumps(event))),
                      '新预约的上一条实际收件标识不符')
                browser_readback(address, run_dir, previous_wire, None)
            code, result = post(address, operation, payload)
            check(code == 200, result)
            if previous is not None:
                result['previousImageReadback'] = dict(identity=previous, readOnly=True,
                                                       displayedAttachments=previous_wire['attachments'])
            if operation == 'reserve-release' and payload['key'] == 'release:1:1':
                premature = dict(key=payload['key'], reservation=result['reservationId'], wire=payload['wire'])
                rejected_code, reply = post(address, 'deliver-release', premature)
                check(rejected_code == 409 and '读回没有授权' in reply['error'], reply)
                status['仅预约尚未授权时拒发'] = reply['error']
            if operation == 'deliver-release':
                delivery_requests.append(deepcopy(payload))
                if bad_ack:
                    bad_ack = False
                    result['displayedAttachments'] = list(reversed(result['displayedAttachments']))
                check(result.get(field) is True, result)
            return result

        def release(body, session):
            return gate.do_release(session, '讲解', TEST_STAGE, body, DRAFT, sha(body.encode()), '', [], {}, {})

        with patch.multiple(gate, native_ok=adapter, verify_capability=lambda side: None,
                            backtrace_problems=lambda: [], receipt_now=lambda: {},
                            record_version=gate.rules_version):
            status['候选程序拒绝图序错回执'] = rejected(lambda: release(BODY, initial), gate.GateError, '有序图片')
            first_head, rows = external.read()
            check(len(rows) == 1 and journal.is_file() and not gate.load_session(TEST_DAY)['releases'],
                  '错回执应保留待重试事务且不推进本地会话')
            status['待重试授权头'] = first_head

            status['待重试时拒发另一条'] = rejected(lambda: release(second_body, gate.load_session(TEST_DAY)),
                                                     gate.GateError, '有上次未完成的投递')
            number, first_record = release(BODY, gate.load_session(TEST_DAY))
            check(number == 1 and ledger.read()[0] == first_head and not journal.exists(), '重试产生新提交或待重试未清理')
            first_session = gate.load_session(TEST_DAY)
            check(len(first_session['releases']) == 1 and len(first_session['投递回执']) == 1, '重试重复入账')
            status['原样重试幂等'] = dict(number=number, remoteHead=first_head,
                                          messageId=first_session['投递回执'][0]['messageId'])

            # Negative Git checks must leave the valid remote head unmodified.
            gap_record = dict(day=TEST_DAY, M=4, 正文SHA256=sha(BODY.encode()))
            gap = dict(schema=1, kind='release', key='release:1:4', body=BODY, record=gap_record)
            status['跳号拒绝'] = rejected(lambda: ledger.append(gap, first_head), evidence.EvidenceError, '从1连续')
            tampered = deepcopy(rows[0])
            tampered['body'] += '改'
            status['同号异文拒绝'] = rejected(lambda: ledger.append(tampered, first_head), evidence.EvidenceError, '不同内容')
            next_event = deepcopy(gap)
            next_event['record']['M'], next_event['key'] = 2, 'release:1:2'
            next_event['body'] += '改'
            status['正文哈希不符拒绝'] = rejected(lambda: ledger.append(next_event, first_head), evidence.EvidenceError, '正文与记录指纹')
            status['过时远端头拒绝'] = rejected(lambda: ledger.append(next_event, None), evidence.EvidenceError, '远端头已变化')
            status['删除本地放行记录拒绝'] = rejected(lambda: gate.remote_session(dict(day=TEST_DAY, releases=[])),
                                                       gate.GateError, '日志与本端会话不符')
            check(external.read()[0] == first_head, '试验错例修改了远端头')

            same = deepcopy(delivery_requests[-1])
            same_result = post(address, 'deliver-release', same)
            check(same_result[0] == 200 and same_result[1]['messageId'] == status['原样重试幂等']['messageId'], same_result)
            receipt = same_result[1]
            check(receipt['teachingDeadlineUTC'] == same['teachingDeadlineUTC'] and
                  datetime.fromisoformat(receipt['acceptedAtUTC']) < datetime.fromisoformat(receipt['teachingDeadlineUTC']), receipt)
            identity = {name: same[name] for name in ('key', 'reservation', 'eventSHA256', 'releaseCommit', 'remoteRef')}
            identity.update(side='GPT', payloadSHA256=receipt['payloadSHA256'])
            lookup_code, lookup = post(address, 'lookup-release', identity)
            check(lookup_code == 200 and lookup['readOnly'] and lookup['receipt'] == receipt, lookup)
            status['教学截止入库与只读同刻'] = {name: receipt[name] for name in ('acceptedAtUTC', 'teachingDeadlineUTC')}
            same['wire']['attachments'].reverse()
            code, reply = post(address, 'deliver-release', same)
            check(code == 409 and '预约原样不同' in reply['error'], reply)
            status['测试收件端同号异图序拒绝'] = reply['error']
            same = deepcopy(delivery_requests[-1])
            same['wire']['text'] = same['wire']['text'].replace('逐字', '逐字 ')
            code, reply = post(address, 'deliver-release', same)
            check(code == 409 and '预约原样不同' in reply['error'], reply)
            status['测试收件端同号异文拒绝'] = reply['error']

            first_session['segments'].append({'test': 2})
            gate.save_session(first_session)
            number, second_record = release(second_body, gate.load_session(TEST_DAY))
            check(number == 2 and second_record['放行前']['previousPost'] == first_record['放行后摘要'],
                  '续段加载后编号或放行摘要未衔接')
            final_head, rows = external.read()
            check([row['record'] for row in rows] == [first_record, second_record], '独立 Git 读回遗漏放行记录')
            check([row['body'].encode() for row in rows] == [BODY.encode(), second_body.encode()], '独立 Git 读回正文不同')
            check(git(witness, 'rev-list', '--count', final_head) == '2', '放行链应恰有两条')
            status['跨续段编号及独立读回'] = dict(numbers=[1, 2], heads=[first_head, final_head],
                                                 bodySHA256=[sha(row['body'].encode()) for row in rows])

    # Read the durable database in a new receiver process, then in a browser.
    with local_receiver(receiver, db, receiver_errors) as address:
        with contextlib.closing(connect(db)) as con:
            rows = con.execute('SELECT * FROM delivery ORDER BY message_id').fetchall()
        second_text = second_body + '\n\n✅ 第1天·第2条'
        check([row['release_key'] for row in rows] == ['release:1:1', 'release:1:2'], '落库编号或数量不符')
        check([row['text'] for row in rows] == [first_wire['text'].encode(), second_text.encode()], '落库正文非逐字匹配')
        check(json.loads(rows[0]['wire']) == first_wire, '落库附件指纹或顺序不同')
        status['独立持久化读回'] = dict(database=str(db), messageIds=[row['message_id'] for row in rows],
                                         textSHA256=[sha(row['text']) for row in rows],
                                         attachments=first_wire['attachments'])
        status['本地Chromium显示'] = browser_readback(address, run_dir, first_wire, second_text)

    # Move only the disposable bare remote's branch and restore it after each error.
    for bad_head, name, reason in (
        (first_head, '远端授权回滚拒绝', 'merge-base'),
        (None, '远端授权消失拒绝', '远端放行日志已消失'),
    ):
        try:
            if bad_head is None:
                git(bare, 'update-ref', '-d', BRANCH, final_head)
            else:
                git(bare, 'update-ref', BRANCH, bad_head, final_head)
            status[name] = rejected(external.read, evidence.EvidenceError, reason)
        finally:
            git(bare, 'update-ref', BRANCH, final_head)
    check(external.read()[0] == final_head, '隔离远端还原失败')
    check(sha((fixture / RUNTIME).read_bytes()) == runtime_before, '隔离运行账被改写')
    report = dict(scope=LIMITS, candidate=str(candidate), sourceSHA256=sources, results=status,
                  isolation=dict(localGit=str(bare), isolatedRuntimeSHA256=runtime_before))
    path = put(run_dir, '结果.json', (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode())
    print(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', nargs='?', type=Path, default=Path('/workspace/831-隔离施工'))
    parser.add_argument('--serve', nargs=2, metavar=('CHECKOUT', 'DATABASE'), type=Path, help=argparse.SUPPRESS)
    arg = parser.parse_args()
    if arg.serve:
        receiver_log(*arg.serve)
    else:
        # Ignore ambient Git hooks, path overrides, credential helpers, and URL rewrites.
        for key in list(os.environ):
            if key.startswith('GIT_'):
                del os.environ[key]
        os.environ.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_ALLOW_PROTOCOL='file')
        main(arg.candidate.resolve())
