"""Exercise the published runtime against a disposable journal on a clean host."""

import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "运行快照"))

from journal import Journal, JournalError
from learner_instruction import AUTHOR_ADDENDUM, DIMENSIONS, REVIEW_ADDENDUM, STANDARD
from sprint_runtime import FIRST_DAY, NAMESPACE, checked_timetable, runtime_plan


def verified_metadata():
    manifest = json.loads((HERE / "运行快照清单.json").read_bytes())
    for name, row in manifest["files"].items():
        content = (HERE / "运行快照" / name).read_bytes()
        assert len(content) == row["bytes"] and hashlib.sha256(content).hexdigest() == row["sha256"]
    real_plan = runtime_plan()
    table = checked_timetable()
    assert STANDARD == manifest["teacherStandard"] and len(DIMENSIONS) == 10
    assert "理解检查是为了决定是否继续" in AUTHOR_ADDENDUM and "pacing" in REVIEW_ADDENDUM
    assert real_plan["namespace"] == NAMESPACE and table["examDate"] == "2026-12-20" and table["dailyCap"] == 480
    assert [(day["date"], day["year"]) for day in real_plan["days"] if day["kind"] == "mock"] == [
        ("2026-12-17", 2019), ("2026-12-18", 2023)
    ]
    return manifest, real_plan


def isolated_round(plan, location):
    # Use the production journal engine with a small TEST-only activity.
    fixture = deepcopy(plan)
    first = fixture["days"][0]
    first["blocks"] = [{"id": "S17-TEST-REMOTE", "title": "TEST", "role": "repair",
                        "minutes": 10, "effectiveMinutes": 10, "prerequisites": {}}]
    first.update(minutes=10, effectiveMinutes=10, nonStudyMinutes=0)
    now = datetime.fromisoformat(FIRST_DAY + "T10:00:00+08:00")
    book = Journal(location / "round.sqlite3", fixture, sandbox=True, clock=lambda: now)

    def record(event_id, kind, **payload):
        return book.append(book.state()["revision"], "TEST-" + event_id, kind, payload)

    ref = "TEST-source"
    record("auth", "authorize", quote="正式开课", teacher_id="TEST", source_ref=ref)
    record("open", "open_day", date=FIRST_DAY, purpose="TEST", product="TEST", checkpoint="S17-TEST-REMOTE")
    record("start", "begin_block", block_id="S17-TEST-REMOTE")
    record("attempt", "begin_attempt", attempt_id="TEST-attempt", target_id="TEST-target",
           output_ids=["TEST-output"], work_mode="guided", source_ref=ref)
    start = record("clock", "study_start", block_id="S17-TEST-REMOTE", study_mode="guided", source_ref=ref)
    image = location / "sample.txt"
    image.write_bytes(b"TEST attachment")
    source = {"attempt_id": "TEST-attempt", "text": "TEST 原稿", "source_ref": ref,
              "attachments": [{"path": str(image)}]}
    draft = record("draft", "draft", **source)
    retry = book.append(draft["revision"] - 1, "TEST-draft", "draft", source)
    assert retry["duplicate"] and retry["hash"] == draft["hash"]
    record("freeze", "freeze", attempt_id="TEST-attempt", draft_id=draft["event_id"], source_ref=ref)
    now += timedelta(minutes=1)
    record("stop", "study_stop", start_event=start["event_id"], disposition="confirmed", source_ref=ref)
    revision = book.state()["revision"]

    def candidate(event_id):
        try:
            book.append(revision, event_id, "checkpoint", {"next": "S17-TEST-REMOTE", "source_ref": ref})
            return True
        except JournalError as error:
            assert "其他会话已写入" in str(error)
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(candidate, ["TEST-checkpoint-1", "TEST-checkpoint-2"])) == 1
    snapshot = location / "backup.sqlite3"
    book.backup(snapshot)
    restored = location / "recovered.sqlite3"
    Journal.restore(snapshot, restored, fixture, sandbox=True)
    recovered = Journal(restored, fixture, sandbox=True, clock=lambda: now)
    state = recovered.state()
    assert recovered.verify() == book.verify() and state["mode"] == "TEST"
    assert state["block"] == "S17-TEST-REMOTE" and state["effective_seconds"] == 60
    original = state["drafts"]["TEST-draft"]["attachments"][0]["sha256"]
    assert recovered.attachment_bytes(original) == b"TEST attachment"
    assert len(state["freezes"]) == 1 and not state["mocks"]


def main():
    manifest, plan = verified_metadata()
    with TemporaryDirectory(prefix="831-remote-smoke-") as folder:
        isolated_round(plan, Path(folder))
    print(json.dumps({"mode": "TEST", "verifiedFiles": len(manifest["files"]),
                      "standard": STANDARD, "protectedSchedule": True,
                      "exactOriginalAndFreeze": True, "clockSeconds": 60,
                      "idempotentAndConcurrentWrites": True, "restore": True},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
