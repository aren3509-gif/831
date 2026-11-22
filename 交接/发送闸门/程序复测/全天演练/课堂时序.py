"""将本次仓外真实收件及标测学生输入映入测试副本时序。"""
from datetime import datetime, timedelta, timezone
from contextlib import closing
import json
import os
import re
import sys
import tempfile

from 隔离 import need,read,rel,sandbox,sha
from 受控收件 import connection,confirmed_range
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
with closing(connection(run/'收件.sqlite3',True)) as con:
    con.execute('BEGIN')
    received=confirmed_range(con,root,gate,sess,first,proofs)
    for num,at,ack,_ in received:
        if num<=first:
            continue
        record=sess['releases'][num-1]
        when=datetime.fromisoformat(at).astimezone(china)
        text=f'- {when:%H:%M} 受控教师{record["类型"]}，第{day}天·第{num}条（收件号 {ack["messageId"]}）'
        stamp.append((when,2*num,0,text))
    for event in observed:
        row=con.execute('SELECT at,body,rowid FROM student WHERE id=?',(event['id'],)).fetchone()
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
        stamp.append((when,2*number+1,row[2],f'- {when:%H:%M} 受控测试学生输入，第{day}天·{ref}（事件 {event["id"]}，原文摘要 {event["sha256"]}）'))
path.parent.mkdir(parents=True,exist_ok=True)
prior=path.read_bytes().decode() if path.is_file() else ''
lines=prior.splitlines()
ordered=[line for *_,line in sorted(stamp,key=lambda entry:entry[:3])]
known=set(ordered)
need(len(known)==len(ordered),'当段时序含重复事件')
existing=[line for line in lines if line in known]
need(existing==ordered[:len(existing)],'既有当段时序顺序与实际受控收件、学生前序放行不同，须核回原件')
new=ordered[len(existing):]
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
