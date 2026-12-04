"""Verified student work, distinct from classroom occupancy and the examination stopwatch."""
from datetime import datetime, time, timedelta


STUDY_MODES = {
    "explanation", "demonstration", "reading", "independent", "guided", "feedback",
    "repair", "retrieval", "retention", "transfer", "exam", "continuation", "strategy",
}
IDLE_ROLES = {"opening", "closing", "break", "buffer", "blindGrading", "inventory", "wait"}


def portion(block):
    return block.get("effectiveMinutes", block["minutes"])


def initialize(day):
    day.update(study_intervals=[], study_reconciliations=[], active_study=None, effective_seconds=0.0)


def elapsed(span, stamp):
    end = effective_end(span, stamp)
    start = datetime.fromisoformat(span["began"])
    return max(0.0, (end-start).total_seconds())


def effective_end(span, stamp):
    end = datetime.fromisoformat(stamp)
    return min(end, datetime.fromisoformat(span["until"])) if span.get("until") else end


def split_dates(start, stop, zone):
    """Split a verified half-open interval at calendar boundaries."""
    start, stop = start.astimezone(zone), stop.astimezone(zone)
    result = {}
    while start < stop:
        midnight = datetime.combine(start.date()+timedelta(days=1),time.min,zone)
        boundary = min(stop,midnight)
        result[start.date().isoformat()] = (boundary-start).total_seconds()
        start = boundary
    return result


def confirmed_by_date(state, zone):
    totals = {}
    for day in state["days"].values():
        intervals = ((r["began"], effective_end(r,r["ended"])) for r in day.get("study_intervals",[])
                     if r["disposition"]=="confirmed")
        reconciled = ((r["began"],datetime.fromisoformat(r["ended"])) for r in day.get("study_reconciliations",[]))
        for start, stop in (*intervals,*reconciled):
            for date, seconds in split_dates(datetime.fromisoformat(start),stop,zone).items():
                totals[date] = totals.get(date,0.0)+seconds
    return totals


def pending(day, stamp):
    span = day.get("active_study")
    return elapsed(span, stamp) if span else 0.0


def begin(state, block, p, event, require, *, course_day_clock=False):
    day = state["days"][state["day"]]
    mode = p.get("study_mode")
    require(state["phase"] == "open" and state["block"] == p.get("block_id") == block["id"], "先进入对应活动再开始实际学习计时")
    require(not day["active_study"] and mode in STUDY_MODES, "已有学习段，或学习形式无效")
    require(portion(block) > 0 and block["role"] not in IDLE_ROLES, "休息、后台阅卷与等待没有有效学习时段")
    require(isinstance(p.get("source_ref"), str) and p["source_ref"].strip(), "需要实际开始消息或原稿定位")
    if block["role"]=="examReview":
        paper=state["mocks"].get(str(block["year"]),{})
        require(paper.get("phase")=="sealed" and paper.get("grades"),"独立签回前的等候不计有效讲评")
    if block["role"] not in {"mock","continuation"}:
        require(not any(m.get("phase") in {"timed","rest","continuation"} for m in state["mocks"].values()),
                "保护卷窗口不能另记普通学习")
    stamp = datetime.fromisoformat(event["at"])
    until = None if course_day_clock else stamp.replace(hour=23, minute=59, second=59, microsecond=999999).isoformat()
    if block["role"] in {"mock", "continuation"}:
        paper = state["mocks"].get(str(block["year"]), {})
        phase = "timed" if block["role"] == "mock" else "continuation"
        require(paper.get("phase") == phase and mode == ("exam" if phase == "timed" else phase), "先进入本卷真实作答窗口")
        until = paper["timed_due"] if phase == "timed" else paper["continuation_due"]
        require(stamp < datetime.fromisoformat(until), "本卷作答窗口已截止")
    else:
        require(mode not in {"exam","continuation"}, "普通学习不能借用整卷时钟")
    day["active_study"] = {
        "start_event":event["event_id"], "began":event["at"], "until":until, "block_id":block["id"],
        "study_mode":mode, "start_ref":p["source_ref"],
    }


def finish(day, p, event, require):
    span = day.get("active_study")
    require(span, "没有待核的学习时段")
    require(p.get("start_event") == span["start_event"], "结束动作须绑定该次开始回执")
    require(p.get("disposition") in {"confirmed","unverified"}, "须明确本段是否有真实学习依据")
    require(isinstance(p.get("source_ref"),str) and p["source_ref"].strip(), "需要学习结束或等候边界的实际来源")
    end_text = p.get("end_at", event["at"])
    require(isinstance(end_text,str) and end_text.strip(),"缺少实际结束时点")
    end = datetime.fromisoformat(end_text)
    start = datetime.fromisoformat(span["began"])
    require(end.utcoffset() is not None and start <= end <= datetime.fromisoformat(event["at"]), "实际结束时点须位于此次开始和本条回执之间")
    credited = elapsed(span, end_text) if p["disposition"] == "confirmed" else 0.0
    day["study_intervals"].append({**span, "end_event":event["event_id"], "end_ref":p["source_ref"],
        "ended":end_text, "recorded":event["at"], "disposition":p["disposition"], "seconds":credited})
    day["effective_seconds"] += credited
    day["active_study"] = None


def interrupt(day, event):
    if day.get("active_study"):
        span=day["active_study"]
        day["study_intervals"].append({**span, "end_event":event["event_id"], "end_ref":None,
            "ended":event["at"], "recorded":event["at"], "disposition":"unverified", "seconds":0.0})
        day["active_study"] = None


def reconcile(day,p,event,require):
    start_id=p.get("start_event")
    span=next((s for s in day["study_intervals"] if s["start_event"]==start_id),None)
    require(span and span["disposition"]=="unverified" and
            not any(row["start_event"]==start_id for row in day["study_reconciliations"]),
            "只能补核一段尚未确认过的原始时段")
    ref=p.get("source_ref")
    require(isinstance(ref,str) and ref.strip(),"补核需要原始课堂起止依据")
    require(all(isinstance(p.get(k),str) and p[k].strip() for k in ("began","ended")),"补核需要带时区的真实起止")
    start=datetime.fromisoformat(p["began"]);end=datetime.fromisoformat(p["ended"])
    require(start.utcoffset() is not None and end.utcoffset() is not None and datetime.fromisoformat(span["began"])<=start<end
            <=min(effective_end(span,span["ended"]),datetime.fromisoformat(event["at"])),
            "补核起止须位于原始未证实执行窗口内")
    seconds=(end-start).total_seconds()
    day["study_reconciliations"].append({**p,"event_id":event["event_id"],"recorded":event["at"],"seconds":seconds})
    day["effective_seconds"]+=seconds
