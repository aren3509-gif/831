"""Translate the confirmed timetable into the frozen classroom's runtime schema."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from course import ACTIVE_PLAN as SOURCE_PLAN, Catalog

APP = Path(__file__).resolve().parent
EVIDENCE = APP / "课程迁移-20261206"
TIMETABLE = EVIDENCE / "新版17天剩余排程.json"
TIMETABLE_SHA = "0f11ed0d59c57605ec78f8a13ec4af1c93e36fee2d0b15c08fdf69fa04a44a9e"
FREEZE = "174dfce1e06fc98c12dfe176bac38e831d2ebf72"
NAMESPACE = "831-sprint-17-priority-20261206"
FIRST_DAY = "2026-12-06"
FIRST_BLOCK = "S17-R01-001"


def checked_timetable():
    raw = TIMETABLE.read_bytes()
    if sha256(raw).hexdigest() != TIMETABLE_SHA:
        raise ValueError("新版课表与学生确认版本不符。")
    return json.loads(raw)


def runtime_plan():
    timetable = checked_timetable()
    source_raw = SOURCE_PLAN.read_bytes()
    if (sha256(source_raw).hexdigest() != timetable["sourcePlanSHA256"]
            or timetable["mechanismFreeze"] != FREEZE or timetable["dailyCap"] != 480):
        raise ValueError("课表来源、机制冻结或计划上限不符。")
    source = json.loads(source_raw)
    originals = {b["id"]: b for d in source["days"] for b in d["blocks"]}
    result = {k: deepcopy(v) for k, v in source.items()
              if k not in {"days", "instructions", "coverage", "delayedFigures"}}
    # Only retain the figure stages that are actually relocated to a new block.
    locations = {b["sourceBlockId"]: b["scheduleId"] for d in timetable["days"]
                 for b in d["blocks"] if b.get("sourceBlockId")}
    for d in source["days"]:
        if d.get("kind") == "mock":
            mock = next(b for b in d["blocks"] if b["role"] == "mock")
            if mock["id"] not in locations:
                raise ValueError("新版保护卷时段缺失。")
    result.update(firstStudyDate=FIRST_DAY, mode=timetable["mode"],
                  version=NAMESPACE, namespace=NAMESPACE, timetableSHA256=TIMETABLE_SHA,
                  mechanism=FREEZE, days=[], instructions=[], delayedFigures=deepcopy(source.get("delayedFigures", {})))
    result["curriculumRevision"]["courseDayOne"] = FIRST_DAY
    # This ledger is keyed to the exact runtime plan, never to the legacy lineage.
    result["curriculumRevision"].pop("baselineJournalSHA256", None)
    for planned in timetable["days"]:
        day_blocks = []
        year = None
        for entry in planned["blocks"]:
            ident, minutes = entry["scheduleId"], entry["effectiveMinutes"]
            if entry.get("sourceBlockId"):
                old_id = entry["sourceBlockId"]
                block = deepcopy(originals[old_id])
                if block["effectiveMinutes"] != minutes or block.get("activity") != entry.get("sourceActivity"):
                    raise ValueError(f"课节内容或分钟漂移：{ident}")
                if "activity" in block:
                    block["prerequisites"] = entry["prerequisites"]
                if entry.get("paperYear"):
                    year = entry["paperYear"]
            else:
                block = {"title": entry["title"], "minutes": minutes, "effectiveMinutes": minutes,
                         "role": "repair", "focusMode": "repair"}
            block.update(id=ident, sourceBlockId=entry.get("sourceBlockId"))
            day_blocks.append(block)
        effective = sum(b["effectiveMinutes"] for b in day_blocks)
        if effective != planned["effectiveMinutes"] or not 0 <= effective <= 480:
            raise ValueError("新版日课程预算不符。")
        result["days"].append({"date": planned["date"], "day": planned["day"],
                               "courseId": planned["courseId"], "kind": "mock" if year else "study",
                               "theme": f"{planned['courseId']} · {planned['date']}",
                               "minutes": sum(b["minutes"] for b in day_blocks),
                               "nonStudyMinutes": sum(b["minutes"] for b in day_blocks)-effective,
                               "effectiveMinutes": effective, "blocks": day_blocks,
                               **({"year": year} if year else {})})
    ids = [b["id"] for d in result["days"] for b in d["blocks"]]
    if len(ids) != len(set(ids)) or ids[0] != FIRST_BLOCK or any(not b.startswith("S17-") for b in ids):
        raise ValueError("新版任务编号冲突。")
    return result


class SprintCatalog(Catalog):
    """Same source catalogue, keyed by the new schedule. Old work stays diagnostic."""

    def _history_for(self, material, freeze_ids):
        return []

    def material(self, block_id, stage_id, material_id):
        from budget_assessment import substitute
        return substitute(block_id,stage_id,material_id,self.archived_material(block_id,stage_id,material_id))

    def archived_material(self, block_id, stage_id, material_id):
        return super().material(block_id,stage_id,material_id)


def is_sprint(plan):
    return plan.get("namespace") == NAMESPACE
