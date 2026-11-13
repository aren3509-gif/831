exec(open('/workspace/scratch/r13/linkage/scan.py').read().split("(OUT/'material_hits.json')")[0])
import hashlib
I='资料/教学备课/教师全量训练任务索引.json';T='资料/教学备课/任务类型与条件选法R5.json'
patch=json.loads((OUT/'patch.json').read_text());before={f:copy.deepcopy(v) for f,v in cache.items()};newpairs={}
for o in patch['ops']:
 if o['op']=='md_replace':continue
 f=o['file'];p=o['pointer'];parent,key=p.rsplit('/',1);obj=at(load(f),parent);key=key.replace('~1','/').replace('~0','~');old=obj[key]
 if isinstance(old,str) and isinstance(o['value'],str) and len(old)>=40:newpairs[old]=o['value']
 obj[key]=o['value']
pairs.update(newpairs)
for f in binding:
 if f.endswith('.json') and not f.startswith(('方案/系统维护/','方案/会话交接/','学习记录/','手机课堂记录/')):
  try:propagate(load(f))
  except Exception:pass
bad=[];review=[]
ignorekeys=['authorLineChecks','sourceNormativeRefs','R2NormativeAnswerRefs','authorIssuesAndRepairs','R4Repair','mathPresentationRepair','sourceEvidence','reviewEvidence']
for ref in refs:
 o=at(load(ref['file']),ref['pointer'])
 for ptr,s in leaves(o,ref['pointer']):
  if not needle.search(s):continue
  if any('/'+k+'/' in ptr for k in ignorekeys):continue
  if any(w in s for w in ['验算','固定配方','配套','min','凹性','凸性','加权平均']):continue
  if re.search(r'配方|平方上界|AM.?GM|柯西|Cauchy|不另引导数',s):bad.append({'file':ref['file'],'pointer':ptr,'text':s})
assert not bad,bad
# Check exact routes that had different old text and can be missed by propagation.
assert at(load(I),'/members/59/framework/writtenAnswerOrder')==at(load(T),'/members/59/specificFramework/writtenAnswerOrder')
assert at(load('资料/教学备课/R5完整复验/规范显示修正/2023微观1保持核答.json'),'/teacherOnlyChecks/0/orderedSteps')==at(load(T),'/members/59/specificFramework/writtenAnswerOrder')
for j in [0,1]:
 sid=at(load('方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json'),f'/tasks/3/teacherOnlyChecks/{j}/scopeId')
 assert at(load('方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json'),f'/tasks/3/teacherOnlyChecks/{j}/answerMarkdown')==load('资料/教学备课/规范答卷逐问审定R3.json')['answers'][sid]['answerMarkdown']
for idx in [0,23,24]:
 entry=load('资料/教学备课/R5完整复验/原问学生规范核答精练R5.json')['entries'][idx]
 assert hashlib.sha256(entry['answerMarkdown'].encode()).hexdigest()==entry['answerSHA256']
# Our additions do not change student source, identity, timing, scope/output keys or original audit records.
def immutable(o,p=()):
 out={}
 if isinstance(o,dict):
  for k,v in o.items():
   if 'histor' in k.lower():continue
   if k in ['studentPrompt','originalCompleteTask','givenConditions','scopeConditions','scopeId','scopeIds','outputKey','outputKeys','stageId','minutes','actualResults','actualResult','actualEvidence','formalStarted','day','authorLineChecks','authorIssuesAndRepairs','sourceNormativeRefs','independentReview']:
    out[p+(k,)]=v
   else:out.update(immutable(v,p+(k,)))
 elif isinstance(o,list):
  for i,v in enumerate(o):out.update(immutable(v,p+(str(i),)))
 return out
for f in {x['file'] for x in patch['ops'] if x['file'].endswith('.json')}:
 assert immutable(before.get(f,{}))==immutable(load(f)),f
(OUT/'closure.json').write_text(json.dumps({'passed':True,'baseCommit':BASE,'ops':len(patch['ops']),'currentTeacherRefsChecked':len(refs),'relatedScopes':len(scopes),'unclassifiedOldMainMethodHits':bad,'immutableStudentAndEvidenceFieldsUnchanged':True,'sourceRepositoryWritten':False},ensure_ascii=False,indent=2)+'\n')
print((OUT/'closure.json').read_text())
