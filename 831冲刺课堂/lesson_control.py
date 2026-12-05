"""Teacher decisions backed by the ordinary classroom event stream."""
from collections import Counter
from datetime import date, timedelta

from journal import actual_study_dates, field, require


METHODS = {
    "concept": "从实例界定对象，比较反例，再让学生自己解释条件。",
    "derivation": "把已知量、限制和第一笔写出来，用不同数值示范，再让学生独自选方法。",
    "calculation": "先确认符号和单位，示范一组数据，再让学生写过程和验算。",
    "graph": "先认坐标和不变量，再让学生自己预测曲线变化。",
    "argument": "先给判断与成立条件，示范如何用一个因果环节支持判断。",
}
INTENTS = {"initial", "repair", "retry", "retention", "transfer"}
ADVANCED = {"retention", "transfer"}
BLOCKED_HELP = {"hint", "solution", "unknown"}


def cycles(state):
    return state.get("lessons", {})


def latest_mark(state, aid):
    a = state["attempts"][aid]
    return state["assessments"][a["assessments"][-1]] if a["assessments"] else None


def independent(state, mark, evidence):
    if not mark:
        return False
    current=evidence.get(mark["attempt_id"],{})
    return current.get("assessment_id")==mark["event_id"] and current.get("claim") in {"independent","retained","transfer"}


def milestone(state, lesson, evidence):
    """Each stage advances only on a replayed receipt. Hours since a chat are irrelevant."""
    step = lesson["steps"][-1]["step"]
    aid = lesson["attempts"][-1] if lesson["attempts"] else None
    mark = latest_mark(state, aid) if aid else None
    if aid and not mark:
        a = state["attempts"][aid]
        return "review_frozen" if a["freeze_ids"] else "continue_draft"
    if step == "diagnose":
        return "explain"
    if step == "explain":
        return "demonstrate"
    if step == "demo":
        return "check_understanding"
    check = lesson["steps"][-1]
    if not check.get("ready"):
        return "reteach"
    if not mark:
        return "initial"
    a = state["attempts"][aid]
    if independent(state, mark, evidence):
        return "next_or_due"
    corrected = a["intent"] == "repair" and all(x["result"] == "correct" for x in mark["outputs"])
    if corrected:
        return "retry"
    if step == "check" and check["revision"] > mark["revision"]:
        return "repair"
    return "reteach"


def register_step(state, event, evidence):
    p = event["payload"]
    key, step = field(p, "cycle_id"), field(p, "step")
    block = state["block"]
    require(block and state["days"][state["day"]]["blocks"][block]["role"] in {"teaching", "practice", "repair", "retest", "review"},
            "先进入普通教学活动")
    keys={
        "diagnose":{"target_id","knowledge","starting_point","student_text","student_readback"},
        "explain":{"delivery_id"},
        "demo":{"delivery_id"},
        "check":{"student_text","ready","student_readback"},
    }
    require(step in keys and set(p)<={"cycle_id","step","source_ref","note"}|keys[step], "教学步骤有未定义数据")
    field(p, "note")
    ref = field(p, "source_ref")
    all_lessons = state.setdefault("lessons", {})
    if step == "diagnose":
        target = field(p, "target_id")
        require(key not in all_lessons and not any(x["target_id"] == target for x in all_lessons.values()),
                "已有该目标的诊断；续读原目标断点")
        require(p.get("knowledge") in METHODS, "须按知识类型选取教学方法")
        field(p, "starting_point")
        field(p, "student_text")
        lesson = all_lessons[key] = {"target_id": target, "method": METHODS[p["knowledge"]], "steps": [], "attempts": []}
    else:
        require(key in all_lessons, "先保存本次学生诊断原话及起点")
        lesson = all_lessons[key]
        action = milestone(state, lesson, evidence)
        expect = {"explain": {"explain", "reteach"}, "demo": {"demonstrate"}, "check": {"check_understanding"}}
        require(step in expect and action in expect[step], "当前教学断点不许可该步骤："+action)
        if step in {"explain", "demo"}:
            receipt = field(p, "delivery_id")
            found = next((d for d in state["deliveries"] + state.get("followup_deliveries", [])
                          if d["event_id"] == receipt and d["block_id"] == block and d["day"] == state["day"]
                          and d["source_ref"] == ref and d.get("work_readback", {}).get("freeze")), None)
            require(found, "教师讲解或示范须绑定本活动已审核并回读的正文")
            if step == "explain":
                require(not any(s.get("delivery_id") == receipt for s in lesson["steps"]), "重讲须有新的实际发送回执")
            else:
                prior=lesson["steps"][-1].get("delivery_id")
                previous=next(d for d in state["deliveries"]+state.get("followup_deliveries",[]) if d["event_id"]==prior)
                require(found["revision"]>=previous["revision"], "示范须衔接本次已实际发出的讲解")
        else:
            require(type(p.get("ready")) is bool, "理解检查须记录是否已能接手")
            field(p, "student_text")
            require(not any(s["source_ref"] == ref for l in all_lessons.values() for s in l["steps"]),
                    "理解检查须用本次学生的新原话")
    if "student_text" in p and state["mode"] == "LIVE":
        readback = p.get("student_readback", {})
        from hashlib import sha256
        require(readback.get("message") == ref and readback.get("sha256") == sha256(p["student_text"].encode()).hexdigest(),
                "学生原话与 Work 回读不符")
    lesson["steps"].append({**p, "event_id": event["event_id"], "revision": event["revision"],
                            "block_id": block, "day": state["day"]})


def elapsed_days(state, day, mark, *, opening_task=False):
    origin=mark.get("natural_date",mark["day"])
    gap = (date.fromisoformat(day)-date.fromisoformat(origin)).days
    attended_days=actual_study_dates(state)
    if opening_task:
        # Today's beginning is provisional during question release. The actual
        # prompt, draft, and assessment must later supply the day's evidence.
        attended_days.add(day)
    attended = sum(origin < dt <= day for dt in attended_days)
    return gap, attended


def start_attempt(book,state,payload,stage,evidence,*,natural_date=None):
    p = payload
    lesson = cycles(state).get(field(p, "cycle_id"))
    require(lesson, "须从已有诊断和理解检查进入提交")
    intent = p.get("intent")
    require(intent in INTENTS, "须区分首做、修正、撤提示重写、保持与迁移")
    prior = lesson["attempts"]
    action = milestone(state, lesson, evidence)
    require(p.get("work_mode") == ("guided" if intent == "repair" else "independent"), "尝试与帮助身份不符")
    same = p["target_id"] == lesson["target_id"]
    require(same or intent == "transfer", "作答目标脱离本轮教学")
    require(stage and p.get("write_stage_id")==stage["id"], "受控作答须准确绑定已登记的写阶段")
    prompt=next((d for d in state["deliveries"] if d["event_id"] == p.get("prompt_event") and d["block_id"] == state["block"]
                 and d["day"] == state["day"] and d["scope"] == "student_prompt" and d["stage_id"] == stage["id"]),None)
    require(prompt,
            "须有本日期本写阶段实际发出的净题")
    require(intent=="repair" or stage["kind"].startswith("complete-"), "登记为跟写的任务不能获得独立身份")
    same_prompt=[a for a in state["attempts"].values() if a.get("prompt_event")==p["prompt_event"]]
    if same_prompt:
        # An original question may contain multiple registered independent
        # scopes. The same actual delivery may support disjoint output sets.
        require(p["target_id"] in stage["targets"] and all(
            a["target_id"] in stage["targets"] and a["target_id"]!=p["target_id"]
            and a.get("write_stage_id")==stage["id"]
            and not set(a["output_ids"]).intersection(p["output_ids"])
            for a in same_prompt), "该次净题已绑定同一目标或重叠输出；须重发或继续原稿")
    if intent not in ADVANCED:
        require(not p.get("baseline_id") and not p.get("changed_condition"), "普通练习不能引用保持或迁移身份")
        require(intent == action, "目前不能进入该作答模式："+action)
        require(prompt["revision"]>lesson["steps"][-1]["revision"], "须在理解检查后再发本次独写或修正净题")
        linked_teaching(book,state,lesson)
        if intent == "initial":
            require(not prior, "已有首稿；请继续该尝试")
        else:
            mark = latest_mark(state, prior[-1])
            require(p.get("corrects_assessment") == mark["event_id"], "修订必须连到最近一份独立核答")
            require(prompt["revision"]>mark["revision"], "须使用核答后重新发出的作答通知")
        return
    mark = state["assessments"].get(p.get("baseline_id"))
    require(action == "next_or_due" and mark and mark["attempt_id"] in prior and independent(state, mark, evidence)
            and state["attempts"][mark["attempt_id"]]["target_id"] == lesson["target_id"],
            "复验须引用同一教学目标的有效独立基线")
    require(not p.get("corrects_assessment"), "已知修订不能作为保持或迁移作答")
    require(prompt["revision"]>mark["revision"], "复验净题须在基线核答后提供")
    if intent == "retention":
        require(min(elapsed_days(state,natural_date or state.get("natural_date") or state["day"],mark)) >= 2, "还未达到两个自然日且两个实际学习日的复验间隔")
        require(not p.get("changed_condition") and stage["kind"] == "complete-retention-write", "须使用登记同题保持任务")
    else:
        field(p, "changed_condition")
        require(p.get("novelty") == "reviewed_unseen" and same==(stage["kind"]=="complete-condition-variant-write"),
                "迁移须核接触史，并确为新题或已审改条件")
        variant=stage["id"] if stage["kind"]=="complete-condition-variant-write" else None
        require(not any(a["target_id"] == p["target_id"] and a.get("variant_stage")==variant
                        for a in state["attempts"].values()), "已作答过的题不能再次标为陌生")


def linked_teaching(book,state,lesson):
    """The latest explanation and demonstration must concern this write block or its source prerequisites."""
    cat=book._source_catalog()
    related={state["block"]}
    todo=[state["block"]]
    while todo:
        block=cat.blocks[todo.pop()]
        parents={cat.activity_blocks[x] for x in block.get("prerequisites",{}) if x in cat.activity_blocks}
        for stage in cat.stages(block["id"]):
            for dependency in stage["prerequisites"]:
                try:
                    parent,_=cat.stage_location(dependency["stageId"])
                except ValueError:
                    continue
                parents.add(parent)
        todo.extend(sorted(parents-related))
        related.update(parents)
    latest={s["step"]:s for s in lesson["steps"]}
    require(all(latest[k]["block_id"] in related for k in ("explain","demo","check")),
            "本轮讲解、示范和检查须可追到本次写题的教学或先修活动")


def check_prompt(book, state, stage_id):
    """Enforce readiness before releasing a first ordinary independent prompt."""
    if not book.effective_clock:
        return
    _, stage = book._source_catalog().stage_location(stage_id)
    if not stage["kind"].startswith("complete-") or "write" not in stage["kind"]:
        return
    targets = set(stage["scopeIds"] + stage["taskIds"]) | {stage_id}
    evidence=state["current_evidence"]
    passing = [c for c in cycles(state).values() if c["target_id"] in targets
               and milestone(state,c,evidence) in {"initial","repair","retry","continue_draft","next_or_due"}]
    registered=set(stage["scopeIds"]+stage["taskIds"])
    combined=len(registered)>1
    if stage["kind"] not in {"complete-retention-write","complete-condition-variant-write"}:
        require(passing, "准备度尚未取证，暂停发独立净题")
        if combined:
            require(registered<={c["target_id"] for c in passing}, "组合净题各独立范围的准备度尚未全部取证")
    else:
        ready={c["target_id"] for c in passing if any(independent(state, m, evidence) and (stage["kind"]!="complete-retention-write"
                    or min(elapsed_days(state,state.get("natural_date") or state["day"],m,opening_task=True))>=2) for a in c["attempts"]
                    if (m:=latest_mark(state,a)))}
        require(ready and (not combined or registered<=ready), "该复验还缺有间隔的有效独立基线")


def overview(state, plan, catalog=None):
    date_text = state.get("day")
    calendar_date=state.get("natural_date") or date_text
    evidence = state["current_evidence"]
    earned = {k:v["claim"] for k,v in evidence.items()}
    work = []
    for key, lesson in cycles(state).items():
        marked = [m for a in lesson["attempts"] if (m:=latest_mark(state,a))]
        valid = [m for m in marked if independent(state,m,evidence)
                 and state["attempts"][m["attempt_id"]]["target_id"] == lesson["target_id"]]
        original = next((m for m in reversed(valid) if earned[m["attempt_id"]]=="independent"),None)
        retained = next((m for m in reversed(valid) if earned[m["attempt_id"]]=="retained"),None)
        transfer = next((m for m in reversed(marked) if earned.get(m["attempt_id"])=="transfer"),None)
        retention = None
        if original:
            earliest = date.fromisoformat(original.get("natural_date",original["day"]))+timedelta(days=2)
            reached = bool(calendar_date and min(elapsed_days(state,calendar_date,original))>=2)
            retention={"baseline":original["event_id"],"earliest":earliest.isoformat(),
                       "status":"complete" if retained else "after_exam" if earliest.isoformat() not in {d["date"] for d in plan["days"]}
                       else "due" if reached else "waiting", "assessment":retained["event_id"] if retained else None}
            if catalog and not retained:
                retention["scheduled"]=retention_routes(plan,catalog,lesson["target_id"],earliest)
        mark = marked[-1] if marked else None
        first = next((v for v in mark["outputs"] if v["id"]==mark.get("first_error_output")),None) if mark else None
        first_gap = next((v for v in mark["outputs"] if v["result"]!="correct"),None) if mark else None
        current=lesson["attempts"][-1] if lesson["attempts"] else None
        pending = [v for v in state.get("lesson_reviews",{}).values() if v["attempt_id"]==current]
        action = milestone(state,lesson,evidence)
        if action == "review_frozen" and pending and pending[-1]["status"] != "agree":
            action = "review_conflict"
        work.append({"cycle_id":key,"target":lesson["target_id"],"method":lesson["method"],"action":action,
                     "attempt":current,"last_step":lesson["steps"][-1]["event_id"],"first_error":first,"first_gap":first_gap,
                     "retention":retention,"transfer":transfer["event_id"] if transfer else None})
    day = state.get("days",{}).get(date_text,{})
    block = state.get("block")
    current = day.get("blocks",{}).get(block,{})
    reserved = current.get("reserved_minutes")
    expires = (not state.get("remaining_seconds",1) or state.get("clock_review_needed") or
               reserved is not None and state.get("effective_seconds",0)+state.get("pending_study_seconds",0)
               - current["occupied_at_start"] >= reserved*60)
    closed = day.get("closed")
    daily_marks=[v for v in state["assessments"].values() if v["day"]==date_text]
    booked=[]
    if not block and state["phase"]=="open" and not expires:
        pending=[x for x in work if x["action"] in {"reteach","retry","repair","review_frozen","review_conflict"}]
        due=[x for x in work if x["retention"] and x["retention"]["status"]=="due"]
        for x in pending:
            booked.append({"target":x["target"],"next":x["action"],"attempt":x["attempt"]})
        for x in due:
            slots=[q for q in x["retention"].get("scheduled",[]) if q["date"]==date_text and q["block"] not in day["blocks"]]
            booked.append({"target":x["target"],"next":"scheduled_retest" if slots else "await_eligible_retest_slot","slots":slots})
    phases={"paused":"resume","closed":"next_opening","ready":"open_day","locked":"await_authorization"}
    next_action = ("save_partial" if expires and state["phase"]=="open" else phases.get(state["phase"],"use_schedule"))
    return {"basis_revision":state["revision"],"basis_head":state["head_hash"],"date":date_text,
            "action":next_action,"handoff":state["handoff"],"block":block,"effective_seconds":state.get("effective_seconds",0),
            "pending_seconds":state.get("pending_study_seconds",0),"day_close":closed,
            "lesson_work":work,"current_claims":earned,"candidate_actions":booked,
            "day_report":{"drafts":sum(x["day"]==date_text for x in state["drafts"].values()),
                          "freezes":sum(x["day"]==date_text for x in state["freezes"].values()),
                          "outcomes":dict(Counter(earned.get(x["attempt_id"],"earlier_review") for x in daily_marks)),
                          "unfinished":[{"cycle_id":x["cycle_id"],"action":x["action"]}
                                        for x in work if x["action"]!="next_or_due"]}}


def retention_routes(plan,catalog,target,earliest):
    """Reserve no time here. A candidate still has to pass the ordinary timetable."""
    from course import FORBIDDEN_PAPER
    candidates=[]
    if FORBIDDEN_PAPER.search(target):
        return candidates
    for day in plan["days"]:
        if day["date"]<earliest.isoformat():
            continue
        for block in day["blocks"]:
            if block["role"]!="retest" or not block.get("activity"):
                continue
            for st in catalog.stages(block["id"]):
                if st["kind"]=="complete-retention-write" and target in st["scopeIds"]+st["taskIds"]:
                    candidates.append({"date":day["date"],"block":block["id"],"stage":st["stageId"]})
    return candidates


def current_overview(book,state):
    return overview(state,book.plan,book._source_catalog() if cycles(state) else None)
