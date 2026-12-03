"""按实际日期复核私有备课包，并生成有原文出处的前三日教师工作包。"""
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from classroom import ACTIVE_PLAN, source_root
from course import Catalog
from storage import machine_home, binding
from prep_backup import mirror
from teacher_pipeline import canon, save
from preparation_status import status


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def sign_material(catalog, root, block_id, stage_id, material_id):
    row = catalog.material(block_id, stage_id, material_id)
    for figure in row["figures"]:
        path = Path(figure["file"]).resolve()
        assert sha(path.read_bytes()) == figure["sha256"]
        figure["file"] = path.relative_to(root).as_posix()
    return row


def assemble():
    root = source_root().resolve()
    catalog = Catalog(root)
    plan = sha(ACTIVE_PLAN.read_bytes())
    archive = machine_home()/"原阶段备课包"/plan
    queue = machine_home()/"前三日教师备审队列"/plan
    index = json.loads((archive/"目录.json").read_bytes())
    pins = {(day,block,stage,mid):key for day,block,stage,mid,key in index}
    assert len(pins) == len(index)
    admission = status()
    days = []
    private = {}
    cross = defaultdict(list)
    for day in catalog.plan["days"][:3]:
        for block in day["blocks"]:
            if block.get("activity"):
                for stage in catalog.stages(block["id"]):
                    for parent in stage["prerequisites"]:
                        cross[parent["stageId"]].append((block["id"],stage))
    for day, seals in zip(catalog.plan["days"],admission["days"],strict=True):
        date = day["date"]
        assert date == seals["date"]
        candidates = []
        for block in day["blocks"]:
            if not block.get("activity"):
                continue
            stages = catalog.stages(block["id"])
            if not any(m["contentType"]=="teaching" for s in stages for m in s["materials"]):
                continue
            related = []
            if day["day"] <= 3:
                for stage in stages:
                    for m in stage["materials"]:
                        if m["contentType"] in {"netQuestion","answer"}:
                            content = sign_material(catalog,root,block["id"],stage["stageId"],m["materialId"])
                            related.append({"stage":stage["stageId"],"identity":m,"content":content,
                                            "outputs":stage["outputKeys"],"contentSha256":sha(canon(content))})
            for stage in stages:
                for material in stage["materials"]:
                    if material["contentType"] != "teaching":
                        continue
                    sid,mid = stage["stageId"],material["materialId"]
                    key = pins[(date,block["id"],sid,mid)]
                    raw = (archive/(key+".json")).read_bytes()
                    assert sha(raw) == key
                    packet = json.loads(raw)
                    fresh = sign_material(catalog,root,block["id"],sid,mid)
                    assert (packet["body"],packet["figures"],packet["previous"],packet["plan"]) == (
                        fresh["body"],fresh["figures"],stage["prerequisites"],plan)
                    row = {"block":block["id"],"stage":sid,"material":mid,"packet":key,"sourceBody":sha(canon(fresh["body"]))}
                    if day["day"] <= 3:
                        connected=[]
                        todo=[(sid,[])]
                        seen={sid}
                        while todo:
                            current, prior=todo.pop()
                            for other,child in cross[current]:
                                later_teaching=any(m["contentType"]=="teaching" for m in child["materials"])
                                if child["stageId"] in seen or (later_teaching and other!=block["id"]):
                                    continue
                                seen.add(child["stageId"])
                                path=prior+[child["stageId"]]
                                for m in child["materials"]:
                                    if m["contentType"] in {"netQuestion","answer"}:
                                        content=sign_material(catalog,root,other,child["stageId"],m["materialId"])
                                        connected.append({"block":other,"stage":child["stageId"],"identity":m,
                                                          "prerequisites":child["prerequisites"],"dependencyPath":path,"content":content,
                                                          "contentSha256":sha(canon(content))})
                                if not any(m["contentType"]=="answer" for m in child["materials"]):
                                    todo.append((child["stageId"],path))
                        teacher = {"date":date,**row,"registeredTeacherMaterial":fresh,"stage":stage,"related":related,
                                   "explicitSuccessorMaterials":connected,
                                   "classPlan":plan,"blockPrerequisites":block.get("prerequisites"),
                                   "scope":"仅限本活动已登记净题、核答、先修和授课原件。跨活动关联须再核。"}
                        content = canon(teacher)
                        row["teacherBundle"] = sha(content)
                        row["sameActivityQuestion"] = any(x["content"]["contentType"]=="netQuestion" for x in related)
                        row["sameActivityAnswer"] = any(x["content"]["contentType"]=="answer" for x in related)
                        row["boundQuestionAndAnswer"] = all(any(x["content"]["contentType"]==kind for x in connected) for kind in ("netQuestion","answer"))
                        save(queue/(row["teacherBundle"]+".json"),content)
                        assert sha((queue/(row["teacherBundle"]+".json")).read_bytes()) == row["teacherBundle"]
                    candidates.append(row)
        assert len(candidates)==seals["required"]
        private[date]=candidates
        days.append({"date":date,"plannedEffectiveMinutes":day["effectiveMinutes"],"teachingRecords":len(candidates),
                     "packetBytesVerified":len(candidates),"privateTeacherBundles":sum("teacherBundle" in x for x in candidates),
                     "withRegisteredQuestionInActivity":sum(x.get("sameActivityQuestion",False) for x in candidates),
                     "withRegisteredAnswerInActivity":sum(x.get("sameActivityAnswer",False) for x in candidates),
                     "withBothOnExplicitSuccessorChain":sum(x.get("boundQuestionAndAnswer",False) for x in candidates),
                     "currentCompleteSeals":seals["ready"],"admission":"未准入","theme":day["theme"]})
    assert sum(x["teachingRecords"] for x in days) == len(pins) == 429
    queue_digest=sha(canon(private))
    save(queue/(queue_digest+".index.json"),canon(private))
    second=Path(binding()["backupRoot"])/"教师资产"/"前三日教师备审队列"/plan
    if queue.resolve().drive.lower() == second.resolve().drive.lower():
        raise ValueError("备课队列与第二盘镜像处于同一卷")
    mirrored=mirror(queue,second)
    readback=(second/(queue_digest+".index.json")).read_bytes()
    assert sha(readback)==queue_digest
    bundle_keys={row["teacherBundle"] for entries in json.loads(readback).values() for row in entries if "teacherBundle" in row}
    assert len(bundle_keys)==105 and all(sha((second/(key+".json")).read_bytes())==key for key in bundle_keys)
    return {"planSha256":plan,"privateIndexSha256":queue_digest,"days":days,"required":429,
            "backup":{"filesIncludingVersions":mirrored,"currentBundlesReadBack":len(bundle_keys),"indexReadBack":sha(readback),"separateVolume":True},
            "ready":admission["ready"],"oldOrInvalid":len(admission["invalid"]),
            "evidenceScope":"逐件以实际登记阶段读取并核对正文、图和先修。前三日工作包另含本活动可取得的净题、冻结依赖、核答原件和输出；源件归集不提供学科审查、教材匹配或放行资格。",
            "specialDays":"12月17日2019、18日2023各自180分钟保护卷。19日依据真实表现强化；这三日的条件性材料另需准入。"}


if __name__ == "__main__":
    raw = json.dumps(assemble(),ensure_ascii=False,indent=2).encode()
    path = HERE/("逐日备课-"+sha(raw)[:12]+".json")
    save(path,raw)
    print(path.name,flush=True)
