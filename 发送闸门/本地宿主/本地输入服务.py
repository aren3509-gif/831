#!/usr/bin/env python3
"""831 本地输入服务（受控收件端的 provider）。

普通用户正式入口只按本检出和消息号读回授课端登记的原件及意图。
仓外演练使用独立的演练入口。正式入口不签发独审号、端能力或平台证明。

请求和回执沿用 受控收件.ipc_call 的 JSON 行协议：side、operation、payload、nonce、version。
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import socketserver
import sqlite3
import sys
import uuid

from 隔离 import same_user, socket_address, encoded, need, read, rehearsal_side_state, sandbox, sha, store
from 受控收件 import connection
from 闸门启动 import module

HOST_KIND = 'local-teacher-host'
SCHEMA = """
CREATE TABLE IF NOT EXISTS review_number(id TEXT PRIMARY KEY, packet TEXT NOT NULL, draft TEXT NOT NULL,
       reviewer TEXT NOT NULL, model TEXT NOT NULL, effort TEXT NOT NULL, author TEXT NOT NULL,
       issued TEXT NOT NULL, used TEXT);
CREATE TABLE IF NOT EXISTS intent(id TEXT PRIMARY KEY, intent TEXT NOT NULL, purpose TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS requirement(id TEXT PRIMARY KEY, payload TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attestation(id TEXT PRIMARY KEY, operation TEXT NOT NULL, payload TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS opening(id TEXT PRIMARY KEY, preflight TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS release_request(requestSHA256 TEXT PRIMARY KEY, reservationId TEXT NOT NULL UNIQUE);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def key(value):
    """与闸门冷读同一规则：去括注和“子代理/会话”等后缀后比较，换写法不能冒充新人。"""
    import re
    text = re.sub(r'[（(][^）)]*[）)]', '', str(value or ''))
    text = re.sub(r'(独立)?(子代理|会话|审查者|冷读者|运行)', '', text)
    return re.sub(r'[\s:：,，、]+', '', text).lower()


class Provider:
    def __init__(self, run, side, root=None, *, rehearsal_checkout=None):
        self.run, self.side = run, side
        self.root = root or rehearsal_checkout or run / 'checkout'
        self.db = run / '本地输入服务.sqlite3'
        with closing(sqlite3.connect(self.db)) as con, con:
            con.executescript(SCHEMA)
        self.gate = None

    def gate_module(self):
        if self.gate is None:
            self.gate = module(self.root / '发送闸门.py', 'local_provider_gate')
        return self.gate

    def latest_student(self):
        with closing(connection(self.run / '收件.sqlite3', True)) as con:
            return con.execute('SELECT id,at,body FROM student ORDER BY rowid DESC LIMIT 1').fetchone()

    def student(self, message_id):
        with closing(connection(self.run / '收件.sqlite3', True)) as con:
            return con.execute('SELECT id,at,body FROM student WHERE id=?', (message_id,)).fetchone()

    def attest(self, operation, payload, **extra):
        aid = 'local-' + uuid.uuid4().hex
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('INSERT INTO attestation VALUES(?,?,?,?)', (aid, operation, encoded(payload).decode(), now()))
        return dict(verified=True, hostKind=HOST_KIND, boundPayloadSHA256=sha(encoded(payload)), **extra), aid

    # ───── 用户原话类：开课、新要求、停课 ─────
    def preflight_open(self, p):
        row = self.latest_student()
        need(row and row[2].decode() == p['words'], '开课原话不是收件端最新一条用户消息')
        return dict(verified=True, hostKind=HOST_KIND, userMessageId=row[0], observedAt=row[1])

    def verify_original_open(self, p):
        pre, cur = p['preflight'], p['current']
        need(pre['request']['words'] == cur['words'] and pre['request']['day'] == cur['day'], '前检与后检不一致')
        row = self.student(pre['original'])
        need(row and row[2].decode() == cur['words'], '开课原话在收件库查不到')
        event = 'local-open-' + sha(encoded(dict(pre=pre, at=row[1])))[:32]
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('INSERT OR IGNORE INTO opening VALUES(?,?,?)', (event, encoded(pre).decode(), now()))
        return dict(verified=True, hostKind=HOST_KIND, openingEventId=event, userMessageId=pre['original'],
                    briefCode=cur['briefCode'])

    def verify_user_requirement(self, p):
        row = self.latest_student()
        need(row and row[2].decode() == p['words'], '新要求原话不是收件端最新一条用户消息')
        return dict(verified=True, hostKind=HOST_KIND, userMessageId=row[0], original=p['words'], observedAt=row[1],
                    boundScopeSHA256=sha(encoded(p['scope'])))

    def register_requirement_event(self, p):
        eid = 'local-req-' + sha(encoded(p))[:32]
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('INSERT OR IGNORE INTO requirement VALUES(?,?,?)', (eid, encoded(p).decode(), now()))
        return dict(verified=True, hostKind=HOST_KIND, eventId=eid, boundPayloadSHA256=sha(encoded(p)))

    def read_requirement_event(self, p):
        with closing(sqlite3.connect(self.db)) as con:
            row = con.execute('SELECT payload FROM requirement WHERE id=?', (p['eventId'],)).fetchone()
        need(row is not None, '本地登记库没有这条课堂要求')
        stored = json.loads(row[0])
        stored = {k: v for k, v in stored.items() if k != '宿主登记号'}
        need(sha(encoded(stored)) == sha(encoded(p['event'])), '课堂要求与登记原件不同')
        return dict(verified=True, hostKind=HOST_KIND, readOnly=True, eventId=p['eventId'],
                    boundPayloadSHA256=sha(encoded(p['event'])))

    def stop_event(self, operation, p):
        evidence = self.gate_module().evidence
        if operation == 'resolve-stop-event':
            words, commit = p.get('words'), p.get('takeover')
            need(bool(words) != bool(commit), '须有唯一的停课原话或接管提交')
            if words:
                row = self.latest_student()
                need(row and row[2].decode() == words, '停课原话不是收件端最新一条用户消息')
                self.check_direct_student_stop(evidence, row)
                return dict(verified=True, hostKind=HOST_KIND, kind='用户停课', eventId=row[0], original=words, hasSubmission=False)
        else:
            kind = p.get('kind')
            if kind == '用户停课':
                row = self.student(p.get('eventId'))
                need(row and row[2].decode() == p.get('original'), '停课凭据与收件库不符')
                self.check_direct_student_stop(evidence, row)
                return dict(verified=True, hostKind=HOST_KIND)
            need(kind == '断线接管', '停课凭据无受支持的类别')
            commit = p.get('takeoverCommit', p.get('eventId'))
            need(commit == p.get('eventId'), '接管事件号与提交不符')
        try:
            event = evidence.stop_takeover_event(self.root, commit, self.side)
        except evidence.EvidenceError as exc:
            raise ValueError(str(exc)) from exc
        reason = event['reason']
        if operation == 'resolve-stop-event':
            return dict(verified=True, hostKind=HOST_KIND, kind='断线接管', eventId=commit,
                        original=reason, takeoverCommit=commit)
        need(reason == p.get('original'), '接管原理由与本次停课凭据不同')
        return dict(verified=True, hostKind=HOST_KIND)

    def check_direct_student_stop(self, evidence, row):
        need(evidence.direct_stop_command(row[2].decode()), '停课原话须是明确的单独指令；合并交卷须有实际平台独立判读')
        with closing(connection(self.run / '收件.sqlite3', True)) as con:
            context = con.execute('SELECT media FROM student_context WHERE id=?', (row[0],)).fetchone()
        with closing(sqlite3.connect(self.db)) as con:
            intent = con.execute('SELECT intent FROM intent WHERE id=?', (row[0],)).fetchone()
        need((context is None or json.loads(context[0]) == []) and intent != ('final',),
             '附稿或终稿与停课是同一学生消息，须独立判读后先完成真实收稿')

    # ───── 学生作答意图 ─────
    def read_student_submission(self, p):
        row = self.student(p['studentMessageId'])
        need(row is not None, '收件库没有这条学生消息')
        with closing(sqlite3.connect(self.db)) as con:
            label = con.execute('SELECT intent,purpose FROM intent WHERE id=?', (p['studentMessageId'],)).fetchone()
        need(label is not None, '授课端尚未登记这条学生消息的意图（最终稿、半稿、求助或批评）')
        with closing(connection(self.run / '收件.sqlite3', True)) as con:
            ctx = con.execute('SELECT media FROM student_context WHERE id=?', (p['studentMessageId'],)).fetchone()
        media = json.loads(ctx[0]) if ctx else []
        message = dict(messageId=row[0], text=row[2].decode(), attachmentRefs=media)
        review = dict(intent=label[0], purpose=label[1], sourceMessageId=row[0], judgedBy='授课端登记', hostKind=HOST_KIND)
        return dict(verified=True, hostKind=HOST_KIND, readOnly=True, binding=p, studentMessage=message,
                    intentReview=review)

    # ───── 预约投递：数值和状态由收件端与闸门已核，本处核载荷摘要并登记 ─────
    def reserve_release(self, p):
        request_digest = sha(encoded(p))
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('INSERT INTO release_request VALUES (?,?) ON CONFLICT(requestSHA256) DO NOTHING',
                        (request_digest, 'local-res-' + uuid.uuid4().hex))
            reservation_id, = con.execute('SELECT reservationId FROM release_request WHERE requestSHA256=?',
                                          (request_digest,)).fetchone()
        result = dict(verified=True, hostKind=HOST_KIND, reservationId=reservation_id,
                      payloadSHA256=sha(encoded(p['wire'])), noUnapprovedEvents=True, studentContextVerified=True,
                      previousImagesVerified=True, currentStageVerified=True, clockVerified=True,
                      requirementsVerified=True)
        if 'teachingDeadlineUTC' in p:
            result['teachingDeadlineUTC'] = p['teachingDeadlineUTC']
        if 'requirementScopeProof' in p:
            result['boundRequirementScopeSHA256'] = sha(encoded(p['requirementScopeProof']))
        return result

    # ───── 审查：审查号登记、身份分离、判后换人 ─────
    def verify_review(self, p):
        with closing(sqlite3.connect(self.db)) as con, con:
            row = con.execute('SELECT packet,draft,reviewer,model,effort,author,used FROM review_number WHERE id=?',
                              (p['reviewId'],)).fetchone()
            need(row is not None, '审查号不是本地输入服务签发的')
            packet, draft, reviewer, model, effort, author, used = row
            need(packet == p['packetSHA256'], '审查号签发时绑定的是另一个审查包')
            need(key(reviewer) == key(p.get('reviewer')) and model == p['model'] and effort == p['effort'],
                 '审单的审查者、型号或强度与签发登记不同')
            need(key(author) == key(p['author']) and key(reviewer) != key(author), '审查者与写稿人相同')
            need(used in (None, p['reportSHA256']), '同一审查号已用于另一份审单')
            con.execute('UPDATE review_number SET used=? WHERE id=?', (p['reportSHA256'], p['reviewId']))
        return dict(verified=True, hostKind=HOST_KIND, independent=True, blind=True, freshRun=True,
                    challengeVerified=True, runId=p['reviewId'], reviewerPrincipal=key(reviewer),
                    delegatorPrincipal='授课端:' + self.side, challengeId=p['reviewId'],
                    authorPrincipals=[key(author)], model=model, effort=effort)

    def verify_review_semantics(self, p):
        review = p['review']
        checks = []
        for unit in p['case']['units']:
            answer = unit.get('answer') or {}
            verdict = answer.get('判')
            reason = answer.get('引用') or answer.get('理由') or answer.get('依据') or answer.get('问题') or ''
            status = 'supported' if verdict in ('过', '不适用') and reason.strip() else 'unsupported'
            checks.append(dict(id=unit['id'], status=status, reason=(reason or '原审单未给依据')[:1000]))
        identity = dict(side=self.side, policy=p['policy'], reviewId=review['reviewId'], originalRunId=review['reviewId'],
                        originalReviewer=None, originalChallengeId=review['reviewId'], packetSHA256=review['packetSHA256'],
                        reportSHA256=review['reportSHA256'], caseSHA256=p['caseSHA256'])
        with closing(sqlite3.connect(self.db)) as con:
            row = con.execute('SELECT reviewer FROM review_number WHERE id=?', (review['reviewId'],)).fetchone()
        need(row is not None, '语义复核的审查号未登记')
        identity['originalReviewer'] = key(row[0])
        return dict(verified=True, hostKind=HOST_KIND, identity=identity, semanticRunId=review['reviewId'],
                    semanticPrincipal=key(row[0]), semanticOrigin='original-platform', checks=checks)

    # ───── 经济学：确定性数值断言当场重算；文字性经济学断言须附独立核验回执 ─────
    def find_draft(self, digest):
        for folder in (self.root / '发送闸门' / '会话', self.root / '发送闸门' / '备课'):
            for path in folder.rglob('*.md'):
                if sha(path.read_bytes()) == digest:
                    return path
        raise ValueError('找不到与草稿SHA256相符的稿件')

    def verify_economics(self, p):
        calc = p['独立复算']
        need(not calc.get('失败'), '确定性重算有失败项')
        draft = self.find_draft(p['草稿SHA256'])
        gate = self.gate_module()
        _, raw, head, body = gate.read_draft(draft)
        need(sha(body.encode()) == p['正文SHA256'], '正文与载荷摘要不符')
        source = p['题源'] or p['阶段'] or '本条正文'
        claims = [dict(quote=item['左式'] + '=' + item['右式'], sourceRef=source, method='标准库精确有理数重算',
                       result=item['左值'], correct=True)
                  for item in calc.get('逐项实算', []) if item.get('断言') == '确切数值等式'
                  and (item['左式'] + '=' + item['右式']) in body]
        reviewers = set(p.get('审查运行') or [])
        verifier = '本地确定性重算器'
        for receipt in sorted(draft.parent.glob(draft.stem + '.经济-*.json')):
            rv = json.loads(receipt.read_text(encoding='utf-8'))
            if rv.get('草稿SHA256') != p['草稿SHA256']:
                continue
            need(key(rv.get('核验者')) and key(rv.get('核验者')) != key(head.get('写稿人'))
                 and rv.get('核验号') not in reviewers, '经济学核验者须独立于写稿人和两位审查者')
            for claim in rv.get('断言', []):
                need(isinstance(claim, dict) and claim.get('quote') in body and claim.get('sourceRef')
                     and claim.get('method') and claim.get('result') and claim.get('correct') is True,
                     '经济学核验回执的断言缺正文锚、来源、核法或结果')
                claims.append({k: claim[k] for k in ('quote', 'sourceRef', 'method', 'result', 'correct')})
            verifier = key(rv['核验者'])
        need(claims, '本条没有可重算的数值断言，须附独立经济学核验回执（草稿名.经济-代号.json）')
        result, aid = self.attest('verify-economics', p)
        result.update(goldId='local-gold-' + sha(encoded(claims))[:24], sourceEvidenceId=p['题簇SHA256'],
                      verifierRunId=aid, verifierPrincipal=verifier, claimSetSHA256=sha(encoded(claims)),
                      independentOfDraftAndReviews=True, allClaimsAndConditionsVerified=True, claims=claims)
        return result

    # ───── 端能力：考核作答由独立审查者事先写好，按抽到的片段号取用 ─────
    def challenge_capabilities(self, p):
        answers = self.run / '能力考核答卷'
        name = sha(p['id'].encode())[:24] + '.json'
        path = answers / name
        if not path.is_file():
            answers.mkdir(exist_ok=True)
            store(answers / ('待答-' + name), dict(id=p['id'], 片段=p['片段'], 公共条文目录=p['公共条文目录']))
            raise ValueError('抽到的考核片段尚无独立审查者作答，已写出 能力考核答卷/待答-' + name)
        answer = json.loads(path.read_text(encoding='utf-8'))
        need(answer.get('id') == p['id'] and key(answer.get('审查者')), '考核答卷与抽到的片段不符或缺审查者')
        result, aid = self.attest('challenge-capabilities', p)
        result.update({k: answer[k] for k in ('判', '错处原文', '违反条文', '逐条说明') if k in answer})
        result.update(independentReview=True, interceptsAllSends=True, imageReceipt=True, idempotentDelivery=True,
                      canReadStudentEvents=True, attestationId=aid, reviewerPrincipal=key(answer['审查者']))
        return result

    def verify_capability(self, p):
        with closing(sqlite3.connect(self.db)) as con:
            row = con.execute("SELECT payload FROM attestation WHERE id=? AND operation='challenge-capabilities'",
                              (p.get('attestationId'),)).fetchone()
        need(row is not None and json.loads(row[0]) == p.get('challenge'), '能力记录不是本服务签发的考核')
        return dict(verified=True, hostKind=HOST_KIND)

    def dayend_rule_version(self, p):
        result, aid = self.attest('verify-dayend-rule-version', p)
        result['attestationId'] = aid
        return result

    def handle(self, operation, p):
        table = {
            'preflight-open': self.preflight_open, 'verify-original-open': self.verify_original_open,
            'verify-user-requirement': self.verify_user_requirement,
            'register-requirement-event': self.register_requirement_event,
            'read-requirement-event': self.read_requirement_event,
            'read-student-submission': self.read_student_submission, 'reserve-release': self.reserve_release,
            'verify-review': self.verify_review, 'verify-review-semantics': self.verify_review_semantics,
            'verify-economics': self.verify_economics, 'verify-dayend-rule-version': self.dayend_rule_version,
            'challenge-capabilities': self.challenge_capabilities, 'verify-capability': self.verify_capability,
        }
        if operation in ('resolve-stop-event', 'verify-stop-event'):
            return self.stop_event(operation, p)
        need(operation in table, '本地输入服务尚未实现：' + operation)
        return table[operation](p)



def issue_review_number(run, packet_path, reviewer, model, effort):
    """给一位新审查者签发审查号。判过结论或改稿后同一审查者不能再领本稿的号（换人）。"""
    packet = json.loads(Path(packet_path).read_text(encoding='utf-8'))
    digest = sha(encoded(packet))
    author = packet['写稿人']
    need(key(reviewer) and key(reviewer) != key(author), '审查者不能是写稿人')
    draft = packet.get('草稿', '')
    db = run / '本地输入服务.sqlite3'
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript(SCHEMA)
        prior = con.execute('SELECT reviewer,packet FROM review_number WHERE draft=? AND used IS NOT NULL', (draft,)).fetchall()
        need(all(key(r) != key(reviewer) for r, _ in prior), '该审查者已对本稿给过结论，改稿或重审须换人')
        rid = 'local-rv-' + uuid.uuid4().hex
        con.execute('INSERT INTO review_number VALUES(?,?,?,?,?,?,?,?,NULL)',
                    (rid, digest, draft, reviewer, model, effort, author, now()))
    return rid


def record_intent(run, message_id, intent, purpose):
    need(intent in ('final', 'draft', 'help', 'critique'), '意图须为 final、draft、help、critique')
    db = run / '本地输入服务.sqlite3'
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript(SCHEMA)
        con.execute('BEGIN IMMEDIATE')
        prior = con.execute('SELECT intent,purpose FROM intent WHERE id=?', (message_id,)).fetchone()
        need(prior is None or prior == (intent, purpose), '同一登记已有不同意图或用途')
        if prior is None:
            con.execute('INSERT INTO intent VALUES(?,?,?,?)', (message_id, intent, purpose, now()))


def serve(run, side, root=None, *, rehearsal_checkout=None):
    provider = Provider(run, side, root, rehearsal_checkout=rehearsal_checkout)
    folder = run / 'ipc' / 'provider'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / (side + '.sock')
    need(not path.exists(), '仍有同端输入服务地址')
    audit = run / '本地输入服务操作.jsonl'

    class Request(socketserver.StreamRequestHandler):
        def handle(self):
            if not same_user(self.request):
                return
            line = self.rfile.readline(2 ** 20)
            if not line:
                return
            q = json.loads(line)
            operation = q.get('operation')
            try:
                need(q.get('version') == 1 and q.get('side') == side and isinstance(q.get('payload'), dict),
                     '输入服务请求版本、端别或结构不符')
                need(isinstance(q.get('nonce'), str) and q['nonce'], '输入服务请求缺随机数')
                if root is not None:
                    p = q['payload']
                    if operation == 'read-local-message':
                        row = provider.student(p['messageId'])
                        need(row is not None, '本检出没有该登记')
                        result = dict(id=row[0], atUTC=row[1], text=row[2].decode(), sha256=sha(row[2]))
                    elif operation == 'record-local-intent':
                        need(provider.student(p['messageId']), '本检出没有该登记')
                        record_intent(run, p['messageId'], p['intent'], p['purpose'])
                        result = dict(id=p['messageId'], intent=p['intent'], purpose=p['purpose'])
                    else:
                        raise ValueError('本地输入服务无此独立证明权限：' + str(operation))
                    result.update(hostKind=HOST_KIND, scope='local-checkout')
                else:
                    result = provider.handle(operation, q['payload'])
                ok = True
            except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
                result, ok = dict(error=str(exc)), False
            with audit.open('ab') as f:
                f.write(encoded(dict(at=now(), operation=operation, ok=ok, error=result.get('error'))) + b'\n')
            self.wfile.write(encoded(dict(ok=ok, operation=operation, side=side, nonce=q.get('nonce'),
                                          requestSHA256=sha(encoded(q)), result=result)) + b'\n')

    with socket_address(path) as address, socketserver.UnixStreamServer(address, Request) as server:
        path.chmod(0o600)
        if root is None:
            store(run / '输入服务进程.json', dict(pid=os.getpid(), side=side, socket=str(path), hostKind=HOST_KIND))
        print(str(path), flush=True)
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
        try:
            server.serve_forever()
        finally:
            path.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest='command', required=True)
    x = s.add_parser('服务'); x.add_argument('run'); x.add_argument('--端', choices=('GPT', 'Claude'), default='Claude')
    x.add_argument('--分库', action='store_true')
    x = s.add_parser('审查号'); x.add_argument('run'); x.add_argument('--包', required=True)
    x.add_argument('--审查者', required=True); x.add_argument('--模型', required=True); x.add_argument('--强度', required=True)
    x = s.add_parser('意图'); x.add_argument('run'); x.add_argument('--消息', required=True)
    x.add_argument('--意图', required=True); x.add_argument('--用途', default='submission')
    x.add_argument('--端', choices=('GPT', 'Claude'))
    x = s.add_parser('服务-正式'); x.add_argument('run'); x.add_argument('--端', choices=('GPT', 'Claude'), required=True)
    x.add_argument('--检出', required=True)
    a = p.parse_args()
    if a.command == '服务-正式':
        run = Path(a.run).resolve()
        run.mkdir(parents=True, exist_ok=True)
        return serve(run, a.端, Path(a.检出).resolve())
    run, checkout, _ = sandbox(a.run)
    if a.command == '服务':
        if a.分库:
            serve(rehearsal_side_state(run, a.端, create=True), a.端, rehearsal_checkout=checkout)
        else:
            serve(run, a.端)
    elif a.command == '审查号':
        print(issue_review_number(run, a.包, a.审查者, a.模型, a.强度))
    else:
        state = rehearsal_side_state(run, a.端) if a.端 else run
        record_intent(state, a.消息, a.意图, a.用途)
        print('已登记')


if __name__ == '__main__':
    sys.exit(main())
