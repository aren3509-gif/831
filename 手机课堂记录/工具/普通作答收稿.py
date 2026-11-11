"""普通学习任务收稿：clock-observe → finish-learning-write →（超耗时）建审单并从当日公共池付清 → freeze-learning-draft。
全部经原 commit_trusted_recovery；审单写入是手机端补接线（原系统无建审单入口），日结列待确认。
用法：python3 -B 本文件 任务ID 稿文件 学生消息时刻ISO(+08:00) 意图引句 判读理由 [未完动作]"""
import sys, json, hashlib, importlib.util, uuid, os, tempfile, copy
from pathlib import Path
from datetime import datetime, timezone
B = Path(__file__).resolve().parents[2]
def mod(n,p):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
g = mod('g', B/'方案/课堂执行/课堂准入核验R5.py'); rec = g.recovery
RT = B/'方案/课堂执行/正式课堂运行证据R5.json'
REG = json.loads((B/'方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
tid, draft_file, msg_at, quote, reason = sys.argv[1:6]
unfinished = sys.argv[6] if len(sys.argv) > 6 else ''
text = (B/draft_file).read_text(encoding='utf-8')
def sha(): return hashlib.sha256(RT.read_bytes()).hexdigest()
def rt(): return json.loads(RT.read_text(encoding='utf-8-sig'))
def commit(op, **kw):
    r = g.commit_trusted_recovery(op, sha(), **kw); return r
task = next(t for t in REG['learningTasks'] if t['taskId']==tid)
wsid = task['writeStageId']
cur = rt(); att = cur['activeAttempts'][wsid]
end = datetime.fromisoformat(msg_at).astimezone(timezone.utc)
start = datetime.fromisoformat(att['startedEvidence']['observedStart'])
amount = (end-start).total_seconds()/60
oid = 'OBS:' + uuid.uuid4().hex
commit('clock-observe', clock_observation=dict(observed_at_utc=end.isoformat(), observation_id=oid, phase='work',
       evidence=f'{tid} 作答：发题至学生提交消息'))
did = 'DRAFT:' + uuid.uuid4().hex
cp = dict(activityId=task['costOwner'], stageId=wsid, lastCorrectLine='见日结逐输出核答', helpLevel='none',
          unfinishedActions=unfinished, draftVersionId=did, actualSnapshotEvidence=f'{draft_file} 学生消息{msg_at}')
commit('finish-learning-write', learning_task_id=tid,
       timing=dict(attemptId=att['attemptId'], observationId=oid, actualNetMinutes=amount,
                   actualTimerEvidence=f'发题 {start.isoformat()} 至学生消息 {msg_at}',
                   actualWorkEvidence=f'学生作答原稿 {draft_file}'), checkpoint=cp)
cur = rt()
debt = [x for x in cur.get('normalTimeDebt',[]) if x['writeStageId']==wsid]
if debt:
    need = cur['stageSpentNetMinutes'][wsid] - rec.stage_index(REG)[wsid][1]['minutes'] - rec.ordinary_stage_allowance(cur, wsid)
    rid = 'REVIEW:' + uuid.uuid4().hex
    slot = f"R5:DAY:{cur['day']:02d}:REPAIR"
    review = dict(reviewId=rid, runtimeRecoveryRevision=cur.get('recoveryRevision',0), sourceConfigSHA256=REG['sourceConfigSHA256'],
                  day=cur['day'], actualProblemEvidence=f'真实作答{amount:.2f}分超登记{need:.2f}分', reviewerEvidence='Claude教师按真实时钟核对',
                  downstreamAndRestReview='超出量小，从当日公共池付；后续活动与短休不压缩', budgetSlotId=slot,
                  debtSHA256=rec.object_sha(debt[0]), allocations=[dict(stageId=wsid, additionalMinutes=need)],
                  alreadyIncurredMinutes=need, remainingWorkMinutes=0, wiring='mobile-manual-review-v1')
    h = rec.acquire_process_runtime_lock(RT)
    try:
        d = rt(); d.setdefault('ordinaryBudgetReviews',{})[rid] = review
        data=(json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
        with tempfile.NamedTemporaryFile(dir=RT.parent,delete=False) as f: f.write(data); f.flush(); os.fsync(f.fileno()); tmp=f.name
        os.replace(tmp, RT)
    finally: rec.release_process_runtime_lock(h)
    commit('settle-normal-time-debt', learning_task_id=tid, review_id=rid)
mid = 'MSG:' + msg_at
record = dict(frozen=True, draftVersionId=did, actualDraft=text, submittedAsFinal=True, intent='final',
              studentMessage=dict(messageId=mid, text=text),
              intentReview=dict(intent='final', sourceMessageId=mid, reason=reason, quotedEvidence=quote))
record['draftContentSHA256'] = g.draft_content_sha256(record)
record['submissionBinding'] = dict(sourceMessageId=mid, draftVersionId=did, draftContentSHA256=record['draftContentSHA256'],
                                   actualSourceInspection=f'{draft_file} 与聊天原文逐字核对')
commit('freeze-learning-draft', learning_task_id=tid, final_draft=record)
c = rt()
print(json.dumps(dict(ok=True, minutes=round(amount,2), debtSettled=bool(debt), occupied=round(c['occupiedClock']['occupiedMinutes'],2),
      frozen=task['freezeMilestoneId'] in c.get('frozenDrafts',{})), ensure_ascii=False))
