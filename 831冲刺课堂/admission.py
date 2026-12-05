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


def _verified_record(number, path, expected_digest):
    raw = (ROOT / path).read_bytes()
    if sha256(raw).hexdigest() != expected_digest:
        raise ValueError("独立裁决版本不符")
    entry = json.loads(raw)
    if type(entry["gate"]) is not int or entry["gate"] != number or type(entry["passed"]) is not bool:
        raise ValueError("独立裁决结构不完整")
    for name, expected in entry["productSha256"].items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != expected:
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


def _day_permit(decisions, requested_date=None):
    for row in decisions:
        if not row["passed"]:
            raise RuntimeError(f"831 正式课保持关闭。Gate {row['gate']} {row['status']}。")
    # A natural date change does not switch an open course day or its signature.
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    from classroom import stores
    book=stores().ledger()
    state=book.state()
    active_day=state["day"] if state["phase"] in {"open","paused"} else None
    pending_special=next((date for date in ("2026-12-04","2026-12-05")
        if book.course_day_one=="2026-12-04" and date<=today and not state["days"].get(date,{}).get("closed")),None)
    course_day=active_day or requested_date or pending_special or (book.course_day_one if not state["day"] else None) or today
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


def require_live(course_day=None):
    return _day_permit(gates(),course_day)


def report():
    decisions = gates()
    try:
        _day_permit(decisions)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        return {"decision":DECISION, "stages":decisions, "blocking":str(error)}
    return {"decision":"可申请当日授权", "stages":decisions,
            "authorization":"授权与开课仍使用当次真实消息和私人账本"}
