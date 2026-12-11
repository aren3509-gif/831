"""Assign a partial or missed lesson only to actual unused repair time."""
from copy import deepcopy

from journal import JournalError, require


def conflict_plan(book,state):
    date=state["day"]
    result={"revision":state["revision"],"day":date,"decision":None,"deferred":[]}
    now=book._now()
    if state["phase"]!="open" or not book._course_date_available(date,now) or state["block"] or book._protected(state):
        return result | {"status":"须先收好当前活动，并在实际备考日的非保护卷窗口改排"}
    current=state["days"][date]
    schedule=book.days[date]["blocks"]
    reserved={x for m in current["reschedules"] for x in [m["block_id"],*m["slot_ids"]]}
    slots=[]
    for pos,b in enumerate(schedule):
        if (b.get("focusMode") in {"repair","retention"} and b["id"] not in reserved
                and b["id"] not in current["blocks"]):
            slots.append((pos,b["id"],book._cost(b)))
    # Each contiguous reservation stays inside one uninterrupted learning window.
    windows=[]
    for start in range(len(slots)):
        ids=[];cost=0
        for end in range(start,len(slots)):
            i,slot,minutes=slots[end]
            if i-slots[start][0]!=end-start:
                break
            ids.append(slot);cost+=minutes
            windows.append((cost,slots[start][0],list(ids)))
    windows.sort(key=lambda w:(w[0],w[1]))
    completed={k for h in state["days"].values() for k,v in h["blocks"].items() if v["status"]=="complete"}
    partial={k for h in state["days"].values() for k,v in h["blocks"].items() if v["status"]=="partial"}
    manuscripts={a["work_block"] for a in state["attempts"].values() if a["draft_ids"] and not a["assessments"]}
    needs={k for b in schedule if b["role"]=="teaching" for k in b.get("prerequisites",{})}
    candidates=[]
    for d in book.plan["days"]:
        if d["date"]>date:
            break
        if not book.sprint and book.course_day_one and d["date"]==book.course_day_one and d["date"]!=date:
            continue
        for block in d["blocks"]:
            key=block["id"]
            if (not block.get("activity") or key in completed or key in reserved or
                    d["date"]==date and key not in partial):
                continue
            if block["role"] not in {"teaching","practice","review","retest"}:
                continue
            rank=(0 if key in manuscripts else 1 if block["activity"] in needs else 2 if key in partial
                  else 3 if block["role"]=="teaching" else 4)
            candidates.append((rank,d["date"],block))
    candidates.sort(key=lambda item:(item[0],item[1]))
    for rank,original,block in candidates:
        cost=book._cost(block)
        selected=None
        reason="剩余普通补救时段不足，保留未完"
        for available,_,ids in windows:
            if available<cost:
                continue
            if book.course_day_one and cost*60>state.get("remaining_seconds",0):
                reason="本自然日剩余有效时间不足，保留原课程断点"
                break
            p={"block_id":block["id"],"slot_ids":ids,
               "reason":"优先续未核原稿及当前课先修，从未使用的补救窗口支付",
               "source_ref":f"831自动改排/{book.plan_hash}/{state['revision']}"}
            try:
                book._on_reschedule(deepcopy(state),p,{"event_id":"plan-preview","revision":state["revision"]+1,"at":now})
            except JournalError as e:
                reason=str(e)
                continue
            selected={"request":p,"cost":cost,"paid":available,"original_date":original,"priority":rank}
            break
        if selected and result["decision"] is None:
            result["decision"]=selected
        else:
            result["deferred"].append({"block":block["id"],"date":original,"cause":"先处理更早的可支付项目" if selected else reason})
    return result | {"status":"可预约" if result["decision"] else "保留在原断点，下一实际学习日再核"}


def apply_next(book,revision,event_id):
    old=next((e for e in book.events() if e["event_id"]==event_id),None)
    if old:
        require(old["kind"]=="reschedule" and old["payload"]["source_ref"].startswith("831自动改排/"),
                "此事件编号已用于其他动作")
        return book.append(revision,event_id,"reschedule",old["payload"])
    state=book.state()
    require(revision==state["revision"],"课表版本已更新，请重新读取")
    plan=conflict_plan(book,state)
    if plan["decision"] is None:
        return {"status":plan["status"],"deferred":plan["deferred"]}
    return book.append(revision,event_id,"reschedule",plan["decision"]["request"])
