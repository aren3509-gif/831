"""完整工具结束后的真实余时回收。静态教学预算不改；运行日表同池守恒。

只开放有完整 currentToolRoundAssembly 的工具；原问活动及整卷不得按任务子集回收。
可信端须先保存实读审单，外层沿原运行锁/CAS调用；本模块不写文件或学习成绩。
"""
import copy
import hashlib
import json
from pathlib import Path


def digest(v):
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError('R10真实余时：' + message)


def reason(v):
    return isinstance(v, str) and bool(v.strip()) and v.strip().lower() not in {'true','yes','ok','pass','correct','通过','正确','已核'}


def install(api):
    rt = api['recovery']
    require(not getattr(rt, '_r10_actual_time_installed', False), '不可重复安装')
    old_apply, old_slots, old_check = rt.apply_ordinary_budget_allocations, rt.slot_index, rt.check_runtime_schedule

    def source_snapshot(registry, runtime, review, initial=False):
        aid, day = review.get('activityId'), review.get('day')
        owner = next((a for a in registry['activities'] if a['activityId'] == aid), {})
        assembly = owner.get('currentToolRoundAssembly', {})
        require(owner and owner.get('kind') == 'tool' and assembly.get('rounds'), '来源没有完整工具汇合合同')
        require(owner.get('day') == day and (not initial or day == runtime.get('day')), '仅可当日已结束工具回收，不预支未来或过去')
        require(review.get('sourceConfigSHA256') == registry.get('sourceConfigSHA256'), '来源配置漂移')
        if initial:
            require(not runtime.get('normalTimeDebt') and not rt.pending_time_overruns(runtime), '已有未结真实时间债，先支付真实占用，不能把节余另花')
        stages = {s['stageId']: s for s in owner['stages']}
        require(not any(s.get('scopeIds') or s.get('originalSubmission') for s in stages.values()), '工具夹有原问，不能按子任务回收')
        tasks = [t for t in registry['learningTasks'] if t.get('costOwner') == aid]
        require({t['taskId'] for t in tasks} == {r['taskId'] for r in assembly['rounds']} and len(tasks) == len(assembly['rounds']), '全部工具轮次未封闭')
        require(set(assembly.get('outputKeys', [])) == {o for t in tasks for o in t['outputKeys']}, '工具输出不完整')
        require(all({r['explainStageId'],r['writeStageId'],r['checkStageId']} <= set(stages) for r in assembly['rounds']), '轮次阶段缺失')
        require(not any(s.get('stageId') in stages for rec in runtime.get('ordinaryBudgetAllocations', {}).values() for s in rec.get('review',{}).get('allocations',[])), '来源已有额外普通预算，须另审不能混算')
        require(not any(x.get('writeStageId') in stages for x in runtime.get('normalTimeDebt',[])), '来源仍有未结时间债')
        clock = runtime.get('occupiedClock',{}) if day == runtime.get('day') else runtime.get('occupiedClockHistory',{}).get(str(day),{})
        require(clock and not (initial and clock.get('paused')), '缺真实同日时钟或当前暂停')
        view = dict(runtime,day=day,occupiedClock=clock,remainingOccupiedMinutes=max(0,300-clock.get('occupiedMinutes',0)),remainingNetMinutes=max(0,300-clock.get('occupiedMinutes',0)))
        require(not rt.check_occupied_clock(view,allow_overrun=True), '来源时钟链无效')
        observations = {o['observationId']:o for o in clock['observations']}
        proofs = review.get('sourceStageProofs',[])
        require(len(proofs)==len(stages) and {p.get('stageId') for p in proofs}==set(stages), '讲写冻核阶段审单缺项或重复')
        used_ids, reductions, stage_records = set(), {}, {}
        for proof in proofs:
            sid = proof['stageId'];stage=stages[sid];done=runtime.get('completedStages',{}).get(sid,{})
            ledger=runtime.get('stageTimingEvidence',{}).get(sid,[]);spent=runtime.get('stageSpentNetMinutes',{}).get(sid,0)
            require(done.get('complete') is True and done.get('formal') is True and done.get('actualCompletionDay')==day and done.get('actualEvidence'), '来源阶段尚未真实结束：'+sid)
            require(proof.get('completionSHA256')==digest(done) and proof.get('timingSHA256')==digest(ledger), '完成或计时证据漂移：'+sid)
            failure=runtime.get('recoveryFailures',{}).get(sid,{})
            require(not failure or failure.get('resolved') is True, '来源仍有未解决断点')
            require(not any(rec.get('proposal',{}).get('originStageId')==sid and rec.get('status')!='closed' for rec in runtime.get('continuations',{}).values()), '来源仍有补救未关闭')
            require(not runtime.get('recoveryActiveExecution') or runtime['recoveryActiveExecution'].get('originStageId') not in stages, '来源动作仍在执行')
            require(rt.minutes(spent) and spent <= stage['minutes']+rt.EPS, '来源实耗未知或超过原计划，不能按差额回收')
            ids=proof.get('clockObservationIds',[])
            entries=ledger if isinstance(ledger,list) else [ledger]
            ledger_ids=[oid for e in entries if isinstance(e,dict) for oid in e.get('clockObservationIds',[])]
            require(isinstance(ids,list) and len(ids)==len(set(ids)) and set(ids)==set(ledger_ids) and not set(ids)&used_ids and set(ids)<=set(observations), '时钟观察缺失、复用或越过当前阶段')
            pieces=[observations[i] for i in ids];occupied=sum(o['elapsedMinutes'] for o in pieces)
            require(all(o['phase'] in ('work','model-wait') for o in pieces), '短休或其他课堂动作不能作为工具已用时间')
            require(abs(occupied-spent)<=rt.EPS and (stage['minutes']==0 or occupied>0), '来源实际正占用与阶段账不一致，不能漏收等待')
            if pieces:
                require(any(o['phase']=='work' for o in pieces), '全是等待不能冒完成了教学动作')
                require(all(pieces[i]['toUTC']==pieces[i+1]['fromUTC'] for i in range(len(pieces)-1)), '阶段观察不连续')
            used_ids.update(ids);reductions[sid]=max(0,stage['minutes']-occupied)
            stage_records[sid]=dict(completion=copy.deepcopy(done),timing=copy.deepcopy(ledger),spent=spent,observations=copy.deepcopy(pieces))
        all_pieces=sorted((observations[i] for i in used_ids),key=lambda o:o['sequence'])
        require(all_pieces and all(all_pieces[i]['toUTC']==all_pieces[i+1]['fromUTC'] for i in range(len(all_pieces)-1)), '整个工具区间漏计交流、等待或混入别的活动')
        require(not initial or rt.occupied_remaining_now(runtime)+rt.EPS >= sum(reductions.values()), '当日实际总占用已无这些余时')
        task_proofs=review.get('sourceTaskProofs',[])
        require(len(task_proofs)==len(tasks) and {p.get('taskId') for p in task_proofs}=={t['taskId'] for t in tasks}, '原稿或完整核答审单缺项')
        task_records={};specs=api['current_multigoal_specs'](registry)
        for proof in task_proofs:
            task=next(t for t in tasks if t['taskId']==proof['taskId']);draft=runtime.get('frozenDrafts',{}).get(task['freezeMilestoneId'],{})
            require(proof.get('draftFingerprint')==digest(draft), '换了来源原稿/尝试/版本')
            validator=api['validate_registered_recovery_draft']
            require(not validator(registry,runtime,task['writeStageId'],task['freezeMilestoneId'],expected_task_id=task['taskId']), '原稿不是当前可信最终稿')
            done=runtime['completedStages'][task['checkStageId']]
            actual=done.get('actualEvidence',{})
            assessment=actual.get('actualAssessment') if isinstance(actual,dict) else None
            require(isinstance(assessment,dict), 'CHECK缺真实完整评估，完成标签不能回收')
            evidence=assessment.get('evidence',{});checks=evidence.get('outputChecks',[])
            answer=[m for m in registry.get('materials',[]) if m.get('activityId')==aid and m.get('stageId')==task['checkStageId'] and
                m.get('contentType')=='answer' and m.get('requiredDraftBinding',{}).get('learningTaskId')==task['taskId']]
            require(len(answer)==1 and assessment.get('materialId')==answer[0]['materialId'] and assessment.get('activityId')==aid and
                assessment.get('stageId')==task['checkStageId'] and assessment.get('action') in ('recordAssessment','recordEvidence') and
                evidence.get('learningTaskId')==task['taskId'] and evidence.get('draftVersionId')==draft.get('draftVersionId') and
                evidence.get('draftContentSHA256')==draft.get('draftContentSHA256') and
                evidence.get('attemptId')==draft.get('taskBinding',{}).get('attemptId') and
                set(evidence.get('outputKeys',[]))==set(task['outputKeys']) and len(checks)==len(task['outputKeys']) and
                {c.get('outputKey') for c in checks}==set(task['outputKeys']) and
                all(c.get('status')=='correct' and reason(c.get('draftEvidence')) and reason(c.get('mathematicalReason')) for c in checks), '未逐输出实核本task当前完整稿正确')
            assessment_errors=api['check_dialogue_contract'](registry,runtime,assessment,stages[task['checkStageId']])
            require(not assessment_errors, '评估来源/交卷意图/帮助身份或输出核答不符：'+'；'.join(assessment_errors))
            if task['checkStageId'] in specs:
                require(not api['check_current_multigoal_feedback_base'](registry,runtime,specs[task['checkStageId']]), '多轮全部输出真实核答和付费链未闭合')
            require(evidence.get('outcome')=='correct' if assessment['action']=='recordAssessment' else True, '仅核清正确的完整工具可回收')
            require(proof.get('assessmentSHA256')==digest(assessment), '来源核答被替换')
            task_records[task['taskId']]=dict(draft=copy.deepcopy(draft),assessment=copy.deepcopy(assessment))
        require(reason(review.get('noUnfinishedWorkEvidence')) and reason(review.get('downstreamAndRestReview')) and reason(review.get('teacherReviewEvidence')), '未核后续动作、答疑、必要休息与实际完成理由')
        require(review.get('allRequiredActionsFinished') is True and review.get('noReservedSourceWork') is True, '尚需本课使用或预约的时间不能回收')
        for sid in stages:
            require(not runtime.get('continuationSlotReservations',{}).get(sid) and rt.ordinary_slot_committed(runtime,sid)==0, '来源额度已预约')
        pool=f'R5:DAY:{day:02d}:REPAIR'
        slot=next((s for s in registry.get('dayBudgetSlots',[]) if s['budgetSlotId']==pool),{})
        require(slot.get('budgetClass')=='repairReserveMinutes' and slot.get('day')==day, '本日没有唯一真实公共池')
        amount=sum(reductions.values())
        require(amount>rt.EPS and review.get('minutes')==amount, '只能回收全部精确实际差额，不能按计划预填')
        return dict(activityId=aid,day=day,poolId=pool,minutes=amount,stageReductions=reductions,stages=stage_records,tasks=task_records)

    def validated_records(registry,runtime):
        records=runtime.get('actualTimeReclaims',{});seen=set();out=[]
        for rid,rec in records.items():
            review=rec.get('review',{});snapshot=rec.get('sourceSnapshot',{})
            require(review.get('reviewId')==rid and rec.get('reviewSHA256')==digest(review) and rec.get('sourceSnapshotSHA256')==digest(snapshot), '回收账指纹损坏')
            require(review.get('activityId') not in seen, '同一活动被重复回收')
            seen.add(review['activityId'])
            require(source_snapshot(registry,runtime,review)==snapshot, '回收后来源事实被覆盖或改签')
            out.append(rec)
        return out

    def apply(registry,runtime,schedule):
        schedule,errors=old_apply(registry,runtime,schedule)
        try:records=validated_records(registry,runtime)
        except (KeyError,TypeError,ValueError) as exc:return schedule,errors+[str(exc)]
        for rec in records:
            snap=rec['sourceSnapshot'];events=schedule[str(snap['day'])]
            for sid,amount in snap['stageReductions'].items():
                event=next((e for e in events if e['eventId']==sid),None)
                if event is None:errors.append('R10来源阶段不再有唯一日内位置');continue
                event['minutes']-=amount
            next(e for e in events if e['eventId']==snap['poolId'])['minutes']+=snap['minutes']
        return schedule,errors

    def slots(registry,origin_id,runtime=None,continuation_id=None):
        out=old_slots(registry,origin_id,runtime,continuation_id)
        if runtime:
            for rec in validated_records(registry,runtime):
                snap=rec['sourceSnapshot'];pool=snap['poolId']
                if pool in out:out[pool]=dict(out[pool],minutes=out[pool]['minutes']+snap['minutes'])
        return out

    def check(registry,runtime):
        try:validated_records(registry,runtime)
        except (KeyError,TypeError,ValueError) as exc:return [str(exc)]
        return old_check(registry,runtime)

    def reclaim(registry,runtime,review_id):
        review=runtime.get('actualTimeReclaimReviews',{}).get(review_id,{})
        require(review.get('reviewId')==review_id and review.get('runtimeRecoveryRevision')==runtime.get('recoveryRevision',0), '可信审单缺失或CAS版本过期')
        require(review_id not in runtime.get('actualTimeReclaims',{}) and not any(r.get('review',{}).get('activityId')==review.get('activityId') for r in runtime.get('actualTimeReclaims',{}).values()), '同一活动或审单不能重复回收')
        require(not old_check(registry,runtime), '原运行日表/钱包未核清')
        snapshot=source_snapshot(registry,runtime,review,initial=True)
        new=copy.deepcopy(runtime)
        rec=dict(review=copy.deepcopy(review),reviewSHA256=digest(review),sourceSnapshot=snapshot,sourceSnapshotSHA256=digest(snapshot),identity='actual-same-day-completed-tool-surplus-not-planned-saving')
        new.setdefault('actualTimeReclaims',{})[review_id]=rec
        if 'recoverySchedule' in new:
            events=new['recoverySchedule'][str(snapshot['day'])]
            for sid,amount in snapshot['stageReductions'].items():next(e for e in events if e['eventId']==sid)['minutes']-=amount
            next(e for e in events if e['eventId']==snapshot['poolId'])['minutes']+=snapshot['minutes']
        new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
        problems=check(registry,new)
        require(not problems, '；'.join(problems))
        return new

    rt.apply_ordinary_budget_allocations=apply;rt.slot_index=slots;rt.check_runtime_schedule=check
    rt._r10_actual_time_installed=True
    api['reclaim_trusted_completed_activity']=reclaim
    api['R10ActualTimeReclaimValidation']=dict(sourceSnapshot=source_snapshot,validatedRecords=validated_records)

    def commit(expected_runtime_sha256,review):
        current=api['inspect_current']()
        require(current.get('allowed') is True, '当前完整准入未开放：'+'；'.join(current.get('reasons',[])))
        root=Path(api['B']);reg_path=root/'方案/课堂执行/已审课堂活动登记R5.json'
        registry_raw=reg_path.read_bytes();registry_hash=hashlib.sha256(registry_raw).hexdigest()
        registry=json.loads(registry_raw.decode('utf-8-sig'))
        controls=[root/'当前版本.json',root/'方案/课堂执行/R5当前升级准入.json']
        require(all(p.is_file() for p in controls), '当前版本及准入控制缺失')
        control_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in controls}
        runtime_path=root/'方案/课堂执行/正式课堂运行证据R5.json'
        def transform(runtime):
            locked_current=api['inspect_current']()
            require(locked_current.get('allowed') is True, '等待运行锁期间准入已关闭')
            require(all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in control_hashes.items()), '同锁内准入或版本控制漂移')
            require(hashlib.sha256(reg_path.read_bytes()).hexdigest()==registry_hash, '同锁内登记来源漂移')
            authorization=runtime.get('authorization',{})
            require(runtime.get('formalStarted') is True and runtime.get('upgradeFullyAdmitted') is True and
                authorization.get('explicitFormalStart') is True and authorization.get('grantedAfterUpgrade') is True and
                authorization.get('sourceUserMessage'), '必须有升级后真实明确开课授权；准备测试不得启动课程')
            require(not rt.check_clock(runtime), '原真实总占用时钟未核清')
            rid=review.get('reviewId')
            require(isinstance(rid,str) and rid and rid not in runtime.get('actualTimeReclaimReviews',{}), '审单标识缺失或已保存，不可静默覆盖')
            new=copy.deepcopy(runtime)
            new.setdefault('actualTimeReclaimReviews',{})[rid]=copy.deepcopy(review)
            result=reclaim(registry,new,rid)
            require(hashlib.sha256(reg_path.read_bytes()).hexdigest()==registry_hash, '登记来源在提交前改变，拒保存')
            require(all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in control_hashes.items()), '提交前准入或版本控制改变，拒保存')
            return result
        return rt.atomic_runtime_update(runtime_path,expected_runtime_sha256,transform)

    api['commit_trusted_r10_actual_time_reclaim']=commit
