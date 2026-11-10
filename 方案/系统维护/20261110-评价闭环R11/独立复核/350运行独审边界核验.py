"""非作者运行差分边界复核；所有运行数据均为隔离合成，无课堂事实写入。"""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
HELPER = HERE.parent / '有限深化施工/运行/R11条件深化可信接线.py'
spec = importlib.util.spec_from_file_location('sol_independent_conditional_edge_review', HELPER)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
results = []


def test(name, fn):
    try:
        fn()
        results.append(dict(name=name, passed=True))
    except Exception as exc:
        results.append(dict(name=name, passed=False, error=repr(exc)))


def rejected(fn):
    try:
        fn()
    except (ValueError, KeyError):
        return
    raise AssertionError('实际错误放行')


def require(value, message):
    if not value:
        raise AssertionError(message)


for name, runtime in [
    ('真实保护卷限时', dict(papers={'P': dict(timerStarted=True, entirePaperFrozen=False, phase='timed')})),
    ('真实保护卷续写', dict(papers={'P': dict(timerStarted=True, entirePaperFrozen=False, phase='continuation')})),
    ('真实混合卷限时', dict(assessmentSessions={'M': dict(phase='timed-writing')})),
    ('真实混合卷续写', dict(assessmentSessions={'M': dict(phase='unprompted-continuation')})),
    ('保护卷时间债', dict(paperTimeDebt={'P': dict(status='unsettled')})),
    ('原普通超时未结', dict(actualTimeOverruns={'T': dict(settled=False)})),
]:
    test(name+'不可并发条件材料', lambda runtime=runtime: rejected(lambda: helper.inactive(runtime)))

test('取消无桥终态不永久阻日结', lambda: require(
    not helper.pending(dict(extensionRounds={'T': dict(status='cancelled-no-bridge', actualTimings=[dict(day=1)])}), 1),
    '无桥取消仍在pending'))
test('未完round仍阻日结', lambda: require(
    helper.pending(dict(extensionRounds={'T': dict(status='pending', actualTimings=[dict(day=1)])}), 1) == ['T'],
    '未完round消失'))
test('已花不能退池', lambda: rejected(lambda: helper.committed(dict(plannedMinutes=10, releasedMinutes=8, spentMinutes=3, reservationRemaining=0))))
test('终身钱包包含已花及未花预约', lambda: require(
    helper.committed(dict(plannedMinutes=10, releasedMinutes=2, spentMinutes=3, reservationRemaining=5)) == 8, '钱包错误'))


def fixture(phase='work', prior_ids=None):
    task = 'SOL:SYNTHETIC'
    action = dict(kind='probe', actionId=task+':probe', minutes=1)
    round_spec = dict(taskId=task, unitId='SOL:UNIT', roundId='R1', actions=[action])
    registry = {helper.KEY: [dict(unitId='SOL:UNIT', rounds=[round_spec])]}
    observation = dict(observationId='NEW', sequence=1, fromUTC='2099-01-01T00:00:00Z', toUTC='2099-01-01T00:01:00Z', elapsedMinutes=1, phase=phase)
    runtime = dict(day=1, currentStageId='ORIGINAL', occupiedClock=dict(sequence=1, observations=[observation], occupiedMinutes=1),
        extensionActiveExecution=dict(taskId=task, phase='probe', actionId=action['actionId'], day=1, currentStageId='ORIGINAL', sequence=0, utc=observation['fromUTC'], occupiedMinutes=0),
        extensionRounds={task: dict(taskId=task, unitId='SOL:UNIT', attemptId='SOL:A', actions=[], progress=[], helpHistory=[])},
        extensionBudgetAllocations={'EXT:'+task: dict(taskId=task, plannedMinutes=10, releasedMinutes=0, spentMinutes=0, reservationRemaining=10)},
        continuations={'OLD': dict(chunkTimingEvidence={'OLD:CHUNK': [dict(clockObservationIds=prior_ids or ['OLD'])]})})
    checkpoint = dict(sourceMessageId='SYNTHETIC:MSG', actualEvidence='SYNTHETIC ONLY', probe=dict(
        actualFirstDraftOrHelp='SYNTHETIC', teacherExpressionChecked='SYNTHETIC', originalPrerequisitesStillCorrect=True, classification='new-condition-difficulty'))
    rt = SimpleNamespace(check_clock=lambda *a, **k: [], apply_ordinary_budget_allocations=lambda *a: ({}, []),
                         canonical_schedule=lambda *a: {}, check_runtime_schedule=lambda *a: [])
    return dict(recovery=rt), registry, runtime, checkpoint


def compatible_old_recovery():
    api, reg, state, checkpoint = fixture()
    result = helper.finish(api, reg, state, checkpoint)
    require(result['extensionRounds']['SOL:SYNTHETIC']['actions'] == ['probe'], '不同观察的旧补救不应阻新动作')
    require(result['continuations'] == state['continuations'], '旧补救事实被改')


test('旧补救list计时后新动作兼容正例', compatible_old_recovery)
test('旧补救观察不得再消费', lambda: rejected(lambda: helper.finish(*fixture(prior_ids=['NEW']))))


def no_work_cannot_complete(phase):
    api, reg, state, checkpoint = fixture(phase)
    try:
        result = helper.finish(api, reg, state, checkpoint)
    except ValueError:
        return
    require('probe' not in result['extensionRounds']['SOL:SYNTHETIC']['actions'], '纯等待/短休却授动作完成')
    require(result.get('extensionTimeDebts') or result['extensionRounds']['SOL:SYNTHETIC'].get('status') in ('time-debt-pending','nonwork-pending'), '未完成须有明确阻断')


test('纯等待不授教学动作完成', lambda: no_work_cannot_complete('model-wait'))
test('必要短休不顶教学动作', lambda: no_work_cannot_complete('rest'))


def bad_bridge_help(help_record=None):
    api, reg, state, checkpoint = fixture()
    rs = reg[helper.KEY][0]['rounds'][0]
    rs['outputKeys'] = ['ONE']
    rs['actions'][0]['kind'] = 'bridge'
    state['extensionActiveExecution']['phase'] = 'bridge'
    state['extensionRounds']['SOL:SYNTHETIC']['actions'] = ['probe']
    if help_record is not None:
        checkpoint['actualHelp'] = help_record
        rejected(lambda: helper.finish(api, reg, state, checkpoint))
        return
    try:
        result = helper.finish(api, reg, state, checkpoint)
    except ValueError:
        return
    history = result['extensionRounds']['SOL:SYNTHETIC']['helpHistory']
    require(history and all(h.get('taskId') == 'SOL:SYNTHETIC' and h.get('attemptId') == 'SOL:A' and h.get('outputKeys') == ['ONE'] and h.get('actualHelpContent') for h in history), '已发桥但未实际保留帮助')


test('已发教师桥不得省略实际帮助记录', bad_bridge_help)
test('教师桥帮助必须本轮task/attempt', lambda: bad_bridge_help(dict(taskId='WRONG', attemptId='WRONG', outputKeys=['ONE'], actualHelpContent='SYNTHETIC')))


def teacher_figure_rejected():
    with tempfile.TemporaryDirectory(prefix='.sol-graph-', dir=HERE) as temporary:
        root = Path(temporary)
        picture = root/'teacher.svg'
        picture.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding='utf-8')
        sha = helper.file_sha(picture)
        rs = dict(taskId='R11-D20-U05-A', outputKeys=['figure'], roles={'bridge': dict(figureDisplays=[dict(file='teacher.svg', sha256=sha)])})
        record = dict(attemptId='A', helpHistory=[])
        draft = dict(taskId=rs['taskId'], attemptId='A', sourceMessageId='MSG', draftVersionId='V', actualDraft='synthetic', intent='final',
            helpHistory=[], outputKeys=['figure'], attachmentRefs=[dict(sourceRef='teacher.svg', sha256=sha,
                studentOrigin=dict(taskId=rs['taskId'], attemptId='A', sourceMessageId='MSG', createdBy='student', actualSourceInspection='SYNTHETIC'))])
        rejected(lambda: helper.check_new_draft(dict(B=root, check_final_frozen_submission=lambda d: []), rs, record, draft))


test('伪报studentOrigin仍不能把教师SVG充学生图', teacher_figure_rejected)
summary = dict(passed=all(r['passed'] for r in results), tests=results, helperSHA256=helper.file_sha(HELPER),
               reviewerScriptSHA256=helper.file_sha(__file__), factsWritten=False, installed=False, scope='非作者纯运行边界差分，合成数据；不代表学生作答或正文再审')
(HERE/'350运行独审边界核验.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
print(json.dumps(dict(passed=summary['passed'], tests=len(results), failures=[r for r in results if not r['passed']]), ensure_ascii=False))
raise SystemExit(0 if summary['passed'] else 1)
