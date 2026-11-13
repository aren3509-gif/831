"""Read-only r17 reproduction pack. Stdout JSON only; all replay writes are private temporary files.
Legacy construction checks, historical replays and current source semantics are separate results.
"""
import argparse,pathlib,json,hashlib,subprocess,tempfile,types,copy,gzip,io,sys,zipfile
P='方案/系统维护/20261112-第12轮方法主干/';TOOL=P+'工具/R12装入.py';REG='方案/课堂执行/已审课堂活动登记R5.json';RT='方案/课堂执行/正式课堂运行证据R5.json';CFG='方案/30天任务配置.json';INDEX='逐日正文精确来源与段落映射.json';AUTO=next((p for p in pathlib.Path(__file__).resolve().parents if(p/'协作入口.md').is_file()),pathlib.Path.cwd())
def H(b):return hashlib.sha256(b).hexdigest()
def VH(v):return H(v.encode()if isinstance(v,str)else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def pointer(x,p):
 if p in ('','/',None):return x
 for k in p.lstrip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');x=x[int(k)]if isinstance(x,list)else x[k]
 return x
def hist(p):return any('histor'in str(x).lower()or'retired'in str(x).lower()or x in ['authorLineChecks','sourceNormativeRefs','R2NormativeAnswerRefs']for x in p)
class Reader:
 def __init__(self,root,index=None):
  self.root=root.resolve();self.cache={};self.parsed={};self.archive={};self.archive_index=None
  if index is not None and index.is_file():
   self.archive_index=json.loads(index.read_bytes());self.archive={x['originalPath']:x for x in self.archive_index['entries']}
 def path(self,f):
  p=(self.root/f).resolve()
  if not p.is_relative_to(self.root):raise ValueError('source path escape '+f)
  return p
 def unarchive(self,f):
  e=self.archive[f];b=self.path(e['gzipPath']).read_bytes()
  if H(b)!=e['gzipSHA256']:raise ValueError('gzip SHA mismatch '+f)
  n=e['originalBytes']
  if not isinstance(n,int)or isinstance(n,bool)or not 0<=n<=64*1024*1024:raise ValueError('archive size bound')
  with gzip.GzipFile(fileobj=io.BytesIO(b))as g:raw=g.read(n+1)
  if len(raw)!=n or H(raw)!=e['originalSHA256']or H(raw)!=e['decompressedSHA256']:raise ValueError('decompressed raw identity mismatch '+f)
  return raw
 def read(self,f):
  if f not in self.cache:
   p=self.path(f);self.cache[f]=p.read_bytes()if p.is_file()else self.unarchive(f)
  return self.cache[f]
 def load(self,f):
  if f not in self.parsed:self.parsed[f]=json.loads(self.read(f).decode('utf-8-sig'))
  return self.parsed[f]
 def value(self,f,q):
  if f.endswith('.json'):return pointer(self.load(f),q)
  if q not in ('','/',None):raise ValueError('nonJSON pointer')
  return self.read(f).decode('utf-8-sig')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(AUTO));ap.add_argument('--components',default=str(pathlib.Path(__file__).with_name('复现组件清单.json')));ap.add_argument('--helper');ap.add_argument('--archive-index');ap.add_argument('--archived-raw');ap.add_argument('--historical-only',action='store_true');a=ap.parse_args();R=pathlib.Path(a.root).resolve();manifest=json.loads(pathlib.Path(a.components).read_bytes());ix=pathlib.Path(a.archive_index).resolve()if a.archive_index else R/(P+'段7/冷档案索引.json');rd=Reader(R,ix)
 if a.archived_raw:
  raw=rd.unarchive(a.archived_raw);print(json.dumps({'verified':True,'originalPath':a.archived_raw,'rawBytes':len(raw),'rawSHA256':H(raw),'readOnly':True},ensure_ascii=False));return
 before={f:H(rd.read(f))for f in [RT,CFG]};checked={}
 for k,e in manifest['components'].items():
  b=rd.read(e['file'])
  if H(b)!=e['sha256']:raise ValueError('legacy component bytes changed '+e['file'])
  checked[k]=b
 actual_helper=rd.read(TOOL);hp=pathlib.Path(a.helper).resolve()if a.helper else R/TOOL;hb=hp.read_bytes();candidate=hp!=(R/TOOL).resolve()
 if H(actual_helper)not in [manifest['currentHelperExpectedSHA256'],manifest['allowedLegacyCurrentHelperSHA256']]:raise ValueError('unreviewed installed helper; stop before any legacy import')
 if H(hb)!=manifest['currentHelperExpectedSHA256']:raise ValueError('current semantics needs exact reviewed v6 helper; legacy helper is not current validation')
 bundle_path=pathlib.Path(a.components).resolve().with_name(manifest['preimageBundle']);bundle_raw=bundle_path.read_bytes()
 if H(bundle_raw)!=manifest['preimageBundleSHA256']:raise ValueError('preimage bundle SHA')
 z=zipfile.ZipFile(io.BytesIO(bundle_raw));bm=json.loads(z.read('manifest.json'));members={e['member']:e for e in bm['entries']}
 def bundle_read(member):
  e=members[member];n=e['bytes']
  if not isinstance(n,int)or not 0<=n<=64*1024*1024 or z.getinfo(member).file_size!=n:raise ValueError('preimage size bound')
  b=z.read(member)
  if len(b)!=n or H(b)!=e['sha256']:raise ValueError('preimage member SHA')
  return b
 def gitread(f):return bundle_read('af74/'+f)
 def historyread(f):return json.loads(bundle_read('history-values/'+f))
 def child(code,file,argv,substitutions=()):
  text=code.decode('utf-8-sig')
  for old,new in substitutions:text=text.replace(old,new)
  wrapper='import sys\nsys.argv='+repr(argv)+'\n__file__='+repr(str(file))+'\nexec(compile('+repr(text)+','+repr(str(file))+',"exec"),globals())'
  p=subprocess.run([sys.executable,'-I','-B','-c',wrapper],cwd=R,capture_output=True,text=True)
  return {'returncode':p.returncode,'stdout':p.stdout[-4000:],'stderr':p.stderr[-2500:],'executedCodeSHA256':H(text.encode())}
 with tempfile.TemporaryDirectory(prefix='831-r17-replay-')as td:
  T=pathlib.Path(td);scratch=T/'scratch';scratch.mkdir();legacy_current={};historical={}
  subs=[("Path('/workspace/831')",'Path('+repr(str(R))+')'),("dir='/workspace/scratch/r12'",'dir='+repr(str(scratch)))]
  for key in ['method_b_check','day1_check','old_tool_check']:
   e=manifest['components'][key];legacy_current[key]=child(checked[key],R/e['file'],[str(R/e['file']),str(R)]if key=='method_b_check'else[str(R/e['file'])],subs)
  # Replay exact 65-op original construction check against original AF Git preimage.
  mr=T/'method-b-base';mr.mkdir();patch=json.loads(checked['method_b_patch']);patchdir=T/'method-b';patchdir.mkdir();(patchdir/'patch.json').write_bytes(checked['method_b_patch'])
  input_hashes={}
  for f in sorted({o['file']for o in patch['ops']}):
   b=gitread(f);q=mr/f;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b);input_hashes[f]=H(b)
  historical['method_b_af74']=child(checked['method_b_check'],patchdir/'check.py',['check.py',str(mr)])
  # Keep the missing old filename as evidence; supply its exact reviewed dependency in a private alias directory.
  dd=T/'day1';dd.mkdir();(dd/'patch.json').write_bytes(checked['day1_patch']);historical['day1_dependency_alias_current_math']=child(checked['day1_check'],dd/'check.py',['check.py'],subs)
  tr=T/'tool-base';tf=tr/TOOL;tf.parent.mkdir(parents=True);oldtool=bundle_read('tool-original-contract/R12装入.py')
  if H(oldtool)!=manifest['historicalToolSHA256']:raise ValueError('historical tool SHA')
  tf.write_bytes(oldtool);toolsubs=[("Path('/workspace/831')",'Path('+repr(str(tr))+')'),("dir='/workspace/scratch/r12'",'dir='+repr(str(scratch)))];historical['tool_original_contract_d73ffb3']=child(checked['old_tool_check'],T/'old-tool-check.py',['check.py'],toolsubs)
  if a.historical_only:
   assert {f:H((R/f).read_bytes())for f in [RT,CFG]}==before
   result={'passed':all(v['returncode']==0 for v in historical.values()),'readOnly':True,'scope':'historical construction replay and explicit day1 dependency port only; no current system admission','legacyCurrentConstructionReplay':legacy_current,'historicalReplay':historical,'preimagesFromLocalVerifiedBundle':True,'preimageBundleSHA256':manifest['preimageBundleSHA256'],'historicalBase':manifest['historicalBase'],'historicalToolBase':manifest['historicalToolBase']};print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if result['passed']else 1)
  # Current interface contracts are distinct from historical cache API expectations.
  m=types.ModuleType('reviewed_current_helper');m.__file__=str(hp);exec(compile(hb,str(hp),'exec'),m.__dict__);m.ROOT=R;frozen=m.demand_frozen_config();m.ROOT=T/'current-helper';m.ROOT.mkdir();(m.ROOT/'x.json').write_text('{"v":1}');old='0'*64;ref={'file':'x.json','pointer':'/v','valueSHA256':old};m.rebind_json(ref,{}, {'x.json':m.sha('x.json')});assert ref['valueSHA256']==m.value_hash(1);(m.ROOT/'x.json').write_text('{"v":2}');m.rebind_json(ref,{}, {'x.json':m.sha('x.json')});assert ref['valueSHA256']==m.value_hash(2);assert m.is_hist(('retiredMonolithicToolBindings',0))and not m.is_hist(('retainedFullBranchEvents',0));m.ROOT=R
 reg=rd.load(REG);issues=[];refcount=0
 def check(ref,where):
  nonlocal refcount
  refcount+=1
  try:
   f=ref['file'];raw=rd.read(f)
   if ref.get('sha256')and H(raw)!=ref['sha256']:raise ValueError('file SHA')
   aliases=[k for k in ['jsonPointer','pointer']if k in ref]
   if len(aliases)==2 and ref[aliases[0]]!=ref[aliases[1]]:raise ValueError('alias conflict')
   if 'valueSHA256'in ref:
    if not aliases:raise ValueError('value without pointer')
    if VH(rd.value(f,ref[aliases[0]]))!=ref['valueSHA256']:raise ValueError('value SHA')
   elif aliases:rd.value(f,ref[aliases[0]])
  except(Exception)as e:issues.append({'at':where,'file':ref.get('file'),'error':type(e).__name__+':'+str(e)})
 for i,act in enumerate(reg['activities']):
  for j,ref in enumerate(act.get('sourceRefs',[])):check(ref,f'/activities/{i}/sourceRefs/{j}')
  for k,st in enumerate(act['stages']):
   for j,ref in enumerate(st.get('sourceRefs',[])):check(ref,f'/activities/{i}/stages/{k}/sourceRefs/{j}')
 for i,mat in enumerate(reg['materials']):
  for key in ['sourceRefs','teachingDeliverySourceRefs','answerDeliverySourceRefs']:
   for j,ref in enumerate(mat.get(key,[])):check(ref,f'/materials/{i}/{key}/{j}')
 for i,task in enumerate(reg['learningTasks']):
  for j,ref in enumerate(task.get('sourceRefs',[])):check(ref,f'/learningTasks/{i}/sourceRefs/{j}')
 for i,route in enumerate(reg['scopeRoutes']):
  for j,ref in enumerate(route.get('currentSourceRefs',[])):check(ref,f'/scopeRoutes/{i}/currentSourceRefs/{j}')
 for i,g in enumerate(reg['timedGroups']):
  if g.get('executionGuide'):check(g['executionGuide'],f'/timedGroups/{i}/executionGuide')
 opcount=refcount;routefiles=['方案/课堂执行/182范围自适应复验执行.json','资料/教学备课/R5完整复验/155范围候选执行路由.json','资料/教学备课/R5完整复验/182范围执行路由.json','资料/教学备课/R5完整复验/分层复验任务与逐问路由.json']
 def walk(x,owner,p=()):
  if hist(p):return
  if isinstance(x,dict):
   if isinstance(x.get('file'),str)and any(k in x for k in ['sha256','valueSHA256']):check(x,owner+'#/'+ '/'.join(map(str,p)))
   for k,v in x.items():walk(v,owner,p+(k,))
  elif isinstance(x,list):
   for i,v in enumerate(x):walk(v,owner,p+(i,))
 for f in routefiles:walk(rd.load(f),f)
 routecount=refcount-opcount;beforeindex=len(issues)
 for i,ref in enumerate(rd.load(INDEX)['materialSources']):
  if 'valueSHA256'in ref:check(ref,INDEX+f'#/materialSources/{i}')
 indexissues=len(issues)-beforeindex;history=[]
 for f in [REG,'资料/教学备课/R5完整复验/活动与子阶段登记.json']:
  af=historyread(f);cur=rd.load(f)
  for key in ['retiredMonolithicToolBindings','retiredEmptyReserves']:
   if cur[key]!=af[key]:history.append(f+'#/'+key)
 layer=routefiles[-1]
 if rd.load(layer)['historicalR16BeforeRegistryAlignment']['retiredEvents']!=historyread(layer)['retiredEvents']:history.append(layer+'#/historicalR16BeforeRegistryAlignment/retiredEvents')
 archive=[]
 for f,e in rd.archive.items():archive.append({'file':f,'verified':H(rd.unarchive(f))==e['originalSHA256']})
 facts={f:H((R/f).read_bytes())for f in [RT,CFG]};assert facts==before,'runtime/config changed during read-only pack'
 passed=not candidate and not issues and not history and all(v['returncode']==0 for v in historical.values())
 result={'passed':passed,'readOnly':True,'candidateHelperMode':candidate,'notClassAdmission':True,'head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip(),'legacyCurrentConstructionReplay':legacy_current,'historicalReplay':historical,'historicalBase':manifest['historicalBase'],'historicalToolBase':manifest['historicalToolBase'],'preimagesFromLocalVerifiedBundle':True,'preimageBundleSHA256':manifest['preimageBundleSHA256'],'historicalInputSHA256':input_hashes,'currentHelperSHA256':H(hb),'frozen53':frozen,'currentDirectRegistryAndTimedRefsChecked':opcount,'fourRouteRefsChecked':routecount,'currentIndexIssues':indexissues,'currentReferenceIssues':issues,'oldHistoryRestorationDifferences':history,'archives':archive,'runtimeAndConfigUnchanged':facts,'boundary':'Old construction failures remain visible. Historical replays attest their original inputs only. Current helper/source checks are separate and cannot grant teaching permission.'};print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if passed else 1)
if __name__=='__main__':main()
