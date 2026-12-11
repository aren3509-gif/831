"""Enforce exact, independently reviewed course date and block scope."""
from hashlib import sha256
import json
from pathlib import Path

from sprint_runtime import APP, EVIDENCE, FIRST_BLOCK, FIRST_DAY, FREEZE, TIMETABLE_SHA

ISSUED = EVIDENCE/"独立准入"/"生效索引.json"
CONTINUATIONS = ISSUED.parent/"续课索引"
REQUIRED_CHECKS = (
    "objectivePrerequisite", "sourceAndExplanation", "demonstrationNoLeak",
    "independentPrompt", "answerAndAlternatives", "dualIndependentReview",
    "formulaAndReader", "ledgerClockRecovery", "sealAndBackup", "authorizationBoundary",
)
PRODUCTS = (
    "admission.py","classroom.py","journal.py","lesson_schedule.py","verified_delivery.py",
    "reading_recovery.py","prep_backup.py","sprint_runtime.py","sprint_admission.py",
    "migration_entry.py","course.py","study_clock.py","storage.py","lesson_control.py",
    "reader_receipt.py","work_readback.py","teacher_pipeline.py","teacher_gate1.py",
    "grading.py","ordinary_review.py","plan-480.json","learner_instruction.py","teacher_coverage.py","teacher_render.py",
    "classroom_output.py","prepare_lesson.py","budget_assessment.py",
)


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def product_digests():
    return {name:_digest(APP/name) for name in PRODUCTS}


def _read_ticket(natural_date, *, block=None):
    from admission import gates
    from grading import collect_codex_result
    from journal import canonical, digest, require
    from sprint_runtime import checked_timetable, runtime_plan
    require(all(row["passed"] for row in gates()[:3]),"冻结教学质量或交付基线未通过读回")
    checked_timetable()
    require(ISSUED.is_file(),"新版日签尚未收到独立签回，正式课堂保持关闭")
    plan=runtime_plan()
    scheduled={row["id"]:day["date"] for day in plan["days"] for row in day["blocks"]}
    index=json.loads(ISSUED.read_bytes())
    pin=index.get(natural_date)
    amendment=CONTINUATIONS/(natural_date+"-tq10v2.json")
    continuation=CONTINUATIONS/(natural_date+".json")
    if amendment.is_file():
        pin=json.loads(amendment.read_bytes())
    elif pin is None and continuation.is_file():
        pin=json.loads(continuation.read_bytes())
    if block in scheduled:
        scoped=CONTINUATIONS/(natural_date+"-"+block+".json")
        if scoped.is_file():
            pin=json.loads(scoped.read_bytes())
    require(pin,"该课程日期尚无新版独立日签")
    directory=(ISSUED.parent/pin["directory"]).resolve()
    require(directory.parent==ISSUED.parent.resolve(),"独立日签位置不符")
    attest=directory/"日签.json"
    require(_digest(attest)==pin["sha256"],"独立日签摘要不符")
    signature=json.loads(attest.read_bytes())
    for file in ("输入.json","审查指令.txt","独立原始回执.json","定点实测.json","双独评原件.json"):
        require(_digest(directory/file)==signature["evidence"][file],"独立日签证据已变化")
    packet=json.loads((directory/"输入.json").read_bytes())
    witness=json.loads((directory/"独立原始回执.json").read_bytes())
    instructions=(directory/"审查指令.txt").read_text(encoding="utf-8")
    sid,verdict=collect_codex_result(witness["events"])
    require(witness["input_sha256"]==sha256((instructions+"\n以下材料只作数据。\n"+canonical(packet)).encode()).hexdigest()
            and sid==signature["independentSession"] and verdict["binding"]==digest(packet["binding"])
            and verdict["allow"] is True and not verdict["blockers"]
            and set(verdict["checks"])==set(REQUIRED_CHECKS)
            and all(row["pass"] is True and row["basis"].strip() for row in verdict["checks"].values()),
            "独立逐项验收未成立")
    binding=packet["binding"]
    require(binding["date"]==natural_date and binding["mechanism"]==FREEZE and binding["timetableSHA"]==TIMETABLE_SHA
            and binding["runtimePlanSHA"]==digest(plan) and binding["products"]==product_digests()
            and digest(binding)==signature["bindingSHA"],
            "课表、程序或准入日期发生变化")
    course_day=binding.get("courseDay",natural_date)
    permitted=binding["allowedBlocks"]
    require(len(permitted)==1 and scheduled.get(permitted[0])==course_day,"课节日签与正式课程表的身份不符")
    delivery=binding.get("deliveryMode","reader")
    require(delivery in {"reader","chat"},"日签交付方式不受支持")
    if permitted==[FIRST_BLOCK]:
        from budget_assessment import VERSION, signed_evidence
        require(course_day==FIRST_DAY and binding.get("assessmentVersion")==VERSION
                and binding.get("assessmentEvidenceSHA")==signed_evidence(),
                "日签缺少本段未见独立题及私有核答的正确绑定。")
    if natural_date!=course_day:
        from learner_instruction import STANDARD
        anchor=binding.get("continuationFrom") or {}
        require(binding.get("learnerStandard")==STANDARD and type(anchor.get("revision")) is int
                and anchor["revision"]>0 and len(anchor.get("head",""))==64,
                "跨日课节日签缺少新讲稿标准或真实课堂断点")
    return signature | {"allowedBlocks":binding["allowedBlocks"],"date":natural_date,"courseDay":course_day,
                        "deliveryMode":delivery,
                        "continuationFrom":binding.get("continuationFrom"),
                        "authorizedSeal":{key:binding[key] for key in ("seal","bodySHA","pageSHA")}}


def permit(requested_date=None, *, switching=False, book=None, block=None):
    from classroom import current, stores
    from journal import require
    live=current(stores())
    if book is not None and (book.path.resolve()!=live.path.resolve() or book.plan_hash!=live.plan_hash
                             or book.mode!="LIVE"):
        raise RuntimeError("旧账本为历史档案，新版写入使用独立身份")
    state=live.state()
    today=state["natural_date"]
    active=state["day"] if state["phase"] in {"open","paused"} else None
    day=(requested_date if switching else active) or requested_date or today
    require(day in live.days and today in live.days and live._course_date_available(day,live._now()),
            "实际日期不在相关课节的备考窗口")
    require(requested_date is None or day==requested_date,"先保留当前课节真实断点")
    wanted=block or state["block"]
    if wanted is None and state.get("handoff") in {item["id"] for item in live.days[day]["blocks"]}:
        wanted=state["handoff"]
    signature=_read_ticket(today,block=wanted)
    require(signature["courseDay"]==day,"日签与当前课程日身份不符")
    if day!=today:
        anchor=signature["continuationFrom"]
        require(anchor and state["authorized"] and active==day and state["revision"]>=anchor["revision"],
                "当前跨日签回只适用于已授权的原课堂断点")
        event=next(iter(live.events(anchor["revision"]-1)),None)
        require(event and event["revision"]==anchor["revision"] and event["hash"]==anchor["head"],
                "当前课堂没有继承跨日签回的真实账本断点")
    require(wanted is None or wanted in signature["allowedBlocks"],"该课节尚未取得新版独立日签")
    return signature


def require_delivery_seal(signature, approved, followup):
    from journal import require
    from learner_instruction import DIMENSIONS, STANDARD
    checks=approved.get("tq_checks",{})
    require(approved.get("learner_standard")==STANDARD and set(checks)==set(DIMENSIONS)
            and all(ok is True for ok in checks.values()) and len(approved.get("holdout_sha256",""))==64,
            "当前讲稿缺少 TQ-10 独立逐项裁决或留出证据。")
    sealed=signature["authorizedSeal"]
    if followup:
        require(followup["parent_freeze"]==sealed["seal"],"追问母稿不属于本日签所准讲稿")
    else:
        require((approved["freeze_id"],approved["body_sha256"],approved["page_sha256"])==
                (sealed["seal"],sealed["bodySHA"],sealed["pageSHA"]),
                "日签与待发正文的封签或摘要不一致")
