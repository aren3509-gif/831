"""原放行与核回入口的仓外小结继续试验。"""

from contextlib import ExitStack, closing
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from 隔离 import RUNS, MARKER, encoded, git, prepare_runs, sha, store
from 闸门启动 import module
from 受控收件 import Service, connection, now, student
import 受控小结许可


def run(source, *, resume=False, figure=False):
    prepare_runs()
    work = Path(tempfile.mkdtemp(prefix='current-summary-consent-', dir=RUNS))
    root, bare = work / 'checkout', work / 'origin.git'
    git(work, 'clone', '--quiet', '--shared', str(source), str(root))
    git(work, 'init', '--quiet', '--bare', '--initial-branch=main', str(bare))
    git(root, 'remote', 'set-url', 'origin', str(bare))
    git(root, 'config', 'user.name', '831 Summary Engineering Fixture')
    git(root, 'config', 'user.email', 'summary@example.invalid')
    shutil.copyfile(source / '发送闸门.py', root / '发送闸门.py')
    git(root, 'add', '发送闸门.py')
    if git(root, 'diff', '--cached', '--name-only'):
        git(root, 'commit', '--quiet', '-m', '仓外小结许可程序基线')
    gate = module(root / '发送闸门.py', 'rehearsal_summary_consent_gate')
    plan = gate.prepared_plan(1)
    summary_name, summary = next((name, row) for name, row in plan.items()
                                 if row['kind'] == '小结' and row['stage'] == 'R5-FIRST:A1#TEACH')
    stage, source_tag, summary_body = summary['stage'], summary['source'], summary['body']
    parts = [row for row in plan.values() if row['kind'] == '讲解' and row['material_id'] == summary['material_id']]
    assert len(parts) > 1
    body_key = f'release:1:{len(parts)}'
    prefix_count = len(parts) + int(resume) + int(figure)
    closing_key, alternate_key = [f'release:1:{prefix_count + n}' for n in (1, 2)]
    draft = gate.PREP / '第01天' / '草稿' / summary_name
    draft.parent.mkdir(parents=True, exist_ok=True)
    assert gate.summary_parts(summary_body, '### 自测')
    draft.write_text('---\n类型：小结\n阶段：' + stage + '\n来源：' + source_tag +
                     '\n段尾起点：### 自测\n写稿人：仓外受控试验\n---\n' + summary_body, encoding='utf-8')
    reviews = []
    for index in (1, 2):
        path = draft.parent / f'工程夹具审单{index}.json'
        store(path, dict(范围='仅组件测试，不代表平台签名', 序号=index, 审查端='GPT'))
        reviews.append(dict(file=gate.rel(path), sha256=gate.sha_file(path), side='GPT'))
    seal = gate.PREP / '第01天' / '封存清单.json'
    gold = {'payloadSHA256': '仓外测试上游核验'}
    sealed = dict(序号=5, 草稿=gate.rel(draft), 草稿SHA256=gate.sha_file(draft), 类型='小结',
                  阶段=stage, 材料=summary['material_id'], 来源=source_tag, 经济学核验=gold, 审查=reviews)
    store(seal, dict(items=[sealed]))
    git(root, 'add', gate.rel(seal), gate.rel(draft), *(row['file'] for row in reviews))
    git(root, 'commit', '--quiet', '-m', '用原登记原文与两份明示工程夹具建隔离封存')
    witness = work / '收件独立检出'
    git(work, 'init', '--quiet', str(witness))
    git(witness, 'remote', 'add', 'origin', str(bare))
    store(work / MARKER, dict(scope='仅仓外受控小结继续复测'))
    runtime_sha = gate.sha_file(root / gate.RUNTIME)
    assert gate.sha_file(source / gate.RUNTIME) == runtime_sha
    service = Service(work, root, bare, 'GPT', None, None)
    session = gate.load_session(1)
    session.update(state='open', side='GPT', segments=[{'端':'GPT', '宿主开课事件':'仓外开课事件', '开始前放行数':0}])
    gate.save_session(session)
    (gate.git_dir() / gate.SESSION_TOKEN).write_text('仓外小结试验', encoding='utf-8')
    cutoff = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    outcome = {}
    sent = []
    approvals = []
    lose_ack = True

    def provider(operation, payload):
        if operation == 'verify-original-open':
            return dict(verified=True, openingEventId='仓外续课原事件',
                        userMessageId=payload['preflight']['original'])
        assert operation == 'reserve-release'
        approvals.append(payload)
        return dict(verified=True, reservationId='test-reservation-' + payload['key'],
                    payloadSHA256=sha(encoded(payload['wire'])), teachingDeadlineUTC=payload.get('teachingDeadlineUTC'),
                    noUnapprovedEvents=True, studentContextVerified=True, previousImagesVerified=True,
                    currentStageVerified=True, clockVerified=True, requirementsVerified=True)

    def host(side, operation, payload):
        assert side == 'GPT'
        result = service.handle(operation, payload)
        if operation == 'deliver-release':
            sent.append(payload['key'])
            if payload['key'] == closing_key and lose_ack:
                raise OSError('注入已收件后回执传输丢失')
        return result

    def rejects(label, error_text, operation):
        try:
            operation()
        except (gate.GateError, OSError, ValueError) as error:
            assert error_text in str(error), (label, str(error))
            outcome[label] = str(error)
        else:
            raise AssertionError(label)

    def closing_release(event, *, from_session=None, from_stage=stage):
        session = from_session or gate.load_session(1)
        matched = gate.summary_body_record(session, from_stage, source_tag)
        section = {'id':matched['课段']['id'], 'role':'closing', 'bodyRelease':matched['M']} if matched else {}
        return gate.do_release(session, '小结', from_stage, summary_body, gate.rel(draft), gate.sha_file(draft),
                               source_tag, reviews, gate.rules(), {'课段':section}, summary_event=event)

    def take(event):
        stream = io.StringIO()
        words = ['取', '--序号', '5', '--继续事件', event]
        with redirect_stdout(stream):
            result = gate.main(words)
        return result, stream.getvalue()

    with ExitStack() as stack:
        stack.callback(service.http.shutdown)
        for obj, name, options in (
                (gate, 'verify_capability', {}), (gate, 'hold_authority', {}),
                (gate, 'backtrace_problems', {'return_value': []}),
                (gate, 'progress_check', {'return_value':[]}),
                (gate, 'admitted_equal', {'return_value':[]}),
                (gate, 'recover_original_packets', {'side_effect':lambda original:original}),
                (gate, 'seal_storage_problems', {'return_value':[]}),
                (gate, 'retained_review_issues', {'return_value':[]}),
                (gate, 'reviews_for', {'return_value':(reviews, [])}),
                (gate, 'supplementary_reviews_missing', {'return_value':[]}),
                (gate, 'preparation_attestation', {'return_value':None}),
                (gate, 'economics_evidence', {'return_value':gold}),
                (gate, 'teaching_deadline', {'side_effect':lambda rt, day, typ, side:
                                             None if typ in gate.CLOCK_EXEMPT_TYPES else cutoff}),
                (gate.evidence, 'host_request', {'side_effect':host}),
                (service, 'provider_call', {'side_effect':provider})):
            stack.enter_context(patch.object(obj, name, **options))
        rejects('正文未结束不放行', '没有已实收的完整正文', lambda: closing_release('early'))
        for index, row in enumerate(parts, 1):
            section = gate.planned_body_segment(1, stage, row['source'], row['body_sha256'], plan)
            assert section['complete'] is (index == len(parts))
            # 最后一条使用旧档格式，要求从真实原文重建课段而保留收据绑定的原记录字节。
            extras = {} if section['complete'] else {'课段':section}
            number, _ = gate.do_release(gate.load_session(1), '讲解', stage, row['body'], '仓外正文.md',
                                        row['body_sha256'], row['source'], reviews, gate.rules(), extras)
            assert number == index
            if index < len(parts):
                assert gate.summary_body_record(gate.load_session(1), stage, source_tag) is None
        original_receipt = gate.existing_delivery_receipts(gate.load_session(1))[-1]
        body_id = original_receipt['messageId']
        body_sends = sent.copy()
        original_at = datetime.fromisoformat(original_receipt['acceptedAtUTC'])
        rejects('缺当次原消息', '原消息号', lambda: closing_release(None))
        early = 受控小结许可.capture(service.db, body_key, body_id, '继续',
                                      lambda: (original_at - timedelta(seconds=1)).isoformat(), key='early')
        rejects('正文实收前原话不放行', '早于或等于正文收件', lambda: closing_release(early['messageId']))
        wrong = 受控小结许可.capture(service.db, body_key, body_id, '继续答题吗', now, key='wrong')
        rejects('不是明确继续', '单独明确说“继续”', lambda: closing_release(wrong['messageId']))
        previous = 受控小结许可.capture(service.db, body_key, body_id, '继续', now, key='stale')
        current = 受控小结许可.capture(service.db, body_key, body_id, '继续', now, key='actual')
        rejects('旧用户事件不重用', '后续输入替换', lambda: closing_release(previous['messageId']))
        rejects('他段不重用', '对应本段已实收', lambda: closing_release(current['messageId'], from_stage='other-stage'))
        old = gate.load_session(1)
        wrong_segment = dict(old, segments=[*old['segments'], {'端':'GPT','宿主开课事件':'另一次开课','开始前放行数':len(parts)}])
        rejects('没有原开课的续段不重用', '没有已实收的完整正文',
                lambda: closing_release(current['messageId'], from_session=wrong_segment))
        # 跨日直接核许可范围。实际第2日日志不可含第1日正文。
        wrong_day = dict(old, day=2)
        rejects('跨课程日不重用', '其他课程日', lambda: gate.summary_continuation_binding(
                wrong_day, 'GPT', stage, source_tag, gate.sha_file(draft), summary['body_sha256'], '',
                current['messageId'], gate.summary_body_record(old, stage, source_tag)))
        assert sent == body_sends and len(approvals) == len(parts)

        if resume:
            prior = current
            opener = student(work, '继续第1天', key='resumed-open', label='[测试]')
            opening = service.handle('verify-original-open',
                                     dict(preflight=dict(original=opener['id'], request=dict(words='继续第1天')),
                                          current=dict(day=1, side='GPT')))
            session = gate.load_session(1)
            session['segments'].append({'端':'GPT', '宿主开课事件':opening['openingEventId'], '开始前放行数':len(parts)})
            gate.save_session(session)
            report_text = '已核回原课堂停点。'
            number, _ = gate.do_release(session, '接手报告', '', report_text, '仓外续课.md',
                                        sha(report_text.encode()), '原简报', [], gate.rules(),
                                        {'宿主开课事件':opening['openingEventId']})
            assert number == len(parts) + 1
            body_sends = sent.copy()
            current = 受控小结许可.capture(service.db, body_key, body_id, '继续', now, key='after-reopen')
            rejects('断线前继续不能沿用', '后续输入替换', lambda: closing_release(prior['messageId']))
            binding = gate.summary_continuation_binding(gate.load_session(1), 'GPT', stage, source_tag,
                                                        gate.sha_file(draft), summary['body_sha256'], '', current['messageId'])
            opened_proof = gate.read_summary_continuation(binding)['openingEvent']
            assert opened_proof['openingEventId'] == opening['openingEventId']
            previous_message = dict(role='student', messageId=current['messageId'], text='继续', attachmentRefs=[],
                                    acceptedAtUTC=prior['acceptedAtUTC'])
            rejects('原端回传的时序也须晚于当前开课', '当前真实开课后新发原话',
                    lambda: gate.summary_continuation_message(binding, previous_message, opened_proof))

        displayed = None
        if figure:
            image_row = next(row for row in plan.values() if row['kind'] == '讲解' and gate.images(row['body']))
            attachment = gate.attachment_manifest(image_row['body'])[0]
            image_text = image_row['body'][attachment['start']:attachment['end']]
            session = gate.load_session(1)
            final_text = gate.summary_body_record(session, stage, source_tag)
            marker = dict(id=final_text['课段']['id'], role='figure', companionFigure=True)
            if hasattr(gate, 'complete_body_record'):
                meta = final_text['课段']
                marker = dict(meta, complete=False, index=meta['total']+1, total=meta['total']+1, companionFigure=True)
            # 当前课件没有单独的纯图分块。本定点使用同一真实图原字节和组件登记关系试验。
            number, _ = gate.do_release(session, '讲解', stage, image_text, '仓外配图分块.md',
                                        sha(image_text.encode()), '仓外受控同段图关系', reviews, gate.rules(), {'课段':marker})
            assert number == prefix_count
            body_sends = sent.copy()
            session = gate.load_session(1)
            fig_receipt = gate.existing_delivery_receipts(session)[-1]
            assert datetime.fromisoformat(current['acceptedAtUTC']) < datetime.fromisoformat(fig_receipt['acceptedAtUTC'])
            wrong = deepcopy(session)
            wrong['releases'][-1]['课段']['id'] = '其他内容段'
            rejects('不同内容段的图不能借入', '已有其他教学放行',
                    lambda: gate.summary_continuation_binding(wrong, 'GPT', stage, source_tag,
                                                               gate.sha_file(draft), summary['body_sha256'], '',
                                                               current['messageId'], final_text))
            displayed = dict(收件=fig_receipt['messageId'], 原图SHA256=attachment['sha256'],
                             用户继续早于配图实收=True, 实际收件时间=fig_receipt['acceptedAtUTC'])

        status, output = take(current['messageId'])
        assert status == 1 and '注入已收件' in output, output
        outcome['实际小结收件后丢回执'] = output.strip()
        assert sent == [*body_sends, closing_key]
        assert len(gate.load_session(1)['releases']) == prefix_count
        assert (gate.git_dir() / '831-gate-pending.json').is_file()
        other = deepcopy(approvals[-1])
        other['key'] = alternate_key
        other['wire']['text'] = gate.printable(summary_body, 1, prefix_count + 2)
        other.pop('previousImageExpectation', None)
        alternate = other['summaryContinuationProof']['binding']
        alternate['closing'].update(key=other['key'], payloadSHA256=gate.evidence.digest(other['wire']))
        other['summaryContinuationProof'] = gate.read_summary_continuation(alternate)
        rejects('同一原话不能给另一编号预约', '已预约其他小结', lambda: service.reserve(other))
        lose_ack = False
        # 随后的消息不应把已发生的原实收改成另一次投递。
        later = 受控小结许可.capture(service.db, body_key, body_id, '稍后', now, key='after')
        assert gate.cmd_recover_delivery(SimpleNamespace()) == 0 and len(sent) == prefix_count + 1
        actual = gate.load_session(1)
        records = actual['releases']
        receipts = gate.existing_delivery_receipts(actual)
        assert len(records) == prefix_count+1 and records[-1]['类型'] == '小结' and records[-1]['审查'] == reviews
        assert records[-1]['小结继续凭据']['studentMessage']['messageId'] == current['messageId'] != later['messageId']
        assert records[-1]['小结继续凭据']['binding']['bodyRelease']['releaseSHA256'] == gate.evidence.digest(records[len(parts)-1])
        if figure:
            figure_ref, = records[-1]['小结继续凭据']['binding']['bodyRelease']['followingFigures']
            assert figure_ref['messageId'] == displayed['收件'] and figure_ref['key'] == sent[-2]
        gate.replay_summary_continuation(actual, records[-1], receipts)
        rejects('已闭合课段不可重发', '已有其他教学放行', lambda: closing_release(current['messageId']))

        _, events = service.ledger.read()
        assert [e['key'] for e in events] == [*body_sends, closing_key] and events[-1]['body'] == summary_body
        with closing(connection(service.db, True)) as con:
            delivery, = con.execute('SELECT identity,wire,receipt FROM delivery WHERE key=?', (closing_key,)).fetchall()
            auth, = con.execute('SELECT student_id,closing_key,proof FROM summary_continuation_reservation').fetchall()
            assert con.execute('SELECT COUNT(*) FROM delivery').fetchone() == (prefix_count+1,)
        assert auth == (current['messageId'], closing_key, encoded(records[-1]['小结继续凭据']))
        identity, wire, receipt = (json.loads(data) for data in delivery)
        assert wire['text'] == gate.printable(summary_body, 1, prefix_count+1)
        assert receipt == receipts[-1] and receipt['summaryContinuationSHA256'] == sha(auth[2])
        assert original_at < datetime.fromisoformat(current['acceptedAtUTC']) < datetime.fromisoformat(receipt['acceptedAtUTC'])
        assert identity['summaryContinuationSHA256'] == sha(auth[2])
        assert not (gate.git_dir() / '831-gate-pending.json').exists()
        assert gate.sha_file(source / gate.RUNTIME) == gate.sha_file(root / gate.RUNTIME) == runtime_sha
        report = dict(通过=True, 阻拦=outcome, 实际放行=identity, 实际信封=wire, 实际回执=receipt,
                      原运行账SHA256=runtime_sha, 实际收件库=str(service.db), 原裸库=str(bare),
                      核心程序SHA256=gate.sha_file(root/'发送闸门.py'), 续段=resume,
                      独立配图夹具=displayed,
                      登记原文=dict(来源=source_tag, 正文消息数=len(parts), 小结与段尾均在同条=True),
                      范围='原取、完整原段映射、原放行和核回入口、专用Git日志、仓外SQLite收件及Chromium呈现。封存审签、准入先验、端能力、安装回溯和课时截止是工程夹具。')
        store(work / '小结继续证据.json', report)
        return report


if __name__ == '__main__':
    report = run(Path(sys.argv[1]).resolve(strict=True), resume='--续段' in sys.argv[2:], figure='--配图' in sys.argv[2:])
    print(json.dumps(report, ensure_ascii=False, indent=2))
