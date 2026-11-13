"""Read-only 831 publication-field inventory and semantic-review candidates.

No source edits or automatic pass decisions. All output must be outside --root.
Respect sourceProjection and exact teaching/answerDeliverySourceRefs precedence;
include explicit frameworkAfterFeedbackSourceRefs only in their after-feedback channel; never
scan an entire teacher object as learner prose merely because it is referenced.
"""
import argparse, hashlib, json, re
from collections import Counter
from pathlib import Path

STUDENT_KEYS={'studentPrompt','studentPromptForDelivery','netQuestion','givenConditions','scopeConditions','completeTask','context','currentGuidedTask','currentTask','text','question','questions','blocks','prompt','studentTask','studentInstructions','actualGuidedTask','cleanTask'}
TEACHER_KEYS={'teacherText','actualTeachingText','teacherLanguage','say','teacherAnswer','teacherKey','teacherAnswerForFeedback','answerMarkdown','answerText','teacherAfterAnswerSummary','summaryAfterExchange','afterFeedbackFramework','frameworkAndSummary','feedbackFrameworkAndSummary','framework','courseMainLine','writtenAnswerOrder','mustDeliverInThisScope','necessaryWrittenActions','concreteAnswerOrder','fullExamAnswer','completeAnswer','currentSufficientCounterexample','requiredProducts','referenceAnswer','content','payload','blocks','text','explanation','workedAnswer','normativeAnswer','summary','orderedSteps','asks','termsInThisQuestion','term','meaning','submitList','commonMisreadings','teacherAfterAnswerIllustration'}
META_KEYS={'source','sourceRefs','studentContextSourceRefs','sourceNormativeRefs','R2NormativeAnswerRefs','reviewEvidence','reviewState','methodFamilyAudit','authorLineChecks','teacherOnlyDeliveryNote','identity','evidenceLimit','returnIfBlocked','releaseGate','releasePolicy','protection','sourceId','scopeId','scopeIds','outputKeys','outputs','orderedActions','conditionChangeInProtectedOriginal','sameOriginalRecoveryClaim','farTransferClaim','beforeFirstUseTeacherReference','teacherReferenceSource','teacherReferenceActualAnswer','sourceQuestionId','taskId','activityId','stageId','materialId','id','type','role','audience','sourceFile','sourceLessonPointer','generationStatus','bindingState','minutes','plannedDay','valueHashEncoding','sha256','valueSHA256'}
META_KEYS.update({'originalSourceEvidence','authorIssuesAndRepairs','adoptedDomainAndSourceBoundaries','frameworkAfterFeedbackSourceRefs','R4Repair','normativeRef','ownOutputKeys','branchIds','teacherSources','outputChecks','repairActions','allScopes','originalPromptEvidence','sourceMarkedPoints','patchScope','allOutputReviewChecklist','outputCriteria','R12MethodChange','abilityGoalRouteIds','R10CurrentReviewBoundary','controllerRepairs','controllerRepair','mathPresentationRepair','currentExecutionReferences','figureSources','delivery','timeAccounting','teacherImageRef','teacherImageRefs','release','studentFacingOnlyAfterCheck'})
MATH=re.compile(r'\\\(.*?\\\)|\\\[.*?\\\]|\$\$.*?\$\$|(?<!\$)\$(?!\$).*?(?<!\$)\$(?!\$)',re.S)
IMAGE=re.compile(r'!\[[^\]]*\]\(([^)]*)\)')
UNICODE=re.compile(r'[\u2070-\u209f\u1d2c-\u1d6a¹²³]')
NAKED=re.compile(r'√|\bsqrt\s*\(|\bexp\s*\(|[A-Za-zα-ωΑ-Ω][A-Za-z0-9_α-ωΑ-Ω]*(?:\^\{?[-+A-Za-z0-9α-ωΑ-Ω]|\s*[=<>≥≤∈]\s*[-+A-Za-z0-9α-ωΑ-Ω])|[α-ωΑ-Ω][0-9]')
BACKEND=re.compile(r'当前登记|原登记|已登记|写冻核|输出键|准入|sourceRefs|R12Historical|计划分钟|实际时钟|收费外|不预写|不预造|CID|task/attempt|snapshot|备课|教师用|核稿要点|本宿主|冻结版本|原稿hash|已审|sourceSHA|不授[^。\n]{0,25}(?:独立|保持|迁移)|不冒[^。\n]{0,25}(?:独立|未见)|讲清后[^。\n]{0,15}(?:发|发送)')
LOCAL=re.compile(r'(?:[A-Za-z]:[/\\]|file://|/workspace/|/tmp/)')
BARE_IMAGE=re.compile(r'(?:资料|方案)/[^\s)）]+\.(?:png|jpe?g|svg|webp)',re.I)
HINT=re.compile(r'得分要点|评分要点|阅卷提示(?!（非官方，不写入答卷）)')

def sha(b):return hashlib.sha256(b).hexdigest()
def vsha(x):return sha((x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))).encode())
def esc(k):return str(k).replace('~','~0').replace('/','~1')
def at(x,p):
    for k in p.split('/')[1:] if p else []:
        k=k.replace('~1','/').replace('~0','~');x=x[int(k)] if isinstance(x,list) else x[k]
    return x

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',required=True);ap.add_argument('--out',required=True);ap.add_argument('--days',default='1:30');args=ap.parse_args()
    root=Path(args.root).resolve();out=Path(args.out).resolve()
    if out==root or out.is_relative_to(root):raise SystemExit('Output must be outside repository root')
    lo,hi=[int(v) for v in args.days.split(':')];assert 1<=lo<=hi<=30
    reg=json.loads((root/'方案/课堂执行/已审课堂活动登记R5.json').read_text());days={a['activityId']:a['day'] for a in reg['activities']}
    cfg=json.loads((root/'方案/30天任务配置.json').read_text());frozen={u['sourceRef']['file'] for u in cfg['R5NecessaryUnits']}
    cache={};fields={};excluded=[];unknown=[];errors=[];projection_resolutions=[]
    def load(f):
        if f not in cache:
            blob=(root/f).read_bytes();cache[f]=(json.loads(blob.decode('utf-8-sig')),sha(blob))
        return cache[f]
    def collect(x,p,m,f,refsha,selected=False):
        if isinstance(x,str):
            if selected:
                key=(f,p);row=fields.setdefault(key,{'file':f,'pointer':p,'sourceSHA256':refsha,'valueSHA256':vsha(x),'text':x,'sourceClass':'frozen-construction' if f in frozen else ('original-question-index' if '教师全量训练任务索引' in f or '题库' in f else 'current-source'),'materials':[]})
                ident={k:m.get(k) for k in ['materialId','activityId','stageId','audience','role','requiresFrozenDraft','requiresAllFrozenDrafts']};ident['day']=days[m['activityId']];ident['sourceProjection']=m.get('sourceProjection');ident['explicitTeachingDeliveryRefs']=bool(m.get('teachingDeliverySourceRefs'));ident['explicitAnswerDeliveryRefs']=bool(m.get('answerDeliverySourceRefs'));ident['publicationChannel']=m.get('_publicationChannel','primary')
                if ident not in row['materials']:row['materials'].append(ident)
            return
        if isinstance(x,list):
            for i,v in enumerate(x):collect(v,p+'/'+str(i),m,f,refsha,selected)
            return
        if not isinstance(x,dict):return
        if x.get('sendToStudent') is False:
            excluded.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'explicit sendToStudent=false；保教师可读，不当学生正文扫描'});return
        keys=STUDENT_KEYS if m['audience']=='student' else TEACHER_KEYS
        for k,v in x.items():
            q=p+'/'+esc(k)
            if isinstance(v,dict) and v.get('sendToStudent') is False:
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':q,'sourceSHA256':refsha,'valueSHA256':vsha(v),'reason':'explicit private child value sendToStudent=false; exact value sealed, not an arbitrary unknown exclusion'});continue
            if 'histor' in k.lower() or k in META_KEYS or (m['audience']=='teacher' and k in {'givenConditions','scopeConditions'}):
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':q,'reason':'history-or-teacher-metadata'});continue
            if k=='R12ReadingGuide' and not (m.get('requiresFrozenDraft') or m.get('requiresAllFrozenDrafts')):
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':q,'reason':'pre-freeze teacher reading guide'});continue
            if k in keys or (k=='R12ReadingGuide' and m.get('audience')=='teacher'):
                collect(v,q,m,f,refsha,True)
            elif isinstance(v,(dict,list)):
                # Unknown containers are reported rather than automatically
                # treating all their teacher metadata as published prose.
                unknown.append({'materialId':m['materialId'],'file':f,'pointer':q,'keys':list(v)[:12] if isinstance(v,dict) else None,'reason':'unknown container; needs projection/schema review'})
    def project(x,p,selectors,m,f,s):
        if isinstance(x,list):
            for i,v in enumerate(x):project(v,p+'/'+str(i),selectors,m,f,s)
        elif isinstance(x,dict):
            missing=[key for key in selectors if key not in x]
            present=[key for key in selectors if key in x]
            if not missing:
                for key in selectors:collect(x[key],p+'/'+esc(key),m,f,s,True)
            elif not present and isinstance(x.get('studentPromptForDelivery'),str) and 'studentPromptForDelivery' in x.get('sendRule',''):
                collect(x['studentPromptForDelivery'],p+'/studentPromptForDelivery',m,f,s,True)
                projection_resolutions.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'explicit source sendRule selects studentPromptForDelivery; raw conditions/questions not sent','projection':selectors})
            else:
                errors.append({'materialId':m['materialId'],'file':f,'pointer':p,'error':'sourceProjection missing declared keys; fail closed without partial collection','projection':selectors,'presentKeys':present,'missingKeys':missing})
        elif isinstance(x,str):
            collect(x,p,m,f,s,True)
            projection_resolutions.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'direct string pointer is already a selected publication leaf','projection':selectors})
        else:errors.append({'materialId':m['materialId'],'file':f,'pointer':p,'error':'sourceProjection applied to unsupported scalar','projection':selectors})
    count=0
    for m in reg['materials']:
        if not lo<=days.get(m.get('activityId'),0)<=hi:continue
        count+=1;role=m.get('role','')
        if m.get('audience')=='teacher' and (any(t in role for t in ['locate','inspect','freeze','response']) or role=='prior-draft-summary'):
            excluded.append({'materialId':m['materialId'],'reason':'teacher administration/diagnostic role, not outgoing lesson body','role':role});continue
        kind=m.get('contentType')
        if kind=='teaching':refs=m.get('teachingDeliverySourceRefs',m.get('sourceRefs',[]))
        elif kind=='answer':refs=m.get('answerDeliverySourceRefs',m.get('sourceRefs',[]))
        else:refs=m.get('sourceRefs',[])
        selected_refs=[(ref,'primary:'+kind if kind else 'primary') for ref in refs]
        selected_refs += [(ref,'after-feedback-framework') for ref in m.get('frameworkAfterFeedbackSourceRefs',[])]
        for ref,channel in selected_refs:
            m=dict(m,_publicationChannel=channel)
            f=ref.get('file','');p=ref.get('jsonPointer','')
            if not f.endswith('.json'):continue
            try:obj,s=load(f);x=at(obj,p)
            except Exception as ex:errors.append({'materialId':m['materialId'],'file':f,'pointer':p,'error':type(ex).__name__+': '+str(ex)});continue
            if 'teacherOnlyDeliveryNote' in p:
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'private-note reference remains teacher-readable'});continue
            if m.get('audience')=='teacher' and f.endswith('教师全量训练任务索引.json') and isinstance(x,dict):
                # This object is the teacher's whole indexed question record.
                # Only its explicitly outgoing framework is prose; dozens of
                # provenance/transaction/current-route fields are not a lesson.
                if isinstance(x.get('framework'),dict):collect(x['framework'],p+'/framework',m,f,s,True)
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'teacher indexed-record provenance; question conditions are scanned through student sourceProjection, framework separately'})
                continue
            if m.get('audience')=='teacher' and isinstance(x,dict) and 'executionRegistry' in x and 'currentStageIds' in x:
                excluded.append({'materialId':m['materialId'],'file':f,'pointer':p,'reason':'activity locating/budget/answer-delivery registry object; actual answer refs are separate'})
                continue
            if m.get('sourceProjection'):project(x,p,m['sourceProjection'],m,f,s)
            else:collect(x,p,m,f,s,True)

    findings=[]
    def hit(row,kind,match,region='prose'):
        pos=match.start();text=row['text'];findings.append({'file':row['file'],'pointer':row['pointer'],'sourceSHA256':row['sourceSHA256'],'valueSHA256':row['valueSHA256'],'sourceClass':row['sourceClass'],'materials':row['materials'],'kind':kind,'token':match.group(),'context':text[max(0,pos-70):pos+100],'region':region,'status':'requires-semantic-review','automaticApproval':False})
    for row in fields.values():
        text=row['text'];blank=list(text)
        for im in IMAGE.finditer(text):
            if LOCAL.search(im.group(1)):hit(row,'absolute-local-image-path',im)
            blank[im.start():im.end()]=' '*len(im.group())
        without_images=''.join(blank)
        for mm in MATH.finditer(without_images):
            for sm in re.finditer('/',mm.group()):
                # Locate the exact original offset for useful context.
                found=re.compile('/').search(text,mm.start()+sm.start());hit(row,'slash-in-math-needs-division-vs-list-review',found,'math')
            blank[mm.start():mm.end()]=' '*len(mm.group())
        prose=''.join(blank)
        for pattern,kind in [(UNICODE,'unicode-super-or-subscript'),(NAKED,'naked-math-or-formula'),(BACKEND,'possible-backstage-sentence'),(LOCAL,'absolute-local-path'),(BARE_IMAGE,'bare-relative-image-path'),(HINT,'review-hint-marker-needs-student-answer-separation')]:
            target=text if pattern is UNICODE else prose
            for match in pattern.finditer(target):hit(row,kind,match)
        for match in re.finditer('/',prose):hit(row,'slash-in-prose-needs-division-unit-or-list-review',match)
    out.mkdir(parents=True,exist_ok=True)
    (out/'published-fields.json').write_text(json.dumps(list(fields.values()),ensure_ascii=False,indent=2)+'\n')
    (out/'findings.json').write_text(json.dumps(findings,ensure_ascii=False,indent=2)+'\n')
    (out/'excluded-metadata.json').write_text(json.dumps(excluded,ensure_ascii=False,indent=2)+'\n')
    (out/'unknown-containers.json').write_text(json.dumps(unknown,ensure_ascii=False,indent=2)+'\n')
    (out/'extraction-errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2)+'\n')
    (out/'projection-resolutions.json').write_text(json.dumps(projection_resolutions,ensure_ascii=False,indent=2)+'\n')
    summary={'status':'read-only extraction and candidates, NOT content approval','days':[lo,hi],'materialsVisited':count,'publishedFields':len(fields),'sourceFilesLoaded':len(cache),'findings':len(findings),'findingKinds':dict(Counter(f['kind'] for f in findings)),'unknownContainers':len(unknown),'extractionErrors':len(errors),'privateMetadataEntriesExcluded':len(excluded),'explicitProjectionResolutions':len(projection_resolutions),'sourceProjectionPolicy':'exact declared property selection; direct scalar already selected; explicit sendRule field preferred over raw source record','teacherPolicy':'match R6 material_refs exact contentType precedence: teachingDeliverySourceRefs/answerDeliverySourceRefs with key-existence semantics; otherwise sourceRefs; separately include explicit frameworkAfterFeedbackSourceRefs as after-feedback-only channel; collect recognized outgoing fields; exclude private notes/history/teacher admin roles','limits':['Every hit needs semantic review; slash is never automatically a quotient.','Unknown containers and projection errors must be resolved before claiming all outgoing fields covered.','Raw original/frozen source findings require a current display projection/copy; never edit the original source just to make this scan clear.','Metadata exclusion is not proof that a custom sender obeys it; actual outgoing renderer/MD must be read back separately.'],'scannerSHA256':sha(Path(__file__).read_bytes())}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');print(json.dumps(summary,ensure_ascii=False,indent=2))
    if errors:raise SystemExit(2)

if __name__=='__main__':main()
