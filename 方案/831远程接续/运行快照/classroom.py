"""831 冲刺课堂的教师入口。打开课堂和查看断点均不会启动课程。"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from journal import JournalError, actual_study_dates, date_at
from storage import Storage, binding, machine_home, read
from course import ACTIVE_PLAN, ARCHIVED_PLAN

HERE = Path(__file__).resolve().parent
BJ = timezone(timedelta(hours=8))


def sha(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def demand(ok, message):
    if not ok:
        raise JournalError(message)


def locked_source_root():
    for candidate in (HERE.parent/"831只读底本", HERE.parent):
        if (candidate/"方案"/"课堂执行"/"R5当前升级准入.json").is_file():
            return candidate
    raise JournalError("缺少已核的仓库底本；教师按恢复说明重新取回锁定提交。")


def projected_source_root(locked, plan):
    revision = plan.get("curriculumRevision")
    if not revision:
        return locked
    from course import REG
    active = revision["registrySHA256"]
    assets = revision["assets"]
    lesson = "资料/冲刺课堂第1课程日修订/闭区间跟写-v2.json"
    correction = "资料/冲刺课堂第1课程日修订/整日防泄露补修-v2.json"
    followup = "资料/冲刺课堂第1课程日修订/整日防泄露补修-次轮-v3.json"
    final = "资料/冲刺课堂第1课程日修订/存量购买力定点修订-v4.json"
    allowed = ({REG, lesson}, {REG, lesson, correction}, {REG, lesson, correction, followup},
               {REG, lesson, correction, followup, final})
    demand(set(assets) in allowed and assets[REG]==active
           and len(active)==64 and all(c in "0123456789abcdef" for c in active)
           and sha(locked/REG)==revision["baselineRegistrySHA256"], "课表修订与锁定登记不符")
    folder=(machine_home()/"课程底本版本").resolve()
    view=(folder/active).resolve()
    demand(view.parent==folder and all((view/n).is_file() and sha(view/n)==h for n,h in assets.items()),
           "缺少对应课程修订实物，停止取用")
    return view


def source_root():
    # Faculty evidence continues to resolve original cited files in this root.
    # Only the catalogue reads the explicitly replaced materials.
    locked=locked_source_root()
    projected_source_root(locked,read(ACTIVE_PLAN))
    return locked


def stores(*,archive=False,legacy_effective=False):
    home = machine_home()
    backups = Path(binding().get("backupRoot", home/"恢复点"))
    if archive:
        return Storage(home,backups,ARCHIVED_PLAN,locked_source_root())
    if legacy_effective:
        return Storage(home/"有效学习480",backups/"有效学习480",ACTIVE_PLAN,source_root())
    from sprint_runtime import NAMESPACE, runtime_plan
    return Storage(home/NAMESPACE,backups/NAMESPACE,runtime_plan(),source_root())


def verify_sources(full=False):
    base, pin = locked_source_root(), read(HERE/"baseline.json")
    quick = ("当前版本.json","交接状态.md","授课权.json",pin["admission"],pin["runtime"],"方案/30天任务配置.json")
    names = {n:pin["files"][n] for n in quick}
    if full:
        names.update(pin["files"])
        demand(sha(base/pin["admission"])==pin["files"][pin["admission"]],"准入文件与锁定版本不符。")
        gate = read(base/pin["admission"])
        names.update(gate["approvedSourceHashes"])
    drift = [n for n,h in names.items() if not (base/n).is_file() or sha(base/n) != h]
    demand(not drift, "来源漂移，停止发题。请核对这些路径："+", ".join(drift[:8]))
    active_plan=read(ACTIVE_PLAN)
    current_base=projected_source_root(base,active_plan)
    if current_base!=base:
        from course import REG
        revision = active_plan["curriculumRevision"]
        demand(all((current_base/n).is_file() and sha(current_base/n)==(revision["registrySHA256"] if n==REG else h)
                   for n,h in names.items()), "课堂修订底本存在额外漂移")
    return {"commit":pin["commit"], "filesVerified":len(names), "approvedFiles":pin["approvedFiles"] if full else None}


def current(store):
    book = store.ledger()
    if not book.path.exists():
        if store.versions():
            return store.recover()
        demand(not store.last_known(),"已有学习回执，工作库和备份暂时不可达。请恢复存储连接再接课。")
    elif store.last_known():
        store.check_head(book.state(),book)
    return book


def checkpoint(store, book):
    try:
        path = store.snapshot(book)
        return {"backup":"verified" if path else "empty", "file":str(path) if path else None}
    except (OSError, ValueError, sqlite3.Error) as err:
        return {"backup":"pending","error":str(err),"action":"保留工作库并重试同一事件或 resume，核对备份回执。"}


def summary(book):
    state = book.state()
    old=read(locked_source_root()/"方案/课堂执行/正式课堂运行证据R5.json")
    result = {k:state.get(k) for k in ("namespace","mode","revision","head_hash","authorized","phase","day",
                                         "block","handoff","occupied_seconds","remaining_seconds","clock_review_needed",
                                         "plan_version","effective_seconds","pending_study_seconds","effective_target_seconds","active_study",
                                         "course_day_one","natural_date","effective_seconds_by_natural_date","natural_remaining_seconds",
                                         "formal_seconds_by_natural_date","carryover_seconds_by_natural_date","effective_seconds_by_course_day","carrying_prior_course","daily_opening")}
    result["oldCourse"] = {"date":old["formalStartDate"],"day":old["day"],"closed":old["occupiedClock"]["closed"],
                           "occupiedMinutes":old["occupiedClock"]["occupiedMinutes"],
                           "reference":"交接状态.md"}
    result["lastEvents"] = [{k:e[k] for k in ("revision","event_id","kind","at")} for e in book.events(max(0,state["revision"]-5))]
    if book.sprint:
        result["courseId"] = book.days.get(state["day"], {}).get("courseId")
        result["confirmedStudySeconds"] = sum(state["effective_seconds_by_natural_date"].values())
        result["timetableSHA256"] = book.plan["timetableSHA256"]
    result["todayAdjustments"]=state["days"].get(state["day"],{}).get("reschedules",[])
    if result["todayAdjustments"]:
        result["currentSchedule"]=state["current_schedule"]
    result["attempts"] = {aid:{k:a[k] for k in ("target_id","work_block","work_mode","draft_ids","freeze_ids","assessments")}
                          for aid,a in state["attempts"].items() if not a["assessments"] or a["work_block"] == state["block"]}
    result["mocks"] = {y:{"phase":m["phase"],"timedDue":m["timed_due"],"continuationDue":m.get("continuation_due"),
                          "timedFrozen":bool(m.get("timed")),"continuationFrozen":bool(m.get("continuation")),
                          "signedGrades":len(m.get("grades",[])),
                          "currentIndependentTrainingTotal":m.get("current_independent_training_total"),
                          "qualificationRefs":m.get("current_qualification_refs",[])} for y,m in state["mocks"].items()}
    return result


def active(state, block, now=None):
    demand(state["authorized"] and state["phase"]=="open" and state["block"]==block, "先核课堂授权、实际日期和当前活动。")
    natural=(now or datetime.now(BJ)).astimezone(BJ).date().isoformat()
    carry=(state.get("course_day_one") in {"2026-12-04","2026-12-06"} and state["day"] in state.get("preparation_dates",[])
           and natural in state.get("preparation_dates",[]) and state["day"]<natural)
    if carry:
        opening=state.get("daily_opening",{})
        demand(not opening.get("ask") and opening.get("course_date")==state["day"],"按学生当天的补学选择接续。")
    demand((state["day"]==natural or carry) and state.get("remaining_seconds",0)>0,
           "实际课堂日期或本版剩余学习容量不支持继续发题。")
    demand(not any(m["phase"] in {"timed","rest","continuation"} for m in state["mocks"].values()),
           "保护卷仍在进行，只能发本卷净题、收稿和记录时间。")


def selected(catalog, block, stage_id, material_id):
    stages = catalog.stages(block)
    for stage in stages:
        if stage["stageId"] == stage_id:
            for material in stage["materials"]:
                if material["materialId"] == material_id:
                    return stage, material
    raise JournalError("材料、阶段和活动未同时匹配。")


def has_frozen_outputs(state, block, stage, required):
    allowed=set(stage["taskIds"]+stage["scopeIds"])
    covered=set()
    for item in state["attempts"].values():
        if (item["block_id"]==block and item.get("write_stage_id")==stage["stageId"]
                and item["target_id"] in allowed and item["freeze_ids"]):
            covered.update(item["output_ids"])
    return bool(required) and set(required)<=covered


def check_stage_order(state, catalog, stage, historical_writes):
    def verified(stage_id):
        home, prior=catalog.stage_location(stage_id)
        kind=prior["kind"]
        if "write" in kind:
            return stage_id in historical_writes or has_frozen_outputs(state,home,prior,prior["outputKeys"])
        if kind=="freeze-draft":
            deps=prior.get("prerequisites",[])
            return bool(deps) and all(verified(p["stageId"]) for p in deps)
        roles={"answer":"checked_feedback","teaching":"teacher_explanation",
               "netQuestion":"student_prompt","neutralTimerAdministration":"student_prompt"}
        required=[(m["materialId"],roles[m["contentType"]]) for m in prior["materials"] if m["contentType"] in roles]
        return bool(required) and all(any(d["block_id"]==home and d["stage_id"]==stage_id and
                      d.get("material_id")==mid and d["scope"]==scope for d in state["deliveries"]) for mid,scope in required)
    for dep in stage["prerequisites"]:
        demand(verified(dep["stageId"]),"前一阶段还缺实际发送、冻稿或核答回执："+dep["stageId"])


def authorize_material(state, catalog, block, stage_id, material_id, *, now=None):
    active(state, block, now)
    stage, material = selected(catalog,block,stage_id,material_id)
    need = set(material.get("requiresAllFrozenDrafts") or [])
    if material.get("requiresFrozenDraft"):
        need.add(material["requiresFrozenDraft"])
    if material.get("contentType")=="answer":
        demand(need,"核答材料的冻结绑定缺失。")
    old = read(source_root()/"方案/课堂执行/正式课堂运行证据R5.json")["frozenDrafts"] if material.get("historicalDrafts") else {}
    historical_writes=set()
    for item in material.get("historicalDrafts",[]):
        key=item["freezeId"]
        found=old.get(key,{})
        if (found.get("frozen") and found.get("draftVersionId")==item["draftVersionId"]
                and found.get("draftContentSHA256")==item["draftContentSHA256"]
                and sha(source_root()/item["sourceFile"])==item["sourceSHA256"]):
            need.discard(key)
            historical_writes.add(item["writeStageId"])
            # Reviewing an old frozen draft may skip rewriting. The restart still teaches its prerequisite.
            _, historical_stage=catalog.stage_location(item["writeStageId"])
            check_stage_order(state,catalog,historical_stage,set())
    for origin in material.get("freezeSources",[]):
        if origin["freezeId"] not in need or not origin["blockId"]:
            continue
        write = next(s for s in catalog.stages(origin["blockId"]) if s["stageId"]==origin["writeStageId"])
        if has_frozen_outputs(state,origin["blockId"],write,origin["outputKeys"]):
            need.remove(origin["freezeId"])
    demand(not need,"尚缺本任务对应的冻结原稿："+", ".join(sorted(need)))
    check_stage_order(state,catalog,stage,historical_writes)
    return stage, material


def public_schedule(date):
    from sprint_runtime import runtime_plan
    dates = runtime_plan()["days"]
    return [{k:d[k] for k in ("date","theme","minutes","effectiveMinutes","nonStudyMinutes","kind")} for d in dates if not date or date==d["date"]]


def ensure_prerequisites(state, plan, block_id):
    blocks={b["id"]:b for d in plan["days"] for b in d["blocks"]}
    block=blocks.get(block_id)
    if block is None:
        block=next((b for b in state.get("current_schedule",[]) if b["id"]==block_id and b.get("reservationRemainder")),None)
    demand(block is not None,"未知课程块")
    ids={b["activity"]:b["id"] for b in blocks.values() if b.get("activity")}
    for activity, gap in block.get("prerequisites",{}).items():
        prior=ids.get(activity)
        completed=next(((dt,h["blocks"][prior]) for dt,h in state["days"].items()
                        if h["blocks"].get(prior,{}).get("status")=="complete"),None)
        demand(completed, "先修活动尚未真实完成："+activity)
        if gap:
            done,record=completed
            current=state.get("natural_date") or state["day"]
            done=date_at(record["ended"]) if state.get("course_day_one") and record.get("ended") else done
            elapsed=(date.fromisoformat(current)-date.fromisoformat(done)).days
            actual_days=sum(done < dt <= current for dt in actual_study_dates(state) | {current})
            demand(min(actual_days,elapsed)>=gap,"复验间隔尚未满足："+activity)


def exam_review(state, plan, block_id, base, *, now=None):
    active(state,block_id,now)
    row=next(b for d in plan["days"] for b in d["blocks"] if b["id"]==block_id)
    demand(row.get("role")=="examReview","当前活动不是该题的考后讲评")
    m=state["mocks"].get(str(row["year"]),{})
    demand(m.get("timed") and m.get("continuation") and m["grades"],"须先分别封存限时稿、续稿并收到本卷独立签回")
    qid=row["reviewActivity"].removeprefix("CHECK:")
    from grading import rubric,schema
    def one(rows):
        return next(x for x in rows if x["question_id"]==qid)
    return {"question":qid,"timed":one(m["timed"]["rows"]),"continuation":one(m["continuation"]["rows"]),
            "currentEligibility":m.get("current_eligibility",{}).get(qid),
            "qualificationRefs":m.get("current_qualification_refs",[]),
            "mark":one(m["grades"][-1]["rows"]),"reference":one(rubric(base,row["year"],schema()))}


def paper_release(state,plan,base,year,*,now=None):
    now=now or datetime.now(BJ)
    m=state["mocks"].get(str(year),{})
    demand(state["phase"]=="open" and m.get("phase") in {"timed","continuation"} and state["day"]==now.date().isoformat(),
           "须在该年正式模拟的独立计时窗口内取卷。")
    day=next(d for d in plan["days"] if d["date"]==state["day"])
    role="mock" if m["phase"]=="timed" else "continuation"
    demand(day.get("year")==year and any(b["id"]==state["block"] and b["role"]==role for b in day["blocks"]),
           "本卷不属于当前活动。")
    due=m["timed_due"] if role=="mock" else m["continuation_due"]
    demand(now<datetime.fromisoformat(due) and state["remaining_seconds"]>0,"该窗口已到截止时间。")
    from grading import paper_files
    return paper_files(base,year)


def enter():
    ident = binding().get("threadId")
    if ident:
        address="codex://threads/"+str(uuid.UUID(ident))
        os.startfile(address)
    else:
        # A restored installation opens its own project with the same classroom rules.
        subprocess.run(["codex","app",str(HERE)],check=True)


def parser():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="cmd",required=True)
    for name in ("enter","verify","resume","state","events","backup","fields","admission","archive-state","archive-effective-state","priorities","lesson"):
        sub.add_parser(name)
    p=sub.add_parser("focus")
    p.add_argument("block")
    p=sub.add_parser("focus-case")
    p.add_argument("block")
    p.add_argument("identifier")
    p=sub.add_parser("schedule")
    p.add_argument("date",nargs="?")
    p=sub.add_parser("lesson-replan")
    p.add_argument("--apply",type=int,metavar="REVISION")
    p.add_argument("--event-id")
    p=sub.add_parser("recover")
    ident=sub.add_parser("delivery-id")
    ident.add_argument("ticket")
    p.add_argument("--confirmed-head")
    p=sub.add_parser("append")
    p.add_argument("expected_revision",type=int)
    p.add_argument("event_id")
    p.add_argument("kind")
    p.add_argument("--input",type=Path,help="本机私有 JSON 文件；默认从标准输入读 JSON")
    p=sub.add_parser("stages")
    p.add_argument("block")
    p=sub.add_parser("exam-review")
    p.add_argument("block")
    p=sub.add_parser("material")
    p.add_argument("block")
    p.add_argument("stage")
    p.add_argument("material")
    p.add_argument("--freeze",help="教师正文须绑定独审通过的版本")
    p.add_argument("--question-message",help="本次真实追问的消息号；追问单独保存")
    p.add_argument("--chat",action="store_true",help="直接发送审核正文")
    p.add_argument("--chat-footer",type=Path,help="聊天消息的标准记忆引用页脚")
    p=sub.add_parser("paper")
    p.add_argument("year",type=int,choices=(2019,2023))
    return cli


def main(args):
    if args.cmd=="admission":
        from admission import report
        return report()
    if args.cmd in {"paper","stages","material","exam-review","append","focus-case"}:
        from admission import require_live
        require_live(block=getattr(args,"block",None))
    if args.cmd=="enter":
        enter()
        return
    if args.cmd in {"archive-state","archive-effective-state"}:
        archived=stores(archive=args.cmd=="archive-state",legacy_effective=args.cmd=="archive-effective-state")
        return {"archived":True,"plan":archived.plan.name,"classroom":summary(archived.ledger())}
    if args.cmd=="fields":
        from journal import FIELDS
        return {k:sorted(v) for k,v in FIELDS.items()}
    if args.cmd=="schedule":
        if args.date:
            from course import public_day
            store=stores()
            view=public_day(args.date,store.plan)
            state=current(store).state()
            if state["day"]==args.date and state["days"][args.date].get("reschedules"):
                view["originalMinutes"]=view["minutes"]
                view["blocks"]=state["current_schedule"]
                view["minutes"]=sum(b["minutes"] for b in view["blocks"])
                view["effectiveMinutes"]=sum(b["effectiveMinutes"] for b in view["blocks"])
                view["nonStudyMinutes"]=view["minutes"]-view["effectiveMinutes"]
            return view
        return public_schedule(None)
    if args.cmd=="verify":
        return verify_sources(full=True)
    store=stores()
    if args.cmd=="delivery-id":
        from verified_delivery import sent_id
        return sent_id(store,args.ticket)
    if args.cmd=="recover":
        return summary(store.recover(args.confirmed_head))
    book=current(store)
    if args.cmd=="resume":
        integrity=verify_sources()
        from lesson_control import current_overview
        return {"source":integrity,"classroom":summary(book),"lesson":current_overview(book,book.state()),**checkpoint(store,book)}
    if args.cmd=="backup":
        return checkpoint(store,book)
    if args.cmd=="events":
        return book.events()
    state=book.state()
    if args.cmd=="state":
        return state
    if args.cmd=="lesson":
        from lesson_control import current_overview
        return current_overview(book,state)
    if args.cmd=="lesson-replan":
        from lesson_schedule import apply_next,conflict_plan
        if args.apply is None:
            return conflict_plan(book,state)
        from admission import require_live
        require_live()
        demand(args.event_id,"预约须有稳定事件号")
        result=apply_next(book,args.apply,args.event_id)
        return {"reschedule":result,**checkpoint(store,book)}
    verify_sources(full=args.cmd=="append" and args.kind in {"authorize","open_day"})
    plan=book.plan
    if args.cmd in {"priorities","focus","focus-case"}:
        from coach_priority import recommend,case_record
        block=None
        if args.cmd in {"focus","focus-case"}:
            preview=args.cmd=="focus" and state.get("block") is None
            active(state,None if preview else args.block)
            block=next((b for b in state.get("current_schedule",[]) if b["id"]==args.block),{})
            demand(block.get("focusMode"),"此块按原登记阶段授课，无适应性调整模式。")
            if preview:
                demand(args.block not in state["days"][state["day"]]["blocks"],"本日该槽已使用，不能再次预约。")
        if args.cmd=="focus-case":
            return case_record(state,plan,block,args.identifier,store.source)
        from lesson_control import current_overview
        return {**recommend(state,plan,block),"lesson":current_overview(book,state)}
    if args.cmd=="exam-review":
        return exam_review(state,plan,args.block,store.source)
    if args.cmd=="paper":
        return paper_release(state,plan,store.source,args.year)
    if args.cmd in {"stages","material"}:
        cat=book._source_catalog()
        active(state,args.block)
        if args.cmd=="stages":
            return cat.stages(args.block)
        _, source_item=authorize_material(state,cat,args.block,args.stage,args.material)
        if source_item["contentType"]=="teaching":
            from verified_delivery import prepare
            demand(args.freeze,"教师讲解须先取得当前阶段的独审封签")
            demand(args.chat or args.chat_footer is None,"记忆引用页脚只用于聊天交付")
            footer=(args.chat_footer.read_text(encoding="utf-8").rstrip("\n") if args.chat_footer else "") if args.chat else None
            return prepare(store,state,args.block,args.stage,args.material,args.freeze,args.question_message,chat_footer=footer)
        if source_item["contentType"]=="netQuestion":
            from lesson_control import check_prompt
            check_prompt(book,state,args.stage)
        if book.sprint and source_item["contentType"]=="answer":
            reference={"stage_id":args.stage,"material_id":args.material}
            _, bound=book._material(state,reference)
            demand(bound and bound["sources"], "当前核答缺少登记的作答来源。")
            book._checked_material(state,reference,bound)
        item=cat.material(args.block,args.stage,args.material)
        sent={d["stage_id"] for d in state["deliveries"] if d["block_id"]==args.block and d["scope"]=="checked_feedback"}
        item["figures"]=[f for f in item["figures"] if not f.get("afterFeedbackStage") or f["afterFeedbackStage"] in sent]
        return item
    if args.cmd=="append":
        payload=read(args.input) if args.input else json.loads(sys.stdin.read().lstrip("\ufeff"))
        # Identical retried requests are delegated to the ledger even if the class has since advanced.
        previous = next((row for row in book.events(args.expected_revision) if row["event_id"]==args.event_id),None)
        if previous is not None:
            if not book.sprint and args.kind in {"delivery","followup_delivery"} and "work_readback" in previous["payload"]:
                demand("work_readback" not in payload, "发送回执由系统生成")
                payload["work_readback"]=previous["payload"]["work_readback"]
            receipt=book.append(args.expected_revision,args.event_id,args.kind,payload)
            return {"receipt":receipt,**checkpoint(store,book)}
        if args.kind=="begin_block":
            ensure_prerequisites(state,plan,payload["block_id"])
        if args.kind=="exam_feedback":
            report=exam_review(state,plan,payload["block_id"],store.source)
            demand(report["question"]==payload.get("question_id"),"本题讲评与日表的原题编号不符。")
        if args.kind=="delivery":
            _, mat=authorize_material(state,book._source_catalog(),payload["block_id"],payload["stage_id"],payload["material_id"])
            expected={"teaching":"teacher_explanation","netQuestion":"student_prompt","neutralTimerAdministration":"student_prompt",
                      "answer":"checked_feedback"}.get(mat["contentType"])
            demand(expected and expected==payload["scope"],"实际发送身份与此材料不符。")
            if expected=="teacher_explanation" and not book.sprint:
                from verified_delivery import confirm
                payload["work_readback"]=confirm(store,state,payload)
            if mat["contentType"]=="netQuestion":
                from lesson_control import check_prompt
                check_prompt(book,state,payload["stage_id"])
        if args.kind=="followup_delivery" and not book.sprint:
            from verified_delivery import confirm
            demand(payload.get("question_message"),"追问须绑定真实学生原话")
            payload["work_readback"]=confirm(store,state,payload)
        receipt=book.append(args.expected_revision,args.event_id,args.kind,payload)
        return {"receipt":receipt,**checkpoint(store,book)}


if __name__=="__main__":
    from classroom_output import log_private_error, public_result
    sys.stdout.reconfigure(encoding="utf-8")
    options=parser().parse_args()
    try:
        result=main(options)
        if result is not None:
            print(json.dumps(public_result(options.cmd,result),ensure_ascii=False,indent=2,default=str))
    except (ValueError,OSError,KeyError,RuntimeError,sqlite3.Error) as err:
        ref=log_private_error(options.cmd,err)
        print(json.dumps({"status":"课堂操作暂未完成","teacher_receipt":ref},ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
