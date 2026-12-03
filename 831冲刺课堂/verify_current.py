"""教师的本版只读复核。输出的是当前实物及阻断，无法授予学习或准入。"""
from datetime import date,timedelta
import json
from pathlib import Path
from types import SimpleNamespace

from admission import DECISION
from classroom import ACTIVE_PLAN,main,source_root,stores,verify_sources
from preparation_status import status


def check():
    p=json.loads(ACTIVE_PLAN.read_bytes())
    ds=p["days"]
    dates=[(date(2026,12,4)+timedelta(days=i)).isoformat() for i in range(16)]
    assert [d["date"] for d in ds]==dates and p["examDate"]=="2026-12-20"
    for d in ds:
        assert abs(sum(x["effectiveMinutes"] for x in d["blocks"])-480)<1e-8
    papers=[(d["date"],b["year"],b["minutes"]) for d in ds for b in d["blocks"] if b["role"]=="mock"]
    assert papers==[("2026-12-17",2019,180),("2026-12-18",2023,180)]
    before=stores().ledger().state()
    denied=[]
    for cmd in ("append","material","exam-review","focus-case","paper"):
        try:
            main(SimpleNamespace(cmd=cmd))
        except RuntimeError as ex:
            if "保持关闭" not in str(ex):
                raise
            denied.append(cmd)
    assert len(denied)==5
    integrity=verify_sources(full=True)
    stage=status()
    after=stores().ledger().state()
    assert (after["revision"],after["head_hash"])==(before["revision"],before["head_hash"])
    return {"decision":DECISION,"source":integrity,"effectivePlannedMinutes":7680,"paperDates":papers,
            "deniedLiveRoutes":denied,"learningRevision":after["revision"],"authorized":after["authorized"],
            "frozenCompleteMaterials":stage["ready"],"registeredTeachMaterials":stage["total"],
            "unusableOlderSeals":len(stage["invalid"])}


if __name__=="__main__":
    print(json.dumps(check(),ensure_ascii=False,indent=2))
