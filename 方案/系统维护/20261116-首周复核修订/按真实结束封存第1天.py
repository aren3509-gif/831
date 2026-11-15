"""补登验收后才调用原 close_occupied_day；不补造暂停，不开启下一课。"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
RUN = ROOT / '方案/课堂执行/正式课堂运行证据R5.json'


def main():
    spec = importlib.util.spec_from_file_location('day1_original_gate', ROOT / '方案/课堂执行/课堂准入核验R5.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    raw = RUN.read_bytes()
    state = json.loads(raw)
    clock = state['occupiedClock']
    assert state['day'] == 1 and not clock.get('closed')
    assert not gate.recovery.check_occupied_clock(state, allow_overrun=True)
    wrapped_receipt = gate.read_r11_day_receipt()
    registry = json.loads((ROOT / '方案/课堂执行/已审课堂活动登记R5.json').read_bytes())
    hashes = {rel: hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() for rel in (
        '方案/课堂执行/已审课堂活动登记R5.json', '方案/30天任务配置.json',
        '方案/课堂执行/正式课堂运行证据R5.json')}
    # 原validate_close严格核原build结果；条件深化包装的展示键另核，不改旧协议。
    receipt = gate._r11_day_close_module.build(registry, state, hashes, vars(gate))
    assert receipt['pendingCandidates'] == wrapped_receipt['pendingCandidates']
    assert not any(wrapped_receipt.get(k) for k in (
        'conditionalDepthPending', 'conditionalDepthActive', 'originalCheckActive'))
    pending = receipt['pendingCandidates']
    assert len(pending) == 63, '先核清五份历史原稿补登：68→63，不清掉无充分核答证据的欠项'
    first = next(s['stageId'] for a in sorted(registry['activities'], key=lambda a: a['order'])
                 if a['day'] == 1 for s in a['stages'] if s['stageId'] not in state.get('completedStages', {}))
    assert first == 'R5-FIRST:B2#ROUND#GUIDED-WRITE'
    assert not any(not a.get('writeClosed') for a in state.get('activeAttempts', {}).values())
    assert len(state.get('frozenDrafts', {})) == 5
    end = clock['lastObservedAtUTC']
    assert end == '2026-11-11T14:36:40.866723+00:00'
    evidence = {
        'actualEndEvidence': {
            'observedEndAtUTC': end,
            'sourceObservationId': clock['observations'][-1]['observationId'],
            'sourceFactSHA256': clock['observations'][-1]['factSHA256'],
            'source': '正式课堂运行证据R5.json occupiedClock最后可信日结观察；对照D1课堂时序及交接历史日结',
            'review': '采用原可信时钟22:36:40.866723北京时间；22:42是交接摘要时刻，不作为新增课堂分钟。无补造暂停。',
        },
        'dayReceipt': receipt,
        'teacherReviewedAllPending': True,
        'pendingReviewEvidence': '逐项核63项原回执：第1天B2跟写、B3、日表4—11及尚缺精确核答绑定；全部原样保留，未答不记错。五历史稿只补真实执行和原稿，不冒完整独立正确/保持。',
        'pendingWork': pending,
        'nextStart': {
            'reference': 'STAGE:R5-FIRST:B2#ROUND#GUIDED-WRITE',
            'label': '第1天续：B2跟写',
            'actualReason': '用户2026-11-16 06:26原话“甲”：第1天未完先续完，学完才开第2天。',
        },
        'continuationChoice': {'sourceUserMessage': '甲', 'messageAtBeijing': '2026-11-16 06:26',
                               'liveMessageRef': '用户本会话转述其回复Claude两种做法的原话与时间'},
    }
    result = gate.commit_trusted_recovery(
        'clock-close-day', hashlib.sha256(raw).hexdigest(), clock_observation={
            'observed_at_utc': end, 'observation_id': 'OBS:D1-HISTORICAL-CLOSE-20261116',
            'phase': 'work', 'close_evidence': evidence})
    after = result['runtime']
    sealed = after['occupiedClock']
    assert sealed['occupiedMinutes'] == clock['occupiedMinutes']
    assert sealed['observations'][:-1] == clock['observations']
    assert sealed['observations'][-1]['elapsedMinutes'] == 0
    assert sealed['pauseIntervals'] == clock['pauseIntervals']
    assert sealed['closeEvidence']['pendingWork'] == pending
    assert sealed['closedSHA256'] == gate.recovery.object_sha({k: v for k, v in sealed.items() if k != 'closedSHA256'})
    report = dict(passed=True, operation='clock-close-day', beforeSHA256=result['beforeSHA256'],
                  afterSHA256=result['afterSHA256'], actualEndAtUTC=end,
                  occupiedMinutes=sealed['occupiedMinutes'], addedMinutes=0, pendingCount=len(pending),
                  nextStart=evidence['nextStart'], originalObservationPrefixPreserved=True,
                  originalPausesPreserved=True, noNextDayStarted=after['day'] == 1)
    (HERE / '第1天真实封存回执.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
