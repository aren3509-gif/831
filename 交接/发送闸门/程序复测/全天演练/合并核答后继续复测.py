"""复测接手题小结使用实际合并核答收件作为继续时界。"""

from contextlib import ExitStack, closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from 隔离 import git
from 闸门启动 import module
from 受控收件 import prepare


def run(root, receiver_path=None):
    gate = module(root / '发送闸门.py', 'summary_after_merged_assessment')
    section = '1:T:真实练习段'
    stages = ['讲解登记', '接手作答', '核答']
    task = dict(activityId='本活动', attemptId='本次', writeStageId=stages[1], checkStageId=stages[2])
    frozen = dict(frozen=True, taskBinding=task, draftVersionId='v1', actualDraft='2',
                  studentMessage={'messageId':'原学生终稿'})
    rt = {'frozenDrafts':{'冻结键':frozen}}
    ident, = gate.submission_index(rt)
    question = '原接手题'
    answer_text = '原登记规范答卷的正文。'
    merged_text = '【核答】\n原答是2。\n\n【规范答卷】\n' + answer_text
    merged_raw = '---\n类型：核答反馈\n---\n' + merged_text
    question_raw = '---\n类型：接手题\n来源：材料 原接手｜全部主字段\n---\n' + question
    question_mat = dict(materialId='原接手', stageId=stages[1], activityId='本活动', contentType='netQuestion', audience='student')
    lecture_mat = dict(materialId='原讲解', stageId=stages[0], activityId='本活动', contentType='teaching')
    answer_mat = dict(materialId='原答卷', stageId=stages[2], activityId='本活动', contentType='answer',
                      requiresFrozenDraft='冻结键')
    reg = dict(materials=[lecture_mat, question_mat, answer_mat], learningTasks=[], activities=[dict(day=1, activityId='本活动',
               stages=[dict(stageId=stages[0], kind='teach-demonstrate'),
                       dict(stageId=stages[1], kind='guided-write', prerequisites=[dict(stageId=stages[0])]),
                       dict(stageId=stages[2], kind='check')])])
    body = {'M':1, 'day':1, '端':'GPT', '类型':'讲解', '阶段':stages[0], '投递SHA256':'body',
            '课段':{'id':section,'role':'body','complete':True,'material':'原讲解'},
            '接手题绑定':[{'阶段':stages[1],'材料':'原接手','题面SHA256':gate.sha_text(question)}]}
    feedback = {'M':3, 'day':1, '端':'GPT', '类型':'核答反馈', '阶段':stages[2], '投递SHA256':'feedback',
                '学生原答':'冻结稿 冻结键', '作答绑定':gate.binding_fields(ident), '草稿':'合并稿.md',
                '草稿SHA256':gate.sha_text(merged_raw), '正文SHA256':gate.sha_text(merged_text),
                '规范答卷绑定':{'items':[{'阶段':stages[2],'材料':'原答卷','来源':'材料 原答卷｜全部主字段',
                                      '正文SHA256':gate.sha_text(answer_text)}],
                              'projection':{'bodySHA256':gate.sha_text(answer_text)}}}
    receipts = [dict(messageId=mid, payloadSHA256=payload, acceptedAtUTC='2026-11-22T14:00:%02d+00:00' % second)
                for (mid,payload,second) in [('原正文','body',1),('收稿','intake',2),('合并核答','feedback',5)]]

    def receipt(number, ref, day=1):
        return {'M':number,'day':day,'类型':'事务','投递SHA256':'intake',
                '收稿凭据':dict(intent='final', binding=dict(question=ref, studentMessageId='原学生终稿',
                                    day=day, stage=stages[1], activityId='本活动', attemptId='本次'))}

    body_ref = dict(key='release:1:1', messageId='原正文', payloadSHA256='body')
    session = dict(day=1, segments=[{'端':'GPT','开始前放行数':0,'宿主开课事件':'实际开课'}],
                   releases=[body,receipt(2,body_ref),feedback], 投递回执=receipts)
    checks = {}

    def bind(sess, *, wire_sha='小结信封', **kwargs):
        return gate.summary_continuation_binding(sess, 'GPT', stages[0], '材料 小结', '小结稿', '小结正文',
                                                 wire_sha, '当前用户原话', **kwargs)

    def user(second):
        return dict(role='student', messageId='当前用户原话', text='继续', attachmentRefs=[],
                    acceptedAtUTC='2026-11-22T14:00:%02d+00:00' % second)

    def rejects(name, reason, call):
        try:
            call()
        except gate.GateError as exc:
            assert reason in str(exc), (name, str(exc))
            checks[name] = str(exc)
        else:
            raise AssertionError(name)

    with ExitStack() as stack:
        settings = {
            'runtime':dict(return_value=rt), 'registry':dict(return_value=reg),
            'summary_body_record':dict(side_effect=lambda value,*_:value['releases'][0]),
            'read_draft':dict(side_effect=lambda path: (None, merged_raw, {}, merged_text) if path=='合并稿.md' else
               (None, question_raw, {'来源':'材料 原接手｜全部主字段'}, question)),
            'project_source':dict(return_value=(question,{},[],question_mat)),
            'submission_events':dict(return_value=({}, {ident:[((1,2),'文字','','原答指纹')]}, {ident:3}, [])),
            'split_feedback_answer':dict(create=True, side_effect=lambda text:tuple(text.split('\n\n【规范答卷】\n'))),
        }
        mocks = {name:stack.enter_context(patch.object(gate, name, **options)) for name,options in settings.items()}
        bound = bind(session)
        combined = bound['bodyRelease']['combinedAssessment']
        assert bound['schema'] == gate.SUMMARY_HANDOFF_CONTINUATION_SCHEMA
        assert combined['key'] == 'release:1:3' and combined['messageId'] == '合并核答'
        for second, label in ((3,'正文后但核答前'),(5,'等于合并收件时间')):
            rejects(label, '实际收件之后新发', lambda:gate.summary_continuation_message(bound,user(second)))
        gate.summary_continuation_message(bound,user(6))
        checks['实际合并收件后新继续可用'] = True
        native_result = dict(readOnly=True,bodyDelivered=True,sameConversation=True,afterBodyCompleted=True,
                             currentStudentMessage=True,studentMessage=user(6),evidenceId='独立受控凭据',
                             boundPayloadSHA256=gate.evidence.digest(bound))
        with patch.object(gate,'native_ok',return_value=native_result):
            rejects('原宿主未核合并消息', '未核回合并核答', lambda:gate.read_summary_continuation(bound))
            native_result['afterCombinedAssessment'] = True
            assert gate.read_summary_continuation(bound)['binding'] == bound

        other = deepcopy(session)
        other['releases'][2].pop('规范答卷绑定')
        separate = {'M':4,'day':1,'端':'GPT','类型':'规范答卷','阶段':stages[2],'投递SHA256':'answer'}
        other['releases'].append(separate)
        other['投递回执'].append(dict(messageId='另发答卷', payloadSHA256='answer'))
        rejects('分别实收核答和答卷', '同一条含', lambda:bind(other))
        other = deepcopy(session)
        other['releases'][2]['规范答卷绑定']['projection']['bodySHA256'] = '非原准入字节'
        rejects('合并中答卷被换', '准入指纹不同', lambda:bind(other))
        other = deepcopy(session)
        other['releases'][2]['作答绑定']['冻结版本'] = '旧稿'
        rejects('核的是旧冻结稿', '同一冻结版本', lambda:bind(other))

        other = deepcopy(session)
        other['releases'][0].pop('接手题绑定')
        other['releases'] = other['releases'][:1]
        other['投递回执'] = other['投递回执'][:1]
        no_question = bind(other)
        assert no_question['schema'] == gate.SUMMARY_CONTINUATION_SCHEMA and 'combinedAssessment' not in no_question['bodyRelease']
        gate.summary_continuation_message(no_question,user(2))
        checks['无题段仍按正文实收'] = True

        old_body = deepcopy(bound['bodyRelease'])
        old_body.pop('combinedAssessment')
        archived = bind(session, completed=body, historical_body=old_body)
        assert archived['schema'] == gate.SUMMARY_CONTINUATION_SCHEMA
        gate.summary_continuation_message(archived,user(3))
        checks['原已实收旧版本仍可核旧证据'] = True
        rejects('现行规则不能沿用同一旧许可', '现行接手课段缺合并核答',
                lambda:bind(session, completed=body, historical_body=old_body, require_handoff_boundary=True))

        other = deepcopy(session)
        other['releases'][0].pop('接手题绑定')
        old = {'M':2,'day':1,'端':'GPT','类型':'接手题','阶段':stages[1],'投递SHA256':'old-question',
               '草稿':'旧接手题.md','来源':'材料 原接手｜全部主字段','草稿SHA256':gate.sha_text(question_raw),
               '正文SHA256':gate.sha_text(question)}
        other['releases'].insert(1,old)
        other['releases'][2] = receipt(3,dict(key='release:1:2', messageId='旧接手题', payloadSHA256='old-question'))
        other['releases'][3]['M'] = 4
        other['投递回执'].insert(1,dict(messageId='旧接手题', payloadSHA256='old-question'))
        mocks['submission_events'].return_value = ({}, {ident:[((1,3),'文字','','原答指纹')]}, {ident:4}, [])
        continued = bind(other)
        assert continued['bodyRelease']['legacyQuestion']['key'] == 'release:1:2'
        assert continued['bodyRelease']['combinedAssessment']['key'] == 'release:1:4'
        gate.summary_continuation_message(continued,user(6))
        checks['在途旧独立题也必须等新的同条合并反馈'] = True

        if receiver_path is not None:
            receiver = module(receiver_path,'post_assessment_receiver')
            directory = Path(tempfile.mkdtemp(prefix='831-post-assessment-sqlite-'))
            client, origin, db = directory/'client', directory/'origin.git', directory/'receipt.sqlite'
            git(directory,'init',str(client)); git(directory,'init','--bare',str(origin))
            git(client,'config','user.name','831 isolated unit'); git(client,'config','user.email','fixture@example.invalid')
            git(client,'remote','add','origin',str(origin))
            prepare(db)
            ledger = gate.evidence.Ledger(client)
            peer = SimpleNamespace(db=db, ledger=ledger, e=gate.evidence, side='GPT', layout_gate=gate)
            case = deepcopy(session)
            previous = None
            for row, ack, original in zip(case['releases'],case['投递回执'],('原已完成讲解','实际收稿',merged_text)):
                key = 'release:1:%d' % row['M']
                posted = gate.evidence.encoded(dict(text=original,attachments=[]))
                row['投递SHA256'] = ack['payloadSHA256'] = gate.sha_bytes(posted)
                row['正文SHA256'] = gate.sha_text(original)
                if row.get('收稿凭据'):
                    row['收稿凭据']['binding']['question']['payloadSHA256'] = case['releases'][0]['投递SHA256']
                event = dict(schema=1,kind='release',key=key,record=row,body=original)
                previous = ledger.append(event,previous)
                with closing(sqlite3.connect(db)) as con, con:
                    con.execute('INSERT INTO delivery VALUES(?,?,?,?,?)',
                                (key,gate.evidence.encoded(dict(side='GPT',eventSHA256=gate.evidence.digest(event))),
                                 posted,ack['acceptedAtUTC'],gate.evidence.encoded(ack)))
            mocks['submission_events'].return_value = ({}, {ident:[((1,2),'文字','','原答指纹')]}, {ident:3}, [])
            wire = dict(text='小结和段尾同条',attachments=[])
            bound = bind(case,wire_sha=gate.evidence.digest(wire))
            accepted = bound['bodyRelease']['combinedAssessment']
            for seconds in (3, 6):
                actual = receiver.capture(db,accepted['key'],accepted['messageId'],'继续',lambda:user(seconds)['acceptedAtUTC'])
                bound['studentMessageId'] = actual['messageId']
                if seconds == 3:
                    try:
                        receiver.read(peer,bound)
                    except ValueError as exc:
                        assert '继续早于或等于' in str(exc)
                    else:
                        raise AssertionError('真实数据层必须拒合并收件前的继续')
                else:
                    incoming = receiver.read(peer,bound)
                    assert incoming['afterCombinedAssessment'] is True
            proof = dict(binding=bound,studentMessage=incoming['studentMessage'],evidenceId=incoming['evidenceId'])
            target = bound['closing']
            request = dict(key=target['key'], wire=wire, summaryContinuationProof=proof,
                           intent=dict(type='小结',stage=target['stage'],draftSHA256=target['draftSHA256'],bodySHA256=target['bodySHA256']))
            with closing(sqlite3.connect(db)) as con, con:
                con.execute('BEGIN IMMEDIATE')
                assert receiver.reserve(con,peer,request) == gate.evidence.digest(proof)
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as con:
                assert con.execute('SELECT proof FROM summary_continuation_reservation').fetchall() == [(gate.evidence.encoded(proof),)]
            checks['实际Git与SQLite原先件唯一预约'] = dict(仓外Git=str(origin),仓外SQLite=str(db),合并提交=previous)

    actual_reg = gate.registry()
    registered_cases = (
       (1,'R5-FIRST:A1#TEACH','R5-FIRST:A1#WRITE'),
       (1,'R5-FIRST:B3#TEACH','R5-FIRST:B3#WRITE'),
       (1,'R5-FIRST:A2#ROUND#EXPLAIN','R5-FIRST:A2#ROUND#GUIDED-WRITE'),
       (8,'R5-W-A04-L03-TEACH-01#EXPLAIN','R5-W-A04-L03-TEACH-01#GUIDED-WRITE'),
    )
    for day, lecture_stage, write_stage in registered_cases:
        teacher = next(m for m in actual_reg['materials'] if m['stageId']==lecture_stage and m['contentType']=='teaching')
        material = next(m for m in actual_reg['materials'] if m['stageId']==write_stage and m['contentType']=='netQuestion')
        source = '材料 ' + material['materialId'] + '｜全部主字段'
        text = gate.project_source(source, actual_reg, day)[0]
        raw = '---\n类型：接手题\n来源：' + source + '\n---\n' + text
        lecturer = {'M':1,'day':day,'阶段':lecture_stage,'课段':{'material':teacher['materialId']}}
        row = {'M':2,'day':day,'类型':'接手题','阶段':write_stage,'草稿':'核回原字节.md','来源':source,
               '草稿SHA256':gate.sha_text(raw),'正文SHA256':gate.sha_text(text)}
        legacy = dict(day=day,releases=[lecturer,row])
        with patch.object(gate,'read_draft',return_value=(None,raw,{'来源':source},text)):
            linked, actual = gate.summary_legacy_handoff(legacy,lecturer,actual_reg)
            assert linked == gate.handoff_binding(material,text) and actual == row
            wrong_day = dict(legacy,releases=[lecturer,dict(row,day=day+1)])
            assert gate.summary_legacy_handoff(wrong_day,lecturer,actual_reg) == (None,None)
            other = deepcopy(actual_reg)
            for act in other['activities']:
                for stage in act['stages']:
                    if stage['stageId']==write_stage:
                        stage.update(kind='independent-write', prerequisites=[])
            rejects('他段或非甲型不能借用 '+write_stage, '原登记甲型关系',
                lambda:gate.summary_legacy_handoff(legacy,lecturer,other))
        checks['登记原字节旧接手可核 '+write_stage] = gate.sha_text(text)

    return dict(通过=True, 核心程序SHA256=gate.sha_file(root/'发送闸门.py'), 案例=checks,
                范围='受控夹具提供逐输出审签、原收件和原宿主回执。实际许可入口核对原冻结绑定、合并字节及收件时界。')


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]).resolve(strict=True),Path(sys.argv[2]) if len(sys.argv)>2 else None),
                     ensure_ascii=False, indent=2))
