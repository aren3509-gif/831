"""真实历史前置→临时根原封存→续课→B2写/冻/核答放行。

历史前置只用五原稿的真实补登transform；新B2收稿为明确TEST夹具，
不评对错、不写正式运行账，不授予真实学生任何学习事实。
"""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import shutil
import tempfile
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[4]
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
CFG = '方案/30天任务配置.json'
raw = (ROOT/RUN).read_bytes()
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

g=load('positive_gate','方案/课堂执行/课堂准入核验R5.py')
h=load('positive_history','方案/课堂执行/第1天历史原稿补登.py')
reg=json.loads((ROOT/REG).read_bytes())
original=json.loads((ROOT/'方案/系统维护/20261116-首周复核修订/证据原件/补登前正式运行账.json').read_bytes())
r=h.transform(g,reg,original)
assert r['currentStageId']=='R5-FIRST:B2#ROUND#GUIDED-WRITE'
assert len(r['frozenDrafts'])==5 and len(r['activeAttempts'])==5
assert all(a['writeClosed'] for a in r['activeAttempts'].values())
rt=g.recovery
with tempfile.TemporaryDirectory(prefix='831-real-history-continuation-') as tmp:
    root=Path(tmp)
    for name,data in ((RUN,json.dumps(r,ensure_ascii=False).encode()),(REG,(ROOT/REG).read_bytes()),(CFG,(ROOT/CFG).read_bytes())):
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    g.B=root
    _,_,hashes=g._r11_day_close_module.read_snapshot(root)
    # 使用原build得到close所需精确回执，conditional包装字段另核不活跃。
    receipt=g._r11_day_close_module.build(reg,r,hashes,g.__dict__)
    wrapped=g.read_r11_day_receipt()
    assert not wrapped['conditionalDepthPending'] and not wrapped['conditionalDepthActive'] and not wrapped['originalCheckActive']
    assert len(receipt['pendingCandidates'])==63
    ev=dict(actualEndEvidence='TEST副本引用最后可信原观察，不添分钟',dayReceipt=receipt,
        teacherReviewedAllPending=True,pendingReviewEvidence='TEST逐项原63欠项保留',pendingWork=receipt['pendingCandidates'],
        nextStart=dict(reference='STAGE:R5-FIRST:B2#ROUND#GUIDED-WRITE',label='第1天续：B2跟写',actualReason='用户已选甲'))
    closed=rt.close_occupied_day(r,r['occupiedClock']['lastObservedAtUTC'],'TEST:original-close','work',ev)
    assert closed['occupiedClock']['observations'][:-1]==r['occupiedClock']['observations']
    assert closed['occupiedClock']['pauseIntervals']==r['occupiedClock']['pauseIntervals']
    assert closed['occupiedClock']['occupiedMinutes']==r['occupiedClock']['occupiedMinutes']
    (root/RUN).write_text(json.dumps(closed,ensure_ascii=False))
    sealed_receipt=g.read_r11_day_receipt()
    assert sealed_receipt['alreadyClosed'] and len(sealed_receipt['pendingCandidates'])==63
    broken=copy.deepcopy(closed);broken['occupiedClock']['closedSHA256']='0'*64
    (root/RUN).write_text(json.dumps(broken,ensure_ascii=False))
    try:g.read_r11_day_receipt()
    except ValueError:pass
    else:raise AssertionError('封存指纹损坏未拒绝')
    (root/RUN).write_text(json.dumps(closed,ensure_ascii=False))
    # 这里的实时开场及以下B2提交全是TEST模拟，只有原前置为真实历史。
    start=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
    review=dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=closed['occupiedClock']['closedSHA256'],
        pendingWorkCarried=closed['occupiedClock']['closeEvidence']['pendingWork'],sourceUserMessage='开始今天的课',
        liveMessageRef='TEST只在临时根',actualContinuationOpeningEvidence='TEST actual opening',remainingScheduleReview='TEST原B2→B3→4—11')
    x=g.continue_occupied_course_day(reg,closed,start,review)
    (root/RUN).write_text(json.dumps(x,ensure_ascii=False))
    sid='R5-FIRST:B2#ROUND#GUIDED-WRITE'
    task=g.resolve_learning_task_event(reg,x,'GUIDED:R5-FIRST:B2#ROUND',stage_id=sid)
    mat=next(m for m in reg['materials'] if m['stageId']==sid and m['audience']=='student')
    req=dict(activityId=task['costOwner'],stageId=sid,materialId=mat['materialId'],audience='student',action='release')
    def gatecheck(registry,runtime,request):return g.check_request(registry,dict(runtime,upgradeFullyAdmitted=True),request)
    release_errors=gatecheck(reg,x,req)
    assert release_errors==[],release_errors
    x=g.start_trusted_learning_write(reg,x,task['taskId'],req,dict(sourceMessageId='TEST:prompt',
        actualSourceInspection='TEST真实已核原B2净题入口',observedStart=start),gate_check=gatecheck)
    end=(datetime.fromisoformat(start)+timedelta(minutes=1)).isoformat()
    x=rt.observe_occupied_time(x,end,'TEST:B2-WRITE-1','work','TEST模拟一分钟写作，不是真实学生用时')
    aid=x['activeAttempts'][sid]['attemptId'];version='TEST:B2-FINAL'
    cp=dict(activityId=task['costOwner'],stageId=sid,lastCorrectLine='TEST未核',helpLevel='none',
        unfinishedActions='',draftVersionId=version,actualSnapshotEvidence='TEST模拟最终稿')
    x=g.finish_trusted_learning_write(reg,x,task['taskId'],dict(attemptId=aid,observationId='TEST:B2-WRITE-1',
        actualNetMinutes=1,actualTimerEvidence='TEST一分钟占用链',actualWorkEvidence='TEST模拟写稿'),cp)
    text='TEST模拟最终提交（允许空白或错误，只验证冻结后核答路径，不评对错）。'
    msg=dict(messageId='TEST:B2-final-message',text=text)
    draft=dict(frozen=True,draftVersionId=version,actualDraft=text,submittedAsFinal=True,intent='final',studentMessage=msg,
        intentReview=dict(intent='final',sourceMessageId=msg['messageId'],quotedEvidence=text,
            reason='TEST模拟明确最终提交',completionBasis='completeResponseToAssignedSubmission'))
    draft['draftContentSHA256']=g.draft_content_sha256(draft)
    draft['submissionBinding']=dict(sourceMessageId=msg['messageId'],draftVersionId=version,
        draftContentSHA256=draft['draftContentSHA256'],actualSourceInspection='TEST模拟稿精确绑定')
    x=g.freeze_trusted_learning_draft(reg,x,task['taskId'],draft)
    answers=[m for m in reg['materials'] if m['stageId']==task['checkStageId'] and m['contentType']=='answer' and not m.get('conditionalRecoveryOnly')]
    check_errors={}
    for answer in answers:
        request=dict(activityId=task['costOwner'],stageId=task['checkStageId'],materialId=answer['materialId'],audience='student',action='release')
        check_errors[answer['materialId']]=gatecheck(reg,x,request)
    assert answers and not any(check_errors.values()),check_errors
    assert x['occupiedContinuationHistory']['1'][0]['clock']==closed['occupiedClock']
    assert x['ordinaryBudgetAllocations']==original['ordinaryBudgetAllocations']
    assert len(x['frozenDrafts'])==6 and not rt.check_clock(x,allow_overrun=True)
    assert not x.get('formalResults')
assert (ROOT/RUN).read_bytes()==raw
print(json.dumps(dict(passed=True,scope='临时根协议演练；历史前置真实，新B2写稿明确TEST夹具，不写正式学习事实',
    originalPending=68,afterFiveHistoricalDrafts=63,nextStage=sid,closedAttemptCount=5,
    originalCloseUsed=True,originalClockPreserved=True,continuationDay=1,B2StudentQuestionErrors=release_errors,
    B2WriteStartedAndFinished=True,B2TestFinalFrozen=True,B2FeedbackReleaseErrors=check_errors,
    brokenSealedFingerprintRejected=True,originalWalletUnchanged=True,formalRuntimeUnchanged=True),ensure_ascii=False,indent=2))
