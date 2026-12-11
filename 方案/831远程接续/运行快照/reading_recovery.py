"""Teacher-only reissue of an expired reader ticket without generating new content."""
import argparse
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from urllib.error import URLError
from urllib.parse import urlparse
import uuid

from admission import require_live
from classroom import authorize_material, checkpoint, demand, stores
from teacher_pipeline import TeacherGate, canon, digest, save, exclusive
from storage import machine_home
from verified_delivery import prepare, confirm, sent_id, ticket_url
from prep_backup import mirror


def ticket_record(store, ticket):
    demand(uuid.UUID(ticket).hex == ticket, "阅读票号不符")
    path = store.home / "待发正文" / (ticket + ".json")
    obj = json.loads(path.read_bytes())
    demand(obj["mode"] == "LIVE" and not obj.get("audit") and obj["transport"] == "frozen-page-v2",
           "只能恢复正式阅读票")
    return obj


def same_material_deliveries(state, old):
    records = state.get("followup_deliveries",[]) if old.get("question_message") else state["deliveries"]
    found = [r for r in records if r.get("day")==old["day"] and
             tuple(r.get(k) for k in ("block_id","stage_id","material_id")) ==
             tuple(old[k] for k in ("block","stage","material")) and
             r.get("question_message")==old.get("question_message")]
    demand(all(r.get("work_readback",{}).get("freeze")==old["freeze"] for r in found),
           "同一材料已有不同封签，须核真实断点")
    return found


def reachable(url):
    parsed=urlparse(url)
    demand(parsed.scheme=="http" and parsed.hostname=="127.0.0.1" and parsed.port and not parsed.username,
           "阅读票须为本机受控地址")
    try:
        with build_opener(ProxyHandler({})).open(url+"/original",timeout=3) as response:
            return response.status==200
    except URLError as exc:
        # A still-active but not-yet-notified ticket reports 409.
        return getattr(exc,"code",None)==409


def recovery_dir(store):
    return store.home/"阅读恢复"


def verify_old(store,state,ticket):
    old=ticket_record(store,ticket)
    demand(state["authorized"] and state["phase"]=="open" and state["day"]==old["day"] and state["block"]==old["block"],
           "恢复须在原活动的真实接续断点进行")
    gate=TeacherGate(store.source,machine_home()/"教师审查",mode="LIVE")
    freeze=gate.release(old["freeze"])
    demand(old["sha256"]==freeze["body_sha256"] and old["page_sha256"]==freeze["page_sha256"]
           and digest(old["body"].encode())==old["sha256"],"原阅读票的冻结正文已经改变")
    from verified_delivery import current_catalog
    authorize_material(state,current_catalog(store,gate),old["block"],old["stage"],old["material"])
    existing=same_material_deliveries(state,old)
    return old,existing


def reissue(ticket):
    """Return the same live successor ticket on a repeated recovery request."""
    require_live()
    store=stores()
    state=store.ledger().state()
    directory=recovery_dir(store)
    directory.mkdir(parents=True,exist_ok=True)
    with exclusive(directory/"locks"/"restore.lock"):
        old,existing=verify_old(store,state,ticket)
        request=directory/(ticket+".json")
        visited=set()
        while request.exists():
            demand(ticket not in visited,"恢复单链冲突")
            visited.add(ticket)
            prior=json.loads(request.read_bytes())
            successor=prior["newTicket"]
            candidate=ticket_record(store,successor)
            demand(candidate["freeze"]==old["freeze"],"恢复单绑定另一封签")
            route=ticket_url(store.home/"待发正文",successor)
            if candidate["revision"]==state["revision"] and reachable(route):
                return {"ticket":successor,"body":candidate["sent_text"],"existingTicket":True,
                        "previouslyRecorded":bool(existing)}
            ticket=successor
            old,existing=verify_old(store,state,ticket)
            request=directory/(ticket+".json")
        try:
            notice=sent_id(store,ticket)
            old_notice={"message":notice["message"],"sha256":notice["sha256"]}
        except (ValueError,OSError):
            old_notice=None
        new=prepare(store,state,old["block"],old["stage"],old["material"],old["freeze"],old.get("question_message"))
        current=ticket_record(store,new["ticket"])
        demand(current["sha256"]==old["sha256"] and current["page_sha256"]==old["page_sha256"],
               "恢复后的正文或页面与原封签不符")
        save(request,canon({"oldTicket":ticket,"newTicket":new["ticket"],"freeze":old["freeze"],
              "bodySHA":old["sha256"],"pageSHA":old["page_sha256"],"oldActualNotice":old_notice,
              "alreadyRecorded":bool(existing),"issueRevision":state["revision"]}))
        (store.home/"待发正文"/ticket/"closed").touch()
        mirror(directory,store.backups/"阅读恢复")
        return {**new,"existingTicket":False,"previouslyRecorded":bool(existing)}


def record_reopened(ticket):
    """Require the actual notification and browser receipt before any new event."""
    require_live()
    store=stores()
    book=store.ledger()
    state=book.state()
    directory=recovery_dir(store)
    completed=directory/(ticket+"-确认.json")
    if completed.is_file():
        return json.loads(completed.read_bytes())
    if any(e["event_id"]=="reading-recovered-"+ticket for e in book.events()):
        return {"alreadyRecorded":True,"ticket":ticket,"recoveredExistingEvent":True}
    # The same lock prevents concurrent re-opens from producing duplicate
    # classroom events for one already-recorded lecture.
    with exclusive(directory/"locks"/"restore.lock"):
        state=book.state()
        old,existing=verify_old(store,state,ticket)
        chain=[json.loads(f.read_bytes()) for f in directory.glob("*.json") if not f.name.endswith("-确认.json")]
        demand(any(x["newTicket"]==ticket for x in chain),"须对应真实恢复票")
        wr=sent_id(store,ticket)
        payload={"block_id":old["block"],"stage_id":old["stage"],"material_id":old["material"],
                 "send_ticket":ticket,"source_ref":wr["message"]}
        if old.get("question_message"):
            payload["question_message"]=old["question_message"]
            kind="followup_delivery"
        else:
            payload["scope"]="teacher_explanation"
            kind="delivery"
        proof=confirm(store,state,payload)
        if existing:
            result={"ticket":ticket,"alreadyRecorded":True,"reopenedReader":proof}
        else:
            receipt=book.append(state["revision"],"reading-recovered-"+ticket,kind,
                                payload if book.sprint else {**payload,"work_readback":proof})
            result={"ticket":ticket,"alreadyRecorded":False,"receipt":receipt,"checkpoint":checkpoint(store,book)}
        save(completed,canon(result))
        (store.home/"待发正文"/ticket/"closed").touch()
        mirror(directory,store.backups/"阅读恢复")
        return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["reissue","confirm"])
    parser.add_argument("ticket")
    args=parser.parse_args()
    print(json.dumps(reissue(args.ticket) if args.action=="reissue" else record_reopened(args.ticket),ensure_ascii=False))
