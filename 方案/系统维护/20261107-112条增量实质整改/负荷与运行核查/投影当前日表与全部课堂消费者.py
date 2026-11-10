"""仅从已合内容的真实角色引用投影当前日表；不运行旧有副作用生成器。"""
from pathlib import Path
import copy,hashlib,json,re,sys
sys.dont_write_bytecode=True;sys.stdout.reconfigure(encoding='utf-8')
H=Path(__file__).resolve().parent;N=H.parent;B=H.parents[3];O=N/'联合候选';D=H/'日表候选'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(rel,x):
 p=D/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
def put(rel,s):
 p=D/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s,encoding='utf-8',newline='\n')
def source_path(rel):return O/rel if (O/rel).exists() else B/rel
cache={}
def source(rel):
 if rel not in cache:
  p=source_path(rel);cache[rel]=load(p) if p.suffix=='.json' else p.read_text(encoding='utf-8-sig')
 return cache[rel]
def ptr(x,p):
 for k in p.strip('/').split('/') if p else []:x=x[int(k)] if isinstance(x,list) else x[k.replace('~1','/').replace('~0','~')]
 return x
def value_sha(v):return hashlib.sha256((v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))).encode()).hexdigest()
REG='方案/课堂执行/已审课堂活动登记R5.json';PACK='资料/教学备课/逐日分包与规范答卷释放.json';CONFIG='方案/30天任务配置.json'
reg=load(D/REG);plans=reg['occupiedDayPlans'];acts={a['activityId']:a for a in reg['activities']};stages={s['stageId']:(a,s) for a in reg['activities'] for s in a['stages']}
oldcfg=copy.deepcopy(source(CONFIG));oldacts={a['id']:a for d in oldcfg['days'] for a in d['activities']};oldpack=copy.deepcopy(source(PACK));packacts={a['activityId']:a for d in oldpack['days'] for a in d['activities']}
oldopen=copy.deepcopy(source('资料/教学备课/R2每日开场.json'));labels={r['activityId']:r['action'] for d in oldopen['days'] for r in d['rows']}
current_opening={x['day']:x for x in load(H/'当前开场具体目标候选.json')['days']}
labels.update({
 'FULL:W-A01-L09':'逐个完成余额与增量、储蓄核算、购买力和记账关系四个完整目标，每个目标提交后核对',
 'TEACH:W-A01-L09':'分清余额与期间增量，准备当场的完整接手',
 'TOOL:T11.base':'在刚完成的闭区间题上，说明全域依据与合法反例，单独交齐逻辑结论',
 'PREVIEW:index-2018-micro-1:scope-1':'阅读2018年微观第1题条件与所求；随后完整作答本日第1、3问',
 'TEACH:W-A01-L06':'从现金、存款和准备金的两次加总，解释货币乘数及其条件'})
def label(aid):
 if aid.startswith(('ORIGINAL:index-2019-','ORIGINAL:index-2023-')):return '预留整卷统一限时作答，保存限时稿后无提示续做'
 if aid.startswith(('CHECK:index-2019-','CHECK:index-2023-')):
  m=re.search(r'index-(\d+)-(micro|macro)-(\d+)',aid);return f'{m[1]}年预留卷'+('微观' if m[2]=='micro' else '宏观')+f'第{m[3]}题：按真实终稿逐输出核对'
 return labels.get(aid,packacts.get(aid,{}).get('title',aid))

# 对象级元数据不得自动落进学生净题或教师讲稿。只选择本角色对应正文。
omitted=[];unknown=[];material_sources=[]
def prose(v,role):
 if isinstance(v,str):return v.strip()
 if isinstance(v,list):return '\n\n'.join(x for x in (prose(z,role) for z in v) if x)
 if not isinstance(v,dict):return ''
 if role=='netQuestion':
  if 'context' in v:return prose(v['context'],role)+'\n\n本轮接手：'+prose(v.get('currentGuidedTask'),role)
  if 'originalTask' in v:return prose(v['originalTask'],role)+'\n\n本题采用条件：'+prose(v.get('teacherAdoptedConditions'),role)
  for k in ('studentPromptForDelivery','studentPrompt','prompt','question'):
   if k in v:return prose(v[k],role)
  if 'completeTask' in v:return '\n\n'.join(prose(v.get(k),role) for k in ('givenConditions','scopeConditions','completeTask') if v.get(k))
  if 'questions' in v:return prose(v.get('studentIntro',v.get('givenConditions',[])),role)+'\n\n'+prose(v['questions'],role)
  if 'sourceImage' in v:return '![当前完整原题面]('+str(B/v['sourceImage']).replace('\\','/')+')'
 elif role=='answer':
  for k in ('answerMarkdown','completeAnswer','fullExamAnswer','fullAnswer','teacherAnswer','teacherKey','answer'):
   if k in v:
    front='\n\n'.join(prose(v[k2],role) for k2 in ('originalAmbiguity','adoptedConditions') if v.get(k2))
    return (front+'\n\n' if front else '')+prose(v[k],role)
  if 'normativeAnswer' in v:
   rr=v['normativeAnswer'];return prose(ptr(source(rr['file']),rr.get('pointer',rr.get('jsonPointer',''))),role)
 elif role=='teaching':
  for k in ('actualTeachingText','teacherText','teacherLanguage','say'):
   if k in v:return prose(v[k],role)
 if 'blocks' in v:return prose(v['blocks'],role)
 if v.get('type')=='p' and 'text' in v:return v['text']
 if v.get('type') in ('math','formula','latex'):
  return '\\[\n'+str(v.get('latex',v.get('text',v.get('value',''))))+'\n\\]'
 if v.get('type') in ('image','img') and v.get('src'):return '!['+v.get('alt','图')+']('+v['src']+')'
 if v.get('type') in ('ul','ol','list') and 'items' in v:return '\n'.join('- '+prose(z,role) for z in v['items'])
 return ''
def material_text(m):
 refs=m.get('teachingDeliverySourceRefs',m['sourceRefs']) if m['contentType']=='teaching' else m['sourceRefs']
 if m['role']=='original-answer':refs=[r for r in refs if r['file']=='资料/教学备课/规范答卷逐问审定R3.json']
 parts=[]
 for r in refs:
  v=ptr(source(r['file']),r.get('jsonPointer',''));text=prose(v,m['contentType'])
  row=dict(materialId=m['materialId'],role=m['contentType'],file=r['file'],jsonPointer=r.get('jsonPointer',''),sourceFileSHA256=sha(source_path(r['file'])),valueSHA256=value_sha(v),valueHashEncoding='UTF8原字符串；对象为ensure_ascii=False/sort_keys/compact JSON')
  if not text:
   unknown.append(dict(**row,valueType=type(v).__name__,keys=list(v) if isinstance(v,dict) else None));continue
  row['renderedSHA256']=value_sha(text);row['paragraphSHA256']=[value_sha(s.strip()) for s in re.split(r'\n\s*\n',text) if s.strip()]
  material_sources.append(row);parts.append(text)
 return '\n\n'.join(dict.fromkeys(parts))
mat_by_stage={}
normal_materials=[m for m in reg['materials'] if not m.get('conditionalRecoveryOnly')]
for m in normal_materials:mat_by_stage.setdefault(m['stageId'],[]).append(m)
text_by_material={m['materialId']:material_text(m) for m in normal_materials}
assert not unknown,('正文角色尚未完整投影',unknown[:10])

cfg=copy.deepcopy(oldcfg);cfg['timeBasis']='occupied-wall-clock-v1';cfg['assignments']={a:a0['day'] for a,a0 in acts.items()}
cfg['budget']='每日300分钟为课堂总占用：所有讲解、读题、写稿、提交、核答、必要短休和课堂等待均计入；只凭用户明确离开证据暂停，恢复不清零。'
cfg['historicalNetBudgetReadOnly']=dict(budget=oldcfg.get('budget'),R5CurrentBudget=oldcfg.get('R5CurrentBudget'))
cfg['days']=[];newpack=[];opendays=[];studentdays=[];goal_days=[];paragraph_map=[];rest_rows=[]
def public_rows(plan):
 rows=[]
 for e in plan['events']:
  aid=e.get('activityId');typ=e['kind'];span=e['occupiedMinuteRange']
  if typ=='opening':name='确认真实断点，说明今日顺序和目标'
  elif typ=='closing':name='保存真实稿、未完项和下次起点'
  elif typ=='necessary-rest':name='必要短休'
  elif typ=='repair-budget':name='额外回补与课堂等待预留'
  elif typ=='paper-timed':name='预留整卷：连续180分钟，结束保存原稿'
  elif typ=='paper-continuation':name='原卷无提示续做，保存同卷完整最终稿'
  else:name=label(aid)
  if aid and rows and rows[-1].get('activityIds')==[aid] and rows[-1]['occupiedMinuteRange'][1]==span[0]:
   rows[-1]['occupiedMinuteRange'][1]=span[1];rows[-1]['minutes']+=e['minutes'];rows[-1]['eventIds'].append(e['eventId']);continue
  rows.append(dict(action=name,minutes=e['minutes'],activityIds=[aid] if aid else [],eventIds=[e['eventId']],occupiedMinuteRange=list(span)))
 return rows
for p in plans:
 day=p['day'];cd={k:copy.deepcopy(p[k]) for k in ('day','fixedMinutes','openingMinutes','necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes','capacityMinutes','lessonFeedbackCapacity')};cd['activities']=[]
 pd=dict(day=day,capacityMinutes=300,fixedMinutes=p['fixedMinutes'],openingMinutes=p['openingMinutes'],necessaryRestMinutes=15,necessaryRepairMinutes=p['repairReserveMinutes'],otherFlexMinutes=0,activities=[],restAnchors=[])
 for aid in p['activities']:
  a=acts[aid];ca=copy.deepcopy(oldacts[aid]);ca.update(minutes=a['minutes'],prerequisites=copy.deepcopy(a.get('prerequisites',[])),fixed=day,deadline=max(day,ca.get('deadline',day)))
  if aid=='FULL:W-A01-L09':
   ca['entryStagePrerequisites']=copy.deepcopy(a['entryStagePrerequisites']);ca['executionPolicy']='四个完整目标逐个讲清→唯一WRITE→真实冻结→CHECK；全部写20、核12、纯讲16、冻结1、学生读写反馈2。首段TEACH结束不授整课完成。'
  for field in ('completionStageId','completionStageOwnerActivityId','completionPolicy','requiresImmediatePreviousActivityId'):
   if field in a:ca[field]=copy.deepcopy(a[field])
  cd['activities'].append(ca)
  pa=copy.deepcopy(packacts.get(aid,{}));pa.update(activityId=aid,day=day,order=a['order'],minutes=a['minutes'],kind=a['kind'],title=label(aid),timeBasis='occupied-wall-clock-v1',occupiedMinuteRange=a['occupiedMinuteRange'],currentStageIds=[s['stageId'] for s in a['stages']],executionRegistry=REG)
  pa['actualPrerequisiteGate']=[dict(activityId=q['id'],plannedDay=acts[q['id']]['day'],gapDays=q.get('gapDays',0),actualEvidence=None) for q in a.get('prerequisites',[])]
  if a.get('entryStagePrerequisites'):pa['entryStagePrerequisites']=copy.deepcopy(a['entryStagePrerequisites'])
  pa['currentTeachingExecution']=[dict(stageId=s['stageId'],minutes=s['minutes'],kind=s['kind'],occupiedMinuteRange=s['occupiedMinuteRange'],materialIds=[m['materialId'] for m in mat_by_stage.get(s['stageId'],[])]) for s in a['stages']]
  pa['answerDeliveries']=[dict(scopeId=r['scopeId'],deliveryActivityId=aid,day=day,stageId=r['originalFirst']['checkStageId'],afterFrozenStageId=r['originalFirst']['freezeStageId']) for r in reg['scopeRoutes'] if r['originalFirst']['checkActivityId']==aid]
  pa['restAnchors']=[];pa['chargeRule']='本活动所有阶段费用只计一次，明列本课反馈已含在固定费用内；必要休息另为日表的15分钟，二者不得双用。'
  pd['activities'].append(pa)
 cfg['days'].append(cd)
 rows=public_rows(p);rests=[copy.deepcopy(e) for e in p['events'] if e['kind']=='necessary-rest'];pd['restAnchors']=rests
 rest_rows.append(dict(day=day,anchors=rests,totalOccupiedRestMinutes=15))
 context=current_opening[day]
 opening=f'# 第 {day} 天 / 30\n\n今天学“{context["theme"]}”。{context["why"]}\n\n总占用5小时，已含短休15分钟、提交核答和课堂等待。按下表推进，每次只讲当前目标。\n\n| 时段 | 学什么、做什么 | 分钟 |\n|---|---|---:|\n'
 for row in rows:opening+=f'| {row["occupiedMinuteRange"][0]:g}—{row["occupiedMinuteRange"][1]:g} | {row["action"].replace("|","／")} | {row["minutes"]:g} |\n'
 opening+='\n今天希望你实际交出的主要产物：\n\n'+'\n'.join('- '+g['studentText'] for g in context['goals'])+'\n'
 if day==1:opening+='\n当前正式课程未开始。获新开课口令后，从花费与预算完整讲起；课前4.1(a)最后的预算关系问题尚未作答，不能记错或抵扣正式教学。\n'
 else:opening+='\n教师开场须依据真实记录补一句：上次已交什么、哪里未完、今天先从哪一步接。当前未开课，不预填完成。\n'
 opening+='\n若当天实际不足，保存具体未完动作再重排；不暗加时间。\n'
 if day in (25,27):opening+='\n整卷连续180分钟后先短休10分钟，再无提示续做；各题实际最终稿及未完范围全部保存冻结之后，才开始任何题的核答。限时稿与续稿分开保留，不把未完写成已完成。\n'
 put(f'资料/教学备课/R5每日开场/第{day:02d}天.md',opening)
 body=[opening,'\n以下为教师实施正文；按实际阶段只发对应角色，不整份发送。\n'];sd=dict(day=day,rule='仅本阶段净题；须满足真实前置与提交保护，不整包发送。',materials=[]);stage_n=0
 for e in p['events']:
  if e['kind'] in ('opening','closing','repair-budget','necessary-rest'):
   body.append(f'## {e["occupiedMinuteRange"][0]:g}—{e["occupiedMinuteRange"][1]:g} · '+('必要短休' if e['kind']=='necessary-rest' else '开场' if e['kind']=='opening' else '保存断点' if e['kind']=='closing' else '额外有价回补与等待')+'\n\n'+e.get('reason',e.get('action',''))+'\n');continue
  if e['kind']=='paper-timed':
   body.append(f'## 预留整卷 · {e["minutes"]:g}分钟\n\n统一开始连续180分钟；完整净卷一次固定，无解法或答案。下列十题只在这一整卷入口释放，不按题切钟。\n')
   targets=[stages[v['stageId']][1] for v in e['costOwnerAllocations']]
  elif e['kind']=='paper-continuation':
   body.append(f'## 无提示续稿 · {e["minutes"]:g}分钟\n\n先保限时原稿；继续使用同一整卷净题，另存最终版本。最终完整冻结之前不发任何题的核答。\n');continue
  else:targets=[stages[e['stageId']][1]]
  for s in targets:
   a=stages[s['stageId']][0];stage_n+=1
   body.append(f'### {label(a["activityId"])} · 本段{s["minutes"]:g}分钟\n\n教师定位 `{s["stageId"]}`；'+('整卷内费用归属，实际统一180分钟与续做计时。' if e['kind']=='paper-timed' else f'总占用位置{s["occupiedMinuteRange"][0]:g}—{s["occupiedMinuteRange"][1]:g}。')+'\n')
   if not mat_by_stage.get(s['stageId']):
    body.append('保存本次真实原稿、版本、消息位置和帮助史；只产生本次提交事实，不授正确。\n' if s['kind']=='freeze-draft' else '本宿主已付学生反馈、阅读等待及明确最早断点回补容量。未发生不填已耗，已花不得再次挪用；只供本宿主，跨课须另审真实后继与预算。\n')
   for m in mat_by_stage.get(s['stageId'],[]):
    text=text_by_material[m['materialId']];role={'netQuestion':'本轮学生净题','answer':'本次真实稿冻结后才给核答','teaching':'本轮实际讲解'}[m['contentType']]
    body.append('**'+role+'**\n\n'+text+'\n')
    paragraph_map.append(dict(day=day,stageOrder=stage_n,stageId=s['stageId'],materialId=m['materialId'],role=m['contentType'],textSHA256=value_sha(text),paragraphs=[dict(index=i,sha256=value_sha(t.strip())) for i,t in enumerate(re.split(r'\n\s*\n',text)) if t.strip()]))
    if m['contentType']=='netQuestion':sd['materials'].append(dict(materialId=m['materialId'],stageId=s['stageId'],activityId=a['activityId'],netQuestion=text,sourceRefs=copy.deepcopy(m['sourceRefs']),releaseAfterPrerequisites=copy.deepcopy(s['prerequisites']),protected=bool(m.get('protection'))))
 put(f'资料/教学备课/逐日实施稿/第{day:02d}天.md','\n'.join(body)+'\n')
 od=dict(day=day,topics=list(dict.fromkeys(label(a) for a in p['activities'] if a.startswith('TEACH:'))),rows=[dict(activityId=a,action=label(a),chargedMinutes=acts[a]['minutes']) for a in p['activities']],studentOpeningSections=rows,openingMinutes=p['openingMinutes'],necessaryRestMinutes=15,repairMinutes=p['repairReserveMinutes'],includedHostFeedbackMinutes=sum(v['minutes'] for v in p['lessonFeedbackCapacity']),occupiedTotal=300,actualCompleted=None,restAnchors=rests)
 od.update(theme=context['theme'],why=context['why'],studentIndependentOutcomes=[g['studentText'] for g in context['goals']],checkpointPolicy=context['checkpointPolicy'])
 opendays.append(od);newpack.append(pd);studentdays.append(sd);goal_days.append(copy.deepcopy(context))
cfg['R5CurrentBudget']=dict(timeBasis='occupied-wall-clock-v1',fixedMinutes=sum(p['fixedMinutes'] for p in plans),openingMinutes=sum(p['openingMinutes'] for p in plans),necessaryRestMinutes=450,repairReserveMinutes=sum(p['repairReserveMinutes'] for p in plans),otherFlexMinutes=0,totalMinutes=9000,includedHostFeedbackMinutes=sum(v['minutes'] for p in plans for v in p['lessonFeedbackCapacity']),includedHostFeedbackMeaning='已含在fixedMinutes；各宿主用途和单次容量明列，不再加总一次')
cfg['currentAuthority']='当前已审正文+逐阶段实际角色+30日总占用日表候选；未正式开课，最终合版/独审/源冻结前不准入。'
cfg['generationState']='当前日表候选，待主控采纳与完整运行复核';cfg['R5MovedActivities']=[dict(activityId=a,previousDay=oldcfg['assignments'][a],newDay=v['day'],reason='必要短休计入总300，保实际前置与完整产物；具体逐日顺序见occupiedDayPlans') for a,v in acts.items() if oldcfg['assignments'][a]!=v['day']]
dump(CONFIG,cfg)
pack=copy.deepcopy(oldpack);pack.update(days=newpack,status='当前角色与总占用顺序候选，正式未开课',timeBasis='occupied-wall-clock-v1');dump(PACK,pack)
oldopen.update(days=opendays,status='当前总占用日表对应开场候选',authority=cfg['currentAuthority']);dump('资料/教学备课/R2每日开场.json',oldopen)
dump('资料/教学备课/R5完整复验/30日开场具体目标R5.json',dict(status='依当前真实顺序生成，需主控亲核',days=goal_days,formalStarted=False,studentFactsWritten=False,timeBasis='occupied-wall-clock-v1'))
dump('资料/教学备课/R5完整复验/逐日学生净题分组.json',dict(status='只按当前阶段准入；本文件为教师准备',days=studentdays,formalStarted=False))
dump('资料/教学备课/R5完整复验/必要短休实际位置.json',dict(timeBasis='occupied-wall-clock-v1',days=rest_rows,minutesIncluded=450))
# 当前分包按活动身份重定位；旧正文引用不随排序误绑为另一课。
pack_old_pointer={f'/days/{di}/activities/{ai}':a['activityId'] for di,d in enumerate(oldpack['days']) for ai,a in enumerate(d['activities'])}
pack_new_pointer={a['activityId']:f'/days/{di}/activities/{ai}' for di,d in enumerate(newpack) for ai,a in enumerate(d['activities'])}
def remap_refs(x):
 if isinstance(x,list):
  for v in x:remap_refs(v)
 elif isinstance(x,dict):
  if x.get('file')==PACK and x.get('jsonPointer') in pack_old_pointer:
   aid=pack_old_pointer[x['jsonPointer']];x['jsonPointer']=pack_new_pointer[aid];x['sha256']=None;x['valueSHA256']=value_sha(ptr(pack,x['jsonPointer']));x['bindingState']='待主控冻结最终分包字节；活动身份已准确重定位'
  for v in x.values():
   if isinstance(v,(dict,list)):remap_refs(v)
remap_refs(reg)
reg['sourceConfigSHA256']=sha(D/CONFIG);reg['scheduleBound']=False;reg['timeBasis']='occupied-wall-clock-v1'
# 实际槽位由当前含休息核验器从逐事件日表推导，不能只更新总数或配置哈希。
recovery_path=H/'运行隔离/候选/补救槽运行R5.py'
recovery_code=recovery_path.read_bytes();recovery_sha=hashlib.sha256(recovery_code).hexdigest()
recovery_ns={'__name__':'derive_current_day_budget_only','__file__':str(recovery_path)}
exec(compile(recovery_code,str(recovery_path),'exec'),recovery_ns)
recovery_ns['derive_day_budget'](reg,cfg,sha(D/CONFIG))
assert not recovery_ns['check_day_budget'](reg,cfg,sha(D/CONFIG))
assert sha(recovery_path)==recovery_sha,'日账推导期间核验器改变，须重跑当前绑定'
reg['occupiedBudgetDerivationPending']=False
reg.setdefault('historicalBudgetBefore112',copy.deepcopy(reg['budget']))
reg['budget']=dict(timeBasis='occupied-wall-clock-v1',fixed=cfg['R5CurrentBudget']['fixedMinutes'],openingClosing=cfg['R5CurrentBudget']['openingMinutes'],necessaryRest=450,extraRepairAndWait=cfg['R5CurrentBudget']['repairReserveMinutes'],includedHostFeedback=cfg['R5CurrentBudget']['includedHostFeedbackMinutes'],hostFeedbackNotAddedAgain=True,totalOccupied=9000)
reg['counts'].update(activities=len(reg['activities']),stages=sum(len(a['stages']) for a in reg['activities']),scopes=len(reg['scopeRoutes']),outputs=sum(len(r['outputKeys']) for r in reg['scopeRoutes']),learningTasks=len(reg['learningTasks']),ownTaskOutputs=sum(len(t['outputKeys']) for t in reg['learningTasks']),fixedMinutes=reg['budget']['fixed'],reserveMinutes=reg['budget']['includedHostFeedback'],dayRepairBudgetSlots=sum(s['budgetClass']=='repairReserveMinutes' for s in reg['dayBudgetSlots']),dayRepairBudgetMinutes=reg['budget']['extraRepairAndWait'],materials=len(reg['materials']))
reg['currentBudgetDerivation']={'sourceModuleSHA256':recovery_sha,'meaning':'仅实际日账/槽/费用/顺序推导通过，不提供整套或内容准入'}
dump(REG,reg);dump('资料/教学备课/R5完整复验/活动与子阶段登记.json',reg)
manifest=dict(status='实际投影来源与段落映射；此机械清单不等于全部正文已读审',sourceRegistrySHA256=sha(O/REG),sourceConfigSHA256=sha(D/CONFIG),materialSources=material_sources,dayParagraphs=paragraph_map,unmappedRoleValues=unknown,formalSourceWritten=False)
dump('逐日正文精确来源与段落映射.json',manifest)
(H/'当前日表消费者生成报告.json').write_text(json.dumps(dict(files=[dict(file=str(p.relative_to(D)),sha256=sha(p)) for p in D.rglob('*') if p.is_file()],totals=cfg['R5CurrentBudget'],materialCount=len(text_by_material),renderedSourceValues=len(material_sources),unmapped=unknown,formalSourceWritten=False),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(dict(days=30,materialCount=len(text_by_material),unmapped=len(unknown),total=cfg['R5CurrentBudget']),ensure_ascii=False))
