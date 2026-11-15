"""隔离副本场景核验；不写正式运行账，不代表用户已开第1天续。"""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import tempfile

ROOT = Path(__file__).resolve().parents[4]
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
MODULE = '方案/课堂执行/课程日接续可信接线.py'
spec = importlib.util.spec_from_file_location('test_continuation_gate', ROOT/'方案/课堂执行/课堂准入核验R5.py')
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
rt = g.recovery
original_raw = (ROOT/RUN).read_bytes()
source = json.loads(original_raw)
reg = json.loads((ROOT/REG).read_bytes())
checks = []

def passed(label): checks.append(label)
def rejects(label, fn):
    try: fn()
    except ValueError: passed(label)
    else: raise AssertionError('未拒绝：'+label)

# 合成已封存副本；只验证运行协议，历史5稿由另一独立验收覆盖。
r = copy.deepcopy(source)
r['activeAttempts'] = {}
work = [dict(id='STAGE:R5-FIRST:B2#ROUND#GUIDED-WRITE', kind='unconfirmed-stage',
             reference='R5-FIRST:B2#ROUND#GUIDED-WRITE', reason='TEST only')]
clock = r['occupiedClock']
clock['closed'] = True
clock['closeEvidence'] = dict(pendingWork=work)
clock['closedSHA256'] = rt.object_sha({k:v for k,v in clock.items() if k != 'closedSHA256'})
review = dict(sourceConfigSHA256=reg['sourceConfigSHA256'], previousClosedSHA256=clock['closedSHA256'],
              pendingWorkCarried=work, actualContinuationOpeningEvidence='TEST 当前口令后的真实开场',
              remainingScheduleReview='TEST B2→B3→4—11，未改后日', sourceUserMessage='开始今天的课', liveMessageRef='TEST only')
obs = dict(observed_at_utc='2026-11-16T00:00:00+00:00', review=review)
x = g.continue_occupied_course_day(reg, r, **obs)
assert x['day'] == 1 and x['occupiedClock']['occupiedMinutes'] == 0
assert x['daySpentNetMinutes'] == r['daySpentNetMinutes']
assert x['daySpentOccupiedMinutes'] == r['daySpentOccupiedMinutes']
assert x['occupiedContinuationHistory']['1'][0]['clock'] == r['occupiedClock']
assert x['pendingWorkFromPreviousDay'] == work
for key in ('ordinaryBudgetAllocations','budgetSlotSpentNetMinutes','continuationSlotReservations',
            'completedStages','frozenDrafts','assessments','stageSpentNetMinutes','stageTimingEvidence'):
    assert x.get(key) == r.get(key), key
assert not rt.check_clock(x)
passed('同课程日新时段0分；原封存、净账、核答和钱包不变')
assert rt.user_overtime_grant_minutes(x) == 0
passed('原第1天续时不扩张续课300分钟上限')
y = rt.observe_occupied_time(x, '2026-11-16T00:10:00+00:00', 'TEST:10', 'model-wait', 'TEST 等待计时')
assert y['occupiedClock']['occupiedMinutes'] == 10 and not rt.check_clock(y)
assert y['daySpentOccupiedMinutes']['1'] == r['daySpentOccupiedMinutes']['1'] + 10
assert rt.occupied_remaining_now(y, '2026-11-16T00:10:00+00:00') == 290
passed('等待计入续课时段，累计总占用保留旧335.5分')
z = rt.observe_occupied_time(y, '2026-11-16T05:00:00+00:00', 'TEST:300', 'work', 'TEST 实际300分')
assert rt.occupied_remaining_now(z, '2026-11-16T05:00:00+00:00') == 0
z_over = rt.observe_occupied_time(z, '2026-11-16T05:01:00+00:00', 'TEST:301', 'work', 'TEST 超时事实')
assert rt.check_clock(z_over) and not rt.check_clock(z_over, allow_overrun=True)
passed('300分余额归零，超额事实可存且禁止继续')
wrong = copy.deepcopy(x)
wrong['occupiedContinuationHistory']['1'][0]['clock']['occupiedMinutes'] = 0
assert rt.check_clock(wrong, allow_overrun=True)
passed('历史封存变动拒绝')
rejects('第1天仍欠项禁止原advance到2', lambda: rt.advance_occupied_day(reg,r,2,'2026-11-16T00:00:00+00:00',{}))
rejects('第2天口令不自动续课或换日', lambda: g.continue_occupied_course_day(reg,r,**dict(obs,review=dict(review,sourceUserMessage='开始第2天'))))
rejects('未完正文被删拒绝', lambda: g.continue_occupied_course_day(reg,r,**dict(obs,review=dict(review,pendingWorkCarried=[]))))
rejects('缺消息出处拒绝', lambda: g.continue_occupied_course_day(reg,r,**dict(obs,review=dict(review,liveMessageRef=''))))
unsealed = copy.deepcopy(source); unsealed['occupiedClock'].pop('closed', None)
rejects('未封存不能续课', lambda: g.continue_occupied_course_day(reg,unsealed,**obs))
rejects('第1天续不自动加第二续段', lambda: g.continue_occupied_course_day(reg,x,**obs))

# 全部核清的协议分支：这里只桩替原回执的学习内容判断，原advance和时钟核验仍实际执行。
# 实际学习核答绝不靠此测试授予。
saved_build = g._r11_day_close_module.build
try:
    g._r11_day_close_module.build = lambda *a, **k: {'pendingCandidates': []}
    full = copy.deepcopy(y)
    c = full['occupiedClock']; c['closed'] = True; c['closeEvidence'] = dict(pendingWork=[])
    c['closedSHA256'] = rt.object_sha({k:v for k,v in c.items() if k != 'closedSHA256'})
    day_review = dict(sourceConfigSHA256=reg['sourceConfigSHA256'],previousClosedSHA256=c['closedSHA256'],
                      pendingWorkCarried=[],actualNextDayOpeningEvidence='TEST day2 actual opening',remainingScheduleReview='TEST schedule')
    nxt = rt.advance_occupied_day(reg,full,2,'2026-11-17T00:00:00+00:00',day_review)
    assert nxt['day'] == 2 and nxt['occupiedClock']['occupiedMinutes'] == 0
    assert nxt['occupiedClockHistory']['1'] == c
    assert nxt['occupiedContinuationHistory'] == full['occupiedContinuationHistory']
    passed('全部核清且续段封存后原advance到2；两次封存均保留（核答判断使用明确桩）')
finally:
    g._r11_day_close_module.build = saved_build

# 可信事务锁/CAS实跑于临时根；准入仅在本隔离协议测试桩替，未绕正式准入。
with tempfile.TemporaryDirectory(prefix='831-continuation-test-') as tmp:
    root = Path(tmp)
    for name in (RUN, REG, MODULE): (root/name).parent.mkdir(parents=True, exist_ok=True)
    (root/RUN).write_text(json.dumps(r,ensure_ascii=False),encoding='utf-8')
    (root/REG).write_text(json.dumps(reg,ensure_ascii=False),encoding='utf-8')
    (root/MODULE).write_bytes((ROOT/MODULE).read_bytes())
    gate = root/'方案/课堂执行/R5当前升级准入.json'
    gate.write_text(json.dumps(dict(fullAdmission=True, approvedSourceHashes={MODULE: hashlib.sha256((root/MODULE).read_bytes()).hexdigest()})),encoding='utf-8')
    (root/'当前版本.json').write_text('{}',encoding='utf-8')
    old_root, old_inspect = g.B, g.inspect_current
    g.B, g.inspect_current = root, lambda: {'allowed': True}
    try:
        before = (root/RUN).read_bytes()
        rejects('旧SHA事务拒绝且不写入', lambda: g.commit_trusted_recovery('clock-continue-day','0'*64,clock_observation=obs))
        assert (root/RUN).read_bytes() == before
        actual = g.commit_trusted_recovery('clock-continue-day', hashlib.sha256(before).hexdigest(),clock_observation=obs)
        assert actual['runtime']['day'] == 1 and actual['runtime']['occupiedClock']['continuationSession'] == 1
        assert actual['runtime']['occupiedContinuationHistory']['1'][0]['clock'] == r['occupiedClock']
        passed('新可信事务在临时根经原锁/CAS原子写入；原课程日和封存保真')
    finally:
        g.B, g.inspect_current = old_root, old_inspect
assert (ROOT/RUN).read_bytes() == original_raw
passed('正式运行文件字节未改变')
print(json.dumps(dict(passed=True, scope='隔离副本协议测试，不代表真实开课/核答',checks=checks),ensure_ascii=False,indent=2))
