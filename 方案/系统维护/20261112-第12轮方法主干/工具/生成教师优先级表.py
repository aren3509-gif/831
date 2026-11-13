import json,hashlib,collections
from pathlib import Path
root=Path.cwd().resolve()
load=lambda f:json.loads((root/f).read_text(encoding='utf-8-sig'))
reg=load('方案/课堂执行/已审课堂活动登记R5.json')
idx=load('资料/教学备课/教师全量训练任务索引.json')['members']
qs=load('资料/考情与真题分析/原问分析/原题身份与范围底表.json')['questions']
qmap={q['id']:q for q in qs}; members={m['scopeId']:m for m in idx}; acts={a['activityId']:a for a in reg['activities']}
children=collections.defaultdict(set)
stage_owner={s['stageId']:a['activityId'] for a in acts.values() for s in a.get('stages',[])}
for a in acts.values():
 for p in a.get('prerequisites',[]):
  if p.get('id') in acts: children[p['id']].add(a['activityId'])
 for stage in a.get('stages',[]):
  for p in stage.get('prerequisites',[]):
   owner=stage_owner.get(p.get('stageId')) or p.get('activityId') or p.get('id')
   if owner in acts and owner!=a['activityId']: children[owner].add(a['activityId'])
def descendants(key):
 seen=set(); todo=list(children[key])
 while todo:
  v=todo.pop()
  if v==key or v in seen: continue
  seen.add(v);todo.extend(children[v])
 return seen
courseparents=collections.defaultdict(set)
for m in idx:
 if m.get('courseId') and m.get('parentId'): courseparents[m['courseId']].add(m['parentId'])
scopes=collections.defaultdict(set)
for r in reg['scopeRoutes']:
 for edge in [r.get('originalFirst',{}),r.get('completeBaseline',{})]+r.get('retentionEvents',[]):
  if edge.get('activityId') in acts: scopes[edge['activityId']].add(r['scopeId'])
for a in acts.values():
 for s in a.get('stages',[]): scopes[a['activityId']].update(s.get('scopeIds',[]))
timed_ids={aid for group in reg.get('timedGroups',[]) for aid in group.get('activityIds',[])}
window_kinds={'keep','complete-retention-after-protected-paper','mixed-timed-write','mixed-unprompted-continuation-reserve','mixed-check','joint-retention-transfer','delay','full-delayed-rebuild','complete-delayed-ability-task','full-independent-assessment'}
rows=[]
for a in sorted(acts.values(),key=lambda a:(a['day'],a.get('order',0))):
 aid=a['activityId']; ss=sorted(scopes[aid]); course_assoc=aid.removeprefix('TEACH:') if aid.startswith('TEACH:') and aid.removeprefix('TEACH:') in courseparents else None; related=sorted({m['scopeId'] for m in idx if course_assoc and m.get('courseId')==course_assoc}); parents=sorted({members[s]['parentId'] for s in set(ss)|set(related) if s in members}); known={p:qmap[p].get('marks') for p in parents if p in qmap and qmap[p].get('marks') is not None}
 courses=sorted({members[s]['courseId'] for s in set(ss)|set(related) if s in members and members[s].get('courseId')}); ds=descendants(aid)
 protected=aid in timed_ids or a.get('kind') in window_kinds
 band='保留A：复验/限时证据窗口' if protected else ('保留A：原问及其完整输出' if ss else ('保留A：有后继依赖的前置' if ds else '保留B：必要教学/工具'))
 rows.append({'activityId':aid,'day':a['day'],'order':a.get('order'),'minutes':a['minutes'],'priority':band,'scopeIds':ss,'relatedTeachingScopeIds':related,'associationBoundary':'scopeIds是登记实际产物范围；relatedTeachingScopeIds仅同课程关联原问，不授该活动完成这些原问或同型身份','wholeQuestionMarks':known,'unknownWholeQuestionMarks':[p for p in parents if p not in known],'scoreBoundary':'整题分值只展示一次身份，不分摊到小问，不累计重叠活动','sampleCoverage':{c:len(courseparents[c]) for c in courses},'sampleCoverageBoundary':'同课程关联的不同父题数，仅样本覆盖数，不是预测频率或同型批准','directDependents':len(children[aid]),'directDependentIds':sorted(children[aid]),'transitiveDependents':len(ds),'dependencyBoundary':'当前登记活动前置与阶段前置投影到活动后的并集；不含历史字段或推测关系','postponableWithoutNewApproval':False})
out=root/'方案/课堂执行/第12轮教师优先级';out.mkdir(parents=True,exist_ok=True)
sources=['方案/课堂执行/已审课堂活动登记R5.json','资料/教学备课/教师全量训练任务索引.json','资料/考情与真题分析/原问分析/原题身份与范围底表.json']
doc={'schemaVersion':'831-R12-priority-v1','meaning':'只读教师优先级决策表，不修改活动、分钟、顺序、前置或学习事实','sourceHashes':{f:hashlib.sha256((root/f).read_bytes()).hexdigest() for f in sources},'knownMarksAreWholeQuestionsOnly':True,'unknownMarksAreNotZero':True,'activities':rows}
(out/'分值优先级表.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1)+'\n')
text='''# 第12轮：优先级与落后处置

本表服务于140/150目标，不预测命中率或保证分数，不改现有30天9000分钟、每日300分钟的计划。全部182原问、必要共同单元、真题、保持与复验仍保留。

## 表怎样读

配套 JSON 逐一列出343个活动、原日序/分钟、实际产物范围与同课程关联原问（分开标明）、原页已核整题分值、样本覆盖及后继依赖。后继依赖取当前活动前置和阶段前置的并集；复验/限时窗口取真实活动类型和timedGroups，不靠名称猜测。整题15分不平均摊成小问分数；同题跨多个活动不重复相加。未知分值保持未知，不能按零分降级。课程关联父题数只是现有样本覆盖，不冒充模型频率、同型或未来概率。

保留A先核：保护卷与复验窗口、原问完整输出，以及有后继依赖的前置。保留B也须完成：其余必要教学和工具；B不是可删清单。已知分值和覆盖仅在上述硬约束内帮助判断哪里需要先备课、先核欠项，不能据此跳过前置、提前泄题或改日序。

## 实际落后时的处理顺序

1. 先保存真实稿、帮助、最后正确行、实际已用与未完动作。先查教师是否漏条件、缺桥、重复讲解，不把模型等待、休息或实际超时改成学习节余。
2. 最先不启动的是尚未预约、未发生的可选扩展或额外深化；已有真实失败的必要补救和承诺产物不属于可删项。只能在对应合同允许的位置操作，并保留触发原因和余额。
3. 对已完整核清的内容，按原合同删去没有新增作用的教师重复整理；不能缩必要证明、学生完整作答、冻结、逐输出核答、图或法定短休，不能预支尚未实际产生的节余。
4. 用本日真实未花且未预约公共池处理必要断点，先核费用、依赖及返回步骤，不能借未来、已花或已预约时间。
5. 上述仍不足时，停止依赖后继，列出具体欠项和受影响窗口。高分值内容、全部必要首做和保持复验不自动砍；涉及跨天/日表/分钟变化的另提具体方案请用户确认。当天超过300分钟，只有用户当次明确续时才继续，超时照实记，不能称为计划内。

这是一套有边界的取舍程序，不是“所有内容无论多慢都保证装进30天”。没有可合法让出的项目时，如实报告容量不足；不通过隐性加课或删除必要内容掩盖。

## 第3天检查点

完成第3天真实日结后，按每目标实际讲/写/核、等待、短休和帮助强度与原计划逐项比较，结合前3日重复出现的断点复核负荷。只有一天数据时不整体重排。复核须列受影响活动、原因、原分钟/实际分钟、建议调整及被影响的前置/复验间隔；涉及大改动先取得用户同意。当前没有第2、3天真实记录，故不预先填写结论。
'''
(out/'分值优先级与落后处置.md').write_text(text)
print('generated',len(rows),'activities; all necessary activities retained')
