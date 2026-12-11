"""Keep teacher records out of stdout on the classroom's shared Work surface."""
from hashlib import sha256
import json

from storage import machine_home


def select(result, *keys):
    return {key:result[key] for key in keys if key in result}


def archive(cmd, value):
    from teacher_pipeline import save
    closed=json.dumps({"command":cmd,"record":value},ensure_ascii=False,default=str,
                      separators=(",",":"),sort_keys=True).encode()
    digest=sha256(closed).hexdigest()
    save(machine_home()/"教师证据"/"命令回执"/(digest+".json"),closed)
    return digest


def status(raw):
    view=select(raw,"namespace","mode","revision","head_hash","authorized","phase","day","block",
                "plan_version","effective_seconds","pending_study_seconds","effective_target_seconds",
                "natural_date","natural_remaining_seconds","carrying_prior_course","clock_review_needed",
                "confirmedStudySeconds","effective_seconds_by_natural_date","courseId","course_day_one")
    opening=raw.get("daily_opening") or {}
    if opening:
        view["daily_opening"]=select(opening,"ask","course_date")
        choice=opening.get("choice")
        view["daily_opening"]["choice"]=choice.get("choice") if isinstance(choice,dict) else choice
    view["active_study"]=bool(raw.get("active_study"))
    return view


def lesson(raw):
    brief=select(raw,"action","block","date","basis_revision","effective_seconds","pending_seconds")
    brief["lesson_work"]=[select(row,"target","action","cycle_id","attempt") for row in raw.get("lesson_work",[])]
    return brief


def public_result(cmd, result):
    # Only the three guarded delivery responses may print instructional content.
    if cmd=="material":
        if "ticket" in result:
            return select(result,"ticket","body")
        return select(result,"activityId","stageId","materialId","contentType","body","figures","assessment_version")
    if cmd=="paper":
        return result  # paper_release verifies the registered original figures and the actual timed window.
    if cmd=="delivery-id":
        return select(result,"message","timestamp","sha256","thread","clientPixelsVerified")
    if cmd=="append":
        return {"receipt":select(result["receipt"],"revision","event_id","kind","hash","duplicate"),
                "backup":result.get("backup")}
    if cmd=="admission":
        view={"decision":result["decision"],
              "stages":[select(row,"gate","name","passed","eligible") for row in result["stages"]]}
        if result.get("currentDay"):
            view["currentDay"]=select(result["currentDay"],"date","courseDay","allowedBlocks","authorizedSeal")
        if result.get("blocking"):
            view["blocking"]="当日未具备正式放行条件。教师可核私有回执。"
        return view
    if cmd=="resume":
        return {"source":select(result["source"],"commit","filesVerified"),"classroom":status(result["classroom"]),
                "lesson":lesson(result["lesson"]),"backup":result.get("backup")}
    if cmd=="lesson":
        return lesson(result)
    if cmd=="stages":
        return [{**select(row,"stageId","title","kind","outputKeys","taskIds"),
                 "materials":[select(x,"materialId","contentType") for x in row["materials"]]} for row in result]
    if cmd=="schedule":
        if isinstance(result,list):
            return [select(x,"date","theme","minutes","effectiveMinutes","kind") for x in result]
        view=select(result,"date","theme","minutes","effectiveMinutes","kind","year")
        view["blocks"]=[select(row,"id","title","minutes","effectiveMinutes","role") for row in result.get("blocks",[])]
        return view
    if cmd=="fields":
        return result  # Field names only.
    if cmd in ("generate","freeze","review","inspect"):
        return select(result,"candidate","freeze","freeze_id","allowed","body_sha256","scope")
    return {"status":"已存教师端","receipt_sha256":archive(cmd,result)}


def log_private_error(cmd, error):
    try:
        return archive(cmd,{"type":type(error).__name__,"diagnostic":str(error)})
    except (OSError,ValueError):
        return None
