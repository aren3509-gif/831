"""从当前实际阶段重排日内次序与有价停点；只写本目录候选，不授学习完成。"""
from pathlib import Path
import copy,hashlib,json,sys
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf-8')
H=Path(__file__).resolve().parent;N=H.parent;B=H.parents[3];O=N/'联合候选'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
rp=O/'方案/课堂执行/已审课堂活动登记R5.json';reg=load(rp);dates=load(H/'三十日日期容量可行候选.json');fees=load(H/'逐阶段费用精确校准候选.json')
assert dates['sourceCostSHA256']==sha(H/'当前逐动作成本与容量账.json'),'日期解未绑定当前成本'
assert not fees['pendingStructuralCost'] and not fees['allActivityCostDifferences']
acts={a['activityId']:a for a in reg['activities']};stages={s['stageId']:(a,s) for a in reg['activities'] for s in a['stages']}
for x in fees['stageChanges']:
 s=stages[x['stageId']][1];assert s[x['field']] in (x['before'],x['after']);s[x['field']]=x['after']
for x in fees['removeStages']:
 a=acts[x['activityId']];z=[s for s in a['stages'] if s['stageId']==x['stageId']]
 if z:assert z[0]==x['before'];a['stages'].remove(z[0])
for x in fees['activityChanges']:
 a=acts[x['activityId']];assert a[x['field']] in (x['before'],x['after']);a[x['field']]=x['after']
stages={s['stageId']:(a,s) for a in reg['activities'] for s in a['stages']}
cfg=load(B/'方案/30天任务配置.json');old={a['id']:dict(a,oldDay=d['day'],oldOrder=i) for d in cfg['days'] for i,a in enumerate(d['activities'])}
assignment=dates['assignments'];assert set(acts)==set(assignment)==set(old)
for aid,a in acts.items():
 assert abs(a['minutes']-sum(s['minutes'] for s in a['stages']))<1e-7,(aid,a['minutes'],sum(s['minutes'] for s in a['stages']))
 a['day']=assignment[aid]
 for s in a['stages']:s['day']=a['day']
parent={aid:aid for aid in acts}
def find(a):
 while parent[a]!=a:parent[a]=parent[parent[a]];a=parent[a]
 return a
def union(a,b):
 a,b=find(a),find(b)
 if a!=b:parent[b]=a
for aid in acts:
 for prefix,wp in [('CHECK:','ORIGINAL:'),('SUPPLEMENT-CHECK:','SUPPLEMENT-ORIGINAL:')]:
  if aid.startswith(prefix):
   w=wp+aid[len(prefix):]
   if w in acts and assignment[w]==assignment[aid] and not w.startswith(('ORIGINAL:index-2019-','ORIGINAL:index-2023-')):union(w,aid)
union('TEACH:W-A01-L09','FULL:W-A01-L09');union('TOOL:T05.base:closed-candidates','TOOL:T11.base')
for g in reg['timedGroups']:
 for a in g['activityIds'][1:]:union(g['activityIds'][0],a)
blocks={}
for aid in acts:blocks.setdefault(find(aid),[]).append(aid)
owner={aid:k for k,ids in blocks.items() for aid in ids};pred={k:set() for k in blocks};edgeproof=[]
for aid,a in acts.items():
 for s in a['stages']:
  for p in s.get('prerequisites',[]):
   previous=p['stageId'];pa,ps=stages[previous];gap=p.get('minGapDays',0)
   assert assignment[aid]-pa['day']>=gap,(aid,previous,'日期前置未满足')
   if pa['activityId']!=aid:edgeproof.append(dict(fromStageId=previous,toStageId=s['stageId'],minGapDays=gap,actualDayGap=assignment[aid]-pa['day']))
   if pa['day']==a['day'] and owner[pa['activityId']]!=owner[aid]:pred[owner[aid]].add(owner[pa['activityId']])
def block_order(ids):
 result=[];done=set()
 while len(result)<len(ids):
  eligible=[]
  for aid in ids:
   if aid in done:continue
   deps={stages[p['stageId']][0]['activityId'] for s in acts[aid]['stages'] for p in s.get('prerequisites',[]) if stages[p['stageId']][0]['activityId'] in ids and stages[p['stageId']][0]['activityId']!=aid}
   if deps<=done:eligible.append(aid)
  assert eligible,('组内活动循环',ids)
  chosen=min(eligible,key=lambda aid:(old[aid]['oldDay'],old[aid]['oldOrder']));result.append(chosen);done.add(chosen)
 return result
paper_by_owner={owner[g['activityIds'][0]]:g for g in reg['timedGroups'] if g['groupId'].startswith('PAPER:')}
# 已逐题确认末期顺序；整卷先统一终稿、之后核答，不按分摊题号切钟。
daypriority={
 26:['CHECK:index-2019-micro-1','CHECK:index-2019-micro-2','CHECK:index-2019-micro-5','CHECK:index-2019-micro-3','CHECK:index-2019-micro-4','CHECK:index-2019-macro-1','CHECK:index-2019-macro-3','CHECK:index-2019-macro-4','CHECK:index-2019-macro-2','CHECK:index-2019-macro-5','ORIGINAL:index-2021-micro-4','ORIGINAL:index-2018-micro-4','ORIGINAL:index-2018-macro-5'],
 27:['ORIGINAL:index-2023-micro-1','CHECK:index-2023-micro-1','CHECK:index-2023-micro-2','CHECK:index-2023-micro-3','CHECK:index-2023-micro-4','CHECK:index-2023-macro-1','ORIGINAL:index-2024-macro-3'],
 28:['CHECK:index-2023-micro-5','CHECK:index-2023-macro-2','CHECK:index-2023-macro-3','CHECK:index-2023-macro-4','CHECK:index-2023-macro-5','MIX:C2:WRITE','ORIGINAL:index-2018-macro-3','ORIGINAL:index-2021-micro-3','ORIGINAL:index-2025-macro-1','R5-PAPER-KEEP-2019-micro-3','R5-PAPER-KEEP-2019-micro-2','R5-ACTION-MIX-03']}
plans=[];load_issues=[];ordered_activities=[];locations={}
def is_boundary(e):
 if e['kind'] in ('reserve','student-feedback-contingency','feedback-contingency'):return True
 if e['kind']=='paper-continuation':return True
 return any(t in e['kind'] for t in ('feedback','check','complete-original')) and not e['kind'].endswith('write')
for day in range(1,31):
 keys={k for k,ids in blocks.items() if assignment[ids[0]]==day};done=set();order=[]
 priority={owner[a]:i for i,a in enumerate(daypriority.get(day,[]))}
 while keys-done:
  ready=[k for k in keys-done if pred[k]<=done]
  assert ready,('日内块前置循环',day,keys-done,{k:pred[k]-done for k in keys-done})
  k=min(ready,key=lambda k:(0 if k in paper_by_owner else 1,priority.get(k,100),min((old[a]['oldDay'],old[a]['oldOrder']) for a in blocks[k])))
  done.add(k);order.append(k)
 seq=[];act_order=0
 for k in order:
  ids=block_order(blocks[k])
  for aid in ids:
   act_order+=1;acts[aid]['order']=act_order;ordered_activities.append(acts[aid])
   for s in acts[aid]['stages']:s['activityOrder']=act_order
  if k in paper_by_owner:
   g=paper_by_owner[k];g['day']=day;g['postTimedRestMinutes']=10
   allocations=[dict(stageId=s['stageId'],minutes=s['minutes']) for aid in ids for s in acts[aid]['stages']]
   assert set(ids)==set(g['activityIds']) and sum(x['minutes'] for x in allocations)==g['chargedTotalMinutes']
   seq.extend([dict(eventId=g['groupId']+':TIMED',kind='paper-timed',minutes=180,groupId=g['groupId'],costOwnerAllocations=allocations,groupChargeRepresentation='全组费用归属仅在此列一次；本段与续写金额合计等于全部原活动，非按题时间指令',atEnd='保存180分钟真实限时稿，各题实际最终稿及未完范围全部保存冻结之前无核答'),dict(eventId=f'REST:{day}:AFTER-TIMED',kind='necessary-rest',minutes=10,reason='180分钟连续卷后必要短休，计总占用，不计学习或暂停'),dict(eventId=g['groupId']+':CONTINUE',kind='paper-continuation',minutes=g['unpromptedContinuationReserveMinutes'],groupId=g['groupId'],atEnd='逐问定位同一整卷各题实际最终稿及未完范围并全部保存冻结；空白/半稿照实，不授正确或掌握')])
  else:
   for aid in ids:
    for s in acts[aid]['stages']:
     seq.append(dict(eventId=s['stageId'],stageId=s['stageId'],activityId=aid,kind=s['kind'],minutes=s['minutes'],scopeIds=s.get('scopeIds',[]),learningTaskIds=s.get('learningTaskIds',[]),sourceRefs=s.get('sourceRefs',[])))
 # 正常日以已完成小目标附近分3次短休；整卷日保180后10及其后完整目标后5。
 def insert_rest(pos,name,minutes,reason):seq.insert(pos,dict(eventId=f'REST:{day}:{name}',kind='necessary-rest',minutes=minutes,reason=reason))
 if day in (25,27):
  if day==25:pos=next(i for i,e in enumerate(seq) if e['kind']=='paper-continuation')+1
  else:
   target='CHECK:index-2023-micro-3#CURRENT-COMPLETE';pos=next(i for i,e in enumerate(seq) if e['eventId']==target)+1
  insert_rest(pos,'AFTER-COMPLETE-TARGET',5,'完成无提示续稿/当前已核题目标后短休，防长卷后连续核答疲劳')
 else:
  # 先列所有完整目标终点，再选最接近70/145/220学习分钟的三个不同停点。
  cum=0;candidates=[]
  for i,e in enumerate(seq):
   cum+=e['minutes']
   if is_boundary(e) and i<len(seq)-1:candidates.append((i+1,cum))
  selected=[]
  for target in (70,145,220):
   eligible=[(i,t) for i,t in candidates if i not in [x[0] for x in selected] and (not selected or t-selected[-1][1]>=40) and cum-t>=20]
   assert eligible,('没有完整目标短休位置',day,target)
   selected.append(min(eligible,key=lambda z:abs(z[1]-target)))
  explicit_stops={13:(0,'BRIDGE:GAP-GROWTH-M10Q2#TEACH'),23:(2,'ORIGINAL:index-2024-micro-5#CURRENT-COMPLETE'),24:(0,'ORIGINAL:index-2020-micro-2#CURRENT-COMPLETE')}
  if day in explicit_stops:
   number,anchor=explicit_stops[day];pos=next(i for i,e in enumerate(seq) if e['eventId']==anchor)+1
   selected[number]=(pos,sum(e['minutes'] for e in seq[:pos]))
  for no,(pos,t) in reversed(list(enumerate(selected,1))):
   reason='完整目标讲解已经结束，短休后发自足净题；不拆限时稿、不预授独立。' if day==13 and no==1 else '本题完整实际稿含未完范围已保存冻结，先休息再核答；不拆写稿、不提前放答案。' if day in (23,24) and no-1==explicit_stops[day][0] else '本轮产物已提交并核对后的必要短休；当前目标不在中途拆断'
   insert_rest(pos,str(no),5,reason)
 open_min=3 if day==1 else 1.25;close_min=2 if day==1 else .75
 extra=300-open_min-close_min-sum(e['minutes'] for e in seq);assert extra>=-1e-7,(day,extra)
 events=[dict(eventId=f'OPEN:{day}',kind='opening',minutes=open_min,action='确认上次真实断点与今日完整顺序；实际目标及遇阻返回均预先可见')]+seq
 if extra>0:events.append(dict(eventId=f'R5:DAY:{day:02d}:REPAIR',kind='repair-budget',minutes=extra,action='当天额外有价补讲、撤提示回做、核答、返回或课堂等待；须按真实断点审单分配，未发生不记已用'))
 events.append(dict(eventId=f'CLOSE:{day}',kind='closing',minutes=close_min,action='保存真实已交范围、未过输出、稿件/计时和下次起点；知识小结已在各次核答完成'))
 clock=0;since=0;max_run=0;reserves=[]
 for i,e in enumerate(events):
  e['occupiedMinuteRange']=[clock,clock+e['minutes']];clock+=e['minutes']
  if e['kind']=='necessary-rest':max_run=max(max_run,since);since=0
  else:since+=e['minutes']
  if e.get('stageId'):locations[e['stageId']]=(day,i,e['occupiedMinuteRange'])
  if e['kind'] in ('reserve','student-feedback-contingency','feedback-contingency') or 'FEEDBACK-RESERVE' in e['eventId']:
   reserves.append(dict(stageId=e['stageId'],activityId=e['activityId'],minutes=e['minutes'],minuteRange=e['occupiedMinuteRange'],allowedUse='原宿主本轮学生阅读/反馈/最早断点回补，已用不得重花；移给别处须真实后继和费用审单'))
 max_run=max(max_run,since);assert abs(clock-300)<1e-7
 if day not in (25,27) and max_run>100:load_issues.append(dict(day=day,issue='完整目标之间连续占用超过100，需人工移序/停点实核',longest=max_run))
 plans.append(dict(day=day,activities=[a['activityId'] for a in ordered_activities if a['day']==day],fixedMinutes=sum(acts[a]['minutes'] for a in acts if acts[a]['day']==day),openingMinutes=open_min+close_min,necessaryRestMinutes=15,repairReserveMinutes=extra,otherFlexMinutes=0,capacityMinutes=300,events=events,lessonFeedbackCapacity=reserves,longestUnbrokenOccupiedMinutes=max_run))
# 整卷所有费用归属stage只有在同一完整终稿事件结束才提供前置位置。
for day in plans:
 for e in day['events']:
  if e['kind']=='paper-continuation':
   g=next(g for g in reg['timedGroups'] if g['groupId']==e['groupId'])
   for aid in g['activityIds']:
    for s in acts[aid]['stages']:locations[s['stageId']]=(day['day'],day['events'].index(e),e['occupiedMinuteRange'])
violations=[]
for aid,a in acts.items():
 for s in a['stages']:
  for p in s.get('prerequisites',[]):
   l0=locations[p['stageId']];l1=locations[s['stageId']]
   if l1[0]-l0[0]<p.get('minGapDays',0) or (l0[0]==l1[0] and l0[2][1]>l1[2][0]):violations.append(dict(stageId=s['stageId'],prior=p['stageId'],priorLocation=l0,currentLocation=l1))
for g in reg['timedGroups']:
 g['day']=assignment[g['activityIds'][0]]
# 只更新计划位置，不借计划生成任何已做/正确/掌握事实。旧净时钟不再作为课堂指令。
for a in ordered_activities:
 ranges=[];relative=0
 for s in a['stages']:
  d,oi,span=locations[s['stageId']]
  s['occupiedMinuteRange']=span;s['relativeChargedMinuteRange']=[relative,relative+s['minutes']];relative+=s['minutes']
  s['timeBasis']='occupied-wall-clock-v1'
  for stale in ('netMinuteRange','relativeMinuteRange','absoluteDayPlacementPending'):s.pop(stale,None)
  ranges.append(span)
 a['occupiedMinuteRange']=[min(v[0] for v in ranges),max(v[1] for v in ranges)]
 a['timeBasis']='occupied-wall-clock-v1'
 for stale in ('netMinuteRange','absoluteDayPlacementPending'):a.pop(stale,None)
 if any(a['activityId'] in g['activityIds'] and g['groupId'].startswith('PAPER:') for g in reg['timedGroups']):
  a['occupiedPlacementMeaning']='此原问题费只是整卷内费用归属；统一180限时及全卷续做，不按题切计时。该位置表示完整终稿冻结事件。'
for m in reg['materials']:
 m['plannedDay']=acts[m['activityId']]['day']
for t in reg['learningTasks']:
 owner=t.get('costOwner',t.get('activityId'))
 if owner in acts:t['plannedDay']=acts[owner]['day']
 for e in t.get('executionEvents',[]):
  if e.get('activityId') in acts:e['plannedDay']=acts[e['activityId']]['day']
  if e.get('checkStageId') in stages:e['plannedCheckDay']=stages[e['checkStageId']][0]['day']
for r in reg['scopeRoutes']:
 for e in [r.get('originalFirst',{}),r.get('completeBaseline',{}),*r.get('retentionEvents',[]),*r.get('actionObservations',[])]:
  if e.get('writeStageId') in stages:e['plannedDay']=stages[e['writeStageId']][0]['day']
  elif e.get('activityId') in acts:e['plannedDay']=acts[e['activityId']]['day']
  if e.get('checkStageId') in stages:
   e['plannedCheckDay']=stages[e['checkStageId']][0]['day'];e['plannedCheckOccupiedEnd']=locations[e['checkStageId']][2][1]
  elif e.get('checkActivityId') in acts:e['plannedCheckDay']=acts[e['checkActivityId']]['day']
 for disposition in r.get('perOutputDisposition',[]):
  first=disposition.get('completeFirst')
  if first:
   first.update(activityId=r['originalFirst']['activityId'],writeStageId=r['originalFirst']['writeStageId'],
                freezeStageId=r['originalFirst']['freezeStageId'],freezeMilestoneId=r['originalFirst'].get('freezeMilestoneId',r['originalFirst']['freezeStageId']),
                feedbackStageId=r['originalFirst']['checkStageId'],checkActivityId=r['originalFirst']['checkActivityId'],
                plannedDay=r['originalFirst']['plannedDay'],plannedCheckDay=r['originalFirst']['plannedCheckDay'])
reg['activities']=ordered_activities;reg['occupiedDayPlans']=plans
out=dict(status='完整30日占用顺序候选，尚待真实负荷/补救/复验间隔最终独审与源冻结',sourceRegistrySHA256=sha(rp),sourceCostSHA256=sha(H/'当前逐动作成本与容量账.json'),sourceDateSHA256=sha(H/'三十日日期容量可行候选.json'),sourceFeeSHA256=sha(H/'逐阶段费用精确校准候选.json'),days=plans,totals=dict(fixed=sum(x['fixedMinutes'] for x in plans),opening=sum(x['openingMinutes'] for x in plans),rest=450,extra=sum(x['repairReserveMinutes'] for x in plans),occupied=9000),stagePrerequisiteViolations=violations,loadIssues=load_issues,formalSourceWritten=False)
dump(H/'三十日总占用顺序候选.json',out);dump(H/'日表候选/方案/课堂执行/已审课堂活动登记R5.json',reg)
md=['# 30日实际顺序与有价停点候选','', '全部为课前规划估时；不是实测、学习通过或正式开课批准。每日300包含必要休息和课堂等待，原稿未过照实保留。','']
for p in plans:
 md.extend([f'## 第{p["day"]}天',f'固定{p["fixedMinutes"]}；开收{p["openingMinutes"]}；休息15；额外补救/等待{p["repairReserveMinutes"]}；宿主内已付反馈容量{sum(x["minutes"] for x in p["lessonFeedbackCapacity"])}。',''])
 for e in p['events']:
  if e.get('activityId'):
   if not md[-1].endswith(e['activityId']):pass
  md.append(f'- {e["occupiedMinuteRange"][0]:g}—{e["occupiedMinuteRange"][1]:g}：{e["eventId"]}（{e["kind"]}）')
 md.append('')
(H/'三十日实际顺序与停点.md').write_text('\n'.join(md)+'\n',encoding='utf-8',newline='\n')
print(json.dumps(dict(days=30,totals=out['totals'],prerequisiteViolations=violations,loadIssues=load_issues,reserves=[dict(day=p['day'],extra=p['repairReserveMinutes'],hostReserve=sum(x['minutes'] for x in p['lessonFeedbackCapacity'])) for p in plans]),ensure_ascii=False))
