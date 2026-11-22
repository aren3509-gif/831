"""由原 R5 纯函数构建当前墙钟试具。只返回仓外合成状态，不开课或写账。"""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path

RECOVERY = Path('方案/课堂执行/补救槽运行R5.py')
REGISTRY = Path('方案/课堂执行/已审课堂活动登记R5.json')


def r5_recovery(candidate):
    spec = importlib.util.spec_from_file_location('fixture_r5_recovery', candidate / RECOVERY)
    recovery = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recovery)
    return recovery


def clock_runtime(recovery, registry, day, minutes, **initial):
    """保留夹具原有合成已用分钟，用 UTC 实录时间构造连续观察链。"""
    observed = datetime.now(timezone.utc)
    started = observed - timedelta(minutes=minutes)
    seed = dict(initial, day=day, formalStarted=True,
                authorization=dict(explicitFormalStart=True, sourceUserMessage='仓外测试：开始模拟课堂',
                                   grantedAfterUpgrade=True))
    runtime = recovery.start_occupied_day(registry, seed, started.isoformat(), '仓外测试开场时刻')
    runtime = recovery.observe_occupied_time(runtime, observed.isoformat(), f'仓外测试第{day}天观察',
                                             'work', '仓外测试已用分钟')
    assert not recovery.check_occupied_clock(runtime)
    assert 0 < recovery.occupied_remaining_now(runtime) <= 300 - minutes
    return runtime


def candidate_clock(candidate, day, minutes, **initial):
    registry = json.loads((candidate / REGISTRY).read_bytes())
    return clock_runtime(r5_recovery(candidate), registry, day, minutes, **initial)


def test_clock_receipt(payload, *, delivery=False):
    """仅独立仓外宿主夹具的接收回执。"""
    deadline = payload.get('teachingDeadlineUTC')
    if deadline is None:
        return {}
    result = dict(teachingDeadlineUTC=deadline)
    if delivery:
        accepted = datetime.now(timezone.utc)
        assert accepted < datetime.fromisoformat(deadline)
        result['acceptedAtUTC'] = accepted.isoformat()
    return result
