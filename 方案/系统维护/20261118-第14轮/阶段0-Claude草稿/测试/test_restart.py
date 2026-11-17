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
def open_review(r, msg, at, ref=None, evidence=None, msg_at=None):
    c=r['occupiedClock']
    return dict(sourceConfigSHA256=reg.get('sourceConfigSHA256'),previousClosedSHA256=c['closedSHA256'],
        pendingWorkCarried=c['closeEvidence']['pendingWork'],sourceUserMessage=msg,liveMessageRef=ref or '测试-'+at,
        userMessageAtUTC=msg_at or at,
        actualContinuationOpeningEvidence=evidence or {'测试':True,'at':at},remainingScheduleReview={'测试':True})
def open_session(r, msg, at, **kw):
    return api['continue_occupied_course_day'](reg,r,at,open_review(r,msg,at,**kw))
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

# ===== 第二轮（GPT非作者审查发现的问题）=====
def gr(r, msg_ago, at_ago, extra=10, ref='测试-继续'):
    c=r['occupiedClock']
    review=dict(continuationSession=c['continuationSession'],continuationStartedAtUTC=c['startedAtUTC'],
        previousClosedSHA256=c['continuationSourceClosedSHA256'],sourceUserMessage='继续',
        userMessageAtUTC=ts(msg_ago),liveMessageRef=ref,actualSourceInspection={'测试':True},extraOccupiedMinutes=extra)
    return api['grant_occupied_continuation_overtime'](reg,r,ts(at_ago),review)
# 11 续时10分钟、305分钟封存后再开第2续段
g1=open_session(run,'重启第1天',ts(330))
g1=rt.observe_occupied_time(g1, ts(28), 'OBS:测试-到300', 'work', {'测试':True})
g1=gr(g1, 27.5, 27)
g1=rt.observe_occupied_time(g1, ts(26), 'OBS:测试-续时内', 'work', {'测试':True})
occ=g1['occupiedClock']['occupiedMinutes']
# 原close_occupied_day的封存动作（日结回执外层需真实文件锁，测试副本按原函数体执行同样的观察+封存）
g1c=rt.observe_occupied_time(g1, ts(25), 'OBS:测试-封存', 'work', {'测试':True})
_c=g1c['occupiedClock']; _c['closed']=True
_c['closeEvidence']={'actualEndEvidence':{'测试':True},'pendingWork':copy.deepcopy(run['occupiedClock']['closeEvidence']['pendingWork'])}
_c['closedSHA256']=rt.object_sha({k:v for k,v in _c.items() if k!='closedSHA256'})
T('11a 续时内封存时钟一致', not rt.check_occupied_clock(g1c, allow_overrun=True), rt.check_occupied_clock(g1c, allow_overrun=True)[:1])
grant_before=copy.deepcopy(g1c['continuationOvertimeGrants'])
try:
    g2=open_session(g1c,'开始今天的课',ts(10)); ok=True; msg=''
except Exception as ex:
    ok=False; msg=str(ex)[:160]
T('11 续时后封存（%.1f分）再开第2续段'%(occ+1), ok and g2['occupiedClock']['continuationSession']==2, msg)
if ok:
    T('11b 第2续段时钟一致、前段授权不计入本段', not rt.check_occupied_clock(g2, allow_overrun=True) and rt.user_overtime_grant_minutes(g2)==0 and g2['continuationOvertimeGrants']==grant_before)
    g2=rt.observe_occupied_time(g2, ts(9), 'OBS:测试-第2段', 'work', {'测试':True})
    T('11c 第2续段可继续记时', not rt.check_occupied_clock(g2, allow_overrun=True))
    try:
        gr(g2, 8.5, 8, ref='测试-继续'); T('11d 前段的同条继续消息不能在第2续段再用', False)
    except Exception as ex: T('11d 前段的同条继续消息不能在第2续段再用', True, str(ex)[:60])
# 12 A1核答复习可发；待补核旧稿核答不能借复习提前发
e=check(s1,'R5-FIRST:A1#CHECK'); T('12 A1已核答的核答可复习重发', not e, e[:2])
for sid in ('R5-FIRST:A2#ROUND','TOOL:T08.base:powers#CURRENT-COMPLETE','R5-FIRST:B1#ROUND'):
    e=check(s1,sid); T('12b 待补核旧稿核答不能借复习发：'+sid[-22:], bool(e), e[:1])
# 13 发送登记：复习只追加记录
def dreq(sid, ref):
    q=req(sid); m=[x['materialId'] for x in mats[sid]]
    return dict(request=q, materialIds=[q['materialId']], deliveredMessageRef=ref, actualDeliveryEvidence={'测试':'发出'+sid})
rec=api['record_day1_restart_delivery']
keys=('completedStages','startedStages','stageSpentNetMinutes','stageTimingEvidence','frozenDrafts','historicalFeedbackBindings','exposureRecords','occupiedContinuationHistory')
snap={k:copy.deepcopy(s1.get(k)) for k in keys}
occ0=s1['occupiedClock']['occupiedMinutes']
d1=rec(reg, s1, ts(38), dreq('R5-FIRST:A1#TEACH','测试-发A1讲解'))
rows=d1.get('day1RestartReviewDeliveries',[])
T('13 重讲A1讲解只追加一条复习记录', len(rows)==1 and rows[0]['identity']=='丙型复习重讲' and rows[0]['continuationSession']==1 and rows[0]['stageId']=='R5-FIRST:A1#TEACH' and rows[0]['materialIds'] and rows[0]['observedAtUTC'] and rows[0]['recordSHA256']==rt.object_sha({k:v for k,v in rows[0].items() if k!='recordSHA256'}))
T('13b 旧完成、已耗、冻结稿、帮助、曝光逐项不变', all(d1.get(k)==v for k,v in snap.items()))
T('13c 重讲时间计入本续段时钟且时钟一致', d1['occupiedClock']['occupiedMinutes']>occ0 and not rt.check_occupied_clock(d1, allow_overrun=True))
try: rec(reg, d1, ts(38), dreq('R5-FIRST:A1#TEACH','测试-发A1讲解')); T('13d 同一发送不能重复登记', False)
except Exception as ex: T('13d 同一发送不能重复登记', True, str(ex)[:50])
d2=rec(reg, d1, ts(37), dreq('R5-FIRST:A1#CHECK','测试-发A1核答'))
T('14 A1核答复习重发登记', len(d2['day1RestartReviewDeliveries'])==2 and d2['day1RestartReviewDeliveries'][0]==rows[0] and all(d2.get(k)==v for k,v in snap.items()))
for sid in ('R5-FIRST:A2#ROUND','R5-FIRST:B2#ROUND#EXPLAIN','R5-FIRST:A1#WRITE'):
    try: rec(reg, d2, ts(36), dreq(sid,'测试-'+sid)); T('15 不该登记的被拒：'+sid[-20:], False)
    except Exception as ex: T('15 不该登记的被拒：'+sid[-20:], True, str(ex)[:70])
# 16 第2续段里重讲登记，续段编号为2
if ok:
    d3=rec(reg, g2, ts(7), dreq('TOOL:T08.base:powers#CURRENT-COMPLETE#GOAL-1-TEACH','测试-第2段发T08'))
    T('16 第2续段重讲登记续段编号为2', d3['day1RestartReviewDeliveries'][-1]['continuationSession']==2 and not rt.check_occupied_clock(d3, allow_overrun=True))
# 17 续段内首次讲完登记的机制（只为验证结构，临时绕过补核闸门，不代表课堂顺序）
outer=api['check_request']
first=[x['reference'] for x in run['occupiedClock']['closeEvidence']['pendingWork'] if x.get('reference')=='R5-FIRST:B3#TEACH']
if first:
    import types
    inner=[v for v in (getattr(outer,'__closure__',None) or []) ]
    api['check_request']=lambda R,X,Q: []
    try:
        f1=rec(reg, s1, ts(35), dreq('R5-FIRST:B3#TEACH','测试-首讲B3'))
        cs=f1['completedStages']['R5-FIRST:B3#TEACH']
        T('17 续段首次讲完按原完成结构登记且旧完成不变', cs['complete'] and cs['actualEvidence']['wiring']=='day1-continuation-trusted-delivery-v1' and all(f1['completedStages'][k]==v for k,v in s1['completedStages'].items()) and 'R5-FIRST:B3#TEACH' in f1['startedStages'] and not f1.get('day1RestartReviewDeliveries'))
    finally:
        api['check_request']=outer
e=check(s1,'R5-FIRST:B3#TEACH'); T('17b 正常闸门下补核前B3讲解被拒', bool(e), e[:1])

# ===== 第3版（GPT第2版审查发现的2项）=====
def rejected(fn):
    try: fn(); return False, ''
    except Exception as ex: return True, str(ex)[:70]
ok18,m=rejected(lambda: rec(reg, d1, ts(36.5), dreq('R5-FIRST:A1#TEACH','测试-发A1讲解')))
T('18 同一发送消息推迟登记时刻也不能再登记', ok18, m)
ok18b,m=rejected(lambda: rec(reg, d1, ts(36.5), dict(dreq('R5-FIRST:A1#TEACH','测试-发A1讲解'), actualDeliveryEvidence={'测试':'换说法'})))
T('18b 同一消息换发送依据也不能再登记', ok18b, m)
api['check_request']=lambda R,X,Q: []
try:
    f1=rec(reg, s1, ts(35), dreq('R5-FIRST:B3#TEACH','测试-首讲B3'))
    ok18c,m=rejected(lambda: rec(reg, f1, ts(34), dreq('R5-FIRST:B3#TEACH','测试-首讲B3')))
finally:
    api['check_request']=outer
T('18c 首次讲完的同一消息不能再记为复习', ok18c, m)
prev=g1c['occupiedContinuationHistory']['1'][-1]['continuationOpeningReview']
ok19,m=rejected(lambda: api['continue_occupied_course_day'](reg,g1c,ts(10),dict(open_review(g1c,'开始今天的课',ts(10)),liveMessageRef=prev['liveMessageRef'],actualContinuationOpeningEvidence=prev['actualContinuationOpeningEvidence'],userMessageAtUTC=prev['userMessageAtUTC'])))
T('19 沿用首段口令出处、开场证据和时间不能开第2续段', ok19, m)
ok19b,m=rejected(lambda: open_session(g1c,'开始今天的课',ts(10),ref=prev['liveMessageRef']))
T('19b 只沿用首段消息出处也不能开', ok19b, m)
ok19c,m=rejected(lambda: open_session(g1c,'开始今天的课',ts(10),evidence=prev['actualContinuationOpeningEvidence']))
T('19c 只沿用首段开场证据也不能开', ok19c, m)
ok19d,m=rejected(lambda: open_session(g1c,'开始今天的课',ts(10),msg_at=ts(26)))
T('19d 口令时间早于上一段结束不能开', ok19d, m)
ok19e,m=rejected(lambda: api['continue_occupied_course_day'](reg,g1c,ts(10),{k:v for k,v in open_review(g1c,'开始今天的课',ts(10)).items() if k!='userMessageAtUTC'}))
T('19e 缺口令时间不能开', ok19e, m)
ok19f,m=rejected(lambda: open_session(g1c,'开始今天的课',ts(10),ref='测试-继续'))
T('19f 用续时消息出处冒充开课口令不能开', ok19f, m)

# 20 第2续段打开后，第1续段补核里的续时观察仍按第1段自己的历史与授权核
if ok:
    src=g2['occupiedContinuationHistory']['1'][1]['clock']
    gobs=[o for o in src['observations'] if o.get('phase')=='other']
    try:
        view=fb.historical_clock_view(g2, src)
        T('20 前段补核的续时观察在第2续段仍可核', len(gobs)==1 and fb.feedback_phase_allowed(api, view, gobs[0]) is True and view['occupiedContinuationHistory']['1']==g2['occupiedContinuationHistory']['1'][:1])
    except Exception as ex:
        T('20 前段补核的续时观察在第2续段仍可核', False, str(ex)[:100])
    old_view=copy.deepcopy(g2); old_view['occupiedClock']=copy.deepcopy(src)
    bad,m=rejected(lambda: fb.feedback_phase_allowed(api, old_view, gobs[0]))
    T('20b 对照：不截历史的旧投影会报错（即本次修的问题）', bad, m)
    cur=fb.historical_clock_view(g2, g2['occupiedClock'])
    T('20c 当前续段的投影与运行账一致', cur['occupiedContinuationHistory']==g2['occupiedContinuationHistory'] and cur['continuationOvertimeGrants']==g2['continuationOvertimeGrants'])
# real runtime untouched
T('运行账原对象未被修改', hashlib.sha256(json.dumps(run,sort_keys=True,ensure_ascii=False).encode()).hexdigest()==orig_sha)
print(json.dumps({'passed':all(ok for _,ok in results),'results':results},ensure_ascii=False))
