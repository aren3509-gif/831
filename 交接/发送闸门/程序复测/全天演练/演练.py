#!/usr/bin/env python3
"""831 7.2仓外驱动。初建、探查前置、按受控输入执行或查看状态。"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

from 隔离 import prepare_runs,ADMISSION,BASE,BRANCH,MARKER,RUNS,RUNTIME,encoded,git,need,read,rel,safe_env,sandbox,sha_file,store
from 输入核回 import decide,guard
from 受控收件 import connection,confirmed_range,receiver_clock_input
from 闸门启动 import module
from 观测输入 import PHASES

SESSION = '发送闸门/会话/第%02d天.json'
KINDS={'领权','前检','原事务','后检','取','登记测试学生事件','核','新要求',
       '时序','普通保存演练','日结开始','普通保存','日报','日结检查','释放演练','释放'}


def protected(root):
    return {name:sha_file(root/name) for name in (RUNTIME,ADMISSION)}


def initialize(source, committed):
    source=source.resolve()
    before=protected(source)
    head=git(source,'rev-parse','HEAD')
    prepare_runs()
    out=Path(tempfile.mkdtemp(prefix='run-',dir=RUNS))
    root=out/'checkout'
    bare=out/'origin.git'
    git(out,'init','--bare','--initial-branch=main',str(bare))
    git(out,'clone','--no-local','--no-checkout','--quiet',str(source),str(root))
    git(root,'checkout','--detach',head)
    git(root,'remote','set-url','origin',str(bare))
    git(root,'config','user.name','831 7.2 Local Rehearsal')
    git(root,'config','user.email','rehearsal@example.invalid')
    git(root,'config','commit.gpgsign','false')
    git(root,'push','origin','HEAD:refs/heads/main')
    delta=[]
    if not committed:
        changes=git(source,'diff','--name-only','--no-renames','-z','HEAD',bytes_out=True)
        untracked=git(source,'ls-files','--others','--exclude-standard','-z',bytes_out=True)
        delta=sorted({n.decode() for n in (changes+untracked).split(b'\x00') if n})
        for name in delta:
            src, dst=rel(source,name),rel(root,name)
            need(not (source/name).is_symlink() and not (root/name).is_symlink(),'变更含符号链接：'+name)
            if src.is_file():
                dst.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(src,dst)
            elif not src.exists() and dst.is_file():
                dst.unlink()
    need(protected(source)==before and git(source,'rev-parse','HEAD')==head,'源仓在复制时发生变化')
    store(out/MARKER,dict(source=str(source),base=head,mode=('已提交' if committed else '工作树'),
                         copiedChanges=len(delta),protectedSource=before,protectedCopy=protected(root)))
    return out


class Run:
    def __init__(self,path):
        self.path,self.root,self.bare=sandbox(path)
        self.count=len(list((self.path/'证据').glob('*.命令.json')))
        self.commands=self.path/'证据'
        self.commands.mkdir(exist_ok=True)

    def capture(self):
        state=read(self.root/RUNTIME)
        day=state.get('day')
        sess_path=self.root/(SESSION%day) if type(day) is int and day>0 else None
        s=read(sess_path) if sess_path and sess_path.is_file() else {}
        head=git(self.root,'rev-parse','HEAD')
        status=git(self.root,'status','--porcelain=v1','-z',bytes_out=True)
        return dict(head=head,main=git(self.bare,'rev-parse','refs/heads/main'),
                    release=git(self.bare,'rev-parse','--verify',BRANCH,check=False) or None,
                    protected=protected(self.root),dirty=bool(status),day=day,
                    clockClosed=(state.get('occupiedClock') or {}).get('closed'),
                    formalStarted=state.get('formalStarted'),sessionState=s.get('state'),
                    releases=len(s.get('releases',[])),pending=(self.root/'.git/831-gate-pending.json').is_file(),
                    preflight=(self.root/'.git/831-gate-open.json').is_file(),
                    sessionSHA256=sha_file(sess_path) if sess_path and sess_path.is_file() else None)

    def call(self,name,script,*args,data=None):
        self.count+=1
        basename=self.commands/f'{self.count:04d}'
        before=self.capture()
        proc=subprocess.run([sys.executable,'-B',str(script),*map(str,args)],cwd=self.root,
                            env=safe_env(),input=data,capture_output=True,timeout=300)
        basename.with_suffix('.stdout.txt').write_bytes(proc.stdout)
        basename.with_suffix('.stderr.txt').write_bytes(proc.stderr)
        report=dict(step=name,exit=proc.returncode,args=[str(script),*map(str,args)],
                    before=before,after=self.capture(),stdout=str(basename.with_suffix('.stdout.txt')),
                    stderr=str(basename.with_suffix('.stderr.txt')))
        store(basename.with_suffix('.命令.json'),report)
        return report,proc.stdout.decode('utf-8','replace'),proc.stderr.decode('utf-8','replace')

    def gate(self,name,*args):
        return self.call(name,BASE/'闸门启动.py',self.path,*args)

    def sync(self,name,*args):
        return self.call(name,BASE/'协作启动.py',self.path,*args)

    def blockers(self,side,day):
        seal=self.root/f'发送闸门/备课/第{day:02d}天/封存清单.json'
        tracked=bool(git(self.root,'ls-tree','HEAD','--',str(seal.relative_to(self.root))))
        prepared=seal.parent
        count=len(list(prepared.glob('*.md')))
        return dict(day=day,preparedDrafts=count,sealPresent=seal.is_file(),sealCommitted=tracked,
                    authorityToken=(self.root/'.git/831-teaching-session').is_file(),
                    controlledHostConfigured=(self.path/'受控进程.json').is_file(),
                    capabilityRecord=(self.root/f'发送闸门/端能力/{side}.json').is_file())

    def probe(self,side,words,day):
        before=self.capture()
        steps=[]
        for title,func,args in (
            ('闸门状态',self.gate,('状态',)),
            ('协作只读接手',self.sync,('start',)),
            ('真实闸门开课前检',self.gate,('开课','--端',side,'--原话',words)),
        ):
            if title.startswith('真实') and (self.path/'受控进程.json').is_file():
                args=('--无收件端',*args)
            report,output,error=func(title,*args)
            steps.append(dict(command=report,output=output.strip()[-2800:],error=error.strip()[-1500:]))
        after=self.capture()
        need(before['protected']==after['protected'] and before['head']==after['head'] and
             before['main']==after['main'] and before['release']==after['release'],'被动前置探查写入了课堂或Git状态')
        result=dict(mode='前置探查',snapshot=read(self.path/MARKER),requirements=self.blockers(side,day),
                    commands=steps,before=before,after=after,completeDays=0)
        store(self.path/'前置结果.json',result)
        return result

    def flow(self,plan):
        need(isinstance(plan,dict) and plan.get('schema')==1,'计划须为schema=1')
        side,day=plan['side'],plan['day']
        words=plan['openingWords']
        label=plan.get('openingEventLabel')
        need(side in ('GPT','Claude') and type(day) is int and day>=1 and isinstance(words,str)
             and (label=='[测试]' and words.strip() or label is None and words.startswith('[测试]')),
             '演练端、日号和[测试]开课原话无效')
        actions=plan['steps']
        validate(actions)
        key=hashlib.sha256(encoded(plan)).hexdigest()
        checkpoint=self.path/'流程状态.json'
        state=read(checkpoint) if checkpoint.is_file() else dict(digest=key,next=0,done=[])
        need(state['digest']==key,'不能改换已在本副本执行过的计划')
        for i in range(state['next'],len(actions)):
            item=actions[i]
            kind=item['step']
            previous=state.get('running')
            now=self.capture()
            try:
                baseline=guard(self.root,kind,day) if kind in ('前检','新要求') else None
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                return dict(status='待核回',next=i,step=kind,reason=str(exc),current=now)
            if previous and previous.get('inputGuard') is not None:
                report=dict(before=previous['before'],after=now,confirmedFromPersistedReceipt=True)
                try:
                    action=decide(self.path,kind,report['before'],now,previous['inputGuard'],baseline,state,item,day,side,words)
                    if action=='done':
                        self.confirm(kind,item,report,'',state)
                        state['done'].append(dict(step=kind,command=report))
                        state.update(next=i+1,running=None,lastFailure=None)
                        store(checkpoint,state)
                        continue
                except (ValueError,OSError,TypeError,KeyError,IndexError,sqlite3.Error) as exc:
                    return dict(status='待核回',next=i,step=kind,reason=str(exc),current=now)
            elif previous and (previous['before']!=now or now['pending']):
                if kind in ('后检','取','核') and not now['pending']:
                    report=dict(before=previous['before'],after=now,confirmedFromPersistedReceipt=True)
                    try:
                        self.confirm(kind,item,report,'',state)
                    except (ValueError,OSError,TypeError,KeyError,IndexError,sqlite3.Error) as exc:
                        return dict(status='待核回',next=i,step=kind,before=previous['before'],current=now,reason=str(exc))
                    else:
                        state['done'].append(dict(step=kind,command=report))
                        state.update(next=i+1,running=None,lastFailure=None)
                        store(checkpoint,state)
                        continue
                return dict(status='待核回',next=i,step=kind,before=previous['before'],current=now,
                            reason='上次执行改变了现场。保留待处理事务及证据，并核回既有结果。')
            state['running']=previous or dict(before=now,step=kind,inputGuard=baseline)
            store(checkpoint,state)
            try:
                report,output,error=self.execute(kind,item,side,day,words,state,label)
                step_report=dict(step=kind,command=report)
                if report['exit']:
                    step_report.update(status='被真实入口拒绝',error=(error or output).strip()[-2500:])
                    state['lastFailure']=step_report
                    store(checkpoint,state)
                    return dict(status='前置或操作被拒绝',next=i,step=kind,evidence=step_report,current=self.capture())
                self.confirm(kind,item,report,output,state)
            except (ValueError,OSError,TypeError,KeyError,IndexError,sqlite3.Error,subprocess.SubprocessError) as exc:
                return dict(status='等输入或复核',next=i,step=kind,reason=str(exc),current=self.capture())
            state['done'].append(step_report)
            state.update(next=i+1,running=None,lastFailure=None)
            store(checkpoint,state)
        try:
            self.confirm_received(day)
        except (ValueError,OSError,TypeError,KeyError,IndexError,sqlite3.Error) as exc:
            return dict(status='待核回',next=len(actions),step='释放后收件核回',reason=str(exc),current=self.capture())
        return dict(status='驱动执行完毕',verifiedDay=day,steps=len(actions),X=state['X'],Y=state['Y'],
                    current=self.capture())

    def execute(self,kind,item,side,day,words,state,opening_label=None):
        if kind in ('领权','新要求'):
            field='openingEvent' if kind=='领权' else 'requirementEvent'
            original=words if kind=='领权' else item['words']
            event_key=hashlib.sha256(encoded([state['digest'],state['next'],field])).hexdigest()
            flags=['--口令标注',opening_label] if kind=='领权' and opening_label else []
            report,out,err=self.call('登记开课原话' if kind=='领权' else '登记要求原话',
                                     BASE/'受控收件.py','学生事件',self.path,'--键',event_key,'--文本',original,*flags)
            if report['exit']:
                return report,out,err
            event=json.loads(out)
            need(event['id']=='test-student-'+event_key and event['sha256']==hashlib.sha256(original.encode()).hexdigest(),
                 '受控收件回读与本步原话不同')
            need(field not in state or state[field]==event,'同一步重试的原始事件已改变')
            state[field]=event
            store(self.path/'流程状态.json',state)
        if kind=='领权':
            args=['start','--actor',side]
            if reason:=item.get('takeoverReason'):
                need(reason.startswith('[测试]'),'接管原因须由测试计划明示')
                args+=['--takeover',reason]
            return self.sync(kind,*args)
        if kind in ('前检','后检'):
            args=['开课','--端',side,'--原话',words]
            if kind=='后检':
                args+=['--确认原事务']
            return self.gate(kind,*args)
        if kind=='原事务':
            expected=self.capture()['protected'][RUNTIME]
            event=state.get('openingEvent') if item['operation']=='clock-continue-day' else state.get('studentEvent') or state.get('openingEvent')
            if 'clockInput' in item:
                source=bind_event(item['clockInput'],event)
                need(set(source) in ({'source'},{'source','interval'}) and 'parametersFile' not in item and 'parameters' not in item,
                     '受控时钟输入须只给事件来源和可选实测区间')
                observation=receiver_clock_input(self.path,side,dict(source,operation=item['operation'],day=day,requirePreflight=True))
                need(observation['expectedRuntimeSHA256']==expected and observation['operation']==item['operation']
                     and observation['day']==day,'已观察的操作、日号或原时钟前像发生变化')
                params=observation['parameters']
            elif 'parametersFile' in item:
                params=read(rel(self.path,item['parametersFile']))
            else:
                params=item['parameters']
            need(isinstance(params,dict),'原可信事务须有真实输入参数对象')
            if item.get('studentEventId'):
                need(event and event['id']==item['studentEventId'],'该原事务没有同一次受控学生事件')
            if 'clockInput' not in item:
                params=bind_event(params,event)
            if item['operation']=='clock-continue-day':
                opening=state['openingEvent']
                review=params['clock_observation']['review']
                need(review['sourceUserMessage']==words and review['userMessageAtUTC']==opening['atUTC']
                     and review['liveMessageRef']==opening['id'],'接续原事务的口令、消息号和时间须来自同一开课事件')
            body=dict(operation=item['operation'],parameters=params,expectedRuntimeSHA256=expected)
            return self.call(kind,BASE/'原可信事务.py',self.path,data=encoded(body))
        if kind=='取':
            args=['取','--序号',str(item['index'])]
            if item.get('studentPrev'):
                args+=['--学生上条',item['studentPrev']]
            return self.gate(kind,*args)
        if kind=='登记测试学生事件':
            event_key=hashlib.sha256(encoded([state['digest'],state['next']])).hexdigest()
            args=['学生事件',self.path,'--文本',item['text'],'--键',event_key]
            if item.get('replyToLastQuestion') or item.get('readingCheck'):
                current=self.capture()
                args+=['--答复',f'release:{day}:{current["releases"]}']
            if item.get('readingCheck'):
                args+=['--读题']
            for attachment in item.get('attachments',[]):
                args+=['--附件',attachment]
            return self.call(kind,BASE/'受控收件.py',*args)
        if kind=='核':
            draft=item['draft']
            need(rel(self.root,draft).is_file(),'缺原草稿或由真实审查者工作的待发成品：'+draft)
            if item['role']=='收口':
                need(state.get('X') and state['X'] in rel(self.root,draft).read_text(),'收口草稿尚未绑定本次真实普通保存X')
            args=['核',draft]
            if item.get('studentPrev'):
                args+=['--学生上条',item['studentPrev']]
            return self.gate(kind,*args)
        if kind=='新要求':
            args=['新要求',item['words']]
            for flag,values in (('--禁用',item.get('禁止',[])),('--必含',item.get('必含',[])),
                                ('--冲突处置',item.get('冲突处置',[]))):
                for value in values:
                    args+=[flag,value]
            if item.get('types'):
                args+=['--类型',item['types']]
            if item.get('取代'):
                args+=['--取代',item['取代']]
            return self.gate(kind,*args)
        if kind=='日结开始':
            return self.gate(kind,'日结开始')
        if kind=='日报':
            return self.gate(kind,'日报','--天',str(day),'--分析',item['analysis'])
        if kind=='时序':
            return self.call(kind,BASE/'课堂时序.py',self.path,str(day),item['file'],
                             data=encoded(state.get('observedEvents',[])))
        files=item.get('files',[])
        need(isinstance(files,list) and all(rel(self.root,x) for x in files),'保存须列明确副本文件')
        if kind=='日结检查':
            return self.gate(kind,'日结检查',*(part for path in files for part in ('--文件',path)))
        args=['save','--actor',side,'--base',self.capture()['head'],'--message',item['message']]
        if kind in ('普通保存演练','释放演练'):
            args+=['--dry-run']
        if kind in ('释放演练','释放'):
            args+=['--release']
        self.confirm_received(day)
        return self.sync(kind,*args,*files)

    def confirm_received(self, day):
        sess=read(self.root/(SESSION%day))
        gate=module(self.root/'发送闸门.py','receipt_range_gate')
        try:
            proofs=gate.existing_delivery_receipts(sess)
        except gate.GateError as exc:
            raise ValueError(str(exc)) from exc
        first=sess['segments'][-1]['开始前放行数']
        with closing(connection(self.path/'收件.sqlite3',True)) as con:
            con.execute('BEGIN')
            try:
                confirmed_range(con,self.root,gate,sess,first,proofs)
            except gate.evidence.EvidenceError as exc:
                raise ValueError(str(exc)) from exc

    def confirm(self,kind,item,report,output,state):
        before,after=report['before'],report['after']
        if kind=='登记测试学生事件':
            event=json.loads(output)
            state['studentEvent']=event
            observed=state.setdefault('observedEvents',[])
            if not any(row['id']==event['id'] for row in observed):
                observed.append(dict(event,priorRelease=before['releases']))
        if kind in ('领权','普通保存','释放','普通保存演练','释放演练'):
            receipt=json.loads(output.strip().splitlines()[0])
            need(receipt.get('passed') is True,'协作入口缺真实成功回执')
            if kind.endswith('演练'):
                need(before==after and receipt.get('dryRun') is True,'保存演练改动了现场')
            elif kind=='领权':
                need(after['head']==after['main']==receipt['nextBase'] and receipt.get('heldByThisSession') is True,
                     '实际领取与本地远端读回不符')
                if before['head']!=after['head']:
                    self.verify_commit(before,after,receipt['nextBase'],{'授课权.json','持有端.json'})
            else:
                commit=receipt['commit']
                self.verify_commit(before,after,commit)
                if kind=='普通保存':
                    need(receipt.get('released') is False,'普通保存误释放')
                    state['X']=commit
                else:
                    parents=git(self.root,'rev-list','--parents','-1',commit).split()
                    need(state.get('X') in parents[1:] and receipt.get('released') is True,
                         '释放Y须直接接续普通保存X')
                    lock=json.loads(git(self.root,'show',commit+':授课权.json'))
                    need(lock.get('holder') is None,'已保存但远端授课权未释放')
                    state['Y']=commit
        if kind=='前检':
            need(before['protected']==after['protected'] and after['preflight'],'前检未保持运行账或缺前检记录')
            preflight=read(self.root/'.git/831-gate-open.json')
            need(preflight['original']==state['openingEvent']['id'],'前检没有核回本次已收开课原话')
        if kind=='新要求':
            event=state['requirementEvent']
            rows=read(self.root/'发送闸门/追加/课中新要求.json')['items']
            matches=[r for r in rows if r.get('宿主原话号')==event['id']]
            need(len(matches)==1 and matches[0]['原话']==item['words'] and matches[0].get('宿主登记号')
                 and matches[0]['天']==after['day'] and matches[0]['起始编号']==before['releases']+1,
                 '未从实际要求账读回同一原话、有效编号或登记凭据')
            state.setdefault('observedEvents',[]).append(dict(event,priorRelease=before['releases']))
        if kind in ('后检','取','核'):
            need(after['releases']==before['releases']+1 and after['release']!=before['release'] and not after['pending'],
                 '缺连续放行、独立远端读回或确切投递回执')
            sess=read(self.root/(SESSION%after['day']))
            latest=sess['releases'][-1]
            self.confirm_received(after['day'])
            if kind=='后检':
                need(latest.get('类型')=='接手报告' and sess['segments'][-1].get('宿主开课事件')==latest.get('宿主开课事件'),
                     '后检未核回同一次开课的接手报告')
                if state.get('openingEvent'):
                    state.setdefault('observedEvents',[]).append(dict(state['openingEvent'],priorRelease=before['releases'],
                                                                      openingSegment=len(sess['segments'])))
            if kind=='取':
                need(latest.get('封存序号')==item['index'] and latest.get('类型')==item['role'],'实际取用不同于计划封存项')
            if kind=='核':
                need(latest.get('草稿')==item['draft'] and latest.get('类型')==item['role'],'实际核发不是本计划草稿')
        if kind=='原事务':
            proof=json.loads(output)
            need(proof['beforeRuntimeSHA256']==before['protected'][RUNTIME] and
                 proof['afterRuntimeSHA256']==after['protected'][RUNTIME] and proof['returnedOperation']==item['operation'],
                 '原可信事务返回与实际账读回不符')

    def verify_commit(self,before,after,commit,only=None):
        parents=git(self.root,'rev-list','--parents','-1',commit).split()
        need(parents==[commit,before['head']] and after['head']==after['main']==commit,'提交父子或远端读回不符')
        if only:
            names=git(self.root,'diff','--name-only','-z',before['head'],commit,bytes_out=True)
            actual={name.decode() for name in names.split(b'\0') if name}
            need(actual and actual<=only,'领权提交混入非授课权文件')


def bind_event(value,event):
    if isinstance(value,list):
        return [bind_event(v,event) for v in value]
    if isinstance(value,dict):
        if set(value)=={'fromTestEvent'}:
            field=value['fromTestEvent']
            need(event and field in ('id','atUTC','sha256','environment','text') and field in event,
                 '缺这次实际登记的测试输入')
            return event[field]
        return {k:bind_event(v,event) for k,v in value.items()}
    return value


def validate(actions):
    need(isinstance(actions,list) and actions and all(isinstance(a,dict) and a.get('step') in KINDS for a in actions),
         '流程包含未支持的步骤')
    labels=[x['step'] for x in actions]
    need(labels[:4]==['领权','前检','原事务','后检'],'先走真实授课权、开课前检、原可信事务、后检')
    required=['新要求','普通保存演练','日结开始','普通保存','日报','日结检查','释放演练','释放']
    need(all(labels.count(s)==1 for s in required) and [labels.index(s) for s in required]==sorted(labels.index(s) for s in required)
         and labels[-1]=='释放','正常日须有唯一保存X、收口、日结及释放Y顺序')
    takes=[x['role'] for x in actions if x['step']=='取']
    needs=['开场','讲解','净题']
    need(all(x in takes for x in needs) and [takes.index(x) for x in needs]==sorted(takes.index(x) for x in needs),'缺开场、讲解或净题的计划取用')
    def find(step,role=None):
        return next((i for i,a in enumerate(actions) if a['step']==step and (role is None or a.get('role')==role)),-1)
    i=find('登记测试学生事件')
    r=find('核','事务')
    f=next((j for j,a in enumerate(actions) if a.get('operation') in ('freeze-learning-draft','freeze-original-draft')),-1)
    checked=min((v for v in (find('核','纯判定'),find('核','核答反馈')) if v>=0),default=-1)
    need(find('取','净题')<i<r<f<checked<labels.index('新要求')<find('核','答疑')<labels.index('普通保存演练'),
         '缺少按实际学生事件、收稿、冻结、核答、要求、答疑的完整顺序')
    need(checked<find('核','得分率')<find('取','规范答卷')<find('取','小结')<labels.index('新要求'),
         '核答须接得分率、答卷或框架与小结')
    close=find('核','收口')
    need(labels.index('普通保存')<close<labels.index('日报'),'先普通保存X，再发审过的收口，随后日报和释放')
    timelines=[i for i,x in enumerate(actions) if x['step']=='时序']
    need(any(i<labels.index('普通保存演练') for i in timelines) and any(close<i<labels.index('释放演练') for i in timelines),
         '两次保存前均须写入本次实际收件时序')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    init=sub.add_parser('新建'); init.add_argument('source',type=Path); init.add_argument('--仅已提交',action='store_true')
    probe=sub.add_parser('探查'); probe.add_argument('run',type=Path); probe.add_argument('--端',default='GPT')
    probe.add_argument('--日',type=int,default=1); probe.add_argument('--原话',default='[测试]开始第1天')
    status=sub.add_parser('状态'); status.add_argument('run',type=Path)
    execute=sub.add_parser('执行'); execute.add_argument('run',type=Path); execute.add_argument('plan',type=Path)
    clock=sub.add_parser('观察输入'); clock.add_argument('run',type=Path); clock.add_argument('--端',choices=['GPT','Claude'],default='GPT')
    clock.add_argument('--日',type=int,required=True)
    clock.add_argument('--操作',choices=['clock-continue-day','clock-observe','clock-pause','clock-resume'],required=True)
    origin=clock.add_mutually_exclusive_group(required=True)
    origin.add_argument('--学生事件'); origin.add_argument('--放行号',type=int)
    clock.add_argument('--区间',choices=PHASES)
    lookup=sub.add_parser('核回投递'); lookup.add_argument('run',type=Path)
    a=p.parse_args()
    if a.cmd=='新建':
        print(initialize(a.source,a.仅已提交)); return 0
    run=Run(a.run)
    if a.cmd=='探查':
        result=run.probe(a.端,a.原话,a.日)
    elif a.cmd=='执行':
        result=run.flow(read(a.plan))
    elif a.cmd=='观察输入':
        source={'student':a.学生事件} if a.学生事件 else {'release':a.放行号}
        request=dict(day=a.日,operation=a.操作,source=source)
        if a.区间:
            request['interval']=a.区间
        result=receiver_clock_input(run.path,a.端,request)
    elif a.cmd=='核回投递':
        report,out,err=run.gate(a.cmd,'核回投递')
        result=dict(command=report,output=out.strip(),stderr=err.strip())
    else:
        result=run.capture()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if a.cmd=='执行':
        return 0 if result['status']=='驱动执行完毕' else 2
    return result['command']['exit'] if a.cmd=='核回投递' else 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(1)
