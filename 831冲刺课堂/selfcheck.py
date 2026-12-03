"""Run the sprint overlay checks without teaching, calling a model, or opening a LIVE ledger."""
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import classroom as app
from course import Catalog
from journal import Journal, JournalError
from storage import Storage


def rejects(action):
    try:
        action()
    except (JournalError,ValueError):
        return
    raise AssertionError("expected rejection")


def main():
    source=app.source_root()
    plan=app.read(app.HERE/"plan.json")
    before=app.sha(source/"方案/课堂执行/正式课堂运行证据R5.json")
    verified=app.verify_sources(full=True)
    days=plan["days"]
    start=datetime(2026,12,4,8,tzinfo=app.BJ)
    assert [d["date"] for d in days]==[(start+timedelta(days=i)).date().isoformat() for i in range(16)]
    assert all(sum(b["minutes"] for b in d["blocks"])==d["minutes"]<=300 for d in days)
    cat=Catalog(source,plan)
    stage_count=material_count=0
    for day in days:
        for block in day["blocks"]:
            if "activity" not in block:
                continue
            for stage in cat.stages(block["id"]):
                stage_count+=1
                for dep in stage["prerequisites"]:
                    assert cat.stage_location(dep["stageId"])[0]
                for m in stage["materials"]:
                    content=cat.material(block["id"],stage["stageId"],m["materialId"])
                    assert content["materialId"]==m["materialId"]
                    material_count+=1
    with tempfile.TemporaryDirectory(prefix="831-software-TEST-") as tmp:
        tmp=Path(tmp)
        st=Storage(tmp/"private",tmp/"backups",plan,source,sandbox=True)
        path=st.ledger().path
        j=Journal(path,plan,sandbox=True,clock=lambda:start,source_root=source)
        assert j.state()["revision"]==0 and not path.exists()
        payload=dict(teacher_id="TEST-teacher",quote="831冲刺正式开课",source_ref="TEST fixture only")
        early=Journal(tmp/"early.TEST",plan,sandbox=True,clock=lambda:start-timedelta(days=1),source_root=source)
        rejects(lambda:early.append(0,"early","authorize",payload))
        first=j.append(0,"TEST/a","authorize",payload)
        assert j.append(0,"TEST/a","authorize",payload)["duplicate"]
        rejects(lambda:j.append(0,"TEST/a","authorize",dict(payload,source_ref="different")))
        j.append(first["revision"],"TEST/open","open_day",dict(date="2026-12-04",purpose="TEST",product="TEST",checkpoint="TEST"))
        block="D01-02"
        j.append(2,"TEST/begin","begin_block",{"block_id":block})
        stages=cat.stages(block)
        teach,write,check=stages[0],stages[1],stages[-1]
        def gate(s):
            return app.authorize_material(j.state(),cat,block,s["stageId"],s["materials"][0]["materialId"],now=start)
        gate(teach)
        rejects(lambda:gate(write))
        rejects(lambda:gate(check))
        j.append(3,"TEST/sent","delivery",dict(block_id=block,stage_id=teach["stageId"],material_id=teach["materials"][0]["materialId"],
                scope="teacher_explanation",source_ref="TEST simulated delivery"))
        gate(write)
        gate(check)  # Only the verified historical A1 draft permits this special review.
        rejects(lambda:app.ensure_prerequisites(j.state(),plan,"D01-03"))
        rejects(lambda:app.paper_release(j.state(),plan,source,2019,now=start))
        snap=st.snapshot(j)
        assert snap and st.snapshot(j)==snap
        st2=Storage(tmp/"restored",st.backups,plan,source,sandbox=True)
        restored=st2.recover()
        assert restored.verify()==j.verify() and restored.path!=j.path
        assert st2.ledger().state()["deliveries"][-1]["source_ref"]=="TEST simulated delivery"
        rejects(lambda:Journal(restored.path,plan,source_root=source).verify())
        # Exercise only the read gates, with in-memory TEST data; never synthesize a signed grade.
        for d in [x for x in days if x["kind"]=="mock"]:
            year=d["year"]
            when=datetime.fromisoformat(d["date"]+"T08:00:00+08:00")
            mockblock=next(b for b in d["blocks"] if b["role"]=="mock")
            state={"phase":"open","day":d["date"],"block":mockblock["id"],"remaining_seconds":18000,
                   "mocks":{str(year):{"phase":"timed","timed_due":(when+timedelta(minutes=180)).isoformat()}}}
            assert len(app.paper_release(state,plan,source,year,now=when))==10
            rejects(lambda:app.paper_release(state,plan,source,2019 if year==2023 else 2023,now=when))
            rejects(lambda:app.paper_release(state,plan,source,year,now=when+timedelta(minutes=180)))
    assert before==app.sha(source/"方案/课堂执行/正式课堂运行证据R5.json")
    return {"testOnly":True,"passed":True,"studyDates":len(days),"stages":stage_count,"materials":material_count,
            "totalPlannedMinutes":sum(d["minutes"] for d in days),"source":verified,"priorRuntimeUnmodified":True,
            "checked":["date and daily cap","stage and material references","authorization and sender gates",
                       "separate practice and mock lanes","idempotency and conflict","second-location readback",
                       "restore to a new file","reject TEST ledger in LIVE","both protected windows"]}


if __name__=="__main__":
    print(json.dumps(main(),ensure_ascii=False,indent=2))
