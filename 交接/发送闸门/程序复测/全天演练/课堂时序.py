"""将本次仓外真实收件及标测学生输入映入测试副本时序。"""
from datetime import datetime, timedelta, timezone
import json
import re
import sys

from 隔离 import need, read, rel, sandbox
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
for record,ack in zip(sess['releases'],proofs,strict=True):
    num=record['M']
    when=datetime.fromisoformat(record['at']).astimezone(china)
    text=f'- {when:%H:%M} 受控教师{record["类型"]}，第{day}天·第{num}条（收件号 {ack["messageId"]}）'
    stamp.append((when,text))
for event in observed:
    when=datetime.fromisoformat(event['atUTC']).astimezone(china)
    number=event['priorRelease']
    need(type(number) is int and 0<number<=len(proofs),'测试学生事件缺当时上一条可回核放行')
    stamp.append((when,f'- {when:%H:%M} 受控测试学生输入，第{day}天·第{number}条（事件 {event["id"]}，原文摘要 {event["sha256"]}）'))
path.parent.mkdir(parents=True,exist_ok=True)
prior=path.read_text() if path.is_file() else ''
lines=prior.splitlines()
new=[line for _,line in sorted(stamp) if line not in lines]
if new:
    with path.open('a') as f:
        if prior and not prior.endswith('\n'):
            f.write('\n')
        f.write('\n'.join(new)+'\n')
print(json.dumps(dict(file=target,added=len(new)),ensure_ascii=False))
