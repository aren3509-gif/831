"""将本次仓外真实收件及标测学生输入映入测试副本时序。"""
from datetime import datetime, timedelta, timezone
from contextlib import closing
import json
import os
import re
import sys
import tempfile

from 隔离 import BRANCH,encoded,git,need,read,rel,sandbox,sha,sha_file
from 受控收件 import connection
from 闸门启动 import module

run,root,_=sandbox(sys.argv[1])
day=int(sys.argv[2])
target=sys.argv[3]
need(re.fullmatch(r'手机课堂记录/(?:D0*%d|第0*%d天)课堂时序\.md'%(day,day),target),'时序路径须对应本测试日')
path=rel(root,target)
sess=read(root/f'发送闸门/会话/第{day:02d}天.json')
gate=module(root/'发送闸门.py','timeline_gate')
observed=json.load(sys.stdin)
proofs=gate.existing_delivery_receipts(sess)
stamp=[]
china=timezone(timedelta(hours=8))
openings=[e for e in observed if 'openingSegment' in e]
need(len(openings)<=1,'同一次演练有多个开场事件')
if openings:
    first=openings[0]['priorRelease']
else:
    checkpoint=read(run/'流程状态.json') if (run/'流程状态.json').is_file() else {}
    posts=[r['command'] for r in checkpoint.get('done',[]) if r['step']=='后检']
    need(len(posts)==1,'既有演练缺开课原话及唯一已核后检检查点，无法定位本段第一条')
    first=posts[0]['before']['releases'] if posts[0]['before']['day']==day else 0
need(type(first) is int and 0<=first<len(proofs),'开课段开始序号与本日放行数不符')
handover=sess['releases'][first]
need(handover['类型']=='接手报告' and handover.get('宿主开课事件') and
     sum(s.get('宿主开课事件')==handover['宿主开课事件'] and s.get('开始前放行数')==first
         for s in sess['segments'])==1,'后检检查点与实际接手报告及开课段不相符')
recovered={r['record']:r for r in sess.get('接管回执',[]) if r['record']>first}
if recovered:
    ledger=gate.evidence.Ledger(root)
    head,events=ledger.read()
    commits=git(root,'rev-list','--reverse',head).splitlines()
    originals={e['key']:(e,c) for e,c in zip(events,commits,strict=True) if e.get('kind')=='release'}
with closing(connection(run/'收件.sqlite3',True)) as con:
    for record,ack in zip(sess['releases'][first:],proofs[first:],strict=True):
        num=record['M']
        key=f'release:{day}:{num}'
        row=con.execute('SELECT at,receipt,identity FROM delivery WHERE key=?',(key,)).fetchone()
        need(row and row[1],'受控收件库没有同一条实际投递回执')
        original=json.loads(row[1])
        when=datetime.fromisoformat(row[0]).astimezone(china)
        if num in recovered:
            event,commit=originals[key]
            shot=recovered[num]
            identity=dict(side=record['端'],key=key,reservation=record['宿主预留'],eventSHA256=sha(encoded(event)),
                          payloadSHA256=record['投递SHA256'],releaseCommit=commit,remoteRef=BRANCH)
            need(event['record']==record and json.loads(row[2])==identity and
                 sha_file(rel(root,shot['截图']))==shot['sha256'] and datetime.fromisoformat(ack['recoveredAt'])>=when and
                 all(ack.get(k)==original.get(k) for k in ('messageId','payloadSHA256','teachingDeadlineUTC','acceptedAtUTC')),
                 '接管回执与原提交、截图或实际收件记录不符')
        else:
            need(original==ack,'原放行的收件回执不同')
        need('acceptedAtUTC' not in ack or datetime.fromisoformat(ack['acceptedAtUTC'])==when,
             '已核教学入库时刻与收件库不同')
        text=f'- {when:%H:%M} 受控教师{record["类型"]}，第{day}天·第{num}条（收件号 {ack["messageId"]}）'
        stamp.append((when,text))
    for event in observed:
        row=con.execute('SELECT at,body FROM student WHERE id=?',(event['id'],)).fetchone()
        need(row and row[0]==event['atUTC'] and sha(row[1])==event['sha256'],'学生原话入库时间或摘要不同')
        when=datetime.fromisoformat(row[0]).astimezone(china)
        number=event['priorRelease']
        if 'openingSegment' in event:
            index=event['openingSegment']
            need(type(index) is int and 1<=index<=len(sess['segments']),'缺本段开课记录')
            segment=sess['segments'][index-1]
            need(segment.get('宿主开课事件') and segment['开始前放行数']==number and
                 segment['原话'].encode()==row[1],'原话或其上一放行序号与实际开课段不同')
        if number==0 and 'openingSegment' in event:
            ref=f'开课{index}'
        else:
            need(type(number) is int and 0<number<=len(proofs),'测试学生事件缺当时上一条可回核放行')
            ref=f'第{number}条'
        stamp.append((when,f'- {when:%H:%M} 受控测试学生输入，第{day}天·{ref}（事件 {event["id"]}，原文摘要 {event["sha256"]}）'))
path.parent.mkdir(parents=True,exist_ok=True)
prior=path.read_bytes().decode() if path.is_file() else ''
lines=prior.splitlines()
new=[line for _,line in sorted(stamp) if line not in lines]
if new:
    with tempfile.NamedTemporaryFile(dir=root/'.git',prefix='831-rehearsal-timeline-',delete=False) as f:
        name=f.name
        f.write(prior.encode())
        if prior and not prior.endswith('\n'):
            f.write(b'\n')
        f.write(('\n'.join(new)+'\n').encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(name,path)
print(json.dumps(dict(file=target,added=len(new)),ensure_ascii=False))
