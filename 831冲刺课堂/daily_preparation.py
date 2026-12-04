"""教师私有备课。只显示登记和证据标识，真实课堂入口与学习账独立。"""
import argparse
import json
from pathlib import Path
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

from classroom import source_root
from course import Catalog
from prep_backup import backup
from storage import machine_home
from teacher_gate1 import protocol
from teacher_pipeline import TeacherGate, canon, demand, digest, exclusive, identity, load, save


SPEC_DIRS=("前三日送审规格","首日后半原页配对","第三日原页配对","第三日教师备课规格",
           "第二日教材核对/规格","第二日教材核对/增量规格","第二日教材核对/最后五段规格","逐日教师规格")


def lesson_id(spec):
    return tuple(spec[k] for k in ("block_id","stage_id","material_id"))


def registered(catalog,date):
    day=next((d for d in catalog.plan["days"] if d["date"]==date),None)
    demand(day is not None,"日期未编入当前冲刺课表")
    return [(b["id"],s["stageId"],m["materialId"]) for b in day["blocks"] if b.get("activity")
            for s in catalog.stages(b["id"]) for m in s["materials"] if m["contentType"]=="teaching"]


def inventory(home,date):
    root=source_root()
    required=registered(Catalog(root),date)
    specs={}
    candidates={}
    store=home/"教师审查"
    for folder in SPEC_DIRS:
        for path in (home/folder).rglob("*.json"):
            if len(path.stem)!=64:
                continue
            item=load(path)
            if not isinstance(item,dict) or not {"scope","stage_id","material_id","block_id"}<=item.keys():
                continue
            if lesson_id(item) not in required or item["scope"]!="complete-stage" or item.get("followup"):
                continue
            demand(path.stem==digest(canon(item)),f"私有规格编号与内容不符：{path.name}")
            specs[path.stem]=item
    for path in (store/"candidates").glob("*.json"):
        c=load(path)
        demand(digest(canon(c))==path.stem and c["mode"]=="LIVE","教师候选原件或运行身份不符")
        item=c["spec"]
        if lesson_id(item) in required and item.get("scope")=="complete-stage" and not item.get("followup"):
            key=digest(canon(item))
            specs[key]=item
            candidates[path.stem]=(key,c.get("parent"))
    return required,specs,candidates


def status(home,date):
    required,specs,candidates=inventory(home,date)
    seals={k:[] for k in required}
    stale=[]
    store=home/"教师审查"
    if (store/"mode.json").is_file():
        gate=TeacherGate(source_root(),store,mode="LIVE")
        pin=digest(canon(protocol()))
        for path in (store/"freezes").glob("*.json"):
            record=load(path)
            if record["candidate_id"] not in candidates:
                continue
            if record.get("protocol_sha256")!=pin:
                stale.append({"freeze":path.stem,"reason":"历史协议"})
                continue
            try:
                body=gate.release(path.stem)
                if body["scope"]=="complete-stage":
                    seals[lesson_id(body)].append(path.stem)
            except (OSError,ValueError,TypeError,KeyError) as exc:
                stale.append({"freeze":path.stem,"reason":str(exc)})
    rows=[]
    for block,stage,material in required:
        target=(block,stage,material)
        available=sorted(k for k,v in specs.items() if lesson_id(v)==target)
        rows.append({"block":block,"stage":stage,"material":material,"specs":available,
                     "candidates":sorted(c for c,(s,_) in candidates.items() if s in available),"validSeals":seals[target]})
    return {"date":date,"registered":len(rows),"withSpecs":sum(bool(x["specs"]) for x in rows),
            "withValidSeal":sum(bool(x["validSeals"]) for x in rows),"stages":rows,"unusableSeals":stale}


def choose_next(report):
    """Pick in course order. An earlier incomplete prerequisite keeps its place."""
    row=next((x for x in report["stages"] if not x["validSeals"]),None)
    if row is None:
        return {"date":report["date"],"action":"登记讲授清单均有有效封签"}
    if not row["specs"]:
        action="先核本段原件和接手任务"
    elif row["candidates"]:
        action="复查本段现存稿与独审记录，保留退件并针对原因修订"
    elif len(row["specs"])!=1:
        action="核唯一适用的来源规格"
    else:
        action="将已绑定来源的规格交教师生成与独立审查"
    return {"date":report["date"],"action":action,**row}


def run_window(home,date,limit):
    """Keep dispatching in calendar order while the current piece and backup are valid."""
    demand(limit>0,"本次工作窗口须给出正数段数")
    # A seal can exist before its mirror finishes. Repair this boundary before
    # considering the sealed stage no longer pending.
    backup()
    receipts=[]
    for _ in range(limit):
        next_row=choose_next(status(home,date))
        if "stage" not in next_row or len(next_row["specs"])!=1 or len(next_row["candidates"])>1:
            return {"date":date,"outcome":"waiting","next":next_row,"jobs":receipts}
        spec=next_row["specs"][0]
        candidate=next(iter(next_row["candidates"]),None)
        outcome=run(home,SimpleNamespace(date=date,stage=None,spec=spec,candidate=candidate,parent=None,retry_of=None))
        receipts.append(outcome)
        if outcome.get("outcome")!="frozen" or outcome.get("backup")!="verified":
            return {"date":date,"outcome":"stopped","next":next_row,"jobs":receipts}
        key=(next_row["block"],next_row["stage"],next_row["material"])
        current=next((x for x in status(home,date)["stages"] if (x["block"],x["stage"],x["material"])==key),{})
        demand(outcome["freeze"] in current.get("validSeals",[]),"备课任务成功回执没有对应可取回的整段封签，停止推进")
    return {"date":date,"outcome":"window_complete","jobs":receipts,"next":choose_next(status(home,date))}


def run(home,args):
    _,specs,candidates=inventory(home,args.date)
    potential=[k for k,s in specs.items() if (not args.stage or s["stage_id"]==args.stage)
               and (not args.spec or k==args.spec)]
    if args.candidate:
        demand(args.candidate in candidates,"候选未绑定本日已登记的整段讲稿")
        potential=[k for k in potential if k==candidates[args.candidate][0]]
    demand(len(potential)==1,"没有唯一匹配的本日整段规格；根据 status 指定准确 spec 编号。")
    spec_id=potential[0]
    spec=specs[spec_id]
    if args.parent:
        demand(args.parent in candidates and lesson_id(specs[candidates[args.parent][0]])==lesson_id(spec),
               "修订须给出同一活动、阶段、材料的真实父稿")
    if args.candidate and args.parent:
        demand(candidates[args.candidate][1]==args.parent,"候选与修订父稿不对应")
    store=home/"教师审查"
    gate=TeacherGate(source_root(),store,mode="LIVE")
    pin=digest(canon(protocol()))
    anchor={"date":args.date,"spec":spec_id,"protocol":pin,"parent":args.parent,"candidate":args.candidate}
    if args.retry_of:
        old=store/"daily-preparation"/identity(args.retry_of)/"result.json"
        demand(old.exists(),"找不到前次故障的原始记录")
        previous=load(old)
        demand(previous["anchor"]==anchor and previous["outcome"]=="error","仅可显式重试同一版本的运行故障；退回稿须另交修订")
    job=digest(canon([anchor,args.retry_of]))
    folder=store/"daily-preparation"/job
    with exclusive(store/"locks"/("prep-"+spec_id+".lock")):
        result_file=folder/"result.json"
        if not result_file.exists():
            candidate=None
            try:
                marker=folder/"dispatch.json"
                if args.candidate:
                    candidate=args.candidate
                elif (folder/"candidate.json").exists():
                    candidate=load(folder/"candidate.json")["candidate"]
                else:
                    # Re-scan while holding the per-spec lock, including after an interrupted generation.
                    _,_,latest=inventory(home,args.date)
                    possible=[k for k,pair in latest.items() if pair==(spec_id,args.parent)]
                    demand(len(possible)<=1,"已有多份匹配原稿；按 status 明确指定 candidate")
                    if possible:
                        candidate=possible[0]
                    else:
                        demand(not marker.exists(),"派发已开始但找不到对应原稿，请核实际生成回执后显式重试")
                        save(marker,canon(anchor))
                        candidate=gate.generate(spec,parent=args.parent)
                save(folder/"candidate.json",canon({"candidate":candidate}))
                review=gate.review(candidate)
                result={"outcome":"frozen" if review["allowed"] else "rejected",
                        "review":digest(canon(review)),"issues":review["result"]["issues"]}
                if review["allowed"]:
                    freeze=gate.freeze(candidate)
                    verified=gate.release(freeze)
                    demand(verified["scope"]=="complete-stage" and lesson_id(verified)==lesson_id(spec),
                           "未取得对应整段真实封签")
                    result["freeze"]=freeze
            except Exception as exc:
                result={"outcome":"error","error":str(exc),"errorType":type(exc).__name__}
            result.update(job=job,candidate=candidate,anchor=anchor,
                          saved=datetime.now(timezone.utc).isoformat())
            save(result_file,canon(result))
        result=load(result_file)
        if result.get("outcome")=="frozen":
            checked=gate.release(result["freeze"])
            demand(checked["scope"]=="complete-stage" and lesson_id(checked)==lesson_id(spec),
                   "旧任务的整段封签与当前材料已不能对应")
    # Replaying the same job only retries a pending backup; the original result stays immutable.
    try:
        copied=backup()
        receipt={"result_sha256":digest(result_file.read_bytes()),"verified":True}
        from storage import binding
        remote=Path(binding()["backupRoot"])/"教师资产"/"教师审查"/"daily-preparation"/job
        demand(digest((remote/"result.json").read_bytes())==receipt["result_sha256"],"第二盘结果校验失败")
        save(remote/"backup.json",canon(receipt))
        save(folder/"backup.json",canon(receipt))
        return {**result,"backup":"verified","mirrored":copied}
    except (ValueError,OSError) as exc:
        failed=canon({"at":datetime.now(timezone.utc).isoformat(),"job":job,"error":str(exc)})
        save(folder/"backup-failures"/(digest(failed)+".json"),failed)
        return {**result,"backup":"pending","backupError":str(exc)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="cmd",required=True)
    show=commands.add_parser("status");show.add_argument("date")
    todo=commands.add_parser("next");todo.add_argument("date")
    window=commands.add_parser("window");window.add_argument("date");window.add_argument("--limit",required=True,type=int)
    execute=commands.add_parser("run");execute.add_argument("date")
    select=execute.add_mutually_exclusive_group(required=True)
    select.add_argument("--spec");select.add_argument("--stage")
    execute.add_argument("--candidate");execute.add_argument("--parent");execute.add_argument("--retry-of")
    args=parser.parse_args()
    try:
        if args.cmd=="run":
            result=run(machine_home(),args)
        elif args.cmd=="window":
            from admission import gates
            demand(gates()[0]["passed"], "教学机制未完成独立准入，暂不连续派备课")
            result=run_window(machine_home(),args.date,args.limit)
        else:
            result=status(machine_home(),args.date)
            if args.cmd=="next":
                result=choose_next(result)
    except (ValueError,OSError,KeyError) as exc:
        print(json.dumps({"outcome":"blocked","reason":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if result.get("outcome") in ("error","rejected","stopped") or result.get("backup")=="pending" else 0


if __name__=="__main__":
    sys.exit(main())
