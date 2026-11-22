"""真实甲型稿源、实际本地Git和实际收件数据核读。独立审查边界停止。"""
from contextlib import redirect_stdout
import copy
from io import StringIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from 隔离 import BRANCH,RUNTIME,encoded,git,sandbox,sha,sha_file
from 受控收件 import Service,student
from 闸门启动 import module

run,root,bare=sandbox(sys.argv[1])
g=module(root/'发送闸门.py','reading_entry_gate')
rt_path=root/RUNTIME
real_runtime=rt_path.read_bytes()
rt=g.runtime()
registry=g.registry()
plan=list(g.prepared_plan(1).values())
index=next(i for i,item in enumerate(plan) if item['kind']=='接手题' and item['stage']=='R5-FIRST:A1#WRITE')
stage=plan[index]['stage']
activity=g.material_by_id(registry,plan[index]['material_id'])['activityId']
svc=Service(run,root,bare,'GPT',None,None)
ledger=g.evidence.Ledger(root)
results={}
mode='normal'
runtime=copy.deepcopy(rt)
runtime['frozenDrafts']={}
runtime['activeAttempts']={}
draft=root/'发送闸门/会话/草稿/第01天/读题复测临时.md'
draft.parent.mkdir(parents=True,exist_ok=True)
assert not draft.exists()
session=dict(day=1,side='GPT',state='open',segments=[],releases=[],投递回执=[])

class ReviewReached(Exception):
    pass

def input_provider(op,value):
    if op=='reserve-release':
        deadline = g.teaching_deadline(g.runtime(), 1, value['intent']['type'], 'GPT')
        return dict(verified=True,reservationId='isolated-'+value['key'],payloadSHA256=sha(encoded(value['wire'])),
                    teachingDeadlineUTC=deadline)
    assert op=='read-student-submission' and value==location
    original=dict(messageId=location['studentMessageId'],text=text,attachmentRefs=[])
    review=dict(intent='draft',purpose='reading-check',sourceMessageId=location['studentMessageId'],
                quotedEvidence='我只在核对读题三行',reason='测试输入在第一行明示正在核对读题。')
    if mode=='wrong-purpose':
        review['purpose']='final-answer'
    if mode=='wrong-bytes':
        original['text']+='另一行'
    return dict(verified=True,readOnly=True,binding=location,studentMessage=original,intentReview=review)

def native(side,op,value,field='verified'):
    assert side=='GPT'
    result=svc.handle(op,value)
    assert result[field] is True
    return result

def send_question(source):
    num=len(session['releases'])+1
    body=g.project_source(source['source'],registry,1)[0]
    wire=dict(text=g.printable(body,1,num),attachments=g.attachment_manifest(body))
    key='release:1:'+str(num)
    deadline = g.teaching_deadline(g.runtime(), 1, source['kind'], 'GPT')
    reservation=svc.reserve(dict(approvedHead=git(root,'rev-parse','HEAD'),state=dict(runtimeSHA256=sha_file(rt_path)),
                                 key=key,wire=wire,intent=dict(type=source['kind']),teachingDeadlineUTC=deadline))
    record=dict(M=num,day=1,类型=source['kind'],阶段=source['stage'],来源=source['source'],正文SHA256=sha(body.encode()),
                投递SHA256=sha(encoded(wire)),宿主预留=reservation['reservationId'],teachingDeadlineUTC=deadline)
    event=dict(schema=1,kind='release',key=key,body=body,record=record)
    current,rows=ledger.read()
    previous=next((i for i,r in enumerate(rows) if r['key']==key),None)
    if previous is not None:
        commits=git(root,'rev-list','--reverse',current).splitlines()
        parent=commits[previous-1] if previous else None
    else:
        parent=current
    ledger.append(event,parent)
    head=ledger.read()[0]
    ack=svc.deliver(dict(key=key,wire=wire,reservation=reservation['reservationId'],remoteHead=head,
                         remoteRef=BRANCH,eventSHA256=sha(encoded(event)),teachingDeadlineUTC=deadline))
    session['releases'].append(record)
    session['投递回执'].append(ack)
    return dict(key=key,messageId=ack['messageId'],payloadSHA256=record['投递SHA256'])

def command():
    output=StringIO()
    with redirect_stdout(output):
        try:
            rc=g.cmd_check(SimpleNamespace(draft=str(draft),student_prev=text))
        except ReviewReached:
            return ['进入原独立审查入口',output.getvalue()]
        except (g.GateError,ValueError) as exc:
            return ['拒绝',str(exc)]
        return [rc,output.getvalue()]

def read_located(label,item,attempt):
    global location,text,mode
    runtime['activeAttempts']={} if attempt is None else {stage:dict(attemptId=attempt,activityId=activity,writeClosed=False)}
    runtime['currentStageId']=stage
    rt_path.write_bytes(encoded(runtime))
    question=send_question(item)
    text='[测试]我只在核对读题三行。\n题面给出了收入和价格。\n要求写出能买得起的组合。'
    seen=student(run,text,question=question['key'],reading=True)
    location=dict(studentMessageId=seen['id'],day=1,stage=stage,activityId=activity,attemptId=attempt,question=question)
    draft.write_text('---\n类型：读题核对\n阶段：'+stage+'\n学生事件：'+seen['id']+'\n---\n我已看到你写的三行。')
    exact,proof=g.read_guided_reading(session,registry,runtime,stage,seen['id'])
    assert exact==text and proof['binding']==location and not runtime['frozenDrafts']
    good=command()
    mode='wrong-purpose'
    wrong_purpose=command()
    mode='wrong-bytes'
    wrong_bytes=command()
    mode='normal'
    assert good[0]=='进入原独立审查入口',(label,good)
    assert wrong_purpose[0]==wrong_bytes[0]=='拒绝',(wrong_purpose,wrong_bytes)
    results[label]=dict(原字节=exact==text,binding=location,正例=good,错用途=wrong_purpose,错字节=wrong_bytes)

def at_review(*args,**kwargs):
    raise ReviewReached()

try:
    with patch.object(svc,'provider_call',input_provider),patch.multiple(
        g,current_session=lambda:session,verify_capability=lambda *_:None,head_rules_differ=lambda:False,
        receipt_now=lambda:dict(pendingCandidates=[dict(id='STAGE:'+stage)]),native_ok=native,
        reviews_for=at_review):
        read_located('甲型讲解后、尚未开始作答',plan[index-1],None)
        read_located('甲型接手题已送达、作答尚未冻结',plan[index],'TEST-A1-ACTIVE')
finally:
    draft.unlink(missing_ok=True)
    rt_path.write_bytes(real_runtime)
    svc.http.shutdown()
assert sha_file(rt_path)==sha(real_runtime)
print(json.dumps(dict(codeSHA256=sha_file(root/'发送闸门.py'),runtimeRestoredSHA256=sha(real_runtime),
     scope='历史实际甲型封存源、独立Git与受控SQLite收件真实。尝试、意图评定用明确夹具，不签发独审与读题教师消息',
     cases=results),ensure_ascii=False,indent=2))
