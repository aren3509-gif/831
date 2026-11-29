"""仓外收件端。真收存、实际Chromium解码呈现和按原授权只读查回。"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import secrets
import signal
import socket
import socketserver
import sqlite3
import stat
import struct
import subprocess
import threading
import uuid

from 隔离 import socket_address,same_user,BRANCH,RUNTIME,encoded,git,need,read,rel,rehearsal_side_state,sandbox,sha,sha_file,store
from 闸门启动 import module
import 可见排版
import 受控小结许可


def now():
    return datetime.now(timezone.utc).isoformat()


CLOCK_EXEMPT_TYPES = ('收口', '事务', '接手报告')
RELEASE_SEPARATOR = '\n\n'
RELEASE_NUMBER = r'第[0-9]+天·第[0-9]+条'
RELEASE_NUMBER_LINE = re.compile(rf'✅ 第[^\r\n]*|[^ \t\r\n]*[ \t]*{RELEASE_NUMBER}')
COMPLETE_RELEASE_NUMBER_LINE = re.compile(rf'(?:[^ \t\r\n][\ufe0e\ufe0f]?[ \t]+)?[ \t]*{RELEASE_NUMBER}')


def release_footer(day, number):
    return f'{RELEASE_SEPARATOR}✅ 第{day}天·第{number}条'


def release_classroom_number(record, fallback):
    number = record.get('课堂条号', fallback) if record is not None else fallback
    need(type(number) is int and 0 < number <= fallback, '原放行的课堂条号无效')
    return number


def teaching_deadline(value):
    need(isinstance(value, str) and value, '教学预约缺有效UTC截止')
    stamp = datetime.fromisoformat(value)
    need(stamp.utcoffset() == timezone.utc.utcoffset(stamp), '教学截止须为UTC')
    return stamp


def connection(db,read_only=False):
    return sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) if read_only else sqlite3.connect(db)


def sync_path(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_received_receipt(raw, key):
    message = f'受控收件回执格式不符：{key}'
    need(type(raw) is bytes, message)
    try:
        receipt = json.loads(raw)
        canonical = encoded(receipt)
    except (ValueError, RecursionError) as exc:
        raise ValueError(message) from exc
    need(isinstance(receipt, dict) and raw == canonical, message)
    return receipt


def verify_received_presentation(key, receipt, payload_sha, attachments):
    mid = receipt.get('messageId')
    need(type(mid) in (int, str) and mid, f'受控收件号无效：{key}')
    need(receipt.get('payloadSHA256') == payload_sha, f'受控收件回执与原信封散列不同：{key}')
    need(receipt.get('delivered') is True and receipt.get('noUnapprovedEvents') is True,
         f'受控收件回执未确认合规投递：{key}')
    need(receipt.get('displayedAttachments') == attachments,
         f'受控收件回执与原信封的有序附件不同：{key}')


def verify_received_media(con, key, attachments):
    expected = {i: item['sha256'] for i, item in enumerate(attachments)}
    stored = con.execute('SELECT indexInMessage,content FROM media WHERE key=? ORDER BY indexInMessage', (key,))
    actual = {i: sha(content) if type(content) is bytes else None for i, content in stored}
    details = [f'第{i + 1}张缺失' for i in expected if i not in actual]
    details.extend(f'第{i + 1}张顺序或字节不同' for i in sorted(expected.keys() & actual.keys())
                   if expected[i] != actual[i])
    details.extend(f'多出图位 {i}' for i in actual if i not in expected)
    need(not details, f'受控收件中实际附件数量、顺序或字节与信封不同：{key}（{"、".join(details)}）')


class ReceivedRangeError(ValueError):
    def __init__(self, day, rows, missing, errors, unavailable):
        self.checked = tuple(f'release:{day}:{number}' for number, *_ in rows)
        self.missing = dict(missing)
        self.errors = {key: tuple(messages) for key, messages in errors.items()}
        self.unavailable = dict(unavailable)
        checked = '、'.join(self.checked) or '无'
        absent = '；'.join(f'{key}（{reason}）' for key, reason in self.missing.items()) or '无'
        faults = '；'.join(dict.fromkeys(message for messages in self.errors.values() for message in messages)) or '无'
        pending = '；'.join(f'{key}（{reason}）' for key, reason in self.unavailable.items())
        summary = f'本地受控收件核回未通过。已核：{checked}。缺项：{absent}。错误：{faults}'
        super().__init__(summary + (f'。待核独立来源：{pending}' if pending else ''))


def complete_received_range(day, rows, missing, errors, unavailable=None):
    unavailable = unavailable or {}
    blocked = set(missing) | set(errors) | set(unavailable)
    checked = [row for row in rows if f'release:{day}:{row[0]}' not in blocked]
    if blocked:
        raise ReceivedRangeError(day, checked, missing, errors, unavailable)
    return checked


def collect_received_range(con, day, first, proofs, recovered, records=None):
    """验一日实收，旧段可缺。当前段缺项和实存行错项分别记录。"""
    need(type(first) is int and 0 <= first < len(proofs), '受控收件核回缺有效开课段')
    rows, old_order, current_order = [], [], []
    seen, missing, errors, texts = {}, {}, {}, {}
    expected = {f'release:{day}:{n}': n for n in range(first + 1, len(proofs) + 1)}
    query = 'SELECT key,at,receipt,identity,wire FROM delivery ORDER BY rowid'
    for key, at, receipt, identity, wire in con.execute(query):
        match = re.fullmatch(r'release:([1-9][0-9]*):([1-9][0-9]*)', key) if isinstance(key, str) else None
        if match is None:
            errors.setdefault(key, []).append(f'受控收件库有无法归属的投递行：{key!r}')
            continue
        try:
            row_day, number = map(int, match.groups())
        except ValueError:
            errors.setdefault(key, []).append(f'受控收件库有无法归属的投递行：{key!r}')
            continue
        original = None
        if receipt is not None:
            try:
                original = read_received_receipt(receipt, key)
                mid = original.get('messageId')
                if mid is not None:
                    need(type(mid) in (int, str) and mid, f'受控收件号无效：{key}')
                    prior = seen.setdefault(mid, key)
                    if prior != key:
                        conflict = f'受控收件号跨放行重复：{prior}、{key}'
                        errors.setdefault(prior, []).append(conflict)
                        errors.setdefault(key, []).append(conflict)
            except ValueError as exc:
                errors.setdefault(key, []).append(str(exc))
        if row_day < day or (row_day == day and number <= first):
            if current_order:
                errors.setdefault(key, []).append(f'当前段开始后出现旧段收件：{key}')
            if row_day < day:
                continue
            old_order.append(number)
        elif key in expected:
            current_order.append(number)
        else:
            errors.setdefault(key, []).append(f'受控收件比本段放行多或日号不同：{key}')
            continue

        proof = proofs[number - 1]
        record = records[number - 1] if records is not None else None
        if receipt is None:
            missing[key] = '缺呈现回执'
        problems, text = received_row_problems(con, key, at, original, identity, wire, proof, number in recovered, record)
        if problems:
            errors.setdefault(key, []).extend(problems)
        if text is not None:
            texts[key] = text
        rows.append((number, at, original, identity))

    present = set(current_order)
    for key, number in expected.items():
        if number not in present:
            missing[key] = '整条未收'
    for order in (old_order, current_order):
        for number, ordered in zip(order, sorted(order), strict=True):
            if number != ordered:
                key = f'release:{day}:{number}'
                errors.setdefault(key, []).append(f'受控收件入列顺序不同：应为 release:{day}:{ordered}，实为 {key}')
    return rows, missing, errors, texts


def received_row_problems(con, key, at, original, identity, wire, proof, recovered, record):
    problems = []
    text = None
    payload_sha = proof.get('payloadSHA256')
    attachments = proof.get('displayedAttachments')
    valid_attachments = isinstance(attachments, list) and all(
        isinstance(item, dict) and isinstance(item.get('sha256'), str) for item in attachments)
    if not valid_attachments:
        problems.append(f'原放行回执缺有效的有序附件清单：{key}')
    try:
        stored_identity = json.loads(identity)
        need(isinstance(stored_identity, dict) and stored_identity.get('key') == key and
             stored_identity.get('payloadSHA256') == payload_sha and stored_identity.get('remoteRef') == BRANCH and
             stored_identity.get('summaryContinuationSHA256') == proof.get('summaryContinuationSHA256'),
             '身份不符')
        if record is not None and (stored_identity.get('side') != record.get('端') or
                                   stored_identity.get('reservation') != record.get('宿主预留')):
            problems.append(f'受控收件持久授权端别或预约与原放行不同：{key}')
    except (TypeError, ValueError, RecursionError):
        problems.append(f'受控收件持久授权身份与原放行编号、信封、日志分支或继续凭据冲突：{key}')
    if type(wire) is not bytes or sha(wire) != payload_sha:
        problems.append(f'受控收件信封字节与原放行不同（正文、编号或有序附件）：{key}')
    try:
        envelope = json.loads(wire)
        _, row_day, number = key.split(':')
        need(isinstance(envelope, dict) and isinstance(envelope.get('text'), str), '正文信封格式不符')
        text = envelope['text']
        number = release_classroom_number(record, int(number))
        if not text.endswith(release_footer(row_day, number)):
            problems.append(f'受控收件正文末尾放行编号不同：{key}')
        need(isinstance(envelope.get('attachments'), list), '附件信封格式不符')
        if valid_attachments and envelope['attachments'] != attachments:
            problems.append(f'受控收件信封附件项目、图位或顺序与原放行不同：{key}')
    except (TypeError, ValueError, RecursionError):
        problems.append(f'受控收件信封格式不符：{key}')
    if valid_attachments:
        try:
            verify_received_media(con, key, attachments)
        except ValueError as exc:
            problems.append(str(exc))

    if original is None:
        return problems, text
    if original.get('messageId') != proof.get('messageId'):
        problems.append(f'受控收件号与原放行不同：{key}')
    try:
        verify_received_presentation(key, original, payload_sha, attachments)
    except ValueError as exc:
        problems.append(str(exc))
    try:
        need(all(original.get(field) == proof.get(field)
                 for field in ('teachingDeadlineUTC', 'acceptedAtUTC', 'summaryContinuationSHA256')) and
             ('acceptedAtUTC' not in original or datetime.fromisoformat(original['acceptedAtUTC']) == datetime.fromisoformat(at)),
             '字段或时刻不同')
    except (TypeError, ValueError):
        problems.append(f'受控收件实际入库时刻、截止或核回凭据不符：{key}')
    if recovered:
        try:
            need(datetime.fromisoformat(proof['recoveredAt']) >= datetime.fromisoformat(at), '核回早于入库')
        except (KeyError, TypeError, ValueError):
            problems.append(f'接管核回时间无效或早于实际入库：{key}')
    elif original != proof:
        problems.append(f'原放行的收件回执不同：{key}')
    return problems, text


def received_range(con, day, first, proofs, recovered=()):
    """只在整批核回通过后交出供后继使用的行。"""
    rows, missing, errors, _ = collect_received_range(con, day, first, proofs, recovered)
    return complete_received_range(day, rows, missing, errors)


def release_identity(event, commit, side, continuation_sha=None):
    record = event['record']
    identity = dict(side=side, key=event['key'], reservation=record['宿主预留'],
                    eventSHA256=sha(encoded(event)), payloadSHA256=record['投递SHA256'],
                    releaseCommit=commit, remoteRef=BRANCH)
    if continuation_sha is not None:
        identity['summaryContinuationSHA256'] = continuation_sha
    return identity


def add_missing(missing, key, reason):
    missing[key] = missing[key] + '、' + reason if key in missing else reason


def first_difference(expected, actual):
    return next((i for i, (left, right) in enumerate(zip(expected, actual)) if left != right),
                min(len(expected), len(actual)))


def text_position(text, offset):
    line = text.count('\n', 0, offset) + 1
    column = offset - text.rfind('\n', 0, offset)
    return f'第{line}行第{column}字符'


def line_break_boundaries(text, end):
    """从末端往前，每计入一处换行就保留一个原始字符位置。"""
    boundaries = [end]
    while end and text[end - 1] in '\r\n':
        end -= 1
        if text[end] == '\n' and end and text[end - 1] == '\r':
            end -= 1
        boundaries.append(end)
    return boundaries


def terminal_number_boundaries(text, body=None):
    start = max(text.rfind('\n'), text.rfind('\r')) + 1
    if not start:
        return []
    boundaries = line_break_boundaries(text, start)
    line = text[start:]
    known_body = body is not None and len(body) in boundaries[1:] and text.startswith(body)
    if COMPLETE_RELEASE_NUMBER_LINE.fullmatch(line):
        return boundaries
    if (len(boundaries) > 2 or known_body) and RELEASE_NUMBER_LINE.fullmatch(line):
        return boundaries
    return []


def body_difference_problem(key, body, text, boundary, *, certain_boundary):
    common_body = text[:boundary]
    if common_body == body:
        return []
    offset = first_difference(body, common_body)
    if not certain_boundary and offset == boundary:
        return []
    return [f'受控收件正文与独立原放行不同：{key}'
            f'（首个差异在{text_position(text, offset)}）']


def received_text_problems(key, body, text):
    """正文和尾标分别核对。位置按 Unicode 字符计，报告中不保留原文。"""
    _, day, number = key.split(':')
    footer = release_footer(day, number)
    expected_text = body + footer
    if text == expected_text:
        return []
    if text == body:
        return [f'受控收件缺正文末尾放行编号：{key}（从{text_position(text, len(text))}起缺失）']

    boundaries = terminal_number_boundaries(text, body)
    if not boundaries:
        position = text_position(text, first_difference(expected_text, text))
        return [f'受控收件正文无法单独核对，末尾放行编号边界不清：{key}'
                f'（实收全文首个差异在{position}；从此处至末尾的正文、编号归属待核）']

    source_breaks = len(line_break_boundaries(body, len(body))) - 1
    received_breaks = len(boundaries) - 1
    expected_separator = len(RELEASE_SEPARATOR)
    # 候选只移动编号行前的换行。用总增删最少的全部分法保留相同成本的归属。
    # 对分隔中的 k 个换行，成本为 |实收换行-原正文换行-k| + |k-原分隔换行|。
    balance = received_breaks - source_breaks
    fewest = max(1, min(expected_separator, balance))
    most = min(received_breaks, max(expected_separator, balance))
    left, right = boundaries[most], boundaries[fewest]
    number_start = boundaries[0]

    # 末行也可能只是原正文中的类尾标。只对所有分法都包含的正文作确定诊断。
    literal = terminal_number_boundaries(body.rstrip('\r\n'))
    if literal and right < len(body) and not text[:right].rstrip('\r\n').endswith(body[literal[-1]:].rstrip('\r\n')):
        problems = body_difference_problem(key, body, text, left, certain_boundary=False)
        position = text_position(text, first_difference(expected_text, text))
        problems.append(f'受控收件末尾放行编号边界不清：{key}（实收全文首个差异在{position}；'
                        f'从{text_position(text, left)}至末尾的正文、编号归属待核）')
        return problems

    problems = body_difference_problem(key, body, text, left, certain_boundary=left == right)
    if left != right:
        latest_body = text_position(text, right)
        missing_body_breaks = source_breaks - (received_breaks - fewest)
        if missing_body_breaks > 0:
            problems.append(f'受控收件正文末尾至少缺{missing_body_breaks}个换行：{key}（最晚正文边界为{latest_body}）')
        problems.append(f'受控收件编号前换行归属待核：{key}（从{text_position(text, left)}起至'
                        f'{latest_body}前的换行可属于正文或分隔）')

    number, received_number = footer[expected_separator:], text[number_start:]
    separator = text[left:number_start]
    if left == right and separator != RELEASE_SEPARATOR:
        offset = left + first_difference(RELEASE_SEPARATOR, separator)
        label = '末尾放行编号' if number == received_number else '末尾放行编号前分隔'
        problems.append(f'受控收件{label}与独立原放行不同：{key}（首个差异在{text_position(text, offset)}）')
    if received_number != number:
        offset = number_start + first_difference(number, received_number)
        problems.append(f'受控收件末尾放行编号与独立原放行不同：{key}（首个差异在{text_position(text, offset)}）')
    return problems


def confirmed_range(con, root, sess, first, proofs, read_origins):
    day = sess['day']
    recovered = {r['record']: r for r in sess.get('接管回执', [])}
    rows, missing, errors, texts = collect_received_range(con, day, first, proofs, recovered, sess['releases'])
    unavailable = {}
    if rows:
        try:
            originals = read_origins()
        except ValueError as exc:
            unavailable = {f'release:{day}:{num}': str(exc) for num, *_ in rows}
        else:
            for num, _, _, identity in rows:
                key = f'release:{day}:{num}'
                if key not in originals:
                    add_missing(missing, key, '独立放行日志缺本条原事件')
                    continue
                event, commit = originals[key]
                record = event['record']
                if record != sess['releases'][num - 1]:
                    errors.setdefault(key, []).append(f'独立日志的原放行记录与会话不符：{key}')
                if key in texts:
                    text_problems = received_text_problems(key, event['body'], texts[key])
                    if text_problems:
                        errors.setdefault(key, []).extend(text_problems)
                conflicts = release_identity_conflicts(identity, event, commit)
                if conflicts:
                    errors.setdefault(key, []).append(f'受控收件持久授权身份与独立原放行冲突：{key}（{conflicts}）')
    for num, *_ in rows:
        if num in recovered:
            key, shot = f'release:{day}:{num}', recovered[num]
            try:
                if sha_file(rel(root, shot['截图'])) != shot['sha256']:
                    errors.setdefault(key, []).append(f'接管截图与原记录字节不符：{key}')
            except (OSError, KeyError):
                add_missing(missing, key, '缺可读取的原接管截图或其散列')
            except (TypeError, ValueError) as exc:
                errors.setdefault(key, []).append(f'接管截图引用错误：{key}（{exc}）')
    return complete_received_range(day, rows, missing, errors, unavailable)


def release_identity_conflicts(raw_identity, event, commit):
    record = event['record']
    try:
        actual = json.loads(raw_identity)
        if not isinstance(actual, dict):
            return '身份格式'
        proof = 受控小结许可.continuation_proof(record)
        continuation = sha(encoded(proof)) if proof is not None else None
        expected = release_identity(event, commit, record['端'], continuation)
    except (TypeError, ValueError, KeyError, RecursionError):
        return '原放行或实收身份字段格式'
    absent = object()
    return '、'.join(field for field in sorted(expected.keys() | actual.keys())
                    if actual.get(field, absent) != expected.get(field, absent))


def prepare(db):
    with closing(connection(db)) as con, con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS reservation(key TEXT PRIMARY KEY, reservation TEXT NOT NULL, wire BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS delivery(key TEXT PRIMARY KEY, identity BLOB NOT NULL, wire BLOB NOT NULL, at TEXT NOT NULL, receipt BLOB);
        CREATE TABLE IF NOT EXISTS delivery_presentation_guard(key TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS reservation_clock(key TEXT PRIMARY KEY, deadlineUTC TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reservation_reissue(key TEXT PRIMARY KEY, bindingSHA256 TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS media(key TEXT NOT NULL, indexInMessage INTEGER NOT NULL, content BLOB NOT NULL,
               mime TEXT NOT NULL, PRIMARY KEY(key,indexInMessage));
        CREATE TABLE IF NOT EXISTS student(id TEXT PRIMARY KEY, at TEXT NOT NULL, body BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS student_label(id TEXT PRIMARY KEY, label TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS student_context(id TEXT PRIMARY KEY, binding BLOB NOT NULL, media BLOB NOT NULL);
        """)
        受控小结许可.prepare(con)


def student(run,body,key=None,question=None,attachments=(),reading=False,label=None,formal_root=None,ledger=None,*,checkout=None):
    """登记一条学生/用户消息。演练须标[测试]；正式模式（formal_root）登记真实原话，原样入库。"""
    if formal_root is not None:
        need(body.strip() or attachments,'消息须有实际内容')
        text=body
    elif label is None:
        need(body.startswith('[测试]') and (body[4:].strip() or attachments),'学生事件须明确标为[测试]并有实际内容')
        text='' if not body[4:].strip() else body
    else:
        need(label=='[测试]' and body.strip() and not question and not attachments and not reading,
             '独立测试标注仅用于仓外口令原话')
        text=body
    db=run/'收件.sqlite3'
    prepare(db)
    id=('student-' if formal_root is not None else 'test-student-')+(key or uuid.uuid4().hex)
    context, media = None, []
    if question:
        root=formal_root or checkout or run/'checkout'
        if ledger is None:
            witness=run/'收件独立检出'
            need(witness.is_dir(),'尚未启动受控收件端')
            e=module(root/'发送闸门/放行证据.py','student_delivery_evidence')
            ledger=e.Ledger(witness)
        _,events=ledger.read()
        event=next((e for e in events if e.get('key')==question and e.get('kind')=='release'),None)
        need(event,'须回复实际授权的题面或带接手题的讲解')
        record=event['record']
        stage,day=record['阶段'],record['day']
        runtime=read(root/RUNTIME)
        if record.get('接手题绑定'):
            gate=module(root/'发送闸门.py','student_inline_question')
            stages=gate.question_release_stages(record)
            open_stages=[s for s in stages if (a:=runtime.get('activeAttempts',{}).get(s,{})).get('attemptId')
                         and a.get('writeClosed') is not True]
            paired=open_stages or (list(stages) if reading else [])
            need(len(paired)==1 and gate.sha_text(event['body'])==record['正文SHA256'],
                 '实际讲解信封没有唯一可回答的内嵌接手阶段')
            stage=paired[0]
        elif reading and record['类型']=='讲解':
            gate=module(root/'发送闸门.py','student_reading_plan')
            plan=list(gate.prepared_plan(day).values())
            paired=[b['stage'] for a,b in zip(plan,plan[1:]) if a['kind']=='讲解' and a['stage']==stage
                    and a['source']==record.get('来源') and b['kind']=='接手题']
            need(len(paired)==1,'所答讲解不是唯一甲型接手题紧前一条')
            stage=paired[0]
        else:
            need(record['类型'] in (('接手题',) if reading else ('净题','接手题')),
                 '须回复实际授权的同类题面或甲型讲解')
        reg=read(root/'方案/课堂执行/已审课堂活动登记R5.json')
        attempt=runtime.get('activeAttempts',{}).get(stage,{})
        if (record.get('准入取文') or {}).get('R11有价动作') and record['类型']=='净题':
            gate=module(root/'发送闸门.py','student_continuation_question')
            attempt=gate.depth_question_attempt(reg,runtime,record,before_write_end=True)
        activities=[a['activityId'] for a in reg['activities'] if a['day']==day and stage in {s['stageId'] for s in a['stages']}]
        open_attempt=attempt.get('attemptId') and attempt.get('writeClosed') is not True
        pre_attempt=reading and record['类型']=='讲解' and not attempt
        need(runtime['day']==day and (open_attempt or pre_attempt) and len(activities)==1,
             '当前题面没有唯一正在作答的登记活动及尝试')
        with closing(connection(db,True)) as con:
            delivery=con.execute('SELECT at,receipt FROM delivery WHERE key=?',(question,)).fetchone()
        need(delivery and delivery[1],
             '本题未先由受控端实际收件并呈现')
        receipt=json.loads(delivery[1])
        need(receipt['payloadSHA256']==record['投递SHA256'],'原题回执与真实远端授权不同')
        context=dict(studentMessageId=id,day=day,stage=stage,activityId=activities[0],attemptId=attempt.get('attemptId'),
                     question=dict(key=question,messageId=receipt['messageId'],payloadSHA256=receipt['payloadSHA256']))
        for name in attachments:
            path=rel(root,name)
            need(path.is_relative_to(root/'手机课堂记录') and path.is_file(),'须为本次实存课堂测试原图')
            media.append(dict(sourceRef=name,sha256=sha_file(path)))
    else:
        need(not attachments,'原图须绑定实际已投递题面')
    with closing(connection(db)) as con,con:
        con.execute('BEGIN IMMEDIATE')
        existing=con.execute('SELECT at,body FROM student WHERE id=?',(id,)).fetchone()
        if existing is None:
            at=now()
            need(not question or datetime.fromisoformat(delivery[0])<=datetime.fromisoformat(at),
                 '学生事件入库时刻早于题面收件')
            con.execute('INSERT INTO student VALUES(?,?,?)',(id,at,text.encode()))
            if label is not None:
                con.execute('INSERT INTO student_label VALUES(?,?)',(id,label))
            if context:
                con.execute('INSERT INTO student_context VALUES(?,?,?)',(id,encoded(context),encoded(media)))
        else:
            prior=con.execute('SELECT binding,media FROM student_context WHERE id=?',(id,)).fetchone()
            prior_label=con.execute('SELECT label FROM student_label WHERE id=?',(id,)).fetchone()
            need(existing[1]==text.encode() and prior_label==((label,) if label else None)
                 and prior==((encoded(context),encoded(media)) if context else None),
                 '同一模拟事件键已有其他正文或题面')
            at=existing[0]
    event=dict(id=id,atUTC=at,sha256=sha(text.encode()),environment='本地宿主（授课端登记）' if formal_root is not None else '受控仓外收件端')
    if label is not None:
        event.update(text=text,label=label)
    return event


def ipc_call(p,expected_pid,side,operation,payload):
    st=p.lstat()
    need(stat.S_ISSOCK(st.st_mode) and st.st_uid==os.getuid(),'输入服务端点类型或身份不符')
    request=dict(side=side,operation=operation,payload=payload,nonce=uuid.uuid4().hex,version=1)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
        c.settimeout(20)
        with socket_address(p) as address:
            c.connect(address)
        pid,uid,_=struct.unpack('3i',c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        need(pid==expected_pid and uid==os.getuid(),'独立输入服务身份不匹配')
        c.sendall(encoded(request)+b'\n')
        with c.makefile('rb') as f:
            raw=f.readline(2**20+1)
    need(raw.endswith(b'\n') and len(raw)<=2**20,'独立输入服务回执不完整')
    reply=json.loads(raw)
    need(reply.get('side')==side and reply.get('operation')==operation
         and reply.get('nonce')==request['nonce'] and reply.get('requestSHA256')==sha(encoded(request))
         and isinstance(reply.get('result'),dict),'独立输入服务未核准、回执未绑定本次输入')
    need(reply.get('ok') is True,'独立输入服务未核准：'+str(reply['result'].get('error',operation)))
    return reply['result']


def rehearsal_receiver_request(state, side, operation, payload):
    config=read(state/'受控进程.json')
    need(config['side']==side and 'hasIndependentInputService' in config, '本次演练收件进程端别或类型不符')
    return ipc_call(state/'ipc'/'client'/(side+'.sock'),config['pid'],side,operation,payload)


def receiver_clock_input(run,side,request):
    return rehearsal_receiver_request(run, side, 'observe-rehearsal-clock', request)


def formal_witness(run, checkout, side, bare):
    # 私有 Git 缓存还保存上次读回的日志头，迁移时保留整个独立检出及其锚。
    directory = Path(git(checkout, 'rev-parse', '--absolute-git-dir')) / ('831-receiver-' + str(os.geteuid()))
    for folder in (directory, directory / side):
        folder.mkdir(mode=0o700, exist_ok=True)
        st = folder.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077,
             '收件见证缓存目录的类型、属主或权限不符')
    witness = directory / side / '收件独立检出'
    old_pid = run / '输入服务进程.json'
    if os.path.lexists(old_pid):
        need(not old_pid.is_symlink() and old_pid.is_file() and old_pid.stat().st_uid == os.geteuid()
             and not git(checkout, 'ls-files', '-z', '--', str(old_pid.relative_to(checkout)), bytes_out=True),
             '旧输入服务进程记录类型或归属不符')
        info = read(old_pid)
        need(set(info) == {'pid','side','socket','hostKind'} and type(info['pid']) is int
             and info['side'] == side and info['hostKind'] == 'local-teacher-host'
             and info['socket'] == str(run / 'ipc/provider' / (side + '.sock')), '旧输入进程记录不符')
        saved = directory / side / ('旧输入进程-' + sha_file(old_pid) + '.json')
        need(not os.path.lexists(saved), '旧输入进程记录已另存，保留现场待核')
        old_pid.rename(saved)
    legacy = run / '收件独立检出'
    if os.path.lexists(legacy):
        need(not os.path.lexists(witness) and not legacy.is_symlink() and legacy.is_dir()
             and not (legacy / '.git').is_symlink() and (legacy / '.git').is_dir()
             and Path(git(legacy, 'rev-parse', '--show-toplevel')).resolve() == legacy.resolve()
             and git(legacy, 'remote', 'get-url', 'origin') == str(bare)
             and not git(legacy, 'ls-files', '--others', '-z', bytes_out=True)
             and not git(checkout, 'ls-files', '-z', '--', str(legacy.relative_to(checkout)), bytes_out=True),
             '旧收件独立检出与现有缓存、跟踪路径或远端不一致，已保留原件')
        legacy.rename(witness)
    if os.path.lexists(witness):
        need(not witness.is_symlink() and witness.is_dir() and not (witness / '.git').is_symlink()
             and (witness / '.git').is_dir(), '独立收件检出类型不符')
    return witness


class Service:
    def __init__(self,run,checkout,bare,side,provider,provider_pid,*,formal=False,rehearsal_run=None):
        self.run,self.root,self.side=run,checkout,side
        self.bare=bare
        self.formal = formal
        self.rehearsal_run = rehearsal_run
        self.http_token = secrets.token_hex(32) if self.formal else None
        self.db=run/'收件.sqlite3'
        self.screens=run/'显图'
        self.screens.mkdir(exist_ok=True)
        prepare(self.db)
        witness=formal_witness(run, checkout, side, bare) if formal else run/'收件独立检出'
        if not witness.is_dir():
            if self.formal:
                # 独立收件检出按需从 origin 取日志；启动本地服务不要求先下载全部课件。
                git(run, 'init', '--quiet', str(witness))
                git(witness, 'remote', 'add', 'origin', str(bare))
            else:
                git(run,'clone','--quiet','--no-local',str(bare),str(witness))
        need(git(witness,'remote','get-url','origin')==str(bare),'独立收件检出远端不正确')
        self.witness=witness
        self.e=module(checkout/'发送闸门/放行证据.py','test_receiver_evidence')
        self.ledger=self.e.Ledger(witness, read_remote=str(bare))
        if formal:
            need((checkout/'发送闸门/完整正文排版.py').is_file(), '普通用户宿主缺正式四宽排版实现')
        self.layout_gate=(module(checkout/'发送闸门.py','receiver_layout_gate')
                          if (checkout/'发送闸门/完整正文排版.py').is_file() else None)
        self.provider,self.provider_pid=provider,provider_pid
        self.http=ThreadingHTTPServer(('127.0.0.1',0),self.handler())
        self.origin='http://127.0.0.1:'+str(self.http.server_port)
        threading.Thread(target=self.http.serve_forever,daemon=True).start()

    def provider_call(self,operation,payload):
        p=self.provider
        need(p is not None and self.provider_pid is not None,
             '当前无本演练的独立可信输入服务，缺动作：'+operation)
        return ipc_call(p,self.provider_pid,self.side,operation,payload)

    def read_release_origins(self):
        """同批使用既有独立收件见证，固定同一个日志头，逐行不重复远端读取。"""
        try:
            head, events = self.ledger.read(remember=False)
            if head is None:
                return {}
            commits = git(self.ledger.root, 'rev-list', '--reverse', head).splitlines()
            return {event['key']: (event, commit) for event, commit in zip(events, commits, strict=True)
                    if event['kind'] == 'release'}
        except (self.e.EvidenceError, OSError, subprocess.CalledProcessError,
                AttributeError, ValueError, KeyError, TypeError, RecursionError) as exc:
            raise ValueError(f'独立放行日志不可用（{exc}）') from exc

    def rehearsal_peer_readback(self, side, identity, *, figures=False):
        state = rehearsal_side_state(self.rehearsal_run, side)
        operation = 'read-rehearsal-release-figures' if figures else 'lookup-release'
        return rehearsal_receiver_request(state, side, operation, identity)

    def previous_image_readback(self, request):
        """从上一条实际收件的默认页回读图片，原收件和回执只读。"""
        expected = request.get('previousImageExpectation')
        if not self.layout_gate:
            need(expected is None, '旧受控收件没有可核的共用排版')
            return None
        head, events = self.ledger.read(remember=False)
        current = next((i for i, event in enumerate(events) if event['key'] == request['key']), len(events))
        previous_index = next((i for i in reversed(range(current)) if events[i].get('kind') == 'release'), None)
        previous = events[previous_index] if previous_index is not None else None
        if previous is None or not self.layout_gate.images(previous['body']):
            need(expected is None, '请求的上一条图片与实际放行不同')
            return None
        need(isinstance(expected, dict) and expected.get('key') == previous['key']
             and expected.get('eventSHA256') == sha(encoded(previous))
             and expected.get('payloadSHA256') == previous['record']['投递SHA256'],
             '有图的上一条缺准确的本次实际读回要求')
        record = previous['record']
        side = record.get('端')
        if side is not None and side != self.side:
            need(side in ('GPT', 'Claude'), '有图的上一条缺原授课端')
            commit = git(self.ledger.root, 'rev-parse', f'{head}~{len(events) - previous_index - 1}')
            proof = 受控小结许可.continuation_proof(record)
            continuation = sha(encoded(proof)) if proof is not None else None
            identity = release_identity(previous, commit, side, continuation)
            return self.cross_end_figures(previous, identity, expected)
        key = previous['key']
        with closing(connection(self.db, True)) as con:
            row = con.execute('SELECT identity,wire,receipt FROM delivery WHERE key=?', (key,)).fetchone()
        need(row and row[2], '有图的上一条缺实际收件回执')
        identity, wire, receipt = (json.loads(value) for value in row)
        need(identity.get('key') == key and identity.get('eventSHA256') == expected['eventSHA256']
             and identity.get('payloadSHA256') == sha(row[1]) == expected['payloadSHA256']
             and receipt.get('delivered') is True and receipt.get('messageId') == expected.get('messageId')
             and receipt.get('payloadSHA256') == expected['payloadSHA256']
             and receipt.get('displayedAttachments') == wire['attachments'], '上一条收件字节或原回执不相符')
        self.readback_previous_figures(key, wire['attachments'])
        return dict(identity=expected, readOnly=True, displayedAttachments=wire['attachments'])

    def cross_end_figures(self, event, identity, expected):
        reservation = identity['reservation']
        need(isinstance(reservation, str) and reservation, '上一条缺原预约身份')
        local = re.fullmatch(r'local-res-[0-9a-f]{64}', reservation) is not None
        operation = 'read-local-release-figures' if local else 'lookup-release'
        if not self.formal and getattr(self, 'rehearsal_run', None) is not None:
            reply = self.rehearsal_peer_readback(identity['side'], identity, figures=True)
        else:
            reply = self.e.host_request(identity['side'], operation, identity)
        need(reply.get('verified') is True and reply.get('readOnly') is True,
             '原端未提供只读收件查询结果')
        need(reply.get('status') == 'delivered',
             '有图的上一条在原端尚未核实送达，保留原编号等待查回')
        receipt = reply.get('receipt')
        need(reply.get('identity') == identity and isinstance(receipt, dict)
             and receipt.get('messageId') == expected.get('messageId'),
             '上一条跨端收件与原投递身份或消息号不符')
        if local:
            need(receipt.get('hostKind') == 'local-teacher-host' and receipt.get('scope') == 'local-checkout'
                 and receipt['messageId'] == 'local-receiver-' + identity['key'],
                 '跨端本机收件回执的原来源或原消息号不符')
        attachments = receipt.get('displayedAttachments')
        need(isinstance(attachments, list) and attachments, '上一条原端回执没有实际显示的附件')
        record = event['record']
        wire = dict(text=event['body'] + release_footer(record['day'], release_classroom_number(record, record['M'])),
                    attachments=attachments)
        need(sha(encoded(wire)) == identity['payloadSHA256'], '原端读回的正文或有序附件与原信封不符')
        verify_received_presentation(identity['key'], receipt, identity['payloadSHA256'], attachments)
        return dict(identity=expected, readOnly=True, displayedAttachments=attachments)

    def read_local_release_figures(self, identity):
        need(identity.get('side') == self.side, '只读图片查询须发往原收件端')
        result = self.lookup(identity)
        if result.get('status') == 'delivered':
            attachments = result['receipt'].get('displayedAttachments')
            need(isinstance(attachments, list) and attachments, '原收件没有可读回的图片')
            self.readback_previous_figures(identity['key'], attachments)
        return result

    def readback_previous_figures(self, key, attachments):
        from playwright.sync_api import sync_playwright
        chrome = shutil.which('chromium')
        need(chrome, '读回上一条图需要实际 Chromium')
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chrome, headless=True,
                                         args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(viewport=dict(width=390, height=740))
            self.authorize_renderer(page)
            media_urls = [f'/media/{key}/{i}' for i in range(len(attachments))]
            wanted_urls = {self.origin + url for url in media_urls}
            responses = {}

            def remember_media(response):
                if response.url in wanted_urls and response.request.resource_type == 'image':
                    responses.setdefault(response.url, []).append(response)

            page.on('response', remember_media)
            page.goto(self.origin + '/lesson/' + key, wait_until='networkidle')
            shown = page.locator('article img').evaluate_all('''async images => {
                await Promise.all(images.map(image => image.decode().catch(() => {})));
                return images.map(image => {
                    let visible = true;
                    for (let e = image; e; e = e.parentElement) {
                        const style = getComputedStyle(e);
                        if (style.display === 'none' || style.visibility !== 'visible' || Number(style.opacity) === 0) {
                            visible = false;
                            break;
                        }
                    }
                    return [image.getAttribute('src'), visible && image.complete &&
                        image.naturalWidth > 0 && image.naturalHeight > 0 && image.clientWidth > 0 && image.clientHeight > 0];
                });
            }''')
            need(shown == [[url, True] for url in media_urls], '上一条默认页的图片未实际显示或顺序不同')
            for item, url in zip(attachments, media_urls, strict=True):
                received = responses.get(self.origin + url, [])
                need(len(received) == 1 and received[0].ok and sha(received[0].body()) == item['sha256'],
                     '上一条默认页取到的图片与原件不同')

    def original_delivery_receipt(self, event, commit, *, reread_images=False, rehearsal=False):
        record = event['record']
        side = record.get('端')
        reservation = record.get('宿主预留')
        need(side in ('GPT', 'Claude') and isinstance(reservation, str) and reservation, '原放行缺原端或原预约身份')
        proof = 受控小结许可.continuation_proof(record)
        continuation = sha(encoded(proof)) if proof is not None else None
        identity = release_identity(event, commit, side, continuation)
        local = re.fullmatch(r'local-res-[0-9a-f]{64}', reservation) is not None
        if side == self.side and (local or rehearsal and not self.formal):
            reply = self.read_local_release_figures(identity) if reread_images else self.lookup(identity)
        elif rehearsal and not self.formal and getattr(self, 'rehearsal_run', None) is not None:
            reply = self.rehearsal_peer_readback(side, identity, figures=reread_images)
        else:
            operation = ('read-local-release-figures' if reread_images else 'lookup-local-release') if local else 'lookup-release'
            reply = self.e.host_request(side, operation, identity)
        receipt = reply.get('receipt')
        need(reply.get('verified') is True and reply.get('readOnly') is True
             and reply.get('status') == 'delivered' and reply.get('identity') == identity and isinstance(receipt, dict),
             '原放行尚无准确的原端实收回执')
        if local:
            need(receipt.get('scope') == 'local-checkout' and receipt.get('hostKind') == 'local-teacher-host'
                 and receipt.get('messageId') == 'local-receiver-' + identity['key'], '原放行的收件端身份不符')
        attachments = receipt.get('displayedAttachments')
        need(isinstance(attachments, list), '原放行缺原端实际附件清单')
        original_wire = dict(text=event['body'] + release_footer(record['day'], release_classroom_number(record, record['M'])),
                             attachments=attachments)
        need(sha(encoded(original_wire)) == identity['payloadSHA256'], '原端读回的正文、课堂号或有序图片与原信封不同')
        verify_received_presentation(identity['key'], receipt, identity['payloadSHA256'], attachments)
        accepted_stamp = reply.get('acceptedAtUTC', receipt.get('acceptedAtUTC'))
        need(isinstance(accepted_stamp, str) and receipt.get('acceptedAtUTC', accepted_stamp) == accepted_stamp,
             '原端缺一致的入库时刻')
        presented_stamp = receipt.get('presentedAtUTC')
        need(isinstance(presented_stamp, str), '原端缺首次实际呈现时刻，须补核可信原件')
        accepted, presented = map(datetime.fromisoformat, (accepted_stamp, presented_stamp))
        need(accepted.utcoffset() is not None and presented.utcoffset() is not None and presented >= accepted,
             '原端的入库或首次实际呈现时刻无效')
        return receipt, original_wire, accepted, presented

    def reissue_original_receipt(self, event, commit, *, reread_images=False):
        _, wire, _, presented = self.original_delivery_receipt(event, commit, reread_images=reread_images)
        return wire, presented

    def continuation_original_receipt(self, event, commit, reference):
        record = event['record']
        need(record.get('端') in ('GPT', 'Claude') and event['key'] == reference['key']
             and self.e.digest(record) == reference['releaseSHA256'],
             '继续许可缺原端、原编号与原放行日志')
        receipt, _, accepted, _ = self.original_delivery_receipt(event, commit, rehearsal=True)
        need(receipt.get('messageId') == reference['messageId']
             and receipt.get('payloadSHA256') == reference['payloadSHA256']
             and ('acceptedAtUTC' not in reference or datetime.fromisoformat(reference['acceptedAtUTC']) == accepted)
             and ('side' not in reference or reference['side'] == record['端']),
             '继续许可的原端实收编号、时间或信封不同')
        return record, receipt

    def verify_numbered_reissue(self, con, key, document, wire, history=None):
        binding = document.get('原号重发')
        if binding is None:
            need('课堂条号' not in document and '重发原条' not in document, '课堂原号缺受控重发绑定')
            return None
        need(self.layout_gate is not None, '本端缺原号重发校验程序')
        if history is None:
            head, event_rows = self.ledger.read(remember=False)
            order = git(self.ledger.root, 'rev-list', '--reverse', '--first-parent', head).splitlines() if head else []
        else:
            event_rows, order = history
        _, day, number = key.split(':')
        day, number = int(day), int(number)
        releases = [r['record'] for r in event_rows if r.get('kind') == 'release'
                    and r['record']['day'] == day and r['record']['M'] < number]
        try:
            original_number = self.layout_gate.reissue_release_number(
                dict(day=day, side=self.side, releases=releases), self.layout_gate.runtime(), self.layout_gate.registry(),
                document['类型'], document['阶段'], wire['text'].removesuffix(
                    release_footer(day, document['课堂条号'])), document)
        except self.layout_gate.GateError as exc:
            raise ValueError(str(exc)) from exc
        need(original_number == document['课堂条号'], '原号重发缺对应当日开放登记')
        source = binding['原稿']
        original_events = {evt['key']: (evt, commit) for evt, commit in zip(event_rows, order, strict=True)
                           if evt.get('kind') == 'release'}
        original = original_events.get(source['key'])
        need(original and sha(encoded(original[0]['record'])) == source['releaseSHA256'],
             '受控端无本次原讲解的原日志')
        original_wire, presented = self.reissue_original_receipt(*original, reread_images=bool(wire['attachments']))
        need(encoded(wire) == encoded(original_wire), '原号重发与原放行的正文、课堂号或有序图片信封不同')
        student = binding['学生消息']
        seen = con.execute('SELECT at,body FROM student WHERE id=?', (student['id'],)).fetchone()
        need(seen and seen[1] == student['text'].encode()
             and datetime.fromisoformat(seen[0]) > presented,
             '重发原话须是原放行实际呈现后真实收到的当次学生消息')
        cutoff_key = f"release:{day}:{binding['登记']['afterRelease']}"
        need(cutoff_key in original_events, '本次登记截点缺独立原放行')
        cutoff_presented = presented
        if cutoff_key != source['key']:
            _, cutoff_presented = self.reissue_original_receipt(*original_events[cutoff_key])
        need(datetime.fromisoformat(seen[0]) > cutoff_presented,
             '重发原话必须是本次登记截点对应放行之后新收到的学生消息（以首次实际呈现为准）')
        context = con.execute('SELECT media FROM student_context WHERE id=?', (student['id'],)).fetchone()
        need(context is None or json.loads(context[0]) == [], '原号重发须使用单独的编号指令')
        latest = con.execute('SELECT id FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
        need(latest == (student['id'],), '登记的重发原话已经被后续学生输入替换')
        return sha(encoded(binding))

    def reserve(self,p):
        need(p['approvedHead']==git(self.root,'rev-parse','HEAD') and
             p['state']['runtimeSHA256']==sha_file(self.root/RUNTIME),'预约前实际Git或运行账不匹配')
        kind = p['intent']['type']
        need(isinstance(kind, str) and kind, '预约缺消息类型')
        deadline = p.get('teachingDeadlineUTC')
        if kind in CLOCK_EXEMPT_TYPES:
            need('teachingDeadlineUTC' not in p, '非教学消息不得绑定教学截止')
        else:
            teaching_deadline(deadline)
        if self.layout_gate:
            checked=p['wire']['text']
            self.layout_gate.measure_bodies([checked])
            need(all(row[1]<=row[0] and not any(row[2:]) for row in self.layout_gate._FULL_WIDTH[checked].values()),
                 '受控收件预约的同版四宽排版未通过')
        image_readback = self.previous_image_readback(p)
        if self.layout_gate:
            need(p['approvedHead']==git(self.root,'rev-parse','HEAD') and
                 p['state']['runtimeSHA256']==sha_file(self.root/RUNTIME),'四宽排版或上一条图片读回期间实际Git或运行账已改变')
        if getattr(self, 'formal', False):
            need('requirementScopeProof' not in p and 'summaryContinuationProof' not in p,
                 '该预约需要独立要求或继续许可原件')
            proof = dict(verified=True, payloadSHA256=sha(encoded(p['wire'])),
                         reservationId='local-res-' + sha(encoded(p)))
            if deadline is not None:
                proof['teachingDeadlineUTC'] = deadline
        else:
            proof=self.provider_call('reserve-release',p)
        if 'requirementScopeProof' in p:
            need(proof.get('boundRequirementScopeSHA256') == sha(encoded(p['requirementScopeProof'])),
                 '独立输入服务未核准本稿的要求范围')
        if deadline is not None:
            need(proof.get('teachingDeadlineUTC') == deadline, '独立输入服务未核准原时钟截止')
        wire=encoded(p['wire'])
        need(proof.get('verified') is True and proof.get('payloadSHA256')==sha(wire) and proof.get('reservationId'),
             '上下文依据未核准完全一致的预约载荷')
        with closing(connection(self.db)) as con,con:
            con.execute('BEGIN IMMEDIATE')
            reissue_sha = self.verify_numbered_reissue(
                con, p['key'], dict(p['intent'].get('extra', {}), 类型=kind, 阶段=p['intent'].get('stage')), p['wire'])
            continuation_sha=受控小结许可.reserve(con,self,p)
            prior=con.execute('SELECT reservation,wire FROM reservation WHERE key=?',(p['key'],)).fetchone()
            saved=con.execute('SELECT deadlineUTC FROM reservation_clock WHERE key=?',(p['key'],)).fetchone()
            saved_reissue = con.execute('SELECT bindingSHA256 FROM reservation_reissue WHERE key=?', (p['key'],)).fetchone()
            wanted=(proof['reservationId'],wire)
            need(prior in (None,wanted),'同一编号预约了不同内容')
            if prior:
                need(saved == ((deadline,) if deadline is not None else None), '同一编号预约了不同的教学截止')
                need(saved_reissue == ((reissue_sha,) if reissue_sha is not None else None), '同一编号预约了不同的原号重发')
            else:
                con.execute('INSERT INTO reservation VALUES (?,?,?)',(p['key'],*wanted))
                if deadline is not None:
                    con.execute('INSERT INTO reservation_clock VALUES (?,?)',(p['key'],deadline))
                if reissue_sha is not None:
                    con.execute('INSERT INTO reservation_reissue VALUES (?,?)', (p['key'], reissue_sha))
        if reissue_sha is not None:
            proof = dict(proof, boundReissueSHA256=reissue_sha)
        if continuation_sha is not None:
            proof=dict(proof,boundSummaryContinuationSHA256=continuation_sha)
        return dict(proof, previousImageReadback=image_readback) if image_readback is not None else proof

    def deliver(self,p):
        wire,key=p['wire'],p['key']
        raw=encoded(wire)
        with closing(connection(self.db)) as con,con:
            # 先取得写锁。候队时间必须在首次实际收件前计入。
            con.execute('BEGIN IMMEDIATE')
            reservation=con.execute('SELECT reservation,wire FROM reservation WHERE key=?',(key,)).fetchone()
            need(reservation==(p['reservation'],raw),'没有原样授权预约')
            head,rows=self.ledger.read()
            need(p['remoteRef']==BRANCH and p['remoteHead']==head,'独立远端当前头或分支不符')
            event=next((r for r in rows if r['key']==key and r.get('kind')=='release'),None)
            need(event is not None and sha(encoded(event))==p['eventSHA256'],'没有与本次精确绑定的独立读回授权')
            record=event['record']
            kind = record['类型']
            deadline = p.get('teachingDeadlineUTC')
            saved=con.execute('SELECT deadlineUTC FROM reservation_clock WHERE key=?',(key,)).fetchone()
            if kind in CLOCK_EXEMPT_TYPES:
                need('teachingDeadlineUTC' not in p and 'teachingDeadlineUTC' not in record and saved is None,
                     '非教学消息不得绑定教学截止')
                cutoff = None
            else:
                cutoff = teaching_deadline(deadline)
                need(saved == (deadline,) and record.get('teachingDeadlineUTC') == deadline,
                     '实际教学截止与独立预约或原日志不同')
            suffix = release_footer(record['day'], release_classroom_number(record, record['M']))
            need(wire['text']==event['body']+suffix and record['宿主预留']==p['reservation'] and
                 record['投递SHA256']==sha(raw),'正文、编号、预约或有序图载荷非原字节')
            order=git(self.ledger.root,'rev-list','--reverse',head).splitlines()
            identity = release_identity(event, order[rows.index(event)], self.side)
            if getattr(self, 'formal', False):
                need(p.get('releaseCommit') == identity['releaseCommit'], '请求提交与远端原事件不符')
                need(record.get('端') == self.side, '原授权属于另一端')
            prior=con.execute('SELECT identity,receipt,at FROM delivery WHERE key=?',(key,)).fetchone()
            binding = record.get('原号重发')
            saved_reissue = con.execute('SELECT bindingSHA256 FROM reservation_reissue WHERE key=?', (key,)).fetchone()
            need(saved_reissue == ((sha(encoded(binding)),) if binding is not None else None),
                 '原号重发与原预约的依据不同')
            if prior is None:
                self.verify_numbered_reissue(con, key, record, wire, (rows, order))
            continuation_sha=受控小结许可.deliver(con,self,record,p,already_accepted=prior is not None)
            if continuation_sha is not None:
                identity['summaryContinuationSHA256']=continuation_sha
            if prior:
                need(prior[0]==encoded(identity),'同一编号已有其他实际投递')
                if prior[1]:
                    return json.loads(prior[1])
                need(con.execute('SELECT 1 FROM delivery_presentation_guard WHERE key=?', (key,)).fetchone(),
                     '本号是缺可信呈现状态的旧入库，保留待核，不可自动重投')
                accepted = prior[2]
            else:
                if self.layout_gate:
                    expected = self.layout_gate.attachment_manifest(event['body'])
                    need(encoded(wire['attachments']) == encoded(expected),
                         '收件附件与原文图位、顺序或确定性出站文件不同')
                media = []
                end=0
                for i,item in enumerate(wire['attachments']):
                    a,b=item['start'],item['end']
                    need(type(a) is int and type(b) is int and end<=a<b<=len(event['body']),'图位不连续或越界')
                    end=b
                    path=rel(self.root,item['path'])
                    binary=path.read_bytes()
                    mime=mimetypes.guess_type(path.name)[0]
                    need(sha(binary)==item['sha256'] and mime and mime.startswith('image/'),'图片字节或格式异常')
                    media.append((key,i,binary,mime))
                accepted = now()
                need(cutoff is None or datetime.fromisoformat(accepted) < cutoff, '教学截止已到，未写入收件')
                con.execute('INSERT INTO delivery VALUES (?,?,?,?,NULL)',(key,encoded(identity),raw,accepted))
                con.execute('INSERT INTO delivery_presentation_guard VALUES (?)', (key,))
                con.executemany('INSERT INTO media VALUES(?,?,?,?)',media)
                if cutoff is not None:
                    accepted = now()
                    need(datetime.fromisoformat(accepted) < cutoff, '教学截止已到，收件事务回滚')
                    con.execute('UPDATE delivery SET at=? WHERE key=?',(accepted,key))
        receipt = self.delivery_presentation(identity, wire, accepted, deadline, continuation_sha)
        with closing(connection(self.db)) as con,con:
            con.execute('UPDATE delivery SET receipt=? WHERE key=? AND receipt IS NULL', (encoded(receipt), key))
        return receipt

    def delivery_presentation(self, identity, wire, accepted, deadline, continuation_sha):
        key = identity['key']
        screen = self.screens / (key.replace(':', '-') + '.png')
        report = screen.with_suffix('.显示读回.json')
        journal = screen.with_suffix('.呈现事务')
        completion = journal / '完成.json'
        pending = '本号呈现已开始但缺可信完成件，保留待核，不可自动重投'

        if os.path.lexists(journal):
            need(journal.is_dir() and not journal.is_symlink()
                 and completion.is_file() and not completion.is_symlink(), pending)
            saved = read(completion)
            need(saved.get('identity') == identity and saved.get('acceptedAtUTC') == accepted,
                 '本号呈现完成件不属于原持久授权，保留待核')
            receipt = saved['receipt']
            verify_received_presentation(key, receipt, identity['payloadSHA256'], wire['attachments'])
            need(receipt.get('teachingDeadlineUTC') == deadline
                 and receipt.get('acceptedAtUTC') == (accepted if deadline is not None else None)
                 and receipt.get('summaryContinuationSHA256') == continuation_sha
                 and teaching_deadline(receipt.get('presentedAtUTC')) >= teaching_deadline(accepted),
                 '本号呈现完成件的时钟或继续凭据不同，保留待核')
            need(screen.is_file() and not screen.is_symlink()
                 and sha_file(screen) == receipt.get('readbackScreenshotSHA256'), '本号呈现截图不同，保留待核')
            if self.layout_gate:
                need(report.is_file() and not report.is_symlink()
                     and sha_file(report) == saved.get('displaySHA256'), '本号呈现排版原件不同，保留待核')
            return receipt

        def mark_presenting():
            try:
                journal.mkdir(mode=0o700)
            except FileExistsError:
                raise ValueError(pending) from None
            sync_path(self.screens)

        self.render(key, wire, mark_presenting=mark_presenting)
        presented = now()
        sync_path(screen)
        receipt = dict(delivered=True,messageId='test-receiver-'+key,payloadSHA256=identity['payloadSHA256'],
                       noUnapprovedEvents=True,displayedAttachments=wire['attachments'],
                       readbackScreenshotSHA256=sha_file(screen),presentedAtUTC=presented,environment='受控Chromium')
        if getattr(self, 'formal', False):
            receipt.update(hostKind='local-teacher-host', scope='local-checkout',
                           messageId='local-receiver-'+key, environment='本机受控 Chromium')
        if deadline is not None:
            receipt.update(teachingDeadlineUTC=deadline,acceptedAtUTC=accepted)
        if continuation_sha is not None:
            receipt['summaryContinuationSHA256']=continuation_sha
        saved = dict(identity=identity, acceptedAtUTC=accepted, receipt=receipt)
        if self.layout_gate:
            sync_path(report)
            saved['displaySHA256'] = sha_file(report)
        sync_path(self.screens)
        store(completion, saved)
        sync_path(journal)
        return receipt

    def lookup(self,p):
        key = p['key']
        with closing(connection(self.db,True)) as con, con:
            # 入库行与附件同事务写入，呈现回执随后写入。查回用同一读快照。
            con.execute('BEGIN')
            row = con.execute('SELECT identity,wire,receipt,at FROM delivery WHERE key=?',(key,)).fetchone()
            if row is None:
                return dict(verified=True,readOnly=True,status='unknown')
            identity_bytes, wire, receipt, accepted = row
            identity = json.loads(identity_bytes)
            need(identity == p,'查回请求不等于原持久授权身份')
            need(sha(wire) == identity['payloadSHA256'],f'受控收件信封字节与原持久授权不同：{key}')
            attachments = json.loads(wire)['attachments']
            verify_received_media(con, key, attachments)
            if receipt is None:
                return dict(verified=True,readOnly=True,status='unknown')
            receipt = read_received_receipt(receipt, key)
            verify_received_presentation(key, receipt, identity['payloadSHA256'], attachments)
            if getattr(self, 'formal', False) or getattr(self, 'rehearsal_run', None) is not None:
                reserved = con.execute('SELECT reservation,wire FROM reservation WHERE key=?', (key,)).fetchone()
                need(reserved == (p['reservation'], wire), '本地原预约与收件记录不符')
                screen = self.screens / (key.replace(':', '-') + '.png')
                need(not screen.is_symlink() and screen.is_file()
                     and receipt.get('readbackScreenshotSHA256') == sha_file(screen),
                     '本地呈现回执缺对应的截图原件')
            return dict(verified=True,readOnly=True,status='delivered',identity=identity,receipt=receipt,acceptedAtUTC=accepted)

    def find_student(self,p):
        with closing(connection(self.db,True)) as con:
            r=con.execute('SELECT id,at,body FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
        need(r is not None and r[2].decode()==p['words'],'原话不等于受控端最新真实测试输入')
        return r

    def read_student_submission(self,p):
        with closing(connection(self.db,True)) as con:
            row=con.execute('SELECT student.body,student_context.binding,student_context.media,student.at FROM student '
                            'JOIN student_context ON student.id=student_context.id WHERE student.id=?',
                            (p['studentMessageId'],)).fetchone()
        need(row is not None and json.loads(row[1])==p,'请求与实际受控输入的题面、阶段、活动或尝试不同')
        media=json.loads(row[2])
        need(all(sha_file(rel(self.root,m['sourceRef']))==m['sha256'] for m in media),'本次受控学生原图已改变')
        original=dict(messageId=p['studentMessageId'],text=row[0].decode(),attachmentRefs=media)
        proof=self.provider_call('read-student-submission',p)
        need(proof.get('verified') is True and proof.get('readOnly') is True and proof.get('binding')==p
             and proof.get('studentMessage')==original and isinstance(proof.get('intentReview'),dict)
             and proof['intentReview'].get('sourceMessageId')==p['studentMessageId'],
             '独立意图审查未绑定同一次实际受控输入')
        return dict(proof,observedAtUTC=row[3])

    def stop_event(self, operation, payload):
        proof = self.provider_call(operation, payload)
        need(proof.get('verified') is True, '独立输入服务没有核准停课')
        source = proof if operation == 'resolve-stop-event' else payload
        day = read(self.root/RUNTIME)['day']
        session = read(self.root/f'发送闸门/会话/第{day:02d}天.json')
        segment = session['segments'][-1]
        began = datetime.fromisoformat(segment['at'])
        need(session['day'] == day and session['side'] == self.side, '当前日或收件端与停课不符')
        if operation == 'resolve-stop-event':
            need(payload['day'] == day and bool(payload.get('words')) != bool(payload.get('takeover')),
                 '停课输入的日期或事件不唯一')
            expected = '用户停课' if payload.get('words') else '断线接管'
            need(source.get('kind', expected) == expected, '原端停课类别与输入不符')
        else:
            expected = source.get('kind')
        if expected == '用户停课':
            with closing(connection(self.db, True)) as con:
                con.execute('BEGIN')
                row = con.execute('SELECT student.at, student.body, student_context.binding, student_context.media '
                                  'FROM student LEFT JOIN student_context ON student.id=student_context.id WHERE student.id=?',
                                  (source['eventId'],)).fetchone()
                if operation == 'resolve-stop-event':
                    latest = con.execute('SELECT id FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
                    need(latest == (source['eventId'],), '停课原话不是收件端最新一条用户消息')
            need(row and datetime.fromisoformat(row[0]) >= began and row[1].decode() == source['original'],
                 '当前段 SQLite 没有同号、同文的停课输入')
            if operation == 'resolve-stop-event':
                need(source['original'] == payload['words'], '停课请求原话与入库原文不同')
            try:
                control = self.e.student_stop_control(source, self.side, day, segment,
                                                      starting=operation == 'resolve-stop-event')
            except self.e.EvidenceError as exc:
                raise ValueError(str(exc)) from exc
            media = json.loads(row[3]) if row[3] is not None else []
            combined = control is not None and control['prerequisite'] == 'same-message-final-receipt'
            if not combined:
                need(not media, '本次停课原消息有答卷附件，须按同事件核独立停课和收稿')
            if control is not None:
                need(proof.get('control') == control and proof.get('eventId') == source['eventId'] and
                     control['attachmentRefsSHA256'] == self.e.digest(media) and control['observedAtUTC'] == row[0],
                     '独立停课判读未绑定实际入库的活动、尝试、时点和原附件')
                if combined:
                    need(row[2] is not None and control['submissionBinding'] == json.loads(row[2]),
                         '独立停课判读的尝试、时点和原附件不是实际同条收稿归属')
                else:
                    need(proof.get('hasSubmission') is False, '原端未核回单独停课的无终稿结论')
        else:
            need(expected == '断线接管', '停课凭据无受支持的类别')
            commit = source.get('takeoverCommit', source.get('eventId', ''))
            need(isinstance(commit, str) and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit),
                 '须有可查回的接管提交')
            need(source.get('eventId') == commit, '接管事件号与提交不符')
            snapshot = 'refs/831-takeover-witness/' + uuid.uuid4().hex
            try:
                # 此次请求独占引用。并发 fetch 即使改写 origin/main 和 FETCH_HEAD，
                # 也不会改变本次实际取得的远端 main 提交。
                git(self.witness, 'fetch', '--quiet', '--atomic', '--no-write-fetch-head',
                    '--no-tags', '--no-prune', '--refmap=', 'origin', 'refs/heads/main:' + snapshot)
                tip = git(self.witness, 'rev-parse', '--verify', snapshot + '^{commit}')
                git(self.witness, '--no-replace-objects', 'merge-base', '--is-ancestor', commit, tip)
                event = self.e.stop_takeover_event(self.witness, commit, self.side)
            except (subprocess.CalledProcessError, self.e.EvidenceError) as exc:
                raise ValueError('私有远端查不到相符的单父接管提交及原理由') from exc
            finally:
                git(self.witness, 'update-ref', '-d', snapshot, check=False)
            need(event['reason'] == source['original']
                 and datetime.fromisoformat(event['at']) >= began, '接管与当前段原授课权交割记录不同')
            if operation == 'resolve-stop-event':
                need(source['eventId'] == payload['takeover'], '接管事件号与请求不同')
        return proof

    def handle(self,operation,payload):
        if operation=='capture-rehearsal-continuation':
            need(not self.formal and re.fullmatch(r'release:[1-9][0-9]*:[1-9][0-9]*', payload['bodyKey']),
                 '继续录入只接受仓外演练的原放行编号')
            return 受控小结许可.capture(self.db,payload['bodyKey'],None,payload['text'],now,
                                          key=payload.get('key'),receiver=self)
        if operation=='read-summary-continuation':
            return 受控小结许可.read(self,payload)
        if operation=='replay-summary-continuation':
            return 受控小结许可.replay(self,payload)
        if (operation=='verify-original-open' and self.layout_gate is not None
                and hasattr(self.layout_gate, 'summary_continuation_side')):
            proof=self.provider_call(operation,payload)
            受控小结许可.record_opening(self,payload,proof,now)
            return proof
        if operation in ('resolve-stop-event', 'verify-stop-event'):
            return self.stop_event(operation,payload)
        if operation=='observe-rehearsal-clock':
            from 观测输入 import observe_input
            return observe_input(self.run, self.root, payload, self.side, self.read_release_origins)
        if operation=='availability':
            return dict(verified=True,scope='仅本演练受控传输监听')
        if operation=='reserve-release':
            return self.reserve(payload)
        if operation=='deliver-release':
            return self.deliver(payload)
        if operation=='lookup-release':
            return self.lookup(payload)
        if operation=='read-rehearsal-release-figures':
            need(not self.formal and self.rehearsal_run is not None, '仅限同一分库演练读回原图')
            return self.read_local_release_figures(payload)
        if operation=='read-student-submission':
            return self.read_student_submission(payload)
        if operation in ('preflight-open','verify-user-requirement'):
            event=self.find_student(payload)
            proof=self.provider_call(operation,payload)
            need(proof.get('verified') is True and proof.get('userMessageId')==event[0],
                 '独立输入服务未核准同一受控事件')
            if operation=='verify-user-requirement':
                need(proof.get('original')==event[2].decode() and
                     datetime.fromisoformat(proof['observedAt'])==datetime.fromisoformat(event[1]),
                     '要求的原文或观察时间与受控端原始输入不同')
            return proof
        return self.provider_call(operation,payload)

    def authorize_renderer(self, page):
        token = getattr(self, 'http_token', None)
        if token:
            # 仅把凭据交给本进程监听的回环 HTTP 服务。
            page.route('**/*', lambda route: route.continue_(headers={**route.request.headers, 'X-831-Renderer':token})
                       if route.request.url.startswith(self.origin + '/') else route.abort())

    def handle_local(self, op, p):
        if op == 'local-availability':
            result = dict(verified=True)
        elif op == 'record-local-message':
            result = student(self.run, p['text'], p.get('key'), p.get('question'), p.get('attachments', []),
                             bool(p.get('reading')), formal_root=self.root, ledger=self.ledger)
        elif op in ('read-local-message', 'record-local-intent'):
            result = self.provider_call(op, p)
        elif op in ('reserve-local-release', 'deliver-local-release', 'lookup-local-release', 'read-local-release-figures'):
            need(re.fullmatch(r'release:[1-9][0-9]*:[1-9][0-9]*', p.get('key','')), '本地投递编号无效')
            if op == 'reserve-local-release':
                result = self.reserve(p)
            elif op == 'deliver-local-release':
                result = self.deliver(p)
            elif op == 'read-local-release-figures':
                result = self.read_local_release_figures(p)
            else:
                result = self.lookup(p)
        else:
            raise ValueError('本地宿主无此独立证明权限：' + str(op))
        return dict(result, hostKind='local-teacher-host', scope='local-checkout')

    def handler(self):
        service=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                return
            def do_GET(self):
                if getattr(service, 'http_token', None) and not secrets.compare_digest(self.headers.get('X-831-Renderer',''), service.http_token):
                    self.send_error(403)
                    return
                parts=self.path.strip('/').split('/')
                with closing(connection(service.db,True)) as con:
                    if len(parts)==3 and parts[0]=='media' and parts[2].isdigit():
                        row=con.execute('SELECT content,mime FROM media WHERE key=? AND indexInMessage=?',(parts[1],int(parts[2]))).fetchone()
                    elif len(parts)==2 and parts[0] in ('lesson','original'):
                        item=con.execute('SELECT wire FROM delivery WHERE key=?',(parts[1],)).fetchone()
                        view=service.html if parts[0]=='lesson' else service.original_html
                        row=(view(parts[1],json.loads(item[0])),'text/html; charset=utf-8') if item else None
                    else:
                        row=None
                if row is None:
                    self.send_error(404)
                    return
                data,mime=row
                self.send_response(200)
                self.send_header('Content-Type',mime)
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        return Handler

    def html(self,key,wire):
        if self.layout_gate:
            articles,equations=可见排版.article(self.layout_gate,key,wire)
            page=self.layout_gate.layout.layout_page(articles,equations,self.layout_gate.katex_dir())
            return (page+'<footer><a href="/original/'+html.escape(key,quote=True)+'">查看原文</a></footer>').encode()
        return self.original_html(key,wire)

    def original_html(self,key,wire):
        text,position=wire['text'],0
        parts=[]
        for i,item in enumerate(wire['attachments']):
            parts.append(html.escape(text[position:item['start']]))
            parts.append(f'<img src="/media/{key}/{i}" alt="第{i+1}张图">')
            position=item['end']
        parts.append(html.escape(text[position:]))
        return ('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">'
                '<style>article{white-space:pre-wrap;font:16px sans-serif}img{max-width:100%;height:auto}</style>'
                '<article>'+''.join(parts)+'</article>').encode()

    def render(self,key,wire,*,mark_presenting):
        from playwright.sync_api import sync_playwright
        chrome=shutil.which('chromium')
        need(chrome,'收件端缺实际Chromium')
        path=self.screens/(key.replace(':','-')+'.png')
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport=dict(width=390,height=740))
            self.authorize_renderer(page)
            view='original' if self.layout_gate else 'lesson'
            # 首次导航可能已经实际呈现。开始标记须早于访问任何课堂正文。
            mark_presenting()
            page.goto(self.origin+'/'+view+'/'+key,wait_until='networkidle')
            rendered=page.locator('article').evaluate('''a => [...a.childNodes].map(n => n.nodeType===3
                ? n.textContent : [n.tagName,n.complete,n.naturalWidth,n.naturalHeight])''')
            cursor,expected=0,[]
            for item in wire['attachments']:
                part=wire['text'][cursor:item['start']]
                if part:
                    expected.append(part)
                expected.append(None)
                cursor=item['end']
            if tail:=wire['text'][cursor:]:
                expected.append(tail)
            need(len(rendered)==len(expected) and all(
                isinstance(actual,list) and len(actual)==4 and actual[0]=='IMG' and actual[1] is True and actual[2]>0 and actual[3]>0
                if target is None else actual==target
                for actual,target in zip(rendered,expected,strict=True)),
                '实际Chromium正文、图序、图位或图解码不同')
            for i,item in enumerate(wire['attachments']):
                actual=page.request.get(self.origin+f'/media/{key}/{i}',
                                        headers={'X-831-Renderer':self.http_token} if getattr(self, 'http_token', None) else {})
                need(actual.ok and sha(actual.body())==item['sha256'],'实际浏览器所取附件与原样不同')
            if self.layout_gate:
                display=可见排版.verify(self.layout_gate,page,self.origin,key,wire,path)
                store(path.with_suffix('.显示读回.json'),display)
            else:
                page.screenshot(path=path,full_page=True)
            browser.close()
        return path


class BoundedLocalReceiver(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """在预约等待原端时仍能接只读图查询，其他操作继续逐条执行。"""

    daemon_threads = True
    block_on_close = False
    request_queue_size = 8

    def __init__(self, *args, **kwargs):
        self.connections = threading.BoundedSemaphore(self.request_queue_size)
        self.operations = threading.Lock()
        self.figure_queries = threading.Lock()
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()


def serve(run,checkout,bare,a,*,rehearsal_run=None):
    from contextlib import ExitStack
    from tempfile import TemporaryDirectory

    side=a.端
    if a.输入服务:
        p=a.输入服务.resolve()
        need(p.is_relative_to(run) and a.输入进程,'输入服务必须在同一状态目录')
    else:
        p=None
    if a.command=='服务-正式':
        from 启动 import NATIVE, directory
        folder=Path(a.端点目录)
        need(folder==NATIVE,'正式收件端须使用本宿主的原生端点目录')
        directory(folder.parent)
        folder.mkdir(exist_ok=True,mode=0o755)
        directory(folder)
    else:
        ipc=run/'ipc'
        ipc.mkdir(exist_ok=True,mode=0o700)
        st=ipc.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid(),'隔离 IPC 须是本次演练的目录')
        ipc.chmod(0o700)
        folder=ipc/'client'
        folder.mkdir(exist_ok=True,mode=0o700)
        st=folder.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid() and not (st.st_mode & 0o077),
             '隔离收件端点目录须由本次演练独占')
    path=folder/(side+'.sock')
    need(not os.path.lexists(path),'仍有同端地址，先核实既往收件进程')
    formal = a.command == '服务-正式'
    receiver=Service(run,checkout,bare,side,p,a.输入进程,formal=formal,rehearsal_run=rehearsal_run)
    audit=run/'收件操作.jsonl'
    audit_lock = threading.Lock()
    class Request(socketserver.StreamRequestHandler):
        def handle(self):
            if not same_user(self.request):
                return
            if formal:
                self.request.settimeout(5)
            try:
                line=self.rfile.readline(2**20)
            except TimeoutError:
                return
            if not line:
                return
            q=json.loads(line)
            operation=q.get('operation')
            try:
                need(q.get('version')==1 and q.get('side')==side and isinstance(q.get('payload'),dict),'收件端输入版本、端别或结构不符')
                need(isinstance(q.get('nonce'),str) and q['nonce'], '收件请求缺随机数')
                handler = receiver.handle_local if formal else receiver.handle
                if formal or rehearsal_run is not None:
                    lookup = operation in ('lookup-release', 'read-rehearsal-release-figures',
                                           'read-local-release-figures', 'lookup-local-release')
                    lane = self.server.figure_queries if lookup else self.server.operations
                    need(lane.acquire(blocking=False), '本端同类收件事务正在处理，请重试原请求')
                    try:
                        result = handler(operation, q['payload'])
                    finally:
                        lane.release()
                else:
                    result = handler(operation, q['payload'])
                ok=True
            except (ValueError,OSError,KeyError,TypeError,ImportError,sqlite3.Error,receiver.e.EvidenceError) as exc:
                ok=False
                result=dict(error=str(exc))
            entry=dict(at=now(),operation=operation,ok=ok,error=result.get('error'),side=side)
            if ok and result.get('verified') is True and operation in ('preflight-open','verify-user-requirement','register-requirement-event'):
                entry.update(payloadSHA256=sha(encoded(q['payload'])),
                             sourceId=result.get('eventId' if operation=='register-requirement-event' else 'userMessageId'))
            if formal:
                entry.update(hostKind='local-teacher-host', scope='local-checkout', requestSHA256=sha(encoded(q)),
                             resultSHA256=sha(encoded(result)))
            with audit_lock, audit.open('ab') as f:
                f.write(encoded(entry)+b'\n')
                f.flush()
                os.fsync(f.fileno())
            self.wfile.write(encoded(dict(ok=ok,operation=operation,side=side,nonce=q.get('nonce'),
                                          requestSHA256=sha(encoded(q)),result=result))+b'\n')
    def remove_owned(path, owned):
        if owned is not None:
            try:
                if os.path.samestat(owned,path.lstat()):
                    path.unlink()
            except FileNotFoundError:
                pass

    initializing,stopping=True,False
    def stop_service(*_):
        nonlocal stopping
        # 先记住停止请求，等本次创建的文件都已取得身份再退出。
        stopping=True
        if not initializing:
            raise SystemExit(0)

    config=run/'受控进程.json'
    previous={}
    try:
        for signum in (signal.SIGTERM,signal.SIGINT):
            previous[signum]=signal.signal(signum,stop_service)
        with ExitStack() as resources:
            socket_stage=resources.enter_context(TemporaryDirectory(prefix='.收件-',dir=folder))
            config_stage=resources.enter_context(TemporaryDirectory(prefix='.收件-',dir=run))
            staged_socket=Path(socket_stage)/path.name
            staged_config=Path(config_stage)/config.name
            # 用目录 fd 缩短 bind 地址，避免临时目录名占用 AF_UNIX 路径长度。
            fd=os.open(socket_stage,os.O_DIRECTORY|os.O_NOFOLLOW)
            resources.callback(os.close,fd)
            address=f'/proc/self/fd/{fd}/{path.name}'
            listener = BoundedLocalReceiver if formal or rehearsal_run is not None else socketserver.UnixStreamServer
            server=resources.enter_context(listener(address,Request,bind_and_activate=False))
            bound=config_file=None
            try:
                server.server_bind()
                bound=staged_socket.lstat()
                if stopping:
                    raise SystemExit(0)
                staged_socket.chmod(0o600)
                server.server_activate()
                # 私有路径保留到退出，使最终路径被替换时原 inode 不会被复用。
                os.link(staged_socket,path)
                server.server_address=str(path)
                input_field = 'hasLocalInputService' if a.command=='服务-正式' else 'hasIndependentInputService'
                store(staged_config,dict(pid=os.getpid(), side=side, http=receiver.origin,
                                         **{input_field:p is not None}))
                config_file=staged_config.lstat()
                os.link(staged_config,config)
                need(os.path.samestat(bound,path.lstat()),'收件套接字在启动期间已被替换')
                need(os.path.samestat(config_file,config.lstat()),'受控进程.json 在启动期间已被替换')
                initializing=False
                if stopping:
                    raise SystemExit(0)
                print(str(config),flush=True)
                server.serve_forever()
            finally:
                initializing=True
                try:
                    remove_owned(config,config_file)
                finally:
                    remove_owned(path,bound)
    finally:
        try:
            receiver.http.shutdown()
        finally:
            for signum,handler in previous.items():
                signal.signal(signum,handler)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest='command',required=True)
    server=s.add_parser('服务'); server.add_argument('run'); server.add_argument('--端',choices=('GPT','Claude'),default='GPT')
    server.add_argument('--输入服务',type=Path); server.add_argument('--输入进程',type=int)
    server.add_argument('--分库',action='store_true')
    e=s.add_parser('学生事件'); e.add_argument('run'); e.add_argument('--文本',required=True); e.add_argument('--键'); e.add_argument('--答复'); e.add_argument('--附件',action='append',default=[]); e.add_argument('--读题',action='store_true')
    e.add_argument('--口令标注',choices=['[测试]']); e.add_argument('--端',choices=('GPT','Claude'))
    e=s.add_parser('小结继续事件'); e.add_argument('run'); e.add_argument('--文本',required=True); e.add_argument('--键')
    e.add_argument('--正文记录',required=True); e.add_argument('--端',choices=('GPT','Claude'))
    listing=s.add_parser('收件表'); listing.add_argument('run'); listing.add_argument('--端',choices=('GPT','Claude'))
    reg=s.add_parser('登记消息'); reg.add_argument('run'); reg.add_argument('--检出',required=True); reg.add_argument('--文本',required=True)
    reg.add_argument('--键'); reg.add_argument('--答复'); reg.add_argument('--附件',action='append',default=[]); reg.add_argument('--读题',action='store_true')
    formal=s.add_parser('服务-正式'); formal.add_argument('run'); formal.add_argument('--端',choices=('GPT','Claude'),required=True)
    formal.add_argument('--检出',required=True); formal.add_argument('--远端',required=True); formal.add_argument('--端点目录',required=True)
    formal.add_argument('--输入服务',type=Path,required=True); formal.add_argument('--输入进程',type=int,required=True)
    a=p.parse_args()
    if a.command=='登记消息':
        p.error('请用本地宿主/启动.py 登记消息，经本次已核监听进程收件')
    if a.command=='服务-正式':
        run=Path(a.run).resolve()
        run.mkdir(parents=True,exist_ok=True)
        serve(run,Path(a.检出).resolve(),a.远端,a)
        return
    run,checkout,bare=sandbox(a.run)
    if a.command=='服务':
        if a.分库:
            serve(rehearsal_side_state(run,a.端,create=True),checkout,bare,a,rehearsal_run=run)
        else:
            serve(run,checkout,bare,a)
        return
    state=rehearsal_side_state(run,a.端) if a.端 else run
    if a.command=='学生事件':
        print(json.dumps(student(state,a.文本,a.键,a.答复,a.附件,a.读题,a.口令标注,checkout=checkout),ensure_ascii=False))
    elif a.command=='小结继续事件':
        config=read(state/'受控进程.json')
        receipt=rehearsal_receiver_request(state,a.端 or config['side'],'capture-rehearsal-continuation',
                                           dict(bodyKey=a.正文记录,text=a.文本,key=a.键))
        print(json.dumps(receipt,ensure_ascii=False))
    else:
        db=state/'收件.sqlite3'
        with closing(connection(db,True)) as con:
            for key,identity,wire,at,receipt in con.execute('SELECT key,identity,wire,at,receipt FROM delivery ORDER BY rowid'):
                print(json.dumps(dict(key=key,identity=json.loads(identity),wireSHA256=sha(wire),at=at,
                                      received=receipt is not None),ensure_ascii=False))


if __name__=='__main__':
    main()
