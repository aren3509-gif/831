"""S6 组合回归。候选内加载程序，在临时目录使用合成记录。"""
import copy
import json
import importlib.util
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def main(root):
    gate = module('发送闸门.py', 's6_gate')
    brief = module('开课简报.py', 's6_brief')
    receipt_module = module('方案/课堂执行/R11日结只读回执.py', 's6_receipt')
    teach, write, freeze, check = 'S6-T', 'S6-W', 'S6-F', 'S6-C'
    day, activity, attempt = 2, 'S6-A', 'S6-Attempt'
    opening, next_day = 'S6-FIRST', 'S6-NEXT'
    day1_activity, day1_previous, day1_resume = 'S6-A1-LATER', 'S6-D1-PREV', 'S6-D1-NEXT'
    task = {'taskId': 'S6-Task', 'outputKeys': ['S6-Output'], 'costOwner': activity, 'plannedDay': day,
            'writeStageId': write, 'freezeStageId': freeze, 'checkStageId': check, 'freezeMilestoneId': 'S6-Frozen'}
    registry = {'executionVersion': 'S6-SYNTH', 'sourceConfigSHA256': 'S6-CFG', 'learningTasks': [task],
                'activities': [], 'materials': []}
    for k, aid, stages in ((1, 'S6-A1', [(opening, 'teach-demonstrate')]),
                           (1, day1_activity, [(day1_previous, 'teach-demonstrate'),
                                               (day1_resume, 'teach-demonstrate')]),
                           (day, activity, [(teach, 'teach-demonstrate'), (write, 'guided-write'),
                                             (freeze, 'freeze-draft'), (check, 'guided-feedback')]),
                           (3, 'S6-A3', [(next_day, 'teach-demonstrate')])):
        registry['activities'].append({'day': k, 'activityId': aid, 'order': 2 if aid == day1_activity else 1,
                                       'minutes': len(stages),
                                       'stages': [dict(stageId=sid, kind=kind, minutes=1) for sid, kind in stages]})
        registry['materials'].extend(dict(stageId=sid, materialId=sid + '-Material', role='讲稿') for sid, _ in stages)
    teacher_material = dict(stageId=teach, materialId='S6-Teach-Material', activityId=activity)
    handoff_material = dict(stageId=write, materialId='S6-Handoff-Material', activityId=activity)
    registry['materials'].extend([teacher_material, handoff_material])

    def fact():
        return dict(formal=True, complete=True, actualEvidence={'eventId': 'S6-Evidence'})

    def base(k=day):
        return dict(formalStarted=True, formalStartDate='2099-01-01', day=k, timeBasis='occupied-wall-clock-v1',
                    sourceConfigSHA256='S6-CFG', occupiedClock={'closed': False, 'day': k},
                    currentStageId=write, checkpoint={'stageId': write}, completedStages={teach: fact()},
                    activeAttempts={write: dict(activityId=activity, attemptId=attempt, startedEvidence='S6-Started')})

    def question():
        return dict(M=1, 类型='净题', 阶段=write, day=day, 投递SHA256=gate.sha_text('S6 synthetic question'))

    def session(*records, k=day, side='GPT'):
        return dict(day=k, side=side, releases=list(records),
                    投递回执=[dict(messageId=f'S6-M{k}-{row["M"]}', payloadSHA256=row['投递SHA256']) for row in records])

    def other_release(number, kind, stage='', k=day, **extra):
        return dict(M=number, 类型=kind, 阶段=stage, day=k, 投递SHA256=gate.sha_text(f'S6 message {k}.{number}'), **extra)

    state = base()
    history, old_runtime = {}, {}

    def get_receipt():
        clock = state.get('occupiedClock', {})
        closed = clock.get('closed')
        projected = state
        if closed:
            projected = copy.deepcopy(state)
            projected['occupiedClock']['closed'] = False
        result = receipt_module.build(registry, projected, {receipt_module.CFG: 'S6-CFG'})
        if closed:
            result.update(status='sealed-actual-snapshot-review-required', alreadyClosed=True)
        return result

    def brief_load(name):
        return {brief.RUNTIME: state, brief.REGISTRY: registry, '当前版本.json': registry,
                '方案/30天任务配置.json': {'days': []}, '学习记录/个人档案/学习总览.json': {}}[name]

    def admission_spec(name, file):
        assert file in (root / gate.CLASS_GATE, root / '发送闸门.py')
        return SimpleNamespace(file=file, loader=SimpleNamespace(exec_module=lambda _: None))

    def only_brief(relpath, _):
        assert relpath == '开课简报.py'
        return brief

    def read_head(path, default=None):
        if path == gate.RUNTIME:
            return old_runtime
        for k, entry in history.items():
            if path == gate.rel(gate.session_path(k)):
                return entry
        return default

    def remote_adapter(rows):
        def read(*, check_events):
            events = [dict(kind='release', record=row) for row in rows]
            check_events(events)
            return 'S6-Remote-Head', events
        return SimpleNamespace(git_dir=root, read=read)

    def render(sess):
        def load_fixture(day_number):
            assert day_number == sess['day']
            return copy.deepcopy(sess)
        with patch.object(gate, 'load_session', load_fixture):
            return brief.build()

    def verify(label, sess, *, output=None, action=None, error=None, selected=None, stop=None,
               locator=None, draft_stage=None, brief_text=None):
        output = render(sess) if output is None else output
        try:
            code, projection = gate.checked_brief_code(output, state, get_receipt(), sess)
            report = gate.handover_report(sess, projection, code)
        except gate.GateError as exc:
            assert error and error in str(exc), (label, str(exc))
        else:
            assert error is None, label
            if action:
                assert action in report, (label, report)
            if selected:
                assert projection['plan'][2]['stageId'] == selected, (label, projection)
            if stop:
                assert projection['stop'] == stop, (label, projection)
                assert report.startswith(f"{sess['day']}｜{gate.stage_names(registry).get(stop, stop)}｜"), (label, report)
            if locator:
                aid, step = locator
                lines = output.splitlines()
                activity_row = next(i for i, line in enumerate(lines) if f'. {aid}｜' in line)
                assert lines[activity_row + 1] == f"   定位：python3 -B 831_mobile.py locate . '{aid}' {step}", (label, output)
            if draft_stage:
                assert f'作答阶段 {draft_stage}，尝试 {attempt}' in report, (label, report)
            if brief_text:
                assert brief_text in output, (label, output)
        print('通过 ' + label)
        if not error:
            return projection, report

    marker = '\n## 八、接手报告（必须照做）\n'

    def with_brief_code(content):
        return content + marker + brief.report_footer(gate.sha_text(content)[:8], '2099-01-01 12:00')

    def without_line(output, starts):
        content = output.partition(marker)[0]
        lines = content.splitlines(keepends=True)
        assert sum(line.startswith(starts) for line in lines) == 1
        edited = ''.join(line for line in lines if not line.startswith(starts))
        return with_brief_code(edited)

    def frozen_task(reg, _rt, task_id, *, freeze_milestone_id):
        task = next(row for row in reg['learningTasks'] if row['taskId'] == task_id)
        if not task.get('executionEvents'):
            return task
        event, = [row for row in task['executionEvents'] if row['freezeMilestoneId'] == freeze_milestone_id]
        return dict(task, **event, costOwner=event['activityId'])

    (root / '手机课堂记录').mkdir()
    (root / '手机课堂记录/系统改进约定.md').write_text('S6 合成约定\n')
    (root / '交接状态.md').write_text('S6 合成交接索引\n')
    synthetic_admission = SimpleNamespace(read_r11_day_receipt=get_receipt,
                                          check_final_frozen_submission=lambda draft: [],
                                          inspect_student_intent=lambda message, intent: [],
                                          check_attachment_refs=lambda message: [],
                                          resolve_learning_task_event=frozen_task,
                                          recovery=SimpleNamespace(object_sha=gate.evidence.digest,
                                                                   day_number=lambda k: 1 <= k <= 30))
    fixture_import = SimpleNamespace(util=SimpleNamespace(spec_from_file_location=admission_spec,
                                                          module_from_spec=lambda spec: (gate if spec.file == root / '发送闸门.py' else synthetic_admission)))

    def fixture_index(_root, aid, step):
        a = next(row for row in registry['activities'] if row['activityId'] == aid)
        return dict(plannedDay=a['day'], activityId=aid, step=step, stage=a['stages'][step - 1])

    with (
        patch.object(gate, 'ROOT', root), patch.object(gate, 'SESS', root / '发送闸门/会话'),
        patch.object(gate, 'load_module', only_brief), patch.object(gate, 'class_gate', lambda: synthetic_admission),
        patch.object(gate, 'registry', lambda: registry), patch.object(gate, 'head_json', read_head),
        patch.object(gate, 'rules', lambda: {'接手报告模板': '{天}｜{停点}｜{未完成}｜{端}｜{条}｜{确认码}'}),
        patch.object(gate, 'native_ok', side_effect=AssertionError('隔离回归不可调用真实宿主')),
        patch.object(brief, 'ROOT', root), patch.object(brief, 'BASELINE', root / '开课简报基准.json'),
        patch.object(brief, 'load', brief_load), patch.object(brief, 'importlib', fixture_import),
        patch.object(brief, 'mobile', lambda: SimpleNamespace(index=fixture_index)),
    ):
        q = question()
        waiting = session(q)
        original = render(waiting)
        verify('对照，等待本尝试提交', waiting, action='最新学生消息待核', selected=write, stop=write,
               locator=(activity, 2), draft_stage=write)
        overlay = session(q, other_release(2, '接手报告'), other_release(3, '事务'), side='Claude')
        verify('换端接手、事务在之后，仍等待本尝试', overlay, action='等学生作答', selected=write, stop=write)
        verify('本续段收口与仍未作答的实收题面冲突，暂缓定位',
               session(q, other_release(2, '收口'), other_release(3, '事务')), error='本续段收口与已有作答')

        state['completedStages'][teach].pop('actualEvidence')
        verify('学习事件缺失，持既有简报', waiting, output=original, error='缺学习事件')
        regenerated = render(waiting)
        assert '暂缓定位' in regenerated and '   定位：' not in regenerated
        verify('学习事件缺失，现场重生成', waiting, output=regenerated, error='缺学习事件')
        state = base()
        state['completedStages'].pop(teach)
        verify('前置学习事件全删，重生成仍拒绝', waiting, error='缺学习事件')

        state = base()
        state.pop('currentStageId')
        verify('系统阶段缺失，持既有简报', waiting, output=original, error='系统停点缺失')
        verify('系统阶段缺失，现场重生成', waiting, error='系统停点缺失')
        state['currentStageId'] = teach
        verify('系统阶段与开放尝试错位', waiting, error='系统停点与开放尝试不一致')

        state = base()
        for prefix, expected_error in ((f'- 第{day}天计划恢复点：', '简报计划恢复点'),
                                       ('1. ' + activity + '｜', '简报缺原日表选段'),
                                       ('   定位：', '简报缺原日表定位')):
            verify(f'简报缺行，重算指纹 {expected_error}', waiting, output=without_line(original, prefix), error=expected_error)
        verify('待提交作业缺题面放行，持既有简报', session(), output=original, error='待提交作业缺发题凭据')
        verify('待提交作业缺题面放行，现场重生成', session(), error='待提交作业缺发题凭据')
        verify('保留题面放行但丢本地投递回执', dict(waiting, 投递回执=[]), error='缺实际投递回执')

        msg = dict(messageId='S6-Student', text='合成学生原答', attachmentRefs=[])
        intent = dict(intent='final', sourceMessageId=msg['messageId'])
        proof = dict(binding=dict(studentMessageId=msg['messageId'], day=day, stage=write, activityId=activity,
                                  attemptId=attempt, question=dict(key='release:2:1', messageId='S6-M2-1',
                                                                   payloadSHA256=q['投递SHA256'])),
                     intent='final', textSHA256=gate.sha_text(msg['text']), messageSHA256=gate.evidence.digest(msg),
                     intentReviewSHA256=gate.evidence.digest(intent), attachmentRefs=[])
        received = other_release(2, '事务', write, 收稿凭据=proof, 收稿=f'文字 sha256={proof["textSHA256"]} 阶段={write} 尝试={attempt}')
        got_answer = session(q, received)
        verify('已提交未冻结，有原学生消息身份', got_answer, action='先冻结已提交的最终稿', selected=write,
               stop=write, locator=(activity, 2), draft_stage=write)
        wrong_q = copy.deepcopy(got_answer)
        wrong_q['releases'][1]['收稿凭据']['binding']['question']['messageId'] = '别条题面'
        verify('收稿存在但题面消息身份不符', wrong_q, error='未引用此前该阶段的实际发题')
        state['activeAttempts'][write]['attemptId'] = 'S6-Different'
        verify('收稿存在但为另一尝试', got_answer, error='已交稿与系统作答尝试不一致')
        state = base()

        with patch.object(gate.evidence, 'Ledger', lambda _: remote_adapter(got_answer['releases'])):
            gate.remote_session(got_answer)
            try:
                gate.remote_session(waiting)
            except gate.GateError as exc:
                assert '远端放行日志与本端会话不符' in str(exc), str(exc)
            else:
                raise AssertionError('远端保留的收稿须挡住本端单边删除')
        print('通过 远端链保留收稿，本端单边删除拒绝')

        state['activeAttempts'][write].update(writeClosed=True, writeCloseEvidence={'sourceMessageId': msg['messageId']})
        state['currentStageId'] = freeze
        verify('可信写结束，冻结阶段先处理本稿', got_answer, action='先冻结已提交的最终稿', selected=freeze,
               stop=freeze, locator=(activity, 3), draft_stage=write)
        state['currentStageId'] = check
        state['completedStages'].update({write: fact(), freeze: fact()})
        frozen = dict(frozen=True, taskBinding=dict(activityId=activity, attemptId=attempt, learningTaskId=task['taskId'],
                                                       writeStageId=write, checkStageId=check),
                      actualDraft=msg['text'], studentMessage=msg, submittedAsFinal=True, intentReview=intent,
                      submissionBinding=dict(sourceMessageId=msg['messageId']), draftVersionId='S6-V1')
        state['frozenDrafts'] = {task['freezeMilestoneId']: frozen}
        verify('已提交且冻结，只等核答', got_answer, action='先单发已冻结原稿的核答', selected=check,
               stop=check, locator=(activity, 4), draft_stage=write)
        state['currentStageId'] = teach
        verify('待核冻结稿与系统阶段错位', got_answer, error='系统停点与已冻结待核的作答不一致')
        state['currentStageId'] = check
        verify('运行账已冻结但没有收稿', waiting, error='新增冻结稿未收稿')

        ident, = gate.submission_index(state)
        body = '合成核答：合成判定。'
        draft = '---\n类型：核答反馈\n---\n' + body
        (root / '核答.md').write_text(draft)
        scope = gate.assessment_scope(registry, state, ident, frozen, body)
        claims = [dict(outputKey=task['outputKeys'][0], quote=body, correct=True, studentVerdict='correct',
                       result='S6 合成结论', method='S6 合成方法', sourceRef='S6 合成来源')]
        pin = gate.sha_text('S6 核验请求')
        gold = dict(goldId='S6-Gold', sourceEvidenceId='S6-Source', verifierRunId='S6-Run',
                    verifierPrincipal='S6-Verifier', independentOfDraftAndReviews=True, allClaimsAndConditionsVerified=True,
                    payloadSHA256=pin, boundPayloadSHA256=pin, assessmentSHA256=gate.evidence.digest(scope),
                    claims=claims, claimSetSHA256=gate.evidence.digest(claims))
        feedback = other_release(3, '核答反馈', check, 草稿='核答.md', 草稿SHA256=gate.sha_text(draft),
                                 正文SHA256=gate.sha_text(body), 作答绑定=gate.binding_fields(ident),
                                 学生原答='冻结稿 '+task['freezeMilestoneId'], 经济学核验=gold)
        checked = session(q, received, feedback, other_release(4, '接手报告'))
        state['completedStages'][check] = fact()
        verify('已核答并实收，接手报告随后，等学生继续', checked, action='等学生说“继续”', stop=check)
        verify('已核答实收后尾随事务，继续停在该段小结',
               session(q, received, feedback, other_release(4, '事务')),
               action='等学生说“继续”', selected=check, stop=check, locator=(activity, 4))
        prior_stop = dict(session(q, received, feedback, other_release(4, '收口'), other_release(5, '接手报告')),
                          中停=True, 中停凭据={'kind': '用户停课', 'eventId': 'S6-中停', 'original': '今天先停课'},
                          日结开始前放行数=3)
        verify('已核后中停收口，等继续发小结', prior_stop, action='等学生说“继续”', stop=check)
        old_close = dict(prior_stop, 中停=False, 中停凭据={},
                         segments=[{'开始前放行数': 4, '宿主开课事件': 'S6-后来续段'}])
        old_close['releases'][-1]['宿主开课事件'] = 'S6-后来续段'
        verify('已核后上一续段中停收口，本续段仍等继续发小结',
               old_close, action='等学生说“继续”', stop=check)
        verify('已核答待学生继续时本续段收口，暂缓定位',
               session(q, received, feedback, other_release(4, '收口'), other_release(5, '事务')),
               error='本续段收口与已核答后待继续的小结冲突')
        verify('有核答行而无实际投递回执',
               dict(checked, 投递回执=checked['投递回执'][:2]), error='缺实际投递回执')
        verify('已核后已有小结，按清单继续', session(q, received, feedback, other_release(4, '小结', check)),
               action='按封存清单取下一份')

        recent = copy.deepcopy(state)
        source = 'S6-讲解' + gate.HANDOFF_JOIN + 'S6-接手'
        prompt, lecture = 'S6 合成接手题。', 'S6 合成讲解。\n\nS6 合成接手题。'
        raw = f'---\n类型：讲解\n阶段：{teach}\n来源：{source}\n---\n{lecture}'
        (root / '甲型讲解.md').write_text(raw, encoding='utf-8')
        inline = other_release(1, '讲解', teach, 来源=source, 草稿='甲型讲解.md', 草稿SHA256=gate.sha_text(raw),
                               正文SHA256=gate.sha_text(lecture), 接手题绑定=[gate.handoff_binding(handoff_material, prompt)])
        inline_binding = dict(key='release:2:1', messageId='S6-M2-1', payloadSHA256=inline['投递SHA256'])

        def project(rel_source, reg, plan_day):
            assert reg is registry and plan_day == day
            return {source: (lecture, None, None, teacher_material),
                    'S6-接手': (prompt, None, None, handoff_material)}[rel_source]

        state = base()
        state['activeAttempts'] = {}
        inline_open = session(inline)
        with patch.object(gate, 'project_source', project):
            verify('甲型内嵌题已实收，尚未启动尝试', inline_open, action='最新学生消息待核', selected=write,
                   stop=write, locator=(activity, 2))
            prior_stage = 'S6-EARLIER'
            registry['activities'].append(dict(day=day, activityId='S6-Earlier-Activity', order=0, minutes=1,
                                               stages=[dict(stageId=prior_stage, kind='teach-demonstrate', minutes=1)]))
            state['completedStages'][prior_stage] = fact()
            state['currentStageId'] = prior_stage
            verify('普通日退到已发题讲解之前的另一活动', inline_open, error='普通日已实收题面不一致')
            assert '暂缓定位' in render(inline_open)
            state['currentStageId'] = teach
            verify('普通日含题讲解完成，仍在同一活动的紧邻交界', inline_open, stop=write, selected=write)
            state['currentStageId'] = write
            registry['activities'].pop()
            del state['completedStages'][prior_stage]
            reading = dict(messageId='S6-Reading', text='S6 读题一\nS6 读题二\nS6 读题三', attachmentRefs=[])
            reading_loc = dict(studentMessageId=reading['messageId'], day=day, stage=write, activityId=activity,
                               attemptId=None, question=inline_binding)

            def reading_host(side, operation, binding):
                assert (side, operation, binding) == ('GPT', 'read-student-submission', reading_loc)
                return dict(readOnly=True, binding=binding, studentMessage=reading,
                            intentReview=dict(intent='draft', purpose='reading-check'))

            with patch.object(gate, 'native_ok', reading_host):
                text, reading_proof = gate.read_guided_reading(inline_open, registry, state, write, reading['messageId'])
            assert text == reading['text'] and reading_proof['binding'] == reading_loc
            review = other_release(2, '读题核对', write, 读题依据=reading_proof)
            reviewed = session(inline, review)
            verify('甲型读题核对已投递，仍等实际作答', reviewed, action='最新学生消息待核', selected=write, stop=write)

            takeover = session(inline, review, other_release(3, '接手报告'), side='Claude')
            first_receipt = takeover['投递回执'].pop(0)
            takeover['接管回执'] = [dict(record=1, 宿主回执=dict(first_receipt, recoveredAt='2099-01-01T00:00:00Z'))]
            verify('甲型题只有接管回执，读题核对及换端之后仍等待', takeover, action='等学生作答', selected=write, stop=write)

            plain = other_release(1, '讲解', teach, 来源='S6-先讲后读')
            ordinary_read = copy.deepcopy(review)
            ordinary_read['读题依据']['binding']['question']['payloadSHA256'] = plain['投递SHA256']
            prepared = {'1': dict(kind='讲解', stage=teach, source=plain['来源']),
                        '2': dict(kind='接手题', stage=write, material_id=handoff_material['materialId'])}
            with patch.object(gate, 'prepared_plan', lambda k: prepared):
                verify('登记允许先按讲解读三行，正式接手题尚未发出', session(plain, ordinary_read),
                       selected=write, action='按封存清单取下一份')
                ordinary_read['读题依据']['binding']['question']['messageId'] = 'S6-Wrong'
                verify('讲解先读的学生凭据须回到该条讲解实收', session(plain, ordinary_read),
                       error='第2条读题回执与实际题面不一致')
            state = base()
            inline_proof = dict(proof, binding=dict(proof['binding'], question=inline_binding))
            inline_received = other_release(3, '事务', write, 收稿凭据=inline_proof, 收稿=received['收稿'])
            verify('甲型读题核对后实际提交终稿，结束等待', session(inline, review, inline_received),
                   action='先冻结已提交的最终稿', selected=write, stop=write, draft_stage=write)
            state = copy.deepcopy(recent)
            verify('甲型已核且完成小结，旧题无须重新等待',
                   session(inline, review, inline_received, dict(feedback, M=4), other_release(5, '小结', check)),
                   action='按封存清单取下一份')

        state = copy.deepcopy(recent)
        state['currentStageId'] = write
        state['completedStages'][write]['actualEvidence'] = dict(attemptId=attempt, draftVersionId='S6-V1')
        later = dict(question(), M=3, 投递SHA256=gate.sha_text('同一阶段后来另发的新题'))
        rewritten = session(q, received, later)
        _, report = verify('原稿仍待核，又实收新题，分别列出学生动作与原冻结版本',
                           rewritten, selected=write, stop=write, action='等学生作答')
        assert 'S6-V1' in report and '另有已冻结原稿保留待核' in report
        state = base()
        state['activeAttempts'] = {}
        repeated = session(q, dict(later, M=2))
        verify('同段两条不同题面均无可归属的作答', repeated, error='第1条未见同题收稿')
        state = dict(formalStarted=False, completedStages={})
        verify('未正式开课', session(k=1), action='按封存清单', selected=opening)
        state = base(1)
        state.update(currentStageId=opening, checkpoint={'stageId': teach}, activeAttempts={}, completedStages={})
        verify('第1天正式首次，忽略无未完动作的历史 checkpoint', session(k=1), selected=opening, stop=opening)
        verify('收口后尾随事务仍进入日结',
               session(other_release(1, '收口', k=1), other_release(2, '事务', k=1), k=1), action='下一步：日结')
        verify('收口后欠实际投递回执，暂缓定位',
               dict(session(other_release(1, '收口', k=1), k=1), 投递回执=[]), error='收口缺实际投递回执')

        state.update(currentStageId=day1_resume, checkpoint={'stageId': opening},
                     completedStages={opening: fact(), day1_previous: fact()})
        ordinary_brief = brief.build()
        verify('第1天普通接续，日表与报告从实际第二活动第二段继续', session(k=1), output=ordinary_brief,
               selected=day1_resume, stop=day1_resume, locator=(day1_activity, 2),
               brief_text=f'第1天计划恢复点：{day1_activity} 第2段（{day1_resume}，')
        assert '**第1天重启已开始**' not in ordinary_brief and '- 下一起点：' not in ordinary_brief
        for prefix, error in (('- 第1天计划恢复点：', '简报计划恢复点'),
                              ('2. ' + day1_activity + '｜', '简报缺原日表选段'),
                              (f"   定位：python3 -B 831_mobile.py locate . '{day1_activity}' 2", '简报缺原日表定位')):
            verify('第1天普通接续简报缺行 ' + error, session(k=1), output=without_line(ordinary_brief, prefix), error=error)

        sealed_state = copy.deepcopy(state)
        clock = sealed_state['occupiedClock']
        clock.update(closed=True, closeEvidence={'pendingWork': [{'reference': day1_resume}]})
        clock['closedSHA256'] = gate.evidence.digest(clock)
        state = sealed_state
        verify('第1天封存有未完，等待当次真实续课授权', session(k=1), selected=opening, stop='开场',
               action='按封存清单取开场白', brief_text='第1天已封存有未完，须取得本次真实续课授权')
        assert '- 第1天计划恢复点：' not in brief.build()

        state = copy.deepcopy(state)
        state['currentStageId'] = opening
        state['occupiedClock'] = {'day': 1, 'closed': False}
        policy = {'choice': '重启第1天'}
        state['occupiedClock'].update(continuationSession=1, restartPolicy=policy,
                                      startedAtUTC='2099-01-01T01:00:00Z')
        state['occupiedContinuationHistory'] = {'1': [{'restartPolicy': policy}]}
        verify('第1天已合法开始重启续段，虽有旧完成仍回开场', session(k=1), selected=opening, stop='开场',
               action='按封存清单取重启开场白', locator=('S6-A1', 1), brief_text='第1天重启已开始')

        restart_activity, restart_attempt = 'S6-D1-WORK', 'S6-D1-Attempt'
        d1_teach, d1_write, d1_freeze, d1_check = 'S6-D1-T', 'S6-D1-W', 'S6-D1-F', 'S6-D1-C'
        restart_task = dict(task, taskId='S6-D1-Task', costOwner=restart_activity, plannedDay=1,
                            writeStageId=d1_write, freezeStageId=d1_freeze, checkStageId=d1_check,
                            freezeMilestoneId='S6-D1-Frozen')
        restart_stages = [dict(stageId=sid, kind=kind, minutes=1) for sid, kind in
                          ((d1_teach, 'teach-demonstrate'), (d1_write, 'guided-write'),
                           (d1_freeze, 'freeze-draft'), (d1_check, 'guided-feedback'))]
        preceding = [other_release(i, '讲解', sid, k=1) for i, sid in
                     enumerate((opening, day1_previous, day1_resume, d1_teach), 1)]
        question_d1 = other_release(5, '净题', d1_write, k=1, at='2099-01-01T01:15:00Z')

        def restart_session(*following):
            result = session(*preceding, question_d1, other_release(6, '接手报告', k=1), *following, k=1, side='Claude')
            receipt = result['投递回执'].pop(4)
            result['接管回执'] = [dict(record=5, 宿主回执=dict(receipt, recoveredAt='2099-01-01T03:00:00Z'))]
            return result

        d1_msg = dict(messageId='S6-D1-Student', text='第1天重启合成学生原答', attachmentRefs=[])
        d1_intent = dict(intent='final', sourceMessageId=d1_msg['messageId'])
        d1_proof = dict(binding=dict(studentMessageId=d1_msg['messageId'], day=1, stage=d1_write, activityId=restart_activity,
                                     attemptId=restart_attempt, question=dict(key='release:1:5', messageId='S6-M1-5',
                                                                            payloadSHA256=question_d1['投递SHA256'])),
                        intent='final', textSHA256=gate.sha_text(d1_msg['text']), messageSHA256=gate.evidence.digest(d1_msg),
                        intentReviewSHA256=gate.evidence.digest(d1_intent), attachmentRefs=[])
        d1_received = other_release(7, '事务', d1_write, k=1, 收稿凭据=d1_proof,
                                    收稿=f'文字 sha256={d1_proof["textSHA256"]} 阶段={d1_write} 尝试={restart_attempt}')
        awaiting_d1 = restart_session()
        answered_d1 = restart_session(d1_received)
        opened_restart = state
        for freeze_stage, event_count, variant in ((d1_freeze, 0, '独立冻结段'), (d1_write, 0, '共用写作与冻结段'),
                                                   (d1_freeze, 1, '单日执行事件的独立冻结段'),
                                                   (d1_freeze, 2, '多日执行事件的独立冻结段')):
            stages = [dict(row) for row in restart_stages if freeze_stage != d1_write or row['stageId'] != d1_freeze]
            steps = {row['stageId']: step for step, row in enumerate(stages, 1)}
            registered_task = dict(restart_task, freezeStageId=freeze_stage)
            mapping = registered_task
            if event_count:
                keys = ('writeStageId', 'freezeStageId', 'checkStageId', 'freezeMilestoneId')
                mapping = {key: registered_task.pop(key) for key in keys}
                mapping.update(activityId=restart_activity, plannedDay=1, plannedCheckDay=1)
                events = [mapping]
                if event_count == 2:
                    future = {key: task[key] for key in keys}
                    future.update(activityId=activity, plannedDay=day, plannedCheckDay=day)
                    events.insert(0, future)
                registered_task['executionEvents'] = events
                stages[steps[d1_write] - 1]['kind'] = 'complete-foundation-write'
                stages[steps[d1_check] - 1]['kind'] = 'foundation-feedback'
            registry['learningTasks'].append(registered_task)
            registry['activities'].append(dict(day=1, activityId=restart_activity, order=3, minutes=len(stages), stages=stages))
            state = copy.deepcopy(opened_restart)
            state['completedStages'].update({day1_resume: fact(), d1_teach: fact()})
            original_attempt = dict(activityId=restart_activity, attemptId=restart_attempt,
                                    startedEvidence={'observedStart': '2099-01-01T02:00:00Z'})
            if variant == '独立冻结段':
                # 沿用真实的题面绑定及读题核对入口，加入第1天第3项第2段。
                d1_source = '合成第1天讲解' + gate.HANDOFF_JOIN + '合成第1天接手'
                d1_teacher = dict(teacher_material, stageId=d1_teach, activityId=restart_activity)
                d1_prompt = dict(handoff_material, materialId='S6-D1-Handoff', stageId=d1_write,
                                 activityId=restart_activity)
                registry['materials'].append(d1_prompt)
                d1_raw = raw.replace(source, d1_source).replace(teach, d1_teach)
                (root / '重启讲解.md').write_text(d1_raw, encoding='utf-8')
                launch = dict(inline, M=4, day=1, 阶段=d1_teach, 草稿='重启讲解.md', 来源=d1_source,
                              草稿SHA256=gate.sha_text(d1_raw), 接手题绑定=[gate.handoff_binding(d1_prompt, prompt)])
                def d1_project(src, reg, k):
                    assert reg is registry and k == 1
                    return {d1_source: (lecture, None, None, d1_teacher),
                            '合成第1天接手': (prompt, None, None, d1_prompt)}[src]

                state['currentStageId'] = d1_write
                delivered_at = '2099-01-01T01:02:00Z'
                submitted = session(*preceding[:3], launch, k=1)
                submitted['投递回执'][-1]['acceptedAtUTC'] = delivered_at
                with patch.object(gate, 'project_source', d1_project):
                    verify('重启甲型题已投递未计时', submitted, selected=d1_write, stop=d1_write,
                           locator=(restart_activity, 2), action='等学生作答')
                    expected_loc = dict(studentMessageId=reading['messageId'], day=1, stage=d1_write,
                                        activityId=restart_activity, attemptId=None,
                                        question=dict(key='release:1:4', messageId='S6-M1-4',
                                                      payloadSHA256=launch['投递SHA256']))
                    def read_d1(side, operation, binding):
                        assert (side, operation, binding) == ('GPT', 'read-student-submission', expected_loc)
                        return dict(readOnly=True, binding=binding, studentMessage=reading,
                                    intentReview=dict(intent='draft', purpose='reading-check'))
                    with patch.object(gate, 'native_ok', read_d1):
                        text, rd = gate.read_guided_reading(submitted, registry, state, d1_write, reading['messageId'])
                    assert text == reading['text'] and rd['binding'] == expected_loc
                    reading_row = other_release(5, '读题核对', d1_write, k=1, 读题依据=rd, at='2099-01-01T01:03:00Z')
                    with_reading = session(*submitted['releases'], reading_row, k=1, side='Claude')
                    with_reading['投递回执'][3]['acceptedAtUTC'] = delivered_at
                    verify('重启同题已有学生三行读题回执，未计时换端', with_reading, selected=d1_write, stop=d1_write,
                           locator=(restart_activity, 2), action='等学生作答')
                    same_second = copy.deepcopy(with_reading)
                    same_second['投递回执'][3]['acceptedAtUTC'] = '2099-01-01T01:03:00.100000Z'
                    same_second['投递回执'][4]['acceptedAtUTC'] = '2099-01-01T01:03:00.850000Z'
                    verify('秒精度读题可晚于同秒前序实收', same_second, selected=d1_write,
                           stop=d1_write, locator=(restart_activity, 2), action='等学生作答')
                    reversed_reading = copy.deepcopy(same_second)
                    reversed_reading['投递回执'][4]['acceptedAtUTC'] = '2099-01-01T01:03:00.050000Z'
                    verify('同秒读题实收明确早于前序实收，暂缓定位', reversed_reading,
                           error='读题放行或实收早于所引前序讲解或题面的实际送达')
                    exact_reading = copy.deepcopy(same_second)
                    exact_reading['releases'][4]['at'] = '2099-01-01T01:03:00.000000Z'
                    verify('精确读题放行明确早于同秒前序实收，暂缓定位', exact_reading,
                           error='读题放行或实收早于所引前序讲解或题面的实际送达')
                    old_at = '2098-12-20T01:20:00Z'
                    missing = copy.deepcopy(with_reading)
                    del missing['releases'][3]['接手题绑定']
                    verify('讲解正文和三行引用同在，内嵌登记缺失', missing, error='第4条实际题面核不回')
                    del missing['releases'][3]['来源']
                    verify('放行行的组合来源也删掉，原讲解头仍可读', missing, error='组合来源的讲解缺接手题绑定')
                    for field in ('textSHA256', 'messageSHA256', 'intentReviewSHA256'):
                        altered = copy.deepcopy(with_reading)
                        row = altered['releases'][-1]
                        row['审查'] = [{'读题依据SHA256': gate.evidence.digest(rd)}]
                        row['读题依据'][field] = '0' * 64
                        verify('学生原读题独审引用冲突 '+field, altered, error='第5条读题回执与实际题面不一致')
                    wrong_student = copy.deepcopy(with_reading)
                    wrong_student['releases'][-1]['学生原答'] = '学生事件 S6-Other'
                    verify('另一学生事件不能代同一读题回执', wrong_student, error='学生原答与学生事件号冲突')
                    collided = copy.deepcopy(submitted)
                    collided['releases'][-1]['at'] = delivered_at
                    collided['投递回执'][-1]['acceptedAtUTC'] = old_at
                    verify('同题放行与实际送达有已知时间反证', collided, error='第4条实际题面核不回')
                    state['completedStages'][d1_write] = dict(fact(), actualEvidence={'observedAtUTC': old_at})
                    verify('原完成先于本次新发，保留原事实仍定位本次作答', with_reading,
                           selected=d1_write, stop=d1_write, action='等学生作答')
                    state['completedStages'][d1_write] = fact()
                    verify('同段完成与实收题无法定先后，暂缓定位', with_reading, error='缺同题收稿或新发先后证据')
                    del state['completedStages'][d1_write]
                    state['activeAttempts'][d1_write] = dict(original_attempt, writeClosed=True,
                        startedEvidence={'observedStart': '2098-12-20T01:00:00Z'}, writeCloseEvidence={'observedEnd': old_at})
                    verify('旧尝试先于新发题闭合，仍等新题作答', with_reading, selected=d1_write, action='等学生作答')
                    state['activeAttempts'][d1_write] = original_attempt
                    old_only = copy.deepcopy(submitted)
                    old_only['投递回执'][-1]['acceptedAtUTC'] = old_at
                    verify('重启新尝试只有前一轮原题', old_only, error='不在同一重启轮次')
                    unanchored = copy.deepcopy(awaiting_d1)
                    del unanchored['releases'][4]['at']
                    verify('接管时刻不能证明重启新尝试已收到原题', unanchored, error='题面或续段缺可信时间')
                    del state['activeAttempts'][d1_write]
                    current_output = render(with_reading)
                    assert brief.plan_resume_line(1, (registry['activities'][-1], 2, stages[1])) in current_output

                    def save_release_snapshot(row, original):
                        data = json.dumps(original, ensure_ascii=False).encode()
                        sha = gate.sha_bytes(data)
                        name = f'S6-原运行账-{sha}.json'
                        (root / name).write_bytes(data)
                        row.update(运行账快照=name, 放行前={'runtimeSHA256': sha})

                    historic = copy.deepcopy(with_reading)
                    historic['segments'] = [
                        {'开始前放行数': 0, '宿主开课事件': 'S6-旧开课', '端': 'GPT', 'at': '2098-12-31T22:00:00Z'},
                        {'开始前放行数': 5, '宿主开课事件': 'S6-重启', '端': 'Claude', 'at': '2099-01-01T01:00:02Z'},
                    ]
                    historic_clock = {'day': 1, 'startedAtUTC': historic['segments'][0]['at'], 'closed': False}
                    for number, minute in ((4, '50'), (5, '51')):
                        row = historic['releases'][number - 1]
                        row['at'] = f'2099-01-01T00:{minute}:00Z'
                        historic['投递回执'][number - 1]['acceptedAtUTC'] = f'2099-01-01T00:{minute}:01Z'
                        save_release_snapshot(row, dict(state, occupiedClock=historic_clock))
                    verify('重启前题面与读题的原时钟相符，保留历史', historic, selected=opening,
                           stop=opening, locator=('S6-A1', 1), action='按封存清单')
                    # 旧回执可能缺题面实收时间；原时钟观察仍给出前序放行的下界。
                    source_floor = copy.deepcopy(historic)
                    source_row, reading_row = source_floor['releases'][3:5]
                    reading_row['at'] = source_row['at']
                    del source_floor['投递回执'][3]['acceptedAtUTC']
                    save_release_snapshot(source_row, dict(state, occupiedClock=dict(
                        historic_clock, lastObservedAtUTC='2099-01-01T00:50:00.500000Z')))
                    reading_receipt = source_floor['投递回执'][4]
                    reading_receipt['acceptedAtUTC'] = '2099-01-01T00:50:00.400000Z'
                    verify('旧前序缺实收时间，读题早于原观察下界', source_floor,
                           error='读题放行或实收早于所引前序讲解或题面的实际送达')
                    reading_receipt['acceptedAtUTC'] = '2099-01-01T00:50:00.850000Z'
                    verify('旧前序缺实收时间，读题晚于同秒原观察下界', source_floor,
                           selected=opening, stop=opening, locator=('S6-A1', 1), action='按封存清单')
                    same_second_history = copy.deepcopy(historic)
                    for number, minute in ((4, '50'), (5, '51')):
                        original = dict(historic_clock, lastObservedAtUTC=f'2099-01-01T00:{minute}:00.100000Z')
                        save_release_snapshot(same_second_history['releases'][number - 1], dict(state, occupiedClock=original))
                        same_second_history['投递回执'][number - 1]['acceptedAtUTC'] = f'2099-01-01T00:{minute}:00.850000Z'
                    verify('旧题面与读题的实收在同秒原时钟观察后，保留历史', same_second_history,
                           selected=opening, stop=opening, locator=('S6-A1', 1), action='按封存清单')
                    reversed_observation = copy.deepcopy(same_second_history)
                    reversed_observation['投递回执'][3]['acceptedAtUTC'] = '2099-01-01T00:50:00.050000Z'
                    verify('旧题实收明确早于同秒原观察，暂缓定位', reversed_observation,
                           error='第4条题面放行或实收与放行前快照的续段不符：放行早于原时钟观察')
                    closed_history = copy.deepcopy(historic)
                    original = dict(historic_clock, closed=True, lastObservedAtUTC='2099-01-01T00:50:30Z')
                    save_release_snapshot(closed_history['releases'][4], dict(state, occupiedClock=original))
                    verify('原快照已封存的旧读题暂缓定位', closed_history, error='原时钟已封存')
                    untimed_history = copy.deepcopy(historic)
                    del untimed_history['releases'][4]['at']
                    del untimed_history['投递回执'][4]['acceptedAtUTC']
                    save_release_snapshot(untimed_history['releases'][4], state)
                    verify('旧读题缺放行与实收时刻，不能据本轮快照定位', untimed_history,
                           error='第5条读题或续段缺可信时间')
                    for number, kind in ((4, '题面'), (5, '读题')):
                        conflict = copy.deepcopy(historic)
                        save_release_snapshot(conflict['releases'][number - 1], state)
                        bad_brief = render(conflict)
                        verify(f'重启前{kind}的原快照属于重启时钟，暂缓定位', conflict, output=bad_brief,
                               error=f'第{number}条{kind}放行或实收与放行前快照的续段不符')
                        assert '暂缓定位' in bad_brief and '   定位：' not in bad_brief

                    open_report = other_release(5, '接手报告', k=1, 端='Claude', 宿主开课事件='S6-换端',
                                                at='2099-01-01T01:10:01Z')
                    original_key = restart_task['freezeMilestoneId']
                    ref = '冻结稿 ' + original_key
                    body = 'S6 旧读题核对'
                    raw_reading = f'---\n类型：读题核对\n阶段：{d1_write}\n学生原答：{ref}\n---\n{body}'
                    (root / '旧读题原稿.md').write_text(raw_reading, encoding='utf-8')
                    legacy_reading = other_release(6, '读题核对', d1_write, k=1, 端='Claude', 学生原答=ref,
                        草稿='旧读题原稿.md', 草稿SHA256=gate.sha_text(raw_reading), 正文SHA256=gate.sha_text(body),
                        at='2099-01-01T01:11:00Z')
                    resumed = session(*submitted['releases'], open_report, legacy_reading, k=1, side='Claude')
                    resumed['segments'] = [
                        {'开始前放行数': 0, '宿主开课事件': 'S6-首开', '端': 'GPT', 'at': '2099-01-01T01:00:01Z'},
                        {'开始前放行数': 4, '宿主开课事件': 'S6-换端', '端': 'Claude', 'at': '2099-01-01T01:10:00Z'},
                    ]
                    resumed['投递回执'][3]['acceptedAtUTC'] = delivered_at
                    resumed['投递回执'][4]['acceptedAtUTC'] = '2099-01-01T01:10:02Z'
                    original_draft = dict(frozen=True, actualDraft='S6 原答', draftVersionId='S6-旧版甲',
                        taskBinding=dict(activityId=restart_activity, attemptId='S6-旧尝试',
                                         writeStageId=d1_write, checkStageId=d1_check))
                    frozen = {original_key: original_draft}
                    with patch.dict(state, frozenDrafts=frozen), patch.dict(old_runtime, frozenDrafts=frozen):
                        save_release_snapshot(legacy_reading, state)
                        # 旧回执只留确切编号及原放行时刻，接手报告由开封事件绑定。
                        verify('换端接手后按旧冻结稿及回执核回读题', resumed, selected=d1_write, stop=d1_write,
                               locator=(restart_activity, 2), action='等学生作答')

                    # 第2个续段沿同一轮重启接续，上一续段已收到的题仍待答。
                    first_clock = state['occupiedClock']
                    state['occupiedContinuationHistory']['1'].append(dict(clock=dict(first_clock, closed=True), restartPolicy=policy))
                    state['occupiedClock'] = dict(first_clock, continuationSession=2, startedAtUTC='2099-01-02T00:00:00Z')
                    verify('重启第二个续段保留首个续段的同题读题进度', with_reading, selected=d1_write, stop=d1_write,
                           locator=(restart_activity, 2), action='等学生作答')
                    state['occupiedContinuationHistory']['1'].pop()
                    state['occupiedClock'] = first_clock
                    takeover_d1 = copy.deepcopy(with_reading)
                    original_ack = takeover_d1['投递回执'].pop(3)
                    takeover_d1['接管回执'] = [dict(record=4, 宿主回执=dict(original_ack, recoveredAt='2099-01-01T03:00:00Z'))]
                    verify('未计时接管沿用实际题面实收时刻', takeover_d1, selected=d1_write, stop=d1_write,
                           locator=(restart_activity, 2), action='等学生作答')
                    no_reading_receipt = copy.deepcopy(with_reading)
                    no_reading_receipt['投递回执'].pop()
                    verify('读题核对放行缺实际投递回执', no_reading_receipt, error='与投递、接管回执数量不符')
                    no_clock = copy.deepcopy(submitted)
                    no_clock['投递回执'][-1].pop('acceptedAtUTC')
                    verify('题面与旧格式放行都缺时刻，暂缓定位', no_clock, error='题面或续段缺可信时间')
                    assert '暂缓定位' in render(no_clock) and '   定位：' not in render(no_clock)
                    no_clock['releases'][-1]['at'] = delivered_at
                    verify('旧回执由同一放行时间核回', no_clock, selected=d1_write, stop=d1_write, locator=(restart_activity, 2))
                    tampered_stage = copy.deepcopy(with_reading)
                    tampered_stage['releases'][-1]['阶段'] = day1_resume
                    verify('读题行错指其他阶段但仍引用当前题', tampered_stage, error='读题回执与实际题面不一致')

                    locator = f"   定位：python3 -B 831_mobile.py locate . '{restart_activity}' "
                    stale = with_brief_code(current_output.partition(marker)[0].replace(locator + '2', locator + '1'))
                    verify('已投递未计时时原日表退回开场，重算指纹仍拦', with_reading, output=stale,
                           error='简报缺原日表定位或定位不符')
                    wrong = copy.deepcopy(with_reading)
                    wrong['releases'][-1]['读题依据']['binding']['question']['messageId'] = 'S6-Wrong-Question'
                    verify('已读的是别的题面，拒绝同题接续', wrong, error='读题回执与实际题面不一致')
                    state['currentStageId'] = day1_resume
                    verify('本次题已投递但系统退回前一活动', with_reading, error='系统停点与本次重启已实收题面不一致')
                    state['currentStageId'] = opening
                    old_question = copy.deepcopy(submitted)
                    old_question['投递回执'][-1]['acceptedAtUTC'] = '2098-12-31T23:00:00Z'
                    verify('重启刚开场保留前次已投递题面', old_question, selected=opening, stop=opening,
                           locator=('S6-A1', 1), action='按封存清单')
                    state['currentStageId'] = d1_write
                    state['activeAttempts'][d1_write] = original_attempt
                    verify('重启同一道题开始计时，日表和报告仍指同一尝试', with_reading, selected=d1_write,
                           stop=d1_write, locator=(restart_activity, 2), action=restart_attempt)
                    verify('已开始计时仍须读回此前三行的同题绑定', wrong, error='读题回执与实际题面不一致')
                registry['materials'].pop()
            state['activeAttempts'][d1_write] = original_attempt
            for phase, stage, action, curr_session in (
                    ('待答', d1_write, '等学生作答，不发新内容', awaiting_d1),
                    ('待冻', freeze_stage, '先冻结已提交的最终稿', answered_d1),
                    ('待核', d1_check, '先单发已冻结原稿的核答', answered_d1)):
                state['currentStageId'] = stage
                if phase == '待冻':
                    original_attempt.update(writeClosed=True, writeCloseEvidence={'sourceMessageId': d1_msg['messageId']})
                if phase == '待核':
                    state['completedStages'].update({sid: fact() for sid in (d1_write, freeze_stage)})
                    state['frozenDrafts'] = {restart_task['freezeMilestoneId']: dict(
                        frozen=True, taskBinding=dict(activityId=restart_activity, attemptId=restart_attempt,
                                                      learningTaskId=restart_task['taskId'], writeStageId=d1_write,
                                                      checkStageId=d1_check),
                        actualDraft=d1_msg['text'], studentMessage=d1_msg, submittedAsFinal=True, intentReview=d1_intent,
                        submissionBinding=dict(sourceMessageId=d1_msg['messageId']), draftVersionId='S6-D1-V1')}
                output = render(curr_session)
                step = steps[stage]
                position, report = verify(f'第1天重启 {variant} {phase}，按当前第{step}段接手', curr_session, output=output,
                                          action=action, selected=stage, stop=stage, locator=(restart_activity, step),
                                          brief_text=f'3. {restart_activity}｜{len(stages)}分｜从第{step}段起｜')
                identity = f'活动 {restart_activity}，作答阶段 {d1_write}，尝试 {restart_attempt}'
                assert action in position['next'] and identity in position['next'] and identity in report, report
                if phase == '待冻':
                    assert f'学生事件 {d1_msg["messageId"]}' in report, report
                    if freeze_stage == d1_write or event_count == 2:
                        verify(f'第1天重启 {variant} 缺接管投递回执', dict(answered_d1, 接管回执=[]),
                               error='第5条实际题面核不回：既往回执')
                        closure = original_attempt.pop('writeCloseEvidence')
                        verify(f'第1天重启 {variant} 缺闭合凭据，重生成仍拒绝', answered_d1,
                               error='已交待冻结的作答缺已登记的冻结阶段或闭合凭据')
                        original_attempt['writeCloseEvidence'] = closure
                        wrong_mapping = [('freezeStageId', d1_check)]
                        if event_count:
                            wrong_mapping.extend([('plannedDay', day), ('activityId', day1_activity), ('writeStageId', day1_previous)])
                        for field, wrong in wrong_mapping:
                            original_value = mapping[field]
                            mapping[field] = wrong
                            verify(f'第1天重启 {variant} 错配 {field}，重生成仍拒绝', answered_d1,
                                   error=('系统停点与本次重启' if field == 'freezeStageId' else
                                          '已交待冻结的作答缺已登记的冻结阶段或闭合凭据'))
                            mapping[field] = original_value
                if phase == '待核':
                    assert '冻结版本 S6-D1-V1' in report and '待核输出 S6-Output' in report, report
                if phase in ('待冻', '待核') and event_count == 2:
                    other_stage = d1_check if phase == '待冻' else freeze_stage
                    for wrong_stage in (other_stage, day1_resume):
                        state['currentStageId'] = wrong_stage
                        verify(f'第1天重启本次原稿{phase}，系统错指 {wrong_stage}，重生成仍拒绝', curr_session,
                               error='系统停点与本次重启')
                    state['currentStageId'] = stage
                if phase == '待核' and event_count == 2:
                    closure = original_attempt.pop('writeCloseEvidence')
                    verify('第1天重启本次待核原稿缺闭合凭据，重生成仍拒绝', curr_session,
                           error='本次重启已冻结待核的作答缺闭合凭据')
                    original_attempt['writeCloseEvidence'] = closure
                    start = original_attempt['startedEvidence']['observedStart']
                    original_attempt['startedEvidence']['observedStart'] = '2098-12-31T03:00:00Z'
                    state['currentStageId'] = opening
                    verify('第1天重启开场保留前次同活动、同尝试的待核原稿，先补核', curr_session,
                           action=action, selected=opening, stop=d1_check, locator=('S6-A1', 1))
                    original_attempt['startedEvidence']['observedStart'] = start
                    state['currentStageId'] = stage
                if phase == '待冻' or (phase == '待核' and freeze_stage == d1_freeze):
                    content = output.partition(marker)[0]
                    locator = f"   定位：python3 -B 831_mobile.py locate . '{restart_activity}' "
                    stale = with_brief_code(content.replace(locator + str(step), locator + '1'))
                    verify(f'第1天重启 {variant} {phase}定位回退，重算标识仍拒绝', curr_session, output=stale,
                           error='简报缺原日表定位或定位不符')
            registry['learningTasks'].pop()
            registry['activities'].pop()

        state = recent
        history[day] = checked
        clock = state['occupiedClock']
        clock.update(closed=True, closeEvidence={'pendingWork': []})
        clock['closedSHA256'] = gate.evidence.digest(clock)
        verify('已封存，前检选次日原日表', session(k=3), selected=next_day, stop=next_day)
        state.update(day=3, occupiedClock={'day': 3, 'closed': False}, dayTransitionEvidence={'S6': True})
        verify('合法换日后旧 currentStageId 未充当现停点', session(k=3), selected=next_day, stop=next_day)


def verify_registered_freezes():
    brief = module('开课简报.py', 's6_registration_check')
    reg = json.loads((REPO / brief.REGISTRY).read_text(encoding='utf-8-sig'))
    owners = {stage['stageId']: (activity['day'], activity['activityId'])
              for activity in reg['activities'] for stage in activity['stages']}
    # 从写作阶段所在的真实活动反查；与待测函数读取任务上的活动标识/日期相互独立。
    expected = {}
    for task in reg['learningTasks']:
        for entry in task.get('executionEvents') or [task]:
            write, freeze = entry.get('writeStageId'), entry.get('freezeStageId')
            if write and freeze:
                expected.setdefault((*owners[write], freeze), set()).add(write)
    for key, stages in expected.items():
        assert brief.registered_freeze_writes(reg, *key) == stages, key
    assert expected, '正式登记缺写作与冻结段映射'
    print(f'登记核对通过 {len(expected)} 个实际写作日、活动及冻结段组合')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='831-s6-author-repro-') as folder:
        main(Path(folder))
    verify_registered_freezes()
