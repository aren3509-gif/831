"""从本演练当次学生/投递实物和原 R5 时钟生成观察参数。"""
from contextlib import closing
from datetime import datetime, timezone
import json

from 受控收件 import connection
from 隔离 import RUNTIME,encoded,git,need,read,sha,sha_file
from 闸门启动 import module

REGISTRY='方案/课堂执行/已审课堂活动登记R5.json'
CONFIG='方案/30天任务配置.json'
APPROVAL='方案/课堂执行/R5当前升级准入.json'
PHASES={'授课':'work','作答':'work','交流':'work','核答':'work','短休':'rest','等待':'model-wait'}
LEAVE='[测试]我现在离开课堂办理无关事务'
RETURN='[测试]我已返回课堂'


def student_fact(con, event_id):
    row=con.execute('SELECT s.id,s.at,s.body,l.label FROM student s LEFT JOIN student_label l ON l.id=s.id '
                    'WHERE s.id=?',(event_id,)).fetchone()
    need(row and (row[3]=='[测试]' or row[2].startswith('[测试]'.encode())), '缺本次标为测试的学生原件')
    return dict(kind='student',id=row[0],atUTC=row[1],text=row[2].decode(),sha256=sha(row[2]))


def boundary(con, root, day, source, read_origins):
    if set(source)=={'student'}:
        return student_fact(con,source['student'])
    need(set(source)=={'release'} and type(source['release']) is int and source['release']>0,'观察须指定实存学生号或放行号')
    n=source['release']
    sess=read(root/f'发送闸门/会话/第{day:02d}天.json')
    gate=module(root/'发送闸门.py','clock_input_gate')
    from 受控收件 import confirmed_range
    try:
        proofs=gate.existing_delivery_receipts(sess)
        start=sess['segments'][-1]['开始前放行数']
        need(start<n<=len(proofs),'该条不属于本次开课段')
        actual=confirmed_range(con,root,sess,start,proofs,read_origins)
    except (gate.GateError,gate.evidence.EvidenceError) as exc:
        raise ValueError(str(exc)) from exc
    _,at,receipt,_=next(row for row in actual if row[0]==n)
    return dict(kind='delivery',id=receipt['messageId'],release=n,atUTC=at,sha256=receipt['payloadSHA256'],
                messageType=sess['releases'][n-1]['类型'])


def by_original_hash(root,name,expected,current):
    if sha(current)==expected:
        return current
    for commit in git(root,'log','--format=%H','--',name).splitlines():
        content=git(root,'show',commit+':'+name,check=False,bytes_out=True)
        if content and sha(content)==expected:
            return content
    raise ValueError('无法从本检出回读原已登记字节：'+name)


def observed_schedule(config_bytes,reg,approved,approved_registry_bytes,original_config_bytes):
    config_sha=sha(config_bytes)
    need(approved.get(CONFIG)==config_sha==reg['sourceConfigSHA256'] and
         approved.get(REGISTRY)==sha(approved_registry_bytes),'原准入、登记与现行排程未绑定相同来源')
    days=json.loads(config_bytes)['days']
    old=json.loads(original_config_bytes)['days']
    day_numbers=[d['day'] for d in days]
    need(old and days[:len(old)]==old and day_numbers==list(range(1,len(days)+1)) and
         all(type(n) is int for n in day_numbers),'原封存排程序列有截断、改写或日号不连续')
    total=sum(d['capacityMinutes'] for d in days)
    activities=[(d['day'],a['id'],a['minutes']) for d in days for a in d['activities']]
    need(all(d['capacityMinutes']==300 and abs(sum(d[k] for k in ('fixedMinutes','openingMinutes',
         'necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes'))-d['capacityMinutes'])<1e-5
         for d in days),'各日占用额度与分项预算不同')
    for registry in (reg,json.loads(approved_registry_bytes)):
        need(registry['sourceConfigSHA256']==config_sha and registry['budget']['totalOccupied']==total and
             [(a['day'],a['activityId'],a['minutes']) for a in registry['activities']]==activities and
             {a['day'] for a in registry['activities']}==set(day_numbers) and
             {a['day'] for a in registry['dayBudgetSlots']}==set(day_numbers),
             '现行与已准入的登记须覆盖同一批活动日、费用日及总占用')
    return days


def continuation(run,root,original,rt,rt_sha,side,require_preflight):
    clock=rt['occupiedClock']
    policy=module(root/'方案/课堂执行/课程日接续可信接线.py','rehearsal_clock_opening')
    active=read(run/'流程状态.json').get('openingEvent',{})
    need(all(active.get(k)==original[k] for k in ('id','sha256','atUTC')),'开课事件不是本次计划已收原话')
    need(original['kind']=='student' and rt['day']==1 and clock.get('closed') is True and
         original['text'] in policy.OPENING_MESSAGES and
         datetime.fromisoformat(original['atUTC'])>datetime.fromisoformat(clock['lastObservedAtUTC']),
         '此次续段须有原封存之后的真实测试开课口令')
    closed=clock['closedSHA256']
    need(closed==sha(encoded({k:v for k,v in clock.items() if k!='closedSHA256'})), '原日时钟封存摘要不符')
    reg_bytes=(root/REGISTRY).read_bytes()
    reg=json.loads(reg_bytes)
    config_bytes=(root/CONFIG).read_bytes()
    config_sha=sha(config_bytes)
    authority=(root/APPROVAL).read_bytes()
    need(authority==git(root,'show','HEAD:'+APPROVAL,bytes_out=True),'当前准入尚未在本检出提交')
    approved=json.loads(authority)['approvedSourceHashes']
    registered=by_original_hash(root,REGISTRY,approved[REGISTRY],reg_bytes)
    original_config=by_original_hash(root,CONFIG,clock['sourceConfigSHA256'],config_bytes)
    days=observed_schedule(config_bytes,reg,approved,registered,original_config)
    pending=clock['closeEvidence']['pendingWork']
    need(isinstance(pending,list) and pending,'原日无待接续的封存项')
    preflight_file=root/'.git/831-gate-open.json'
    binding='preview'
    if preflight_file.is_file():
        from 输入核回 import recorded
        pre=read(preflight_file)
        req=pre['request']
        need(pre['original']==original['id'] and req['runtimeSHA256']==rt_sha and req['side']==side and
             req['day']==rt['day'] and req['words']==original['text'] and
             recorded(run,side,'preflight-open',req,original['id']),'缺同一原话、运行账和端别的实收前检')
        binding=sha(encoded(pre))
    need(not require_preflight or binding!='preview','真实原事务须有已读回的本次开课前检')
    key=sha(encoded([binding,original['id'],rt_sha]))
    # 预览和真实前检分键，早期查看不能前移后续原事务的开场时刻。
    with closing(connection(run/'时钟观察.sqlite3')) as clock_db,clock_db:
        clock_db.execute('CREATE TABLE IF NOT EXISTS opening(id TEXT PRIMARY KEY, runtime TEXT NOT NULL, at TEXT NOT NULL)')
        clock_db.execute('BEGIN IMMEDIATE')
        row=clock_db.execute('SELECT runtime,at FROM opening WHERE id=?',(key,)).fetchone()
        if row:
            need(row[0]==rt_sha,'此开场观察已绑定不同的运行账前像')
            at=row[1]
        else:
            at=datetime.now(timezone.utc).isoformat()
            need(datetime.fromisoformat(at)>=datetime.fromisoformat(original['atUTC']),'开场观察早于口令')
            clock_db.execute('INSERT INTO opening VALUES(?,?,?)',(key,rt_sha,at))
    review=dict(sourceUserMessage=original['text'],liveMessageRef=original['id'],userMessageAtUTC=original['atUTC'],
        sourceConfigSHA256=config_sha,previousClosedSHA256=closed,pendingWorkCarried=pending,
        actualContinuationOpeningEvidence=dict(scope='仓外测试开场观察',preflight=binding,atUTC=at,student=original,runtimeSHA256=rt_sha),
        remainingScheduleReview=dict(source=CONFIG,sourceSHA256=config_sha,pendingCount=len(pending),
            pendingSHA256=sha(encoded(pending)),subsequentDays=[d['day'] for d in days[1:]],
            subsequentCapacityMinutes=sum(d['capacityMinutes'] for d in days[1:])))
    need(sha_file(root/REGISTRY)==sha(reg_bytes) and sha_file(root/CONFIG)==config_sha and
         sha_file(root/APPROVAL)==sha(authority),'生成观察时原准入、登记或日程已变化')
    return dict(observed_at_utc=at,review=review)


def observe_input(run,root,request,side,read_origins):
    day,op,source=request['day'],request['operation'],request['source']
    need(type(day) is int and isinstance(source,dict) and op in
         ('clock-continue-day','clock-observe','clock-pause','clock-resume'),'不支持此演练时钟输入')
    raw=(root/RUNTIME).read_bytes()
    rt=json.loads(raw)
    rt_sha=sha(raw)
    clock=rt['occupiedClock']
    need(day==rt['day']==clock['day'],'观察与原 R5 时钟日号不同')
    opening=op=='clock-continue-day'
    with closing(connection(run/'收件.sqlite3',not opening)) as con:
        # 取开场 UTC 前固定最新口令。另一个学生进程取得写锁后才会记录其入库时刻。
        con.execute('BEGIN IMMEDIATE' if opening else 'BEGIN')
        fact=boundary(con,root,day,source,read_origins)
        if opening:
            latest=con.execute('SELECT id FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
            need(latest and latest[0]==fact['id'],'续段口令已不是最新实收学生事件')
            params=continuation(run,root,fact,rt,rt_sha,side,request.get('requirePreflight',False))
        phase='other'
        interval=request.get('interval')
        evidence=dict(scope='仅仓外演练区间终点',boundary=fact)
        if interval:
            need(op=='clock-observe' and interval in PHASES and fact.get('text')=='[测试]结束'+interval,
                 '区间结束须是实际对应的测试观察口令')
            start_rows=con.execute('SELECT id FROM student WHERE at=? AND body=?',
                                   (clock['lastObservedAtUTC'],('[测试]开始'+interval).encode())).fetchall()
            need(len(start_rows)==1,'原时钟上一观察点缺唯一的同类开始事件')
            evidence.update(interval=interval,start=student_fact(con,start_rows[0][0]))
            phase=PHASES[interval]
    if not opening:
        need(not clock.get('closed') and datetime.fromisoformat(fact['atUTC'])>=datetime.fromisoformat(clock['lastObservedAtUTC']),
             '观察边界早于原时钟或本日已关闭')
        params=dict(observed_at_utc=fact['atUTC'])
        if op=='clock-resume':
            need(clock.get('paused') and fact.get('text')==RETURN,'缺实际暂停以及明确返回测试原话')
            params.update(evidence=evidence)
        else:
            need(not clock.get('paused'),'须先按实际返回原话恢复时钟')
            params.update(observation_id='OBS:831-TEST:'+sha(encoded([day,op,source])),phase=phase)
            if op=='clock-pause':
                need(fact.get('text')==LEAVE,'缺明确离开课堂办无关事务的测试原话')
                params.update(user_message=dict(messageId=fact['id'],text=fact['text']),
                    review=dict(pausePurpose='user-left-class-for-unrelated-business',sourceMessageId=fact['id'],
                                quotedEvidence=LEAVE,actualSourceInspection=evidence))
            else:
                params.update(evidence=evidence)
    need(rt_sha==sha_file(root/RUNTIME),'生成时钟输入期间原运行账已改变')
    return dict(scope='仓外测试输入',day=day,operation=op,expectedRuntimeSHA256=rt_sha,
                source=fact,parameters=dict(clock_observation=params))
