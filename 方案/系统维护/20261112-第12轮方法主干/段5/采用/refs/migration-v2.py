"""Fork the three R12 common-unit bodies and restore exact frozen construction sources.

Default is a scratch-only plan. Root must install the separately reviewed R12 tool
and pass --apply to write the reviewed metadata migration. No Git mutation, lock
ownership, learner record or runtime operation is performed here.
"""
import argparse
import hashlib
import json
import os
import subprocess
import types
from pathlib import Path

TOOL='方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
CFG='方案/30天任务配置.json'
RUNTIME='方案/课堂执行/正式课堂运行证据R5.json'
BASE='831-base-manifest.json'
GATE='方案/课堂执行/R5当前升级准入.json'
REG='方案/课堂执行/已审课堂活动登记R5.json'
MIRROR='资料/教学备课/R5完整复验/活动与子阶段登记.json'
SNAPSHOT_COMMIT='ad906857bbabdd1d1e6a580eb0851d42f79e10e8'
APPROVED_TOOL_SHA256='f27f8502ec19fe759cf3f9ef1064e9b52d22536727698586e4be45ae9496311a'
MAP={
 '资料/教学备课/R5必要共同课/微观必要二十二单元.json':'资料/教学备课/R12现行共同课/微观必要二十二单元.json',
 '资料/教学备课/R5必要共同课/宏观后续十一单元.json':'资料/教学备课/R12现行共同课/宏观后续十一单元.json',
 '资料/教学备课/R5必要共同课/宏观基础十单元.json':'资料/教学备课/R12现行共同课/宏观基础十单元.json',
}
HISTORY_PREFIXES=('方案/系统维护/','方案/会话交接/','学习记录/','手机课堂记录/')
SIGNED_FIELDS={'authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs'}
QUESTION_FIELDS={'studentPrompt','completeTask','givenConditions','scopeConditions','teacherAdoptedConditions','guidedPrompt'}

def need(ok,message):
 if not ok:raise SystemExit('停止：'+message)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def value_sha(value):return sha((value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))).encode())
def pointer(value,path):
 for k in path.split('/')[1:] if path else []:
  k=k.replace('~1','/').replace('~0','~');value=value[int(k)] if isinstance(value,list) else value[k]
 return value
def esc(s):return str(s).replace('~','~0').replace('/','~1')
def protected(k):return 'histor' in str(k).lower() or k in SIGNED_FIELDS

def preserved(o,path='',old=None):
 if old is None:old={}
 if isinstance(o,dict):
  for k,v in o.items():
   p=path+'/'+esc(k)
   if protected(k) or k in QUESTION_FIELDS:old[p]=v
   else:preserved(v,p,old)
 elif isinstance(o,list):
  for i,v in enumerate(o):preserved(v,path+'/'+str(i),old)
 return old

def transform(o,path='',changes=None):
 if changes is None:changes=[]
 if isinstance(o,dict):
  out={}
  for k,v in o.items():
   if protected(k):out[k]=v;continue
   nk=MAP.get(k,k)
   need(nk not in out,'路径键迁移冲突：'+path+'/'+esc(nk))
   if nk!=k:changes.append({'pointer':path+'/'+esc(k),'kind':'key','old':k,'new':nk})
   out[nk]=transform(v,path+'/'+esc(nk),changes)
  return out
 if isinstance(o,list):return [transform(v,path+'/'+str(i),changes) for i,v in enumerate(o)]
 if isinstance(o,str) and o in MAP:
  changes.append({'pointer':path,'kind':'value','old':o,'new':MAP[o]});return MAP[o]
 return o

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('/workspace/831'));p.add_argument('--out-dir',type=Path,default=Path('/workspace/scratch/r15/refs'));p.add_argument('--tool',type=Path);p.add_argument('--apply',action='store_true');args=p.parse_args()
 R=args.root.resolve();D=args.out_dir.resolve();need(not D.is_relative_to(R),'报告必须位于仓库之外');D.mkdir(parents=True,exist_ok=True)
 tool=(args.tool or R/TOOL).resolve()
 tool_raw=tool.read_bytes();tool_sha=sha(tool_raw)
 if args.apply:
  need(tool==(R/TOOL).resolve(),'实际执行必须使用已安装的受审工具，不能借scratch候选代替安装')
  need(tool_sha==APPROVED_TOOL_SHA256,'已安装工具不是本次精确审定的v4字节')
 m=types.ModuleType('r15_migration_format');m.__dict__['__name__']='r15_migration_format';exec(compile(tool_raw.decode('utf-8-sig'),str(tool),'exec'),m.__dict__);m.ROOT=R
 if args.apply:need(hasattr(m,'frozen_source_refs'),'须先安装受审的完整冻结源保护工具')
 git=lambda *a:subprocess.check_output(['git',*a],cwd=R)
 base=git('rev-parse','HEAD').decode().strip();cfgraw=(R/CFG).read_bytes();runtime=(R/RUNTIME).read_bytes()
 need(cfgraw==git('show','HEAD:'+CFG),'课表不是本HEAD原字节')
 need(sha(cfgraw)=='13c2ce2a52afc315893e34da7d412b444dd8eaaccaf3de54ec18e9c71fc587e2','非本次授权冻结课表')
 need(sha(runtime)=='dbc7e83226e618d2700768ef13d10dec93d214a7d07fe4cf4796f69747b28e81','真实运行账已变，停止并保留新事实')
 cfg=json.loads(cfgraw.decode('utf-8-sig'));units=cfg['R5NecessaryUnits'];need(len(units)==53,'冻结构造单元不是53')
 refs=[u['sourceRef'] for u in units];frozen={r['file'] for r in refs};need(set(MAP).issubset(frozen),'迁移对象不属于冻结来源')
 current={f:(R/f).read_bytes() for f in MAP};snapshots={f:git('show',SNAPSHOT_COMMIT+':'+f) for f in MAP}
 # The frozen files are found by exact SHA, not by trusting a Git date or label.
 for f in MAP:
  need(len({r['sha256'] for r in refs if r['file']==f})==1,'同一冻结文件有矛盾指纹：'+f)
  need(all(sha(snapshots[f])==r['sha256'] for r in refs if r['file']==f),'所找快照字节不符：'+f)
  need(current[f]!=snapshots[f],'该源已经恢复/迁移，禁止重复运行：'+f)
  need(not (R/MAP[f]).exists(),'新源已存在，禁止覆盖：'+MAP[f])
  # A fork is a full-byte copy, retaining all R12 history and reviewed material.
  need(not any(old.encode() in current[f] for old in MAP),'新源内部有自引用旧路径，须另审：'+f)
 future={f:(snapshots[f] if f in MAP else (R/f).read_bytes()) for f in frozen};source_rows=[]
 for u in units:
  r=u['sourceRef'];raw=future[r['file']];value=pointer(json.loads(raw.decode('utf-8-sig')),r['jsonPointer']);need(sha(raw)==r['sha256'] and value_sha(value)==r['valueSHA256'],'原构造源不能同时匹配文件/值：'+u['unitId']);source_rows.append({'unitId':u['unitId'],'file':r['file'],'jsonPointer':r['jsonPointer'],'fileSHA256':sha(raw),'valueSHA256':value_sha(value)})

 writes={};before={};changes={};code_mentions=[];docs=[]
 for f in git('ls-files','-z').decode().split('\0'):
  if not f or f.startswith(HISTORY_PREFIXES) or f in {CFG,RUNTIME,BASE,GATE} or f in frozen:continue
  physical=(R/f).resolve();need(physical.is_relative_to(R),'当前文件越界：'+f)
  raw=(R/f).read_bytes()
  if not any(old.encode() in raw for old in MAP):continue
  if f.endswith('.py'):
   code_mentions.append(f);continue
  if f.endswith('.json'):
   obj,fmt=m.fmt_of(raw);item=[];new=transform(obj,changes=item)
   if not item:continue
   need(preserved(obj)==preserved(new),'历史/旧签字/净题字段被迁移：'+f)
   # The only semantic operation is exact path identity remapping, no prose or math rewrite.
   out=m.dump(new,fmt);need(json.loads(out.decode('utf-8-sig'))==new,'新JSON序列化不等：'+f);writes[f]=out;before[f]=raw;changes[f]=item;docs.append((f,new))
  elif f.endswith('.md'):
   text=raw.decode('utf-8-sig');new=text
   for old,target in MAP.items():new=new.replace(old,target)
   if new!=text:
    out=new.encode('utf-8');out=(b'\xef\xbb\xbf'+out) if raw.startswith(b'\xef\xbb\xbf') else out
    # read_bytes/decode preserve CRLF here; this is an exact path replacement only.
    writes[f]=out;before[f]=raw;changes[f]=[{'old':old,'new':target,'occurrences':text.count(old)} for old,target in MAP.items() if old in text]
 need(not code_mentions,'现行代码硬编码旧源，须另审：'+','.join(code_mentions))
 need(REG in writes and MIRROR in writes and writes[REG]==writes[MIRROR],'登记与镜像未相同迁移')
 # Validate all directly relocated file/pointer/value bindings against the exact fork bytes.
 active_bytes={new:current[old] for old,new in MAP.items()};direct=[];baseline_stale=[]
 def validate_direct(o,f,path=''):
  if isinstance(o,dict):
   target=o.get('file') or o.get('path')
   if isinstance(target,str) and target in active_bytes and isinstance(o.get('jsonPointer'),str):
    raw=active_bytes[target];value=pointer(json.loads(raw.decode('utf-8-sig')),o['jsonPointer'])
    for field,actual in [('sha256',sha(raw)),('valueSHA256',value_sha(value))]:
     if field in o:
      need(isinstance(o[field],str) and len(o[field])==64,'原现用封签结构异常，不能当普通过期修复：'+f+path+'/'+field)
      if o[field]!=actual:
       repair={'owner':f,'pointer':path+'/'+field,'old':o[field],'new':actual,'reason':'existing current index fingerprint was stale before path-only migration; same reviewed body forked byte-for-byte'}
       baseline_stale.append(repair);changes[f].append({'kind':'existing-fingerprint-repair',**repair});o[field]=actual
    direct.append({'owner':f,'pointer':path,'targetFile':target,'targetPointer':o['jsonPointer'],'fileSHA256':sha(raw),'valueSHA256':value_sha(value)})
   for k,v in o.items():
    if not protected(k) and k not in QUESTION_FIELDS:validate_direct(v,f,path+'/'+esc(k))
  elif isinstance(o,list):
   for i,v in enumerate(o):validate_direct(v,f,path+'/'+str(i))
 for f,obj in docs:
  validate_direct(obj,f)
  original_obj,fmt=m.fmt_of(before[f]);need(preserved(original_obj)==preserved(obj),'指纹修复改到历史/旧签字/净题：'+f);writes[f]=m.dump(obj,fmt)
 for old,new in MAP.items():writes[new]=current[old];before[new]=None;writes[old]=snapshots[old];before[old]=current[old]
 need(CFG not in writes and RUNTIME not in writes,'迁移触及课表/运行账')
 for f,raw in writes.items():
  need(f.startswith(('方案/课堂执行/','资料/教学备课/')) or f=='逐日正文精确来源与段落映射.json','意外迁移范围：'+f)
  copy=D/'planned-after'/f;copy.parent.mkdir(parents=True,exist_ok=True);copy.write_bytes(raw)
 manifest={'mode':'apply' if args.apply else 'plan','baseCommit':base,'toolSHA256':tool_sha,'scope':'3 current common-unit sources forked byte-for-byte; 7 old locations become immutable construction snapshots; no learner changes','pathMap':MAP,'configurationSHA256':sha(cfgraw),'runtimeSHA256':sha(runtime),'snapshotCommitLocatedByExactSHA':SNAPSHOT_COMMIT,'frozenSourceChecks':source_rows,'changedFiles':{f:{'beforeSHA256':sha(before[f]) if before[f] is not None else None,'afterSHA256':sha(raw),'bytes':len(raw)} for f,raw in writes.items()},'referencePathChanges':changes,'directNewSourceBindings':direct,'baselineStaleCurrentIndexFingerprints':baseline_stale,'limits':['BASE/GATE are deliberately untouched; root must admit new sources and update exact source hashes after real content review.','Outer pointer/hash references and R11 derived contracts require normal rebind with the new tool, then final admission/replay.','All old history/signature values stay unchanged; migrated source history is checked at its new identity path.','Raw Markdown changes are exact source-path replacements in current issue-table mirrors, not archived reports.']}
 (D/'migration-plan.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
 if args.apply:
  # Complete write-boundary validation happens before any repository mutation.
  # Resolve parents too: a pre-existing escaping/dangling R12 symlink is not an output directory.
  physical_targets={};existing_inodes={};temp_paths={}
  for f in writes:
   target=R/f;physical=target.resolve()
   need(physical.is_relative_to(R),'迁移目标解析后越界：'+f)
   need(physical==target,'迁移路径含符号链接别名，须先人工核实：'+f)
   need(not target.is_symlink(),'迁移目标本身是符号链接，须先人工核实：'+f)
   need(physical not in physical_targets,'迁移目标物理路径互相别名：'+f+' / '+physical_targets.get(physical,''))
   physical_targets[physical]=f
   if target.exists():
    need(target.is_file(),'迁移目标不是普通文件：'+f)
    st=target.stat();identity=(st.st_dev,st.st_ino)
    need(identity not in existing_inodes,'迁移目标存在硬链接别名：'+f+' / '+existing_inodes.get(identity,''))
    existing_inodes[identity]=f
   ancestor=target.parent
   while not ancestor.exists():
    need(not ancestor.is_symlink(),'迁移父目录有悬空符号链接：'+f)
    ancestor=ancestor.parent
   need(ancestor.is_dir(),'迁移父路径不是目录：'+f)
   temp=target.with_name(target.name+'.r15-migrate-tmp')
   need(not temp.exists() and not temp.is_symlink(),'迁移临时文件已存在：'+str(temp))
   temp_paths[f]=temp
  # Single-writer ownership is held by root; these CAS checks also reject a changed checkout/fact snapshot.
  need(git('rev-parse','HEAD').decode().strip()==base,'生成计划后HEAD已变')
  need((R/CFG).read_bytes()==cfgraw and (R/RUNTIME).read_bytes()==runtime,'生成计划后冻结配置或真实运行账已变')
  need(sha(tool.read_bytes())==APPROVED_TOOL_SHA256,'生成计划后受审工具已变')
  for f,old in before.items():need((R/f).read_bytes()==old if old is not None else not (R/f).exists(),'计划后文件被另一作者修改：'+f)
  backups=D/'applied-before';backups.mkdir(exist_ok=True)
  for f,old in before.items():
   if old is not None:copy=backups/f;copy.parent.mkdir(parents=True,exist_ok=True);copy.write_bytes(old)
  for f,raw in writes.items():
   target=R/f;target.parent.mkdir(parents=True,exist_ok=True);temp=temp_paths[f];temp.write_bytes(raw);os.replace(temp,target)
  need((R/CFG).read_bytes()==cfgraw and (R/RUNTIME).read_bytes()==runtime,'配置或真实运行账出现并发改动')
  for old,new in MAP.items():need((R/new).read_bytes()==current[old] and (R/old).read_bytes()==snapshots[old],'分叉/恢复实物不符：'+old)
  detail=m.demand_frozen_config();need(detail['sourceRefs']==53 and detail['sourceFiles']==7,'53/7冻结来源未实核')
  manifest['postWriteVerification']={'passed':True,'frozenGuard':detail,'runtimeRawUnchanged':True,'configurationRawUnchanged':True,'everyPlannedFileSHAReadBack':all(sha((R/f).read_bytes())==sha(raw) for f,raw in writes.items())}
  need(manifest['postWriteVerification']['everyPlannedFileSHAReadBack'],'迁移后读回字节不符')
  (D/'migration-applied.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'mode':manifest['mode'],'changedFiles':len(writes),'referenceOwners':len(changes),'frozenSources':len(frozen),'frozenRefs':len(source_rows),'directBindings':len(direct),'baselineStaleFingerprintsRepaired':len(baseline_stale),'configAndRuntimeNotInWriteSet':True},ensure_ascii=False))

if __name__=='__main__':main()
