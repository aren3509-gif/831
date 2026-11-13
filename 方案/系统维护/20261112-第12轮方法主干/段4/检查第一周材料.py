"""Read-only day 1–7 material bindings and negative release guards.

Outputs only to scratch. It never teaches, freezes, saves, owns, closes or advances
the actual classroom. Synthetic variants below are deep copies in memory.
"""
import argparse
import collections
import copy
import hashlib
import importlib.util
import json
import re
import tempfile
from pathlib import Path

ROOT = Path.cwd()
OUT = Path(tempfile.gettempdir()) / '831-week1-readiness'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
GATE = '方案/课堂执行/课堂准入核验R5.py'

def sha(b): return hashlib.sha256(b).hexdigest()
OBSERVED = {}
def readbytes(rel):
    p = ROOT / rel
    if not p.resolve().is_relative_to(ROOT):raise ValueError('path escape')
    raw = p.read_bytes(); digest = sha(raw)
    if rel in OBSERVED and OBSERVED[rel] != digest:
        raise RuntimeError('input changed during readonly check: ' + rel)
    OBSERVED[rel] = digest
    return raw
def load(rel): return json.loads(readbytes(rel).decode('utf-8-sig'))
def objsha(v):
    return sha(v.encode() if isinstance(v, str) else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def ptr(v, p):
    if not p:return v
    if not p.startswith('/'):raise ValueError('not JSON pointer')
    for part in p[1:].split('/'):
        part = part.replace('~1','/').replace('~0','~')
        v = v[int(part)] if isinstance(v,list) else v[part]
    return v
def module(rel,name):
    s=importlib.util.spec_from_file_location(name,ROOT/rel)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def main():
    global ROOT,OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path.cwd(),help='831 checkout, defaults to current directory')
    parser.add_argument('--out-dir',type=Path,default=OUT,help='external scratch output directory; must be outside checkout')
    args=parser.parse_args();ROOT=args.root.resolve();OUT=args.out_dir.resolve()
    if OUT.is_relative_to(ROOT):parser.error('--out-dir must be outside the source checkout')
    # Include the policy, plan and admission envelope used for this run in the
    # snapshot; these reads do not alter the live classroom.
    for rel in (GATE, '方案/课堂执行/补救槽运行R5-分轮增量.py',
                '方案/课堂执行/R5当前升级准入.json', '方案/30天任务配置.json',
                '831-base-manifest.json'):
        readbytes(rel)
    reg,run=load(REG),load(RUN)
    acts=[a for a in reg['activities'] if 1<=a['day']<=7]
    ids={a['activityId'] for a in acts}
    stages={s['stageId']:(a,s) for a in acts for s in a['stages']}
    mats=[m for m in reg['materials'] if m.get('activityId') in ids]
    tasks=[t for t in reg['learningTasks'] if t.get('plannedDay') in range(1,8)]
    routes=[r for r in reg['scopeRoutes'] if r.get('originalFirst',{}).get('plannedDay') in range(1,8)]
    structural = []
    expected = {'activities': 72, 'stages': 505, 'materials': 538,
                'teacherMaterials': 365, 'studentMaterials': 173, 'firstWriteScopes': 41}
    actual = dict(activities=len(acts), stages=sum(len(a['stages']) for a in acts),
                  materials=len(mats), teacherMaterials=sum(m.get('audience')=='teacher' for m in mats),
                  studentMaterials=sum(m.get('audience')=='student' for m in mats), firstWriteScopes=len(routes))
    for key,value in expected.items():
        if actual[key]!=value:structural.append(dict(check='expected-count',field=key,expected=value,actual=actual[key]))
    for kind,values in [('activities',[a['activityId'] for a in acts]),
                        ('stages',[s['stageId'] for a in acts for s in a['stages']]),
                        ('materials',[m['materialId'] for m in mats]),
                        ('firstWriteScopes',[r['scopeId'] for r in routes])]:
        duplicate=[k for k,n in collections.Counter(values).items() if n!=1]
        if duplicate:structural.append(dict(check='duplicate-id',kind=kind,ids=duplicate))
    for m in mats:
        loc=stages.get(m['stageId'])
        if not loc or loc[0]['activityId']!=m['activityId']:
            structural.append(dict(check='material-stage-owner',materialId=m['materialId'],stageId=m['stageId']))
    records=[];errors=[];cache={};data={};missing_value=[]
    def check(ref,kind,owner,day):
        item=dict(kind=kind,owner=owner,day=day,file=ref.get('file'),jsonPointer=ref.get('jsonPointer'))
        try:
            rel=ref['file']; p=ROOT/rel
            if not p.resolve().is_relative_to(ROOT):raise ValueError('path escape')
            if rel not in cache:
                raw=readbytes(rel);cache[rel]=sha(raw)
                data[rel]=json.loads(raw.decode('utf-8-sig'))
            item['actualFileSHA256']=cache[rel]
            if ref.get('sha256')!=cache[rel]:raise ValueError('file SHA mismatch')
            value=ptr(data[rel],ref.get('jsonPointer',''))
            item['actualValueSHA256']=objsha(value)
            if ref.get('valueSHA256'):
                if ref['valueSHA256']!=item['actualValueSHA256']:raise ValueError('value SHA mismatch')
            else:missing_value.append(item.copy())
            item['passed']=True
        except (KeyError,TypeError,ValueError,OSError,IndexError) as e:
            item.update(passed=False,error=str(e));errors.append(item.copy())
        records.append(item)
    for a in acts:
        for ref in a.get('sourceRefs',[]):check(ref,'activity',a['activityId'],a['day'])
        for s in a['stages']:
            for ref in s.get('sourceRefs',[]):check(ref,'stage',s['stageId'],a['day'])
    for m in mats:
        day=next(a['day'] for a in acts if a['activityId']==m['activityId'])
        for field in ('sourceRefs','teachingDeliverySourceRefs'):
            for ref in m.get(field,[]):check(ref,'material:'+field,m['materialId'],day)
    for t in tasks:
        for ref in t.get('sourceRefs',[]):check(ref,'task',t['taskId'],t['plannedDay'])
    for r in routes:
        for ref in r.get('currentSourceRefs',[]):check(ref,'scopeCurrentAnswer',r['scopeId'],r['originalFirst']['plannedDay'])

    # Test the actual release projection, not entire provenance containers. A
    # studentPackets container may include teacher-only provenance: only the
    # registered studentPrompt projection is released.
    forbidden={'teacherText','teacherAnswer','sourceAnswer','framework','normativeAnswerRefs','teacherOnlyChecks','methodFamilyAudit','currentTaskFamily','answerMarkdown','teacherCriterion'}
    leak=[];projection_rows=[];image_rows=[];guide_rows=[];projection_missing=[]
    def badkeys(v,p=''):
        out=[]
        if isinstance(v,dict):
            for k,x in v.items():
                if k in forbidden or 'histor' in k.lower():out.append(p+'/'+k)
                out+=badkeys(x,p+'/'+k)
        elif isinstance(v,list):
            for i,x in enumerate(v):out+=badkeys(x,p+'/'+str(i))
        return out
    def project(v,keys):
        if isinstance(v,list):return [project(x,keys) for x in v]
        if isinstance(v,dict):return {k:v[k] for k in keys if k in v}
        return v
    def texts(v):
        if isinstance(v,str):yield v
        elif isinstance(v,list):
            for x in v:yield from texts(x)
        elif isinstance(v,dict):
            for k,x in v.items():
                if not k.startswith(('R12Historical','historical','R6Historical','R8Historical')):yield from texts(x)
    for m in mats:
        for ref in m.get('sourceRefs',[])+m.get('teachingDeliverySourceRefs',[]):
            try:
                v=ptr(data[ref['file']],ref['jsonPointer'])
                proj=m.get('sourceProjection')
                if proj:
                    top=v if isinstance(v,list) else [v]
                    for index,z in enumerate(top):
                        absent=[k for k in proj if not isinstance(z,dict) or k not in z]
                        if absent:projection_missing.append(dict(materialId=m['materialId'],file=ref['file'],jsonPointer=ref['jsonPointer'],index=index,missing=absent))
                published=project(v,proj) if proj else v
                for txt in texts(published):
                    for asset in re.findall(r'!\[[^\]]*\]\(([^)]+)\)',txt):
                        physical=asset.removeprefix('D:/ChatGPT/831手册/带学系统/')
                        target=ROOT/physical
                        portable=not (re.match(r'^[a-zA-Z]:',asset) or Path(asset).is_absolute()) and target.resolve().is_relative_to(ROOT)
                        image_rows.append(dict(materialId=m['materialId'],audience=m['audience'],asset=asset,repositoryFile=physical,portable=portable,exists=target.is_file(),sha256=sha(readbytes(physical)) if portable and target.is_file() else None))
                if m.get('audience')!='student':continue
                bad=badkeys(published)
                row=dict(materialId=m['materialId'],file=ref['file'],jsonPointer=ref['jsonPointer'],sourceProjection=proj,forbiddenPublishedPaths=bad,publishedSHA256=objsha(published))
                projection_rows.append(row)
                if bad:leak.append(row)
            except (KeyError,TypeError,ValueError,OSError) as e:leak.append(dict(materialId=m['materialId'],error=str(e)))
        if m.get('contentType')!='netQuestion' or not m.get('directStudentRelease',False):
            # Conditional local tasks use their own registered recovery guard and
            # do not all set directStudentRelease; record rather than reject.
            pass
    answers=load('资料/教学备课/规范答卷逐问审定R3.json')['answers']
    for r in routes:
        guide=answers[r['scopeId']].get('R12ReadingGuide')
        guide_rows.append(dict(scopeId=r['scopeId'],day=r['originalFirst']['plannedDay'],hasGuide=isinstance(guide,dict) and bool(guide.get('asks')) and bool(guide.get('submitList')),guideSHA256=objsha(guide)))

    gate=module(GATE,'week1_readonly_gate')
    admission=gate.inspect_current()
    runview=copy.deepcopy(run)
    runview['upgradeFullyAdmitted']=admission['allowed']
    replay=[];exceptions=[];wrongday=[];answers=[];conditional=[]
    for m in mats:
        for audience in ('student','teacher'):
            req=dict(activityId=m['activityId'],stageId=m['stageId'],materialId=m['materialId'],audience=audience,action='release')
            try:reasons=gate.check_request(reg,copy.deepcopy(runview),req)
            except Exception as e:
                exceptions.append(dict(materialId=m['materialId'],audience=audience,error=repr(e)));continue
            replay.append(dict(materialId=m['materialId'],audience=audience,reasons=reasons,allowed=not reasons))
            day=next(a['day'] for a in acts if a['activityId']==m['activityId'])
            if day!=run['day']:
                wrongday.append(dict(materialId=m['materialId'],audience=audience,blocked=any('活动不在当前日' in x for x in reasons)))
            if audience=='student' and m.get('contentType')=='answer':
                answers.append(dict(materialId=m['materialId'],blockedByFrozenGuard=any(any(z in x for z in ('冻结','最终提交','原稿','核答','本次实际','本次稿','本轮','已冻结')) for x in reasons),reasons=reasons))
            if audience=='student' and m.get('conditionalRecoveryOnly'):
                conditional.append(dict(materialId=m['materialId'],blocked=bool(reasons),reasons=reasons))
    # Closed/day advance rejection is exercised on in-memory snapshots only.
    advance={}
    try:
        gate.recovery.advance_occupied_day(reg,copy.deepcopy(run),2,'2026-11-13T00:00:00+00:00',{})
        advance={'rejected':False}
    except (ValueError,KeyError,TypeError) as e:advance={'rejected':True,'reason':str(e)}
    receipt=gate.read_r11_day_receipt()
    perday=[]
    for day in range(1,8):
        aa=[a for a in acts if a['day']==day];ii={a['activityId'] for a in aa}
        perday.append(dict(day=day,activities=len(aa),stages=sum(len(a['stages']) for a in aa),materials=sum(m['activityId'] in ii for m in mats),sourceRefs=sum(r['day']==day for r in records),firstWriteScopes=sum(r['originalFirst']['plannedDay']==day for r in routes),firstWriteGuides=sum(r['day']==day and r['hasGuide'] for r in guide_rows)))
    result=dict(readOnly=True,scope='day1-7 actual classroom material references and negative guards; not personal timing/learning validation',registrySHA256=sha((ROOT/REG).read_bytes()),runtimeSHA256=sha((ROOT/RUN).read_bytes()),currentAdmission=admission,perDay=perday,counts=dict(activities=len(acts),stages=len(stages),materials=len(mats),firstWriteScopes=len(routes),checkedSourceRefs=len(records),uniqueSourceFiles=len(cache),refsWithoutValueSHA=len(missing_value)),bindingFailures=errors,sourceRefChecks=records,refsWithoutValueSHA=missing_value,projectionChecks=projection_rows,projectionFailures=leak,currentContextReplay=dict(requests=len(replay),allowed=[x for x in replay if x['allowed']],exceptions=exceptions,wrongDayGuardChecks=len(wrongday),wrongDayGuardFailures=[x for x in wrongday if not x['blocked']],teacherAnswerFrozenChecks=len(answers),teacherAnswerFrozenFailures=[x for x in answers if not x['blockedByFrozenGuard']],conditionalRecoveryChecks=conditional),cannotAdvanceUnclosedActualDay=advance,actualReceipt=receipt,limits=['Source binding exactness and publication projection only; no blanket mathematical content approval.','Current-context release results do not simulate valid later-day learner evidence.','Allowed current requests do not authorize teaching; live clock, real user continuation and prerequisites remain mandatory.','Missing valueSHA refs are verified by exact entire-file SHA plus pointer existence; actual value SHA recorded, not claimed existing seal.'])
    result['passed']=not(structural or projection_missing or errors or leak or exceptions or result['currentContextReplay']['wrongDayGuardFailures'] or result['currentContextReplay']['teacherAnswerFrozenFailures']) and advance['rejected']
    result['firstWriteGuideChecks']=guide_rows
    result['firstWriteMissingGuides']=[r for r in guide_rows if not r['hasGuide']]
    result['actualMaterialImageChecks']=image_rows
    result['actualMaterialImageFailures']=[r for r in image_rows if not r['portable'] or not r['exists']]
    result['passed']=result['passed'] and not result['firstWriteMissingGuides'] and not result['actualMaterialImageFailures'] and admission['allowed']
    result['structuralChecks']={'expected':expected,'actual':actual,'failures':structural}
    result['projectionMissingFields']=projection_missing
    result['currentContextReplay']['conditionalRecoveryFailures']=[x for x in conditional if not x['blocked']]
    drift=[]
    for rel,digest in OBSERVED.items():
        try:now=sha((ROOT/rel).read_bytes())
        except OSError:now=None
        if now!=digest:drift.append(dict(file=rel,before=digest,after=now))
    result['inputSnapshot']={'observedFiles':len(OBSERVED),'hashes':dict(sorted(OBSERVED.items())),'changesDuringCheck':drift}
    result['passed']=result['passed'] and not drift and not result['currentContextReplay']['conditionalRecoveryFailures']
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'week1-static-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('passed','registrySHA256','runtimeSHA256','perDay','counts')},ensure_ascii=False,indent=2))
    print('bindingFailures',len(errors),'projectionFailures',len(leak),'exceptions',len(exceptions),'allowedCurrent',len(result['currentContextReplay']['allowed']))
    if not result['passed']:raise SystemExit(1)

if __name__=='__main__':main()
