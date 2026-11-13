"""Generate a leaf-CAS current-ref patch after content stabilizes; stdout JSON only. Does not mutate files.
Run after both fork files are installed; old construction, history, retired refs and student legacy17 refs remain intact.
"""
import argparse,pathlib,json,hashlib,copy,types
P='方案/系统维护/20261112-第12轮方法主干/';REG='方案/课堂执行/已审课堂活动登记R5.json';MAP='逐日正文精确来源与段落映射.json';NORM='资料/教学备课/规范答卷逐问审定R3.json';LOLD='方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json';LNEW='资料/教学备课/R12现行核答/保护卷后18范围完整保持.json';MOLD='资料/教学备课/微观补缺教学卡R3.json';MNEW='资料/教学备课/R12现行共同课/微观补缺教学卡.json';MIC='资料/教学备课/微观课程实施候选.json';HELPER_SHA='d32a8c7c689a746d713404571a8b694a6d6ef0e3029eb5cc1656d813c60975f3'
def H(b):return hashlib.sha256(b).hexdigest()
def VH(v):return H(v.encode()if isinstance(v,str)else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def at(x,p):
 if p in ('','/'):return x
 for k in p[1:].split('/'):
  k=k.replace('~1','/').replace('~0','~');x=x[int(k)]if isinstance(x,list)else x[k]
 return x
def hist(p):return any('histor'in str(k).lower()or'retired'in str(k).lower()or k in ['authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs']for k in p)
def esc(k):return str(k).replace('~','~0').replace('/','~1')
def walk(x,p=()):
 if hist(p):return
 yield p,x
 if isinstance(x,dict):
  for k,v in x.items():yield from walk(v,p+(k,))
 elif isinstance(x,list):
  for i,v in enumerate(x):yield from walk(v,p+(i,))
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',required=True);ap.add_argument('--micro-spec',required=True);ap.add_argument('--legacy-materials',required=True);a=ap.parse_args();R=pathlib.Path(a.root).resolve();hb=(R/(P+'工具/R12装入.py')).read_bytes();assert H(hb)==HELPER_SHA,'expected reviewed v6-v4 helper';m=types.ModuleType('current_helper');exec(compile(hb,str(R/(P+'工具/R12装入.py')),'exec'),m.__dict__);m.ROOT=R;m.demand_frozen_config();cache={};raws={};formats={};ops=[];leafcas=[];sources={};counts={}
 def load(f):
  if f not in cache:
   raw=(R/f).read_bytes();raws[f]=raw;cache[f],formats[f]=m.fmt_of(raw)
  return cache[f]
 def put(f,p,v):
  parent,key=p.rsplit('/',1);o=at(load(f),parent);key=key.replace('~1','/').replace('~0','~');key=int(key)if isinstance(o,list)else key;old=o[key]
  if old==v:return
  leafcas.append({'file':f,'pointer':p,'beforeValueSHA256':VH(old)});ops.append({'op':'set','file':f,'pointer':p,'value':copy.deepcopy(v)});o[key]=copy.deepcopy(v)
 reg=load(REG);lmap=json.loads(pathlib.Path(a.legacy_materials).read_bytes());teachers=[r for r in lmap if r['audience']=='teacher'];students=[r for r in lmap if r['audience']=='student'];assert len(teachers)==9 and len(students)==10
 newlegacy=load(LNEW);normsha=H((R/NORM).read_bytes());sources[NORM]=normsha;norm_updates=0
 for row in teachers:
  checks=at(newlegacy,row['pointer'])
  for j,c in enumerate(checks):
   ref=c['normativeRef'];assert ref['path']==NORM and ref['jsonPointer']=='/answers/'+c['scopeId'];old=ref['sourceSHA256'];put(LNEW,row['pointer']+f'/{j}/normativeRef/sourceSHA256',normsha);norm_updates+=old!=normsha
 lraw=m.dump(newlegacy,formats[LNEW]);lsha=H(lraw);micro=load(MNEW);msha=H(raws[MNEW]);sources[LNEW]=H(raws[LNEW]);sources[MNEW]=msha
 def newref(ref,target,doc,sha):
  v=copy.deepcopy(ref);v['file']=target
  if 'sha256'in v:v['sha256']=sha
  if 'valueSHA256'in v:v['valueSHA256']=VH(at(doc,v.get('jsonPointer',v.get('pointer',''))))
  return v
 material_migrations={};legacychanges=0
 for row in teachers:
  i=row['materialIndex'];j=row['refIndex'];mat=reg['materials'][i];assert mat['materialId']==row['materialId'] and mat['audience']=='teacher';ref=mat['sourceRefs'][j];assert ref['file']in [LOLD,LNEW] and ref['jsonPointer']==row['pointer'];p=f'/materials/{i}/sourceRefs/{j}';old=copy.deepcopy(ref);put(REG,p,newref(ref,LNEW,newlegacy,lsha));legacychanges+=old!=at(reg,p);material_migrations[mat['materialId']]=(LNEW,row['pointer'])
 for row in students:
  ref=reg['materials'][row['materialIndex']]['sourceRefs'][row['refIndex']];assert ref['file']==LOLD and ref['jsonPointer']==row['pointer'],'legacy student ref must remain original'
 ms=json.loads(pathlib.Path(a.micro_spec).read_bytes());assert ms['oldFile']==MOLD and ms['newFile']==MNEW and len(ms['rows'])==47
 microchanges=0
 for row in ms['rows']:
  p=row['registryJsonPointer'];ref=at(reg,p);assert not hist(tuple(p.split('/')));assert ref['file']in [MOLD,MNEW] and ref['jsonPointer']==row['newRefJSONPointer'];before=copy.deepcopy(ref);put(REG,p,newref(ref,MNEW,micro,msha));microchanges+=before!=at(reg,p)
  if p.startswith('/materials/'):
   mat=reg['materials'][int(p.split('/')[2])];material_migrations[mat['materialId']]=(MNEW,ref['jsonPointer'])
 # Only current actualDelivery locators in the micro implementation mirror are rewired, never general source evidence.
 actualdelivery=0
 for p,x in list(walk(load(MIC))):
  if 'actualDelivery'not in p or not isinstance(x,dict):continue
  f=x.get('file',x.get('path',x.get('sourceFile')));q=x.get('jsonPointer',x.get('pointer'))
  if f==MOLD and isinstance(q,str)and(q=='/cards/66'or q.startswith('/cards/66/')):
   base='/'+ '/'.join(esc(k)for k in p);key='file'if'file'in x else'path'if'path'in x else'sourceFile';put(MIC,base+'/'+key,MNEW)
   for k in ['sha256','sourceSHA256']:
    if k in x:put(MIC,base+'/'+k,msha)
   if 'valueSHA256'in x:put(MIC,base+'/valueSHA256',VH(at(micro,q)))
   actualdelivery+=1
 index=load(MAP);index_moves=0;index_values=0
 # Student display rows follow current registry sourceRefs in the original per-material order.
 grouped={}
 for i,r in enumerate(index['materialSources']):grouped.setdefault(r['materialId'],[]).append(i)
 student_targets={};count_errors=[]
 for mat in reg['materials']:
  if mat.get('audience')!='student'or mat['materialId']not in grouped:continue
  indices=grouped[mat['materialId']];refs=mat.get('sourceRefs',[])
  if len(indices)!=len(refs):count_errors.append({'materialId':mat['materialId'],'mapRows':indices,'currentRefCount':len(refs)})
  else:
   for i,r in zip(indices,refs):student_targets[i]=r
 if count_errors:raise SystemExit(json.dumps({'error':'student MAP/current source count mismatch; refusing to guess','rows':count_errors},ensure_ascii=False))
 student_moves=0
 for i,ref in enumerate(index['materialSources']):
  mid=ref.get('materialId');target=None
  if i in student_targets:
   sr=student_targets[i];target=sr['file'];q=sr.get('jsonPointer',sr.get('pointer',''));student_moves+=target!=ref['file']or q!=ref.get('jsonPointer',ref.get('pointer',''))
  elif mid in material_migrations:
   # A material may have failureReturn or framework refs; preserve this MAP row's own fine locator.
   q=ref.get('jsonPointer',ref.get('pointer',''));old_file=ref['file'];chosen=material_migrations[mid][0]
   target=chosen if old_file in [LOLD,LNEW,MOLD,MNEW]else old_file
  else:target=ref['file'];q=ref.get('jsonPointer',ref.get('pointer',''))
  if target==LNEW:doc=newlegacy;sh=lsha
  elif target==MNEW:doc=micro;sh=msha
  else:
   b=(R/target).read_bytes();doc=json.loads(b.decode('utf-8-sig'))if target.endswith('.json')else b.decode('utf-8-sig');sh=H(b)
   if target!=REG:sources[target]=sh
  if ref['file']!=target:put(MAP,f'/materialSources/{i}/file',target);index_moves+=1
  if ref.get('jsonPointer')!=q:put(MAP,f'/materialSources/{i}/jsonPointer',q)
  if 'sha256'in ref:put(MAP,f'/materialSources/{i}/sha256',sh)
  if 'sourceFileSHA256'in ref:put(MAP,f'/materialSources/{i}/sourceFileSHA256',sh)
  if 'sourceRef'in ref:
   inner=copy.deepcopy(ref['sourceRef']);inner['file']=target
   if i in student_targets:
    for pk in ['jsonPointer','pointer']:
     if pk in inner:inner[pk]=q
    if not any(pk in inner for pk in ['jsonPointer','pointer']):inner['jsonPointer']=q
   if 'sha256'in inner:inner['sha256']=sh
   if 'valueSHA256'in inner:inner['valueSHA256']=VH(at(doc,inner.get('jsonPointer',inner.get('pointer',q))))if isinstance(doc,(dict,list))else VH(doc)
   put(MAP,f'/materialSources/{i}/sourceRef',inner)

  if 'valueSHA256'in ref:
   nv=VH(at(doc,q))if isinstance(doc,(dict,list))else VH(doc);index_values+=ref['valueSHA256']!=nv;put(MAP,f'/materialSources/{i}/valueSHA256',nv)
 if 'sourceRegistrySHA256'in index:put(MAP,'/sourceRegistrySHA256',H(m.dump(reg,formats[REG])))
 put(MAP,'/status','materialSources当前file/pointer/来源指纹按实际登记定位；renderedSHA256、paragraphSHA256与dayParagraphs保原renderer生成时历史快照，不作当前发送权威。当前发送只按登记实际priority refs和sourceProjection；本次不重做30日正文。')

 teacher_bad=[]
 mats={x['materialId']:x for x in reg['materials']}
 for i,r in enumerate(index['materialSources']):
  if r['materialId']not in material_migrations or r['materialId']not in mats:continue
  mat=mats[r['materialId']]
  if mat.get('audience')=='student':continue
  actual={(x.get('file'),x.get('jsonPointer',x.get('pointer','')))for x in mat.get('sourceRefs',[])}
  if(r['file'],r.get('jsonPointer',r.get('pointer','')))not in actual:teacher_bad.append({'row':i,'materialId':r['materialId'],'file':r['file'],'pointer':r.get('jsonPointer')})
 if teacher_bad:raise SystemExit(json.dumps({'error':'migrated teacher MAP row not an actual main sourceRef; refusing side-channel locator','rows':teacher_bad},ensure_ascii=False))
 # Every staged old protected subtree must stay exact; all actual mutations are current reference/scalar bindings.
 for f,d in cache.items():m.demand_protected_unchanged(m.protected_frontiers(json.loads(raws[f])),m.protected_frontiers(d))
 result={'format':'831-r17-current-ref-leaf-cas-plan-v1','ops':ops,'leafCAS':leafcas,'sourceCAS':sources,'expectedHelperSHA256':HELPER_SHA,'counts':{'legacyTeacherRows':9,'legacyChanged':legacychanges,'legacyStudentRowsUnchanged':10,'newForkCurrentNormativeBindingsChanged':norm_updates,'microCurrentRows':47,'microChanged':microchanges,'actualDeliveryLocatorsChanged':actualdelivery,'materialSourceFileMoves':index_moves,'materialSourceValueRepairs':index_values,'studentCurrentRowsMoved':student_moves,'studentRowPairs':len(student_targets)},'note':'renderedSHA/paragraphSHA/dayParagraphs are untouched historical snapshots; no full daily renderer rerun. Root checks leafCAS/sourceCAS immediately before normal helper apply. Whole registry SHA intentionally not pinned; other lawful current-field edits can coexist. Generate after final source bodies stabilize. No runtime/config/minute/ID/historical value is modified.'};print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
