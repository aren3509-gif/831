"""用真实历史 R5 只读入口复放，不签发平台身份；用受控 SQLite 写入并读回过程原件。"""
import argparse
import contextlib
from contextlib import closing
import datetime
import importlib.util
import io
import json
from pathlib import Path
from PIL import Image
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch


HISTORY = "eff81fac945a8e5f1681e93cef87c59860583bf2"
RUNTIME = "方案/课堂执行/正式课堂运行证据R5.json"
SUITE = Path(__file__).resolve().parent / "全天演练"
sys.path.insert(0, str(SUITE))
from 隔离 import encoded, git, sha, sha_file


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    item = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(item)
    return item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--受控程序", type=Path, default=SUITE / "受控收件.py")
    args = parser.parse_args()
    source = args.candidate.resolve()
    assert source.is_relative_to("/tmp") and not git(source,"remote")
    receiver = module(args.受控程序, "component_receiver")
    with tempfile.TemporaryDirectory(prefix="831-progress-check-", dir="/tmp") as tmp:
        run = Path(tmp)
        root = run / "checkout"
        root.mkdir()
        bare = run / "origin.git"
        witness = run / "收件独立检出"
        with subprocess.Popen(["git", "-C", str(source), "archive", HISTORY],stdout=subprocess.PIPE) as archive:
            subprocess.run(["tar","-xf","-","-C",root],stdin=archive.stdout,check=True)
            assert archive.wait() == 0
        tracked_and_local = git(source,"ls-files","--cached","--others","--exclude-standard","-z","--",
                                "发送闸门.py","发送闸门","协作同步.py",bytes_out=True)
        session_paths = ("发送闸门/会话/","发送闸门/日报/","发送闸门/端能力/")
        copied = []
        for path in sorted({name.decode() for name in tracked_and_local.split(b"\0") if name}):
            if path.startswith(session_paths):
                continue
            original = source/path
            if not original.exists():
                continue
            assert original.is_file() and not original.is_symlink() and original.resolve().is_relative_to(source)
            target = root/path
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(original,target)
            copied.append(path)
        assert {"发送闸门.py","发送闸门/规则.json","协作同步.py"} <= set(copied)
        supplement = Path("方案/课堂执行/第1天原稿补核答可信接线.py")
        if not (root/supplement).exists():
            shutil.copyfile(source/supplement,root/supplement)
        history_bytes = (root/RUNTIME).read_bytes()
        out = module(root/"发送闸门.py","component_gate")
        reg, rt = out.registry(), out.runtime()
        stage, day = rt["currentStageId"],rt["day"]
        active = rt["activeAttempts"][stage]
        material = next(m for m in reg["materials"] if m["stageId"]==stage and m["audience"]=="student")
        learning = next(t for t in reg["learningTasks"] if t["writeStageId"]==stage)
        lesson = "材料 "+material["materialId"]+"｜全部主字段"
        ref, = material["sourceRefs"]
        original = (root/ref["file"]).read_bytes()
        assert sha(original)==ref["sha256"]
        text = json.loads(original)
        for part in ref["jsonPointer"].split("/")[1:]:
            text = text[int(part)] if isinstance(text,list) else text[part]
        git(run,"init","--bare","--quiet","--initial-branch=main",str(bare))
        git(root,"init","--quiet","--initial-branch=main")
        git(root,"remote","add","origin",str(bare))
        git(root,"config","user.name","831 local process fixture")
        git(root,"config","user.email","fixture@example.invalid")
        (root/".git/831-teaching-session").write_text("only-process-test-token")

        key = f"release:{day}:1"
        wire = dict(text=text,attachments=[])
        record = dict(day=day,M=1,类型="接手题",阶段=stage,来源=lesson,正文SHA256=out.sha_text(text),
                      投递SHA256=sha(encoded(wire)),草稿="隔离题面.md")
        (root/record["草稿"]).write_text(text)
        record["草稿SHA256"] = sha_file(root/record["草稿"])
        out.evidence.Ledger(root).append(dict(schema=1,kind="release",key=key,body=text,record=record),None)
        ack = dict(messageId="TEST-PROGRESS-QUESTION",payloadSHA256=record["投递SHA256"])
        session = dict(day=day,side="GPT",state="open",segments=[{}],releases=[record],投递回执=[ack])
        out.save_session(session)
        # 演练前像只提交原题回执及会话。记录通过后再读回本次独立改动。
        git(root,"add",RUNTIME,"隔离题面.md",str(out.session_path(day).relative_to(root)))
        git(root,"commit","--quiet","-m","隔离过程记录的已收题面")
        git(root,"push","--quiet","origin","HEAD:main")
        git(run,"clone","--quiet",str(bare),str(witness))
        database = run/"收件.sqlite3"
        receiver.prepare(database)
        with closing(receiver.connection(database)) as con,con:
            con.execute("INSERT INTO delivery VALUES(?,?,?,?,?)",
                        (key,b"{}",encoded(wire),datetime.datetime.now(datetime.timezone.utc).isoformat(),encoded(ack)))
        # 仓外接收试验在写作开放时进行，随后恢复实际旧 R5 对应冻结前态并用其原只读验证。
        active["writeClosed"] = False
        (root/RUNTIME).write_text(json.dumps(rt,ensure_ascii=False))
        photo = "手机课堂记录/D1-隔离半稿.png"
        Image.new("RGB",(3,3),"white").save(root/photo)
        messages = [
            ("半稿","draft","[测试]我还没写完，先写到这。","present-unchecked",[]),
            ("求助","help","[测试]我只问这一处，这一步怎么写？","pending-review",[]),
            ("留空","draft","[测试]这一问先空着，我在写另一问。","unanswered",[]),
            ("批评","critique","[测试]你还没讲这一步的依据。","pending-review",[]),
            ("照片半稿","draft","","present-unchecked",[photo]),
        ]
        events = {}
        for name,intent,text,status,attachments in messages:
            event = receiver.student(run,text or "[测试]",key=name,question=key,attachments=attachments)
            media = [dict(sourceRef=p,sha256=sha_file(root/p)) for p in attachments]
            events[event["id"]] = (event,name,intent,text,status,media)
        (root/RUNTIME).write_bytes(history_bytes)
        actual_clock = datetime.datetime.fromisoformat(rt["occupiedClock"]["lastObservedAtUTC"].replace("Z","+00:00"))
        class ReplayClock(datetime.datetime):
            @classmethod
            def now(cls,tz=None):
                return actual_clock.astimezone(tz) if tz else actual_clock.replace(tzinfo=None)

        service = receiver.Service.__new__(receiver.Service)
        service.db,service.root = database,root
        def independent_fixture(operation,binding):
            assert operation=="read-student-submission"
            _,name,intent,text,_,media = events[binding["studentMessageId"]]
            return dict(verified=True,readOnly=True,binding=binding,
                        studentMessage=dict(messageId=binding["studentMessageId"],text=text,attachmentRefs=media),
                        intentReview=dict(intent=intent,sourceMessageId=binding["studentMessageId"],
                                          quotedEvidence=text,attachmentInspectionEvidence="照片半稿接口夹具" if media else None,
                                          reason="仓外预先判读样例："+name))
        service.provider_call = independent_fixture
        def call(*command):
            with contextlib.redirect_stdout(io.StringIO()) as capture:
                code = out.main(list(command))
            return code,capture.getvalue()
        evidence = []
        with patch.object(out,"hold_authority",lambda side: None), patch.object(out.evidence,"host_request",
                lambda side,operation,payload: service.handle(operation,payload)),patch("datetime.datetime",ReplayClock):
            for ident,(event,name,intent,text,status,media) in events.items():
                details=run/"观察.json"; details.write_bytes(encoded(dict(outputObservations=[
                    dict(outputKey=learning["outputKeys"][0],status=status)])))
                cmd=("记录过程","--阶段",stage,"--学生事件",ident,"--附记",str(details))
                code,detail=call(*cmd); assert code==0, detail
                original=out.session_path(day).read_bytes()
                assert call(*cmd)[0]==0 and out.session_path(day).read_bytes()==original
                code,detail=call("核回过程","--学生事件",ident); assert code==0,detail
                reply=json.loads(detail); assert reply["观察UTC"]==event["atUTC"] and reply["意图"]==intent
                row=out.load_session(day)["过程记录"][-1]
                assert row["request"]["progress"]["actualSnapshot"]==(text or media)
                assert row["request"]["intentReview"]["quotedEvidence"]==text
                assert reply["输出状态"]==[dict(outputKey=learning["outputKeys"][0],status=status)]
                assert row["request"]["progress"]["outputObservations"][0]["status"]==status
                evidence.append(dict(类别=name,意图=intent,状态=status,观察UTC=event["atUTC"],
                                     原文SHA256=sha(text.encode()),附件SHA256=[m["sha256"] for m in media],
                                     记录SHA256=reply["记录SHA256"],重复不增行=True))

            session_file = str(out.session_path(day).relative_to(root))
            # 此历史检出早于发送闸门规则注册。只替代无关的施工前置，保存对账仍执行真实过程回查。
            with patch.object(out,"mapping_problems",lambda: []), patch.object(out,"backtrace_problems",lambda: []):
                saved_args = ("对账","--文件",session_file,"--文件",photo)
                code,detail = call(*saved_args)
                assert code==0,detail
                code,detail = call("对账","--文件",photo)
                assert code==1 and "新学生过程记录未列入保存" in detail,detail
                code,detail = call("对账","--文件",session_file)
                assert code==1 and "新学生过程照片原件未列入保存" in detail,detail
                original = out.load_session(day)
                changed = json.loads(json.dumps(original))
                changed["过程记录"][0]["request"]["progress"]["actualSnapshot"] = "[测试]与原话不同"
                out.save_session(changed)
                code,detail = call(*saved_args)
                assert code==1 and "原学生事件的文字、附件、意图或入库时间不符" in detail,detail
                out.save_session(original)
                code,detail = call(*saved_args)
                assert code==0,detail

        assert len(out.load_session(day)["过程记录"])==len(messages) and (root/RUNTIME).read_bytes()==history_bytes
        print(json.dumps(dict(范围="真实旧 R5 原入口与受控 SQLite；持权、独立意图及已投递题面明确为仓外夹具。原账不写回。",
                              核心SHA256=sha_file(root/"发送闸门.py"),运行账SHA256=sha(history_bytes),用例=evidence,
                              当前程序与规则=dict(文件数=len(copied),规则SHA256=sha_file(root/"发送闸门/规则.json")),
                              普通对账=dict(列入会话与原照片通过=True,漏列会话或照片拒绝=True,不同原文拒绝=True,还原后通过=True,
                                            夹具="旧树逐节规则来源与当前程序候选不同，替代无关的逐节确认与安装回溯")),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
