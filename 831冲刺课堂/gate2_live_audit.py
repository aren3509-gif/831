"""Issue engineering-only Work notices and preserve the actual receipt in the LIVE database."""
from contextlib import closing
from datetime import datetime,timezone
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

from classroom import demand, stores
from journal import BJ, canonical, digest
from storage import binding
from verified_delivery import _gate, _issue, _confirm_ticket, ticket_url
from work_readback import readback


def folder(store):
    return store.home/"交付复验"


def read(file):
    return json.loads(file.read_bytes())


def issue(store,seal):
    book=store.ledger()
    s=book.state()
    demand(s["phase"]=="locked" and not s["revision"] and not s["authorized"],"本次真实验收须在零学习事件的锁定状态下进行")
    gate=_gate(store,s,None)
    item=gate.release(seal)
    spec=gate._candidate(item["candidate_id"])["spec"]
    demand(item["mode"]=="LIVE" and item["scope"]=="complete-stage" and not spec.get("followup"),"须有实审的常规完整封签")
    date=datetime.now(BJ).date().isoformat()
    course_day=s["day"] or book.course_day_one or date
    demand(date in book.days and book._course_date_available(course_day,date+"T00:00:00+08:00"),"验收须在本版实际备考日期内")
    day=next((d for d in gate.catalog.plan["days"] if d["date"]==course_day),{})
    demand(any(b["id"]==item["block_id"] for b in day.get("blocks",[])),"验收只使用当前待开课程日登记的讲解封签")
    ticket=_issue(store,s,item,seal,None,folder(store),audit=True)
    return {**ticket,"formulaCount":len(item["formulas"]),"figureCount":len(item["figures"])}


def http(url):
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with client.open(url,timeout=8) as response:
            return response.status,response.read()
    except urllib.error.HTTPError as error:
        return error.code,error.read()


def browser(url,slot):
    edge=Path(os.environ["ProgramFiles(x86)"])/"Microsoft/Edge/Application/msedge.exe"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        proc=subprocess.Popen([str(edge),"--headless","--disable-gpu","--no-first-run","--no-proxy-server",
            "--disable-background-networking","--user-data-dir="+profile,url],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            for _ in range(160):
                if (slot/"receipt.json").is_file():
                    return read(slot/"receipt.json")
                time.sleep(.25)
            raise ValueError("本机接收端未返回当前单号的显示回执")
        finally:
            proc.terminate()
            proc.wait(timeout=12)


def ticket(store,identity):
    demand(uuid.UUID(identity).hex==identity,"验收单号有误")
    base=folder(store)
    record=read(base/(identity+".json"))
    demand(record.get("audit") is True and record["thread"]==binding()["threadId"],"须使用当前 Work 会话的验收票")
    return record,base/identity,ticket_url(base,identity)


def prove_work(record,body,url=None):
    return readback(body,sha256(body.encode()).hexdigest(),record["after"],record["thread"],
                    Path(__file__).resolve().parents[2],exclusive_url=url)


def check_chain(book,db):
    meta=book._header(db)
    rows=[]
    prior=meta
    for revision,identity,prev,checksum,raw in db.execute(
        "SELECT revision,ticket,previous,digest,payload FROM gate2_deliveries ORDER BY revision"):
        value=json.loads(raw)
        mail={"revision":revision,"ticket":identity,"previous":prev,"payload":value}
        demand(revision==len(rows)+1 and prev==prior and digest(mail)==checksum and identity==value["ticket"],
               "验收回执校验链有断裂")
        prior=checksum
        rows.append({**mail,"digest":checksum})
    return rows


def append_audit(store,proof):
    """Add only an append-only audit table. No learning event or authorization is created."""
    book=store.ledger()
    book.path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(book.path,isolation_level=None,timeout=15)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        book._header(db,create=True)
        s,_,_=book._load(db)
        demand(s["mode"]=="LIVE" and not s["revision"] and not s["authorized"] and s["phase"]=="locked",
               "真实学习账已改变，复验不得并入课堂事件")
        db.execute("CREATE TABLE IF NOT EXISTS gate2_deliveries (revision INTEGER PRIMARY KEY,ticket TEXT UNIQUE,previous TEXT,digest TEXT,payload TEXT)")
        for action in ("UPDATE","DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS keep_gate2_{action} BEFORE {action} ON gate2_deliveries "
                       "BEGIN SELECT RAISE(ABORT,'append-only audit'); END")
        rows=check_chain(book,db)
        old=next((r for r in rows if r["ticket"]==proof["ticket"]),None)
        if old:
            demand(old["payload"]==proof,"同一验收票已绑定另一回执")
            db.commit()
            return old
        mail={"revision":len(rows)+1,"ticket":proof["ticket"],
              "previous":rows[-1]["digest"] if rows else book._header(db),"payload":proof}
        checksum=digest(mail)
        db.execute("INSERT INTO gate2_deliveries VALUES(?,?,?,?,?)",
                   (mail["revision"],mail["ticket"],mail["previous"],checksum,canonical(proof)))
        db.commit()
    state=book.state()
    demand(state["revision"]==0 and not state["authorized"] and state["effective_seconds"]==0,"验收记录不是学习事件")
    return {**mail,"digest":checksum}


def copy_and_check(store,witness):
    book=store.ledger()
    target=store.backups/"交付复验"/("v"+str(witness["revision"])+"-"+witness["digest"]+".sqlite3")
    if not target.exists():
        book.backup(target)
    report=inspect(store,target)
    demand(report["auditHead"]==witness["digest"],"第二盘回执与当次写回不符")
    return {"copy":str(target),"audit":report}


def inspect(store,path):
    book=store.journal(path)
    verified=book.verify()
    with book._reader() as db:
        rows=check_chain(book,db)
    demand(rows and verified["revision"]==0,"恢复账未处在同版隔离审计边界")
    public=[{"kind":r["payload"]["kind"],"auditRevision":r["revision"],
             "notificationSha256":r["payload"]["work"]["sha256"],"seal":r["payload"]["seal"]} for r in rows]
    return {"learning":verified,"auditRevision":len(rows),"auditHead":rows[-1]["digest"],"cases":public}


def finish(store,identity,malformed_suffix=None):
    r,slot,url=ticket(store,identity)
    s=store.ledger().state()
    gate=_gate(store,s,None)
    approved=gate.release(r["freeze"])
    if malformed_suffix is None:
        work=prove_work(r,r["sent_text"],url)
        browser(url,slot)
        status,real= http(url+"/original")
        demand(status==200 and sha256(real).hexdigest()==approved["page_sha256"],"读回原始页不同")
        proof=_confirm_ticket(s,{"send_ticket":identity,"block_id":r["block"],"stage_id":r["stage"],
                 "material_id":r["material"],"source_ref":work["message"]},gate,folder(store),audit=True)
        row={"ticket":identity,"kind":"work_browser","seal":r["freeze"],"work":work,"verified":proof["reader"]}
    else:
        work=prove_work(r,r["sent_text"]+malformed_suffix)
        try:
            prove_work(r,r["sent_text"],url)
        except ValueError as e:
            demand("非标准消息" in str(e),"必须确知拒绝的是实际畸变通知")
        else:
            raise ValueError("畸变通知被错误接收")
        statuses=[http(url+path)[0] for path in ("","/original","/probe.js")]
        demand(statuses==[409,409,409] and not (slot/"receipt.json").exists(),"错误通知仍可打开正文")
        row={"ticket":identity,"kind":"rejected_work","seal":r["freeze"],"work":work,"statuses":statuses}
    saved=append_audit(store,row)
    mirror=copy_and_check(store,saved)
    (slot/"closed").touch()
    return {"auditRevision":saved["revision"],"digest":saved["digest"],"proof":row,**mirror}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    p=sub.add_parser("issue"); p.add_argument("seal")
    p=sub.add_parser("finish"); p.add_argument("ticket"); p.add_argument("--malformed-suffix")
    p=sub.add_parser("probe"); p.add_argument("ticket")
    p=sub.add_parser("recover"); p.add_argument("snapshot",type=Path)
    args=parser.parse_args()
    store=stores()
    if args.action=="issue":
        result=issue(store,args.seal)
    elif args.action=="finish":
        result=finish(store,args.ticket,args.malformed_suffix)
    elif args.action=="probe":
        _,_,url=ticket(store,args.ticket)
        result={"statuses":[http(url+path)[0] for path in ("","/original","/probe.js")]}
    else:
        copy=folder(store)/"恢复验证"/(uuid.uuid4().hex+".sqlite3")
        store.journal(args.snapshot).backup(copy)
        result={"recovered":inspect(store,copy),"twoVolumes":args.snapshot.drive!=copy.drive}
    print(json.dumps(result,ensure_ascii=False,indent=2))
