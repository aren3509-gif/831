"""只读验证实际简报及单字段错例。用法：python3 -B 简报交叉核验.py 隔离候选路径"""
from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


def main(root):
    spec = importlib.util.spec_from_file_location('gate831', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    before = gate.sha_file(root / gate.RUNTIME)
    runtime = gate.runtime()
    receipt = gate.receipt_now()
    day, _ = gate.expected_day(runtime)
    brief = subprocess.check_output([sys.executable, '-B', '开课简报.py'], cwd=root).decode()
    marker = '\n## 八、接手报告（必须照做）\n'
    content, report = brief.split(marker, 1)
    code = gate.checked_brief_code(brief, runtime, receipt, day)

    def changed(pattern, replacement):
        new_content, count = re.subn(pattern, replacement, content, count=1, flags=re.M)
        assert count and new_content != content, pattern
        return new_content + marker + report.replace(code, gate.sha_text(new_content)[:8], 1)

    cases = (
        ('日号', changed(r'^## 五、第\d+天', f'## 五、第{day + 1}天'), '简报日表'),
        ('开始日期', changed(r'^(- 正式课：已开始，开始日 )[^，]+', r'\g<1>2000-01-01'), '开始日期'),
        ('封存状态', changed(r'（本日已封存）', ''), '封存状态'),
        ('停点', changed(r'^(?=- 当前只读回执：)(.*｜当前阶段 ).+$', r'\g<1>错阶段'), '简报停点'),
        ('重启起点', changed(r'^- 下一起点：[^\n]+', '- 下一起点：从第7天讲解开始。'), '简报重启起点'),
        ('深化停点', changed(r'^- 条件深化待完成（回执）：[^\n]+', '- 条件深化待完成（回执）：错条目'), '简报深化停点'),
        ('未完', changed(r'^- 当前回执未完清单 \d+ 项', '- 当前回执未完清单 99999 项'), '未完清单'),
        ('多报未完', changed(r'^(- 条件深化待完成（回执）：)', r'  · 错误额外未完\n\g<1>'), '未完清单'),
        ('规则', changed(r'^已复核基准：[^\n]+', '已复核基准：错版本'), '规则变化'),
        ('漏报必读', changed(r'以下规则文件\*\*开讲前必须读\*\*', '规则不用读'), '规则变化'),
        ('漏报闸门用法', changed(r'发送闸门（当前执行，优先于旧的发送做法）', '旧发送做法'), '闸门用法'),
        ('漏报交接', changed(r'^- 尚无闸门日报[^\n]*', '- 交接信息被替换'), '日报交接'),
        ('交接指示', content + marker + report.replace('向用户报告：', '向用户报告：从第7天开始。', 1), '接手报告说明'),
        ('标识', content + marker + report.replace(code, '00000000' if code != '00000000' else '11111111', 1), '简报确认码'),
    )
    rows = [{'用例': '当前真实简报', '符合': True}]
    for name, altered, reason in cases:
        try:
            gate.checked_brief_code(altered, runtime, receipt, day)
        except gate.GateError as error:
            rows.append({'用例': name, '符合': reason in str(error), '拒因': str(error)})
        else:
            rows.append({'用例': name, '符合': False})
    brief_program = gate.load_module('开课简报.py', 'brief831_fixture')
    with tempfile.TemporaryDirectory(prefix='831-brief-report-') as folder:
        isolated = Path(folder)
        reports = isolated / '发送闸门/日报'
        reports.mkdir(parents=True)
        (reports / '第07天.md').write_text('## 交接\n较早交接\n', encoding='utf-8')
        (reports / '第12天.md').write_text(
            '## 交接（事实部分由闸门生成）\n最新事实\n\n'
            '## 交接（教师分析与七项指令）\n最新分析\n\n'
            '## 一、学生\n学生观察\n\n## 二、讲课\n讲课观察\n', encoding='utf-8')
        (isolated / '发送闸门/追加').mkdir()
        def git(*args):
            subprocess.run(['git', '-c', 'user.name=仓外简报复验', '-c', 'user.email=test@example.invalid',
                            *args], cwd=isolated, capture_output=True, check=True)

        git('init', '-q')
        git('add', '--', '发送闸门/日报')
        git('commit', '-qm', '首次日报')
        first = '\n'.join(brief_program.gate_handover(isolated))
        rows.append({'用例': '首次日报没有新增做法时仍交接', '符合': '闸门追加有效做法：0项' in first and '最新分析' in first})
        practice_path = isolated / '发送闸门/追加/已验证有效做法.json'
        practice_path.write_text(
            '{"items":[{"做法":"复验占位做法","证据":"夹具"}]}', encoding='utf-8')
        handoff = '\n'.join(brief_program.gate_handover(isolated))
        rows.append({'用例': '最新日报的完整教师分析',
                     '符合': all(term in handoff for term in ('最新事实', '学生观察', '讲课观察', '复验占位做法'))
                     and '较早交接' not in handoff})
        git('add', '--', '发送闸门/追加')
        git('commit', '-qm', '已登记做法')
        practice_path.unlink()
        for stage in ('工作区删除', '删除后提交'):
            if stage == '删除后提交':
                git('commit', '-qam', '隔离反例删除历史做法')
            try:
                brief_program.gate_handover(isolated)
            except ValueError as exc:
                rejected = '缺少已登记的有效做法' in str(exc)
            else:
                rejected = False
            rows.append({'用例': stage + '的历史做法不得计为零项', '符合': rejected})
    recovery = gate.class_gate().recovery
    for current_day, historical, expected in ((1, ['旧待办'], (1, False)), (2, ['旧待办'], (3, True)),
                                               (30, [], (30, False))):
        clock = {'closed': True, 'closeEvidence': {'pendingWork': historical}}
        clock['closedSHA256'] = recovery.object_sha(clock)
        with patch.object(gate, 'receipt_now', return_value={'pendingCandidates': []}):
            actual = gate.expected_day({'day': current_day, 'occupiedClock': clock})
        rows.append({'用例': f'课程日{current_day}换日条件', '符合': actual == expected})
    with tempfile.TemporaryDirectory(prefix='831-brief-preflight-') as folder, ExitStack() as stack:
        prepared = Path(folder)
        seal = prepared / f'第{day:02d}天' / '封存清单.json'
        seal.parent.mkdir()
        seal.write_text('{}', encoding='utf-8')
        stack.enter_context(patch.object(gate, 'PREP', prepared))
        for name, value in (('verify_capability', None), ('hold_authority', None),
                            ('remote_session', None), ('self_test', []), ('backtrace_problems', []),
                            ('token', '只供测试，未签发任何授权'), ('git_dir', prepared)):
            stack.enter_context(patch.object(gate, name, return_value=value))
        native = stack.enter_context(patch.object(gate, 'native_ok', return_value={}))
        real_run = gate.subprocess.run
        commands = [sys.executable, '-B', str(root / '开课简报.py')]
        def run_for_brief(argv, **kwargs):
            if argv == commands:
                return SimpleNamespace(stdout=output.encode())
            return real_run(argv, **kwargs)

        stack.enter_context(patch.object(gate.subprocess, 'run', side_effect=run_for_brief))
        for name, output, reason in (*cases, ('当前真实简报', brief, '宿主消息号')):
            native.reset_mock()
            try:
                gate.cmd_open(SimpleNamespace(side='GPT', confirm=False, words=f'开始第{day}天'))
            except gate.GateError as error:
                correct_boundary = native.call_count == int(output == brief)
                rows.append({'用例': f'开课入口·{name}', '符合': reason in str(error) and correct_boundary, '拒因': str(error)})
            else:
                rows.append({'用例': f'开课入口·{name}', '符合': False})
        rows.append({'用例': '夹具未生成开课授权', '符合': not (prepared / '831-gate-open.json').exists()})
        words = f'开始第{day}天'
        post_runtime = dict(runtime, occupiedClock=dict(runtime['occupiedClock'], closed=False))
        post_content = content.replace('（本日已封存）', '', 1)
        post_receipt = dict(receipt, status='隔离后检状态')
        post_content = post_content.replace(f"状态 {receipt['status']}｜", '状态 隔离后检状态｜', 1)
        post_brief = post_content + marker + report.replace(code, gate.sha_text(post_content)[:8], 1)
        wrong_post = post_content.replace(f"｜当前阶段 {receipt['currentStageId']}", '｜当前阶段 错误停点', 1)
        wrong_post_brief = wrong_post + marker + report.replace(code, gate.sha_text(wrong_post)[:8], 1)
        gate_file = prepared / '831-gate-open.json'
        gate_file.write_text(json.dumps({'original': '仅供隔离后检的原话标识', 'request': {
            'day': day, 'side': 'GPT', 'words': words, 'rulesVersion': gate.rules_version()}}), encoding='utf-8')
        with patch.object(gate, 'runtime', return_value=post_runtime), patch.object(gate, 'receipt_now', return_value=post_receipt):
            for name, output, reason, native_calls in (
                ('前后已记录事实相符', post_brief, '开课事务、简报或学生口令未绑定', 1),
                ('停点与后像不符', wrong_post_brief, '简报停点', 0),
            ):
                native.reset_mock()
                try:
                    gate.cmd_open(SimpleNamespace(side='GPT', confirm=True, words=words))
                except gate.GateError as error:
                    rows.append({'用例': '开课后检·' + name, '符合': reason in str(error) and native.call_count == native_calls,
                                 '拒因': str(error)})
                else:
                    rows.append({'用例': '开课后检·' + name, '符合': False})
    same = before == gate.sha_file(root / gate.RUNTIME)
    print(json.dumps({'程序SHA256': gate.sha_file(root / '发送闸门.py'),
                      '运行账未改': same, '用例': rows}, ensure_ascii=False, indent=2))
    return 0 if same and all(row['符合'] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main(Path(sys.argv[1]).resolve()))
