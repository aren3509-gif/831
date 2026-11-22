"""Read-only source projection and isolated normal opening entry for criterion 14."""
from contextlib import ExitStack, nullcontext, redirect_stdout
import copy
from datetime import datetime, timedelta
import importlib.util
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


def load_gate(root):
    spec = importlib.util.spec_from_file_location('gate831_criterion14', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gate
    spec.loader.exec_module(gate)
    return gate


def execute(root):
    g = load_gate(root)
    api = g.class_gate()
    recovery = api.recovery
    receipt_module = api._r11_day_close_module
    source = g.runtime()
    registry = g.registry()
    read_runtime_sha = lambda: g.sha_file(root / g.RUNTIME)
    before = read_runtime_sha()
    rows = []
    results = {'范围': '仓外原登记和材料来源，原R5内存时钟；开课前检仅替换持权、端能力和真实宿主边界。',
               '隔离提交': g.git('rev-parse', 'HEAD'),
               '本地程序SHA256': g.sha_file(root / '发送闸门.py'), '实证': rows}

    def row(name, passed, **details):
        rows.append({'用例': name, '符合': passed, **details})
        assert passed, (name, details)

    def receipt(state):
        view = copy.deepcopy(state)
        view['occupiedClock'].pop('closed', None)
        view['occupiedClock'].pop('closedSHA256', None)
        return receipt_module.build(registry, view, source_hashes(state), vars(api.gate))

    def source_hashes(state):
        cfg = '方案/30天任务配置.json'
        return {g.REGISTRY: g.sha_file(root / g.REGISTRY), cfg: g.sha_file(root / cfg),
                g.RUNTIME: g.sha_bytes(json.dumps(state, ensure_ascii=False).encode())}

    def close(state, at, label, report):
        pend = report['pendingCandidates']
        review = dict(dayReceipt=report, teacherReviewedAllPending=True,
                      pendingReviewEvidence=label, pendingWork=pend,
                      nextStart=dict(reference=pend[0]['id'], actualReason=label),
                      actualEndEvidence=label)
        with patch.object(receipt_module, 'read_snapshot', return_value=(registry, state, source_hashes(state))):
            return recovery.close_occupied_day(state, at, label, 'other', review)

    def continuation(state, number):
        old_clock = state['occupiedClock']
        origin = datetime.fromisoformat(old_clock['lastObservedAtUTC'])
        proof = dict(sourceConfigSHA256=registry['sourceConfigSHA256'],
                     previousClosedSHA256=old_clock['closedSHA256'],
                     pendingWorkCarried=old_clock['closeEvidence']['pendingWork'],
                     sourceUserMessage='开始第1天', liveMessageRef=f'夹具续段{number}',
                     actualContinuationOpeningEvidence=f'夹具重启计时{number}',
                     remainingScheduleReview='夹具逐项对应',
                     userMessageAtUTC=(origin + timedelta(seconds=1)).isoformat())
        return api.continue_occupied_course_day(registry, state, (origin + timedelta(seconds=2)).isoformat(), proof)

    span1 = continuation(source, 1)
    span1_receipt = receipt(span1)
    span1_end = datetime.fromisoformat(span1['occupiedClock']['lastObservedAtUTC']) + timedelta(seconds=60)
    stopped = close(span1, span1_end.isoformat(), '夹具中停收口', span1_receipt)
    span2 = continuation(stopped, 2)
    row('真实原账上的第1天原事务重启和中停后续段',
        span1['day'] == span2['day'] == 1 and span1['occupiedClock']['continuationSession'] == 1
        and span2['occupiedClock']['continuationSession'] == 2 and g.restart_active(span2)
        and span2['frozenDrafts'] == source['frozenDrafts']
        and span2['pendingWorkFromPreviousDay'] == stopped['occupiedClock']['closeEvidence']['pendingWork'],
        原封存=len(source['occupiedClock']['closeEvidence']['pendingWork']),
        首续待办=len(span1_receipt['pendingCandidates']), 次续带入=len(span2['pendingWorkFromPreviousDay']))

    d2_seed = dict(source, day=2, pendingWorkFromPreviousDay=[])
    d2_seed.pop('occupiedClock')
    d2 = recovery.start_occupied_day(registry, d2_seed, '2026-12-01T02:00:00+00:00', '夹具第2天开场')
    d2_receipt = receipt(d2)
    d2_closed = close(d2, '2026-12-01T02:01:00+00:00', '夹具第2天中停', d2_receipt)
    reviewed_carry = d2_closed['occupiedClock']['closeEvidence']['pendingWork']
    advance = dict(sourceConfigSHA256=registry['sourceConfigSHA256'],
                   previousClosedSHA256=d2_closed['occupiedClock']['closedSHA256'],
                   pendingWorkCarried=reviewed_carry, actualNextDayOpeningEvidence='夹具第3天开场',
                   remainingScheduleReview='夹具带入核对')
    d3 = recovery.advance_occupied_day(registry, d2_closed, 3, '2026-12-02T02:00:00+00:00', advance)
    d3_receipt = receipt(d3)
    row('原可信普通换日保留待办、冻结原稿及后像回执',
        d3['day'] == 3 and d3['pendingWorkFromPreviousDay'] == reviewed_carry
        and d3['frozenDrafts'] == d2_closed['frozenDrafts']
        and all(item in d3_receipt['pendingCandidates'] for item in reviewed_carry),
        原第2天带入=len(reviewed_carry), 后像总欠项=len(d3_receipt['pendingCandidates']))
    try:
        recovery.advance_occupied_day(registry, d2_closed, 3, '2026-12-02T02:00:00+00:00',
                                      dict(advance, pendingWorkCarried=reviewed_carry[1:]))
    except ValueError as error:
        row('原可信普通换日拒绝丢一项', '欠项原样带入' in str(error), 结果=str(error))
    else:
        row('原可信普通换日拒绝丢一项', False)

    days = range(1, 31)
    for day in days:
        plan = g.prepared_plan(day)
        sources = [item['source'] for item in plan.values()]
        defects = g.coverage(day, registry, sources)
        row(f'真实第{day}天覆盖全部登记正文块', bool(sources) and len(sources) == len(set(sources))
            and not any('整日来源覆盖有缺口或重复' in problem for problem in defects),
            待审稿数=len(sources), 整日覆盖阻点=defects)
        if day in (1, 2, 3, 30):
            omitted = g.coverage(day, registry, sources[1:])
            row(f'真实第{day}天整日删除一块被拦', any('缺1、多0' in problem for problem in omitted))

    def cli(words, confirm=False):
        out = StringIO()
        argv = ['开课', '--原话', words, '--端', 'GPT']
        if confirm:
            argv += ['--确认原事务']
        with redirect_stdout(out):
            result = g.main(argv)
        return result, out.getvalue().strip()

    def run_open(label, state, live_receipt, words, token, *, confirm=False, proof=None, expected_day=None, native_count=0):
        brief_program = g.load_module('开课简报.py', 'criterion14_brief_builder')
        brief_output = None
        if confirm:
            real_load = brief_program.load
            wrapped_import = SimpleNamespace(util=SimpleNamespace(
                spec_from_file_location=lambda *_: SimpleNamespace(loader=SimpleNamespace(exec_module=lambda _: None)),
                module_from_spec=lambda _: SimpleNamespace(recovery=recovery, read_r11_day_receipt=lambda: live_receipt)))
            with patch.object(brief_program, 'importlib', wrapped_import), patch.object(
                brief_program, 'load', side_effect=lambda name: state if name == g.RUNTIME else real_load(name)):
                brief_output = brief_program.build().encode()
        with tempfile.TemporaryDirectory(prefix='831-c14-') as workspace, ExitStack() as mocks:
            workspace = Path(workspace)
            for member, obj in dict(PREP=workspace, SESS=workspace/'会话').items():
                mocks.enter_context(patch.object(g, member, obj))
            for member, result in dict(runtime=state, receipt_now=live_receipt, verify_capability=None,
                                       hold_authority=None, remote_session=None, git_dir=workspace).items():
                mocks.enter_context(patch.object(g, member, return_value=result))
            mocks.enter_context(patch.object(g.evidence, 'checkout_lock', return_value=nullcontext()))
            native = mocks.enter_context(patch.object(g, 'native_ok', return_value={}))
            if brief_output is not None:
                actual_run = g.subprocess.run
                mocks.enter_context(patch.object(g.subprocess, 'run', side_effect=lambda argv, **kwargs:
                    SimpleNamespace(stdout=brief_output) if argv == [sys.executable, '-B', str(root/'开课简报.py')]
                    else actual_run(argv, **kwargs)))
            if proof is not None:
                (workspace / '831-gate-open.json').write_text(json.dumps(proof, ensure_ascii=False))
            if confirm:
                assert expected_day is not None
                seal = workspace / f'第{expected_day:02d}天' / '封存清单.json'
                seal.parent.mkdir()
                seal.write_text('{}')
                # Only this transition test reaches beyond the sealed-day test. No seal is asserted here.
                for member, result in dict(self_test=[], backtrace_problems=[], token='本地后验夹具').items():
                    mocks.enter_context(patch.object(g, member, return_value=result))
            status, message = cli(words, confirm)
            row(label, status == 1 and token in message and native.call_count == native_count,
                结果=message, 宿主开课调用=native.call_count)

    run_open('真实第1天未整日封存，开课入口拒绝', source, g.receipt_now(), '开始第1天', '第1天尚无整日封存')
    run_open('首日有欠未换第2天，开课入口拒绝', source, g.receipt_now(), '开始第2天', '系统记录应上第1天')
    run_open('第1天重启未整日封存，开课入口拒绝', span1, span1_receipt, '开始第1天', '第1天尚无整日封存')
    run_open('第1天中停后第2续段仍须本日整日封存', span2, receipt(span2), '继续第1天', '第1天尚无整日封存')
    run_open('真实登记第2天未整日封存，开课入口拒绝', d2, d2_receipt, '开始第2天', '第2天尚无整日封存')
    run_open('第2天经原事务允许带入后，开第3天仍须第3天全封', d2_closed, d2_receipt,
             '开始第3天', '第3天尚无整日封存')
    run_open('原普通换日后第3天未整日封存，开课入口拒绝', d3, d3_receipt,
             '开始第3天', '第3天尚无整日封存')
    damaged = copy.deepcopy(d3)
    damaged['pendingWorkFromPreviousDay'][0]['reason'] = '夹具篡改旧欠项'
    run_open('第3天开课后检拒绝带入原件改字', damaged, d3_receipt,
             '开始第3天', '原封存欠项、次日可信回执或实际带入原件不一致', confirm=True, expected_day=3)
    opening_proof = dict(original='夹具用户消息标识', request=dict(day=3, side='GPT', words='开始第3天',
        rulesVersion=g.rules_version()), carryover=g.day_carryover_preimage(d2_closed, d2_closed['occupiedClock']))
    run_open('第3天精确带入后像经过同一后检至宿主边界', d3, d3_receipt,
             '开始第3天', '简报或学生口令未绑定', confirm=True, expected_day=3, proof=opening_proof, native_count=1)
    lost_draft = copy.deepcopy(d3)
    lost_draft['frozenDrafts'].pop(next(iter(lost_draft['frozenDrafts'])))
    run_open('第3天后检拒绝原冻结稿丢失', lost_draft, d3_receipt,
             '开始第3天', '原稿或输出事实与开课前像不一致', confirm=True, expected_day=3, proof=opening_proof)
    for day in range(4, 31):
        state = dict(source, day=day, pendingWorkFromPreviousDay=[])
        state.pop('occupiedClock')
        state = recovery.start_occupied_day(registry, state, '2026-12-01T02:00:00+00:00', '仓外普通日时钟前像')
        run_open(f'真实登记第{day}天未整日封存，开课入口拒绝', state, {}, f'开始第{day}天',
                 f'第{day}天尚无整日封存')
    row('施工读取未改正式运行账', read_runtime_sha() == before, 运行账SHA256=before)
    return results


if __name__ == '__main__':
    print(json.dumps(execute(Path(sys.argv[1]).resolve()), ensure_ascii=False, indent=2))
