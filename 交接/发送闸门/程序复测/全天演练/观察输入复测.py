"""7.2 公开观察入口与原 R5 参数的隔离定点实测。"""
from contextlib import closing,contextmanager
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from 隔离 import BASE,ADMISSION,BRANCH,RUNTIME,encoded,git,read,safe_env,sha,sha_file,store
from 演练 import Run
from 观测输入 import LEAVE,RETURN,PHASES,REGISTRY
from 闸门启动 import module
from 受控收件 import Service,connection


def command(program,*args,ok=0):
    done=subprocess.run([sys.executable,'-B',str(BASE/program),*map(str,args)],cwd=BASE,
                        env=safe_env(),capture_output=True,text=True,timeout=180)
    assert done.returncode==ok,(program,done.stderr,done.stdout[-1200:])
    return done.stdout.strip()


@contextmanager
def receiver(run):
    proc=subprocess.Popen([sys.executable,'-B',str(BASE/'受控收件.py'),'服务',str(run),'--端','GPT'],
                          stdout=subprocess.PIPE,text=True,env=safe_env())
    try:
        assert proc.stdout.readline().strip()==str(run/'受控进程.json')
        yield
    finally:
        proc.terminate(); proc.wait(15)


def student(run,words,key):
    return json.loads(command('受控收件.py','学生事件',run,'--文本',words,'--键',key))


def observe(run,day,operation,event,interval=None):
    args=['观察输入',run,'--日',day,'--操作',operation,'--学生事件',event['id']]
    if interval:
        args+=['--区间',interval]
    return json.loads(command('演练.py',*args))


def observed_delivery(run, root, api):
    day, number = 2, 1
    key = f'release:{day}:{number}'
    before = sha_file(root/RUNTIME)
    case = '仓外授时观察试验。'
    wire = dict(text=case + f'\n\n✅ 第{day}天·第{number}条',attachments=[])
    wire_sha = sha(encoded(wire))
    deadline = (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat()
    reservation = 'test-clock-observation-only'
    svc = Service(run,root,run/'origin.git','GPT',None,None)
    try:
        # 只给测试预约资格。提交、独立读回、落库、呈现和实际入库时刻走收件端原路径。
        with patch.object(svc,'provider_call',return_value=dict(verified=True,payloadSHA256=wire_sha,
                                                               reservationId=reservation,teachingDeadlineUTC=deadline)):
            svc.reserve(dict(approvedHead=git(root,'rev-parse','HEAD'),state=dict(runtimeSHA256=before),key=key,
                             wire=wire,intent=dict(type='答疑'),teachingDeadlineUTC=deadline))
        record = dict(day=day,M=number,类型='答疑',正文SHA256=sha(case.encode()),投递SHA256=wire_sha,
                      宿主预留=reservation,teachingDeadlineUTC=deadline)
        event = dict(kind='release',schema=1,key=key,body=case,record=record)
        head = svc.e.Ledger(root).append(event,None)
        ack = svc.deliver(dict(key=key,reservation=reservation,wire=wire,remoteHead=head,remoteRef=BRANCH,
                               eventSHA256=sha(encoded(event)),teachingDeadlineUTC=deadline))
    finally:
        svc.http.shutdown()

    with closing(connection(svc.db,True)) as con:
        row, = con.execute('SELECT at,receipt FROM delivery WHERE key=?',(key,)).fetchall()
        assert row[0]==ack['acceptedAtUTC'] and json.loads(row[1])==ack
    session_path = root/f'发送闸门/会话/第{day:02d}天.json'
    session = dict(day=day,segments=[{'开始前放行数':0}],releases=[record],投递回执=[ack])
    store(session_path,session)
    args = ('观察输入',run,'--日',day,'--操作','clock-observe','--放行号')
    result = json.loads(command('演练.py',*args,number))
    assert result==json.loads(command('演练.py',*args,number))
    assert result['source']==dict(kind='delivery',id=ack['messageId'],release=number,atUTC=row[0],sha256=wire_sha,messageType='答疑')
    args_for_r5 = result['parameters']['clock_observation']
    after = api.recovery.observe_occupied_time(read(root/RUNTIME),**args_for_r5)
    assert result['expectedRuntimeSHA256']==before==sha_file(root/RUNTIME)
    assert after['occupiedClock']['observations'][-1]['toUTC']==row[0]

    wrong_at = (datetime.fromisoformat(row[0]) + timedelta(microseconds=1)).isoformat()
    store(session_path,dict(session,投递回执=[dict(ack,acceptedAtUTC=wrong_at)]))
    try:
        rejected = subprocess.run([sys.executable,'-B',str(BASE/'演练.py'),*map(str,args),str(number)],
                                  cwd=BASE,env=safe_env(),capture_output=True,text=True,timeout=180)
        assert rejected.returncode==1 and '入库时刻、截止或核回凭据不符' in rejected.stderr,rejected.stderr
    finally:
        store(session_path,session)
    assert sha_file(root/RUNTIME)==before
    return dict(放行号=number,日志提交=head,消息号=ack['messageId'],实收UTC=row[0],截止UTC=deadline,信封SHA256=wire_sha,
                公开观察与原R5末点逐字一致=True,同一输入重取一致=True,伪造入库时刻被拒=True)


def main(source):
    original=sha_file(source/RUNTIME)
    run=Path(command('演练.py','新建',source,'--仅已提交'))
    root=run/'checkout'
    with receiver(run):
        plan=BASE/'流程计划样例.json'
        normal=json.loads(command('演练.py','执行',run,plan,ok=2))
        opening=read(run/'流程状态.json')['openingEvent']
        before=read(root/RUNTIME)
        take=observe(run,1,'clock-continue-day',opening)
        assert take==observe(run,1,'clock-continue-day',opening)
        params=take['parameters']['clock_observation']
        assert params['review']['actualContinuationOpeningEvidence']['preflight']=='preview'
        try:
            Run(run).execute('原事务',read(plan)['steps'][2],'GPT',1,opening['text'],dict(openingEvent=opening))
        except ValueError as exc:
            assert '真实原事务须有已读回的本次开课前检' in str(exc)
        else:
            raise AssertionError('提前预览替代了真实开课前检')
        assert take['source']['id']==opening['id'] and take['source']['atUTC']==opening['atUTC']
        api=module(root/ADMISSION,'clock_readonly_original')
        preview=api.continue_occupied_course_day(read(root/REGISTRY),before,**params)
        assert preview['occupiedClock']['startedAtUTC']==params['observed_at_utc']
        assert preview['occupiedContinuationHistory']['1'][-1]['clock']==before['occupiedClock']
        assert sha_file(root/RUNTIME)==original==take['expectedRuntimeSHA256']
        opening_result=dict(正常计划停点=normal['step'],正常入口状态=normal['status'],实收号=opening['id'],
            原话UTC=opening['atUTC'],实测开场观察UTC=params['observed_at_utc'],重取字节相同=True,
            原时钟封存SHA256=before['occupiedClock']['closedSHA256'],原未完项数=len(params['review']['pendingWorkCarried']),
            后续日数=len(params['review']['remainingScheduleReview']['subsequentDays']),
            原R5只读预演续段号=preview['occupiedClock']['continuationSession'],提前预览不能用于原事务=True,
            源运行账及正常副本字节相同=True)
    # 第二个独立检出只保存测试时钟状态。它没有开课授权或已授课身份。
    fixture=Path(command('演练.py','新建',source,'--仅已提交'))
    froot=fixture/'checkout'
    api=module(froot/ADMISSION,'clock_fixture_original')
    seed=datetime.now(timezone.utc).isoformat()
    clock=dict(day=2,startedAtUTC=seed,lastObservedAtUTC=seed,sequence=0,occupiedMinutes=0,
               overrunMinutes=0,observations=[],pauseIntervals=[],paused=False)
    store(froot/RUNTIME,dict(day=2,formalStarted=False,timeBasis='occupied-wall-clock-v1',occupiedClock=clock,
                             scope='仓外受控计时器组件，仅验证原 R5 各阶段的计时函数'))
    results=[]
    with receiver(fixture):
        def step(op,evt,interval=None):
            result=observe(fixture,2,op,evt,interval)
            params=result['parameters']['clock_observation']
            prev=read(froot/RUNTIME)
            assert result['expectedRuntimeSHA256']==sha_file(froot/RUNTIME)
            fn={'clock-observe':api.recovery.observe_occupied_time,'clock-pause':api.recovery.pause_occupied,
                'clock-resume':api.recovery.resume_occupied}[op]
            next_view=fn(prev,**params)
            assert next_view['formalStarted'] is False and not next_view.get('authorization')
            store(froot/RUNTIME,next_view)
            return next_view['occupiedClock']
        for stage in PHASES:
            start=student(fixture,'[测试]开始'+stage,'begin-'+stage)
            step('clock-observe',start)
            end=student(fixture,'[测试]结束'+stage,'end-'+stage)
            if stage=='授课':
                item=dict(operation='clock-observe',clockInput=dict(source=dict(student={'fromTestEvent':'id'}),interval=stage))
                prior=sha_file(froot/RUNTIME)
                report,_,error=Run(fixture).execute('原事务',item,'GPT',2,'',dict(studentEvent=end))
                assert report['exit'] and sha_file(froot/RUNTIME)==prior and '原可信事务拒绝' in error
                denied=error.strip().splitlines()[-1][:260]
            clock=step('clock-observe',end,stage)
            obs=clock['observations'][-1]
            assert obs['phase']==PHASES[stage] and obs['fromUTC']==start['atUTC'] and obs['toUTC']==end['atUTC']
            assert obs['elapsedMinutes']==(datetime.fromisoformat(end['atUTC'])-datetime.fromisoformat(start['atUTC'])).total_seconds()/60
            results.append(dict(区间=stage,原R5分类=obs['phase'],起=start['atUTC'],止=end['atUTC'],计入分钟=obs['elapsedMinutes']))
        leave=student(fixture,LEAVE,'leave')
        paused=step('clock-pause',leave)
        back=student(fixture,RETURN,'back')
        resumed=step('clock-resume',back)
        segment=resumed['pauseIntervals'][-1]
        assert paused['paused'] and not resumed['paused'] and segment['fromUTC']==leave['atUTC'] and segment['toUTC']==back['atUTC']
        assert paused['occupiedMinutes']==resumed['occupiedMinutes']
        delivered=observed_delivery(fixture,froot,api)
    assert sha_file(source/RUNTIME)==original
    result=dict(范围='仓外公开入口和R5纯函数；时钟测试用第2天独立夹具，完整日成功0',源提交=git(source,'rev-parse','HEAD'),
                运行账SHA256=original,开课输入=opening_result,独立测试时钟区间=results,实际原事务入口拒绝未准入夹具=denied,
                公开放行观察=delivered,
                中停=dict(原话号=leave['id'],返回号=back['id'],起=segment['fromUTC'],止=segment['toUTC'],
                         暂停与返回间新增占用分钟=resumed['occupiedMinutes']-paused['occupiedMinutes']),
                正常副本=str(run),计时夹具=str(fixture))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
