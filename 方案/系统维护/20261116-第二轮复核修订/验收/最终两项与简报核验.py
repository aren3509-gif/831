"""第二轮两项装后只读验收，可在无凭据的新检出执行。"""
import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
BATCH = Path('方案/系统维护/20261116-第二轮复核修订')
RUN = Path('方案/课堂执行/正式课堂运行证据R5.json')


def inspect(root, out):
    root = root.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sha = lambda value: hashlib.sha256(value).hexdigest()
    raw_runtime = (root / RUN).read_bytes()
    state = json.loads(raw_runtime)
    protected = [RUN, Path('方案/30天任务配置.json'),
                 Path('方案/课堂执行/已审课堂活动登记R5.json'),
                 Path('方案/课堂执行/课堂准入核验R5.py'),
                 BATCH / 'A1历史逐输出核答证据附录.json']
    source_manifest = json.loads((root / '方案/系统维护/20261116-首周复核修订/历史补登清单.json').read_bytes())
    protected += [Path(name) for name in source_manifest['sources']]
    start_hashes = {str(path): sha(raw_runtime if path == RUN else (root / path).read_bytes()) for path in protected}
    original = json.loads((root / BATCH / '证据原件/A1补核答前正式运行账.json').read_bytes())
    spec = importlib.util.spec_from_file_location('round2_actual_gate', root / '方案/课堂执行/课堂准入核验R5.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    checks = {}
    checks['当前静态准入通过'] = gate.inspect_current().get('allowed') is True
    checks['唯一运行事实增量是A1历史核答绑定'] = (
        {k: v for k, v in state.items() if k != 'historicalFeedbackBindings'} == original
        and set(state.get('historicalFeedbackBindings', {})) == {'R5-FIRST:A1'})
    record = state.get('historicalFeedbackBindings', {}).get('R5-FIRST:A1', {})
    expected = json.loads((root / BATCH / 'A1历史逐输出核答证据附录.json').read_bytes())['expectedRecord']
    checks['A1精确采用已审原核答并保留错漏'] = record == expected
    clock = state['occupiedClock']
    checks['第1天仍封存且原时钟原样保留'] = (
        state['day'] == 1 and clock == original['occupiedClock'] and clock.get('closed') is True
        and not clock.get('continuationSession')
        and not gate.recovery.check_occupied_clock(state, allow_overrun=True))
    receipt = gate.read_r11_day_receipt()
    before = {p['id']: p for p in clock['closeEvidence']['pendingWork']}
    current = {p['id']: p for p in receipt['pendingCandidates']}
    checks['历史63项不改当前仅A1清欠为62项'] = (
        len(before) == 63 and len(current) == 62
        and set(before) - set(current) == {'ASSESSMENT:R5-FIRST:A1'}
        and not set(current) - set(before))
    # 上轮已审事件解析修复会更新五项理由；本轮除此以外只清A1。
    previous_fix = {'ASSESSMENT:R5-SAFE-MONEY-MIXED-RATIOS'} | {
        'ASSESSMENT:R5-FOUNDATION:A0-' + s for s in ('T1', 'GUIDE', 'PRICE', 'T4')}
    checks['其余原欠项未被删除或改写'] = all(
        current[key] == before[key] for key in current if key not in previous_fix)
    four = ('R5-TOOL:T08.base:powers', 'GUIDED:R5-FIRST:A2#ROUND',
            'GUIDED:R5-FIRST:A3#ROUND', 'GUIDED:R5-FIRST:B1#ROUND')
    checks['四稿补核留待下次真实课堂'] = all('ASSESSMENT:' + key in current for key in four) and not any(
        state.get(key) for key in ('supplementalFeedbackBindings', 'supplementalFeedbackTiming',
                                  'continuationOvertimeGrants', 'supplementalFeedbackActiveExecution'))
    history = json.loads((root / '方案/系统维护/20261116-首周复核修订/历史补登清单.json').read_bytes())
    checks['五原稿及课堂时序字节未变'] = all(sha((root / p).read_bytes()) == h for p, h in history['sources'].items())
    checks['30天配置字节未变'] = sha((root / '方案/30天任务配置.json').read_bytes()) == original['sourceConfigSHA256']
    brief = subprocess.check_output([sys.executable, '-B', '开课简报.py'], cwd=root)
    (out / '开课简报.txt').write_bytes(brief)
    text = brief.decode()
    first = text.split('## 二、', 1)[0]
    route = next((line for line in first.splitlines() if '下一起点：' in line), '')
    checks['简报第一节显示封存和四稿补核顺序'] = (
        '本日已正常封存' in first and all(s in route for s in ('第1天续：补核答', 'T08乘方', 'A2跟写', 'A3跟写', 'B1跟写'))
        and '→B2跟写→B3→原日表第4—11项' in route and 'A1（先核历史补登）' not in route)
    checks['简报30KB内'] = len(brief) <= 30000
    digest = text.split('## 三、', 1)[1].split('## 四、', 1)[0]
    checks['摘要连续1至23且20条含两次甲'] = (
        [int(x) for x in re.findall(r'(?m)^(\d+)\. ', digest)] == list(range(1, 24))
        and all(s in next(line for line in digest.splitlines() if line.startswith('20. '))
                for s in ('06:26', '08:38', '当次明确继续')))
    checks['约定规则保两次用户原话时间和现场继续边界'] = all(
        all(s in (root / path).read_text() for s in ('“甲”', '2026-11-16 06:26', '2026-11-16 08:38', '当次'))
        for path in ('手机课堂记录/系统改进约定.md', '方案/带学规则.md'))
    agreement = (root / '手机课堂记录/系统改进约定.md').read_text()
    checks['去掉续课硬上限特例并写入补核答'] = (
        '本次第1天续适用300分钟硬上限' not in agreement
        and '本次第1天续执行上方最新的300分钟硬上限' not in agreement
        and '不重讲、不重写' in agreement and '补核答' in agreement)
    checks['只读验收期间运行账及所核来源起止字节不变'] = all(
        sha((root / path).read_bytes()) == expected for path, expected in start_hashes.items())
    report = dict(passed=all(checks.values()), readOnly=True,
        executionCommit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
        runtimeSHA256=sha(raw_runtime), briefBytes=len(brief),
        historicalPendingCount=len(before), currentPendingCount=len(current), checks=checks,
        formalClassStartedByThisMaintenance=False, claudeReview='已可复核；待Claude复核，不代签通过')
    (out / '验收.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(inspect(args.root, args.out.resolve()))
