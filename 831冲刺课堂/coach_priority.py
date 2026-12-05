"""Read-only teaching choices backed by the latest graded manuscript, its help and its dates."""
from datetime import date
from journal import actual_study_dates


def recommend(state, plan, focus=None):
    day=state.get("day")
    result={"date":day,"focus":(focus or {}).get("focusMode"),"basisRevision":state.get("revision",0),
            "readOnly":True,"recommendations":[]}
    if not state.get("authorized") or not day:
        return result | {"nextAction":"等待当次实际开课与原稿。"}
    if any(m.get("phase") in {"timed","rest","continuation"} for m in state.get("mocks",{}).values()):
        return result | {"nextAction":"保护卷进行中，继续本卷独立作答与原稿保存。"}
    mode=result["focus"] or "priority"
    calendar_date=state.get("natural_date") or day
    actual_dates=actual_study_dates(state)|{calendar_date}
    attempts=state.get("attempts",{})
    rows=[]
    def propose(rank,kind,action,**details):
        rows.append((rank,kind,action,details))
    requested_year=next((y for y in (2019,2023) if str(y) in mode),None)
    if mode.startswith("exam-") or mode=="strategy":
        signed_question_ids={x["question_id"] for x in state.get("exam_feedback",[])}
        for year,mock in state.get("mocks",{}).items():
            if requested_year and int(year)!=requested_year:continue
            grades=mock.get("grades",[])
            if mock.get("phase")!="sealed" or not mock.get("timed") or not mock.get("continuation") or not grades:continue
            receipt=grades[-1]
            for mark in receipt["rows"]:
                q=mark["question_id"]
                if q not in signed_question_ids:continue
                misses=[x for x in mark.get("checks",[]) if x.get("status",x.get("result"))!="correct"]
                if not misses and mark.get("level")==4:continue
                first=misses[0] if misses else {}
                propose(-8 if mark.get("level") is None else -6+mark["level"],"sealed_exam",
                        "从已返还的本题限时原稿逐问定位。先处理第一个可核断点，再另存新写稿。",
                        year=int(year),targetId=q,gradeEvent=receipt["event_id"],graderRun=receipt["grader_run_id"],
                        firstOutput=first.get("key"),signedLevel=mark.get("level"))
    # A later reviewed attempt governs the current target. All ungraded originals remain visible.
    latest={}
    for aid,a in attempts.items():
        if a.get("assessments"):
            m=state["assessments"][a["assessments"][-1]]
            k=a["target_id"]
            if k not in latest or m["revision"]>latest[k][0]:latest[k]=(m["revision"],aid,m)
        elif a.get("freeze_ids") or a.get("draft_ids"):
            frozen=bool(a.get("freeze_ids"))
            propose(0 if frozen else 1,"frozen_unreviewed" if frozen else "unfinished_draft",
                    "先逐问核已冻结的稿。" if frozen else "从学生最后一版原稿接续并确认交卷身份。",
                    targetId=a["target_id"],attemptId=aid,originBlock=a["block_id"],
                    writeStageId=a.get("write_stage_id"),draftEvent=a["draft_ids"][-1] if a.get("draft_ids") else None,
                    freezeEvent=a["freeze_ids"][-1] if frozen else None)
    for target,(_,aid,m) in latest.items():
        a=attempts[aid]; info={"targetId":target,"attemptId":aid,"originBlock":a["block_id"],
                "writeStageId":a.get("write_stage_id"),"assessmentEvent":m["event_id"],"freezeEvent":m["freeze_id"]}
        bad=next((x for x in m["outputs"] if x["result"]!="correct"),None)
        if bad:
            kind="observed_error" if bad["result"]=="incorrect" else "missing_or_unclear"
            propose(2 if kind=="observed_error" else 3,kind,"对照这一输出与原稿；先确认断点，另存修正及撤提示重写。",
                    **info,firstOutput=bad["id"],evidence=bad.get("evidence"),reason=bad["reason"])
            continue
        identity=state.get("current_evidence",{}).get(aid,{}).get("claim",m["claim"])
        if identity=="observed" or a.get("work_mode")!="independent":
            propose(4,"help_or_unconfirmed_independence","撤去原提示，单独再写完整步骤；保留原稿受助记录。",**info)
            continue
        origin=m.get("natural_date",m["day"])
        delta=(date.fromisoformat(calendar_date)-date.fromisoformat(origin)).days
        worked=sum(origin<d<=calendar_date for d in actual_dates)
        if delta>=2 and worked>=2:
            propose(2 if mode=="retention" else 5,"retention_due","脱离规范答卷，在同一目标上完成新稿，再逐问核。",
                    **info,calendarDays=delta,actualStudyDays=worked)
    if rows:
        rows.sort(key=lambda item:(item[0],item[3].get("targetId","")))
        result["recommendations"]=[{"kind":kind,"nextAction":action,**item} for _,kind,action,item in rows[:12]]
        result["nextAction"]=result["recommendations"][0]["nextAction"]
        return result
    # Source-registered independent variants require an actual cleared baseline and exposure check.
    today=next((d for d in plan["days"] if d["date"]==day),{})
    blocks={b["activity"]:b["id"] for d in plan["days"] for b in d["blocks"] if b.get("activity")}
    history=state.get("days",{})
    def complete(block_id):
        return next((dt for dt,h in history.items() if h["blocks"].get(block_id,{}).get("status")=="complete"),None)
    def ready(b):
        for p,gap in b.get("prerequisites",{}).items():
            done=complete(blocks.get(p))
            if not done or (date.fromisoformat(day)-date.fromisoformat(done)).days<gap or sum(done<d<=day for d in actual_dates)<gap:return False
        return True
    begun=history.get(day,{}).get("blocks",{})
    for b in today.get("blocks",[]):
        k=b.get("activity","")
        if k.startswith("JOINT:") and b["id"] not in begun and ready(b):
            result["recommendations"].append({"kind":"condition_variant_pending_exposure_check","blockId":b["id"],
                "nextAction":"在登记变式块核独立基线、题面接触和实际条件变化后才发净题。"})
            break
    if result["recommendations"]:
        result["nextAction"]=result["recommendations"][0]["nextAction"]
    else:
        result["eligibleScheduledBlocks"]=[b["id"] for b in today.get("blocks",[]) if b.get("activity") and b["id"] not in begun and ready(b)][:3]
        result["nextAction"]="从今天首个先修已完成的登记活动接续。未有可核失分或陌生性证据时，保留待核。"
        # A final-day evidence window can be paid to a real omitted foundation
        # before it starts. A missing exam never generates an invented weak point.
        if focus or not result["eligibleScheduledBlocks"]:
            current=state.get("current_schedule",today.get("blocks",[]))
            slots=[b for b in current if b.get("focusMode") and not b.get("reservationRemainder") and b["id"] not in begun]
            if focus:
                slots.sort(key=lambda b:b["id"]!=focus["id"])
            already_reserved={b for m in history.get(day,{}).get("reschedules",[]) for b in [m["block_id"],*m["slot_ids"]]}
            left=state.get("remaining_seconds",480*60)/60
            for slot in slots:
                if slot["id"] in already_reserved:continue
                planned=slot["effectiveMinutes"]
                candidates=[b for d in plan["days"] if d["date"]<day for b in d["blocks"]
                            if b.get("activity") and b["role"]=="teaching" and b["id"] not in already_reserved
                            and not complete(b["id"]) and 0<b["effectiveMinutes"]<=min(planned,left) and ready(b)]
                if candidates:
                    chosen=candidates[0]
                    result["recommendations"]=[{"kind":"funded_foundation_recovery","originBlock":chosen["id"],
                        "slotIds":[slot["id"]],"effectiveCost":chosen["effectiveMinutes"],"paidMinutes":planned,
                        "nextAction":"先结束当前活动，再用给定未用槽登记 reschedule，进入原块逐段讲、写、核。剩余分钟用于真实原稿。"}]
                    result["nextAction"]=result["recommendations"][0]["nextAction"]
                    break
    return result


def case_record(state,plan,block,identifier,source):
    """Release one actual dossier chosen by this active repair window, never a future paper."""
    from journal import JournalError
    matches=[x for x in recommend(state,plan,block)["recommendations"]
             if identifier in {x.get("attemptId"),x.get("targetId")}]
    if len(matches)!=1:raise JournalError("此编号没有唯一一份本窗口已准入的原稿")
    row=matches[0]
    if row["kind"]=="sealed_exam":
        from grading import rubric,schema
        year=row["year"];qid=row["targetId"];p=state["mocks"][str(year)]
        def one(rows):return next(r for r in rows if r["question_id"]==qid)
        return {"basis":row,"timed":one(p["timed"]["rows"]),"continuation":one(p["continuation"]["rows"]),
                "signedCheck":one(p["grades"][-1]["rows"]),"reference":one(rubric(source,year,schema())),
                "nextAction":"以具体原问为新尝试，保留原批注与参考身份。"}
    if "attemptId" not in row:raise JournalError("未发变式须在自己的已审原活动中按序授课")
    a=state["attempts"][row["attemptId"]]
    frozen=state["freezes"].get(row.get("freezeEvent"),{})
    draft=state["drafts"].get(frozen.get("draft_id",row.get("draftEvent")))
    return {"basis":row,"original":draft,"outputIds":a["output_ids"],"workMode":a["work_mode"],
            "help":a["help"],"exposure":a["exposure"],
            "previousAssessment":state["assessments"].get(row.get("assessmentEvent"))}
