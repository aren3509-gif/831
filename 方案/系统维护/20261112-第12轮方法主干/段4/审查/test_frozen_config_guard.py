"""Non-author integration checks in a separate temporary Git fixture only."""
import hashlib,importlib.util,json,os,subprocess,tempfile,contextlib,io
from pathlib import Path
REAL=Path('/workspace/831');TOOL=REAL/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py';OUT=Path('/workspace/scratch/r14/final_static_review')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
checks={};log=[]
with tempfile.TemporaryDirectory(prefix='831-config-guard-',dir=OUT) as td:
 root=Path(td);os.chdir(root)
 def put(rel,obj):
  p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');return p
 def snap():return {str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file() and '.git' not in p.relative_to(root).parts}
 subprocess.run(['git','init','-q'],check=True)
 CFG='方案/30天任务配置.json';REG='方案/课堂执行/已审课堂活动登记R5.json';COPY='资料/教学备课/R5完整复验/活动与子阶段登记.json';CAT='资料/教学备课/R11条件深化/十单元条件深化.json';RUN='方案/课堂执行/正式课堂运行证据R5.json';GATE='方案/课堂执行/R5当前升级准入.json';BASE='831-base-manifest.json';TEXT='资料/教学备课/测试当前教材.json';MIRROR='资料/教学备课/测试当前镜像.json'
 old='这是合法教学原文，用来检查完整同文副本的传播仍然执行。'*3;new='这是审过的新教学稿，用来检查普通教材更新仍会传播。'*3
 text=put(TEXT,{'teacherText':old});old_text_sha=sha(text)
 cfg=put(CFG,{'days':[],'constructionAnnotation':{'sourceRef':{'file':TEXT,'sha256':old_text_sha}},'teacherText':old});frozen=cfg.read_bytes();cfgsig=sha(cfg)
 unit_sig=hashlib.sha256(b'[]').hexdigest();reg={'R11ConditionalDepthUnits':[],'R11ConditionalDepthBinding':{'unitsSHA256':unit_sig},'sourceConfigSHA256':cfgsig}
 put(REG,reg);put(COPY,reg);put(CAT,{})
 put(RUN,{'sourceConfigSHA256':cfgsig,'actualDraft':'真实稿不可变'});run_before=(root/RUN).read_bytes()
 put(MIRROR,{'teacherText':old,'sourceRef':{'file':TEXT,'sha256':old_text_sha},'sourceConfigSHA256':cfgsig})
 names=[CFG,REG,COPY,CAT,RUN,TEXT,MIRROR]
 put(GATE,{'approvedSourceHashes':{f:sha(root/f) for f in names}});put(BASE,{'files':{f:{'sha256':sha(root/f)} for f in names}})
 subprocess.run(['git','add',*names,GATE,BASE],check=True)
 subprocess.run(['git','-c','user.name=831 guard fixture','-c','user.email=fixture@invalid','commit','-qm','frozen fixture'],check=True)
 s=importlib.util.spec_from_file_location('r14_guard_test',TOOL);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
 assert m.ROOT==root
 checks['CONFIG excluded from binding_set']=CFG not in m.binding_set()
 pairs=OUT/'guard-test-pairs.json';pairs.write_text(json.dumps([{'old':old,'new':new}],ensure_ascii=False))
 with contextlib.redirect_stdout(io.StringIO()) as cap:m.cmd_propagate(str(pairs))
 log.append(cap.getvalue())
 checks['valid non-config teacher copies propagated']=json.loads((root/TEXT).read_text())['teacherText']==new and json.loads((root/MIRROR).read_text())['teacherText']==new
 checks['propagate preserved frozen CONFIG bytes']=cfg.read_bytes()==frozen
 with contextlib.redirect_stdout(io.StringIO()) as cap:m.cmd_rebind()
 log.append(cap.getvalue())
 checks['rebind preserved CONFIG while current material ref updated']=cfg.read_bytes()==frozen and json.loads((root/MIRROR).read_text())['sourceRef']['sha256']==sha(root/TEXT)
 checks['runtime bytes unaffected by propagate/rebind']=(root/RUN).read_bytes()==run_before
 patch=OUT/'guard-test-config.patch.json';patch.write_text(json.dumps({'ops':[{'op':'write','file':CFG,'overwrite':True,'content':'should not write'}]}))
 before=snap()
 try:m.cmd_apply(str(patch));rejected=False
 except SystemExit as e:rejected='冻结课表' in str(e)
 checks['apply CONFIG rejects before write']=rejected and snap()==before
 # Dirtying fixture CONFIG models accidental modification; it must not be admitted.
 cfg.write_bytes(frozen+b'\n');before=snap()
 for label,fn in [('binding_set',m.binding_set),('rebind',m.cmd_rebind),('propagate',lambda:m.cmd_propagate(str(pairs))),('admit',lambda:m.cmd_admit(str(OUT/'deliberately-nonexistent-spec.json')))]:
  try:fn();rejected=False
  except SystemExit as e:rejected='冻结课表' in str(e)
  checks['dirty CONFIG '+label+' rejects before any source write']=rejected and snap()==before
 assert all(checks.values()),checks
report={'passed':all(checks.values()),'reviewer':'r14_static_review（非作者）','toolSHA256':sha(TOOL),'checks':checks,'fixtureOnly':True,'sourceRepositoryWritten':False,'fixtureOperations':'独立temp目录init/commit测试数据；无remote/GitHub写入，无授课权和真实运行调用。实际cmd_propagate、cmd_rebind、cmd_apply、binding_set、cmd_admit被调用，未替换被测函数。','logs':log}
(OUT/'config-guard-independent-test.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2))
