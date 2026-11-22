"""将原照片的收稿证据接到原 R5 冻结函数。只做仓外内存回放，不签发审单。"""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    root = args.candidate.resolve()
    assert root.is_relative_to("/tmp")
    assert not subprocess.check_output(["git", "-C", root, "remote"]).strip()
    spec = importlib.util.spec_from_file_location("readonly_photo_receipt", root / "发送闸门.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    registry, history = gate.registry(), gate.runtime()
    original_ledger = gate.sha_file(root / gate.RUNTIME)
    original_drafts = gate.evidence.digest(history["frozenDrafts"])
    rows = []

    for label in ("A3", "B1"):
        key = next(k for k in history["frozenDrafts"] if k.startswith(f"R5-FIRST:{label}#"))
        draft = history["frozenDrafts"][key]
        binding = draft["taskBinding"]
        write_stage, attempt = binding["writeStageId"], binding["attemptId"]
        message = draft["studentMessage"]
        intent = draft["intentReview"]
        attachment, = draft["attachmentRefs"]
        assert not draft["actualDraft"] and message["attachmentRefs"] == [attachment]
        photo = root / attachment["sourceRef"]
        assert gate.sha_file(photo) == attachment["sha256"] and intent["intent"] == "final"

        # 原冻结前像逐案回放。题面投递回执为明示夹具，原学生事件取真实冻结记录。
        prefreeze = copy.deepcopy(history)
        del prefreeze["frozenDrafts"][key]
        prefreeze["currentStageId"] = binding["freezeStageId"]
        presubmit = copy.deepcopy(prefreeze)
        presubmit["currentStageId"] = write_stage
        presubmit["activeAttempts"][write_stage]["writeClosed"] = False
        presubmit["activeAttempts"][write_stage].pop("writeCloseEvidence", None)
        projection = gate.project_source(
            "材料 " + next(m["materialId"] for m in registry["materials"]
                         if m["stageId"] == write_stage and m.get("audience") == "student"
                         and m.get("contentType") == "netQuestion") + "｜全部主字段",
            registry, 1)[0]
        payload = gate.evidence.digest(dict(text=projection, attachments=gate.attachment_manifest(projection)))
        question = dict(day=1, M=1, 类型="接手题", 阶段=write_stage, 投递SHA256=payload)
        session = dict(day=1, state="open", side="GPT", releases=[question],
                       投递回执=[dict(messageId=f"TEST-QUESTION-{label}", payloadSHA256=payload)])
        expected = dict(studentMessageId=message["messageId"], day=1, stage=write_stage,
                        activityId=binding["activityId"], attemptId=attempt,
                        question=dict(key="release:1:1", messageId=f"TEST-QUESTION-{label}", payloadSHA256=payload))

        def student_readback(side, operation, locator):
            assert side == "GPT" and operation == "read-student-submission" and locator == expected
            return dict(verified=True, readOnly=True, binding=expected, studentMessage=message, intentReview=intent)

        header = f'照片 {attachment["sourceRef"]} sha256={attachment["sha256"]} 阶段={write_stage} 尝试={attempt}'
        proof = {}
        with patch.object(gate, "native_ok", student_readback):
            assert gate.check_receipt_header(header, session, presubmit, message["messageId"], proof) == []
        assert proof["messageSHA256"] == gate.evidence.digest(gate.student_message_bytes(message))
        assert proof["attachmentRefs"] == [attachment] and proof["intent"] == "final"
        receipt = dict(day=1, M=2, 类型="事务", 阶段=write_stage, 收稿=header, 收稿凭据=proof)
        session["releases"].append(receipt)

        waiting = {}
        _, received, checked, issues = gate.submission_events(session, presubmit, registry, waiting)
        assert not received and not checked and not issues and waiting == {message["messageId"]: proof}
        frozen = gate.class_gate().freeze_trusted_learning_draft(
            registry, prefreeze, binding["learningTaskId"], draft)
        assert frozen["frozenDrafts"][key] == draft
        _, received, checked, issues = gate.submission_events(session, frozen, registry)
        assert not issues and not checked and len(received) == 1
        ident, = received
        assert ident[0] == key and ident[2] == attempt and ident[5] == draft["draftVersionId"]
        assert received[ident][0][1:] == ("照片", attachment["sourceRef"], attachment["sha256"])
        problems = gate.answers_vs_checks(prefreeze, frozen, session, [])
        assert any("收稿之后" in issue and "核答" in issue for issue in problems)
        with patch.object(gate, "native_ok", student_readback):
            assert gate.check_receipt_header(header, session, frozen, message["messageId"])
        rows.append(dict(材料=label, 照片SHA256=attachment["sha256"], 阶段=write_stage,
                         题面SHA256=gate.sha_text(projection), 原冻结SHA256=gate.evidence.digest(draft),
                         冻结前已收稿但未核答=True, 原冻结函数保持原件与版本=True,
                         冻结版本回接同次收稿=True, 无核答不准普通保存=True, 冻结后拒补填收稿=True))

    assert gate.sha_file(root / gate.RUNTIME) == original_ledger
    assert gate.evidence.digest(history["frozenDrafts"]) == original_drafts
    print(json.dumps(dict(范围="只读原账和原照片。题面投递及原学生事件接口为显式测试输入，未写任何课堂事实。",
                          核心SHA256=gate.sha_file(root / "发送闸门.py"), 运行账SHA256=original_ledger,
                          真正调用=["check_receipt_header", "freeze_trusted_learning_draft", "submission_events", "answers_vs_checks"],
                          照片=rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
