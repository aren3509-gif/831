"""手机端补接线：原系统无“普通讲解阶段完成”可信入口。本工具在原运行锁内：
先用原 clock-observe 记总占用，再把已真实讲完的 teach-demonstrate 阶段登记为完成（标注手工接线、证据指向课堂时序）。
不登记任何作答、正确或掌握。日结列为待用户确认的大改动（是否改为正式入口）。
用法：python3 -B 本文件 阶段ID "证据说明" """
import sys, json, hashlib, os, tempfile, importlib.util, uuid, copy
from datetime import datetime, timezone
from pathlib import Path
B = Path(__file__).resolve().parents[2]
def mod(n, p):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
rec = mod('rec', B/'方案/课堂执行/补救槽运行R5-分轮增量.py')
RT = B/'方案/课堂执行/正式课堂运行证据R5.json'
REG = json.loads((B/'方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
sid, ev = sys.argv[1], sys.argv[2]
stage = None
for a in REG['activities']:
    for s in a['stages']:
        if s['stageId'] == sid: stage = s
assert stage and stage['kind'] in ('teach-demonstrate','learning-task-feedback-framework','guided-feedback'), '只用于登记中的讲解或核答反馈阶段'
h = rec.acquire_process_runtime_lock(RT)
try:
    rt = json.loads(RT.read_text(encoding='utf-8-sig'))
    assert rt.get('formalStarted') is True
    assert sid not in rt.get('completedStages', {}), '已完成，不重复'
    now = datetime.now(timezone.utc).isoformat()
    oid = 'OBS:' + uuid.uuid4().hex
    new = rec.observe_occupied_time(rt, now, oid, 'work', '讲解阶段' + sid + '：' + ev)
    new.setdefault('completedStages', {})[sid] = dict(complete=True, formal=True, actualCompletionDay=new['day'],
        actualEvidence=dict(purpose='teach-demonstrate-delivered', evidence=ev, observationId=oid, observedAtUTC=now,
                            wiring='mobile-manual-teach-complete-v1', log='手机课堂记录/D1课堂时序.md'))
    if sid not in new.setdefault('startedStages', []): new['startedStages'].append(sid)
    errs = rec.check_clock(new)
    assert not errs, errs
    data = (json.dumps(new, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    with tempfile.NamedTemporaryFile(dir=RT.parent, delete=False) as f:
        f.write(data); f.flush(); os.fsync(f.fileno()); tmp = f.name
    os.replace(tmp, RT)
    print(json.dumps(dict(ok=True, stage=sid, occupiedMinutes=new['occupiedClock']['occupiedMinutes'],
                          sha=hashlib.sha256(data).hexdigest()), ensure_ascii=False))
finally:
    rec.release_process_runtime_lock(h)
