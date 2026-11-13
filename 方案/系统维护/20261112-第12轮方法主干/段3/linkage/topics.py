exec(open('/workspace/scratch/r13/linkage/scan.py').read().split("(OUT/'material_hits.json')")[0])
need=re.compile(r'配方|平方差|平方上界|平方界|加权|AM.?GM|均值不等式|比较金额|柯西|Cauchy|不另引导数|不新增.*凸|不报凸')
h=[]
def topicwalk(o,p='',topic=None):
 if isinstance(o,dict):
  topic=next((o[k] for k in ['lessonId','courseId','scopeId','methodId'] if isinstance(o.get(k),str) and (o[k] in courses or o[k] in scopes or o[k] in ['ROUTE:'+c for c in courses])),topic)
  for k,v in o.items():
   if 'histor' in k.lower() or k in ['authorLineChecks','sourceNormativeRefs','R2NormativeAnswerRefs','reviewEvidence','sourceEvidence','originalSourceEvidence','approval','independentReview','R4Repair','authorIssuesAndRepairs','mathPresentationRepair']:continue
   yield from topicwalk(v,p+'/'+k.replace('~','~0').replace('/','~1'),topic)
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from topicwalk(v,p+'/'+str(i),topic)
 elif isinstance(o,str) and topic and need.search(o):yield p,topic,o
for f in sorted(binding):
 if not f.endswith('.json') or f.startswith(('方案/系统维护/','方案/会话交接/','学习记录/','手机课堂记录/')):continue
 try:d=load(f)
 except Exception:continue
 for p,t,s in topicwalk(d):h.append({'file':f,'pointer':p,'topic':t,'text':s})
(OUT/'topic_hits.json').write_text(json.dumps(h,ensure_ascii=False,indent=1));print(len(h))
for i,x in enumerate(h):
 if any(k in x['pointer'] for k in ['firstStroke','/goal','keyRelation','teacherLanguage','say','writtenAnswerOrder','teacherCriterion','summaryAfterExchange','currentTaskMainLine','currentMethodDecision','steps','actualTeaching','teacherKey','teacherAnswer','teacherFullAnswer']):
  if not '验算' in x['text']:print(i,x['file'],x['pointer'],x['text'][:210].replace('\n',' '))
