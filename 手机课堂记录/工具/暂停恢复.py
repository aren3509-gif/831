"""真实离开/返回的CLI草稿；默认只读验证，仅 --apply 才调用原可信事务。
用法：python3 -I -B 本文件 --root 仓库根 --request 证据.json [--apply]
证据规范与安全边界见 pause-interface.md。不会自动选择暂停时刻、用户原话或补写任何作答。
"""
import argparse
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


def demand(ok, message):
    if not ok:
        raise ValueError(message)


def module(root):
    spec = importlib.util.spec_from_file_location('pause_gate', root / '方案/课堂执行/课堂准入核验R5.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


def evidence_from_source(root, e):
    demand(isinstance(e, dict), '证据须为对象')
    rel = e.get('file', '')
    p = Path(rel)
    demand(not p.is_absolute() and '..' not in p.parts and rel, '证据须在仓库中用相对文件名定位')
    src = root / p
    demand(src.resolve().is_relative_to(root) and src.is_file() and not src.is_symlink(), '证据文件不可越界或为符号链接')
    raw = src.read_bytes()
    demand(hashlib.sha256(raw).hexdigest() == e.get('sha256'), '证据文件字节与所读版本不符')
    quote = e.get('quote')
    demand(isinstance(quote, str) and quote.strip() and quote in raw.decode('utf-8-sig'), '原话须逐字存在于所绑文本证据；截图须先保真转录并核对')
    demand(isinstance(e.get('messageId'), str) and e['messageId'].strip(), '须有可回查的真实用户消息出处')
    demand(e.get('actualSourceInspection') is True, '教师须实际核对来源，不能只靠摘要或自动转录')
    return quote


def prepare(root, request, gate):
    demand(isinstance(request, dict), '请求须为对象')
    op = request.get('operation')
    demand(op in ('pause', 'resume'), 'operation只能为pause或resume')
    stamp = request.get('observedAtUTC')
    at = gate.recovery._utc(stamp)
    demand(at <= datetime.now(timezone.utc), '不得登记未来观察时刻')
    quote = evidence_from_source(root, request.get('source'))
    source = request['source']
    expected = request.get('expectedRuntimeSHA256')
    demand(isinstance(expected, str) and len(expected) == 64 and all(x in '0123456789abcdef' for x in expected), '须给出刚实际读取的运行账SHA256')
    rtpath = root / '方案/课堂执行/正式课堂运行证据R5.json'
    raw = rtpath.read_bytes()
    demand(hashlib.sha256(raw).hexdigest() == expected, '运行账已经改变；重新读取并核对，不覆盖')
    rt = json.loads(raw.decode('utf-8-sig'))
    demand(rt.get('formalStarted') is True and rt.get('timeBasis') == 'occupied-wall-clock-v1', '正式时钟未建立，不得借暂停工具开课')
    demand(not rt.get('occupiedClock', {}).get('closed'), '已封日不得改写')
    if op == 'pause':
        message = {'messageId': source['messageId'], 'text': quote, 'sourceEvidence': source}
        review = request.get('review')
        demand(isinstance(review, dict) and review.get('pausePurpose') == 'user-left-class-for-unrelated-business', '须核实是真实离开课堂；必要短休和模型等待不能停计时')
        demand(review.get('actualSourceInspection') is True and review.get('sourceMessageId') == source['messageId'], '暂停核实与消息不匹配')
        demand(review.get('quotedEvidence') == quote, '暂停核实须绑定同一用户原话')
        oid = request.get('observationId')
        demand(isinstance(oid, str) and oid.strip(), '须给本次唯一观察ID')
        kwargs = dict(observed_at_utc=stamp, observation_id=oid, phase=request.get('phase', 'other'), user_message=message, review=review)
        new = gate.recovery.pause_occupied(rt, **kwargs)
    else:
        kwargs = dict(observed_at_utc=stamp, evidence={'sourceEvidence': source, 'sourceUserMessage': quote, 'actualSourceInspection': True})
        new = gate.recovery.resume_occupied(rt, **kwargs)
    # 允许保留原真实超时及暂停状态；不把它们误当本工具造成的坏账，也不放行新课。
    errs = gate.recovery.check_occupied_clock(new, allow_overrun=True)
    demand(not errs, '时钟链校验失败：' + '；'.join(errs))
    allowed = {'occupiedClock', 'daySpentOccupiedMinutes', 'remainingOccupiedMinutes', 'remainingNetMinutes', 'recoveryRevision'}
    changed = {k for k in rt.keys() | new.keys() if rt.get(k) != new.get(k)}
    demand(changed <= allowed, '暂停恢复涉及非时钟事实，停止')
    demand(rt.get('day') == new.get('day') and rt.get('activeAttempts') == new.get('activeAttempts') and rt.get('frozenDrafts') == new.get('frozenDrafts'), '不得修改日号、原稿或尝试')
    return rtpath, expected, 'clock-' + op, kwargs, new


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True)
    p.add_argument('--request', required=True)
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    root = Path(a.root).resolve()
    gate = module(root)
    req = json.loads(Path(a.request).read_text(encoding='utf-8'))
    _, expected, operation, kwargs, projected = prepare(root, req, gate)
    if a.apply:
        result = gate.commit_trusted_recovery(operation, expected_runtime_sha256=expected, clock_observation=kwargs)
        projected = result['runtime']
    print(json.dumps({'passed': True, 'dryRun': not a.apply, 'operation': operation, 'day': projected['day'],
                      'paused': projected['occupiedClock']['paused'], 'occupiedMinutes': projected['occupiedClock']['occupiedMinutes'],
                      'studentResultsWritten': False,
                      'note': '真实时钟事件；不是材料释放、阶段完成、作答、续时或换日授权'}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as e:
        raise SystemExit('停止：' + str(e))
