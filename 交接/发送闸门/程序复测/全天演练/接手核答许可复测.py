"""核小结前置的原题、收稿、冻结和独立核答关联。"""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

from 闸门启动 import module


def run(root):
    gate = module(root / '发送闸门.py', 'summary_assessment_conditions')
    section = '1:T:原教学段'
    q = dict(key='release:1:1', messageId='实际接手题消息', payloadSHA256='q')
    task = dict(activityId='实际活动', attemptId='目前尝试', writeStageId='作答', checkStageId='核答')
    frozen = dict(frozen=True, taskBinding=task, draftVersionId='原冻结版本', actualDraft='实际原答',
                  studentMessage={'messageId':'原学生提交'})
    rt = {'frozenDrafts': {'原冻结键': frozen}}
    ident, = gate.submission_index(rt)
    body = {'M':1, 'day':1, '端':'GPT', '类型':'讲解', '投递SHA256':'q',
            '课段':{'id':section, 'role':'body', 'complete':True},
            '接手题绑定':[{'阶段':'作答', '材料':'接手牌', '题面SHA256':'原题SHA'}]}
    receipt = {'M':2, 'day':1, '类型':'事务', '投递SHA256':'r',
               '收稿凭据':dict(intent='final', binding=dict(question=q, studentMessageId='原学生提交',
                                                        day=1, stage='作答', activityId='实际活动', attemptId='目前尝试'))}
    check = {'M':3, 'day':1, '类型':'核答反馈', '阶段':'核答', '投递SHA256':'f',
             '学生原答':'冻结稿 原冻结键', '作答绑定':gate.binding_fields(ident)}
    answer = {'M':4, 'day':1, '类型':'规范答卷', '阶段':'核答', '投递SHA256':'a',
              '核答依据运行账摘要':'规范答卷原运行账摘要', '课段':{'material':'本实际答卷'}}
    regs = {'materials': [dict(materialId='本实际答卷', stageId='核答', activityId='实际活动',
                               requiresFrozenDraft='原冻结键'),
                          dict(materialId='接手牌', stageId='作答', activityId='实际活动', contentType='netQuestion'),
                          dict(materialId='他段题牌', stageId='作答', activityId='另一个活动', contentType='netQuestion'),
                          dict(materialId='别段答卷', stageId='核答', activityId='另一个活动',
                               requiresFrozenDraft='原冻结键')], 'learningTasks': []}
    session = dict(day=1, segments=[{'端':'GPT','开始前放行数':0,'宿主开课事件':'本段'}],
                   releases=[body, receipt, check, answer])
    student_at = '2026-11-22T14:00:03+00:00'
    actual_receipts = [dict(messageId=mid, payloadSHA256=payload, acceptedAtUTC='2026-11-22T14:00:0%d+00:00'%t)
                       for mid, payload, t in [('实际接手题消息','q',1),('收稿事务','r',2),('独立核答','f',4),('原规范答卷','a',5)]]
    results = {}

    def binding(current):
        return gate.summary_continuation_binding(current, 'GPT', '小结登记阶段', '', '小结草稿SHA',
                                                 '小结正文SHA', '小结信封SHA', '实际本次继续')

    with ExitStack() as stack:
        stack.enter_context(patch.object(gate, 'runtime', return_value=rt))
        stack.enter_context(patch.object(gate, 'registry', return_value=regs))
        stack.enter_context(patch.object(gate, 'summary_body_record', side_effect=lambda s,*_:s['releases'][0]))
        stack.enter_context(patch.object(gate, 'existing_delivery_receipts',
                                         side_effect=lambda s:actual_receipts[:len(s['releases'])]))
        verified = stack.enter_context(patch.object(gate, 'submission_events',
            return_value=({}, {ident:[((1,2),'文字','','原文SHA')]}, {ident:3}, [])))
        data = binding(session)
        assert [r['release']['key'] for r in data['bodyRelease']['followingAssessments']] == ['release:1:3','release:1:4']
        gate.summary_continuation_message(data, dict(role='student', messageId='实际本次继续', text='继续',
                                                     attachmentRefs=[],acceptedAtUTC=student_at))
        results['正文后核答前的继续可用'] = True

        def refuses(label, current, reason):
            try:
                binding(current)
            except gate.GateError as exc:
                assert reason in str(exc), (label,str(exc))
                results[label] = str(exc)
            else:
                raise AssertionError(label)

        missing = dict(session, releases=session['releases'][:2])
        refuses('未完成独立核答', missing, '小结前须独立完成')
        other = deepcopy(session)
        other['releases'][1]['收稿凭据']['binding']['question']['payloadSHA256'] = '他题'
        refuses('他题收稿不适用', other, '唯一确切的实际收稿')
        other = deepcopy(session)
        other['releases'][1]['收稿凭据']['binding']['attemptId'] = '旧尝试'
        refuses('旧尝试不适用', other, '唯一确切的实际收稿')
        other = deepcopy(session)
        other['releases'][0]['接手题绑定'][0]['材料'] = '他段题牌'
        refuses('写阶段相同但不是接手原活动', other, '唯一确切的实际收稿')
        other = deepcopy(session)
        other['releases'][2]['作答绑定']['冻结版本'] = '旧版本'
        refuses('任务相同但核的是旧版本', other, '实际核答编号缺同一冻结版本')
        other = deepcopy(session)
        other['releases'][3]['课段']['material'] = '别段答卷'
        refuses('他段规范答卷不适用', other, '已有其他教学放行')
        verified.return_value = ({}, {ident:[((1,2),'文字','','原文SHA')]}, {}, ['逐输出未核清'])
        refuses('核答判定未核清', session, '逐输出未核清')
    return dict(通过=True, 案例=results, 原程序SHA256=gate.sha_file(root/'发送闸门.py'),
                范围='定点组件以显式夹具提供已核输出和收件事实。原冻结身份、收稿归属、核答版本、摘要顺序和继续时界检查真实执行。')


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]).resolve(strict=True)), ensure_ascii=False, indent=2))
