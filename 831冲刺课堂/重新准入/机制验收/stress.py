"""Deliberate faults, replay checks and quota tests on short-lived TEST books."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

from verify import Trial,REF,assemble,checkpoint,digest,rejection,saved,machine_home
import admission
from lesson_schedule import apply_next,conflict_plan
import daily_preparation


def trial(path,mirror):
    path.mkdir()
    r=Trial(path,mirror,assemble(path/"source"),path/"source")
    r.authorize()
    r.open()
    return r


def storage_failures(root,mirror):
    r=trial(root/"writes",mirror)
    r.begin("ordinary-0")
    r.record("begin_attempt",attempt_id="storage-case",target_id="TEST-raw",output_ids=["raw"],source_ref=REF)
    artifact=r.root/"original.txt"
    attempt={"attempt_id":"storage-case","text":"合成原件","source_ref":REF,"attachments":[{"path":str(artifact)}]}
    before=r.book.verify()
    no_attachment=rejection(lambda:r.book.append(before["revision"],"draft-file-fault","draft",attempt))
    assert r.book.verify()==before
    artifact.write_bytes(b"TEST opaque original")
    # Induce an actual SQLite failure after original-blob insertion, before the new event commits.
    with sqlite3.connect(r.book.path) as db:
        db.execute("CREATE TRIGGER test_write_failure BEFORE INSERT ON events WHEN NEW.kind='draft' "
                   "BEGIN SELECT RAISE(ABORT,'TEST fault during DB write'); END")
    abort=rejection(lambda:r.book.append(before["revision"],"draft-file-fault","draft",attempt),"DB write")
    assert r.book.verify()==before and before["originals"]==0
    with sqlite3.connect(r.book.path) as db:
        db.execute("DROP TRIGGER test_write_failure")
    draft=r.book.append(before["revision"],"draft-file-fault","draft",attempt)
    assert r.book.verify()["originals"]==1
    cached=r.book.append(before["revision"],"draft-file-fault","draft",attempt)
    assert cached["duplicate"] and draft["hash"]==cached["hash"] and r.state()["revision"]==draft["revision"]
    new_payload=attempt | {"text":"与稳定号冲突"}
    changed=rejection(lambda:r.book.append(before["revision"],"draft-file-fault","draft",new_payload),"原稿")
    misplaced=r.root/"parent-is-file"
    misplaced.touch()
    impossible=type(r.book)(misplaced/"unwritable.sqlite",r.plan,source_root=r.source,
                            sandbox=True,clock=lambda:r.t)
    bad_path=rejection(lambda:impossible.append(0,"test-blocked-parent","authorize",
                               {"quote":"正式开课","source_ref":REF,"teacher_id":"TEST"}))
    assert impossible.state()["revision"]==0
    directory=r.store.backups
    directory.parent.mkdir(parents=True,exist_ok=True)
    directory.touch()
    waiting=checkpoint(r.store,r.book)
    assert waiting["backup"]=="pending" and r.book.verify()["head_hash"]==draft["hash"] and not r.store.versions()
    directory.rename(directory.with_name(directory.name+"-故障证据"))
    recovered=checkpoint(r.store,r.book)
    assert recovered["backup"]=="verified"
    snap=Path(recovered["file"])
    clone=r.store.journal(snap)
    assert clone.verify()==r.book.verify()
    original=r.state()["drafts"]["draft-file-fault"]["attachments"][0]["sha256"]
    assert clone.attachment_bytes(original)==artifact.read_bytes()
    d2=r.book.append(draft["revision"],"second-stable","checkpoint",{"next":"继续旧稿","source_ref":REF})
    d3=r.book.append(1,"second-stable","checkpoint",{"next":"继续旧稿","source_ref":REF})
    assert d3["duplicate"] and d3["hash"]==d2["hash"]
    stale=rejection(lambda:r.book.append(draft["revision"],"stale","checkpoint",{"next":"覆盖","source_ref":REF}),"其他会话")
    # An authentic newer sibling copy cannot impersonate the acknowledged same-revision chain.
    branch=r.root/"independent-fork.sqlite"
    clone.backup(branch)
    fork=type(r.book)(branch,r.plan,source_root=r.source,sandbox=True,clock=lambda:r.t)
    r.store.snapshot(r.book)
    fork.append(draft["revision"],"other-branch","checkpoint",{"next":"不同分支","source_ref":REF})
    fork.append(d2["revision"],"later-fork","checkpoint",{"next":"伪装为较新分支","source_ref":REF})
    fork_rejected=rejection(lambda:r.store.check_head(fork.verify(),fork),"没有继承")
    return {"faults":{"附件缺失对照":no_attachment,"工作库目录被文件占用":bad_path,"事务写入中断":abort,
                      "第二卷目录被文件占用":{"before":waiting["backup"],"after":recovered["backup"]}},
            "duplicates":[cached,d3],"modified_submission":changed,"stale_revision":stale,"newer_fork":fork_rejected,
            "backup":clone.verify(),"original":sha256(artifact.read_bytes()).hexdigest(),
            "cross_volume":directory.drive!=r.book.path.drive}


def overrun(root,mirror,miss=False):
    r=trial(root/("time-insufficient" if miss else "time-paid"),mirror)
    r.begin("consumer")
    start=r.record("study_start",block_id="consumer",study_mode="explanation",source_ref=REF)
    r.advance(minutes=480)
    r.record("study_stop",start_event=start,disposition="confirmed",source_ref=REF)
    assert r.view()["action"]=="save_partial"
    blocked=rejection(lambda:r.record("coach_step",cycle_id="not-yet",step="diagnose",target_id="TEST",
                      knowledge="concept",starting_point="none",note="none",student_text="none",source_ref=REF),"容量")
    partial=r.close()
    r.end()
    r.advance(days=1)
    r.open()
    slot="ordinary-1" if miss else "makeup-1"
    if miss:
        retry=rejection(lambda:r.record("reschedule",block_id="consumer",slot_ids=[slot],reason="原课到量",source_ref=REF),"足额")
        assert r.state()["days"][r.state()["day"]]["reschedules"]==[]
    else:
        retry=r.record("reschedule",block_id="consumer",slot_ids=[slot],reason="支付昨日未完",source_ref=REF)
        reserved=r.state()["days"][r.state()["day"]]["reschedules"][-1]
        assert reserved["target_minutes"]==40 and reserved["slot_minutes"]==45
        r.begin("consumer")
        assert r.state()["days"][r.state()["day"]]["blocks"]["consumer"]["reserved_minutes"]==40
        start=r.record("study_start",block_id="consumer",study_mode="guided",source_ref=REF)
        r.advance(minutes=40)
        r.record("study_stop",start_event=start,disposition="confirmed",source_ref=REF)
        assert r.view()["action"]=="save_partial"
        r.close()
    assert r.state()["days"]["2026-12-04"]["blocks"]["consumer"]["status"]=="partial"
    return {"original_remaining":0,"preserved_partial":partial,"next_action":"funded" if not miss else "unfunded",
            "next_result":retry,"further_teaching_blocked":blocked,"proof":r.book.verify()}


def gate_probes(root):
    sandbox=root/"gate-fixture"
    sandbox.mkdir()
    source=sandbox/"fixture.txt"
    source.write_bytes(b"TEST")
    receipts={}
    with patch.multiple(admission,ROOT=sandbox,RECEIPTS=receipts):
        def issue(g, passed=True):
            path=sandbox/f"gate-{g}.json"
            value={"gate":g,"passed":passed,"productSha256":{"fixture.txt":sha256(source.read_bytes()).hexdigest()},
                   "cases":[{"id":"test","passed":passed,"criticalFalseRelease":False}]}
            saved(path,value)
            receipts[g]=(path.name,sha256(path.read_bytes()).hexdigest())
        for number in (1,2,3):
            issue(number)
        missing=admission.report()
        assert missing["decision"]=="未准入" and "Gate 0" in missing["blocking"]
        assert [g["eligible"] for g in missing["stages"]]==[False]*4
        issue(0)
        complete=admission.report()
        assert all(g["eligible"] for g in complete["stages"]) and "日签" in complete["blocking"]
        source.write_bytes(b"changed")
        drift=admission.report()
        assert all(not g["passed"] and not g["eligible"] for g in drift["stages"])
    return {"no_gate0":missing,"no_day_signature":complete,"binary_drift":drift}


def conflicting_schedule(root,mirror):
    r=trial(root/"competing-slots",mirror)
    r.begin("consumer")
    r.record("begin_attempt",attempt_id="unfinished-manuscript",target_id="TEST-open-raw", output_ids=["raw"],
             work_mode="unknown",source_ref=REF)
    r.draft("unfinished-manuscript","已完成一半的合成稿")
    r.close()
    r.begin("other-course")
    r.close()
    r.end()
    r.advance(days=1)
    r.open()
    first=conflict_plan(r.book,r.state())
    assert first["decision"]["request"]["block_id"]=="consumer"
    assert first["decision"]["request"]["slot_ids"]==["makeup-1"]
    assert "other-course" in [x["block"] for x in first["deferred"]]
    approved=apply_next(r.book,first["revision"],"stress-auto-1")
    again=apply_next(r.book,first["revision"],"stress-auto-1")
    assert again["hash"]==approved["hash"] and again["duplicate"]
    rest=conflict_plan(r.book,r.state())
    assert rest["decision"] is None and any("不足" in x["cause"] for x in rest["deferred"] if x["block"]=="other-course")
    assert sum(b["effectiveMinutes"] for b in r.state()["current_schedule"])==480
    assert not set(first["decision"]["request"]["slot_ids"])&{"paper-2019","paper-2023"}
    return {"first":first,"applied":approved,"repeat":again,"remaining":rest,"verified":r.book.verify()}


def consecutive_prep(root):
    date="2026-12-04"
    raw={"date":date,"stages":[{"block":"B","stage":s,"material":s+"-M","specs":[s],
                               "candidates":[],"validSeals":[]} for s in ("A","B","C")]}
    def status(home,day):
        assert home==root and day==date
        return json.loads(json.dumps(raw))
    runs=[]
    def worker(home,args):
        assert home==root and args.date==date
        runs.append(args.spec)
        if args.spec=="C":
            return {"outcome":"rejected","backup":"verified","issues":["隔离退件"]}
        freeze="isolated-"+args.spec
        row=next(x for x in raw["stages"] if x["stage"]==args.spec)
        row["validSeals"].append(freeze)
        saved(root/(freeze+".json"),{"stage":args.spec,"freeze":freeze,"TEST":True})
        return {"outcome":"frozen","freeze":freeze,"backup":"verified"}
    with patch.multiple(daily_preparation,status=status,run=worker,backup=lambda:{"TEST":True}):
        results=daily_preparation.run_window(root,date,7)
        assert runs==["A","B","C"] and results["outcome"]=="stopped" and results["next"]["stage"]=="C"
        assert results["jobs"][2]["outcome"]=="rejected"
    with patch.object(daily_preparation,"backup",side_effect=PermissionError("TEST mirror unavailable")):
        blocked=rejection(lambda:daily_preparation.run_window(root,date,7),"TEST mirror unavailable")
    return {"mode":"isolated stub for generation/review; actual daily roster coordinator",
            "dispatch":runs,"receipt":results,"initial_backup_failure":blocked}


if __name__=="__main__":
    root=Path(sys.argv[1]).resolve()
    mirror=Path(sys.argv[2]).resolve()
    assert not root.is_relative_to(machine_home()) and not mirror.is_relative_to(machine_home())
    assert mirror.name.startswith("TEST-") and not mirror.exists()
    root.mkdir(parents=True)
    output={"mode":"TEST","storage":storage_failures(root,mirror/"writes"),
            "overruns":[overrun(root,mirror/"budget"),overrun(root,mirror/"budget-miss",True)],
            "gates":gate_probes(root),"slot_conflict":conflicting_schedule(root,mirror/"competing"),
            "prep_window":consecutive_prep(root)}
    saved(root/"stress.json",output)
    print(digest(output))
