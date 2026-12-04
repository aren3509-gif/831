"""本版的分阶段准入。由独立验收签收精确版本，只能按顺序评定。"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
# 每次独立正式裁决另存原报告，再在受版本控制的这里登记其完整字节指纹。
# 空缺明确表示未签收。交接、目录里出现新报告或个人修改状态都不能开锁。
RECEIPTS = {
    0: ("重新准入/机制验收/Gate0独立复验.json", "b0d3ed607a1b290ed0ea04302b2c7babd517fa6ed6edabae9715954fc1a3af4d"),
    1: ("重新准入/Gate1独立验收-v1.1.json", "ec641aaa36f6c103ec62d4437d0727ff0d84b4a54515bf4802ab96114bbf5b03"),
    2: ("重新准入/首日收尾/Gate2真实独立验收.json", "9da4c9879c8c47af22e0d5a449604fe26d53dce83351d5f1b663354347879203"),
    3: ("重新准入/Gate3独立验收.json", "17d957e8254820a7ea341052d88bd83120b6075599f286adf77267fd3954593a"),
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


def _day_permit(decisions):
    for row in decisions:
        if not row["passed"]:
            raise RuntimeError(f"831 正式课保持关闭。Gate {row['gate']} {row['status']}。")
    # 四关均通过后，本日仍需有明确日签。
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    day_entry = _verified_record(3, *RECEIPTS[3]).get("approvedDates", {}).get(today)
    if not day_entry:
        raise RuntimeError("831 正式课保持关闭。今天缺少独立日签。")
    from preparation_status import status
    day = next(iter(status(today)["days"]), None)
    if (day is None or day["pending"] or day["ready"] != day_entry["materials"] or
            day["seals"] != day_entry["seals"]):
        raise RuntimeError("831 正式课保持关闭。当日讲授清单尚未全部通过。")


def require_live():
    _day_permit(gates())


def report():
    decisions = gates()
    try:
        _day_permit(decisions)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        return {"decision":DECISION, "stages":decisions, "blocking":str(error)}
    return {"decision":"可申请当日授权", "stages":decisions,
            "authorization":"授权与开课仍使用当次真实消息和私人账本"}
