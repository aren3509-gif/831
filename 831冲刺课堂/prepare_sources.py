"""从当前课表批量归集原版已审资料与接手位置，仅供教师二次备课。"""
import hashlib
import json
from pathlib import Path

from classroom import ACTIVE_PLAN,source_root
from course import Catalog
from storage import machine_home
from teacher_pipeline import canon,save


def compile_packets():
    root=source_root()
    catalog=Catalog(root)
    version=hashlib.sha256(ACTIVE_PLAN.read_bytes()).hexdigest()
    dest=machine_home()/"原阶段备课包"/version
    rows=[]
    for day in catalog.plan["days"]:
        for block in day["blocks"]:
            if not block.get("activity"):
                continue
            act=catalog.acts[block["activity"]]
            stages=catalog.stages(block["id"])
            for i,stage in enumerate(stages):
                for item in stage["materials"]:
                    if item["contentType"]!="teaching":
                        continue
                    mid=item["materialId"]
                    source=catalog.material(block["id"],stage["stageId"],mid)
                    for f in source["figures"]:
                        f["file"]=Path(f["file"]).resolve().relative_to(root.resolve()).as_posix()
                    registry=next(m for m in catalog._materials[(act["activityId"],stage["stageId"])] if m["materialId"]==mid)
                    next_write=next((s for s in stages[i+1:] if "write" in s["kind"]),None)
                    packet={"identity":"只读备课底稿；尚待本轮教材、真题、学情、独审与封签",
                            "day":day["date"],"block":block["id"],"stage":stage["stageId"],"material":mid,
                            "unit":stage["title"],"sources":registry.get("teachingDeliverySourceRefs",registry["sourceRefs"]),
                            "previous":stage["prerequisites"],"scopeIds":stage["scopeIds"],"taskIds":stage["taskIds"],
                            "activityScopeIds":sorted({sid for s in stages for sid in s["scopeIds"]}),
                            "nextWriteInSameActivity":({"id":next_write["stageId"],"tasks":next_write["taskIds"],
                                                      "outputs":next_write["outputKeys"]} if next_write else None),
                            "body":source["body"],"figures":source["figures"],"plan":version}
                    raw=canon(packet)
                    key=hashlib.sha256(raw).hexdigest()
                    save(dest/(key+".json"),raw)
                    if hashlib.sha256((dest/(key+".json")).read_bytes()).hexdigest()!=key:
                        raise ValueError("备课材料包写回不符")
                    rows.append([day["date"],block["id"],stage["stageId"],mid,key])
    save(dest/"目录.json",canon(rows))
    return {"plan":version,"privatePacketsVerified":len(rows),"studyFactsWritten":0,
            "scope":"原阶段逐件取材，原文、图件引用与阶段保留；不授本轮完整正文审查资格"}


if __name__=="__main__":
    print(json.dumps(compile_packets(),ensure_ascii=False,indent=2))
