"""第12轮补接线：当日总占用到300分钟（或差15分钟以内）后，用户明确说继续时登记续时。
在原运行锁内：先用原 clock-observe 记到此刻的总占用，再追加一条 userOvertimeGrants（当条用户原话、消息出处、续时分钟）。
只放宽“当日继续发课”的上限；300外占用仍照实记为超额，不改日计划容量和30日总量，不登记任何作答或学习结果。
用户原话、出处须是当前聊天实时收到的那一条；不得从记录、截图或旧口令代造。
用法：python3 -B 本文件 "用户原话" "消息出处" 续时分钟 "教师说明" """
import sys, json, hashlib, os, tempfile, importlib.util, uuid
from datetime import datetime, timezone
from pathlib import Path
B = Path(__file__).resolve().parents[2]


def mod(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


rec = mod('rec', B/'方案/课堂执行/补救槽运行R5-分轮增量.py')
RT = B/'方案/课堂执行/正式课堂运行证据R5.json'
text, ref, extra, note = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
assert text.strip() and ref.strip() and note.strip(), '须有用户原话、消息出处和教师说明'
assert 0 < extra <= 120, '单次续时须为正且不超过120分钟（再要继续须用户再说）'
h = rec.acquire_process_runtime_lock(RT)
try:
    raw = RT.read_bytes()
    rt = json.loads(raw.decode('utf-8-sig'))
    assert rt.get('formalStarted') is True and rt.get('timeBasis') == 'occupied-wall-clock-v1'
    assert not rt['occupiedClock'].get('paused'), '课堂处于暂停，先按原接线登记恢复'
    now = datetime.now(timezone.utc).isoformat()
    oid = 'OBS:' + uuid.uuid4().hex
    new = rec.observe_occupied_time(rt, now, oid, 'other', '用户续时决定：' + text)
    occ = new['occupiedClock']['occupiedMinutes']
    assert occ >= 285, f'当日总占用 {occ:.1f} 分，尚未到300附近，不用续时'
    grant = dict(grantId='GRANT:' + uuid.uuid4().hex, day=new['day'], grantedAtUTC=now, observationId=oid,
                 sourceUserMessage=text, liveMessageRef=ref, extraOccupiedMinutes=extra,
                 occupiedMinutesAtGrant=occ, teacherNote=note, wiring='mobile-user-overtime-grant-v1',
                 meaning='用户在当日300分钟后明确继续；照实记超时，不改计划容量')
    new.setdefault('userOvertimeGrants', []).append(grant)
    errs = rec.check_clock(new)
    assert not errs, errs
    data = (json.dumps(new, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    assert RT.read_bytes() == raw, '运行账在锁内变化'
    with tempfile.NamedTemporaryFile(dir=RT.parent, delete=False) as f:
        f.write(data); f.flush(); os.fsync(f.fileno()); tmp = f.name
    os.replace(tmp, RT)
    print(json.dumps(dict(ok=True, grant=grant['grantId'], occupiedMinutes=occ,
                          allowedUpTo=300 + rec.user_overtime_grant_minutes(new),
                          sha=hashlib.sha256(data).hexdigest()), ensure_ascii=False))
finally:
    rec.release_process_runtime_lock(h)
