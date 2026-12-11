"""本版的分阶段准入。由独立验收签收精确版本，只能按顺序评定。"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
# 每次独立正式裁决另存原报告，再在受版本控制的这里登记其完整字节指纹。
# 空缺明确表示未签收。交接、目录里出现新报告或个人修改状态都不能开锁。
RECEIPTS = {
    0: ("重新准入/首日最终/整日补修/最终冻结/Gate0定点续验-32352c73e90d.json", "32352c73e90d4144951b92c0dc141a43f8851b87a8c41f253ca68ee9b4575666"),
    1: ("重新准入/首日最终/整日补修/最终冻结/Gate1定点续验-6bb1f590ad2e.json", "6bb1f590ad2e2cf93945d62052652345aeb1a5921d97590628dafdc95a9bb3d4"),
    2: ("重新准入/首日最终/整日补修/最终冻结/Gate2第七条交付补证-064eda6ac8a4.json", "064eda6ac8a4fe96d5f89e87d8d5ab13e52c2799a5fd84b56fe54b30b065ff49"),
    3: ("重新准入/首日最终/整日补修/最终冻结/Gate3首日独立裁决-9c397f26bbdf.json", "9c397f26bbdf8d7c3021af27e7f832a5547c2f57471af72c9058db1068a5be21"),
}
NAMES = ("系统机制完整性", "教师质量机制", "实际内容交付", "实际课程准入")
DECISION = "未准入"
RUN_CONTINUATION = (
    "重新准入/开课运行预检/首日实战运行版本独立续验-ace88dccc8e1.json",
    "ace88dccc8e1e6290de0219402a44b5edc8d074029811af477a1a3844125485e",
)
RUN_REHEARSAL = (
    "重新准入/开课运行预检/首日最终完整复跑验收-1a626a9d5da7.json",
    "1a626a9d5da70599fb4d4e9ac462cebad53ad214a8202f18ced956bc9f366120",
)
MIGRATION_HOLD = (
    "831 正式课暂停：12月4日与5日课表已归档。"
    "当前课程使用 migration_entry.py。新版排程与当日独立准入尚未接入正式写链。"
)


def _verified_runtime_change(number, baseline, name, old, current):
    if name not in {"classroom.py", "journal.py", "lesson_control.py", "coach_priority.py", "ordinary_review.py"}:
        return False
    path, pin = RUN_CONTINUATION
    raw = (ROOT / path).read_bytes()
    if sha256(raw).hexdigest() != pin:
        return False
    report = json.loads(raw)
    if (report["passed"] is not True or report["baseReceiptSHA256"].get(str(number)) != baseline
            or report["changes"].get(name) != {"before": old, "after": current}):
        return False
    run_path, run_pin = RUN_REHEARSAL
    rehearsal_raw = (ROOT / run_path).read_bytes()
    if sha256(rehearsal_raw).hexdigest() != run_pin:
        return False
    rehearsal = json.loads(rehearsal_raw)
    if (rehearsal["passed"] is not True or rehearsal["priorIndependentContinuationSHA256"] != pin
            or rehearsal["frozenProducts"].get(name) != current or rehearsal["registeredPositions"] != 87
            or rehearsal["frozenMaterials"] != 28 or rehearsal["realLearningEvents"] != 0):
        return False
    evidence = (ROOT / path).parent
    return bool(report["tests"]) and all(
        sha256((evidence / file).read_bytes()).hexdigest() == expected
        for file, expected in report["tests"].items()
    )


def _verified_record(number, path, expected_digest):
    raw = (ROOT / path).read_bytes()
    if sha256(raw).hexdigest() != expected_digest:
        raise ValueError("独立裁决版本不符")
    entry = json.loads(raw)
    if type(entry["gate"]) is not int or entry["gate"] != number or type(entry["passed"]) is not bool:
        raise ValueError("独立裁决结构不完整")
    for name, expected in entry["productSha256"].items():
        snapshot=ROOT/"课程迁移-20261206"/"冻结程序原件"/name
        current = sha256((snapshot if snapshot.is_file() else ROOT/name).read_bytes()).hexdigest()
        if current != expected and not _verified_runtime_change(number, expected_digest, name, expected, current):
            raise ValueError("验收后程序或材料发生变动：" + name)
    if not entry["productSha256"]:
        raise ValueError("缺少被测版本")
    cases = entry["cases"]
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("独立验收缺少唯一用例")
    if entry["passed"] and any(c["passed"] is not True or c["criticalFalseRelease"] is not False for c in cases):
        raise ValueError("独立裁决与逐项结果冲突")
    return entry


def gates():
    result = []
    for number, title in enumerate(NAMES):
        row = {"gate":number,"name":title,"passed":False}
        if number not in RECEIPTS:
            row["status"] = "缺少本版独立准入签收"
        else:
            try:
                entry = _verified_record(number, *RECEIPTS[number])
                row.update(passed=entry["passed"], status="通过" if entry["passed"] else "独立验收未通过",
                           report=RECEIPTS[number][0])
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                row["status"] = "阻断：" + str(error)
        row["eligible"] = row["passed"] and (not result or result[-1]["eligible"])
        result.append(row)
    return result


def _day_permit(decisions, requested_date=None, *, switching=False):
    for row in decisions:
        if not row["passed"]:
            raise RuntimeError(f"831 正式课保持关闭。Gate {row['gate']} {row['status']}。")
    # A natural date change does not switch an open course day or its signature.
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    from classroom import stores
    book=stores().ledger()
    state=book.state()
    active_day=state["day"] if state["phase"] in {"open","paused"} else None
    pending=next((date for date in sorted(book.days)
        if book.course_day_one=="2026-12-04" and date<=today and
        (not state["day"] or date>=state["day"]) and not state["days"].get(date,{}).get("closed")),None)
    next_date=state.get("daily_opening",{}).get("course_date")
    if state.get("daily_opening",{}).get("ask"):
        next_date=None
    course_day=(requested_date if switching else active_day) or requested_date or next_date or pending or today
    if today not in book.days or not book._course_date_available(course_day,today+"T00:00:00+08:00"):
        raise RuntimeError("831 正式课保持关闭。课程日与实际备考日期不匹配。")
    if requested_date is not None and course_day!=requested_date:
        raise RuntimeError("831 正式课保持关闭。先保留当前课程日的真实断点。")
    day_entry = _verified_record(3, *RECEIPTS[3]).get("approvedDates", {}).get(course_day)
    if not day_entry:
        raise RuntimeError("831 正式课保持关闭。今天缺少独立日签。")
    from preparation_status import status
    day = next(iter(status(course_day)["days"]), None)
    if (day is None or day["pending"] or day["ready"] != day_entry["materials"] or
            day["seals"] != day_entry["seals"]):
        raise RuntimeError("831 正式课保持关闭。当日讲授清单尚未全部通过。")
    return day_entry


def require_live(course_day=None, *, switching=False, book=None, block=None):
    from sprint_admission import permit
    return permit(course_day,switching=switching,book=book,block=block)


def report():
    result={"decision": DECISION, "archivedScope": "旧12月4日课表", "stages": gates()}
    try:
        result["currentDay"]=require_live()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        result["blocking"]=str(error)
    else:
        from classroom import current, stores
        state=current(stores()).state()
        result["decision"]="已授权，按当前教学断点接续" if state["authorized"] else "可申请当前首课授权"
    return result
