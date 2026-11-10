"""R10共因补救可信门：先付A1检查费，桥接前核持久教师审单。

install(namespace)只包装现有recovery API；没有R10规格的旧路径原样保留。
数学原因由可信教师实读判断；本模块只核原稿/原行/材料/方案/计时及审单绑定。
不写原稿，不授成绩。真实审单保存只能由可信教师端经锁/CAS入口调用。
"""
from pathlib import Path
import copy
import hashlib
import json

ALLOWED_TASKS={
    'GUIDED:R5-W-M02-L03-TEACH-02','GUIDED:R5-W-M02-L03-TEACH-03',
    'GUIDED:R5-W-M05-L06-TEACH-02','GUIDED:R5-W-M05-L06-TEACH-03'}
ADMISSION='R10GroupedAdmission'


def digest(v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def value_hash(v):
    return hashlib.sha256(v.encode()).hexdigest() if isinstance(v,str) else digest(v)


def require(ok, message):
    if not ok:raise ValueError('R10共因审单：'+message)


def reason(v):
    return isinstance(v,str) and bool(v.strip()) and v.strip().lower() not in {
        'true','false','yes','ok','pass','correct','checked','通过','正确','已核','同因','同一原因'}


def pointer(v,p):
    require(isinstance(p,str) and (p=='' or p.startswith('/')),'来源缺准确JSON指针')
    for k in p.strip('/').split('/') if p else []:
        k=k.replace('~1','/').replace('~0','~');v=v[int(k)] if isinstance(v,list) else v[k]
    return v


def select_spec(registry,proposal):
    specs=registry.get('R10GroupedRecoverySpecs')
    if not specs:return None
    mats={m['materialId']:m for m in registry.get('materials',[])}
    selected=[a.get('materialId') for a in proposal.get('unfinishedActions',[])]
    grouped=[mats.get(mid,{}) for mid in selected if str(mid).startswith('R10:GROUP:') or mats.get(mid,{}).get('requiresTrustedSemanticReview')]
    if not grouped:return None
    require(len(grouped)==len(selected),'不能把R10与普通补救材料混成一份方案')
    choices=[s for s in specs if s.get('originStageId')==proposal.get('originStageId')]
    require(len(choices)==1,'所选材料没有唯一当前共因规格')
    spec=choices[0]
    require(spec.get('taskId') in ALLOWED_TASKS,'只准已列明四个task')
    expected=set(spec.get('materialIds',[]));inspect_ids={mid for mid in expected if mats.get(mid,{}).get('role')=='recovery-inspect'}
    require(len(inspect_ids)==1 and set(selected) in (expected,expected-inspect_ids) and len(selected)==len(set(selected)), '所选动作材料集合与规格不一致')
    require(all(m.get('groupedRecoveryTaskId')==spec['taskId'] and m.get('requiresTrustedSemanticReview') is True for m in grouped),'材料task身份或可信审单门缺失')
    require(spec.get('requiredCauseLineIds') and isinstance(spec.get('preservedOutputRequirements'),list), '缺真实原行与保留输出规格，须先补可信登记')
    return spec


def read_material_bindings(registry,proposal,root):
    mats={m['materialId']:m for m in registry['materials']};result=[]
    for action in proposal['unfinishedActions']:
        m=mats[action['materialId']];refs=[]
        require(m.get('sourceRefs'),'所选桥/局部材料缺实际来源')
        for ref in m['sourceRefs']:
            file=ref.get('file');require(isinstance(file,str),'材料来源缺文件')
            path=(root/file).resolve();require(path.is_relative_to(root.resolve()) and path.is_file(),'材料实际文件不在可信根或不存在')
            raw=path.read_bytes();fh=hashlib.sha256(raw).hexdigest()
            require(ref.get('sha256')==fh,'材料文件已变，不能沿旧审单')
            sub=pointer(json.loads(raw.decode('utf-8-sig')),ref.get('jsonPointer'))
            require(ref.get('valueSHA256')==value_hash(sub),'材料指针值已变')
            require(sub==m.get('payload'),'登记payload与实际角色来源不同')
            refs.append(dict(file=file,jsonPointer=ref['jsonPointer'],sha256=fh,valueSHA256=value_hash(sub)))
        result.append(dict(materialId=m['materialId'],materialObjectSHA256=digest(m),sourceRefs=refs))
    return result


def source_binding(rt,registry,runtime,proposal,spec):
    task=next((t for t in registry['learningTasks'] if t['taskId']==spec['taskId']),None)
    require(task and task['checkStageId']==proposal['originStageId'],'原task或核答阶段不符')
    validator=getattr(rt,'validate_registered_frozen_draft',None)
    require(callable(validator),'现基接口缺可信原冻结稿核验，须先接入')
    errors=validator(registry,runtime,task['writeStageId'],task['freezeMilestoneId'],expected_task_id=task['taskId'])
    require(not errors,'；'.join(errors))
    failure=runtime.get('recoveryFailures',{}).get(proposal['originStageId'],{})
    require(failure.get('actualFailureEvidence') and failure.get('resolved') is not True and failure.get('failureId')==proposal.get('failureId'),'当前failure缺失/已解决/被替换')
    active=runtime.get('activeAttempts',{}).get(task['writeStageId'],{})
    draft=runtime.get('frozenDrafts',{}).get(task['freezeMilestoneId'],{})
    require(active.get('attemptId') and draft.get('taskBinding',{}).get('attemptId')==active['attemptId'],'换了原attempt')
    return dict(taskId=task['taskId'],originStageId=proposal['originStageId'],failureId=failure['failureId'],
        failureObjectSHA256=digest(failure),sourceConfigSHA256=registry['sourceConfigSHA256'],
        sourceWriteStageId=task['writeStageId'],
        sourceAttemptId=active['attemptId'],sourceFreezeMilestoneId=task['freezeMilestoneId'],
        sourceDraftVersionId=draft['draftVersionId'],sourceDraftContentSHA256=draft['draftContentSHA256'],
        sourceDraftFingerprint=digest(draft),sourceMessageId=draft['studentMessage']['messageId'],
        sourceTaskBindingSHA256=digest(draft['taskBinding'])),draft


def trusted_attachment_observation(attachment,ref,api,runtime):
    """读取可信教师已付审单的图观察，并从维护根重读实际图字节。"""
    observation=runtime.get('R10AttachmentInspections',{}).get(ref.get('inspectionId'),{})
    require(observation and observation.get('trustedTeacherObservation') is True,'附件无可信教师实际检视记录')
    require(observation.get('sourceRef')==attachment.get('sourceRef') and observation.get('sourceSHA256')==attachment.get('sha256'),'附件观察不属原冻结图')
    root=Path(api.get('R10SourceRoot',api['B'])).resolve()
    source=attachment.get('sourceRef');require(isinstance(source,str),'附件须根内稳定文件来源')
    path=(root/source).resolve();require(path.is_relative_to(root) and path.is_file(),'附件实际字节不在可信根或不存在')
    raw=path.read_bytes();require(hashlib.sha256(raw).hexdigest()==attachment['sha256'],'附件实际字节已变')
    require(observation.get('observationSHA256')==digest({k:v for k,v in observation.items() if k!='observationSHA256'}),'可信附件观察被改写')
    return dict(observation,bytes=raw)


def with_attachment_observations(runtime,observations,identity,cid,cost):
    """接受或拒合并都在同一已付检查事务保首次真实附件观察。"""
    new=copy.deepcopy(runtime)
    for observation in observations:
        require(isinstance(observation,dict) and observation.get('inspectionId') and reason(observation.get('inspectionEvidence')),'可信附件观察缺ID或实际检视依据')
        for key,value in identity.items():require(observation.get(key)==value,'附件检视换了原稿身份：'+key)
        require(observation.get('trustedTeacherObservation') is True and reason(observation.get('text')) and observation.get('page') is not None and observation.get('region'),'附件观察缺实际文字/页区域')
        require(observation.get('continuationId')==cid and observation.get('costBinding')==cost,'附件检视没有归属本次已付检查')
        items=new.setdefault('R10AttachmentInspections',{});key=observation['inspectionId']
        saved=dict(copy.deepcopy(observation));saved['observationSHA256']=digest(observation)
        require(key not in items or items[key]==saved,'同ID附件观察不能覆盖历史')
        items[key]=saved
    return new


def validate_lines(refs,draft,api,runtime):
    require(isinstance(refs,list) and refs,'缺实际原行，bool/标签/行号不能代替')
    for ref in refs:
        require(isinstance(ref,dict),'原行引用不是对象')
        if ref.get('kind')=='draft':
            text=draft.get('actualDraft');start,end=ref.get('start'),ref.get('end')
            require(isinstance(text,str) and type(start) is int and type(end) is int and 0<=start<end<=len(text),'原行范围越界或缺原文')
            actual=text[start:end]
        elif ref.get('kind')=='attachment':
            # 图片/PDF原文不能由请求自报转录冒充。可信端须提供实际附件读取/检视
            # 适配器；没有适配器明确拒绝，而非拿mock bool补齐证据。
            reader=api.get('R10ReadTrustedAttachment')
            index=ref.get('attachmentIndex');attachments=draft.get('attachmentRefs',[])
            require(type(index) is int and 0<=index<len(attachments),'附件索引不属于原稿')
            attachment=attachments[index]
            observed=(reader(copy.deepcopy(attachment),copy.deepcopy(ref)) if callable(reader) else trusted_attachment_observation(attachment,ref,api,runtime))
            require(isinstance(observed,dict) and isinstance(observed.get('bytes'),bytes),'可信附件读取未返回实际字节')
            require(hashlib.sha256(observed['bytes']).hexdigest()==attachment.get('sha256')==ref.get('sourceSHA256'),'附件字节/原稿绑定/审单hash不符')
            require(attachment.get('sourceRef')==ref.get('sourceRef') and observed.get('sourceRef')==ref.get('sourceRef'),'换了附件来源')
            require(ref.get('page') is not None and ref.get('region') and reason(observed.get('inspectionEvidence')),'附件缺真实页区域检视依据')
            require(observed.get('page')==ref['page'] and observed.get('region')==ref['region'],'附件页/区域不符')
            actual=observed.get('text');require(isinstance(actual,str) and actual,'缺可信实际转录')
        else:raise ValueError('R10共因审单：未知原行来源')
        require(ref.get('text')==actual and ref.get('textSHA256')==hashlib.sha256(actual.encode()).hexdigest(),'原行文本/偏移/指纹不符')


def inspection_chunks(record,registry,required=True):
    mats={m['materialId']:m for m in registry['materials']}
    actions={a['actionId']:a for a in record['proposal']['unfinishedActions']}
    chunks=[c for f in record['fragments'] for c in f['chunks']]
    chosen=[c for c in chunks if mats[actions[c['actionId']]['materialId']]['role']=='recovery-inspect']
    if not chosen and not required:return None
    require(len(chosen)==1 and chunks[0]['chunkId']==chosen[0]['chunkId'],'A1必须为唯一首个付费检查片段')
    return chosen[0]


def validate_cost_binding(rt,registry,runtime,cid,semantic,task):
    cost=semantic.get('costBinding',{});record=runtime.get('continuations',{}).get(cid,{})
    if cost.get('kind')=='inspect':
        chunk=inspection_chunks(record,registry);key=chunk['chunkId']
        require(cost.get('continuationId')==cid and cost.get('chunkId')==key,'审因费用未绑本CID的A1')
        require(rt.chunk_done(record,chunk),'A1实际检查/计时/边界尚未完成，不得释放bridge')
        require(cost.get('inspectionTimingSHA256')==digest(record.get('chunkTimingEvidence',{}).get(key)), 'A1实际计时依据漂移')
        require(cost.get('inspectionCompletionSHA256')==digest(record.get('chunkCompletionEvidence',{}).get(key)),'A1实际检查边界漂移')
        require(record.get('chunkSpentNetMinutes',{}).get(key,0)>0,'审因检查不能免费')
    elif cost.get('kind')=='prior-check':
        # 当前普通CHECK没有本分支所需的已审可信生产者；本轮一律保A1付费。
        # 下方旧字段核验只保设计历史，不能靠手填assessmentSessions免单。
        raise ValueError('R10共因审单：prior-check本轮未开放；必须实际支付A1检查，不能手填原CHECK免单')
        if record:require(inspection_chunks(record,registry,required=False) is None,'已付CHECK因果检查不能再预约/收费同一A1')
        # 旧CHECK只有完整的真实评估及其时钟链可供引用；缺字段须先可信保存。
        sid=task['checkStageId'];assessment=runtime.get('assessmentSessions',{}).get(cost.get('assessmentSessionId'),{})
        require(assessment and assessment.get('stageId')==sid and assessment.get('sourceAttemptId')==semantic['sourceAttemptId'],'原CHECK评估未绑定原attempt/阶段')
        require(assessment.get('sourceDraftContentSHA256')==semantic['sourceDraftContentSHA256'] and assessment.get('sourceDraftFingerprint')==semantic['sourceDraftFingerprint'],'原CHECK评估没绑这份真实原稿')
        require(cost.get('assessmentSHA256')==digest(assessment) and reason(assessment.get('actualSourceInspection')),'原CHECK未有完整实读评估')
        timing=runtime.get('stageTimingEvidence',{}).get(sid)
        require(runtime.get('stageSpentNetMinutes',{}).get(sid,0)>0 and timing and cost.get('stageTimingSHA256')==digest(timing),'原CHECK缺已付真实计时')
        body={k:semantic.get(k) for k in ('teacherExpressionChecked','teacherExpressionEvidence','causeId',
            'causeLineChecks','otherOutputChecks','teacherReviewEvidence')}
        require(assessment.get('groupedCauseReview')==body and assessment.get('groupedCauseReviewSHA256')==digest(body),'原CHECK没有这份完整因果判读，不能追补为免费已审')
    else:raise ValueError('R10共因审单：必须归属已付A1或原已付CHECK，不准免费前置审因')


def validate_semantic(rt,registry,runtime,cid,proposal,spec,api,identity,materials):
    review=runtime.get('continuationReviews',{}).get(cid,{})
    semantic=review.get('semanticReview',{})
    require(isinstance(semantic,dict) and semantic.get('schemaVersion')==1,'未保存可信semanticReview')
    for key,value in identity.items():require(semantic.get(key)==value,'审单源绑定漂移：'+key)
    require(semantic.get('continuationId')==cid and semantic.get('proposalSHA256')==digest(proposal),'错CID/改proposal')
    require(semantic.get('registrationRecoveryRevision')==review.get('runtimeRecoveryRevision'),'审单未绑定原预约版本')
    require(semantic.get('runtimeRecoveryRevision')==review.get('semanticReviewSavedAtRecoveryRevision') and
        review.get('semanticReviewSHA256')==digest(semantic),'语义审单未经可信保存或保存版本漂移')
    require(semantic.get('selectedMaterials')==materials,'换桥/换局部材料或材料字节漂移')
    require(semantic.get('causeId')==spec.get('causeId') and reason(semantic.get('teacherReviewEvidence')),'缺可信教师实际因果判读理由')
    draft=runtime['frozenDrafts'][identity['sourceFreezeMilestoneId']]
    require(semantic.get('teacherExpressionChecked') is True,'未先核教师表达')
    expression=semantic.get('teacherExpressionEvidence',{})
    require(reason(expression.get('reason')),'教师表达检查缺具体理由')
    validate_lines(expression.get('lineRefs'),draft,api,runtime)
    lines=semantic.get('causeLineChecks',[])
    require(len(lines)==len(spec['requiredCauseLineIds']) and {x.get('lineId') for x in lines}==set(spec['requiredCauseLineIds']),'共因审单少原行或重复行')
    for check in lines:
        validate_lines(check.get('lineRefs'),draft,api,runtime)
        require(reason(check.get('reason')) and check['reason'] not in {check.get('lineId'),spec.get('causeId')},'原行缺实际推理理由，单填标签不成立')
    expected={x['requirementId'] for x in spec['preservedOutputRequirements']}
    others=semantic.get('otherOutputChecks',[])
    require(len(others)==len(expected) and {x.get('requirementId') for x in others}==expected,'其余保留原输出未逐项核完整正确')
    for check in others:
        require(check.get('status')=='correct' and reason(check.get('reason')),'保留正确行缺实读理由')
        validate_lines(check.get('lineRefs'),draft,api,runtime)
    if spec.get('segmentId')=='H02':
        require(len(draft.get('attachmentRefs',[]))==2,'住房两张实际原图不存在，不能按局部标注方案放行')
        graph_checks=[x for x in others if x['requirementId'] in ('preserved-supply-only','preserved-demand-only')]
        graph_indices={ref.get('attachmentIndex') for x in graph_checks for ref in x.get('lineRefs',[]) if ref.get('kind')=='attachment'}
        require(graph_indices=={0,1},'两张图的固定曲线/旧新交点须分别实际检视，文字声称有图不代图')
        for x in graph_checks:
            for ref in x.get('lineRefs',[]):
                if ref.get('kind')!='attachment':continue
                observation=runtime.get('R10AttachmentInspections',{}).get(ref.get('inspectionId'),{})
                require(observation.get('axisLabelState') in ('generic-pq','purchase-price-and-home-quantity'),'图内对象轴标签实际错误或未核，不准按保图局部解释分支，须另审有价图稿方案')
                require(reason(observation.get('axisLabelInspectionReason')),'缺实际图内标签检视理由')
    task=next(t for t in registry['learningTasks'] if t['taskId']==spec['taskId'])
    validate_cost_binding(rt,registry,runtime,cid,semantic,task)
    return semantic


def install(api):
    rt=api['recovery'];root=Path(api.get('R10SourceRoot',api['B']))
    require(not getattr(rt,'_r10_grouped_guard_installed',False),'重复安装可信门')
    old_register,old_begin,old_finish,old_close=rt.register_reviewed,rt.begin_execution,rt.finish_execution,rt.close_reviewed

    def registered_identity(registry,runtime,cid):
        record=runtime.get('continuations',{}).get(cid,{})
        require(not str(record.get('status','')).startswith('cancelled'),'已取消CID不能重进补救')
        review=runtime.get('continuationReviews',{}).get(cid,{})
        proposal=record.get('proposal',review.get('proposal',{}))
        spec=select_spec(registry,proposal)
        if not spec:
            require(not record.get(ADMISSION),'已登记R10不能改为普通方案绕门')
            return None
        require(review.get('proposal')==proposal and review.get('proposalSHA256')==digest(proposal),'预约方案与持久审单不一致')
        identity,draft=source_binding(rt,registry,runtime,proposal,spec)
        materials=read_material_bindings(registry,proposal,root)
        admission=record.get(ADMISSION)
        require(isinstance(admission,dict),'R10缺登记身份快照')
        require(admission.get('identity')==identity and admission.get('selectedMaterials')==materials and admission.get('proposalSHA256')==digest(proposal),'登记后failure/原稿/材料/方案漂移')
        require(admission.get('registrationRecoveryRevision')==review.get('runtimeRecoveryRevision'),'登记审单版本被换')
        return record,review,proposal,spec,identity,materials

    def register(registry,runtime,cid):
        review=runtime.get('continuationReviews',{}).get(cid,{})
        proposal=review.get('proposal',{});spec=select_spec(registry,proposal)
        if spec is None:return old_register(registry,runtime,cid)
        require(review.get('runtimeRecoveryRevision')==runtime.get('recoveryRevision',0),'登记审单已过期')
        identity,_=source_binding(rt,registry,runtime,proposal,spec)
        materials=read_material_bindings(registry,proposal,root)
        mats={m['materialId']:m for m in registry['materials']}
        has_inspect=any(mats[a['materialId']]['role']=='recovery-inspect' for a in proposal['unfinishedActions'])
        if not has_inspect:
            require(review.get('semanticReview',{}).get('costBinding',{}).get('kind')=='prior-check','省A1须有原已付CHECK完整因果审单，不接受bool豁免')
            validate_semantic(rt,registry,runtime,cid,proposal,spec,api,identity,materials)
        new=old_register(registry,runtime,cid)
        new['continuations'][cid][ADMISSION]=dict(identity=identity,selectedMaterials=materials,
            proposalSHA256=digest(proposal),registrationRecoveryRevision=review['runtimeRecoveryRevision'],
            authority='仅预约/授权A1检查；不是数学因果已审、补救已成或成绩')
        if has_inspect:inspection_chunks(new['continuations'][cid],registry)
        else:new['continuations'][cid]['R10SemanticReviewSHA256']=digest(review['semanticReview'])
        return new

    def begin(registry,runtime,request,gate_check):
        cid=request.get('continuationId');data=registered_identity(registry,runtime,cid) if cid else None
        if data:
            record,review,proposal,spec,identity,materials=data
            inspect=inspection_chunks(record,registry,required=False)
            if inspect is None or request.get('chunkId')!=inspect['chunkId']:
                semantic=validate_semantic(rt,registry,runtime,cid,proposal,spec,api,identity,materials)
                require(record.get('R10SemanticReviewSHA256') in (None,digest(semantic)),'开始后语义审单被换')
        new=old_begin(registry,runtime,request,gate_check)
        if data:
            if inspect is None or request.get('chunkId')!=inspect['chunkId']:
                new['continuations'][cid]['R10SemanticReviewSHA256']=digest(semantic)
            new['recoveryActiveExecution']['R10GroupedAdmissionSHA256']=digest(record[ADMISSION])
        return new

    def finish(registry,runtime,timing,checkpoint):
        active=runtime.get('recoveryActiveExecution',{});cid=active.get('continuationId')
        data=registered_identity(registry,runtime,cid) if cid else None
        if data:
            record,review,proposal,spec,identity,materials=data
            require(active.get('R10GroupedAdmissionSHA256')==digest(record[ADMISSION]),'begin后登记快照漂移')
            inspect=inspection_chunks(record,registry,required=False)
            if inspect is None or active.get('chunkId')!=inspect['chunkId']:
                semantic=validate_semantic(rt,registry,runtime,cid,proposal,spec,api,identity,materials)
                require(record.get('R10SemanticReviewSHA256')==digest(semantic),'begin后审单/原行/桥漂移')
        return old_finish(registry,runtime,timing,checkpoint)

    def save_in_runtime(registry,runtime,cid,semantic_review):
        """可信事务内部纯变换；调用者负责已持同一运行锁/CAS，非学生request。"""
        if cid in runtime.get('continuations',{}):
            data=registered_identity(registry,runtime,cid);require(data is not None,'只接R10登记的四task审单')
            record,review,proposal,spec,identity,materials=data
        else:
            record={};review=runtime.get('continuationReviews',{}).get(cid,{})
            proposal=review.get('proposal',{});spec=select_spec(registry,proposal)
            require(spec is not None and semantic_review.get('costBinding',{}).get('kind')=='prior-check','未预约只能可信引用原已付CHECK，不能免费先审共因')
            identity,_=source_binding(rt,registry,runtime,proposal,spec)
            materials=read_material_bindings(registry,proposal,root)
            mats={m['materialId']:m for m in registry['materials']}
            require(not any(mats[a['materialId']]['role']=='recovery-inspect' for a in proposal['unfinishedActions']),'原CHECK已付检查不得再次预约同一A1')
        require(not record.get('R10SemanticReviewSHA256'),'bridge已开始，不能改写已用审单')
        require(not runtime.get('recoveryActiveExecution'),'先保存并付当前A1实际检查，再提交审单')
        require(semantic_review.get('runtimeRecoveryRevision')==runtime.get('recoveryRevision',0),'审单不是当前运行版本')
        new=with_attachment_observations(runtime,semantic_review.get('attachmentObservations',[]),identity,cid,semantic_review.get('costBinding'))
        new['continuationReviews'][cid]['semanticReview']=copy.deepcopy(semantic_review)
        new['continuationReviews'][cid]['semanticReviewSavedAtRecoveryRevision']=runtime.get('recoveryRevision',0)
        new['continuationReviews'][cid]['semanticReviewSHA256']=digest(semantic_review)
        validate_semantic(rt,registry,new,cid,proposal,spec,api,identity,materials)
        return new

    def cancel_in_runtime(registry,runtime,cid,rejection):
        """A1实查不适用：保已付检查、退未开始预约，不伪造完成动作。"""
        data=registered_identity(registry,runtime,cid);require(data is not None,'无本次R10预约')
        record,review,proposal,spec,identity,materials=data
        require(not runtime.get('recoveryActiveExecution') and not record.get('R10SemanticReviewSHA256'),'先结束A1；bridge开始后不能走未开始取消')
        for key,value in identity.items():require(rejection.get(key)==value,'取消未绑定原真实断点：'+key)
        require(rejection.get('continuationId')==cid and rejection.get('proposalSHA256')==digest(proposal) and
            rejection.get('decision')=='inapplicable' and reason(rejection.get('teacherReviewEvidence')),'缺真实拒合并判读')
        require(rejection.get('runtimeRecoveryRevision')==runtime.get('recoveryRevision',0),'取消审单已过期')
        runtime=with_attachment_observations(runtime,rejection.get('attachmentObservations',[]),identity,cid,rejection.get('costBinding'))
        draft=runtime['frozenDrafts'][identity['sourceFreezeMilestoneId']]
        lines=rejection.get('causeLineChecks',[])
        require(len(lines)==len(spec['requiredCauseLineIds']) and {x.get('lineId') for x in lines}==set(spec['requiredCauseLineIds']),'拒合并仍须逐原行说明')
        for line in lines:
            validate_lines(line.get('lineRefs'),draft,api,runtime);require(reason(line.get('reason')),'拒合并缺实际理由')
        task=next(t for t in registry['learningTasks'] if t['taskId']==spec['taskId'])
        validate_cost_binding(rt,registry,runtime,cid,rejection,task)
        inspect=inspection_chunks(record,registry)
        require(len(record['fragments'])==1,'本最小取消仅接当前单日单槽，其他形态须另审')
        frag=record['fragments'][0]
        for chunk in frag['chunks']:
            if chunk['chunkId']!=inspect['chunkId']:
                require(not record.get('chunkSpentNetMinutes',{}).get(chunk['chunkId']) and
                    not record.get('chunkTimingEvidence',{}).get(chunk['chunkId']) and
                    not record.get('chunkCompletionEvidence',{}).get(chunk['chunkId']), '后续片段已经发生，不能冒未开始退还')
        require(rt.chunk_done(record,inspect),'检查片段未实际付完和保存边界')
        new=copy.deepcopy(runtime);rec=new['continuations'][cid]
        rec['historicalR10CancelledReservation']=dict(proposal=copy.deepcopy(proposal),proposalSHA256=digest(proposal),
            fragments=copy.deepcopy(record['fragments']),admission=copy.deepcopy(record[ADMISSION]),rejection=copy.deepcopy(rejection),
            meaning='未开始桥/改稿/核答取消；原检查费用保真，不授补救完成')
        selected=copy.deepcopy(proposal['slots'][0]);selected['chunks']=[copy.deepcopy(inspect)]
        selected['minutes']=inspect['minutes'];selected['actionMinutes']={inspect['actionId']:inspect['minutes']}
        rec['proposal']['slots']=[selected]
        rec['proposal']['unfinishedActions']=[a for a in rec['proposal']['unfinishedActions'] if a['actionId']==inspect['actionId']]
        rec['proposalSHA256']=digest(rec['proposal'])
        rec['fragments']=[dict(eventId=cid+':SLOT:1',budgetSlotId=selected['budgetSlotId'],day=selected['day'],
            minutes=selected['minutes'],beforeEventId=selected['beforeEventId'],chunks=selected['chunks'],
            originStageId=proposal['originStageId'],continuationId=cid)]
        returned=frag['minutes']-inspect['minutes'];events=new['recoverySchedule'][str(frag['day'])]
        next(e for e in events if e['eventId']==frag['eventId'])['minutes']-=returned
        next(e for e in events if e['eventId']==frag['budgetSlotId'])['minutes']+=returned
        new['continuationSlotReservations'][frag['budgetSlotId']][cid]=0
        rec['status']='cancelled-inapplicable';new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
        # 不改任何failure、原稿、实际已付计时、recoveredStageReadiness或成绩字段。
        problems=rt.check_runtime_schedule(registry,new);require(not problems,'；'.join(problems))
        return new

    def commit(expected_runtime_sha256,cid,semantic_review,decision='accept'):
        """可信教师端保存，不暴露为学生request字段；与R8相同锁/CAS边界。"""
        admission=api['inspect_current']()
        require(admission.get('allowed') is True,'当前未准入，不能持久保存课堂审单')
        regpath=Path(api['B'])/'方案/课堂执行/已审课堂活动登记R5.json'
        raw=regpath.read_bytes();registry=json.loads(raw.decode('utf-8-sig'));registry_sha=hashlib.sha256(raw).hexdigest()
        control_paths=[Path(api['B'])/'方案/课堂执行/R5当前升级准入.json',Path(api['B'])/'当前版本.json']
        require(all(p.is_file() for p in control_paths),'缺当前准入/版本控制，不准保存')
        controls={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in control_paths}
        def current_admission():
            require(all(p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==value for p,value in controls.items()),'等锁/事务期间准入或版本控制已变')
            require(api['inspect_current']().get('allowed') is True,'锁内当前准入已关闭或实际来源已变')
            require(all(hashlib.sha256(p.read_bytes()).hexdigest()==value for p,value in controls.items()),'重核准入期间版本控制已变')
        def mutate(runtime):
            current_admission()
            auth=runtime.get('authorization',{})
            require(runtime.get('formalStarted') is True and auth.get('explicitFormalStart') is True and auth.get('grantedAfterUpgrade') is True and auth.get('sourceUserMessage'),'缺本轮真实正式开课授权')
            require(not rt.check_clock(runtime),'当前真实计时未核清')
            require(hashlib.sha256(regpath.read_bytes()).hexdigest()==registry_sha,'可信保存前登记已变')
            require(decision in ('accept','inapplicable'),'未知可信审单决定')
            new=(save_in_runtime if decision=='accept' else cancel_in_runtime)(registry,runtime,cid,semantic_review)
            require(hashlib.sha256(regpath.read_bytes()).hexdigest()==registry_sha,'提交前登记已变')
            current_admission()
            return new
        return rt.atomic_runtime_update(Path(api['B'])/'方案/课堂执行/正式课堂运行证据R5.json',expected_runtime_sha256,mutate)

    def close(registry,runtime,cid,round_feedback_validator=None,final_submission_check=None):
        data=registered_identity(registry,runtime,cid)
        if data:
            record,review,proposal,spec,identity,materials=data
            semantic=validate_semantic(rt,registry,runtime,cid,proposal,spec,api,identity,materials)
            require(record.get('R10SemanticReviewSHA256')==digest(semantic),'关闭前审单失效或从未开始桥接')
            if spec.get('segmentId')=='H02':
                completion=runtime.get('continuationCompletionReviews',{}).get(cid,{})
                local=runtime.get('frozenDrafts',{}).get(completion.get('actualRecoveryDraft',{}).get('key'),{})
                original=runtime['frozenDrafts'][identity['sourceFreezeMilestoneId']]
                require(local.get('attachmentRefs')==original.get('attachmentRefs'),'本局部标注方案须保两张已对原图；改图须另审有价图稿方案')
                graph_checks=completion.get('graphReturnChecks',[])
                require(len(graph_checks)==2 and {x.get('attachmentIndex') for x in graph_checks}=={0,1},'住房返回须分别核两张实际图')
                for graph in graph_checks:
                    require(graph.get('localDraftContentSHA256')==local.get('draftContentSHA256') and reason(graph.get('axisAndObjectReason')) and reason(graph.get('pointsAndFixedCurveReason')),'返回图检视缺当前新稿/对象轴/旧新点/固定曲线理由')
                    index=graph['attachmentIndex'];ref=graph.get('originalInspectionRef',{})
                    require(ref.get('attachmentIndex')==index and ref.get('kind')=='attachment','返回图未指本张原检视')
                    validate_lines([ref],original,api,runtime)
                    interpretation=graph.get('currentAxisInterpretationRefs',[])
                    require(interpretation and all(x.get('kind')=='draft' for x in interpretation),'返回必须指实际新稿对象轴解释，教师理由不能代实际标注')
                    validate_lines(interpretation,local,api,runtime)
        return old_close(registry,runtime,cid,round_feedback_validator,final_submission_check)

    rt.register_reviewed,rt.begin_execution,rt.finish_execution,rt.close_reviewed=register,begin,finish,close
    rt._r10_grouped_guard_installed=True
    api['commit_trusted_r10_group_review']=commit
    api['R10GroupedReviewValidation']=dict(registeredIdentity=registered_identity,
        saveInLockedRuntime=save_in_runtime,
        cancelInLockedRuntime=cancel_in_runtime,
        validateSemantic=lambda reg,run,cid:validate_semantic(rt,reg,run,cid,*registered_identity(reg,run,cid)[2:4],api,*registered_identity(reg,run,cid)[4:]))
