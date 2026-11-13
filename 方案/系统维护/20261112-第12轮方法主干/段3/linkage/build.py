# Only scratch output. All source bytes pinned to the pre-install commit.
exec(open('/workspace/scratch/r13/linkage/scan.py').read().split("(OUT/'material_hits.json')")[0])
import hashlib
ops=[];orig={};basis=[]
def rw(f,p,v,why):
 old=at(load(f),p)
 if old==v:return
 parent,key=p.rsplit('/',1);assert isinstance(at(load(f),parent),dict),(f,p)
 ops.append(dict(op='rewrite',file=f,pointer=p,value=v));orig[(f,p)]=old;basis.append({'file':f,'pointer':p,'reason':why})
def enc(k):return k.replace('~','~0').replace('/','~1')
A='资料/教学备课/规范答卷逐问审定R3.json';F='资料/教学备课/微观课程实施候选.json';P='资料/教学备课/R5完整复验/非保护完整基线.json';I='资料/教学备课/教师全量训练任务索引.json';R='方案/课堂执行/已审课堂活动登记R5.json';RC='资料/教学备课/R5完整复验/活动与子阶段登记.json'
T='资料/教学备课/任务类型与条件选法R5.json';V='资料/教学备课/R5完整复验/155范围候选执行路由.json'
answers=load(A)['answers']
# Current CHECK task-family duplicate not covered by the pending patch's specificFramework.
ord23=at(load(T),'/members/59/specificFramework/writtenAnswerOrder')
rw(I,'/members/59/framework/writtenAnswerOrder',ord23,'直接复用pending已审specificFramework顺序；成员框架不能仍要求AMGM并排斥导数。')
# Exact active payload in the old maintenance directory: not a signature or review document.
keep='方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json'
for j in [0,1]:
 sid=at(load(keep),f'/tasks/3/teacherOnlyChecks/{j}/scopeId')
 rw(keep,f'/tasks/3/teacherOnlyChecks/{j}/answerMarkdown',answers[sid]['answerMarkdown'],'实际注册的保护卷后保持核答，直接复用method_b已审原问answerMarkdown。')
 order=['按原非负数量和质量域写'+('企业完整利润，不能以收入替社会总收益。' if j==0 else '社会总愿付积分减完整成本，不能用企业销售收入代替。'),'固定q对m求导，核二阶导为负及m=0边界，得到条件最优质量。','代回约化一维目标，用导数符号与合法边界核全域最优，再还原产量和质量。','回代原目标与可行域；分别凹或两个驻点本身不代替联合最优证明。']
 rw(keep,f'/tasks/3/teacherOnlyChecks/{j}/orderedSteps',order,'与method_b已审逐层求导正文同序；旧配方仍由rewrite历史保留。')
# 2018 integrated KEEP answer is a wrapped answer, so exact-string propagation cannot update it.
K='资料/教学备课/R6完整复验/48范围完整任务.json';prefix='/events/0/teacherChecks/2'
framework='固定总量并核非负产量；求两厂边际成本，与总量约束联立；消元后二阶导正且候选在域内，故唯一最低；代回原成本并核零总量。成本曲率变号时重新选择端点或内点方法。'
summary='本问最低成本为 '+r'\(\frac{2y^2}{3}\)'+'，共同边际成本与总量给唯一配置 '+r'\(\frac{2y}{3},\frac y3\)'+'；零产量仍成立。原配方证明保留供验算，不作为必写主法。'
summary=summary.replace(r'\frac y3',r'\frac{y}{3}')
rw(K,prefix+'/answerMarkdown',answers['index-2018-micro-2:scope-3']['answerMarkdown']+'\n\n**交流后同型框架。** '+framework+'\n\n**本题小结。** '+summary,'复用method_a已审规范答卷，保该完整保持核答原有框架/小结角色。')
rw(K,prefix+'/feedbackFrameworkAndSummary/framework',framework,'旧框架要求把二次成本配方，与新MC主干不同。')
rw(K,prefix+'/feedbackFrameworkAndSummary/summary',summary,'与本次新规范答案同序。')
crit='共同边际成本与总量联立；消元目标二阶导为6>0，候选可行，故全局唯一最低。原配方可作验算，不作为唯一可接受证明。'
rw(K,prefix+'/outputs/1/teacherCriterion',crit,'当前核答标准不可继续只接配方。')
for f in [R,RC]:rw(f,'/learningTasks/391/outputs/5/teacherCriterion',crit,'登记对应同一原问输出的当前核答标准同步，键/required/分钟不动。')
# Post-exchange summary is actually published as a current material.
rw(P,'/plans/20/summaryAfterExchange','本题思路：先区分广告、质量与降本投资所改变的对象，写完整目标；固定一变量用边际条件和凹性求条件最优，再代回用导数符号核剩余变量全域。\n\n知识要点：企业用销售收入，社会用总愿付；一般投资条件形式相似不表示最优投资相同。\n\n同类起笔与检查：变量与域→完整目标→逐层优化→非负边界和联合充分性→回原量。原配方只留历史验算。','method_b讲稿已改，但该当前核答材料summary仍教两次平方和配方。')
# Mandatory closeout after protected 2023 answer: same already-taught main method, no new knowledge.
CLOSE='资料/教学备课/R11阶段收口/必要订正与小结.json';old=at(load(CLOSE),'/stages/13/teacherFullAnswer')
new=old.replace('两用途开支按 α 与 1−α 分配，并由加权 AM—GM 上界与等号核全域最优','先核正数量与预算用尽，再由每元边际效用相等和预算联立得两用途开支按 α 与 1−α 分配；最大值存在且必要条件唯一，核候选正且可行，说明全域最优')
rw(CLOSE,'/stages/13/teacherFullAnswer',new,'必要收口直接复述pending已审新规范解，不再强制旧AMGM。')
S23='资料/教学备课/R5完整复验/规范显示修正/2023微观1保持核答.json'
rw(S23,'/teacherOnlyChecks/0/orderedSteps',ord23,'当前保持核答新answer已由同文传播更新，但步骤清单仍旧AMGM。')
# Current guided task rubrics must follow the approved candidate text rather than demand the old proof.
regchanges={157:('required',at(load(P),'/plans/6/teachingRounds/1/actualGuidedTask')),191:('teacherCriterion',at(load(P),'/plans/20/teachingRounds/2/teacherKey')),194:('teacherCriterion',at(load(P),'/plans/26/teachingRounds/2/teacherKey')),337:('teacherCriterion',at(load(F),'/lessons/4/segments/3/expectedResponse'))}
# Locate government plan instead of relying on an old list index.
for idx,pl in enumerate(load(P)['plans']):
 if pl.get('lessonId')=='W-M06-L04':regchanges[194]=('teacherCriterion',pl['teachingRounds'][2]['teacherKey'])
for ix,(key,val) in regchanges.items():
 for f in [R,RC]:rw(f,f'/learningTasks/{ix}/outputs/0/{key}',val,'同步已审当前接手或核稿副本；ID/输出键/阶段/分钟不改。')
# Candidate executable framework views are current route tools; reuse approved per-scope written orders.
fw={x['scopeId']:x.get('specificFramework',{}).get('writtenAnswerOrder') for x in load(T)['members']}
for i,row in enumerate(load(V)['rows']):
 sid=row.get('scopeId')
 if sid not in scopes or not isinstance(row.get('specificExecutableFramework'),list):continue
 oldarr=row['specificExecutableFramework']
 stale=any(re.search(r'配方|AM.?GM|柯西|Cauchy|主线保持平方|不另引导数',s) for s in oldarr)
 if stale and fw.get(sid):rw(V,f'/rows/{i}/specificExecutableFramework',fw[sid],'重复的当前可执行框架从已审scope specificFramework复制，消除旧证明强制。')
# Source lesson pre-delivery/repair text: exact current instructions only, not prior author evidence.
textreplace={
'α、β和为S，先用α/S、β/S作权重，AMGM右边约回两笔预算；不得假设一般原指数和1。':'α、β和为S；正域下求MU并除相应价格，以每元边际条件联立预算；支出比例为α/S、β/S，不假设S=1。',
'配套成本与平方上界':'配套成本与一维导数',
'令s=√A，固定Q时4Qs−s²可配方成4Q²−(s−2Q)²，所以最优s=2Q。代回π=90Q−3Q²再求全局峰值，最后返A=s²并代p。':'令s=√A，固定Q时对s求导得4Q−2s=0，二阶导−2<0且候选s=2Q≥0。代回π=90Q−3Q²，对Q求导并核凹性与边界，最后返A=s²并代原价格。',
'交A/Q/p及全域配方理由，核勒纳指标按当前给定A的MC。':'交A、Q、p及逐层求导的全域最优依据，核勒纳指标按当前给定A的MC；原配方可验算。',
'书题固定Q对s配方，核A/Q/p三值。':'书题固定Q对s求导并核严格凹；代回优化Q，核A、Q、p三值。',
'原质量题按门禁恢复后，企业收入是p(q,m)q，社会总价值要对数量积分。固定q分别将关于m的二次式配方，比较一维系数的最大值，避免拿两个驻点就说全局。':'原质量题按门禁恢复后，企业收入为p(q,m)q，社会总价值对数量积分。固定q对m求导并核严格凹及m=0边界，再代回用导数符号核q全域；不拿两个驻点当联合充分。',
'分别一阶条件只给候选；可用先最大化一个变量的配方，再最大化剩下一维给全域。':'分别一阶条件只给候选；固定一变量用导数、凹性及边界求条件最优，再代回对剩下一维求导、核全域。',
'先对m配方再查q全域。':'先对m求导核凹性与非负边界，再代回用导数符号查q全域。',
'支付上界与全局配方':'收费上界与严格凹求导',
}
# Whole old paragraph copies need to be updated to the already-approved current explanation.
oldgeneral=at(load(F),'/lessons/4/segments/3/barrierExecution/wordingPreventionActuallyWritten/specificWording')
textreplace[oldgeneral]='先说明无额外上限的一般配套问题：正价格、正指数使正数量可行且边界效用为0；最优预算用尽。由MU_t=αU/t、MU_z=βU/z和每元边际效用相等，联预算得t*=αm/(Sk)、z*=βm/(Sp)，S=α+β。核存在性、必要条件唯一及候选可行后，代原U求V；有上限先核候选是否合法，不合法回真实区间求导并比较端点。预留原题到门禁放行后再核。'
def walkleaf(o,path=()):
 if isinstance(o,dict):
  for k,v in o.items():
   if ('histor' in k.lower() or 'alternativ' in k.lower() or k.lower().startswith('source') or k.lower().endswith(('ref','refs')) or k in ('authorLineChecks','authorIssuesAndRepairs','approval','independentReview')):continue
   yield from walkleaf(v,path+(k,))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from walkleaf(v,path+(str(i),))
 elif isinstance(o,str):yield path,o
for li in [4,25,35]:
 for path,s in walkleaf(load(F)['lessons'][li],('lessons',str(li))):
  ptr='/'+'/'.join(enc(k) for k in path)
  # Only existing dict fields; no array elements rewritten directly.
  if not isinstance(at(load(F),ptr.rsplit('/',1)[0]),dict):continue
  ns=s
  for a,b in textreplace.items():ns=ns.replace(a,b)
  ns=ns.replace(r'\frac92',r'\frac{9}{2}')
  if ns!=s:rw(F,ptr,ns,'当前发送前核语/补救返回仍要求旧证明；改为已审同方法，不改原题或实际学生净题。')
# Conditional same-structure variant min(2y,z): existing resource, not a new lesson/task.
Q='资料/教学备课/跨日保持与条件变化复验R3.json'
variant=r'''令 \(t=\min\{2y,z\}\)，实现给定套数的最低配置为 \(y=\frac{t}{2},z=t\)，复合价格 \(k_p=\frac{P_y}{2}+P_z>0\)。因此等价问题为
\[\max_{x,t\ge0}x^\alpha t^{1-\alpha}，\qquad P_xx+k_pt\le m。\]
\(m>0\) 时连续目标在闭有界预算集上有最大值；正数量可行点效用正，零数量边界效用0，故最优为正数量并用尽预算。
\[MU_x=\frac{\alpha U}{x}，\quad MU_t=\frac{(1-\alpha)U}{t}，\quad\frac{MU_x}{P_x}=\frac{MU_t}{k_p}。\]
与预算联立得唯一正可行候选
\[x^*=\frac{\alpha m}{P_x}，\quad t^*=\frac{(1-\alpha)m}{k_p}，\quad y^*=\frac{t^*}{2}，\quad z^*=t^*。\]
最大值须满足该必要条件，候选唯一且可行，故全域最优。代回原效用得
\[V=\frac{\alpha^\alpha(1-\alpha)^{1-\alpha}m}{P_x^\alpha k_p^{1-\alpha}}。\]
回核 \(2y^*=z^*=t^*\)、完整预算和原效用刻度。\(m=0\) 时正价只容全零，\(V=0\)。旧AMGM证明保留为验算，不作为必须使用的工具。'''
# Search active objects for exact old variant answer, but preserve originals, history and signatures.
AD='方案/课堂执行/182范围自适应复验执行.json';oldvariant=at(load(AD),'/scopes/59/completeConditionVariant/teacherKeyAfterFrozenDraft')
for f in [AD,Q]:
 for path,s in walkleaf(load(f)):
  if s==oldvariant:
   ptr='/'+'/'.join(enc(k) for k in path)
   if isinstance(at(load(f),ptr.rsplit('/',1)[0]),dict):rw(f,ptr,variant,'同一已备条件变化题仅把原主法切换为pending已审边际路线，数值/题面/输出不动。')
# Ensure no duplicate target.
assert len({(o['file'],o['pointer']) for o in ops})==len(ops)
patch={'lesson':'R12段3当前方法联动差分','baseCommit':BASE,'note':'只补三份已审方法候选的当前发送/核答/复验重复字段；不改旧签字、原题、ID、分钟或学习事实。','ops':ops}
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
(OUT/'change_basis.json').write_text(json.dumps(basis,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'ops':len(ops),'files':sorted(set(o['file'] for o in ops))},ensure_ascii=False))
# General derivation is current teacher material metadata, unlike sourceMethodRef's old approval.
rw(F,'/lessons/4/segments/3/generalMethodDerivation/actualTeaching',at(load(F),'/lessons/4/segments/3/say'),'直接复用pending已审一般指数边际主法，避免当前actualTeaching仍只给AMGM。')
rw(F,'/lessons/4/segments/3/generalMethodDerivation/teacherCriterion',at(load(F),'/lessons/4/segments/3/expectedResponse'),'与已审同一当前核稿一致。')
rw(F,'/lessons/4/segments/3/generalMethodDerivation/identity','本轮主讲用已接通的每元边际条件与预算；旧加权工具推导保存在R12HistoricalBeforeRewrite，原sourceMethodRef只保旧验算来源，不批准本轮新稿。','保旧sourceMethodRef原身份，不篡改原非作者批准。')
# Current refined answer entries are referenced by feedbackFrameworkAfterExchange sources.
REFINE='资料/教学备课/R5完整复验/原问学生规范核答精练R5.json'
for ix in [0,23,24]:
 entry=load(REFINE)['entries'][ix]
 assert not entry.get('additionalLearningTaskIds')
 sids=[x['scopeId'] for x in entry['originalScopeOutputs']]
 new='\n\n'.join(answers[s]['answerMarkdown'] for s in sids)
 rw(REFINE,f'/entries/{ix}/answerMarkdown',new,'当前核答精练副本直接复用已审各scope answerMarkdown；无其他新增task，输出范围不变。')
 if 'answerSHA256' in entry:rw(REFINE,f'/entries/{ix}/answerSHA256',hashlib.sha256(new.encode()).hexdigest(),'仅重算该当前答案文本摘要，不是改旧审查签字。')
# Derived day16 paragraph is an actual teacher projection; keep synchronized if main rebind hasn't regenerated it.
md='资料/教学备课/逐日实施稿/第16天.md';raw=subprocess.run(['git','show',BASE+':'+md],cwd=ROOT,capture_output=True,check=True).stdout.decode('utf-8-sig')
old=at(load(P),'/plans/20/summaryAfterExchange');new=next(o['value'] for o in ops if o.get('file')==P and o.get('pointer')=='/plans/20/summaryAfterExchange')
assert raw.count(old)==1
ops.append({'op':'md_replace','file':md,'old':old,'new':new});basis.append({'file':md,'reason':'派生第16天教师实施稿当前收口必须与同一来源字段同步；主控若已重生可去掉此重复op。'})
patch['ops']=ops
(OUT/'patch.json').write_text(json.dumps(patch,ensure_ascii=False,indent=2)+'\n')
(OUT/'change_basis.json').write_text(json.dumps(basis,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'finalOps':len(ops)},ensure_ascii=False))
