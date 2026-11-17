import sys, json, copy, hashlib
sys.argv=[sys.argv[0], sys.argv[1] if len(sys.argv)>1 else '.']
import load
from pathlib import Path
from datetime import datetime, timezone, timedelta
g,reg,run=load.load(Path(sys.argv[1]))
api=vars(g); rt=api['recovery']
orig_sha=hashlib.sha256(json.dumps(run,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
mats={}
for m in reg['materials']: mats.setdefault(m['stageId'],[]).append(m)
def owner(sid):
    for a in reg['activities']:
        for s in a['stages']:
            if s['stageId']==sid: return a['activityId']
def req(sid):
    ms=mats.get(sid,[]); m=[x for x in ms if x.get('contentType')=='teaching'] or ms
    return dict(activityId=owner(sid),stageId=sid,materialId=m[0]['materialId'],action='release',audience='student')
def check(r, sid):
    x=copy.deepcopy(r); x['upgradeFullyAdmitted']=True
    return api['check_request'](reg,x,req(sid))
def ts(minutes_ago): return (datetime.now(timezone.utc)-timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')
def open_session(r, msg, at):
    c=r['occupiedClock']
    review=dict(sourceConfigSHA256=reg.get('sourceConfigSHA256'),previousClosedSHA256=c['closedSHA256'],
        pendingWorkCarried=c['closeEvidence']['pendingWork'],sourceUserMessage=msg,liveMessageRef='测试-'+at,
        actualContinuationOpeningEvidence={'测试':True,'at':at},remainingScheduleReview={'测试':True})
    return api['continue_occupied_course_day'](reg,r,at,review)
results=[]
def T(name, ok, detail=''):
    results.append((name, bool(ok))); print(('通过 ' if ok else '失败 ')+name, detail)
# 1 open with 重启第1天
s1=open_session(run,'重启第1天',ts(40))
c=s1['occupiedClock']; h=s1['occupiedContinuationHistory']['1']
T('1 用“重启第1天”开续段', c['continuationSession']==1 and c['continuationLabel']=='第1天重启' and len(h)==1 and h[0]['restartPolicy']['choice']=='重启第1天')
# 2 re-teach completed explain stages
teach=['R5-FIRST:A1#TEACH','TOOL:T08.base:powers#CURRENT-COMPLETE#GOAL-1-TEACH','R5-FIRST:A2#ROUND#EXPLAIN','R5-FIRST:A3#ROUND#EXPLAIN','R5-FIRST:B1#ROUND#EXPLAIN','R5-FIRST:B2#ROUND#EXPLAIN']
errs={sid:check(s1,sid) for sid in teach[:5]}
T('2 重讲B2之前5个已完成讲解阶段放行', all(not e for e in errs.values()), {k[-25:]:v[:2] for k,v in errs.items() if v})
before={k:copy.deepcopy(s1.get(k)) for k in ('completedStages','startedStages','stageSpentNetMinutes','frozenDrafts','stageTimingEvidence')}
T('2b 检查不改运行账', all(s1.get(k)==v for k,v in before.items()))
# 3 B2 write blocked before 补核
e=check(s1,'R5-FIRST:B2#ROUND#EXPLAIN'); T('3a 补核前重讲B2讲解被拒（重启顺序先补核）', any('补核' in x for x in e), e[:1])
e=check(s1,'R5-FIRST:B2#ROUND#GUIDED-WRITE'); T('3 补核前请求B2跟写被拒', any('补核' in x for x in e), e[:1])
# 5 day 2 rejected
d2=[a for a in reg['activities'] if a.get('day')==2][0]; sid2=d2['stages'][0]['stageId']
e=check(s1,sid2); T('5 第2天活动被拒', bool(e), e[:1])
# 7 unsent original answer rejected
chk=[s['stageId'] for a in reg['activities'] if a['activityId']=='CHECK:index-2018-micro-1:early' for s in a['stages']]
e=check(s1,chk[0]) if chk else ['无']; T('7 未交稿的2018真题核答被拒', bool(e), e[:1])
# write stage of completed task not re-releasable (A1 write)
e=check(s1,'R5-FIRST:A1#WRITE'); T('7b 已完成写作阶段不按重讲放行', bool(e), e[:1])
# 6 close session 1 and open session 2
s1b=rt.observe_occupied_time(s1, ts(20), 'OBS:测试工作', 'work', {'测试':True})
cl=s1b['occupiedClock']; cl['closed']=True; cl['closeEvidence']={'actualEndEvidence':{'测试':True},'pendingWork':copy.deepcopy(s1['occupiedClock'].get('closeEvidence',{}).get('pendingWork') or run['occupiedClock']['closeEvidence']['pendingWork'])}
cl['closedSHA256']=rt.object_sha({k:v for k,v in cl.items() if k!='closedSHA256'})
h1=copy.deepcopy(s1b['occupiedContinuationHistory']['1'])
s2=open_session(s1b,'开始今天的课',ts(5))
c2=s2['occupiedClock']; h2=s2['occupiedContinuationHistory']['1']
T('6 封存后开第2个续段', c2['continuationSession']==2 and len(h2)==2 and h2[0]==h1[0] and h2[1]['clock']['closedSHA256']==cl['closedSHA256'])
e=api['recovery'].check_occupied_clock(s2, allow_overrun=True); T('6b 第2续段时钟链一致', not e, e[:1])
# 9-10 in session 2
errs2={sid:check(s2,sid) for sid in teach[:2]}
T('9a 第2续段仍可重讲', all(not e for e in errs2.values()), {k[-25:]:v[:2] for k,v in errs2.items() if v})
e=check(s2,'R5-FIRST:B2#ROUND#GUIDED-WRITE'); T('10 第2续段补核前B2仍被拒', any('补核' in x for x in e), e[:1])
# 补核 session validity in session 2
try:
    import importlib.util
    spec=importlib.util.spec_from_file_location('fb', Path(sys.argv[1])/'方案/课堂执行/第1天原稿补核答可信接线.py'); fb=importlib.util.module_from_spec(spec); spec.loader.exec_module(fb)
    fb.valid_session(api, s2); T('9b 第2续段补核开段条件成立', True)
except Exception as ex: T('9b 第2续段补核开段条件成立', False, str(ex)[:120])
# legacy message still accepted & label
s1x=open_session(run,'开始第1天',ts(40)); T('1b 旧口令也进入重启', s1x['occupiedClock']['continuationLabel']=='第1天重启')
# real runtime untouched
T('运行账原对象未被修改', hashlib.sha256(json.dumps(run,sort_keys=True,ensure_ascii=False).encode()).hexdigest()==orig_sha)
print(json.dumps({'passed':all(ok for _,ok in results),'results':results},ensure_ascii=False))
