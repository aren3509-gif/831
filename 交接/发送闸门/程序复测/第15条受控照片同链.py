"""两张真实历史原照走合成试验会话的收稿、原冻结、逐项核答及受控实收。"""
import argparse
import ast
import contextlib
from contextlib import closing
import copy
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

SUITE = Path(__file__).resolve().parent / "全天演练"
sys.path.insert(0, str(SUITE))
from 受控收件 import Service, connection
from 演练 import initialize
from 隔离 import BRANCH, RUNTIME, encoded, git, sha, sha_file
from 闸门启动 import module


BODY_SHA = {
    "A3":"1147d795c33da9fe27d5dcc3384a395d6992658d0f258150f7f035ac91dbc8cf",
    "B1":"c6df6adc08c81baaf04238da271697815612b61f34daaf61d3af98d5a6b0fedc",
}
VERDICTS = {"A3":("correct","partial","correct","partial"), "B1":("correct","correct","correct")}


def feedback_lines():
    script = SUITE.parent/"第15条原件与核答.py"
    tree = ast.parse(script.read_text())
    assignment = next(node for node in ast.walk(tree) if isinstance(node,ast.Assign) and
                      any(isinstance(t,ast.Name) and t.id=="texts" for t in node.targets))
    return ast.literal_eval(assignment.value)


def exercise(source, task, lines):
    run = initialize(source,True)
    root = run/"checkout"
    gate = module(root/"发送闸门.py",f"photo_chain_{task}")
    original_runtime = (root/RUNTIME).read_bytes()
    rt, reg = gate.runtime(), gate.registry()
    day = rt["day"]
    key = next(k for k in rt["frozenDrafts"] if k.startswith(f"R5-FIRST:{task}#"))
    frozen = rt["frozenDrafts"][key]
    binding = frozen["taskBinding"]
    stage, attempt = binding["writeStageId"], binding["attemptId"]
    image, = frozen["attachmentRefs"]
    message = gate.student_message_bytes(frozen["studentMessage"])
    assert message["attachmentRefs"] == [image] and not message["text"]
    assert sha_file(root/image["sourceRef"]) == image["sha256"]
    prefreeze = copy.deepcopy(rt)
    del prefreeze["frozenDrafts"][key]
    prefreeze["currentStageId"] = binding["freezeStageId"]
    presubmit = copy.deepcopy(prefreeze)
    presubmit["currentStageId"] = stage
    active = presubmit["activeAttempts"][stage]
    active["writeClosed"] = False
    active.pop("writeCloseEvidence",None)
    (root/RUNTIME).write_bytes(encoded(presubmit))
    # 所有前置身份留给隔离夹具。这个令牌仅在本次新建、本地裸远端检出。
    (root/".git/831-teaching-session").write_text("photo-feedback-local-fixture")
    service = Service(run,root,run/"origin.git","GPT",None,None)
    try:
        material = next(m for m in reg["materials"] if m["stageId"] == stage and m.get("contentType") == "netQuestion"
                        and m.get("audience") == "student")
        source_ref = "材料 "+material["materialId"]+"｜全部主字段"
        question = gate.project_source(source_ref,reg,day)[0]
        qkey = f"release:{day}:1"
        qwire = dict(text=gate.printable(question,day,1),attachments=gate.attachment_manifest(question))
        qrecord = dict(day=day,M=1,类型="接手题",阶段=stage,来源=source_ref,端="GPT",正文SHA256=gate.sha_text(question),
                       投递SHA256=gate.evidence.digest(qwire),放行后摘要=sha(b"prior-question-fixture"))
        gate.evidence.Ledger(root).append(dict(schema=1,kind="release",key=qkey,body=question,record=qrecord),None)
        initial_at = datetime.now(timezone.utc).isoformat()
        qack = dict(messageId=f"WAREHOUSE-QUESTION-{task}",payloadSHA256=qrecord["投递SHA256"])
        locator=dict(studentMessageId=message["messageId"],day=day,stage=stage,activityId=binding["activityId"],
                     attemptId=attempt,question=dict(key=qkey,messageId=qack["messageId"],payloadSHA256=qack["payloadSHA256"]))
        with closing(connection(service.db)) as con,con:
            # 把真实历史事件原件作为合成测试收件输入，保留原事件号，R5 历史口答才可与照片同稿核回。
            con.execute("INSERT INTO delivery VALUES(?,?,?,?,?)",(qkey,b"{}",encoded(qwire),initial_at,encoded(qack)))
            observed = datetime.now(timezone.utc).isoformat()
            con.execute("INSERT INTO student VALUES(?,?,?)",(message["messageId"],observed,message["text"].encode()))
            con.execute("INSERT INTO student_context VALUES(?,?,?)",(message["messageId"],encoded(locator),encoded([image])))
        gate.save_session(dict(day=day,state="open",side="GPT",segments=[],releases=[qrecord],投递回执=[qack]))
        folder=gate.SESS/"草稿"/f"第{day:02d}天"
        folder.mkdir(parents=True,exist_ok=True)
        receipt=folder/"仅仓外收稿.md"
        ref=f'照片 {image["sourceRef"]} sha256={image["sha256"]}'
        receipt.write_text(f'---\n类型：事务\n阶段：{stage}\n学生事件：{message["messageId"]}\n'
                           f'收稿：{ref} 阶段={stage} 尝试={attempt}\n---\n收到')
        feedback=folder/"仅仓外试稿反馈.md"
        body="【核答】\n"+"\n".join(lines)
        assert gate.sha_text(body)==BODY_SHA[task]
        feedback.write_text(f'---\n类型：核答反馈\n阶段：{binding["checkStageId"]}\n学生原答：{ref}\n'
                            f'写稿人：仓外试稿原作者\n---\n{body}')

        def sandbox_input(operation,payload):
            if operation == "read-student-submission":
                assert payload == locator
                return dict(verified=True,readOnly=True,binding=locator,studentMessage=message,intentReview=frozen["intentReview"])
            if operation == "reserve-release":
                proof=dict(verified=True,reservationId="WAREHOUSE-ONLY-"+payload["key"],
                           payloadSHA256=gate.evidence.digest(payload["wire"]),noUnapprovedEvents=True,
                           studentContextVerified=True,previousImagesVerified=True,currentStageVerified=True,
                           clockVerified=True,requirementsVerified=True)
                if "teachingDeadlineUTC" in payload:
                    proof["teachingDeadlineUTC"]=payload["teachingDeadlineUTC"]
                return proof
            assert operation=="verify-economics" and payload["正文SHA256"]==BODY_SHA[task]
            scope=payload["逐输出核答"]
            assert scope["照片原件"]==[image]
            assert payload["既有课堂观察"]["冻结记录SHA256"]==gate.evidence.digest(frozen)
            claims=[dict(quote=line,outputKey=entry["输出"],questionId=entry["小问"],correct=True,
                         studentVerdict=verdict,sourceRef=image["sha256"],method="仓外接口夹具",
                         result="取已归档独立阅图结论的测试映射")
                    for line,entry,verdict in zip(lines,scope["小问绑定"],VERDICTS[task],strict=True)]
            return dict(verified=True,goldId="WAREHOUSE-ONLY-GOLD",sourceEvidenceId="WAREHOUSE-ONLY-SOURCE",
                        verifierRunId="WAREHOUSE-ONLY-GOLD-RUN",verifierPrincipal="WAREHOUSE-ONLY-GOLD-ROLE",
                        independentOfDraftAndReviews=True,allClaimsAndConditionsVerified=True,claims=claims,
                        boundPayloadSHA256=gate.evidence.digest(payload),claimSetSHA256=gate.evidence.digest(claims),
                        assessmentSHA256=gate.evidence.digest(scope))

        def review_projection(path,raw,text,typ,number,side,sealed):
            assert typ=="核答反馈" and number==1 and not sealed and text==body
            packet=gate.make_packet(path)
            photo=packet["作答照片核查"]
            assert photo["原件"]==[image] and not photo["须对图核实的引文"]
            # 此层只传程序夹具标识。实际看图结论另存，不制造模型、端或平台审单。
            run_id,role="WAREHOUSE-ONLY-REVIEW-RUN","WAREHOUSE-ONLY-REVIEW-ROLE"
            return [dict(runId=run_id,principal=role,作答阅图=dict(runId=run_id,reviewerPrincipal=role,
                         requestSHA256=gate.evidence.digest(photo),viewedAttachments=[image],verifiedQuotes=[]))],[]

        service.provider_call=sandbox_input
        def call(path):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                status=gate.main(["核",str(path)])
            return status,output.getvalue()

        deadline=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()
        with contextlib.ExitStack() as context:
            for name,replacement in {
                "hold_authority":lambda _:None,"verify_capability":lambda _:None,"backtrace_problems":lambda:[],
                "head_rules_differ":lambda:False,
                "receipt_now":lambda:{"pendingCandidates":[{"id":"STAGE:"+binding["checkStageId"]}]},
                "teaching_deadline":lambda rt,day,kind,side:None if kind in gate.CLOCK_EXEMPT_TYPES else deadline,
            }.items():
                context.enter_context(patch.object(gate,name,replacement))
            context.enter_context(patch.object(gate.evidence,"host_request",lambda side,op,p:service.handle(op,p)))
            code,detail=call(receipt)
            assert code==0,detail
            assert len(gate.load_session(day)["releases"])==2
            (root/RUNTIME).write_bytes(encoded(prefreeze))
            after=gate.class_gate().freeze_trusted_learning_draft(reg,prefreeze,binding["learningTaskId"],frozen)
            assert after["frozenDrafts"][key]==frozen
            (root/RUNTIME).write_bytes(encoded(after))
            code,detail=call(feedback)
            assert code==1 and "需要 1 份" in detail,detail
            with patch.object(gate,"reviews_for",review_projection):
                code,detail=call(feedback)
            assert code==0,detail
        result=gate.load_session(day)
        _,received,checked,issues=gate.submission_events(result,after,reg)
        assert not issues and len(received)==len(checked)==1
        with closing(connection(service.db,True)) as con:
            delivery=con.execute("SELECT key,wire,at,receipt FROM delivery ORDER BY rowid").fetchall()
        assert [row[0] for row in delivery]==[qkey,f"release:{day}:2",f"release:{day}:3"]
        assert [json.loads(row[3]) for row in delivery]==gate.existing_delivery_receipts(result)
        assert json.loads(delivery[-1][1])["text"]==gate.printable(body,day,3)
        assert datetime.fromisoformat(delivery[-1][2])<datetime.fromisoformat(deadline)
        _,actual=gate.evidence.Ledger(root).read()
        assert len(actual)==3 and actual[-1]["record"]==result["releases"][-1]
        assert sha_file(source/RUNTIME)==sha(original_runtime)
        return dict(材料=task,原图SHA256=image["sha256"],反馈正文SHA256=BODY_SHA[task],实际实收反馈=1,
                    原收稿与冻结及核答回查=True,缺独审不发=True,独立核项=len(VERDICTS[task]),
                    实收反馈UTC=delivery[-1][2],受控显示=json.loads(delivery[-1][3])["environment"])
    finally:
        service.http.shutdown()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path)
    source=parser.parse_args().candidate.resolve()
    assert source.is_relative_to("/tmp") and not git(source,"remote")
    vals=feedback_lines()
    rows=[exercise(source,task,vals[task]) for task in ("A3","B1")]
    print(json.dumps(dict(范围="仓外实际程序与受控实收；初始授课前置、独立审核和经济学签发均为明示夹具。无平台签名。",
                         核心SHA256=sha_file(source/"发送闸门.py"),运行账SHA256=sha_file(source/RUNTIME),
                         独立原件评读="第15条全程保真复核.md",照片=rows),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
