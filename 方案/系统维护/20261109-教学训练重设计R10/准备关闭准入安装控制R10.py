"""仅供经独审安全增量安装后使用；保已知缺陷和关闭准入，不制造整轮批准。"""
from pathlib import Path
import copy,hashlib,json
U=Path(__file__).resolve().parent;B=U.parents[2];O=U/'候选执行树';P=U/'待发布控制';PREFIX=U.relative_to(B).as_posix()
GATE='方案/课堂执行/R5当前升级准入.json';STATE='系统状态.json'
read=lambda p:json.loads(p.read_text('utf-8-sig'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
enc=lambda v:(json.dumps(v,ensure_ascii=False,indent=2)+'\n').encode()
def require(ok,msg):
 if not ok:raise ValueError(msg)
def prepare():
 require(not (U/'R10安装状态发布实际读回.json').exists(),'已发布，不能覆盖')
 review=read(U/'AstraMax独立复查/R10最终候选非作者审查.json')
 require(review.get('passed') is True and review.get('installationApproved') is True and not review.get('errors'),'须本轮安全增量实物独审批准')
 require(review.get('overallPreparationApproved') is False and review.get('remainingKnownPreparationDefects'),'本模式只能保留未通过的整体准备边界')
 base=read(U/'R10当前源基线.json');installed=read(U/'R10安装实际读回.json');post=read(U/'R10装后实际路径复核.json')
 require(installed.get('allPassed') is True and post.get('passed') is True and not post.get('errors'),'尚未完成实际安装读回')
 for row in installed['files']:require(sha(B/row['file'])==row['sha256'],'安装后漂移：'+row['file'])
 for rel,h in base['protectedFacts'].items():require(sha(B/rel)==h,'真实事实变化：'+rel)
 old=read(B/GATE);state=read(B/STATE);reg=read(B/'方案/课堂执行/已审课堂活动登记R5.json')
 require(old.get('fullAdmission') is False and state.get('formalTeachingStarted') is False,'不能覆盖已正式运行状态')
 fixed=sum(a['minutes'] for a in reg['activities']);pool=sum(p['repairReserveMinutes'] for p in reg['occupiedDayPlans'])
 names={f for f in base['allSourceHashes'] if (B/f).is_file()}|{p.relative_to(O).as_posix() for p in O.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
 names|={PREFIX+'/'+f for f in ['R10精确安装.py','发布安装状态R10.py','R10当前源基线.json','准备关闭准入安装控制R10.py','主控核验当前实物R10.py','本轮交付与证据.md','真实余时与共因补救操作.md']}
 names-=set(base['protectedFacts'])|{GATE,STATE}
 hashes={f:sha(B/f) for f in sorted(names)};gate=copy.deepcopy(old)
 gate['historicalBeforeR10IncrementPublication']={k:copy.deepcopy(v) for k,v in old.items() if k!='approvedSourceHashes' and 'histor' not in k.lower()}
 defects=copy.deepcopy(review['remainingKnownPreparationDefects'])
 gate.update(executionVersion='831-R10-20261110',fullAdmission=False,overallUpgradeComplete=False,
  status='R10三条运行及教学增量按本轮独审已安装；按用户要求不恢复，整体容量/负荷仍未通过，课堂禁止释放',
  approvedSourceHashes=hashes,remainingKnownPreparationDefects=defects,
  formalStarted=False,formalStartDate=None,formalEndDate=None,currentFormalDay=None,classroomReleaseAllowed=False,
  admissionScope='只绑定已审安全增量实际安装字节；不是整轮准备批准',
  currentIncrementWork=PREFIX+'/本轮交付与证据.md',currentIncrementProgress=PREFIX+'/本轮实际进度.json',
  installationManifest=PREFIX+'/R10安装实际读回.json',currentFinalInstallation=PREFIX+'/R10安装实际读回.json',currentPartialInstallationManifest=PREFIX+'/R10安装实际读回.json',
  currentFinalActualCheck=PREFIX+'/R10装后实际路径复核.json',recoveryVerification=None,
  recoveryManifest=None,recoverySnapshot=None,
  plannedCurrentInstallationManifest=PREFIX+'/R10安装实际读回.json',plannedCurrentRecoveryVerification=None,
  currentEvidenceFiles=[PREFIX+'/'+f for f in ['AstraMax独立复查/R10最终候选非作者审查.json','AstraMax独立复查/R10安装状态独立复查.json','R10当前实物验证.json','R10安装实际读回.json','R10装后实际路径复核.json','R10安装状态发布实际读回.json']],
  currentIncrementProgressDetails=dict(candidateInstalled=True,fullAdmission=False,measuredSaving=None,known350Shortfall=350-pool),
  recoveryBoundary='用户明确本轮不恢复；未做新恢复包和演练，旧恢复仅历史，禁止套本轮通过',recoveryCancelledByUser=True)
 gate['rootAdoption']=dict(version='831-R10-20261110',review=PREFIX+'/AstraMax独立复查/R10最终候选非作者审查.json',installation=PREFIX+'/R10安装实际读回.json',publication=PREFIX+'/R10安装状态发布实际读回.json',recovery=None,status='仅已审安全增量安装，整体准入关闭；按用户不恢复')
 gate['publicationProtocol']='用户取消本轮恢复；当前安装与装后核验通过后，两控制经Astra Max精确字节独审，原样先STATE后GATE发布。始终fullAdmission=false，不授整体准备或开课。'
 gate['authority']='本文件是R10唯一当前状态与来源边界；安全增量已安装，整体准备仍未批准，正式执行另须升级后新明确开课及全部真实逐轮准入。'
 gate['currentIncrementProgress']={'id':'R10','candidateInstalled':True,'fullAdmission':False,'report':PREFIX+'/本轮交付与证据.md','designedDifferenceOnly':22,'measuredSaving':None,'remainingKnownPreparationDefects':defects}
 state.update(executionVersion='831-R10-20261110',status=gate['status'],ready=False,overallUpgradeComplete=False,optimizationInProgress=True,formalTeachingStarted=False,currentFormalDay=None,updatedDate='2026-11-10',currentIncrementWork=PREFIX+'/本轮交付与证据.md',currentPreparationDefects=defects)
 state['historicalBeforeR10InstallationStatus']=dict(staticPointScheduleEvidence=state['target'].get('staticPointScheduleEvidence'),scheduleFeasibilityMeaning=state['target'].get('scheduleFeasibilityMeaning'),readyMeaning=state['preCoursePreparation'].get('readyMeaning'))
 state['target'].update(startDate=None,endDate=None,staticPointScheduleEvidence=PREFIX+'/R10装后实际路径复核.json',
  scheduleFeasibilityMeaning='30日每天总占用300分钟的当前日表已装并核；整体容量和负荷仍有本轮独审未结缺陷。安装与装后核验取R10本轮证据；用户取消恢复，恢复不参与本轮完成判断，不以设计点估保证个人速度或任意失败可容纳。',
  currentBudgetStatus=f'固定{fixed:g}+开收63+短休450+池{pool:g}=9000；日总300；350有限压力仍差{350-pool:g}，整体未通过')
 state['pendingIncrement']=dict(id='R10',candidateInstalled=True,fullAdmission=False,report=PREFIX+'/本轮交付与证据.md',measuredSaving=None)
 state['planningAdmission']['currentPlan'].update(planId='831-30D-R10-INTEGRATED-RECOVERY',version='R10-30D',status='已审增量已装；整体准备仍未批准',configurationSha256=sha(B/'方案/30天任务配置.json'),planSha256=sha(B/'方案/30天带学规划.md'),installationEvidence=PREFIX+'/R10安装实际读回.json',evidence=PREFIX+'/本轮交付与证据.md',currentIncrementReport=PREFIX+'/本轮交付与证据.md')
 state['planningAdmission']['currentBudget'].update(configurationSHA256=sha(B/'方案/30天任务配置.json'),fixedMinutes=fixed,openingMinutes=63,necessaryRestMinutes=450,repairReserveMinutes=pool,totalMinutes=9000,days=30,dailyOccupiedLimit=300,individualTimingMeasured=False)
 prep=state['preCoursePreparation'];prep.update(ready=False,overallUpgradeComplete=False,status=gate['status'],currentIncrementAuditClosed=False,currentTask='继续解决本轮独审保留的容量和高密度负荷缺陷；不得开课',currentAuditReport=PREFIX+'/本轮交付与证据.md',
  readyMeaning='ready是当前整体准备结论，应与本轮独审、实际安装及装后核验相符。用户取消恢复，不制作新包、不做演练，不把恢复读回作为本轮完成条件。当前ready=false且保三项真实准备缺陷；不代表个人速度/掌握/保持/迁移或140成绩，正式课仍须用户新的明确口令。')
 prep['currentApprovedPlan']=copy.deepcopy(state['planningAdmission']['currentPlan'])
 state['currentRuntimeAuthority'].update(version='R10已安装安全增量；整体准备未批准',classroomReleaseAllowed=False)
 for k in ('readinessConclusion','currentOptimizationEvidence','currentMaintenanceEvidence','currentAuditReport'):state['files'][k]=PREFIX+'/本轮交付与证据.md'
 state['historicalBeforeR10RecoveryReferences']=copy.deepcopy(state['recoveryReferences'])
 state['recoveryReferences']=dict(currentAuthority=GATE,currentInstallationManifestAuthority=GATE+'#/installationManifest',currentRecoveryVerificationAuthority=GATE+'#/recoveryVerification',
  snapshot=None,manifest=None,verification=None,currentR5Snapshot=None,currentR5Manifest=None,currentR5Verification=None,
  boundary='用户取消本轮恢复，未构包未演练；旧包和旧成功仅在historicalBeforeR10RecoveryReferences追溯，不参与R10当前执行或验收',
  currentRecoveryBindingState='用户取消本轮恢复，未构包未演练；旧包不批准当前版本',cancelledByUser=True)
 controls={}
 for rel,doc in ((GATE,gate),(STATE,state)):
  p=P/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(enc(doc));controls[rel]=sha(p)
 leaves=[PREFIX+'/'+f for f in ['AstraMax独立复查/R10最终候选非作者审查.json','AstraMax独立复查/R10最终冻结非作者审查.json','R10当前实物验证.json','R10安装实际读回.json','R10装后实际路径复核.json','R10当前源基线.json','本轮交付与证据.md','本轮实际进度.json','真实余时与共因补救操作.md']]
 pending=dict(schema='R10-installed-state-v1',admissionMode='installed-increment-not-admitted',expectedGateReasons=['当前整轮未批准，禁止课堂释放','正式学习尚未开始；不自动建立日期和学习结果'],sourceHashes=hashes,protectedFacts=base['protectedFacts'],controls=controls,beforeControls={f:sha(B/f) for f in (GATE,STATE)},recoveryCancelledByUser=True,nonAuthorReview=dict(file=PREFIX+'/AstraMax独立复查/R10安装状态独立复查.json'))
 (U/'R10安装状态待独审.json').write_bytes(enc(pending))
 print(json.dumps(dict(controlsPrepared=True,fullAdmission=False,sources=len(hashes),knownDefects=defects),ensure_ascii=False))
if __name__=='__main__':prepare()
