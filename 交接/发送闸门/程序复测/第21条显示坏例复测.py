#!/usr/bin/env python3
"""经常规正文程序检查实测显示坏例，候选课件和运行账只读。"""

import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def release_boundary(gate, before):
    """经实际释放函数验证新号边界，可信宿主只记录调用后立即退出。"""
    class ReservationReached(RuntimeError):
        pass

    result = {}
    calls = []
    day = gate.runtime()['day']

    def native(side, operation, request):
        calls.append((side, operation, request['wire']['text']))
        raise ReservationReached()

    with tempfile.TemporaryDirectory(prefix='article21-release-') as state, ExitStack() as stack:
        state = Path(state)
        stubs = dict(existing_delivery_receipts=[], verify_capability=None, hold_authority=None,
                     backtrace_problems=[],
                     independent_question_problems=[], receipt_now={}, head_rules_differ=False,
                     record_version='显示夹具', append_requirements=[], state_snapshot={})
        for name, value in stubs.items():
            stack.enter_context(patch.object(gate, name, return_value=value))
        remote = (SimpleNamespace(git_dir=state), None)
        stack.enter_context(patch.object(gate, 'remote_session',
                                          side_effect=lambda *args, include_events=False, **kwargs:
                                          remote + ([],) if include_events else remote))
        stack.enter_context(patch.object(gate, 'native_ok', side_effect=native))
        for name, body, wanted in [
            ('自动接手报告超宽', '$$\\text{' + 'M' * 100 + '}$$', 'F11'),
            ('自动接手报告代码', '停点。\n\n`代码显示`', 'F06'),
            ('合格接手报告', '今天从已经确认的停点继续。', None),
        ]:
            calls.clear()
            session = dict(side='GPT', day=day, releases=[])
            try:
                gate.do_release(session, '接手报告', '', body, '夹具.md', gate.sha_text(body),
                                '原简报', [], gate.rules(), {})
            except ReservationReached:
                assert (before or not wanted) and calls == [('GPT', 'reserve-release', gate.printable(body, day, 1))]
                result[name] = dict(calls=len(calls), code=None)
            except gate.GateError as error:
                assert not before and wanted and wanted + '：' in str(error) and not calls
                result[name] = dict(calls=0, code=wanted)
            else:
                raise AssertionError('测试释放未经过可信预约入口')
            assert not list(state.iterdir())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--before', action='store_true')
    parser.add_argument('--final-release', action='store_true')
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    if not candidate.is_relative_to(Path('/tmp')):
        parser.error('坏例只在仓外候选上执行')
    code = candidate / '发送闸门.py'
    spec = importlib.util.spec_from_file_location('article21_bad_cases_gate', code)
    gate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gate
    spec.loader.exec_module(gate)
    registry, rules = gate.registry(), gate.rules()
    runtime_path = candidate / gate.RUNTIME
    runtime_digest = sha(runtime_path)
    cases = [
        ('合格中文与定界公式', '先比较两项。令 $x=2$。', set()),
        ('普通中文数字区间', '请在5-8分钟内比较两项。', set()),
        ('英文', '下一段 includes ordinary English。', {'F09'}),
        ('反引号码', '下面使用 `两项相同。`。', {'F06'}),
        ('波浪号围栏', '下一项。\n\n~~~\n两项相同。\n~~~', {'F06'}),
        ('空格缩进代码', '下一项。\n\n    两项相同。', {'F06'}),
        ('未定界算式', '先计算 2+3=5。', {'F05'}),
        ('未定界白名单变量', '取 A=2 后继续。', {'F05'}),
        ('已经定界但解析错误', r'还需核 $\unknowncommand$。', {'F11'}),
        ('提示了图但缺图', '看图，再继续。', {'F12'}),
        ('附件缺失', '看图。\n\n![试验图](资料/第21条未登记的测试图.png)', {'F11', 'F12'}),
        ('仍拦超宽', '$$\\text{' + 'M' * 100 + '}$$', {'F11'}),
    ]
    before_missed = {'波浪号围栏', '空格缩进代码', '未定界算式', '未定界白名单变量'}
    gate.premeasure(body for name, body, required in cases)
    records = {}
    for name, body, required in cases:
        hits, _, widths = gate.body_checks(body, '答疑', 18, rules, registry)
        codes = {hit['code'] for hit in hits}
        if args.before and name in before_missed:
            assert not codes, (name, codes)
        else:
            assert required <= codes and (required or not codes), (name, codes)
        records[name] = dict(codes=sorted(codes), wholeBodyWidth=widths.get('整稿'))
    final_cases = release_boundary(gate, args.before) if args.final_release else None
    assert runtime_digest == sha(runtime_path)
    print(json.dumps(dict(before=args.before, candidateProgramSHA256=sha(code),
                          runtimeSHA256=runtime_digest, cases=records, finalRelease=final_cases),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
