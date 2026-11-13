#!/usr/bin/env python3
"""Read-only four route snapshot audit; outputs scratch only."""
import json, pathlib, hashlib, collections, re, subprocess, argparse, os, stat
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

ap=argparse.ArgumentParser();ap.add_argument('--root',default='/workspace/831');ap.add_argument('--out',default='/workspace/scratch/r16/route_refs');args=ap.parse_args();R=pathlib.Path(args.root).resolve();writer=ExclusiveOutput(args.out,R);O=writer.path
FILES=['方案/课堂执行/182范围自适应复验执行.json','资料/教学备课/R5完整复验/155范围候选执行路由.json','资料/教学备课/R5完整复验/182范围执行路由.json','资料/教学备课/R5完整复验/分层复验任务与逐问路由.json']
REG='方案/课堂执行/已审课堂活动登记R5.json';HEX=re.compile('[0-9a-f]{64}\\Z')
def H(b):return hashlib.sha256(b).hexdigest()
def VH(v):return H(v.encode() if isinstance(v,str) else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def P(p):return '/'+ '/'.join(str(k).replace('~','~0').replace('/','~1') for k in p)
def hist(p):return any('histor' in str(z).lower() or z in ['authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs'] for z in p)
def walk(x,p=()):
 yield p,x
 if isinstance(x,dict):
  for k,v in x.items():yield from walk(v,p+(k,))
 elif isinstance(x,list):
  for i,v in enumerate(x):yield from walk(v,p+(i,))
def at(d,p):
 if p=='':return d
 if not p.startswith('/') or re.search('~[^01]|~$',p):raise ValueError('invalid RFC6901 pointer')
 for k in p[1:].split('/'):
  k=k.replace('~1','/').replace('~0','~');d=d[int(k)] if isinstance(d,list) else d[k]
 return d
cache={}
def source(f):
 if f not in cache:
  p=(R/f).resolve()
  if not p.is_relative_to(R):raise ValueError('outside root')
  b=p.read_bytes();cache[f]=(H(b), json.loads(b.decode('utf-8-sig')) if f.endswith('.json') else None)
 return cache[f]
report={'readOnly':True,'head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip(),'files':{},'metadataCopies':{}}
for f in FILES:
 b=(R/f).read_bytes();d=json.loads(b); refs=[];maps=[];unknown=[]
 for p,x in walk(d):
  if isinstance(x,dict) and isinstance(x.get('file',x.get('path')),str):
   file=x.get('file',x.get('path'));row={'at':P(p),'historical':hist(p),'file':file,'keys':list(x),'issues':[]}
   jp=x.get('jsonPointer');pp=x.get('pointer');aliases=[(k,x[k]) for k in ['jsonPointer','pointer'] if k in x]
   if any(not isinstance(v,str) for k,v in aliases):row['issues'].append('pointer-alias-type')
   if len(aliases)==2 and jp!=pp:row['issues'].append('pointer-alias-conflict')
   ptr=jp if isinstance(jp,str) else pp if isinstance(pp,str) else None;row['targetPointer']=ptr
   try:
    sh,obj=source(file);row['actualFileSHA256']=sh
    for key in ['sha256','fileSHA256','sha']:
     if key in x:
      row[key]=x[key]
      if x[key]!=sh:row['issues'].append(key+'-mismatch')
    if ptr is not None:
     v=at(obj,ptr);row['actualValueSHA256']=VH(v)
     if 'valueSHA256' in x:
      row['valueSHA256']=x['valueSHA256']
      if x['valueSHA256']!=VH(v):row['issues'].append('valueSHA256-mismatch')
    elif 'valueSHA256' in x:row['issues'].append('value-without-pointer')
   except Exception as e:row['issues'].append(type(e).__name__+': '+str(e))
   refs.append(row)
  if isinstance(x,dict):
   for k,v in x.items():
    if isinstance(k,str) and isinstance(v,str) and HEX.fullmatch(v):
     if '/' in k or k.endswith(('.json','.md')):
      row={'at':P(p+(k,)),'historical':hist(p+(k,)),'file':k,'sha256':v,'issues':[]}
      try:
       sh,_=source(k);row['actualFileSHA256']=sh
       if sh!=v:row['issues'].append('sha256-mismatch')
      except Exception as e:row['issues'].append(type(e).__name__+': '+str(e))
      maps.append(row)
     elif k not in ['sha256','sha','fileSHA256','valueSHA256']:
      unknown.append({'at':P(p+(k,)),'historical':hist(p+(k,)),'value':v})
 a=[x for x in refs if not x['historical']];hr=[x for x in refs if x['historical']]
 report['files'][f]={'sha256':H(b),'refs':refs,'hashMaps':maps,'unknownDigestScalars':unknown,'summary':{'refs':len(refs),'activeRefs':len(a),'historicalRefs':len(hr),'activeIssueRefs':sum(bool(x['issues']) for x in a),'activeIssues':dict(collections.Counter(z for x in a for z in x['issues'])),'hashMapEntries':len(maps),'hashMapIssues':sum(bool(x['issues']) for x in maps if not x['historical']),'unknownDigestScalars':len(unknown),'activeUnknownDigestScalars':sum(not x['historical'] for x in unknown),'pointerAliasUse':dict(collections.Counter('both' if 'pointer' in x['keys'] and 'jsonPointer'in x['keys'] else 'pointer' if 'pointer' in x['keys'] else 'jsonPointer' if 'jsonPointer'in x['keys'] else 'none' for x in a))}}
reg=json.loads((R/REG).read_text());byid={x['scopeId']:x for x in reg['scopeRoutes']}
views={FILES[0]: [('scopes','R5CurrentExecution'),('scopes','R6CurrentExecution'),('retention158','R5CurrentExecution')],FILES[1]:[('rows','currentExecution')],FILES[2]:[('scopeRoutes',None)],FILES[3]:[('all182ExecutionRows','currentExecution')]}
for f,patterns in views.items():
 d=json.loads((R/f).read_text());res=[]
 for container,field in patterns:
  for i,row in enumerate(d[container]):
   sid=row['scopeId'];x=row.get('currentExecution',row) if field is None else row.get(field)
   if x is None:continue
   target=byid[sid];diff=[]
   if isinstance(x,dict) and x.get('file')==REG:
    try:
     pointer=x.get('jsonPointer',x.get('pointer'));resolved=at(reg,pointer);assert resolved.get('scopeId')==sid;assert 'sha256'not in x or source(REG)[0]==x['sha256'];assert VH(resolved)==x['valueSHA256'];assert resolved==target
     continue
    except Exception as e:
     res.append({'at':P((container,i)+( (field,) if field else ())), 'scopeId':sid,'issues':['invalid-registry-ref: '+str(e)]});continue
   for k in ['originalFirst','completeBaseline','retentionEvents','mixedCompleteRetests','routeKind','outputKeys']:
    if x.get(k)!=target.get(k):
     if k in ['originalFirst','completeBaseline'] and isinstance(x.get(k),dict):
      fields=sorted(set(x[k])|set(target.get(k,{}) or {})); delta={z:{'copy':x[k].get(z),'registry':target[k].get(z)} for z in fields if x[k].get(z)!=target[k].get(z)}
     else:delta={'copy':x.get(k),'registry':target.get(k)}
     diff.append({'field':k,'differences':delta})
   if diff:res.append({'at':P((container,i)+( (field,) if field else ())), 'scopeId':sid,'differences':diff})
 report['metadataCopies'][f]={'checked':sum(1 for a,b in patterns for x in d[a] if b is None or b in x),'differingCopies':len(res),'differences':res}
eventIssues=[]
act={x['activityId']:x for x in reg['activities']}
layer=json.loads((R/FILES[3]).read_text())
for i,event in enumerate(layer['retainedFullBranchEvents']):
 for p,e in [(('retainedFullBranchEvents',i),event)]+[(('retainedFullBranchEvents',i,'feedbackActivities',j),f) for j,f in enumerate(event['feedbackActivities'])]:
  a=act.get(e['activityId'])
  if a is None or e.get('plannedDay')!=a.get('day') or e.get('minutes')!=a.get('minutes'):eventIssues.append({'at':P(p),'activityId':e['activityId'],'copyDay':e.get('plannedDay'),'registryDay':a.get('day') if a else None})
report['retainedEventMetadataIssues']=eventIssues
writer.write('audit-full.json',(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode())
summary={'head':report['head'],'files':{k:v['summary'] for k,v in report['files'].items()},'metadataCopies':{k:{a:v[a] for a in ['checked','differingCopies']} for k,v in report['metadataCopies'].items()},'retainedEventMetadataIssueCount':len(eventIssues)}
writer.write('audit-summary.json',(json.dumps(summary,ensure_ascii=False,indent=2)+'\n').encode());writer.validate();writer.close();print(json.dumps(summary,ensure_ascii=False,indent=2))
