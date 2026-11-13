#!/usr/bin/env python3
"""R16 auxiliary route alignment candidate. Default is read-only plan; only --apply writes four allowlisted route mirrors.
No class admission, schedule, registry, runtime or learning facts are written.
"""
import argparse, copy, hashlib, json, os, pathlib, re, stat, subprocess, sys, types
FILES=['方案/课堂执行/182范围自适应复验执行.json','资料/教学备课/R5完整复验/155范围候选执行路由.json','资料/教学备课/R5完整复验/182范围执行路由.json','资料/教学备课/R5完整复验/分层复验任务与逐问路由.json']
REG='方案/课堂执行/已审课堂活动登记R5.json';CFG='方案/30天任务配置.json';RT='方案/课堂执行/正式课堂运行证据R5.json'
TOOL='方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
TOOL_SHA='b6168f80de6f3b4b315efd51256116a0aeb644ee5e2dc03f44dbab40789c5493'
HEX=re.compile('[0-9a-f]{64}\\Z');HIST='historicalR16BeforeRegistryAlignment'
def demand(x,m):
 if not x:raise SystemExit('STOP: '+m)
def H(b):return hashlib.sha256(b).hexdigest()
def VH(x):return H(x.encode() if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def hist(p):return any('histor' in str(x).lower() or str(x) in {'authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs'} for x in p)
def esc(x):return str(x).replace('~','~0').replace('/','~1')
def ptr(p):return '/'+ '/'.join(esc(x) for x in p)
def at(x,p):
 if p=='':return x
 demand(isinstance(p,str) and p.startswith('/') and not re.search('~[^01]|~$',p),'invalid JSON pointer '+str(p))
 for k in p[1:].split('/'):
  k=k.replace('~1','/').replace('~0','~');x=x[int(k)] if isinstance(x,list) else x[k]
 return x
def walk(x,p=()):
 yield p,x
 if isinstance(x,dict):
  for k,v in x.items():yield from walk(v,p+(k,))
 elif isinstance(x,list):
  for i,v in enumerate(x):yield from walk(v,p+(i,))
def strict_path(root,rel,write=False):
 demand(isinstance(rel,str) and not pathlib.PurePosixPath(rel).is_absolute(),'absolute/nonstring path')
 p=root/rel;demand(p.resolve().is_relative_to(root),'path escape '+rel)
 if write:
  demand(rel in FILES,'write outside four-route allowlist '+rel)
  for q in [p,*p.parents]:
   if q==root.parent:break
   demand(not q.is_symlink(),'write target/ancestor symlink '+str(q))
  demand(p.is_file() and p.stat().st_nlink==1,'missing/nonregular/hardlinked write '+rel)
 return p

class ExclusiveOutput:
 """Only a fresh private output directory; every product is created exclusive/no-follow under pinned directory FDs."""
 def __init__(self, requested, source_root):
  requested=pathlib.Path(requested).absolute()
  demand(not os.path.lexists(requested),'output already exists '+str(requested))
  self.path=requested.resolve();demand(not self.path.is_relative_to(source_root),'output inside source root')
  self.path.mkdir(parents=True,exist_ok=False,mode=0o700)
  self.fd=os.open(self.path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
  self.dirs={():self.ident(os.fstat(self.fd))};self.files={};self.handles=[]
 @staticmethod
 def ident(st):return (st.st_dev,st.st_ino)
 def parent(self,rel,create=True):
  rel=pathlib.PurePosixPath(rel);demand(not rel.is_absolute() and rel.parts and all(p not in ('.','..') for p in rel.parts),'invalid product path')
  fd=os.dup(self.fd);key=()
  try:
   for part in rel.parts[:-1]:
    key=key+(part,)
    if key not in self.dirs:
     demand(create,'unowned product ancestor')
     os.mkdir(part,0o700,dir_fd=fd)
    nxt=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);st=os.fstat(nxt)
    if key in self.dirs:demand(self.ident(st)==self.dirs[key],'product ancestor replaced')
    else:self.dirs[key]=self.ident(st)
    os.close(fd);fd=nxt
   return fd,rel.parts[-1]
  except BaseException:os.close(fd);raise
 def write(self,rel,data,keep=False):
  demand(isinstance(data,bytes),'output bytes required');fd,name=self.parent(rel)
  try:f=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
  finally:os.close(fd)
  st=os.fstat(f);demand(stat.S_ISREG(st.st_mode) and st.st_nlink==1,'product not exclusive regular file')
  h=os.fdopen(f,'wb');h.write(data);h.flush();os.fsync(h.fileno());self.files[rel]=(self.ident(st),H(data))
  if keep:self.handles.append(h);return h
  h.close()
 def validate(self):
  st=os.lstat(self.path);demand(stat.S_ISDIR(st.st_mode) and self.ident(st)==self.dirs[()],'output directory replaced')
  for rel,(identity,digest) in self.files.items():
   fd,name=self.parent(rel,False)
   try:
    leaf=os.stat(name,dir_fd=fd,follow_symlinks=False);demand(stat.S_ISREG(leaf.st_mode) and leaf.st_nlink==1 and self.ident(leaf)==identity,'output product replaced/linked '+rel)
    f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
    with os.fdopen(f,'rb') as h:demand(H(h.read())==digest,'output product changed '+rel)
   finally:os.close(fd)
 def finish(self,rel,h,data):
  # Write only through the exclusive descriptor reserved before source writes; never reopen a pathname.
  h.seek(0);h.truncate();h.write(data);h.flush();os.fsync(h.fileno());h.close();self.handles.remove(h)
  old=self.files[rel];self.files[rel]=(old[0],H(data));self.validate()
 def close(self):
  for h in self.handles:h.close()
  self.handles=[];os.close(self.fd)

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',default='/workspace/831');ap.add_argument('--out',required=True);ap.add_argument('--apply',action='store_true');ap.add_argument('--expected-plan');ap.add_argument('--tool-candidate',default=str(pathlib.Path(__file__).with_name('R12装入.py.candidate-v5')));args=ap.parse_args();root=pathlib.Path(args.root).resolve();writer=ExclusiveOutput(args.out,root);out=writer.path
 expected=json.loads(pathlib.Path(args.expected_plan).read_text()) if args.expected_plan else None
 demand(not args.apply or expected is not None,'apply requires an independently reviewed --expected-plan')
 candidate=pathlib.Path(args.tool_candidate).read_bytes();demand(H(candidate)==TOOL_SHA,'v5 candidate bytes not approved')
 tool=types.ModuleType('r16_tool');tool.__file__=str(args.tool_candidate);exec(compile(candidate,str(args.tool_candidate),'exec'),tool.__dict__);tool.ROOT=root
 cas={};sources={};source_raws={};raws={};before={};docs={};formats={};ops=[];sha_updates=[]
 def read(rel):
  if rel not in sources:
   b=strict_path(root,rel).read_bytes();cas[rel]=H(b);source_raws[rel]=b;sources[rel]=(H(b),json.loads(b.decode('utf-8-sig')) if rel.endswith('.json') else None)
  return sources[rel]
 for f in [*FILES,REG,CFG,RT]:read(f)
 head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip();reg=read(REG)[1];cfg=read(CFG)[1]
 demand(subprocess.check_output(['git','show','HEAD:'+CFG],cwd=root)==(root/CFG).read_bytes(),'frozen config differs HEAD')
 for u in cfg['R5NecessaryUnits']:
  ref=u['sourceRef'];sh,d=read(ref['file']);demand(sh==ref['sha256'] and VH(at(d,ref['jsonPointer']))==ref['valueSHA256'],'frozen 53 source mismatch')
 byid={x['scopeId']:(i,x) for i,x in enumerate(reg['scopeRoutes'])};acts={x['activityId']:(i,x) for i,x in enumerate(reg['activities'])}
 demand(len(byid)==182,'registry scope IDs not unique 182')
 for f in FILES:
  strict_path(root,f,True);b=(root/f).read_bytes();raws[f]=b;d,fmt=tool.fmt_of(b);before[f]=copy.deepcopy(d);docs[f]=d;formats[f]=fmt
 def remember(parent,key,path):
  demand(key in parent,'missing field '+ptr(path+(key,)));bag=parent.setdefault(HIST,{});demand(isinstance(bag,dict) and key not in bag,'history collision '+ptr(path+(key,)));bag[key]=copy.deepcopy(parent[key]);ops.append({'kind':'archive','from':ptr(path+(key,)),'to':ptr(path+(HIST,key)),'valueSHA256':VH(parent[key])})
 def move(parent,key,path):
  if key in parent:remember(parent,key,path);del parent[key]
 def replace(parent,key,new,path):
  remember(parent,key,path);parent[key]=copy.deepcopy(new)
 def regref(sid,part=''):
  demand(sid in byid,'unknown scope '+sid);i,_=byid[sid];p='/scopeRoutes/'+str(i)+part;return {'file':REG,'jsonPointer':p,'valueSHA256':VH(at(reg,p)),'identity':'当前路线由实际登记及其活动/子阶段解析；本辅助镜像不另排日、不授学习结果或课堂准入。'}
 def actref(aid):
  demand(aid in acts,'missing registered activity '+aid);i,_=acts[aid];p='/activities/'+str(i)+'/day';return {'file':REG,'jsonPointer':p,'valueSHA256':VH(at(reg,p)),'activityId':aid,'identity':'仅封签本活动当前排日；完整活动/子阶段和计费仍读实际登记及现行准入。'}
 def authority(d,f):
  if 'currentExecutionAuthority'in d:remember(d,'currentExecutionAuthority',())
  d['currentExecutionAuthority']={'registry':REG,'registryRef':{'file':REG,'jsonPointer':'/scopeRoutes','valueSHA256':VH(reg['scopeRoutes'])},'admission':'方案/课堂执行/R5当前升级准入.json','meaning':'辅助路由按scopeId定位实际登记；活动/子阶段、当前日期、材料释放与计费以登记及现行准入为准。历史生成资源不作为现行计划；本迁移不改课表、运行账、真实结果或放行条件。'}
  if 'status'in d:replace(d,'status','R16辅助路由：当前执行直接引用实际登记；原生成计划显式保历史，未授任何学习结果或正式开课许可。',())
 # Adaptive compatibility arrays retain all stable row paths and question/output resources.
 d=docs[FILES[0]]
 for k in ['sourceBindings','scopeInputBeforeRouteInstall','budget','counts','decisionOrder']:move(d,k,())
 for key in ['scopes','retention158']:
  for i,row in enumerate(d[key]):
   p=(key,i);sid=row['scopeId']
   for k in ['R5CurrentExecution','R6CurrentExecution']:
    if k in row:replace(row,k,regref(sid),p)
   if 'mandatoryOriginalPlan'in row:replace(row,'mandatoryOriginalPlan',regref(sid,'/originalFirst'),p)
   if 'currentRoute'in row:replace(row,'currentRoute',regref(sid),p)
   row['currentRegistryRoute']=regref(sid)
 for i,row in enumerate(d['outputs']):
  for k in ['fixedVariant','plannedVariantDay','wholeTaskEarliest']:move(row,k,('outputs',i))
  row['currentRegistryRoute']=regref(row['scopeId'])
 authority(d,FILES[0])
 # Candidate 155 resources remain at /rows/N; retired plan fields become explicit snapshots.
 d=docs[FILES[1]]
 for k in ['sourceHashes','counts','requiresInstall']:move(d,k,())
 old155=['oldOriginalActivity','currentReviewState','routeKind','firstActivityId','firstStageId','firstFreezeStageId','firstCheckStageId','completeBaseline','recentApplication','delayedFullTask','costOwnership','conditionAdaptation']
 for i,row in enumerate(d['rows']):
  p=('rows',i)
  for k in old155:move(row,k,p)
  replace(row,'currentExecution',regref(row['scopeId']),p)
 authority(d,FILES[1])
 # Whole route row's external /scopeRoutes/N pointer remains stable. Old exact row is immutable evidence.
 d=docs[FILES[2]]
 for i,row in enumerate(d['scopeRoutes']):
  old=copy.deepcopy(row);sid=row['scopeId'];keep={k:copy.deepcopy(v) for k,v in row.items() if k in ['scopeId','outputKeys','actualFirst','actualRetention','actualTransfer','actualTimed']}
  row.clear();row.update(keep);row['historicalR16FullExecutionSnapshot']=old;row['currentExecution']=regref(sid)
  ops.append({'kind':'archive-row','from':'/scopeRoutes/'+str(i),'to':'/scopeRoutes/'+str(i)+'/historicalR16FullExecutionSnapshot','valueSHA256':VH(old)})
 authority(d,FILES[2])
 # Layered original resources are retained; only stale plans, retired events and generation assertions are archived.
 d=docs[FILES[3]]
 for k in ['design','sourceHashes','counts','budget','retiredEvents','installationContract','authorReview','R5ThreeActionRepair','R5GroupingRepair','sourceHashesIdentity']:move(d,k,())
 for i,row in enumerate(d['all182ExecutionRows']):
  p=('all182ExecutionRows',i)
  for k in ['previousDetailedRoute','unchangedDetailedExecution','firstCompleteExecution','selectedPlan','retiredRepeatedActivityId','fullOriginalDelayedTask','actionTasks','uncoveredWholeRetention','perOutputDisposition']:move(row,k,p)
  replace(row,'currentExecution',regref(row['scopeId']),p)
 date_changes=feedback_changes=0
 for i,event in enumerate(d['retainedFullBranchEvents']):
  p=('retainedFullBranchEvents',i);a=acts[event['activityId']][1]
  demand(event['minutes']==a['minutes'],'event minutes differ from registered current plan')
  if event['plannedDay']!=a['day']:replace(event,'plannedDay',a['day'],p);date_changes+=1
  demand('currentPlanDayRef'not in event,'event ref collision');event['currentPlanDayRef']=actref(event['activityId'])
  for j,fb in enumerate(event['feedbackActivities']):
   a=acts[fb['activityId']][1];demand(fb['minutes']==a['minutes'],'feedback minutes differ')
   if fb['plannedDay']!=a['day']:replace(fb,'plannedDay',a['day'],p+('feedbackActivities',j));feedback_changes+=1
   demand('currentPlanDayRef'not in fb,'feedback ref collision');fb['currentPlanDayRef']=actref(fb['activityId'])
 demand(date_changes==12 and feedback_changes==12,'expected reviewed twelve event/feedback date corrections')
 authority(d,FILES[3])
 # Rebind every remaining active explicit source object by actual file identity and pointer. Historical evidence is skipped.
 active=[]
 for f,d in docs.items():
  for p,x in walk(d):
   if hist(p) or not isinstance(x,dict):continue
   file=x.get('file') or x.get('path')
   if not isinstance(file,str):continue
   aliases=[k for k in ['jsonPointer','pointer'] if k in x];demand(all(isinstance(x[k],str) for k in aliases),'pointer type');demand(len(aliases)<2 or x[aliases[0]]==x[aliases[1]],'conflicting aliases '+f+ptr(p));q=x[aliases[0]] if aliases else None
   sh,target=read(file)
   for key in ['sha256','fileSHA256','sha']:
    if key in x:
     demand(isinstance(x[key],str) and HEX.fullmatch(x[key]),'malformed file fingerprint '+f+ptr(p))
     if x[key]!=sh:sha_updates.append({'owner':f,'at':ptr(p+(key,)),'old':x[key],'new':sh});x[key]=sh
   if q is not None:
    value=at(target,q)
    if 'valueSHA256'in x:
     demand(isinstance(x['valueSHA256'],str) and HEX.fullmatch(x['valueSHA256']),'malformed value fingerprint')
     nv=VH(value)
     if x['valueSHA256']!=nv:sha_updates.append({'owner':f,'at':ptr(p+('valueSHA256',)),'old':x['valueSHA256'],'new':nv});x['valueSHA256']=nv
   else:demand('valueSHA256'not in x,'value without pointer')
   active.append({'owner':f,'at':ptr(p),'file':file,'pointer':q,'actualFileSHA256':sh,'actualValueSHA256':VH(value) if q is not None else None})
 # Exact provenance validation of every moved/replaced prior value. All preexisting historical subtrees are retained too.
 provenance=[]
 for f in FILES:
  orig=before[f];now=docs[f]
  # Every originally named historical subtree must survive at original path or within an archived ancestor/row.
  original_hist=[(p,x) for p,x in walk(orig) if p and hist(p) and not hist(p[:-1])]
  for p,x in original_hist:
   candidates=[p]
   for k in range(1,len(p)+1):candidates.append(p[:k-1]+(HIST,p[k-1])+p[k:])
   if p and p[0]=='scopeRoutes':candidates.append(p[:2]+('historicalR16FullExecutionSnapshot',)+p[2:])
   found=False
   for q in candidates:
    try:
     if at(now,ptr(q))==x:found=True;break
    except (KeyError,IndexError,TypeError,ValueError):pass
   demand(found,'old historical evidence lost '+f+ptr(p))
  provenance.append({'file':f,'originalHistoricalSubtreesPreserved':len(original_hist)})
  # All originals/conditions/output declarations and actual-result scalars at surviving resource rows are exact.
  for p,x in walk(orig):
   if hist(p):continue
   if p and str(p[-1]) in {'givenConditions','scopeConditions','completeTask','allOutputs','originalCompleteTask','originalGivenConditions','originalScopeConditions','originalAllOutputs','required','outputKey','outputKeys','scopeId','actualFirst','actualRetention','actualTransfer','actualTimed','actualCompleteBaseline','actualConditionAdaptation','actualTimedStable','learnerResult','actualOutcome','currentEvidence','trialCredit','formalStarted','actualMinutes','studentFactsAdded','firstAllOutputsMustRemain','specificExecutableFramework','teacherKeyAfterFrozenDraft','studentPrompt'}:
    try:y=at(now,ptr(p))
    except (KeyError,TypeError,IndexError):continue # archived execution rows are verified whole below
    demand(y==x,'resource/fact changed '+f+ptr(p))
 # Verify archives by traversing every HIST bag and the full row snapshots against original preimage.
 archive_count=0
 for f,now in docs.items():
  for p,x in walk(now):
   if p and p[-1]==HIST:
    try:old_parent=at(before[f],ptr(p[:-1])) if p[:-1] else before[f]
    except Exception:continue # original ancestors themselves archived: covered by whole ancestor equality
    for k,v in x.items():demand(k in old_parent and old_parent[k]==v,'archive not exact '+f+ptr(p+(k,)));archive_count+=1
   if p and p[-1]=='historicalR16FullExecutionSnapshot':demand(at(before[f],ptr(p[:-1]))==x,'whole route snapshot changed');archive_count+=1
 after={f:tool.dump(docs[f],formats[f]) for f in FILES}
 # No active inter-owner links exist, preventing cyclic file-hash definitions.
 demand(not any(x['file']in FILES for x in active),'active route dependency cycle/not eliminated')
 physical=[strict_path(root,f,True).resolve() for f in FILES];demand(len(set(physical))==len(FILES),'write aliases')
 report={'candidateVersion':'r16-routes-final-v2','readOnlyPlan':not args.apply,'baseHEAD':head,'expectedInstalledToolSHA256':TOOL_SHA,'beforeSHA256':{f:H(raws[f]) for f in FILES},'afterSHA256':{f:H(after[f]) for f in FILES},'readCAS':cas,'writes':FILES,'currentScopeRouteCount':182,'resourceRows':{'adaptive':182,'retention':158,'candidate':155,'route':182,'layer':182},'currentReferenceObjectsVerified':len(active),'historicalArchiveValuesVerified':archive_count,'existingHistoricalSubtreePreservation':provenance,'activeSourceRebindings':sha_updates,'eventDayCorrections':date_changes,'feedbackDayCorrections':feedback_changes,'factsAndScheduleNotWritten':[REG,CFG,RT],'atomicity':'All dependencies and four destinations CAS-checked before any source write; individual replacements atomic; cross-file interruption is recoverable using scratch before images, not a filesystem-wide transaction.'}
 if args.apply:
  for key in ['baseHEAD','expectedInstalledToolSHA256','beforeSHA256','afterSHA256','readCAS','writes','currentReferenceObjectsVerified','historicalArchiveValuesVerified','eventDayCorrections','feedbackDayCorrections']:
   demand(report[key]==expected[key],'reviewed plan differs: '+key)
 for f,b in source_raws.items():
  writer.write('read-inputs/'+f,b)
 for f in FILES:
  writer.write('after/'+f,after[f]);writer.write('before/'+f,raws[f])
 writer.write('plan.json',(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode());writer.write('active-refs.json',(json.dumps(active,ensure_ascii=False,indent=2)+'\n').encode())
 result_handle=writer.write('apply-result.json',(json.dumps({'pending':True})+'\n').encode(),keep=True) if args.apply else None
 writer.validate()
 if args.apply:
  import fcntl
  lock=strict_path(root,'.git/r16-route-migration.lock');fd=os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
  with os.fdopen(fd,'w') as lockfile:
   fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
   demand(H((root/TOOL).read_bytes())==TOOL_SHA,'installed helper not exact reviewed v5')
   demand(subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==head,'HEAD changed since plan read')
   writer.validate()
   for f,expected in cas.items():demand(H(strict_path(root,f,write=f in FILES).read_bytes())==expected,'CAS changed '+f)
   temps={f:root/(f+'.r16-routes-tmp') for f in FILES}
   rollback={f:root/(f+'.r16-routes-rollback') for f in FILES}
   for p in [*temps.values(),*rollback.values()]:demand(not p.exists() and not p.is_symlink(),'temporary/rollback target exists '+str(p))
   made=[];written=[]
   try:
    for f,p in temps.items():
     with open(p,'xb') as h:h.write(after[f]);h.flush();os.fsync(h.fileno())
     made.append(p)
    for f,p in rollback.items():
     with open(p,'xb') as h:h.write(raws[f]);h.flush();os.fsync(h.fileno())
     made.append(p)
    demand(H((root/TOOL).read_bytes())==TOOL_SHA,'helper changed before writes')
    demand(subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==head,'HEAD changed before writes')
    for f,expected in cas.items():demand(H(strict_path(root,f,write=f in FILES).read_bytes())==expected,'second CAS changed '+f)
    writer.validate()
    for f,p in temps.items():os.replace(p,root/f);written.append(f)
   except BaseException:
    for f in reversed(written):
     demand((root/f).read_bytes()==after[f],'concurrent edit blocks safe rollback '+f)
     os.replace(rollback[f],root/f)
    raise
   finally:
    for p in made:
     if p.exists():p.unlink()
   for f in FILES:demand((root/f).read_bytes()==after[f],'installed bytes differ '+f)
   report['applied']=True;writer.finish('apply-result.json',result_handle,(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode())
 writer.close()
 print(json.dumps({k:report[k] for k in ['candidateVersion','readOnlyPlan','currentReferenceObjectsVerified','historicalArchiveValuesVerified','eventDayCorrections','feedbackDayCorrections','afterSHA256']},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
