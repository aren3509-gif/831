"""仓外按正常备课、封存和发送入口核讲解正文、小结及段尾衔接。"""
import contextlib
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest.mock import patch

from 第三条复验 import Fixture, put, sha
from 仓外占用时钟 import test_clock_receipt


FIELD = '会话测试材料.json'
SUMMARY_EVIDENCE = ('先明确记录的对象。下笔时注明资料来源。两份原记录都留作核对。'
                    '同一项目只记录一次。比较结论只针对相同的条件。原判断不推广到其他范围。'
                    '核对后的单位留在记录旁。不能确定的条件注明待查。必要时回到原记录。')
FIRST = ('## 比较两种方案\n这段帮你在方案比较题写出共同限制。\n从头讲起，先看两种方案的条件。'
         '\n这次只梳理共同条件。先把比较对象写清楚。\n\n'
         '### 题目\n两种方案分开记录，各有相同的限制。共同限制是每个方案都须遵守的条件。\n\n'
         '### 步骤\n先写下这项共同限制，再用同一口径核对。比较前分别记录两种方案。'
         '两边都采用同一投入单位。条件缺失时在原位置标出。核对完再判断是否可以直接比较。\n\n'
         '### 小结\n比较两个方案前，先写下共同限制。两边的记录按同一口径整理。'
         '记录单位分别核对。缺少的信息须留在原位置。条件相同后再比较。' + SUMMARY_EVIDENCE + '\n\n'
         '接下来沿用这项共同限制，比较两个方案的投入。下一题继续用原记录。'
         '先看两边单位，再区分两种投入。')
NEXT = ('## 检查方案投入\n这段帮你在方案比较题写出投入的比较。\n沿用前面得到的共同限制，再核对投入。'
        '\n比较范围保留原条件。先写出各自要用的单位。\n\n'
        '### 步骤\n先写两个方案的实际投入。逐项写出比较对象。用相同单位核清两项投入。'
        '原判断只限共同条件。补齐缺项后再比较。核对条件与单位是否对应。\n\n'
        '### 小结\n投入比较先核共同条件。两项投入须放在同一口径。分别保留单位。'
        '对不上条件就先补记录。最后写明比较范围。' + SUMMARY_EVIDENCE + '\n\n'
        '接下来把以上核对方法用到下一项。按原条件继续。')
MIDS = ('隔离讲解一', '隔离讲解二')


def configure(fixture):
    g, root = fixture.g, fixture.root
    fixture.configure_day()
    reg = g.registry()
    activity = next(a for a in reg['activities'] if a['day'] == 2)
    material = next(m for m in reg['materials'] if m['activityId'] == activity['activityId'])
    activities = {a['activityId'] for a in reg['activities'] if a['day'] == 2}
    reg['materials'] = [m for m in reg['materials'] if m['activityId'] not in activities]
    target = root / FIELD
    put(target, {'first': FIRST, 'second': NEXT})
    for identifier, pointer, text in zip(MIDS, ('/first', '/second'), (FIRST, NEXT), strict=True):
        record = copy.deepcopy(material)
        for key in ('answerDeliverySourceRefs', 'frameworkAfterFeedbackSourceRefs', 'sourceProjection',
                    'figureReleaseInstructions', 'requiredFigures', 'figureRefs', 'requiresFrozenDraft', 'requiresAllFrozenDrafts'):
            record.pop(key, None)
        reference = dict(file=FIELD, jsonPointer=pointer, sha256=sha(target), valueSHA256=g.vsha(text))
        record.update(materialId=identifier, audience='teacher', role='teacher-goal', contentType='teaching',
                      sourceRefs=[reference], teachingDeliverySourceRefs=[reference])
        reg['materials'].append(record)
    put(root / g.REGISTRY, reg)
    fixture.commit('仓外讲解衔接登记')


def exercise(source, temp):
    fixture = Fixture(source, temp)
    g, root = fixture.g, fixture.root
    before = sha(source / g.RUNTIME)
    configure(fixture)
    draft_dir = g.PREP / '第02天'
    fixture.entry('原备课入口将同一准入原文分为正文和小结', ['备课', '2'], reason='共6份')
    drafts = sorted(draft_dir.glob('*.md'))
    intro, paragraph1, paragraph2, summary, next_paragraph, _ = drafts
    ids = {name: int(path.stem.split('-')[0]) for name, path in zip(
        ('intro', 'first', 'last', 'summary', 'next', 'next_summary'), drafts, strict=True)}
    validation = g.validate_review

    def sign_parts(report, packet, side):
        if packet.get('分条独审依据'):
            quote = next(line for line in g.sentences(packet['正文']) if g.clause_aligned(line, packet['正文']))
            report['本条核查'] = dict(摘录=quote, 依据='隔离稿按实际顺序核对这一条的正文作用和发出时点。')
        return validation(report, packet, side)

    with patch.object(g, 'validate_review', sign_parts):
        for draft in drafts:
            if draft != summary:
                fixture.sign(draft, '试审')
    fixture.entry('小结与段尾缺两审不得封存', ['封存', '2'], ok=False, reason='需要 2')
    fixture.sign(summary, '小结和段尾共用一组审查')
    fixture.entry('正文和完整小结分别经过原双审封存入口', ['封存', '2'], reason='封存 6 条')
    fixture.commit('测试隔离真实封存原字节')

    def admission(_, request_path):
        request = json.loads(Path(request_path).read_bytes())
        hashes = {name: sha(root/name) for name in (g.REGISTRY, g.RUNTIME, g.ADMISSION_FILE, g.FIGURES)}
        body, _, _, _ = g.project_source(request['source'], g.registry(), request['day'], hashes)
        attachments = g.attachment_manifest(body)
        binding = dict(files=hashes, requestSHA256=g.evidence.digest(request), bodySHA256=g.sha_text(body),
                       attachments=attachments, rulesVersion=g.rules_version())
        return dict(allowed=True, readOnly=True, studentFactsWritten=0, studentText=body,
                    attachments=attachments, projection=binding)

    def host(side, operation, payload):
        if operation == 'read-summary-continuation':
            message = dict(role='student', messageId=payload['studentMessageId'], text='继续',
                           attachmentRefs=[], acceptedAtUTC=datetime.now(timezone.utc).isoformat())
            return dict(verified=True, readOnly=True, boundPayloadSHA256=g.evidence.digest(payload), bodyDelivered=True,
                        sameConversation=True, afterBodyCompleted=True, currentStudentMessage=True,
                        evidenceId='仓外实际续段测试', studentMessage=message)
        reply = fixture.host(side, operation, payload)
        reply.update(test_clock_receipt(payload, delivery=operation=='deliver-release'))
        if operation == 'reserve-release' and payload.get('summaryContinuationProof'):
            reply['boundSummaryContinuationSHA256'] = g.evidence.digest(payload['summaryContinuationProof'])
        if operation == 'deliver-release' and payload.get('summaryContinuationSHA256'):
            reply['summaryContinuationSHA256'] = payload['summaryContinuationSHA256']
        return reply

    fixture.lesson_state(2, 'open')
    session = g.load_session(2)
    session['segments'][0].update(开始前放行数=0, 宿主开课事件='仓外本段开课事件')
    g.save_session(session)
    fixture.g.evidence.host_request = host
    def take(number, words='', allow_summary=True):
        args = ['取', '--序号', str(ids[number]), '--学生上条', words]
        if number == 'summary' and allow_summary and hasattr(g, 'SUMMARY_CONTINUATION_SCHEMA'):
            args += ['--继续事件', '仓外学生继续消息']
        return args

    with patch.object(g.ClassroomAdmission, 'inspect_current', admission), patch.object(g, 'check_approved_sources'), \
            patch.object(g, 'progress_check', return_value=[]):
        fixture.entry('没有段首不能先发后半正文', take('last'), ok=False, reason='本段正文须从段首')
        fixture.entry('首条正文带段首原样实收', take('first'), reason='第2天·第1条')
        fixture.entry('正文没有发齐时小结被拒', take('summary'), ok=False, reason='已完整发出的登记正文')
        fixture.entry('最后一块正文完成并实收', take('last', '仓外学生回复'), reason='第2天·第2条')
        fixture.entry('不能省略小结段尾而进入下一讲解', take('next', '仓外学生回复'), ok=False, reason='同条的小结与段尾')
        if hasattr(g, 'SUMMARY_CONTINUATION_SCHEMA'):
            fixture.entry('终稿过双审仍须实际继续事件', take('summary', allow_summary=False), ok=False, reason='--继续事件')
        fixture.entry('小结和段尾作为同一条实收', take('summary'), reason='第2天·第3条')
        fixture.entry('下一段承接前一段的共同限制', take('next'), reason='第2天·第4条')
    with contextlib.closing(sqlite3.connect(fixture.db)) as con:
        received = con.execute('SELECT key,wire FROM delivery ORDER BY rowid').fetchall()
    assert len(received)==4
    closing = json.loads(received[2][1])['text']
    assert closing.index('比较两个方案前')<closing.index('接下来沿用')<closing.index('✅ 第2天·第3条')
    assert '✅ 第2天·第4条' in json.loads(received[3][1])['text']
    assert sha(source/g.RUNTIME)==before==sha(root/g.RUNTIME)

    assert g.summary_structure_problems('小结', '已核对共同限制。', {})
    assert g.summary_structure_problems('小结', '### 段尾\n接下来换题。\n\n### 小结\n核对共同限制。', {})
    assert g.summary_structure_problems('讲解', FIRST, {})
    assert g.summary_parts('核对共同限制。\n\n现在把这个条件用在下一题。', '现在把这个条件用在下一题。')
    assert g.check_lecture_head('### 步骤\n比较投入。', g.rules())
    if hasattr(g, 'registered_companion_figure'):
        assert g.summary_structure_problems('小结', '共同限制已核清。\n\n### 下一段\n看图。\n![图](例图.png)', {})
        first = dict(id='a', role='body', complete=True, index=1,total=2)
        figure = dict(id='a', role='body', complete=False,index=2,total=2,companionFigure=True)
        assert g.complete_body_record([(dict(M=1),first)]) is None
        assert g.complete_body_record([(dict(M=1),first),(dict(M=2),figure)])['M']==1
    return dict(范围='隔离课件、审查和R5宿主夹具，原备课、封存、取、投递及日志。', 正式运行账SHA256=before,
                实收=4, 小结和段尾编号=3, 下一正文编号=4, 入口=fixture.tests, 内容边界=5)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='831-lesson-flow-') as temp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(temp)), ensure_ascii=False, indent=2))
