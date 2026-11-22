"""正常演练早停与中断读回组件复测。检查点用独立临时夹具，不签发准入、封存或审单。"""
import argparse
from contextlib import closing
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from datetime import datetime,timedelta,timezone

from 受控收件 import connection,student
from 演练 import Run,initialize,bind_event
from 输入核回 import decide,guard,OPEN,REQ
from 闸门启动 import module
from 隔离 import BASE,BRANCH,RUNTIME,encoded,git,read,safe_env,sha,sha_file,store


def checkpoint_fixture(run,kind,phase):
    root=run/'checkout'
    original='开始第1天' if kind=='前检' else '[测试]答疑须列举一项依据'
    opening=student(run,original,'component',label='[测试]') if kind=='前检' else student(run,original,'component')
    state={'openingEvent' if kind=='前检' else 'requirementEvent':opening}
    session_file=root/'发送闸门/会话/第01天.json'
    if kind=='新要求':
        store(session_file,dict(day=1,side='GPT',releases=[],scope='仓外核回夹具'))
    item=dict(words=original,types='答疑',必含=['依据'])
    before=dict(preflight=False,day=1,dirty=False,pending=False,releases=0,protected={RUNTIME:sha_file(root/RUNTIME)})
    previous=guard(root,kind,1)
    store(run/'组件前像.json',dict(before=before,previous=previous,state=state,item=item))
    def audit(op,payload,source):
        entry=dict(operation=op,ok=True,side='GPT',sourceId=source,payloadSHA256=sha(encoded(payload)),scope='中断判定夹具')
        with (run/'收件操作.jsonl').open('ab') as stream:
            stream.write(encoded(entry)+b'\n'); stream.flush(); os.fsync(stream.fileno())
    if kind=='前检':
        req=dict(day=1,side='GPT',words=original,runtimeSHA256=before['protected'][RUNTIME],briefCode='fixture',rulesVersion='fixture')
        audit('preflight-open',req,opening['id'])
        store(root/OPEN,dict(original=opening['id'],request=req))
    else:
        sess=read(session_file)
        scope=dict(类型=['答疑'],必含=['依据'],禁用=[],取代='')
        audit('verify-user-requirement',dict(day=1,words=original,scope=scope),opening['id'])
        store(session_file,dict(sess,待处置要求=opening['id']))
        if phase!='pending':
            prior=read(root/REQ)['items'] if (root/REQ).exists() else []
            record=dict(原话=original,宿主原话号=opening['id'],天=1,登记端='GPT',起始编号=1,前缀SHA256=sha(encoded(prior)),**scope)
            audit('register-requirement-event',record,'fixture-registration')
            store(root/REQ,dict(items=prior+[dict(record,宿主登记号='fixture-registration')]))
        if phase=='complete':
            store(session_file,sess)
    os._exit(73)  # 命令已有持久结果，驱动尚未保存 next。


def clock_writer(run,ready):
    ready.set()
    student(run,'[测试]等待锁后才入库','queued')



def timeline_component(source):
    run=Run(initialize(source,False))
    gate=module(run.root/'发送闸门.py','timeline_component_gate')
    database=run.path/'收件.sqlite3'
    day=299  # 纯时序夹具，不对应任何正式课程日。
    words='仓外时序样例'
    opening=student(run.path,words,'timeline-opening',label='[测试]')
    instant=datetime.now(timezone.utc)
    at=instant.isoformat()
    key=f'release:{day}:1'
    body='[测试]时序组件接手报告样例'
    wire=dict(text=body,attachments=[])
    record=dict(day=day,M=1,类型='接手报告',端='GPT',at=(instant-timedelta(hours=1)).isoformat(),宿主开课事件='component-segment',
                宿主预留='component-reservation',正文SHA256=sha(body.encode()),投递SHA256=sha(encoded(wire)))
    event=dict(schema=1,kind='release',key=key,body=body,record=record)
    commit=gate.evidence.Ledger(run.root).append(event,None)
    identity=dict(side='GPT',key=key,reservation=record['宿主预留'],eventSHA256=sha(encoded(event)),
                  payloadSHA256=record['投递SHA256'],releaseCommit=commit,remoteRef=BRANCH)
    ack=dict(messageId='component-message',payloadSHA256=record['投递SHA256'])
    with closing(connection(database)) as con,con:
        con.execute('INSERT INTO delivery VALUES(?,?,?,?,?)',(key,encoded(identity),encoded(wire),at,encoded(ack)))
    segment=dict(原话=words,开始前放行数=0,宿主开课事件=record['宿主开课事件'])
    session=dict(day=day,releases=[record],segments=[segment],投递回执=[ack],scope='299日时序夹具')
    sess=run.root/f'发送闸门/会话/第{day}天.json'
    store(sess,session)
    path=f'手机课堂记录/D{day}课堂时序.md'
    observed=[dict(opening,priorRelease=0,openingSegment=1)]
    def write(events):
        r,out,error=run.call('时序组件',BASE/'课堂时序.py',run.path,day,path,data=encoded(events))
        assert r['exit']==0,error
        return json.loads(out)['added']
    assert write(observed)==2 and write(observed)==0
    written=(run.root/path).read_text()
    received=instant.astimezone(timezone(timedelta(hours=8))).strftime('%H:%M')
    assert f'{received} 受控教师接手报告' in written and f'第{day}天·开课1' in written
    checkpoint=dict(done=[dict(step='后检',command=dict(before=dict(day=day,releases=0)))])
    store(run.path/'流程状态.json',checkpoint)
    shot=f'手机课堂记录/D{day}-时序夹具原件.txt'
    (run.root/shot).write_text('仓外接管来源样例')
    session.update(投递回执=[],接管回执=[dict(record=1,截图=shot,sha256=sha_file(run.root/shot),
                      宿主回执=dict(ack,recoveredAt=datetime.now(timezone.utc).isoformat()))])
    store(sess,session)
    assert write([])==0 and (run.root/path).read_text()==written
    assert not list((run.root/path).parent.glob('tmp*'))
    return dict(样例课程日=day,首写行数=2,重复写新增=0,时间取收件库=True,开课原话定位=True,旧后检与接管原提交核回=True)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('source',type=Path)
    p.add_argument('--隔离领权基准',type=Path); args=p.parse_args()
    source=args.source.resolve()
    plan=read(BASE/'流程计划样例.json')
    original=sha_file(source/RUNTIME)
    run=Run(initialize(source,False))
    first=run.flow(plan); second=run.flow(plan)
    assert first['next']==second['next']==0 and first['step']==second['step']=='领权'
    verify=subprocess.run([sys.executable,'-I','-B','手机仓库核验.py','.'],cwd=run.root,
                          env=safe_env(),capture_output=True,text=True,timeout=120)
    diagnosis=verify.stderr.splitlines()[-1] if verify.returncode and verify.stderr else '仓库字节核验通过'
    state=read(run.path/'流程状态.json')
    e=state['openingEvent']
    with closing(connection(run.path/'收件.sqlite3',True)) as con:
        rows=con.execute('SELECT student.id,at,body,label FROM student JOIN student_label USING(id)').fetchall()
    assert rows==[(e['id'],e['atUTC'],plan['openingWords'].encode(),'[测试]')]
    assert bind_event({'fromTestEvent':'text'},e)==plan['openingWords'] and e['sha256']==sha(rows[0][2])
    processes=multiprocessing.get_context('spawn')
    ready=processes.Event()
    with closing(connection(run.path/'收件.sqlite3')) as con:
        con.execute('BEGIN IMMEDIATE')
        writer=processes.Process(target=clock_writer,args=(run.path,ready));writer.start()
        assert ready.wait(5); time.sleep(.15)
        cutoff=datetime.now(timezone.utc); con.commit()
    writer.join(10); assert writer.exitcode==0
    with closing(connection(run.path/'收件.sqlite3',True)) as con:
        at=con.execute('SELECT at FROM student WHERE id=?',('test-student-queued',)).fetchone()[0]
    assert datetime.fromisoformat(at)>=cutoff
    outcomes=[]
    for kind,phase,decision in [('前检','complete','done'),('新要求','pending','retry'),('新要求','registered','retry'),('新要求','complete','done')]:
        with tempfile.TemporaryDirectory() as temp:
            work=Path(temp); root=work/'checkout'; git(work,'init','--quiet',str(root))
            f=root/RUNTIME; f.parent.mkdir(parents=True); store(f,{'day':1})
            (root/'发送闸门.py').write_text('def runtime():\n    return {"day":1}\n')
            git(root,'add','.'); git(root,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','--quiet','-m','输入核回专用空夹具')
            child=multiprocessing.Process(target=checkpoint_fixture,args=(work,kind,phase));child.start();child.join(10)
            assert child.exitcode==73
            saved=read(work/'组件前像.json'); before=saved['before']; item=saved['item']; old=saved['previous']
            after=dict(before,preflight=kind=='前检',dirty=kind=='新要求')
            def inspect():
                return decide(work,kind,before,after,old,guard(root,kind,1),saved['state'],item,1,'GPT',item['words'])
            assert inspect()==decision
            (root/'额外改动.txt').write_text('夹具的独立改动')
            try: inspect()
            except ValueError as exc: assert '以外' in str(exc)
            else: raise AssertionError('不相关改动没有保留待核')
            outcomes.append(dict(步骤=kind,停点=phase,子进程退出码=child.exitcode,核回=decision,混入其他改动='待核回'))
    assert sha_file(source/RUNTIME)==original and sha_file(run.root/RUNTIME)==original
    result=dict(正常入口=dict(源提交=git(source,'rev-parse','HEAD'),运行账SHA256=original,实际停点=first['step'],
                                       真实入口退出码=first['evidence']['command']['exit'],仓库字节复核=diagnosis,
                                       重试开课原话行数=len(rows),模拟标签=rows[0][3],原话=plan['openingWords'],原话SHA256=e['sha256'],
                                       收据时间晚于排队结束=True,完整一天=0),中断核回组件=outcomes,时序组件合成回执=timeline_component(source))
    if args.隔离领权基准:
        lock_run=Run(initialize(args.隔离领权基准,True))
        report,out,err=lock_run.sync('领权','start','--actor','GPT','--takeover','[测试]只接手本地裸远端的历史演练副本')
        assert report['exit']==0,err or out
        lock_run.confirm('领权',{},report,out,{})
        before,after=report['before'],report['after']
        assert before['head']!=after['head'] and before['protected']==after['protected']
        result['历史隔离基准领权']=dict(基准提交=before['head'],实际本地远端提交=after['main'],文件=git(lock_run.root,
            'diff','--name-only','-z',before['head'],after['head'],bytes_out=True).decode().strip('\0').split('\0'),
            只读回同一锁提交=True)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
