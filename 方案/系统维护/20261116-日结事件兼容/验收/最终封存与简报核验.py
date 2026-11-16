"""日结事件兼容安装后只读验收；保原封存快照并核当前事件解析，可在无凭据新检出运行。"""
import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
BATCH = Path('方案/系统维护/20261116-首周复核修订')
RUN = Path('方案/课堂执行/正式课堂运行证据R5.json')


def inspect(root, out):
    root = root.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sha = lambda b: hashlib.sha256(b).hexdigest()
    state = json.loads((root/RUN).read_bytes())
    original = json.loads((root/BATCH/'证据原件/补登前正式运行账.json').read_bytes())
    manifest = json.loads((root/BATCH/'历史补登清单.json').read_bytes())
    spec = importlib.util.spec_from_file_location('actual_closed_gate', root/'方案/课堂执行/课堂准入核验R5.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    clock = state['occupiedClock']
    checks = {}
    checks['第1天已封存且未开续课或第2天'] = state['day'] == 1 and clock.get('closed') is True and not clock.get('continuationSession')
    checks['原占用链与封存指纹一致'] = not gate.recovery.check_occupied_clock(state,allow_overrun=True) and clock['closedSHA256'] == gate.recovery.object_sha({k:v for k,v in clock.items() if k!='closedSHA256'})
    checks['旧观察暂停分钟完整保留且只增0分钟封存观察'] = (
        clock['observations'][:-1] == original['occupiedClock']['observations'] and
        clock['observations'][-1]['elapsedMinutes'] == 0 and
        clock['pauseIntervals'] == original['occupiedClock']['pauseIntervals'] and
        clock['occupiedMinutes'] == original['occupiedClock']['occupiedMinutes'] and
        clock['lastObservedAtUTC'] == original['occupiedClock']['lastObservedAtUTC'])
    checks['五原稿与课堂时序字节不变'] = all(sha((root/p).read_bytes())==h for p,h in manifest['sources'].items())
    checks['旧11阶段与原A1尝试不改签'] = all(state['completedStages'][k]==v for k,v in original['completedStages'].items()) and all(state['activeAttempts'][k]==v for k,v in original['activeAttempts'].items())
    checks['只新增五写阶段和五冻结稿'] = len(state['completedStages'])-len(original['completedStages']) == 5 and len(state['frozenDrafts']) == 5
    checks['历史净时核答结果与断点保留'] = all(state.get(k)==original.get(k) for k in ('stageSpentNetMinutes','daySpentNetMinutes','stageTimingEvidence','formalResults','checkpoint','authorization','formalStarted','formalStartDate','formalEndDate','ordinaryBudgetReviews'))
    receipt = gate.read_r11_day_receipt()
    sealed_pending = clock['closeEvidence']['pendingWork']
    original_receipt = json.loads((root/BATCH/'补登后日结回执原件.json').read_bytes())
    checks['完整63欠项及原封存快照保留'] = (len(receipt['pendingCandidates'])==63 and
        {p['id'] for p in receipt['pendingCandidates']}=={p['id'] for p in sealed_pending} and
        sealed_pending==original_receipt['pendingCandidates'])
    before_by_id = {p['id']:p for p in sealed_pending}
    changed = {p['id'] for p in receipt['pendingCandidates'] if p!=before_by_id[p['id']]}
    expected = {'ASSESSMENT:R5-SAFE-MONEY-MIXED-RATIOS'} | {
        'ASSESSMENT:R5-FOUNDATION:A0-'+s for s in ('T1','GUIDE','PRICE','T4')}
    checks['仅五项当前事件解析原因引用修复其余58项原样'] = changed==expected
    checks['五项不再报任务字段KeyError'] = all(
        'freezeMilestoneId' not in str(p['reason']) and 'checkStageId' not in str(p['reason'])
        for p in receipt['pendingCandidates'] if p['id'] in expected)
    checks['补丁未改可信已封存运行账任何字节'] = sha((root/RUN).read_bytes())==sha(
        (root/'方案/系统维护/20261116-日结事件兼容/证据原件/本批原始封存运行账.json').read_bytes())
    checks['下一起点第1天续B2跟写'] = clock['closeEvidence']['nextStart']['label']=='第1天续：B2跟写' and state['currentStageId']=='R5-FIRST:B2#ROUND#GUIDED-WRITE'
    checks['无未关闭的A1尝试'] = not any(not a.get('writeClosed') for a in state.get('activeAttempts',{}).values())
    brief = subprocess.check_output([sys.executable,'-B','开课简报.py'],cwd=root)
    (out/'开课简报.txt').write_bytes(brief)
    text = brief.decode()
    first = text.split('## 二、',1)[0]
    second = text.split('## 二、',1)[1].split('## 三、',1)[0]
    checks['相对入口简报不超30KB'] = len(brief)<=30000
    checks['第一节封存且指向续课无第2天起点'] = '本日已正常封存' in first and '第1天续：B2跟写' in first and '第2天计划恢复点' not in first
    attempt_line = next(line for line in first.splitlines() if '进行中的尝试' in line)
    checks['简报活跃尝试不含A1'] = 'A1' not in attempt_line
    checks['新会话全系统读取提示可见'] = '全新会话' in second and '不享受免读' in second
    digest = text.split('## 三、',1)[1].split('## 四、',1)[0]
    nums = [int(n) for n in re.findall(r'(?m)^(\d+)\. ',digest)]
    checks['摘要连续且第20条课程日'] = nums==list(range(1,len(nums)+1)) and bool(re.search(r'(?m)^20\. 课程日',digest))
    checks['约定和规则有甲原话及时间'] = all('“甲”' in (root/p).read_text() and '2026-11-16 06:26' in (root/p).read_text() for p in ('手机课堂记录/系统改进约定.md','方案/带学规则.md'))
    checks['分工无旧Claude小改直接执行说法'] = not any(re.search('Claude直接改|小修改由Claude',(root/p).read_text()) for p in ('手机课堂记录/系统改进约定.md','方案/带学规则.md','协作入口.md','开课简报.py'))
    checks['冻结30天配置原字节保留'] = sha((root/'方案/30天任务配置.json').read_bytes())==original['sourceConfigSHA256']
    history_proof = json.loads((root/BATCH/'历史迁移核验.json').read_bytes())
    history = (root/'手机课堂记录/交接历史.md').read_bytes()
    checks['历史各原文段逐字保全'] = sha(history)==history_proof['destinationSHA256'] and all(sha(history[s['destinationOffsetBytes']:s['destinationOffsetBytes']+s['lengthBytes']])==s['sha256'] for s in history_proof['segments'])
    report = dict(passed=all(checks.values()),readOnly=True,executionCommit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),runtimeSHA256=sha((root/RUN).read_bytes()),briefBytes=len(brief),pendingCount=63,checks=checks,formalFactsWritten=False,claudeReview='待Claude复核，不代签通过')
    (out/'验收.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path.cwd())
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    raise SystemExit(inspect(a.root,a.out.resolve()))
