"""Read-only one-command acceptance: phone, current admission, strict3546 replay, reproduction components, optional reviewed scan.
Use a NEW external --out directory. No runtime/learning writes; does not grant teaching permission.
"""
import argparse,pathlib,json,hashlib,subprocess,sys,types,importlib.util,tempfile,os,stat
H=lambda b:hashlib.sha256(b).hexdigest()
def demand(x,m):
 if not x:raise SystemExit('STOP: '+m)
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
 here=pathlib.Path(__file__).resolve().parent;auto=next((p for p in pathlib.Path(__file__).resolve().parents if(p/'协作入口.md').is_file()),pathlib.Path.cwd());ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(auto));ap.add_argument('--out',required=True);ap.add_argument('--archive-index');ap.add_argument('--baseline',default='方案/系统维护/20261112-第12轮方法主干/段2/准入回放-段2改前.json');ap.add_argument('--components',default=str(here/'复现组件清单.json'));ap.add_argument('--core-only',action='store_true');a=ap.parse_args();R=pathlib.Path(a.root).resolve();writer=ExclusiveOutput(a.out,R)
 manifest_raw=pathlib.Path(a.components).read_bytes();manifest=json.loads(manifest_raw);repro_raw=(here/'一键复现.py').read_bytes();demand(H(repro_raw)==manifest['entryScripts']['一键复现.py'],'reproduction entry SHA changed');repro=types.ModuleType('r17_repro');repro.__file__=str(here/'一键复现.py');exec(compile(repro_raw,repro.__file__,'exec'),repro.__dict__)
 ix=pathlib.Path(a.archive_index).resolve()if a.archive_index else R/'方案/系统维护/20261112-第12轮方法主干/段7/冷档案索引.json';rd=repro.Reader(R,ix);critical=['方案/课堂执行/正式课堂运行证据R5.json','方案/30天任务配置.json'];before={f:H(rd.read(f))for f in critical};manifest=json.loads(pathlib.Path(a.components).read_bytes());hb=rd.read(repro.TOOL);demand(H(hb)==manifest['currentHelperExpectedSHA256'],'current helper is not the reviewed v6 bytes')
 m=types.ModuleType('r17_current_helper');m.__file__=str(R/repro.TOOL);exec(compile(hb,m.__file__,'exec'),m.__dict__);m.ROOT=R
 checks={};replay_diffs={};current_results={}
 p=subprocess.run([sys.executable,'-I','-B',str(R/'手机仓库核验.py'),str(R)],cwd=R,capture_output=True,text=True)
 try:phone=json.loads(p.stdout)
 except ValueError:phone={'passed':False,'stderr':p.stderr[-3000:]}
 checks['phone']={'passed':p.returncode==0 and phone.get('passed')is True,'detail':phone}
 try:checks['frozen53']={'passed':True,'detail':m.demand_frozen_config()}
 except(BaseException)as e:checks['frozen53']={'passed':False,'error':str(e)}
 try:
  gate=m.load_gate_module();admission,current_results=m.replay(gate);baseline=json.loads(rd.read(a.baseline))['results'];keys=set(baseline)|set(current_results);replay_diffs={k:{'before':baseline.get(k),'after':current_results.get(k)}for k in sorted(keys)if k not in baseline or k not in current_results or baseline[k]!=current_results[k]};checks['currentAdmission']={'passed':admission.get('allowed')is True,'detail':admission};checks['strict3546']={'passed':len(baseline)==len(current_results)==3546 and not replay_diffs,'baselinePath':a.baseline,'baselineRawSHA256':H(rd.read(a.baseline)),'baselineCount':len(baseline),'currentCount':len(current_results),'differenceCount':len(replay_diffs),'comparison':'exact key set and each sorted error-list value ==, not merely preservation of previously allowed keys'}
 except(BaseException)as e:checks['strict3546']={'passed':False,'error':type(e).__name__+':'+str(e)}
 args=[sys.executable,'-I','-B',str(here/'一键复现.py'),'--root',str(R),'--components',str(pathlib.Path(a.components).resolve())]
 if a.archive_index:args+=['--archive-index',str(ix)]
 wrapper='import sys\nsys.argv='+repr(args[3:])+'\n__file__='+repr(str(here/'一键复现.py'))+'\nexec(compile('+repr(repro_raw)+','+repr(str(here/'一键复现.py'))+',"exec"),globals())'
 p=subprocess.run([sys.executable,'-I','-B','-c',wrapper],cwd=R,capture_output=True,text=True)
 try:components=json.loads(p.stdout)
 except ValueError:components={'passed':False,'stderr':p.stderr[-4000:],'stdout':p.stdout[-1000:]}
 checks['currentAndHistoricalComponents']={'passed':p.returncode==0 and components.get('passed')is True}
 # Optional only when a reviewed exact scanner has been added to the manifest.
 if manifest.get('studentScanner'):
  q=manifest['studentScanner'];script=rd.path(q['file']);demand(H(script.read_bytes())==q['sha256'],'unreviewed student scanner')
  with tempfile.TemporaryDirectory(prefix='r17-student-scan-')as td:
   argv=[x.replace('{ROOT}',str(R)).replace('{TEMP}',td)for x in q.get('argv',[])];p=subprocess.run([sys.executable,'-I','-B',str(script),*argv],cwd=R,capture_output=True,text=True);checks['studentScanner']={'passed':p.returncode==0,'stdout':p.stdout[-4000:],'stderr':p.stderr[-3000:]}
 elif not a.core_only:
  checks['studentScanner']={'passed':False,'reason':'最终实际R6出站/学生净题扫描组件尚未按精确SHA登记；core-only仅诊断，不冒完整验收。'}
 after={f:H((R/f).read_bytes())for f in critical};demand(before==after,'runtime/config changed during acceptance')
 report={'passed':all(c.get('passed')is True for c in checks.values()),'readOnly':True,'coreOnlyScope':a.core_only,'notFormalStartAuthorization':True,'checks':checks,'runtimeAndConfigUnchanged':after,'strictReplayDifferences':replay_diffs,'archiveIdentity':[{'originalPath':f,'rawSHA256':H(rd.unarchive(f)),'verified':True}for f in rd.archive],'boundary':'This entry reads actual current source/admission and exact replay. Historical construction errors remain visible in components.json. No phone/gate/core rule, lesson minute or learning record is written.'}
 writer.write('components.json',(json.dumps(components,ensure_ascii=False,indent=2)+'\n').encode());writer.write('current-replay.json',(json.dumps({'results':current_results},ensure_ascii=False,indent=2)+'\n').encode());writer.write('acceptance.json',(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode());writer.validate();writer.close();print(json.dumps({'passed':report['passed'],'out':str(writer.path),'checks':{k:v['passed']for k,v in checks.items()},'strict3546DifferenceCount':len(replay_diffs)},ensure_ascii=False));raise SystemExit(0 if report['passed']else 1)
if __name__=='__main__':main()
