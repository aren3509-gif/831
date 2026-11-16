"""只生成本批保真校验用事实基线，不更改运行账，不创建恢复入口。
新ZIP仅含manifest，记录已经可信补登封存的真实账及原配置的期望SHA。
真实原账单列普通证据；不带旧候选、恢复代码或系统副本。原旧ZIP及旧验收器不改。
"""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BATCH = Path('方案/系统维护/20261116-日结事件兼容')
FIRST = Path('方案/系统维护/20261116-首周复核修订')
RUN = Path('方案/课堂执行/正式课堂运行证据R5.json')
CONFIG = Path('方案/30天任务配置.json')
OLD_ZIP = Path('方案/系统维护/20261113-首周复审暂停快照/未准入成果完整快照.zip')
EXPECTED_RUNTIME = '876d71e5072b60b4252147f12b6ba93e2c893987f482a934c3ef3d88c6855848'
NEW_ZIP = BATCH / '证据原件/本批真实事实基线.zip'

def sha(raw): return hashlib.sha256(raw).hexdigest()
def value_sha(value): return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())
def write(path, value):
    path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode())

raw = (ROOT / RUN).read_bytes()
assert sha(raw) == EXPECTED_RUNTIME
current = json.loads(raw)
old_raw = (ROOT / FIRST / '证据原件/补登前正式运行账.json').read_bytes()
old = json.loads(old_raw)
rec = json.loads((ROOT / FIRST / '五份原稿正式补登回执.json').read_bytes())
close = json.loads((ROOT / FIRST / '第1天真实封存回执.json').read_bytes())
assert rec['passed'] and close['passed'] and rec['beforeSHA256'] == sha(old_raw)
assert rec['afterSHA256'] == close['beforeSHA256'] and close['afterSHA256'] == EXPECTED_RUNTIME
assert rec['additionalMinutes'] == close['addedMinutes'] == 0
clock = current['occupiedClock']
assert clock['closed'] is True and len(clock['closeEvidence']['pendingWork']) == 63
assert value_sha({k:v for k,v in clock.items() if k!='closedSHA256'}) == clock['closedSHA256']
changed = sorted(k for k in set(old)|set(current) if old.get(k) != current.get(k))
assert changed == ['activeAttempts', 'completedStages', 'currentStageId', 'frozenDrafts', 'historicalSubmissionReconciliations', 'occupiedClock', 'recoveryRevision']
checks = {
 'allOtherTopLevelValuesUnchanged': all(old.get(k)==current.get(k) for k in set(old)|set(current) if k not in changed),
 'allOldCompletedStagesPreserved': all(current['completedStages'].get(k)==v for k,v in old['completedStages'].items()),
 'allOldAttemptsPreserved': all(current['activeAttempts'].get(k)==v for k,v in old['activeAttempts'].items()),
 'fiveFrozenDraftsAndFiveStageAdditions': len(current['frozenDrafts'])==5 and len(current['completedStages'])-len(old['completedStages'])==5,
 'oldClockObservationPrefixPreserved': clock['observations'][:-1] == old['occupiedClock']['observations'] and clock['observations'][-1]['elapsedMinutes']==0,
 'oldClockPausesAndOccupiedMinutesPreserved': clock['pauseIntervals']==old['occupiedClock']['pauseIntervals'] and clock['occupiedMinutes']==old['occupiedClock']['occupiedMinutes'],
 'formalDayAndCheckpointPreserved': current['day']==old['day']==1 and current['checkpoint']==old['checkpoint'],
 'receiptChainExact': rec['beforeSHA256']==sha(old_raw) and rec['afterSHA256']==close['beforeSHA256'] and close['afterSHA256']==sha(raw),
 'closedFingerprintAndPending63': clock['closedSHA256']==value_sha({k:v for k,v in clock.items() if k!='closedSHA256'}) and len(clock['closeEvidence']['pendingWork'])==63,
}
assert all(checks.values())
write(BATCH/'证据原件/本批原始封存运行账.json', raw)
for name in ('五份原稿正式补登回执.json', '第1天真实封存回执.json'):
    write(BATCH/'证据原件'/name, (ROOT/FIRST/name).read_bytes())
oldzipsha = sha((ROOT/OLD_ZIP).read_bytes())
target = ROOT/NEW_ZIP
assert not target.exists(), '新事实基线已存在，不能覆盖'
basis = []
for name in ('五份原稿正式补登回执.json', '第1天真实封存回执.json'):
    rel = BATCH/'证据原件'/name
    basis.append(dict(file=str(rel), sha256=sha((ROOT/rel).read_bytes())))
manifest = dict(format='831-static-maintenance-fact-baseline-v1',
    unchangedRuntimeSHA256=EXPECTED_RUNTIME,
    unchangedConfigSHA256=sha((ROOT/CONFIG).read_bytes()),
    runtimeEvidence=dict(file=str(BATCH/'证据原件/本批原始封存运行账.json'),sha256=EXPECTED_RUNTIME),
    trustedTransactionReceipts=basis,
    scope='仅供本次静态维护前后原11项保真校验的期望SHA凭据；无系统副本、恢复代码或恢复操作。')
with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as dst:
    dst.writestr('manifest.json', (json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode())
with zipfile.ZipFile(target) as dst:
    assert dst.namelist() == ['manifest.json']
proof = dict(mechanicalEvidenceOnly=True, nonAuthorApprovalIssued=False, checks=checks,
  sourceOldArchive=dict(file=str(OLD_ZIP),sha256=oldzipsha), newArchive=dict(file=str(NEW_ZIP),sha256=sha((ROOT/NEW_ZIP).read_bytes())),
  originalRuntimeSHA256=sha(old_raw), currentRuntimeSHA256=sha(raw), changedTopLevelKeys=changed,
  archiveMembers=['manifest.json'], noSystemOrRecoveryPayload=True, oldArchiveUnchanged=sha((ROOT/OLD_ZIP).read_bytes())==oldzipsha,
  scope='新ZIP仅是本批原11项保真函数的manifest期望SHA凭据；已可信补登封存的真实原账及两事务单列普通证据。原旧ZIP不改，未制作系统副本或恢复包。原11项判据不变。')
write(BATCH/'真实事实基线保真证明.json', proof)
print(json.dumps(dict(passed=True,newArchive=proof['newArchive'],runtimeSHA256=sha(raw),checks=checks),ensure_ascii=False))
