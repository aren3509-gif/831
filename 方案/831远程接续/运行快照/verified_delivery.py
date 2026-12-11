"""教师端先封存本次实际待发内容，再从当前 Work 消息记录取回执。"""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from classroom import authorize_material, demand
from storage import binding, machine_home
from work_readback import notice, readback


def _gate(store, state, test_gate):
    from teacher_pipeline import TeacherGate
    if test_gate is None:
        demand(not store.test and state["mode"]=="LIVE","正式递送须接正式账本")
        return TeacherGate(store.source,machine_home()/"教师审查",mode="LIVE")
    demand(store.test and state["mode"]=="TEST" and test_gate.mode=="TEST" and
           test_gate.root==Path(store.source).resolve() and
           not Path(store.home).resolve().is_relative_to(machine_home().resolve()),
           "验收教师、课程、运行目录和账本须全属隔离测试")
    return test_gate


def ticket_url(folder, ticket):
    url=json.loads((folder/ticket/"route.json").read_bytes())["url"]
    return url


def current_catalog(store, gate):
    from sprint_runtime import is_sprint, SprintCatalog
    if isinstance(store.plan,dict) and is_sprint(store.plan):
        return SprintCatalog(store.source,store.plan)
    return gate.catalog


def check_active_seal(store, block, approved, followup, *, delivery="reader"):
    from sprint_runtime import is_sprint
    if isinstance(store.plan,dict) and is_sprint(store.plan):
        from sprint_admission import permit, require_delivery_seal
        signature=permit(book=None,block=block)
        require_delivery_seal(signature,approved,followup)
        demand(signature.get("deliveryMode","reader")==delivery,"当日准入没有批准此讲解交付方式")
        return signature["date"]


def prepare(store, state, block, stage, material, freeze, question_message=None, *, test_gate=None, chat_footer=None):
    gate=_gate(store,state,test_gate)
    catalog=current_catalog(store,gate)
    _, entry = authorize_material(state, catalog, block, stage, material)
    demand(entry["contentType"]=="teaching", "正文封签仅供当前教师讲解")
    approved = gate.release(freeze)
    candidate=gate._candidate(approved["candidate_id"])
    follow=candidate["spec"].get("followup")
    if question_message:
        demand(follow and follow["parent_freeze"] in {d.get("work_readback",{}).get("freeze") for d in
               state["deliveries"]+state.get("followup_deliveries",[])}, "须先实际发送母稿，再答本次追问")
        q=follow["question"]
        day=state["days"][state["day"]]
        readback(q,hashlib.sha256(q.encode()).hexdigest(),day["blocks"][block]["began"],binding()["threadId"],
                 Path(__file__).resolve().parents[2],user_message=question_message)
        for a in state["attempts"].values():
            if a["work_block"]==block and not a["freeze_ids"] and a["work_mode"]=="independent":
                demand(any(h["source_ref"]==question_message and h["level"] in {"hint","solution","unknown"}
                           for h in a["help"]), "须先按本次追问保存对未交独写的帮助")
    else:
        demand(not follow and approved.get("scope")=="complete-stage","追问或小目标样稿不能代替本阶段的完整正文")
    source_block=catalog.blocks[block].get("sourceBlockId") or block
    demand((source_block, stage, material)==tuple(approved[k] for k in ("block_id","stage_id","material_id")),
           "审核正文属于不同目标或阶段")
    sent_date=check_active_seal(store,block,approved,follow,delivery="chat" if chat_footer is not None else "reader")
    result=_issue(store,state,{**approved,"block_id":block},freeze,question_message,store.home/"待发正文",
                  chat_footer=chat_footer,authorized_date=sent_date)
    from prep_backup import backup
    if not store.test:
        backup()
    return result


def chat_text(body, footer):
    if not footer:
        return body
    citation=r"(?:[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*:\d+-\d+\|note=\[[^\[\]\n<>]+\]\n)+"
    rollout=r"(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\n)*"
    pattern=r"<oai-mem-citation>\n<citation_entries>\n"+citation+r"</citation_entries>\n<rollout_ids>\n"+rollout+r"</rollout_ids>\n</oai-mem-citation>"
    demand(re.fullmatch(pattern,footer),"聊天讲义只允许附标准记忆引用页脚")
    return body+"\n\n"+footer


def _issue(store,state,approved,freeze,question_message,folder,*,audit=False,chat_footer=None,authorized_date=None):
    ticket = uuid.uuid4().hex
    body = approved["body"]
    record = dict(transport="frozen-page-v2",mode=state["mode"],audit=audit,block=approved["block_id"],stage=approved["stage_id"],
                  material=approved["material_id"],freeze=freeze,body=body,
                  sha256=approved["body_sha256"],day=state["day"],revision=state["revision"],
                  after=datetime.now(timezone.utc).isoformat(),thread=binding()["threadId"])
    demand(record["sha256"]==hashlib.sha256(body.encode()).hexdigest(), "封签正文字节不匹配")
    folder.mkdir(parents=True, exist_ok=True)
    if chat_footer is not None:
        demand(not audit and not approved["figures"],"聊天正文只可直接交付无需图件的正式讲解")
        message=chat_text(body,chat_footer)
        record.update(transport="work-text-v1",chat_footer=chat_footer,authorized_date=authorized_date)
    else:
        from reader_receipt import launch
        launch(folder/ticket,approved["page_path"],approved["page_sha256"],body,approved["figures"],mode=state["mode"],
               delivery={"after":record["after"],"thread":record["thread"],"cwd":str(Path(__file__).resolve().parents[2])},audit=audit)
        message=notice(ticket_url(folder,ticket),audit=audit)
    record.update(sent_text=message,page_sha256=approved["page_sha256"],question_message=question_message)
    with (folder/(ticket+".json")).open("x",encoding="utf8") as out:
        json.dump(record,out,ensure_ascii=False)
    return {"ticket":ticket,"body":message}


def confirm(store, state, payload, *, test_gate=None):
    gate=_gate(store,state,test_gate)
    catalog=current_catalog(store,gate)
    authorize_material(state,catalog,payload["block_id"],payload["stage_id"],payload["material_id"])
    source=catalog.blocks[payload["block_id"]].get("sourceBlockId") or payload["block_id"]
    result=_confirm_ticket(state,payload,gate,store.home/"待发正文",audit=False,source_block=source,store=store)
    from prep_backup import backup
    if not store.test:
        backup()
    return result


def issued_revision_matches(state, record, reader, *, authorized_date=None):
    if record["revision"]==state["revision"]:
        return True
    opening=(state.get("daily_opening") or {}).get("choice") or {}
    if not (authorized_date and not record.get("question_message") and opening.get("choice")=="carryover"
            and record["revision"]+1==state["revision"]==opening.get("revision")):
        return False
    # The only intervening event is the student's next-day choice to continue.
    # A reading already completed before that choice remains evidence for this lesson.
    from datetime import timedelta
    from journal import BJ
    observed=datetime.fromisoformat(reader["observed"]).astimezone(BJ)
    chosen=datetime.fromisoformat(opening["at"]).astimezone(BJ)
    return chosen.date().isoformat()==authorized_date and observed.date()+timedelta(days=1)==chosen.date()


def _confirm_ticket(state,payload,gate,folder,*,audit,source_block=None,store=None):
    ticket=payload.get("send_ticket","")
    demand(uuid.UUID(ticket).hex==ticket, "缺少有效的待发正文编号")
    record=json.loads((folder/(ticket+".json")).read_text(encoding="utf8"))
    demand(record.get("audit",False) is audit,"验收单和正式课堂单不能互换")
    demand(record.get("question_message")==payload.get("question_message"),"追问原话与本次发送单不符")
    approved=gate.release(record["freeze"])
    if source_block is not None:
        demand((source_block,record["stage"],record["material"])==
               tuple(approved[k] for k in ("block_id","stage_id","material_id")), "发送封签绑定另一课节或材料")
    chat=record.get("transport")=="work-text-v1"
    authorized_date=None
    if store is not None:
        follow=gate._candidate(approved["candidate_id"])["spec"].get("followup")
        demand(bool(follow)==bool(payload.get("question_message")),"普通讲稿和追问封签不能互换")
        authorized_date=check_active_seal(store,payload["block_id"],approved,follow,delivery="chat" if chat else "reader")
    demand(record.get("mode","LIVE")==gate.mode and approved["body"]==record["body"] and approved["body_sha256"]==record["sha256"]
           and approved["page_sha256"]==record["page_sha256"],"讲解或阅读页的封签已变化")
    if chat:
        demand(not audit and not approved["figures"] and record["authorized_date"]==authorized_date
               and (record["block"],record["stage"],record["material"],record["day"],record["revision"])==
               (payload["block_id"],payload["stage_id"],payload["material_id"],state["day"],state["revision"]),
               "本次聊天正文的课节、日期或账本版本已变化")
        proof=_sent_chat(record)
        demand(payload["source_ref"]==proof["message"] and not any(
            d.get("source_ref")==proof["message"] for d in state["deliveries"]+state.get("followup_deliveries",[])),
            "聊天发送回执不一致或已经登记")
        return {**proof,"freeze":record["freeze"],"ticket":ticket,"transport":"work-text-v1"}
    route=ticket_url(folder,ticket)
    message=notice(route,audit=audit)
    demand(record.get("transport")=="frozen-page-v2" and record["sent_text"]==message and record["thread"]==binding()["threadId"],
           "通知、交付版本或会话与本单不符；历史单据只读")
    reader=json.loads((folder/ticket/"receipt.json").read_text(encoding="utf8"))
    demand(reader["mode"]==gate.mode and reader.get("ticket")==ticket and reader.get("audit",False) is audit
           and reader.get("route_sha256")==hashlib.sha256(route.encode()).hexdigest()
           and datetime.fromisoformat(reader["observed"])>=datetime.fromisoformat(record["after"])
           and reader["mathCount"]==len(approved["formulas"]) and reader["imageCount"]==len(approved["figures"])
           and reader["body_sha256"]==approved["body_sha256"] and reader["page_sha256"]==approved["page_sha256"],
           "缺少对应发送单、阅读页和图式的本次实际显示回执")
    demand((record["block"],record["stage"],record["material"],record["day"])==
           (payload["block_id"],payload["stage_id"],payload["material_id"],state["day"])
           and issued_revision_matches(state,record,reader,authorized_date=None if audit else authorized_date),
           "本次待发内容的活动、日期或账本版本已变化")
    proof=readback(record["sent_text"],hashlib.sha256(record["sent_text"].encode()).hexdigest(),record["after"],binding()["threadId"],
                   Path(__file__).resolve().parents[2],exclusive_url=route)
    demand(json.loads((folder/ticket/"通知回读.json").read_bytes())==proof,"阅读端与 Work 通知签回不一致")
    demand(all(d.get("source_ref")!=proof["message"] for d in state["deliveries"]+state.get("followup_deliveries",[])), "此消息已经登记")
    demand(payload["source_ref"]==proof["message"],"发送记录与实际消息不一致")
    return {**proof,"freeze":record["freeze"],"ticket":ticket,"reader":reader}


def _sent_chat(record):
    text=chat_text(record["body"],record["chat_footer"])
    demand(record["sent_text"]==text and record["thread"]==binding()["threadId"],"聊天正文或当前会话与发送单不同")
    return readback(text,hashlib.sha256(text.encode()).hexdigest(),record["after"],record["thread"],
                    Path(__file__).resolve().parents[2])


def sent_id(store,ticket):
    demand(uuid.UUID(ticket).hex==ticket, "无效的待发单号")
    record=json.loads((store.home/"待发正文"/(ticket+".json")).read_text(encoding="utf8"))
    if record.get("transport")=="work-text-v1":
        return _sent_chat(record)
    sent=record["sent_text"]
    route=ticket_url(store.home/"待发正文",ticket)
    demand(record.get("transport")=="frozen-page-v2" and sent==notice(route),"该单不属于本版冻结页递送")
    return readback(sent,hashlib.sha256(sent.encode()).hexdigest(),record["after"],binding()["threadId"],
                    Path(__file__).resolve().parents[2],exclusive_url=route)
