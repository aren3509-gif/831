import json,hashlib,subprocess
from pathlib import Path
ROOT=Path('/workspace/831'); D=Path('/workspace/scratch/r13')
base=json.loads((D/'invariants.json').read_text())
load=lambda p:json.loads((ROOT/p).read_text(encoding='utf-8-sig'))
sha=lambda p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
reg=load('方案/课堂执行/已审课堂活动登记R5.json')
activities=[(a['activityId'],a['day'],a.get('order'),a['minutes'],[(s['stageId'],s['kind'],s['minutes']) for s in a['stages']]) for a in reg['activities']]
checks={
 '运行账原字节不变':sha('方案/课堂执行/正式课堂运行证据R5.json')==base['runtime'],
 '30天配置原字节不变':sha('方案/30天任务配置.json')==base['config'],
 '学习记录所有文件原字节不变':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'学习记录').rglob('*') if p.is_file()}==base['learning'],
 '343活动日序阶段及分钟不变':json.loads(json.dumps(activities))==base['activities'],
 '418任务输出键不变':{t['taskId']:t.get('outputKeys') for t in reg['learningTasks']}==base['tasks'],
 '182原问425输出不变':{s['scopeId']:s['outputKeys'] for s in reg['scopeRoutes']}==base['scopes'],
 '登记镜像字节一致':(ROOT/'方案/课堂执行/已审课堂活动登记R5.json').read_bytes()==(ROOT/'资料/教学备课/R5完整复验/活动与子阶段登记.json').read_bytes(),
}
def ptr(o,p):
 for k in p.lstrip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');o=o[int(k)] if isinstance(o,list) else o[k]
 return o
old=json.loads((D/'protected-evidence.json').read_text());bad=[];count=0
for f,fields in old.items():
 cur=load(f)
 for p,value in fields.items():
  count+=1
  if ptr(cur,p)!=value:bad.append((f,p))
checks['原历史与旧审核字段不变']=not bad
keys={'studentPrompt','completeTask','givenConditions','scopeConditions','teacherAdoptedConditions','guidedPrompt'}
def prompts(o,path=()):
 out={}
 if isinstance(o,dict):
  for k,v in o.items():
   if 'histor' in k.lower():continue
   if k in keys:out['/'.join(map(str,path+(k,)))]=v
   else:out.update(prompts(v,path+(k,)))
 elif isinstance(o,list):
  for i,v in enumerate(o):out.update(prompts(v,path+(i,)))
 return out
files=subprocess.run(['git','diff','--name-only','-z',base['base']],cwd=ROOT,text=True,capture_output=True,check=True).stdout.split('\0')
qbad=[]
for f in files:
 if not f.endswith('.json') or f.startswith(('方案/系统维护/20261112-第12轮方法主干/段3/','方案/课堂执行/第12轮教师优先级/')):continue
 p=subprocess.run(['git','show',base['base']+':'+f],cwd=ROOT,capture_output=True)
 if p.returncode:continue
 try:a=json.loads(p.stdout.decode('utf-8-sig'));b=load(f)
 except ValueError:continue
 if prompts(a)!=prompts(b):qbad.append(f)
checks['原问题面及学生净题字段不变']=not qbad
report={'passed':all(checks.values()),'base':base['base'],'checks':checks,'historicalEvidenceFieldsChecked':count,'historyDifferences':bad,'promptDifferences':qbad,'runtimeSHA256':base['runtime'],'configurationSHA256':base['config'],'boundary':'只核本批不变项，不授个人学习效果、已封日、保持或成绩'}
(D/'preservation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False,indent=1));assert report['passed']
