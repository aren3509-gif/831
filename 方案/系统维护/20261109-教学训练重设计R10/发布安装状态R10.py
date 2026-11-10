"""按用户取消恢复后的安装状态发布；不授整体准备，不启动课堂。"""
from pathlib import Path
import hashlib,importlib.util,json,os,sys
sys.dont_write_bytecode=True
U=Path(__file__).resolve().parent;B=U.parents[2];P=U/'待发布控制'
GATE='方案/课堂执行/R5当前升级准入.json';STATE='系统状态.json'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
read=lambda p:json.loads(p.read_text('utf-8-sig'))
enc=lambda v:(json.dumps(v,ensure_ascii=False,indent=2)+'\n').encode()
def require(ok,msg):
 if not ok:raise ValueError(msg)
def safe(root,rel):
 p=(root/rel).resolve();require(p.is_relative_to(root.resolve()) and not p.is_symlink(),'路径越界或为链接：'+rel);return p
def publish():
 resultfile=U/'R10安装状态发布实际读回.json'
 require(not resultfile.exists(),'已有安装状态发布结果，拒盲重跑')
 pendingfile=U/'R10安装状态待独审.json';pending=read(pendingfile)
 reviewfile=safe(B,pending['nonAuthorReview']['file']);review=read(reviewfile)
 require(review.get('passed') is True and not review.get('errors') and review.get('installationStateApproved') is True,'本轮实际安装状态未经独审批准')
 require(review.get('overallPreparationApproved') is False and review.get('remainingKnownPreparationDefects'),'不得借安全安装清空整体准备缺陷')
 require(review.get('pendingManifestSHA256')==sha(pendingfile) and review.get('publisherSHA256')==sha(Path(__file__)),'独审未绑当前状态清单与发布代码')
 require(review.get('sourceHashes')==pending['sourceHashes'] and review.get('controls')==pending['controls'],'独审源/两控制不是当前字节')
 require(pending.get('recoveryCancelledByUser') is True,'本路径只用于用户取消恢复后的状态')
 for f,h in pending['sourceHashes'].items():require(sha(safe(B,f))==h,'当前源漂移：'+f)
 for f,h in pending['protectedFacts'].items():require(sha(safe(B,f))==h,'真实事实变化：'+f)
 for f,h in pending['controls'].items():require(sha(safe(P,f))==h,'私有控制漂移：'+f)
 before={f:safe(B,f).read_bytes() for f in (STATE,GATE)}
 for f,h in pending['beforeControls'].items():require(sha(safe(B,f))==h,'当前控制发生未核变动：'+f)
 gate,state=read(P/GATE),read(P/STATE)
 require(gate.get('fullAdmission') is False and gate.get('overallUpgradeComplete') is False and gate.get('remainingKnownPreparationDefects'),'禁止发布无依据整体批准')
 require(gate.get('formalStarted') is False and gate.get('classroomReleaseAllowed') is False and all(gate.get(k) is None for k in ['formalStartDate','formalEndDate','currentFormalDay']),'禁止建立开课或日期')
 require(state.get('formalTeachingStarted') is False and state.get('currentFormalDay') is None and all(state.get('target',{}).get(k) is None for k in ['startDate','endDate']),'禁止覆盖真实课堂状态')
 runtime=read(B/'方案/课堂执行/正式课堂运行证据R5.json')
 require(runtime.get('formalStarted') is False,'课堂已启动，不能发布准备控制')
 written=[]
 try:
  for f in (STATE,GATE):
   require(safe(B,f).read_bytes()==before[f],'发布前CAS控制变动：'+f)
   temp=U/('安装状态-'+Path(f).name+'.tmp');require(not temp.exists(),'已有待核中间控制')
   temp.write_bytes((P/f).read_bytes());require(sha(temp)==pending['controls'][f],'暂存控制字节不符')
   os.replace(temp,B/f);written.append(f)
  spec=importlib.util.spec_from_file_location('r10_installed_gate',B/'方案/课堂执行/课堂准入核验R5.py');gatecode=importlib.util.module_from_spec(spec);spec.loader.exec_module(gatecode)
  status=gatecode.inspect_current()
  require(status.get('allowed') is False and status.get('readOnly') is True and status.get('reasons')==pending['expectedGateReasons'],'实际安装准入含额外缺陷或越权：'+json.dumps(status,ensure_ascii=False))
  require(all(callable(getattr(gatecode,k,None)) for k in ['commit_trusted_r10_group_review','commit_trusted_r10_actual_time_reclaim','commit_trusted_recovery']),'安装后的三个真实入口未挂载')
  for f,h in pending['protectedFacts'].items():require(sha(safe(B,f))==h,'发布中真实事实发生变化：'+f)
  for f,h in pending['controls'].items():require(sha(safe(B,f))==h,'发布控制字节不符：'+f)
 except BaseException:
  for f in reversed(written):
   require(sha(safe(B,f))==pending['controls'][f],'回滚前发现第三方控制变动：'+f)
   (B/f).write_bytes(before[f])
  raise
 report=dict(allPassed=True,executionVersion='831-R10-20261110',actualGate=status,sourceHashes=pending['sourceHashes'],controls=pending['controls'],protectedFacts=pending['protectedFacts'],
  fullAdmission=False,overallUpgradeComplete=False,formalStarted=False,studentFactsWritten=False,recoveryCancelledByUser=True,recoveryPerformed=False,
  remainingKnownPreparationDefects=review['remainingKnownPreparationDefects'],independentReviewSHA256=sha(reviewfile))
 resultfile.write_bytes(enc(report));print(json.dumps(dict(allPassed=True,installed=True,fullAdmission=False,recoveryPerformed=False,formalStarted=False),ensure_ascii=False))
if __name__=='__main__':publish()
