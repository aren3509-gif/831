"""R11深化候选纯接入。材料审批、课堂授权和预算仍取原门；不直接写正式源。
install(api, root) 只挂现有 generic register/begin/finish/close，clock/freeze/费用用现行实现。
可信教师在与原门同一CAS中先 prepare_in_runtime、付费inspect，再 save_semantic_in_runtime。
"""
from pathlib import Path
import copy
import hashlib
import json

KEY="R11DepthRecoverySpecs"

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def need(ok,message):
    if not ok:
        raise ValueError("R11深化："+message)

def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def graph_region(observation):
    region=observation.get("region",[])
    page=observation.get("page")
    return (isinstance(page,int) and not isinstance(page,bool) and page>=1 and isinstance(region,list) and len(region)==4 and
            all(isinstance(v,(int,float)) and not isinstance(v,bool) for v in region) and
            0<=region[0]<region[2] and 0<=region[1]<region[3])

def check_carryover_source(prior,source):
    old=prior.get("R10GroupedAdmission",{}).get("identity",{})
    comparisons={"sourceConfigSHA256":"sourceConfigSHA256","sourceAttemptId":"sourceAttemptId",
                 "sourceDraftFingerprint":"sourceDraftSHA256","sourceDraftContentSHA256":"sourceDraftContentSHA256",
                 "sourceDraftVersionId":"sourceDraftVersionId","failureObjectSHA256":"failureSHA256"}
    need(all(old.get(old_key)==source.get(new_key) and old.get(old_key) is not None for old_key,new_key in comparisons.items()),
         "旧A1检查不属于当前原稿/attempt/failure/config，不能转付")

def task_for(registry,spec):
    tasks=[t for t in registry["learningTasks"] if t["taskId"]==spec["sourceTaskId"]]
    need(len(tasks)==1,"原task不唯一或已变")
    task=tasks[0]
    need(task["checkStageId"]==spec["originStageId"] and task["writeStageId"]==spec["originalWriteStageId"] and
         task["freezeMilestoneId"]==spec["originalFreezeMilestoneId"] and task["outputKeys"]==spec["originalOutputKeys"],
         "真实核答/写作/冻结/输出与已审分支不符")
    return task

def apply_candidate(registry,package,approval):
    """纯函数。主控先独立核报告实物，再传入精确批准。缺批准一律不接材料。"""
    payloads={m["materialId"]:digest(m["payload"]) for m in package["materialAdditions"]}
    need(approval.get("independentReview") is True and approval.get("status")=="approved" and
         approval.get("reviewedPackageSHA256")==digest(package) and approval.get("reviewedPayloadSHA256s")==payloads and
         approval.get("reviewerEvidence") and approval.get("reportRef"),"缺当前精确非作者材料批准")
    new=copy.deepcopy(registry)
    existing={m["materialId"] for m in new["materials"]}
    need(not existing.intersection(payloads) and not new.get(KEY),"候选已接入，拒重加/覆盖")
    stage_ids={s["stageId"] for a in new["activities"] for s in a["stages"]}
    for spec in package["newSpecs"]:
        task_for(new,spec)
        need(spec["originStageId"] in stage_ids and spec["beforeEventId"] in stage_ids,"当前真实阶段不存在")
        need(abs(sum(a["remainingMinutes"] for a in spec["actions"])-spec["minutes"])<1e-8,"分支费用不守恒")
    for raw in package["materialAdditions"]:
        material=copy.deepcopy(raw)
        material["reviewEvidence"]=copy.deepcopy(approval)
        material["reviewState"]="independently-reviewed-r11-depth"
        new["materials"].append(material)
    new[KEY]=copy.deepcopy(package["newSpecs"])
    new["R11DepthRecoveryPackageSHA256"]=digest(package)
    new["R11DepthBudgetMeaning"]="材料接入不提供余额；register仍核当日本池真实未花未预约，原350压力另验"
    return new

def select_spec(registry,proposal):
    selected=[a.get("materialId","") for a in proposal.get("unfinishedActions",[])]
    if not any(str(mid).startswith("R11:DEPTH:") for mid in selected):
        return None
    choices=[s for s in registry.get(KEY,[]) if s["originStageId"]==proposal.get("originStageId") and
             {a["materialId"] for a in s["actions"]}==set(selected)]
    need(len(choices)==1 and len(selected)==len(set(selected)),"R11材料集合混入/缺项/跨分支或origin不符")
    return choices[0]

def identity(api,registry,runtime,spec,proposal):
    task=task_for(registry,spec)
    validator=api.get("validate_registered_recovery_draft") or getattr(api["recovery"],"validate_registered_frozen_draft",None)
    need(callable(validator),"当前门缺原稿校验器")
    errors=validator(registry,runtime,task["writeStageId"],task["freezeMilestoneId"],expected_task_id=task["taskId"])
    need(not errors,"；".join(errors))
    failure=runtime.get("recoveryFailures",{}).get(spec["originStageId"],{})
    need(failure.get("failureId")==proposal.get("failureId") and failure.get("actualFailureEvidence") and not failure.get("resolved"),"当前真实failure不存在/已换/已关闭")
    draft=runtime["frozenDrafts"][task["freezeMilestoneId"]]
    return dict(sourceConfigSHA256=registry["sourceConfigSHA256"],taskId=task["taskId"],originCheckStageId=task["checkStageId"],
                originalWriteStageId=task["writeStageId"],originalFreezeMilestoneId=task["freezeMilestoneId"],
                sourceDraftSHA256=digest(draft),sourceDraftContentSHA256=draft["draftContentSHA256"],
                sourceDraftVersionId=draft["draftVersionId"],sourceAttemptId=runtime["activeAttempts"][task["writeStageId"]]["attemptId"],
                failureSHA256=digest(failure),specSHA256=digest(spec))

def validate_sources(root,registry,proposal):
    mats={m["materialId"]:m for m in registry["materials"]}
    bindings=[]
    for action in proposal["unfinishedActions"]:
        m=mats[action["materialId"]]
        need(m.get("reviewEvidence") and m.get("sourceRefs"),"材料未审/无精确源")
        for ref in m["sourceRefs"]:
            path=(root/ref["file"]).resolve()
            need(path.is_relative_to(root.resolve()) and path.is_file() and file_sha(path)==ref["sha256"],"材料源字节漂移")
            value=json.loads(path.read_text(encoding="utf-8-sig"))
            for part in ref["jsonPointer"].strip("/").split("/"):
                value=value[int(part)] if isinstance(value,list) else value[part]
            value_sha=hashlib.sha256(value.encode()).hexdigest() if isinstance(value,str) else digest(value)
            need(value==m["payload"] and value_sha==ref["valueSHA256"],"payload与当前源指针不符")
        for figure in m.get("figureDisplays",[]):
            fp=(root/figure["file"]).resolve()
            need(fp.is_relative_to(root.resolve()) and fp.is_file() and file_sha(fp)==figure["sha256"],"教师桥图源已变")
        bindings.append(dict(materialId=m["materialId"],payloadSHA256=digest(m["payload"]),sourceRefs=copy.deepcopy(m["sourceRefs"]),figureDisplays=copy.deepcopy(m.get("figureDisplays",[]))))
    return bindings

def prepare_in_runtime(api,registry,runtime,package,spec_id,cid,review):
    """先只核身份、真实原稿和拟付动作，不免费判教学原因。调用者在原锁/CAS边界内提交。"""
    spec=next((s for s in registry.get(KEY,[]) if s["taskId"]==spec_id),None)
    need(spec is not None,"分支不在当前已审登记")
    task_for(registry,spec)
    origin=spec["originStageId"]
    need(runtime.get("currentStageId")==origin and runtime.get("checkpoint",{}).get("stageId")==origin,"不在本轮真实核答断点")
    need(cid not in runtime.get("continuationReviews",{}) and cid not in runtime.get("continuations",{}),"CID已用")
    p=copy.deepcopy(next(x["proposal"] for x in package["proposalTemplates"] if x["specTaskId"]==spec_id))
    p.update(continuationId=cid,sourceConfigSHA256=registry["sourceConfigSHA256"],
             failureId=runtime.get("recoveryFailures",{}).get(origin,{}).get("failureId"),
             blockedConsumersReviewed=sorted(api["recovery"].recovery_consumers(registry,runtime,origin)),
             consumerReviewEvidence=review.get("consumerReviewEvidence"),
             noBlockedConsumersReason=review.get("noBlockedConsumersReason"))
    for slot in p["slots"]:
        for chunk in slot["chunks"]:
            chunk["chunkId"]=cid+":"+chunk["actionId"]
    source=identity(api,registry,runtime,spec,p)
    bindings=validate_sources(Path(api["B"]),registry,p)
    need(review.get("reviewerEvidence") and review.get("consumerReviewEvidence"),"缺可信预约/实际后继审查")
    # 已付旧A1先按原取消路径保真退未开始预约。新CID仅预约本次剩余inspect差额。
    carry=review.get("paidInspectCarryover")
    if carry:
        need(spec.get("paidInspectCarryover"),"此分支没有旧A1转用资格")
        need(spec.get("paidInspectCarryover"),"此分支无旧A1转付合同")
        prior=runtime.get("continuations",{}).get(carry.get("continuationId"),{})
        check_carryover_source(prior,source)
        old_origin=prior.get("proposal",{}).get("originStageId")
        need(old_origin==origin and prior.get("status")=="cancelled-inapplicable" and
             prior.get("proposal",{}).get("failureId")==p["failureId"],"旧A1不是同一失败或尚未退未开始预约")
        chunk=next((c for f in prior.get("fragments",[]) for c in f["chunks"] if c["chunkId"]==carry.get("chunkId")),None)
        need(chunk and api["recovery"].chunk_done(prior,chunk) and chunk["minutes"]==.5 and
             carry.get("timingSHA256")==digest(prior.get("chunkTimingEvidence",{}).get(chunk["chunkId"])),"旧0.5检查未实付或计时漂移")
        a=next(a for a in p["unfinishedActions"] if a["actionId"]=="inspect")
        need(a["remainingMinutes"]>.5,"新检查差额不足")
        a["remainingMinutes"]-=.5
        slot=p["slots"][0];slot["minutes"]-=.5;slot["actionMinutes"]["inspect"]-=.5
        next(c for c in slot["chunks"] if c["actionId"]=="inspect")["minutes"]-=.5
    new=copy.deepcopy(runtime)
    new.setdefault("continuationReviews",{})[cid]=dict(proposal=p,proposalSHA256=digest(p),
        reviewerEvidence=review["reviewerEvidence"],runtimeRecoveryRevision=runtime.get("recoveryRevision",0),
        R11DepthSourceIdentity=source,R11DepthMaterials=bindings,paidInspectCarryover=copy.deepcopy(carry))
    return new

def registered(api,registry,runtime,cid):
    rec=runtime.get("continuations",{}).get(cid,{})
    review=runtime.get("continuationReviews",{}).get(cid,{})
    proposal=rec.get("proposal",review.get("proposal",{}))
    spec=select_spec(registry,proposal)
    if not spec:
        return None
    expected=copy.deepcopy(spec["actions"])
    carry=review.get("paidInspectCarryover")
    if carry:
        need(spec.get("paidInspectCarryover"),"此分支没有旧A1转用资格")
        prior=runtime.get("continuations",{}).get(carry.get("continuationId"),{})
        check_carryover_source(prior,review.get("R11DepthSourceIdentity",{}))
        chunk=next((c for f in prior.get("fragments",[]) for c in f["chunks"] if c["chunkId"]==carry.get("chunkId")),None)
        need(prior.get("status")=="cancelled-inapplicable" and prior.get("proposal",{}).get("failureId")==proposal.get("failureId") and
             prior.get("proposal",{}).get("originStageId")==spec["originStageId"] and chunk and chunk["minutes"]==.5 and
             api["recovery"].chunk_done(prior,chunk) and carry.get("timingSHA256")==digest(prior.get("chunkTimingEvidence",{}).get(chunk["chunkId"])),
             "旧A1实付转用持久绑定失效")
        next(a for a in expected if a["actionId"]=="inspect")["remainingMinutes"]-=.5
    need(proposal.get("continuationId")==cid and proposal.get("unfinishedActions")==expected,"已审动作/顺序/费用被改")
    slots=proposal.get("slots",[])
    need(len(slots)==1,"本分支只准本日一个池")
    slot=slots[0];amount=sum(a["remainingMinutes"] for a in expected)
    need(slot.get("day")==spec["day"] and slot.get("budgetSlotId")==spec["budgetSlotId"] and
         slot.get("beforeEventId")==spec["beforeEventId"] and slot.get("minutes")==amount and
         slot.get("actionMinutes")=={a["actionId"]:a["remainingMinutes"] for a in expected},"分支插入日/来源/费用不符")
    chunks=slot.get("chunks",[])
    need(len(chunks)==len(expected) and all(c.get("chunkId")==cid+":"+a["actionId"] and c.get("actionId")==a["actionId"] and
         c.get("minutes")==a["remainingMinutes"] and c.get("completionBoundary")==a["concreteWork"] for c,a in zip(chunks,expected)),
         "片段动作/费用/保存边界被改")
    need(review.get("proposal")==proposal and review.get("proposalSHA256")==digest(proposal),"预约审单漂移")
    source=identity(api,registry,runtime,spec,proposal)
    bindings=validate_sources(Path(api["B"]),registry,proposal)
    need(review.get("R11DepthSourceIdentity")==source and review.get("R11DepthMaterials")==bindings,"原稿/failure/材料当前身份漂移")
    return rec,review,proposal,spec,source

def validate_semantic(api,registry,runtime,cid,semantic=None):
    data=registered(api,registry,runtime,cid)
    need(data is not None,"非本包CID")
    rec,review,p,spec,source=data
    sem=semantic or review.get("R11DepthSemanticReview",{})
    need(sem.get("identity")==source and sem.get("proposalSHA256")==digest(p) and sem.get("continuationId")==cid,
         "语义审单未绑定当前原稿/费用/CID")
    need(sem.get("reviewerEvidence") and sem.get("teacherExpressionChecked") is True and sem.get("teacherExpressionEvidence") and
         sem.get("actualEarliestCause") and sem.get("applicable") is True,"缺真实最早原因/教师表达核查")
    original=runtime["frozenDrafts"][spec["originalFreezeMilestoneId"]]
    quotes=sem.get("actualDraftQuotes",[])
    need(all(isinstance(q,str) and q and q in original["actualDraft"] for q in quotes),"审因文字引用与原稿不符")
    inspect=[c for f in rec.get("fragments",[]) for c in f["chunks"] if c["actionId"]=="inspect"]
    need(len(inspect)==1 and api["recovery"].chunk_done(rec,inspect[0]),"未实际付费定位不能桥接")
    ch=inspect[0];cost=sem.get("costBinding",{})
    need(cost==dict(chunkId=ch["chunkId"],timingSHA256=digest(rec["chunkTimingEvidence"][ch["chunkId"]]),
                    completionSHA256=digest(rec["chunkCompletionEvidence"][ch["chunkId"]])),"定位计时/边界不符")
    if spec["taskId"].startswith("R11-DEPTH-H02"):
        attachments=original.get("attachmentRefs",[])
        observations=sem.get("originalGraphInspections",[])
        other_observations=sem.get("otherAttachmentInspections",[])
        graph_ids=[obs.get("graphId") for obs in observations]
        need(len(graph_ids)==len(set(graph_ids)) and set(graph_ids)<={"supply","demand"},"原图身份重复或未知")
        inspected_indices=set()
        for obs in observations+other_observations:
            index=obs.get("attachmentIndex")
            need(isinstance(index,int) and not isinstance(index,bool) and 0<=index<len(attachments),"原图未指向实际附件")
            ref=attachments[index]
            path=(Path(api["B"])/ref["sourceRef"]).resolve()
            need(path.is_relative_to(Path(api["B"]).resolve()) and path.is_file() and file_sha(path)==ref["sha256"],"原图真实源/字节不符")
            need(obs.get("sourceSHA256")==ref["sha256"] and
                 graph_region(obs) and obs.get("axisAndMarketReason") and obs.get("pointsFixedAndShiftReason"),"原图无实际区域/对象/移线检视")
            inspected_indices.add(index)
        need(inspected_indices==set(range(len(attachments))),"已交附件尚未全部真实检视")
        graph_locations=[(x["attachmentIndex"],x["page"],tuple(x["region"])) for x in observations]
        need(len(graph_locations)==len(set(graph_locations)),"两图不能用同一实际区域冒充")
        need(quotes or observations or other_observations,"缺原文或原图实际检视，不可凭标签审因")
        if spec["taskId"].endswith("-A"):
            need(set(graph_ids)=={"supply","demand"} and sem.get("actualGeometryCorrectEvidence") and sem.get("actualAxisErrorEvidence"),"A只适用两图几何正确但实际错轴")
        elif spec["taskId"].endswith("-B"):
            missing=sem.get("missingGraphIds",[])
            need(set(graph_ids)!={"supply","demand"} and len(missing)==len(set(missing)) and
                 set(missing)=={"supply","demand"}-set(graph_ids) and sem.get("missingAttachmentEvidence") and
                 sem.get("existingSingleShiftReasoningEvidence"),"B须确有缺图及已有正确单面推理，一张照片可含两图")
        else:
            need(sem.get("actualSingleShiftFailureEvidence"),"C须实际最早单面移线断点")
    else:
        need(quotes,"本分支缺准确原稿引用")
    return sem

def save_semantic_in_runtime(api,registry,runtime,cid,semantic):
    """付费inspect后可信教师提交。调用者沿现行锁/CAS保存。"""
    validate_semantic(api,registry,runtime,cid,semantic)
    new=copy.deepcopy(runtime)
    new["continuationReviews"][cid]["R11DepthSemanticReview"]=copy.deepcopy(semantic)
    new["recoveryRevision"]=runtime.get("recoveryRevision",0)+1
    return new

def cancel_in_runtime(api,registry,runtime,cid,rejection):
    """只退未开始动作，已付inspect与原失败保持。后续动作已开始则保存实际未完，不走本取消。"""
    rec,review,p,spec,source=registered(api,registry,runtime,cid)
    need(not runtime.get("recoveryActiveExecution") and rejection.get("identity")==source and
         rejection.get("proposalSHA256")==digest(p) and rejection.get("reviewerEvidence") and rejection.get("reason"),
         "取消缺真实来源与不适用理由")
    chunks=[c for f in rec["fragments"] for c in f["chunks"]]
    inspect=next(c for c in chunks if c["actionId"]=="inspect")
    need(api["recovery"].chunk_done(rec,inspect),"须先实付检查并保存")
    need(len(rec["fragments"])==1 and all(not rec.get("chunkTimingEvidence",{}).get(c["chunkId"]) for c in chunks if c is not inspect),
         "已有后续实耗不能退为未开始")
    new=copy.deepcopy(runtime);target=new["continuations"][cid]
    target["R11CancelledHistory"]=copy.deepcopy(rec)
    target["R11Rejection"]=copy.deepcopy(rejection)
    slot=copy.deepcopy(p["slots"][0]);returned=slot["minutes"]-inspect["minutes"]
    slot.update(minutes=inspect["minutes"],chunks=[copy.deepcopy(inspect)],actionMinutes={"inspect":inspect["minutes"]})
    target["proposal"]["slots"]=[slot]
    target["proposal"]["unfinishedActions"]=[a for a in target["proposal"]["unfinishedActions"] if a["actionId"]=="inspect"]
    target["proposalSHA256"]=digest(target["proposal"])
    frag=target["fragments"][0];frag.update(minutes=inspect["minutes"],chunks=[copy.deepcopy(inspect)])
    events=new["recoverySchedule"][str(frag["day"])]
    next(e for e in events if e["eventId"]==frag["eventId"])["minutes"]-=returned
    next(e for e in events if e["eventId"]==frag["budgetSlotId"])["minutes"]+=returned
    new["continuationSlotReservations"][frag["budgetSlotId"]][cid]=0
    target["status"]="cancelled-inapplicable"
    new["recoveryRevision"]=runtime.get("recoveryRevision",0)+1
    need(not api["recovery"].check_runtime_schedule(registry,new),"取消后原账不守恒")
    return new

def install(api,root=None):
    """传gate.__dict__。原课堂门register/begin/finish/close保持唯一入口。"""
    rt=api["recovery"]
    if getattr(rt,"_r11_depth_installed",False):
        return
    old_register,old_begin,old_finish,old_close=rt.register_reviewed,rt.begin_execution,rt.finish_execution,rt.close_reviewed
    def register(registry,runtime,cid):
        data=registered(api,registry,runtime,cid)
        return old_register(registry,runtime,cid)
    def begin(registry,runtime,request,gate_check):
        cid=request.get("continuationId")
        data=registered(api,registry,runtime,cid)
        if data:
            chunk=next((c for f in data[0]["fragments"] for c in f["chunks"] if c["chunkId"]==request.get("chunkId")),None)
            need(chunk is not None,"未知当前片段")
            if chunk["actionId"]!="inspect":
                validate_semantic(api,registry,runtime,cid)
        return old_begin(registry,runtime,request,gate_check)
    def finish(registry,runtime,timing,checkpoint):
        active=runtime.get("recoveryActiveExecution",{})
        cid=active.get("continuationId")
        data=registered(api,registry,runtime,cid)
        if data:
            chunk=next(c for f in data[0]["fragments"] for c in f["chunks"] if c["chunkId"]==active["chunkId"])
            if chunk["actionId"]!="inspect":
                validate_semantic(api,registry,runtime,cid)
            if data[3]["taskId"]=="R11-DEPTH-H02-C" and chunk["actionId"]=="bridge" and timing.get("chunkCompletion"):
                shows=checkpoint.get("actualSnapshotEvidence",{}).get("figureDisplayEvidence",[])
                figures=data[3]["figureDisplays"]
                need(len(shows)==2 and all(x.get("file")==f["file"] and x.get("sha256")==f["sha256"] and
                     x.get("actualDisplayEvidence") and x.get("actualExplanationEvidence") for x,f in zip(shows,figures)),
                     "C桥须按实际图顺序展示并解释，两图未显不能结束桥")
        return old_finish(registry,runtime,timing,checkpoint)
    def close(registry,runtime,cid,round_feedback_validator=None,final_submission_check=None):
        data=registered(api,registry,runtime,cid)
        if data:
            validate_semantic(api,registry,runtime,cid)
            completion=runtime.get("continuationCompletionReviews",{}).get(cid,{})
            local=runtime.get("frozenDrafts",{}).get(data[3]["localDraftMilestoneId"],{})
            all_checks=completion.get("allOriginalOutputChecks",completion.get("returnedOutputChecks",[]))
            need(len(all_checks)==len(data[3]["originalOutputKeys"]) and
                 {c.get("outputKey") for c in all_checks}==set(data[3]["originalOutputKeys"]) and
                 all(c.get("status")=="correct" and c.get("draftEvidence") and c.get("mathematicalReason") for c in all_checks),
                 "完整原目标输出必须逐项实核，不能只核原失败小片")
            if data[3]["taskId"].startswith("R11-DEPTH-H02"):
                refs=local.get("attachmentRefs",[]);checks=completion.get("graphReturnChecks",[])
                need(refs and len(checks)==2 and {c.get("graphId") for c in checks}=={"supply","demand"},"H02新稿必须有两图实际区域及各自核答，一张照片可含两图")
                checked_indices=set()
                for check in checks:
                    index=check.get("attachmentIndex")
                    need(isinstance(index,int) and not isinstance(index,bool) and 0<=index<len(refs) and graph_region(check),"新图未指实际附件区域")
                    ref=refs[index]
                    path=(Path(api["B"])/ref["sourceRef"]).resolve()
                    need(path.is_relative_to(Path(api["B"]).resolve()) and path.is_file() and file_sha(path)==ref["sha256"],"新图真实源/字节不符")
                    need(check.get("sourceSHA256")==ref["sha256"] and
                         check.get("localDraftContentSHA256")==local["draftContentSHA256"] and check.get("axisAndMarketReason") and
                         check.get("pointsFixedAndShiftReason"),"新图缺当前图/轴/交点/固定线实际核答")
                    checked_indices.add(index)
                locations={(x["attachmentIndex"],x["page"],tuple(x["region"])) for x in checks}
                need(len(locations)==2,"同一新稿图区域不能冒充两幅图")
                need(checked_indices==set(range(len(refs))),"新稿所交图附件尚有未实看部分")
        return old_close(registry,runtime,cid,round_feedback_validator,final_submission_check)
    rt.register_reviewed,rt.begin_execution,rt.finish_execution,rt.close_reviewed=register,begin,finish,close
    def commit(operation,expected_sha,cid,payload):
        """可信教师端入口。同一runtime锁/CAS，锁前锁内重核当前准入、登记和两控制。"""
        need(api["inspect_current"]().get("allowed") is True,"当前未准入")
        root=Path(api["B"]);regpath=root/"方案/课堂执行/已审课堂活动登记R5.json"
        regsha=file_sha(regpath);registry=json.loads(regpath.read_text(encoding="utf-8-sig"))
        controls=[root/"方案/课堂执行/R5当前升级准入.json",root/"当前版本.json"]
        control_hashes={p:file_sha(p) for p in controls}
        def control_check():
            need(all(p.is_file() and file_sha(p)==h for p,h in control_hashes.items()) and file_sha(regpath)==regsha,"事务期间源/控制漂移")
            need(api["inspect_current"]().get("allowed") is True,"锁内准入关闭")
            need(all(file_sha(p)==h for p,h in control_hashes.items()),"重核准入时控制漂移")
        def mutate(runtime):
            control_check();auth=runtime.get("authorization",{})
            need(runtime.get("formalStarted") is True and auth.get("explicitFormalStart") is True and
                 auth.get("grantedAfterUpgrade") is True and auth.get("sourceUserMessage"),"未获本轮正式开课授权")
            need(not rt.check_clock(runtime),"真实时钟未核清")
            if operation=="prepare":
                package_path=(root/payload["packageFile"]).resolve()
                need(package_path.is_relative_to(root.resolve()) and package_path.is_file(),"预约包必须为当前维护根内文件")
                package=json.loads(package_path.read_text(encoding="utf-8-sig"))
                need(digest(package)==registry.get("R11DepthRecoveryPackageSHA256"),"预约包与当前已审登记不同")
                new=prepare_in_runtime(api,registry,runtime,package,payload["specTaskId"],cid,payload["review"])
            elif operation=="semantic":
                new=save_semantic_in_runtime(api,registry,runtime,cid,payload)
            elif operation=="inapplicable":
                new=cancel_in_runtime(api,registry,runtime,cid,payload)
            else:
                raise ValueError("未知R11可信操作")
            control_check()
            return new
        return rt.atomic_runtime_update(root/"方案/课堂执行/正式课堂运行证据R5.json",expected_sha,mutate)
    api["commit_trusted_r11_depth"]=commit
    rt._r11_depth_installed=True

