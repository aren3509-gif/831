"""为备课取指定课堂事件的只读片段。用原账本接口校验整条链，不复制或更新学情。"""
import re
from pathlib import Path


ALLOWED={"draft","freeze","assess","help","exposure","checkpoint","close_block","pause",
         "begin_attempt","legacy_review","delivery","followup_delivery","close_day","reschedule"}


def event_source(gate,ref,*,image=False):
    from journal import Journal
    from teacher_pipeline import canon,demand,digest,nonempty
    required={"journal_event","revision","event_hash","pointer"}
    demand(isinstance(ref,dict) and set(ref)==required and nonempty(ref["journal_event"])
           and type(ref["revision"]) is int and ref["revision"]>0,"课堂历史须给真实事件、版本、事件摘要和具体字段。")
    if gate.mode=="LIVE":
        from classroom import stores
        ledger=stores().ledger()
    else:
        ledger=gate.test_journal
    demand(isinstance(ledger,Journal) and ledger.mode==gate.mode,"备课历史不能跨读 TEST 和 LIVE 账本。")
    entries=ledger.events(after=ref["revision"]-1)
    demand(entries and entries[0]["revision"]==ref["revision"],"课堂原事件尚无可读记录。")
    event=entries[0]
    demand(event["event_id"]==ref["journal_event"] and event["hash"]==ref["event_hash"] and event["kind"] in ALLOWED,
           "该事件未与已验证的原账本对应或不属于普通教学。")
    payload=event["payload"]
    demand("year" not in payload and not re.search(r"(?:index-|PAPER:)(?:2019|2023)(?:-|$)",canon(payload).decode()),
           "保护卷内容只能走原考试通道。")
    field=ref["pointer"]
    match=re.fullmatch(r"/payload/(text|next|note|reason|quote|summary|unfinished|status|level|outputs|result|claim|target_id|source_ref|attachments/([0-9]+))",field or "")
    demand(match,"仅可引用与这次判断有关的一个具体教学字段。")
    name=match[1]
    attachment=None
    if name.startswith("attachments/"):
        index=int(match[2])
        items=payload.get("attachments",[])
        demand(0<=index<len(items),"所引学生附件不在该次原稿中。")
        attachment=items[index]
        content=ledger.attachment_bytes(attachment["sha256"])
        demand(len(content)==attachment["size"] and attachment["media_type"] in {"image/png","image/jpeg","image/webp"},
               "原件尚未获得可核图像的字节。")
        if image:
            return Path(attachment["name"]).name,content
        excerpt=canon(attachment).decode()
    else:
        demand(not image and name in payload,"事件中没有这个教学字段。")
        val=payload[name]
        excerpt=val if isinstance(val,str) else canon(val).decode()
    demand(nonempty(excerpt) and len(excerpt)<=16000,"所选原事件内容为空或超出当前稿件所需范围。")
    return {**ref,"path":"课堂运行账本/"+gate.mode+"/"+event["event_id"],"sha256":event["hash"],
            "excerpt":excerpt,"excerpt_sha256":digest(excerpt.encode()),"kind":event["kind"],"at":event["at"],
            "source_ref":payload.get("source_ref"),"attempt_id":payload.get("attempt_id"),"plan_sha256":ledger.plan_hash,
            "as_of_revision":event["revision"],"scope":"只支持此事件发生时的原文或状态；以后有变化须另引新的真实事件。"}
