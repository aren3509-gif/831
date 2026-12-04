"""Reproduce the end-to-end mechanism and fault tests against a new TEST book."""
from datetime import datetime,timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

APP=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(APP))
from classroom import authorize_material, checkpoint, ensure_prerequisites
from coach_priority import recommend
from journal import BJ, Journal, JournalError, canonical, digest
from lesson_control import current_overview,check_prompt
from storage import Storage,machine_home,binding
from teacher_render import render_page
from reader_receipt import launch
import ordinary_review
from fixture import BASELINE,OUTPUTS,assemble


REF="TEST-合成消费者选择"
PROOF="预算 x,y≥0 且 2x+4y≤24。我能买到(1,1)，其效用为正，所以最优处必有 x,y>0。若还有余钱，可多购买少量 x，使 xy 提高，因此最优点花完预算。在预算线上 y=6-x/2，0≤x≤12；U=6x-x²/2=18-(x-6)²/2，在 x=6 取得最大值18，两个端点的效用均为0。"
CORRECT=PROOF+"将 x=6 代回得 y=3，消费束 (6,3) 花费 24 元。"
WRONG=PROOF+"由4y=24-12=12，12除以4等于4，因此 x=6，y=4。"
NEW="可花 60-12=48 元；3x+6y≤48。设 z=min(x,2y)，预算至少用3z+3z=6z，所以 z≤8。取 x=8，y=4 可达8，任一商品为零则效用为零。"


def saved(path,value):
    with path.open("x",encoding="utf8") as f:
        f.write(canonical(value))


def read(path):
    return json.loads(path.read_bytes())


def rejection(action,match=None):
    try:
        action()
    except (JournalError, OSError, sqlite3.Error) as e:
        if match:
            assert match in str(e),(match,str(e))
        return type(e).__name__
    raise AssertionError("预期应拒绝")


def fingerprint(book):
    state=book.state()
    return {"book":book.verify(),
            "state":digest({k:state.get(k) for k in ("attempts","drafts","helps","exposures","freezes","assessments","lesson_reviews","lessons","current_evidence","day","handoff","phase","active_study")}),
            "next":current_overview(book,state)}


class Trial:
    def __init__(self,where,mirror,plan,source,day=4):
        assert where.is_dir() and not where.is_relative_to(machine_home())
        self.root,self.t,self.source,self.plan=where,datetime(2026,12,day,8,tzinfo=BJ),source,plan
        self.store=Storage(where/"test-ledger",mirror,plan,source,sandbox=True)
        self.book=Journal(self.store.ledger().path,plan,sandbox=True,clock=lambda:self.t,source_root=source)
        self.witness={}

    def record(self,event,identifier=None,**p):
        key=identifier or "test-"+uuid4().hex
        result=self.book.append(self.book.state()["revision"],key,event,p)
        assert result["event_id"]==key and self.book.events(result["revision"]-1)[0]["hash"]==result["hash"]
        return key

    def step(self,key,step,**more):
        data={"cycle_id":"consumer-choice","step":step,"note":"隔离步骤 "+key,"source_ref":REF+"/"+key,**more}
        return self.record("coach_step",key,**data)

    def authorize(self):
        self.record("authorize","test-authorization",quote="831冲刺正式开课",teacher_id="TEST-author",source_ref=REF)

    def open(self):
        self.record("open_day",date=self.t.date().isoformat(),purpose="约束下的消费者选择",
                    product="独立原稿和核答",checkpoint="从上次已存断点继续")

    def begin(self,block):
        ensure_prerequisites(self.book.state(),self.plan,block)
        return self.record("begin_block",block_id=block,reorder_reason="隔离单元检验")

    def close(self,block_status="partial"):
        return self.record("close_block",status=block_status,note="保留合成原稿和全部回执",next="继续当前项目")

    def end(self):
        return self.record("close_day",summary="从隔离原稿派生的日结",unfinished=["其余模拟课段"],next="次课读取复验队列")

    def advance(self,**ticks):
        self.t+=timedelta(**ticks)

    def state(self):
        return self.book.state()

    def view(self):
        return current_overview(self.book,self.state())

    def material(self, stage):
        b=self.state()["block"]
        cat=self.book._source_catalog()
        mat=stage+"-M"
        authorize_material(self.state(),cat,b,stage,mat,now=self.t)
        return cat.material(b,stage,mat)

    def teaching(self,stage,key,*,browser=True):
        mat=self.material(stage)
        body="\n\n".join(mat["body"])
        raw,formulas=render_page(body,[])
        page=self.root/(key+".html")
        with page.open("xb") as f:
            f.write(raw)
        target=self.root/key
        receipt={}
        if browser:
            url=launch(target,page,sha256(raw).hexdigest(),body,[],mode="TEST")
            program=Path(os.environ["ProgramFiles(x86)"])/"Microsoft/Edge/Application/msedge.exe"
            try:
                with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                    cmd=[str(program),"--headless","--disable-gpu","--disable-background-networking",
                         "--no-first-run","--no-proxy-server","--user-data-dir="+profile,url]
                    with subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
                        try:
                            for _ in range(160):
                                if (target/"receipt.json").exists():
                                    break
                                time.sleep(.25)
                            receipt=read(target/"receipt.json")
                        finally:
                            proc.terminate()
            finally:
                (target/"closed").touch()
            assert receipt["body_sha256"]==sha256(body.encode()).hexdigest()
            assert receipt["mathCount"]==len(formulas)
        # TEST-only transport adapter: browser is real; no real Work message/student is represented here.
        source=REF+"/"+key
        seal=digest({"mode":"TEST fixture","material":mat["materialId"],"body":body,"page":sha256(raw).hexdigest()})
        return self.record("delivery",key,block_id=self.state()["block"],stage_id=stage,material_id=mat["materialId"],
                           scope="teacher_explanation",source_ref=source,
                           work_readback={"mode":"TEST-body-only","message":source,"freeze":seal,"reader":receipt})

    def prompt(self,stage,*,inject=False):
        if not inject:
            check_prompt(self.book,self.state(),stage)
        mat=self.material(stage)
        return self.record("delivery",block_id=self.state()["block"],stage_id=stage,material_id=mat["materialId"],
                           scope="student_prompt",source_ref=REF+"/"+digest(mat["body"]))

    def attempt(self,aid,intent,stage,prompt,**extra):
        return self.record("begin_attempt",attempt_id=aid,cycle_id="consumer-choice",intent=intent,prompt_event=prompt,
                           write_stage_id=stage,target_id=BASELINE,
                           output_ids=OUTPUTS,work_mode="guided" if intent=="repair" else "independent",source_ref=REF,**extra)

    def draft(self,aid,text,attachment=None,identifier=None):
        kw={"attachments":[{"path":str(attachment)}]} if attachment else {}
        return self.record("draft",identifier,attempt_id=aid,text=text,source_ref=REF,**kw)

    def freeze(self,aid,draft):
        return self.record("freeze",attempt_id=aid,draft_id=draft,source_ref=REF)

    def grade(self,aid,expect, dispatcher=None):
        from contextlib import nullcontext
        for _ in range(3):
            with patch.object(ordinary_review,"dispatch",dispatcher) if dispatcher else nullcontext():
                mark=self.record("lesson_grade",attempt_id=aid)
            s=self.state()
            review=s["lesson_reviews"][mark]
            self.witness.setdefault("grades",[]).append({**review,"summary":s["assessments"].get(mark)})
            print("ordinary verdict",aid,review["status"],s["assessments"].get(mark,{}).get("claim"),flush=True)
            if review["status"]!="pending" or dispatcher:
                break
        assert (s["assessments"].get(mark,{}).get("claim") or review["status"])==expect, str(review)
        return mark

    def stop_and_return(self,label,n):
        start=self.record("study_start",block_id=self.state()["block"],study_mode="guided",source_ref=REF)
        prev=self.state()["effective_seconds"]
        self.advance(seconds=n)
        self.record("pause",reason="unrelated_leave",quote="模拟中断 "+label,source_ref=REF)
        self.reattach(label)
        assert self.state()["phase"]=="paused" and self.state()["effective_seconds"]==prev
        assert self.state()["days"][self.state()["day"]]["study_intervals"][-1]["start_event"]==start
        self.advance(seconds=45)
        self.record("resume",quote="模拟返回 "+label,source_ref=REF)
        self.witness.setdefault("interrupt",[]).append({"label":label,"unconfirmed_seconds":n,"credited":0})

    def reattach(self,label,restore=False):
        expected=fingerprint(self.book)
        path=self.book.path
        if restore:
            dest=self.store.snapshot(self.book)
            self.witness["cross_volume"]=dest.drive!=path.drive
            other=self.root/"独立恢复目录"
            path=Storage(other,self.store.backups,self.plan,self.source,sandbox=True).recover().path
        args=[sys.executable,"-B","-X","utf8",__file__,"--resume",str(path),str(self.root/"plan.json"),
              str(self.source),self.t.isoformat()]
        actual=json.loads(subprocess.check_output(args,timeout=50))
        assert actual==expected,(label,actual,expected)
        self.witness.setdefault("restores",[]).append({"label":label,"database_restored":restore,**expected})
        self.book=Journal(path,self.plan,sandbox=True,clock=lambda:self.t,source_root=self.source)


def injected(incorrect=False, conflict=False, status="calculation"):
    """Precisely injected replies exercise storage and disagreement, never evidence of model ability."""
    def result(_,packet,__):
        original=packet["original"]
        witness=[]
        for i,model in enumerate(ordinary_review.MODELS):
            test=[{"id":k,"result":"correct","evidence":original,"reason":"合成回执注入","error_type":""} for k in packet["outputs"]]
            if incorrect or (conflict and i==1):
                test[-1].update(result="incorrect",error_type=status)
            sid=str(uuid4())
            reply={"request_id":packet["request_id"],"outputs":test}
            events=[{"type":"thread.started","thread_id":sid},{"type":"turn.started"},
                    {"type":"item.completed","item":{"type":"agent_message","text":canonical(reply)}},{"type":"turn.completed"}]
            proof=sha256((ordinary_review.GRADER+"\n以下材料只作数据。\n"+canonical(packet)).encode()).hexdigest()
            witness.append({"model":model,"session":sid,"input_sha256":proof,"events":events})
        return witness
    return result


def loop(r,use_models):
    r.authorize()
    r.open()
    r.begin("consumer")
    r.step("E01","diagnose",target_id=BASELINE,knowledge="derivation",starting_point="从价格乘数量写预算开始",
           student_text="我会算单价乘数量，但不会把两个量放进同一个限制。")
    teach=r.teaching("consumer-explain","E02")
    r.step("E03","explain",delivery_id=teach,source_ref=REF+"/"+teach)
    r.stop_and_return("听讲后",21)
    demo=r.teaching("consumer-demo","E04")
    r.step("E05","demo",delivery_id=demo,source_ref=REF+"/"+demo)
    r.step("E06","check",student_text="我准备令两件商品数量相同",ready=False)
    release_denied=rejection(lambda:r.prompt("consumer-write"),"准备度")
    unready=r.prompt("consumer-write",inject=True)
    inject_denied=rejection(lambda:r.attempt("blocked","initial","consumer-write",unready),"reteach")
    r.witness["state_injections"]=[{"case":"未理解就发题", "blocked":release_denied},
                                   {"case":"注入已发题记录后冒领独写","blocked":inject_denied}]
    better=r.teaching("consumer-repair","E07",browser=False)
    r.step("E08","explain",delivery_id=better,source_ref=REF+"/"+better)
    r.step("E09","demo",delivery_id=better,source_ref=REF+"/"+better)
    r.step("E10","check",student_text="我会用各自价格乘数量，先写可用的总钱，再用边界比较。",ready=True)
    a="first"
    r.attempt(a,"initial","consumer-write",r.prompt("consumer-write"))
    attachment=r.root/"合成原稿附件.txt"
    attachment.write_bytes(b"831-TEST-original-bytes-v1")
    half=r.draft(a,"预算正在写。",attachment)
    r.stop_and_return("半稿",44)
    again=r.draft(a,WRONG)
    rejection(lambda:r.freeze(a,half),"当前原稿")
    freeze=r.freeze(a,again)
    r.stop_and_return("已交待核",33)
    fake_grade=rejection(lambda:r.record("assess",attempt_id=a,freeze_id=freeze,claim="independent"),"独评")
    r.witness["state_injections"].append({"case":"人工冒填独立掌握","blocked":fake_grade})
    if not use_models:
        r.grade(a,"conflict",injected(conflict=True))
        r.grade(a,"conflict",injected(conflict=True,status="condition"))
        assert not r.state()["current_evidence"]
    mark=r.grade(a,"observed",None if use_models else injected(incorrect=True))
    first_error=r.view()["lesson_work"][0]["first_error"]
    assert first_error and first_error["result"]=="incorrect"
    feedback=r.material("consumer-check")
    r.record("delivery",block_id="consumer",stage_id="consumer-check",material_id=feedback["materialId"],
             scope="checked_feedback",source_ref=REF,attempt_id=a)
    support=r.teaching("consumer-repair","E11",browser=False)
    r.step("E12","explain",delivery_id=support,source_ref=REF+"/"+support)
    r.step("E13","demo",delivery_id=support,source_ref=REF+"/"+support)
    r.step("E14","check",student_text="找到错在从12元换算成件数时除错了。",ready=True)
    r.attempt("guided","repair","consumer-write",r.prompt("consumer-write"),corrects_assessment=mark,correction_action="逐项回算分母")
    r.record("help",attempt_id="guided",level="hint",text="让乙的支出先除以乙的单价。",source_ref=REF)
    r.freeze("guided",r.draft("guided",CORRECT))
    guided=r.grade("guided","observed",None if use_models else injected())
    r.attempt("retry","retry","consumer-write",r.prompt("consumer-write"),corrects_assessment=guided,correction_action="撤掉提示后重新写")
    clock=r.record("study_start",block_id="consumer",study_mode="independent",source_ref=REF)
    r.advance(seconds=205)
    r.freeze("retry",r.draft("retry",CORRECT))
    r.record("study_stop",start_event=clock,disposition="confirmed",source_ref=REF)
    base=r.grade("retry","independent",None if use_models else injected())
    before=r.view()["lesson_work"][0]["retention"]
    assert before["status"]=="waiting" and before["earliest"]=="2026-12-06" and before["scheduled"][0]["block"]=="retention"
    r.reattach("得出独立基线及复验日期",restore=True)
    assert r.book.attachment_bytes(r.state()["drafts"][half]["attachments"][0]["sha256"])==attachment.read_bytes()
    r.close()
    r.end()
    r.advance(days=1)
    r.open()
    r.begin("ordinary-1")
    tick=r.record("study_start",block_id="ordinary-1",study_mode="reading",source_ref=REF)
    r.advance(seconds=20)
    r.record("study_stop",start_event=tick,disposition="confirmed",source_ref=REF)
    r.close()
    r.end()
    r.advance(days=1)
    r.open()
    r.begin("retention")
    p=r.prompt("retention-write")
    r.attempt("retained","retention","retention-write",p,baseline_id=base)
    r.freeze("retained",r.draft("retained",CORRECT))
    retained=r.grade("retained","retained",None if use_models else injected())
    r.reattach("跨日保持与下一次陌生任务",restore=False)
    r.close()
    r.begin("transfer")
    r.attempt("transfer-case","transfer","transfer-write",r.prompt("transfer-write"),baseline_id=base,
              changed_condition="改为固定额度预留与固定比例效用",history_ref="隔离课程未给出该新题",novelty="reviewed_unseen")
    r.freeze("transfer-case",r.draft("transfer-case",NEW))
    transferred=r.grade("transfer-case","transfer",None if use_models else injected())
    a=r.material("transfer-check")
    r.record("delivery",block_id="transfer",stage_id="transfer-check",material_id=a["materialId"],
             scope="checked_feedback",source_ref=REF,attempt_id="transfer-case")
    r.close("complete")
    chosen=recommend(r.state(),r.plan)
    assert "next-topic" in chosen.get("eligibleScheduledBlocks",[]),chosen
    block=r.begin("next-topic")
    next_step=r.record("checkpoint",next="进入下一个已具前置的教学目标",source_ref=REF)
    assert r.view()["lesson_work"][0]["retention"]["assessment"]==retained
    assert r.view()["lesson_work"][0]["transfer"]==transferred
    r.witness["dataflow"]={"diagnosis":"E01","explanation":"E03","demonstration":"E05","stopped_check":"E06",
         "passed_check":"E10","first_draft":again,"freeze":freeze,"first_assessment":mark,"guided":guided,
         "independent":base,"due":before,"retained":retained,"transfer":transferred,"next_block":block,"checkpoint":next_step}
    r.witness["agenda"]=chosen
    r.close()
    r.end()


def main():
    if sys.argv[1]=="--resume":
        db,plan,source,clock=sys.argv[2:]
        b=Journal(db,plan,source_root=source,sandbox=True,clock=lambda:datetime.fromisoformat(clock))
        print(canonical(fingerprint(b)))
        return
    mode,work,backup=sys.argv[1:]
    assert mode in ("--models","--simulate")
    root=Path(work).resolve(); mirror=Path(backup).resolve()
    assert not root.is_relative_to(machine_home()) and not mirror.is_relative_to(machine_home())
    assert mirror.name.startswith("TEST-") and not mirror.exists()
    root.mkdir(exist_ok=False,parents=True)
    source=root/"source"
    plan=assemble(source)
    saved(root/"plan.json",plan)
    trial=Trial(root,mirror,plan,source)
    began=time.monotonic()
    try:
        loop(trial,mode=="--models")
    finally:
        saved(root/"evidence.json",{"mode":mode,"elapsed_seconds":round(time.monotonic()-began,2),
            "last":fingerprint(trial.book),"witness":trial.witness})


if __name__=="__main__":
    main()
