"""按当日执行表逐个盘点已具备正文审查证据的讲授阶段。只读，不启动课堂。"""
import json

from classroom import source_root
from course import Catalog
from storage import machine_home


def status(date=None):
    catalog=Catalog(source_root())
    store=machine_home()/"教师审查"
    ready={}
    invalid=[]
    if (store/"mode.json").is_file() and (store/"freezes").exists():
        from teacher_pipeline import TeacherGate
        gate=TeacherGate(source_root(),store,mode="LIVE")
        for f in sorted((store/"freezes").glob("*.json")):
            try:
                row=gate.release(f.stem)
                if row.get("mode")=="LIVE" and row.get("scope")=="complete-stage":
                    candidate=json.loads((store/"candidates"/(row["candidate_id"]+".json")).read_bytes())
                    if not candidate["spec"].get("followup"):
                        key=(row["block_id"],row["stage_id"],row["material_id"])
                        ready.setdefault(key,[]).append(f.stem)
            except (ValueError,KeyError,OSError) as ex:
                invalid.append({"id":f.stem,"error":str(ex)})
    days=[]
    for day in catalog.plan["days"]:
        if date is not None and date != day["date"]:
            continue
        needed=set()
        for block in day["blocks"]:
            if "activity" not in block:
                continue
            for stage in catalog.stages(block["id"]):
                for item in stage["materials"]:
                    if item["contentType"]=="teaching":
                        needed.add((block["id"],stage["stageId"],item["materialId"]))
        valid=needed.intersection(ready)
        days.append({"date":day["date"],"required":len(needed),"ready":len(valid),
                     "seals":[[*k,ready[k]] for k in sorted(valid)],
                     "pending":[list(k) for k in sorted(needed-valid)]})
    return {"scope":"固定课表中登记为 teaching 的材料。条件补讲、模考讲评与学生追问另审。",
            "total":sum(d["required"] for d in days),"ready":sum(d["ready"] for d in days),"invalid":invalid,"days":days}


if __name__=="__main__":
    print(json.dumps(status(),ensure_ascii=False,indent=2))
