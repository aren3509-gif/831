"""R8菜单限定包装。调用者在既有运行锁/CAS内使用；不写文件，不改旧generic。"""
import copy

KEY = "R8LocalPartialRecoveryQueues"

def _specs(registry):
    return {s["taskId"]: s for s in registry.get("R8ConditionalAbilityRecoverySpecs", [])}

def _need(ok, message):
    if not ok:
        raise ValueError("R8局部队列：" + message)

def validate(rt, registry, runtime, origin):
    q = runtime.get(KEY, {}).get(origin)
    if not q:
        return
    f = runtime.get("recoveryFailures", {}).get(origin, {})
    specs = _specs(registry)
    _need(q["sourceConfigSHA256"] == registry.get("sourceConfigSHA256"), "源配置已变，须重审队列")
    _need(q["originalFailureSHA256"] == rt.object_sha(q["originalFailure"]), "原失败历史被改")
    finalized = q.get("sourceReturnFinalized", False)
    _need(f.get("failureId") == q["failureId"] and f.get("resolved") is finalized,
          "global失败不得被局部结果解除或替换")
    _need(f.get("sourceUnresolvedOutputKeys") == ([] if finalized else q["originalFailure"].get("sourceUnresolvedOutputKeys")),
          "源报告缺项被局部输出冒充消除")
    _need(f.get("wholeSourceGoalResolved") is False and f.get("wholeReportCredit") is False,
          "局部不授整goal或report")
    all_keys, done = [], []
    for task_id, entry in q["entries"].items():
        spec = specs.get(task_id)
        _need(spec is not None and rt.object_sha(spec) == entry["specSHA256"], "菜单不是当前已审精确规格")
        _need(spec["originStageId"] == origin and entry["outputKeys"] == spec["localOutputKeys"],
              "错origin或跨菜单输出")
        all_keys += entry["outputKeys"]
        if entry["status"] == "closed-local-only":
            cid = entry["continuationId"]
            rec = runtime.get("continuations", {}).get(cid, {})
            result = q["partialHistory"].get(cid, {})
            review = rec.get("completionEvidence", {})
            _need(rec.get("status") == "closed" and
                  rec.get("proposal", {}).get("failureId") == q["failureId"] and
                  review.get("actualReturnedOutputs") == entry["outputKeys"] and
                  result.get("actualEvidence") == review and
                  result.get("resultSHA256") == rt.object_sha({k:v for k,v in result.items() if k!="resultSHA256"}),
                  "局部关闭历史、核答或CID失配")
            draft = runtime.get("frozenDrafts", {}).get(spec["localDraftMilestoneId"], {})
            _need(result.get("draftVersionId") == draft.get("draftVersionId") and
                  result.get("draftContentSHA256") == draft.get("draftContentSHA256") and
                  draft.get("continuationBinding", {}).get("continuationId") == cid,
                  "独立局部新稿历史失配")
            _need(all(result.get(k) is False for k in
                      ("wholeGoalCredit", "wholeReportCredit", "originalScopeCredit",
                       "independentCredit", "retentionCredit", "transferCredit")), "非法局部信用")
            done += entry["outputKeys"]
    _need(len(all_keys) == len(set(all_keys)) and all_keys == q["originalLocalOutputKeys"],
          "菜单输出重复或原并集被改")
    remaining = [k for k in all_keys if k not in done]
    _need(q["remainingLocalOutputKeys"] == remaining and
          f.get("unresolvedOutputKeys") == ([] if finalized else q["originalFailure"]["unresolvedOutputKeys"]),
          "剩余局部缺项漏失，或原报告错误清单被局部成功删除")
    _need(q["localQueueComplete"] == (not remaining), "局部队列完结状态伪造")
    draft = runtime.get("frozenDrafts", {}).get(q["sourceDraftKey"])
    _need(draft == q["sourceDraftSnapshot"], "旧整report失败稿被改写")
    _need(runtime.get("completedStages", {}).get(q["sourceCheckStageId"]) == q["sourceCheckSnapshot"],
          "旧报告核答被改写")
    ready = runtime.get("recoveredStageReadiness", {}).get(origin)
    if not finalized:
        _need(not ready, "局部结果不能残留未审global就绪")
    else:
        _need(q["localQueueComplete"] is True, "局部菜单尚未真关闭不能宣称源返回完毕")
        proof, last = _checked_source_return_proof(rt, registry, runtime, q,
                                                  q.get("sourceReturnProof", {}).get("finalReview", {}))
        actual = runtime["continuations"][last]["completionEvidence"]
        _need(q.get("sourceReturnProof") == proof and ready and
              ready.get("identity") == "R8-source-local-return-readiness-only" and
              ready.get("R8SourceReturnProofSHA256") == rt.object_sha(proof) and
              ready.get("complete") is True and ready.get("formal") is True and
              ready.get("continuationId") == last and f.get("resolutionContinuationId") == last and
              ready.get("actualCompletionDay") == actual["actualCompletionDay"] and
              ready.get("actualEvidence") == actual and
              all(ready.get(k) is False for k in
                  ("wholeGoalCredit", "wholeReportCredit", "originalScopeCredit",
                   "independentCredit", "retentionCredit", "transferCredit")),
              "源返回就绪不是各真关闭CID的实证重建，或冒授完整信用")

def _checked_source_return_proof(rt, registry, runtime, q, review):
    """从现行关闭CID、真实RETURN chunk和原关闭锚重建；不信任自填proof摘要。"""
    evidence, union, cids = [], [], []
    for task_id, entry in q["entries"].items():
        cid = entry.get("continuationId")
        rec = runtime.get("continuations", {}).get(cid, {})
        ret = runtime.get("R8LocalSourceReturnEvidence", {}).get(cid, {})
        _need(entry["status"] == "closed-local-only" and rec.get("status") == "closed" and
              ret.get("evidenceSHA256") == rt.object_sha({k:v for k,v in ret.items() if k!="evidenceSHA256"}) and
              rec.get("completionEvidence", {}).get("R8SourceReturnEvidenceSHA256") == ret.get("evidenceSHA256") and
              ret.get("continuationId") == cid and ret.get("taskId") == task_id and
              ret.get("originalSourceDraftSHA256") == rt.object_sha(q["sourceDraftSnapshot"]),
              "缺每CID真实关闭与独立返回稿")
        binding = ret.get("draft", {}).get("R8SourceReturnBinding", {})
        _need(binding == dict(continuationId=cid, returnChunkId=ret.get("returnChunkId"),
                             originStageId=q["originStageId"], taskId=task_id,
                             sourceReportFreezeMilestoneId=q["sourceDraftKey"],
                             outputKeys=q["sourceOutputKeysByTask"][task_id]),
              "源返回稿未绑定当前CID/RETURN/本次源输出")
        chunks = [c for f in rec["fragments"] for c in f["chunks"]
                  if c["chunkId"] == ret.get("returnChunkId")]
        _need(len(chunks) == 1 and chunks[0]["actionId"] == "return" and
              rt.chunk_done(rec, chunks[0]) and
              ret.get("paidReturnMinutes") == chunks[0]["minutes"] and
              all(runtime.get("continuationSlotReservations", {}).get(f["budgetSlotId"], {}).get(cid) == 0
                  for f in rec["fragments"]), "RETURN动作未实际完成/有欠预约")
        keys = [c["outputKey"] for c in ret["review"]["sourceOutputChecks"]]
        _need(keys == q["sourceOutputKeysByTask"][task_id], "返回稿并非本菜单源缺项")
        union += keys
        cids.append(cid);evidence.append(copy.deepcopy(ret))
    _need(len(union) == len(set(union)) and
          set(union) == set(q["originalFailure"]["sourceUnresolvedOutputKeys"]) and
          review.get("reviewerEvidence") and review.get("allOriginalPendingOutputsReviewed") is True and
          review.get("noExtraUnpaidRewrite") is True, "源返回并集未精确覆盖或仍需未付大重写")
    last = max(cids, key=lambda c: runtime["continuations"][c]["completionEvidence"]["actualCompletionDay"])
    return dict(evidence=evidence, finalReview=copy.deepcopy(review), sourceOutputKeys=union), last

def prepare_queue(rt, registry, runtime, origin, task_ids, review):
    """可信教师已有两种断点后初始化；原failure始终保source缺项，附属队列另列local并集。"""
    _need(origin not in runtime.get(KEY, {}), "原队列已存在，不能覆盖历史")
    f = runtime.get("recoveryFailures", {}).get(origin, {})
    _need(f.get("actualFailureEvidence") and f.get("failureId") and f.get("resolved") is False,
          "缺真实尚未解决失败")
    _need(review.get("reviewerEvidence") and
          (review.get("actualGapEvidence") or review.get("actualTwoGapEvidence")), "缺具体断点审单")
    _need(f.get("sourceUnresolvedOutputKeys") and
          len(f["sourceUnresolvedOutputKeys"]) == len(set(f["sourceUnresolvedOutputKeys"])),
          "必须另保源报告实际尚缺输出，不能拿local输出当source已补齐")
    task = next(t for t in registry["learningTasks"] if t.get("R8CapabilityReview"))
    source_key = task["freezeMilestoneId"]
    source_draft = runtime.get("frozenDrafts", {}).get(source_key, {})
    _need(source_draft.get("taskBinding", {}).get("learningTaskId") == task["taskId"],
          "源稿不是本报告准确失败稿")
    source_check = runtime.get("completedStages", {}).get(task["checkStageId"], {})
    original_checks = review.get("sourceOriginalOutputChecks", [])
    proof = source_check.get("actualEvidence", {})
    assessment = proof.get("actualAssessment") if isinstance(proof, dict) else None
    _need(isinstance(assessment, dict), "旧CHECK缺真实actualAssessment逐输出核答，字符串完成证据不够")
    evidence = assessment.get("evidence", {})
    checks = evidence.get("outputChecks", [])
    _need(assessment.get("stageId") == task["checkStageId"] and
          assessment.get("action") in ("recordAssessment", "recordEvidence") and
          evidence.get("learningTaskId") == task["taskId"] and
          evidence.get("draftVersionId") == source_draft["draftVersionId"] and
          evidence.get("draftContentSHA256") == source_draft["draftContentSHA256"] and
          len(checks) == len(task["outputKeys"]) and
          {c.get("outputKey") for c in checks} == set(task["outputKeys"]) and
          all(c.get("status") in ("correct", "incorrect", "unanswered", "unclear", "pending-review")
              for c in checks), "旧CHECK不是本报告完整原稿的既有逐输出核答")
    unresolved = [c for c in checks if c["status"] != "correct"]
    quotes = review.get("sourceOriginalQuotedTextByKey", {})
    _need(source_check.get("complete") is True and source_check.get("formal") is True and
          review.get("sourceCheckStageSHA256") == rt.object_sha(source_check) and
          original_checks == unresolved and
          [c["outputKey"] for c in unresolved] == f["sourceUnresolvedOutputKeys"] and
          all(c.get("draftEvidence") and c.get("mathematicalReason") and
              quotes.get(c["outputKey"]) and quotes[c["outputKey"]] in source_draft["actualDraft"]
              for c in original_checks),
          "原失败清单必须等于旧CHECK全部真实未闭合输出，不能另造错误、漏真实缺项或只写reviewed")
    source_map = review.get("sourceOutputKeysByTask", {})
    _need(set(source_map) == set(task_ids), "必须明确每菜单对应的源缺项，不按goal标签猜")
    source_union = [k for t in task_ids for k in source_map[t]]
    _need(len(source_union) == len(set(source_union)) and
          set(source_union) == set(f["sourceUnresolvedOutputKeys"]) and
          set(source_union) <= set(task["outputKeys"]),
          "逐菜单源缺项必须不重不漏覆盖本报告实际缺项")
    specs = _specs(registry)
    _need(len(task_ids) >= 1 and len(task_ids) == len(set(task_ids)), "本包装只处理至少一个明确不同菜单")
    selected = [specs.get(t) for t in task_ids]
    _need(all(s and s["originStageId"] == origin for s in selected), "不是同R8报告末阶段已审菜单")
    goals = task["R8CapabilityReview"]["goals"]
    for s in selected:
        allowed = {k for g in goals if g["goalId"] in s["sourceGoalIds"] for k in g["ownOutputKeys"]}
        _need(set(source_map[s["taskId"]]) <= allowed, "源缺项不是本菜单对应报告目标")
    keys = [k for s in selected for k in s["localOutputKeys"]]
    _need(f.get("unresolvedOutputKeys") == f["sourceUnresolvedOutputKeys"] and
          len(keys) == len(set(keys)), "原失败必须保原报告尚缺输出；局部队列另存不能替换")
    _need(f.get("wholeSourceGoalResolved") is False and f.get("wholeReportCredit") is False,
          "源失败已冒整报告信用")
    _need(not runtime.get("recoveredStageReadiness", {}).get(origin), "已有整stage就绪须先实核，不覆盖")
    new = copy.deepcopy(runtime)
    new.setdefault(KEY, {})[origin] = dict(
        originStageId=origin, failureId=f["failureId"], sourceConfigSHA256=registry["sourceConfigSHA256"],
        originalFailure=copy.deepcopy(f), originalFailureSHA256=rt.object_sha(f),
        originalLocalOutputKeys=keys, remainingLocalOutputKeys=keys[:], localQueueComplete=False,
        entries={s["taskId"]: dict(specSHA256=rt.object_sha(s), outputKeys=s["localOutputKeys"],
                                 status="pending") for s in selected},
        partialHistory={}, reviewerEvidence=copy.deepcopy(review),
        sourceOutputKeysByTask=copy.deepcopy(source_map), sourceDraftKey=source_key,
        sourceDraftSnapshot=copy.deepcopy(source_draft), sourceReturnFinalized=False,
        sourceCheckStageId=task["checkStageId"], sourceCheckSnapshot=copy.deepcopy(source_check),
        originalSourceOutputChecks=copy.deepcopy(original_checks),
        sourceOriginalQuotedTextByKey=copy.deepcopy(quotes),
        sourceReportReturnStillRequired=True)
    validate(rt, registry, new, origin)
    return new

def save_source_return(rt, registry, runtime, cid, draft, review, final_submission_check):
    """在本CID已付RETURN动作进行中保存独立返回版本；不重写原报告稿。"""
    rec = runtime.get("continuations", {}).get(cid, {})
    origin = rec.get("proposal", {}).get("originStageId")
    validate(rt, registry, runtime, origin)
    q = runtime.get(KEY, {}).get(origin, {})
    match = [(t,e) for t,e in q.get("entries", {}).items() if e.get("continuationId") == cid]
    _need(len(match) == 1, "返回CID未绑定当前单菜单")
    task_id, entry = match[0]
    spec = _specs(registry)[task_id]
    active = runtime.get("recoveryActiveExecution", {})
    chunks = [c for f in rec.get("fragments", []) for c in f["chunks"]
              if c["chunkId"] == active.get("chunkId")]
    _need(active.get("continuationId") == cid and len(chunks) == 1 and
          chunks[0]["actionId"] == "return", "只能在本CID真实已付RETURN动作内保存返回稿")
    _need(cid not in runtime.get("R8LocalSourceReturnEvidence", {}), "返回版本已保存，不能覆盖")
    _need(not final_submission_check(draft) and
          draft.get("draftVersionId") != q["sourceDraftSnapshot"].get("draftVersionId"),
          "返回稿须独立真实最终版本，不能重写/冒用旧失败稿")
    prior_drafts = list(runtime.get("frozenDrafts", {}).values()) + [
        r["draft"] for r in runtime.get("R8LocalSourceReturnEvidence", {}).values()]
    _need(all(draft.get("draftVersionId") != p.get("draftVersionId") and
              draft.get("studentMessage", {}).get("messageId") != p.get("studentMessage", {}).get("messageId")
              for p in prior_drafts) and
          all(draft.get("draftContentSHA256") != r["draft"].get("draftContentSHA256")
              for r in runtime.get("R8LocalSourceReturnEvidence", {}).values()),
          "源返回不能冒用原稿/局部稿/其他CID的版本、消息或同份返回内容")
    checks = review.get("sourceOutputChecks", [])
    expected = q["sourceOutputKeysByTask"][task_id]
    task = next(t for t in registry["learningTasks"] if t.get("R8CapabilityReview"))
    branches = {k: [b["branchId"] for b in g.get("requiredBranches", [])]
                for g in task["R8CapabilityReview"]["goals"] for k in g["ownOutputKeys"]}
    _need(review.get("eligibilityScope") == "only-already-solved-local-line-return" and
          review.get("additionalFullRewrite") is False and review.get("actualReturnWorkDescription") and
          review.get("reviewerEvidence") and
          [c.get("outputKey") for c in checks] == expected and
          all(c.get("status") == "correct" and c.get("preservedOriginalCorrectPartsEvidence") and
              c.get("patchedLineEvidence") and c.get("allRequiredPartsReviewed") is True and
              c.get("originalDraftVersionId") == q["sourceDraftSnapshot"]["draftVersionId"] and
              c.get("originalDraftContentSHA256") == q["sourceDraftSnapshot"]["draftContentSHA256"] and
              c.get("originalOutputCheckSHA256") == rt.object_sha(next(
                  oc for oc in q["originalSourceOutputChecks"] if oc["outputKey"] == c["outputKey"])) and
              c.get("originalQuotedCorrectText") and
              c["originalQuotedCorrectText"] in q["sourceDraftSnapshot"]["actualDraft"] and
              c.get("patchedQuotedText") and c["patchedQuotedText"] in draft["actualDraft"] and
              c.get("mathematicalReason") and
              [b.get("branchId") for b in c.get("requiredBranchChecks", [])] == branches[c["outputKey"]] and
              all(b.get("status") == "correct" and b.get("draftEvidence")
                  for b in c.get("requiredBranchChecks", [])) and
              c.get("sourceReturnDraftVersionId") == draft["draftVersionId"] and
              c.get("sourceReturnDraftContentSHA256") == draft["draftContentSHA256"] for c in checks),
          "RETURN仅容已修局部回填与全所求核对；缺原正确部分/新行实证或需整题重写则不得免费关闭")
    new = copy.deepcopy(runtime)
    bound_draft = copy.deepcopy(draft)
    bound_draft["R8SourceReturnBinding"] = dict(
        continuationId=cid, returnChunkId=chunks[0]["chunkId"], originStageId=origin,
        taskId=task_id, sourceReportFreezeMilestoneId=q["sourceDraftKey"], outputKeys=expected)
    result = dict(continuationId=cid, taskId=task_id, sourceDraftKey=q["sourceDraftKey"],
        originalSourceDraftSHA256=rt.object_sha(q["sourceDraftSnapshot"]),
        returnChunkId=chunks[0]["chunkId"], paidReturnMinutes=chunks[0]["minutes"],
        savedAtClockSequence=runtime["occupiedClock"]["sequence"],
        savedAtClockSHA256=rt.object_sha(runtime["occupiedClock"]),
        draft=bound_draft, review=copy.deepcopy(review))
    result["evidenceSHA256"] = rt.object_sha(result)
    new.setdefault("R8LocalSourceReturnEvidence", {})[cid] = result
    return new

def finalize_source_return(rt, registry, runtime, origin, review, final_submission_check):
    """所有局部真关闭后，可选据各已付RETURN实证解除断点；绝不授完整表现信用。"""
    validate(rt, registry, runtime, origin)
    q = runtime.get(KEY, {}).get(origin, {})
    _need(q.get("localQueueComplete") is True and not q.get("sourceReturnFinalized"),
          "仍有局部未完或返回已定案")
    _need(not rt.pending_time_overruns(runtime) and not runtime.get("recoveryActiveExecution") and
          not rt.check_runtime_schedule(registry, runtime), "欠时/运行未结/排程不一致")
    proof, last = _checked_source_return_proof(rt, registry, runtime, q, review)
    _need(all(not final_submission_check(ret["draft"]) for ret in proof["evidence"]),
          "源返回稿不是真实独立最终提交")
    new = copy.deepcopy(runtime)
    nq = new[KEY][origin]
    nq.update(sourceReturnFinalized=True, sourceReportReturnStillRequired=False, sourceReturnProof=proof)
    new["recoveryFailures"][origin].update(resolved=True, resolutionContinuationId=last,
        unresolvedOutputKeys=[], sourceUnresolvedOutputKeys=[], sourceReportReturnStillRequired=False)
    new.setdefault("recoveredStageReadiness", {})[origin] = dict(
        complete=True, formal=True,
        actualCompletionDay=new["continuations"][last]["completionEvidence"]["actualCompletionDay"],
        actualEvidence=copy.deepcopy(new["continuations"][last]["completionEvidence"]),
        continuationId=last, identity="R8-source-local-return-readiness-only",
        R8SourceReturnProofSHA256=rt.object_sha(proof),
        wholeGoalCredit=False, wholeReportCredit=False, originalScopeCredit=False,
        independentCredit=False, retentionCredit=False, transferCredit=False)
    validate(rt, registry, new, origin)
    _need(not rt.check_runtime_schedule(registry, new), "finalize后global runtime不一致")
    return new

def bind_cid(rt, registry, runtime, origin, task_id, cid):
    """已有可信generic审单后、register_reviewed之前，绑定单菜单唯一CID；不代预约。"""
    validate(rt, registry, runtime, origin)
    q = runtime[KEY][origin]
    entry = q["entries"].get(task_id)
    _need(entry and entry["status"] == "pending", "菜单已完成/已绑定，不能重花")
    _need(cid not in runtime.get("continuations", {}) and
          all(e.get("continuationId") != cid for e in q["entries"].values()), "CID重用")
    p = runtime.get("continuationReviews", {}).get(cid, {}).get("proposal", {})
    s = _specs(registry)[task_id]
    _need(p.get("originStageId") == origin and p.get("failureId") == q["failureId"] and
          p.get("unfinishedActions") == s["actions"], "CID审单不是本菜单精确全部动作")
    _need(set(entry["outputKeys"]) <= set(q["remainingLocalOutputKeys"]), "不能重复消费已闭合缺项")
    new = copy.deepcopy(runtime)
    new[KEY][origin]["entries"][task_id].update(status="bound", continuationId=cid)
    return new

def close_local(rt, registry, runtime, cid, final_submission_check, generic_close=None):
    """旧close在只读深拷贝subset视图核真实动作/稿/核答；只返局部结果，无global readiness。"""
    rec = runtime.get("continuations", {}).get(cid, {})
    origin = rec.get("proposal", {}).get("originStageId")
    _need(origin in runtime.get(KEY, {}), "不是本R8局部队列；旧7应直接走原generic")
    validate(rt, registry, runtime, origin)
    q = runtime[KEY][origin]
    matches = [(t,e) for t,e in q["entries"].items() if e.get("continuationId") == cid]
    _need(len(matches) == 1 and matches[0][1]["status"] == "bound", "CID没有唯一未关菜单")
    task_id, entry = matches[0]
    s = _specs(registry)[task_id]
    _need(rec.get("proposal", {}).get("unfinishedActions") == s["actions"], "预约菜单动作被换")
    review = runtime.get("continuationCompletionReviews", {}).get(cid, {})
    _need(review.get("actualReturnedOutputs") == entry["outputKeys"], "核答越界或漏本局部输出")
    _need(set(entry["outputKeys"]) <= set(q["remainingLocalOutputKeys"]), "已消费/不存在的局部输出")
    view = copy.deepcopy(runtime)
    view["recoveryFailures"][origin]["unresolvedOutputKeys"] = entry["outputKeys"][:]
    ret = runtime.get("R8LocalSourceReturnEvidence", {}).get(cid)
    if ret:
        view["continuationCompletionReviews"][cid]["R8SourceReturnEvidenceSHA256"] = ret["evidenceSHA256"]
    # 队列是global视图；旧API子视图不读它。本函数回到global时强制恢复并独立复核。
    view.pop(KEY, None)
    closed = (generic_close or rt.close_reviewed)(
        registry, view, cid, final_submission_check=final_submission_check)
    local_ready = copy.deepcopy(closed["recoveredStageReadiness"][origin])
    new = copy.deepcopy(closed)
    new[KEY] = copy.deepcopy(runtime[KEY])
    new["recoveryFailures"] = copy.deepcopy(runtime["recoveryFailures"])
    new["recoveredStageReadiness"] = copy.deepcopy(runtime.get("recoveredStageReadiness", {}))
    result = dict(taskId=task_id, continuationId=cid,
        outputKeys=entry["outputKeys"], actualCompletionDay=local_ready["actualCompletionDay"],
        actualEvidence=copy.deepcopy(closed["continuations"][cid]["completionEvidence"]),
        draftVersionId=closed["frozenDrafts"][s["localDraftMilestoneId"]]["draftVersionId"],
        draftContentSHA256=closed["frozenDrafts"][s["localDraftMilestoneId"]]["draftContentSHA256"],
        identity="assisted-local-repair-only-source-report-return-still-required",
        wholeGoalCredit=False, wholeReportCredit=False, originalScopeCredit=False,
        independentCredit=False, retentionCredit=False, transferCredit=False)
    result["resultSHA256"] = rt.object_sha(result)
    nq = new[KEY][origin]
    nq["partialHistory"][cid] = result
    nq["entries"][task_id]["status"] = "closed-local-only"
    nq["remainingLocalOutputKeys"] = [k for k in nq["remainingLocalOutputKeys"] if k not in entry["outputKeys"]]
    nq["localQueueComplete"] = not nq["remainingLocalOutputKeys"]
    new["recoveryFailures"][origin].update(
        R8UnresolvedLocalOutputKeys=nq["remainingLocalOutputKeys"][:], resolved=False,
        wholeSourceGoalResolved=False, wholeReportCredit=False,
        R8LocalQueueComplete=nq["localQueueComplete"], sourceReportReturnStillRequired=True)
    new["recoveryFailures"][origin].pop("resolutionContinuationId", None)
    validate(rt, registry, new, origin)
    _need(not rt.check_runtime_schedule(registry, new), "恢复global后runtime不一致")
    _need(new.get("completeBaselines", {}) == runtime.get("completeBaselines", {}) and
          new.get("completeTaskBaselines", {}) == runtime.get("completeTaskBaselines", {}),
          "局部不能写任何完整基线")
    return new
