"""Read-only course catalog. The classroom controls release and records actual events.

Only an ordinary scheduled block can resolve a stage or material here. The two
sealed papers have a separate timer, custody and grading path.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from copy import deepcopy
from pathlib import Path


HERE = Path(__file__).resolve().parent
ACTIVE_PLAN = HERE / "plan-480.json"
ARCHIVED_PLAN = HERE / "plan.json"
REG = "方案/课堂执行/已审课堂活动登记R5.json"
RUN = "方案/课堂执行/正式课堂运行证据R5.json"
CLEAN = "资料/教学备课/原题净题面/索引.json"
FORBIDDEN_PAPER = re.compile(r"(?:index-|PAPER:)(?:2019|2023)(?:-|\b)")
HISTORICAL_FILES = {
    "R5-FIRST:A1#CHECK": "手机课堂记录/D1-A1最终稿原文.txt",
    "TOOL:T08.base:powers#CURRENT-COMPLETE": "手机课堂记录/D1-T08跟写原文.txt",
    "R5-FIRST:A2#ROUND": "手机课堂记录/D1-A2跟写原文.txt",
    "R5-FIRST:A3#ROUND": "手机课堂记录/D1-A3跟写照片.jpg",
    "R5-FIRST:B1#ROUND": "手机课堂记录/D1-B1跟写照片.jpg",
}


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _plan(plan=None):
    if isinstance(plan,dict):
        return plan
    return json.loads(Path(plan or ACTIVE_PLAN).read_text(encoding="utf-8-sig"))


def public_day(date, plan=None):
    """Student-facing planned titles and times, including a neutral mock-day opening."""
    item = next((d for d in _plan(plan)["days"] if d["date"] == date), None)
    if item is None:
        raise ValueError("本日期没有排课。")
    fields = ("id", "title", "minutes", "role","effectiveMinutes")
    return {
        **{key: item[key] for key in ("day", "date", "theme", "kind", "minutes","effectiveMinutes","nonStudyMinutes") if key in item},
        "blocks": [{k: b[k] for k in fields if k in b} for b in item["blocks"]],
    }


def _unique(items):
    return list(dict.fromkeys(x for x in items if x))


def _pointer(doc, pointer):
    if not pointer or not pointer.startswith("/"):
        raise ValueError("材料必须精确定位到一个字段。")
    for token in pointer[1:].split("/"):
        name = token.replace("~1", "/").replace("~0", "~")
        doc = doc[int(name)] if isinstance(doc, list) else doc[name]
    return doc


def _student_parts(value):
    """Project the actual clean prompt; never return a teacher's index record."""
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [part for entry in value for part in _student_parts(entry)]
    if not isinstance(value, dict):
        raise ValueError("未识别净题结构。")
    if value.get("sendToStudent") is False:
        raise ValueError("本字段标为教师专用。")
    for key in ("studentPromptForDelivery", "studentPrompt"):
        if key in value:
            return _student_parts(value[key])
    if set(value)=={"blocks"}:
        return _student_parts(value["blocks"])
    if set(value)=={"originalTask","teacherAdoptedConditions"}:
        return _student_parts(value["originalTask"])+_student_parts(value["teacherAdoptedConditions"])
    if "text" in value and set(value) <= {"type", "text", "sourceIdentity", "presentation", "alreadyPaidWithin"}:
        return _student_parts(value["text"])
    if "currentGuidedTask" in value:
        # Some source packets carry a teacher's note about the next round
        # beside the current round's plain conditions. Only the selected
        # current prompt and its plain context belong to the student.
        context = value.get("context", [])
        if isinstance(context, list):
            context = [entry for entry in context if isinstance(entry, str)]
        return (_student_parts(context) + _student_parts(value.get("givenContext", []))
                + _student_parts(value["currentGuidedTask"]))
    elif set(value) <= {"givenConditions", "scopeConditions", "completeTask"} and "completeTask" in value:
        keys = ("givenConditions", "scopeConditions", "completeTask")
    else:
        raise ValueError("必须使用该题专属净题投影。")
    return [part for key in keys if key in value for part in _student_parts(value[key])]


def _teacher_parts(val, ref):
    """Teacher-only working text. Omit deployment metadata and historical plans."""
    if isinstance(val, list):
        return [p for x in val for p in _teacher_parts(x, ref)]
    if isinstance(val, str):
        return [val] if val.strip() else []
    if not isinstance(val, dict) or val.get("sendToStudent") is False:
        return []
    if "historicalR4Payload" in val:
        return []
    if val.get("teacherOnly") and "methodFamilyAudit" in val:
        fields = ["specificFramework", "framework"]
    elif "answerMarkdown" in val:
        fields = ["completeTask", "answerMarkdown", "R12ReadingGuide"]
    else:
        # This object is an exact, registry-bound answer/teaching field. Keep
        # the field structure so the teacher can pick a scored output or figure.
        return [deepcopy(val)]
    return [p for k in fields if k in val for p in _teacher_parts(val[k], ref)]


class Catalog:
    """A private instructor lookup over verified source bytes for one process."""

    def __init__(self, root=None, plan=None):
        self.root = Path(root or HERE.parent/"831只读底本").resolve(strict=True)
        self.plan = _plan(plan)
        self._projection = None
        if self.plan.get("curriculumRevision"):
            from classroom import projected_source_root
            self._projection = projected_source_root(self.root,self.plan)
        self._docs = {}
        self.blocks = {b["id"]: b for d in self.plan["days"] for b in d["blocks"]}
        self.activity_blocks = {b["activity"]: b["id"] for b in self.blocks.values() if "activity" in b}
        reg = self._signed_json(REG)
        self.acts = {a["activityId"]: a for a in reg["activities"]}
        self.tasks = {x["taskId"]: x for x in reg["learningTasks"]}
        self.scopes = {x["scopeId"]: x for x in reg["scopeRoutes"]}
        self._materials = defaultdict(list)
        for m in reg["materials"]:
            # Conditional interventions can require separate paid and audited
            # modules. An ordinary stage lookup must not silently activate them.
            if "directStudentRelease" in m and not m.get("protection"):
                self._materials[(m["activityId"], m["stageId"])].append(m)
        self._stages = {s["stageId"]: s for a in self.acts.values() for s in a["stages"]}
        self._stage_owner = {s["stageId"]: a["activityId"] for a in self.acts.values() for s in a["stages"]}
        self._freeze_write = {}
        for task in reg["learningTasks"]:
            if task.get("freezeMilestoneId") and task.get("writeStageId"):
                self._bind(task["freezeMilestoneId"], task["writeStageId"])
        for route in self.scopes.values():
            for source in (route["originalFirst"], route["completeBaseline"], *route.get("retentionEvents", [])):
                if source.get("freezeMilestoneId") and source.get("writeStageId"):
                    self._bind(source["freezeMilestoneId"], source["writeStageId"])
        for s in self._stages.values():
            if s.get("freezeMilestoneId") and "write" in s["kind"]:
                self._bind(s["freezeMilestoneId"], s["stageId"])
        self._historical = self._signed_json(RUN)["frozenDrafts"]
        for freeze_id, draft in self._historical.items():
            task = draft.get("taskBinding", {})
            if task.get("checkStageId") in HISTORICAL_FILES:
                self._bind(freeze_id, task["writeStageId"])
        self._metadata_cache = {}
        self._question_index = None

    def _bind(self, freeze, write):
        if write not in self._stages:
            return
        if self._freeze_write.setdefault(freeze, write) != write:
            raise ValueError("冻结身份出现两个不同写稿阶段。")

    def _file(self, rel):
        projected_assets=self.plan.get("curriculumRevision",{}).get("assets",{})
        root=self._projection if self._projection and rel in projected_assets else self.root
        file = (root / rel).resolve(strict=True)
        if not file.is_relative_to(root) or not file.is_file():
            raise ValueError("来源路径越出底本。")
        return file

    def _json(self, rel, signature):
        if not signature:
            raise ValueError("材料缺少字节签名。")
        if rel not in self._docs:
            raw = self._file(rel).read_bytes()
            digest = _digest(raw)
            if digest != signature:
                raise ValueError("材料已改变：" + rel)
            self._docs[rel] = (digest, json.loads(raw.decode("utf-8-sig")))
        digest, doc = self._docs[rel]
        if digest != signature:
            raise ValueError("同一路径有冲突的材料签名：" + rel)
        return doc

    def _signed_json(self, rel):
        return self._json(rel, self.plan["sources"][rel])

    def _field(self, ref):
        val = _pointer(self._json(ref["file"], ref["sha256"]), ref["jsonPointer"])
        if ref.get("valueSHA256"):
            text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if _digest(text.encode("utf-8")) != ref["valueSHA256"]:
                raise ValueError("题目或讲解中的字段与签名不符。")
        return val

    def _activity(self, block):
        b = self.blocks.get(block, {})
        if "activity" not in b or FORBIDDEN_PAPER.search(b["activity"]):
            raise ValueError("此入口只读取普通课内活动；模拟卷须使用独立交卷与评分流程。")
        return b["activity"]

    def _output_keys(self, stage):
        keys = list(stage.get("outputKeys", []))
        for k in stage.get("scopeIds", []):
            if FORBIDDEN_PAPER.search(k):
                raise ValueError("受保护的原问不能通过普通活动取用。")
            keys.extend(self.scopes[k]["outputKeys"])
        for k in stage.get("learningTaskIds", []):
            keys.extend(self.tasks[k]["outputKeys"])
        return _unique(keys)

    def _write_stage(self, freeze):
        if freeze in self._freeze_write:
            return self._freeze_write[freeze]
        if freeze in self._stages and self._stages[freeze]["kind"] == "freeze-draft":
            prereqs = [p.get("stageId") for p in self._stages[freeze]["prerequisites"]]
            writes = [k for k in prereqs if k in self._stages and "write" in self._stages[k]["kind"]]
            if len(writes) == 1:
                return writes[0]
        for suffix in ("#END-FROZEN", "#DRAFT-FROZEN"):
            if freeze.endswith(suffix):
                prefix = freeze[:-len(suffix)]
                if prefix in self._stages and "write" in self._stages[prefix]["kind"]:
                    return prefix
        raise ValueError("无法精确绑定需要的冻结稿：" + freeze)

    def _source(self, freeze):
        write = self._write_stage(freeze)
        owner = self._stage_owner[write]
        return {"freezeId": freeze, "writeStageId": write, "activityId": owner,
                "blockId": self.activity_blocks.get(owner), "outputKeys": self._output_keys(self._stages[write])}

    def _history_for(self, m, freeze_ids):
        stage = m["stageId"]
        if m["contentType"] != "answer" or stage not in HISTORICAL_FILES:
            return []
        answer = []
        for freeze in freeze_ids:
            if freeze not in self._historical:
                continue
            draft = self._historical[freeze]
            binding = draft["taskBinding"]
            original = draft["historicalSubmissionEvidence"]
            if not (draft["frozen"] and draft["submittedAsFinal"] and binding["activityId"] == m["activityId"]
                    and binding["checkStageId"] == stage and binding["freezeMilestoneId"] == freeze
                    and original["originalFile"] == HISTORICAL_FILES[stage]
                    and original["originalFileSHA256"] == _digest(self._file(original["originalFile"]).read_bytes())):
                raise ValueError("历史原稿与本次核答范围绑定失败。")
            answer.append({"freezeId": freeze, "writeStageId": binding["writeStageId"], "draftVersionId": draft["draftVersionId"],
                           "draftContentSHA256": draft["draftContentSHA256"], "sourceFile": original["originalFile"],
                           "sourceSHA256": original["originalFileSHA256"], "taskId": binding["learningTaskId"]})
        return answer

    def _material_info(self, m):
        freeze_ids = _unique([m.get("requiresFrozenDraft"), *(m.get("requiresAllFrozenDrafts") or [])])
        return {**{k:m.get(k) for k in ("materialId", "role", "audience", "contentType", "directStudentRelease",
                                         "requiresFrozenDraft", "requiredDraftBinding")},
                "requiresAllFrozenDrafts": m.get("requiresAllFrozenDrafts") or [],
                "freezeSources": [self._source(f) for f in freeze_ids],
                "historicalDrafts": self._history_for(m, freeze_ids)}

    def stages(self, block_id):
        """Exact stage order, projected source roles, required output and freeze bindings."""
        activity = self._activity(block_id)
        if activity in self._metadata_cache:
            return deepcopy(self._metadata_cache[activity])
        stages = []
        for s in self.acts[activity]["stages"]:
            stage_id = s["stageId"]
            rows = self._materials[(activity, stage_id)]
            stages.append({"stageId": stage_id, "title": s.get("title") or self.blocks[block_id]["title"],
                           "kind": s["kind"], "minutes": s["minutes"], "scopeIds": s.get("scopeIds", []),
                           "taskIds": s.get("learningTaskIds", []), "outputKeys": self._output_keys(s),
                           "prerequisites": [{"stageId": p["stageId"], "minGapDays": p.get("minGapDays", 0)}
                                             for p in s["prerequisites"] if p.get("stageId")],
                           "materials": [self._material_info(m) for m in rows]})
        self._metadata_cache[activity] = stages
        return deepcopy(stages)

    def stage_location(self, stage_id):
        """Resolve a registered prerequisite to its ordinary sprint block, fail closed otherwise."""
        activity = self._stage_owner.get(stage_id)
        block_id = self.activity_blocks.get(activity)
        if block_id is None:
            raise ValueError("该阶段未编入普通冲刺课堂。")
        if activity not in self._metadata_cache:
            self.stages(block_id)
        item = next(s for s in self._metadata_cache[activity] if s["stageId"] == stage_id)
        return block_id, deepcopy(item)

    def _prompt_image(self, parent):
        if FORBIDDEN_PAPER.search(parent):
            raise ValueError("受保护题只能按整卷流程发放。")
        if self._question_index is None:
            self._question_index = {q["questionId"]:q for q in self._signed_json(CLEAN)["questions"]}
        q = self._question_index[parent]
        if q["reserved"] or len(q["cleanPromptFiles"]) != 1:
            raise ValueError("无法定位已核非保护原题图。")
        file = self._file((Path(CLEAN).parent / q["cleanPromptFiles"][0].replace("\\","/")).as_posix())
        if _digest(file.read_bytes()) != q["cleanPromptSha256"]:
            raise ValueError("原题净图已改变。")
        return {"file": str(file), "sha256": q["cleanPromptSha256"], "role": "clean-original",
                "instruction": "显示原题净图，只请作答本次列明的小问。其他可见范围只记接触。"}

    def material(self, block_id, stage_id, material_id):
        """Instructor-only prep. Release depends on the actual classroom event ledger."""
        activity = self._activity(block_id)
        rows = [m for m in self._materials[(activity, stage_id)] if m["materialId"] == material_id]
        if len(rows) != 1:
            raise ValueError("材料不属于本块当前阶段。")
        m = rows[0]
        kind = m["contentType"]
        binding = {"teaching":"teachingDeliverySourceRefs", "answer":"answerDeliverySourceRefs"}.get(kind)
        refs = m.get(binding, m["sourceRefs"])
        body, figures = [], []
        originals = defaultdict(list)
        for ref in refs:
            val = self._field(ref)
            if kind in ("netQuestion", "neutralTimerAdministration"):
                if not m["directStudentRelease"] or m["audience"] != "student":
                    raise ValueError("该材料不能用作学生净题。")
                if isinstance(val, dict) and "methodFamilyAudit" in val and val.get("teacherOnly"):
                    # This registry points into a mixed teacher record. Show the
                    # source pixels and the original question label only.
                    originals[val["parentId"]].append(val["scopeId"])
                else:
                    body.extend(_student_parts(val))
            else:
                body.extend(_teacher_parts(val, ref))
        for parent, scopes in originals.items():
            figures.append(self._prompt_image(parent))
            q = self._question_index[parent]
            labels = [x["label"] for x in q["scopes"] if x["scopeId"] in scopes]
            if len(labels) != len(set(scopes)):
                raise ValueError("净题图与所求范围不符。")
            body.append("请按所附原题图作答：" + "、".join(labels))
        if kind in ("netQuestion", "neutralTimerAdministration"):
            body = _unique(body)
        if kind in ("teaching", "answer"):
            instructions = m.get("figureReleaseInstructions") or []
            for item in instructions if isinstance(instructions, list) else [instructions]:
                if not isinstance(item, dict) or not item.get("file"):
                    continue
                if item.get("releaseStageId", stage_id) != stage_id:
                    raise ValueError("图的准入阶段不一致。")
                delayed=self.plan.get("delayedFigures",{}).get(item["file"])
                if delayed and delayed!=stage_id:
                    continue
                file = self._file(item["file"])
                pin=item.get("sha256") or self.plan["sources"].get(item["file"])
                if not pin or _digest(file.read_bytes()) != pin:
                    raise ValueError("本阶段图件已改变。")
                figures.append({"file": str(file), "sha256": pin, "role": "instructor-display",
                                "instruction": item.get("release", ""),"afterFeedbackStage":delayed})
        if not body and not figures:
            raise ValueError("本阶段没有可取用的正文。")
        return {"activityId":activity,"stageId":stage_id,"materialId":material_id,"audience":m["audience"],
                "contentType":kind,"role":m["role"],"body":body,"figures":figures}
