import json,re,copy,subprocess
from pathlib import Path
ROOT=Path('/workspace/831');OUT=Path(__file__).parent;C=ROOT/'方案/系统维护/20261112-第12轮方法主干/待装入候选'
PATCH=[C/'method_a/patch.json',C/'method_b/patch.json',C/'pending/patch.fixed.json']
BASE='16be6d8e6d231e64e1f57a0b74caa2034140d11e';cache={};pairs={}
def load(f):
 if f not in cache:cache[f]=json.loads(subprocess.run(['git','show',BASE+':'+f],cwd=ROOT,check=True,capture_output=True).stdout.decode('utf-8-sig'))
 return cache[f]
def at(o,p):
 if not p:return o
 for k in p.strip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');o=o[int(k)] if isinstance(o,list) else o[k]
 return o
for pp in PATCH:
 for op in json.loads(pp.read_text())['ops']:
  f=op['file'];p=op['pointer'];parent,key=p.rsplit('/',1);a=at(load(f),parent);key=key.replace('~1','/').replace('~0','~')
  if op['op']=='rewrite':
   old=a[key];new=op['value']
   if isinstance(old,str) and isinstance(new,str):pairs[old]=new
  a[key]=op['value']
B=load('831-base-manifest.json');G=load('方案/课堂执行/R5当前升级准入.json')
binding=set(B['files'])|set(G['approvedSourceHashes'])
def propagate(o,path=()):
 if any('histor' in str(p).lower() for p in path):return
 if isinstance(o,dict):
  for k in o:
   v=o[k]
   if isinstance(v,str) and v in pairs:o[k]=pairs[v]
   else:propagate(v,path+(k,))
 elif isinstance(o,list):
  for i,v in enumerate(o):
   if isinstance(v,str) and v in pairs:o[i]=pairs[v]
   else:propagate(v,path+(str(i),))
for f in binding:
 if f.endswith('.json') and (ROOT/f).is_file() and not f.startswith(('方案/系统维护/','方案/会话交接/','学习记录/','手机课堂记录/')):
  try:propagate(load(f))
  except Exception:pass
courses=['W-M04-L01','W-M01-L06','W-M05-L02','W-M06-L04','W-M01-L05','W-M03-L04','W-M07-L02']
scopes={k for k,v in load('资料/教学备课/规范答卷逐问审定R3.json')['answers'].items() if v.get('courseId') in courses}
r=load('方案/课堂执行/已审课堂活动登记R5.json')
aids=set()
for a in r['activities']:
 if any(c in a['activityId'] for c in courses) or set(a.get('scopeIds',[]))&scopes or any(set(s.get('scopeIds',[]))&scopes for s in a.get('stages',[])):aids.add(a['activityId'])
def route_activities(o):
 if isinstance(o,dict):
  for k,v in o.items():
   if 'histor' in k.lower():continue
   if k in ('activityId','checkActivityId') and isinstance(v,str):aids.add(v)
   else:route_activities(v)
 elif isinstance(o,list):
  for v in o:route_activities(v)
for sr in r['scopeRoutes']:
 if sr['scopeId'] in scopes:route_activities(sr)
needle=re.compile(r'配方|平方差|平方上界|平方界|平方和|加权|AM.?GM|均值不等式|比较金额|柯西|Cauchy|不先|不必.*求导|不新增.*凸|首次.*平方|主法')
def leaves(o,p=''):
 if isinstance(o,dict):
  for k,v in o.items():
   if 'histor' not in k.lower():yield from leaves(v,p+'/'+k.replace('~','~0').replace('/','~1'))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from leaves(v,p+'/'+str(i))
 elif isinstance(o,str):yield p,o
hits=[];refs=[]
for m in r['materials']:
 if m['activityId'] not in aids or m.get('audience')!='teacher':continue
 for ref in m.get('sourceRefs',[]):
  f=ref.get('file');p=ref.get('jsonPointer','')
  if not f or not f.endswith('.json'):continue
  try:o=at(load(f),p)
  except Exception:continue
  refs.append({'material':m['materialId'],'activity':m['activityId'],'file':f,'pointer':p,'role':m.get('role')})
  for ptr,s in leaves(o,p):
   if needle.search(s):hits.append({'activity':m['activityId'],'material':m['materialId'],'file':f,'pointer':ptr,'text':s})
(OUT/'material_hits.json').write_text(json.dumps(hits,ensure_ascii=False,indent=1));(OUT/'refs.json').write_text(json.dumps(refs,ensure_ascii=False,indent=1))
print('courses',courses,'scopes',len(scopes),'activities',len(aids),'refs',len(refs),'hits',len(hits))
seen=set()
for i,h in enumerate(hits):
 k=(h['file'],h['pointer'])
 if k in seen:continue
 seen.add(k);print(i,h['activity'],h['file'],h['pointer'],h['text'][:230].replace('\n',' '))
