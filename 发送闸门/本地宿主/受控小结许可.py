"""仓外 SQLite 对端的正文实收与小结单次许可。"""
from contextlib import closing
from datetime import datetime
import json
import sqlite3
from uuid import uuid4


def need(ok, message):
    if not ok:
        raise ValueError(message)


def prepare(connection):
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS summary_continuation_input (
            student_id TEXT PRIMARY KEY, body_key TEXT NOT NULL, body_id TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS summary_continuation_reservation (
            student_id TEXT PRIMARY KEY, closing_key TEXT UNIQUE NOT NULL, proof BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS summary_continuation_opening (
            opening_id TEXT PRIMARY KEY, day INTEGER NOT NULL, side TEXT NOT NULL,
            student_id TEXT NOT NULL, at TEXT NOT NULL);
    ''')


def capture(db, body_key, body_id, text, now, *, key=None):
    """录入本次受控学生原话，并保存它所回应的实际正文。"""
    need(isinstance(text, str) and text.strip(), '受控继续须有实际用户输入')
    with closing(sqlite3.connect(db)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        result = con.execute('SELECT receipt FROM delivery WHERE key=?', (body_key,)).fetchone()
        need(result and result[0] and json.loads(result[0])['messageId'] == body_id,
             '受控用户原话没有对应的实际正文收件')
        message_id = 'test-student-summary-' + (key or uuid4().hex)
        previous = con.execute('SELECT student.at,student.body,summary_continuation_input.body_key, '
                               'summary_continuation_input.body_id FROM student LEFT JOIN summary_continuation_input '
                               'ON student.id=summary_continuation_input.student_id WHERE student.id=?',
                               (message_id,)).fetchone()
        if previous is None:
            accepted = now()
            con.execute('INSERT INTO student VALUES (?,?,?)', (message_id, accepted, text.encode()))
            con.execute('INSERT INTO student_label VALUES (?,?)', (message_id, '[测试]'))
            con.execute('INSERT INTO summary_continuation_input VALUES (?,?,?)', (message_id, body_key, body_id))
        else:
            need(previous[1:] == (text.encode(), body_key, body_id), '同一输入键已有不同原话或正文')
            accepted = previous[0]
    return dict(messageId=message_id, acceptedAtUTC=accepted)


def original(con, binding, receiver, *, require_current):
    body = binding['bodyRelease']
    combined = body.get('combinedAssessment')
    trigger = receiver.layout_gate.summary_continuation_trigger(binding)
    claim = con.execute('SELECT student.at,student.body,summary_continuation_input.body_key, '
                        'summary_continuation_input.body_id FROM student JOIN summary_continuation_input '
                        'ON student.id=summary_continuation_input.student_id WHERE student.id=?',
                        (binding['studentMessageId'],)).fetchone()
    need(claim and claim[2:] == (trigger['key'], trigger['messageId']), '本次用户输入未绑定所引最后原实收消息')
    if require_current:
        latest = con.execute('SELECT id FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
        need(latest == (binding['studentMessageId'],), '所引用户原话已被后续输入替换')
    row = con.execute('SELECT identity,at,receipt FROM delivery WHERE key=?', (body['key'],)).fetchone()
    need(row and row[2], '找不到完整正文的受控实收')
    identity, accepted, rec = json.loads(row[0]), row[1], json.loads(row[2])
    need(identity['side'] == binding['originalSide'] and accepted == body['acceptedAtUTC'] == rec['acceptedAtUTC']
         and rec['messageId'] == body['messageId'] and rec['payloadSHA256'] == body['payloadSHA256'],
         '实收正文的原端、时间、消息或信封不符')
    _, events = receiver.ledger.read(remember=False)
    event = next((candidate for candidate in events if candidate['key'] == body['key']), None)
    need(event and receiver.e.digest(event['record']) == body['releaseSHA256']
         and receiver.e.digest(event) == identity['eventSHA256'], '原小结所引正文与原授权日志不同')
    record = event['record']
    section = record.get('课段')
    if section is None and not require_current:
        section = {'id':binding['sectionId'], 'role':'body', 'complete':True}
    elif section is None and receiver.layout_gate is not None:
        plan = receiver.layout_gate.prepared_plan(record['day'])
        section = receiver.layout_gate.planned_body_segment(record['day'], record['阶段'], record['来源'],
                                                           record['正文SHA256'], plan)
    need(section and section.get('id') == binding['sectionId']
         and section.get('role') == 'body' and section.get('complete') is True,
         '原小结没有对应的已实收完整课段正文')
    for figure in body.get('followingFigures', []):
        following, _ = original_release(con, receiver, figure, events)
        need(not require_current or receiver.layout_gate.summary_companion_figure(
             following, binding['sectionId'], False), '中间图实收不属于当前原课件段')
    for checked in body.get('followingAssessments', []):
        following, _ = original_release(con, receiver, checked['release'], events)
        need(checked.get('frozen') and following['类型'] in (*receiver.layout_gate.CHECK_TYPES, '规范答卷'),
             '中间核答未绑定原接手题的已实收冻结稿')
    for replay in body.get('followingBacktracks', []):
        following, ack = original_release(con, receiver, replay, events)
        need(receiver.layout_gate.sealed_lesson_backtrack(following) and following.get('端') == replay['side']
             and ack.get('acceptedAtUTC') == replay['acceptedAtUTC']
             and datetime.fromisoformat(claim[0]) > datetime.fromisoformat(replay['acceptedAtUTC']),
             '中间回段没有实际实收，或继续早于回段实收')
    if 'legacyQuestion' in body:
        question, _ = original_release(con, receiver, body['legacyQuestion'], events)
        need(question['类型'] == '接手题', '旧独立接手原题没有对应实收')
    if combined is not None:
        feedback, feedback_receipt = original_release(con, receiver, combined, events)
        need(receiver.layout_gate.summary_combined_assessment_identity(feedback, feedback_receipt) == combined,
             '合并核答的原放行、收件时间和规范答卷绑定不符')
        need(datetime.fromisoformat(claim[0]) > datetime.fromisoformat(combined['acceptedAtUTC']),
             '继续早于或等于同条核答和规范答卷实际收件')
    need(datetime.fromisoformat(claim[0]) > datetime.fromisoformat(accepted), '用户输入时间早于或等于正文收件')
    return dict(role='student', messageId=binding['studentMessageId'], text=claim[1].decode(),
                attachmentRefs=[], acceptedAtUTC=claim[0])


def read(receiver, binding):
    need(receiver.layout_gate.summary_continuation_side(binding) == receiver.side, '须向本次用户原话所在端读取继续')
    with closing(sqlite3.connect(receiver.db.as_uri() + '?mode=ro', uri=True)) as con:
        con.execute('BEGIN')
        message = original(con, binding, receiver, require_current=True)
        opening = opened(con, receiver, binding)
    reply = dict(verified=True, readOnly=True, boundPayloadSHA256=receiver.e.digest(binding), bodyDelivered=True,
                 sameConversation=True, afterBodyCompleted=True, currentStudentMessage=True, studentMessage=message,
                 evidenceId=evidence_id(receiver, binding, message, opening))
    if opening is not None:
        reply['openingEvent'] = opening
    if 'combinedAssessment' in binding['bodyRelease']:
        reply['afterCombinedAssessment'] = True
    return reply


def evidence_id(receiver, binding, message, opening):
    fields = dict(binding=binding, message=message)
    if opening is not None:
        fields['openingEvent'] = opening
    return 'test-summary-continuation-' + receiver.e.digest(fields)


def original_release(con, receiver, reference, events):
    key = reference['key']
    row = con.execute('SELECT identity,receipt FROM delivery WHERE key=?', (key,)).fetchone()
    event = next((candidate for candidate in events if candidate['key'] == key), None)
    need(row and row[1] and event and receiver.e.digest(event) == json.loads(row[0])['eventSHA256'],
         '原放行及实际收件不能一起核回')
    record, receipt = event['record'], json.loads(row[1])
    need(receiver.e.digest(record) == reference['releaseSHA256'] and receipt['messageId'] == reference['messageId']
         and receipt['payloadSHA256'] == reference['payloadSHA256'], '原放行身份和收件字节不符')
    return record, receipt


def record_opening(receiver, request, reply, now):
    preflight = request['preflight']
    event_id, day, student_id = reply['openingEventId'], request['current']['day'], preflight['original']
    need(reply.get('verified') is True and isinstance(event_id, str) and event_id
         and type(day) is int and day > 0 and request['current']['side'] == receiver.side
         and reply['userMessageId'] == student_id, '开课事件未绑定实际前检原话')
    with closing(sqlite3.connect(receiver.db)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        origin = con.execute('SELECT body FROM student WHERE id=?', (student_id,)).fetchone()
        need(origin and origin[0].decode() == preflight['request']['words'], '开课事件缺受控端实际原话')
        earlier = con.execute('SELECT day,side,student_id FROM summary_continuation_opening WHERE opening_id=?',
                              (event_id,)).fetchone()
        need(earlier in (None, (day, receiver.side, student_id)), '同一开课事件已绑定其他课次或原话')
        if earlier is None:
            con.execute('INSERT INTO summary_continuation_opening VALUES (?,?,?,?,?)',
                        (event_id, day, receiver.side, student_id, now()))


def opened(con, receiver, binding):
    segment = binding['segment']
    reference = segment.get('openRelease')
    if reference is None:
        return None
    open_event = segment['openEvent']
    row = con.execute('SELECT day,side,at FROM summary_continuation_opening WHERE opening_id=?', (open_event,)).fetchone()
    need(row and row[:2] == (binding['day'], reference['side']), '续段缺原受控开课事件')
    _, events = receiver.ledger.read(remember=False)
    record, _ = original_release(con, receiver, reference, events)
    need(record['类型'] == '接手报告' and record['宿主开课事件'] == open_event and record['端'] == reference['side'],
         '续段接手报告没有对应本次实际开课事件')
    return dict(openingEventId=open_event, openingRelease=reference, openedAtUTC=row[2])


def reserve(con, receiver, request):
    proof = request.get('summaryContinuationProof')
    if request['intent']['type'] != '小结':
        need(proof is None, '当前非小结，不能预约继续凭据')
        return None
    need(isinstance(proof, dict), '小结须有当次继续凭据')
    binding = proof['binding']
    target = binding['closing']
    need(target['side'] == receiver.side
         and target['key'] == request['key'] and target['stage'] == request['intent']['stage']
         and target['draftSHA256'] == request['intent']['draftSHA256']
         and target['bodySHA256'] == request['intent']['bodySHA256']
         and target['payloadSHA256'] == receiver.e.digest(request['wire']), '小结许可与预约目标不同')
    message = original(con, binding, receiver, require_current=True)
    opening = opened(con, receiver, binding)
    need(receiver.layout_gate is not None, '缺受控端小结原话核验程序')
    receiver.layout_gate.summary_continuation_message(binding, message, opening)
    expected = dict(binding=binding, studentMessage=message, evidenceId=evidence_id(receiver, binding, message, opening))
    if opening is not None:
        expected['openingEvent'] = opening
    need(proof == expected, '小结继续凭据与受控原始输入不符')
    wanted = (binding['studentMessageId'], target['key'], receiver.e.encoded(proof))
    existing = con.execute('SELECT student_id,closing_key,proof FROM summary_continuation_reservation '
                           'WHERE student_id=? OR closing_key=?', wanted[:2]).fetchall()
    need(existing in ([], [wanted]), '该用户继续事件已预约其他小结或当前编号已预约另一用户输入')
    if not existing:
        con.execute('INSERT INTO summary_continuation_reservation VALUES (?,?,?)', wanted)
    return receiver.e.digest(proof)


def deliver(con, receiver, record, payload, *, already_accepted):
    proof = record.get('小结继续凭据')
    provided = payload.get('summaryContinuationSHA256')
    if record['类型'] != '小结':
        need(proof is None and provided is None, '当前非小结，不能实际消费继续凭据')
        return None
    need(isinstance(proof, dict) and provided == receiver.e.digest(proof), '小结的实际放行凭据与信封不同')
    stored = con.execute('SELECT student_id,proof FROM summary_continuation_reservation WHERE closing_key=?',
                         (payload['key'],)).fetchone()
    binding = proof['binding']
    need(stored == (binding['studentMessageId'], receiver.e.encoded(proof)), '缺少该小结的单次原预约')
    if not already_accepted:
        actual = original(con, binding, receiver, require_current=True)
        need(actual == proof['studentMessage'] and opened(con, receiver, binding) == proof.get('openingEvent'),
             '小结送达前用户已另有输入，或原话及续段凭据有变')
    return provided


def replay(receiver, request):
    proof = request['proof']
    binding = proof['binding']
    key = binding['closing']['key']
    with closing(sqlite3.connect(receiver.db.as_uri() + '?mode=ro', uri=True)) as con:
        con.execute('BEGIN')
        original_message = original(con, binding, receiver, require_current=False)
        need(original_message == proof['studentMessage'] and opened(con, receiver, binding) == proof.get('openingEvent')
             and receiver.layout_gate.summary_continuation_side(binding) == receiver.side,
             '原小结继续消息不能从原端读回')
        row = con.execute('SELECT identity,receipt FROM delivery WHERE key=?', (key,)).fetchone()
        need(row and row[1], '原小结未完整实收')
        _, events = receiver.ledger.read()
        event = next((candidate for candidate in events if candidate['key'] == key), None)
        need(event and request['releaseSHA256'] == receiver.e.digest(event['record'])
             and receiver.e.digest(event) == json.loads(row[0])['eventSHA256'], '小结放行原版未核回')
        rec = json.loads(row[1])
        need(rec['messageId'] == request['receiptMessageId'] and rec['summaryContinuationSHA256'] ==
             deliver(con, receiver, event['record'], dict(key=key, summaryContinuationSHA256=receiver.e.digest(proof)),
                     already_accepted=True), '继续原消息、授权日志与小结实收回执不符')
    return dict(verified=True, readOnly=True, sameOriginalMessage=True, boundPayloadSHA256=receiver.e.digest(request))
