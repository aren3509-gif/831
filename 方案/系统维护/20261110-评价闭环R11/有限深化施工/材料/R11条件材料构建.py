"""纯候选构建器。construct 不读写磁盘、不安装、不生成课堂事实或自授批准。"""
import copy
import hashlib
import json

SOURCE='方案/系统维护/20261110-评价闭环R11/有限深化施工/材料/十单元条件深化源.json'
SOURCE_DIR=SOURCE.rsplit('/',1)[0]
PUBLICATION='资料/教学备课/R11条件深化/十单元条件深化.json'
REG='方案/课堂执行/已审课堂活动登记R5.json'

def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
def digest(value): return hashlib.sha256(encoded(value)).hexdigest()
def sha(data): return hashlib.sha256(data).hexdigest()
def need(ok,message):
    if not ok: raise ValueError('R11条件材料：'+message)

def baseline_bindings(reg,stage_id):
    """绑定原必要活动的每一轮/完整原scope，而非仅最终stage的布尔值。"""
    found=[(ai,a,si,s) for ai,a in enumerate(reg['activities']) for si,s in enumerate(a['stages']) if s['stageId']==stage_id]
    need(len(found)==1,'原点stage不唯一/不存在：'+stage_id)
    ai,a,si,s=found[0]
    whole=(a['activityId'] in ['TOOL:T03.base:rate-power-chain-second','TOOL:T04.base','TEACH:W-M02-L06','TEACH:W-M03-L01','TEACH:W-M03-L04'] or s['kind']=='full-output-feedback')
    stage_ids={v['stageId'] for v in a['stages']} if whole else {stage_id}
    tasks=[(i,t) for i,t in enumerate(reg['learningTasks']) if t.get('checkStageId') in stage_ids]
    scopes={sid for st in a['stages'] for sid in st.get('scopeIds',[])} if whole else set(s.get('scopeIds',[]))
    bindings=[]
    for i,t in tasks:
        need(t.get('outputKeys') and t.get('writeStageId') and t.get('checkStageId'),'原task非完整契约')
        bindings.append(dict(kind='learning-task',taskId=t['taskId'],outputKeys=copy.deepcopy(t['outputKeys']),
          writeStageId=t['writeStageId'],freezeMilestoneId=t.get('freezeMilestoneId') or t.get('freezeStageId') or t['writeStageId']+'#END-FROZEN',
          checkStageId=t['checkStageId'],sourceTaskViewSHA256=digest(t),sourceRegistryPointer=f'/learningTasks/{i}',
          sourceRefs=copy.deepcopy(t.get('sourceRefs',[])),mustHaveActualFullDraft=True,mustCheckEveryOutput=True,mustBindSameAttemptVersion=True,mustPreserveHelpExposure=True))
    for i,route in enumerate(reg['scopeRoutes']):
        if route['scopeId'] not in scopes: continue
        b=route.get('completeBaseline') or route.get('originalFirst')
        need(b and route.get('outputKeys') and b.get('checkStageId'),'原scope缺完整基线')
        bindings.append(dict(kind='original-scope',scopeId=route['scopeId'],outputKeys=copy.deepcopy(route['outputKeys']),
          writeStageId=b['writeStageId'],freezeMilestoneId=b.get('freezeMilestoneId') or b['freezeStageId'],checkStageId=b['checkStageId'],
          sourceRouteViewSHA256=digest(route),sourceRegistryPointer=f'/scopeRoutes/{i}',sourceRefs=copy.deepcopy(route.get('currentSourceRefs',[])),
          mustHaveActualFullDraft=True,mustCheckEveryOutput=True,mustBindSameAttemptVersion=True,mustPreserveHelpExposure=True))
    need(bindings,'原点没有可核全输出来源：'+stage_id)
    return dict(originStageId=stage_id,activityId=a['activityId'],plannedBaselineDay=a['day'],
       stageContractSHA256=digest(s),stageRegistryPointer=f'/activities/{ai}/stages/{si}',
       sourceRefs=copy.deepcopy(s.get('sourceRefs',[])),requiredFullBaselines=bindings,
       admissionRule='全部实际同稿全输出正确核清、冻结/帮助/曝光绑定且仍有效；completedStages单项不足。',
       requiredOriginalGraphEvidence=('原住房两图真实附件及租购对象逐项正确' if a['activityId']=='TEACH:W-M05-L06' else None))

def construct(reg,read_bytes):
    """read_bytes 接收系统根相对POSIX路径，返回bytes；仅返回新增目录及拟发布bytes。"""
    before=encoded(reg)
    raw=read_bytes(SOURCE)
    src=json.loads(raw.decode('utf-8-sig'))
    need(src.get('status')=='author-complete-pending-independent-review','作者源未完整，不可构建')
    need(len(reg['activities'])==343,'仅适用当前343原活动基底')
    need(len(src['units'])==10 and len(src['rounds'])==22,'十单元/22整轮数量不符')
    need(not reg.get('R11ConditionalDepthUnits') and not reg.get('R11ConditionalDepthScenario'),'拒覆盖既有条件目录')
    source=copy.deepcopy(src)
    output_files={}
    for r in source['rounds']:
        need(set(r['roles'])=={'bridge','student','answer'},'每轮必须独立三角色')
        need(len(r['outputs'])==len(r['outputKeys']) and [v['key'] for v in r['outputs']]==r['outputKeys'],'本轮输出key不一致')
        need(all(isinstance(v['payload'],str) and len(v['payload'])>20 for v in r['roles'].values()),'角色正文空/不完整')
        need([v['kind'] for v in r['actions']]==['probe','bridge','write','freeze','check','return'],'动作序错误')
        need(sum(v['minutes'] for v in r['actions'])==r['minutes'],'本轮六动作费用不守恒')
        r['sourceBaselineBindings']=[baseline_bindings(reg,s) for s in r['sourceBaselineStageIds']]
        need(all(b['plannedBaselineDay']<=r['plannedDay'] for b in r['sourceBaselineBindings']),'新增段早于原点')
        anchors=[s for a in reg['activities'] for s in a['stages'] if s['stageId']==r['afterStageId']]
        need(len(anchors)==1,'插入锚点不存在')
        if r['taskId']=='R11-D20-U10-B':
            need(r['afterStageId']=='MIX:C1:CHECK#R5-CURRENT','U10B必须混合CHECK之后')
            r['additionalActualPrerequisite']='MIX:C1真实核答已结束且其本题基础未失效；原混合两稿结果保真，不用本题回填。'
        if r.get('teacherFigure'):
            fig=r['teacherFigure']; data=read_bytes(SOURCE_DIR+'/'+fig['localSource'])
            fig['sha256']=sha(data); output_files[fig['publicationFile']]=data
            r['roles']['bridge']['figureDisplays']=[dict(file=fig['publicationFile'],sha256=fig['sha256'],displayAt=fig['displayAt'],role='teacher',studentAttachment=False)]
        r['reviewEvidence']=dict(status='author-pending-independent-review',independentReview=False)
    # 先封签来源物，再仅给目录添加引用，避免自引用文件哈希。
    pub=(json.dumps(source,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    output_files[PUBLICATION]=pub
    rounds=copy.deepcopy(source['rounds'])
    for i,r in enumerate(rounds):
        for role,m in r['roles'].items():
            m['materialId']=r['taskId']+':'+role
            m['sourceRefs']=[dict(file=PUBLICATION,jsonPointer=f'/rounds/{i}/roles/{role}/payload',sha256=sha(pub),valueSHA256=sha(m['payload'].encode('utf-8')),valueHashEncoding='UTF8原字符串')]
            m['reviewEvidence']=dict(status='author-pending-independent-review',independentReview=False)
            m['ordinaryReleaseAllowed']=False
            m['onlyTrustedEntry']='prepare-conditional-depth-probe / begin-extension-action'
    units=[]
    for u in source['units']:
        unit=copy.deepcopy(u); unit['rounds']=[r for r in rounds if r['unitId']==u['unitId']]
        need(sum(r['minutes'] for r in unit['rounds'])==20,'单元不是20分钟')
        unit['reviewEvidence']=dict(status='author-pending-independent-review',independentReview=False)
        unit['fixedActivity']=False; unit['fixedTask']=False
        units.append(unit)
    scenario=dict(scenarioId='R11-D20-TEN-UNITS-350',status='author-pending-independent-review',reviewEvidence=dict(status='author-pending-independent-review',independentReview=False),
      totalConditionalMinutes=200,generalWaitMinutesPerDayAdditional=5,generalWaitDays=30,generalWaitMinutesAdditional=150,
      totalScenarioMinutes=350,includedActionModelWaitMinutes=11,plannedConditionalWorkMinutes=189,
      sourceFile=PUBLICATION,sourceSHA256=sha(pub),authorSourceFile=SOURCE,authorSourceSHA256=sha(raw),
      addsFixedActivities=0,addsFixedTasks=0,formalStarted=False,studentFacts=None,
      sourceBaselineRegistryViewSHA256=digest(dict(activities=reg['activities'],learningTasks=reg['learningTasks'],scopeRoutes=reg['scopeRoutes'])),
      ordinaryMaterialsUnaffected=True,onlyConditionalTrustedRelease=True,
      runtimeStatus='not-executed-material-contract-only',
      waitRule='每轮bridge/check各含.25共11；另30个不重叠真实时间段各5，共150；任何观察只扣一次。',
      applicability='原必要任务全输出实际正确仍成立；新增条件接手困难真实触发，不预写失败，原关系失效转原task补救。',
      noGuarantee='点估有限时钟序列；不是个人实测，也不保证任意失败；实际超时保稿与未完，不压写核。')
    need(sum(r['minutes'] for r in rounds)==200,'22轮不合200')
    need(encoded(reg)==before,'构建修改了输入登记')
    return dict(registryAdditions=dict(R11ConditionalDepthUnits=units,R11ConditionalDepthScenario=scenario),outputs=output_files)
