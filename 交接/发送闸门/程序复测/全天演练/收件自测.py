"""独立试验收件组件。测试预约判定仅用于本脚本，不提供课堂能力/审查证据。"""
from contextlib import closing
import json
from pathlib import Path
import socket
import sqlite3
import struct
import sys
import tempfile
from unittest.mock import patch

from 隔离 import prepare_runs,BRANCH,MARKER,RUNS,RUNTIME,encoded,git,sha,sha_file,store
from 受控收件 import Service,connection,received_range,student

source=Path(sys.argv[1]).resolve()
prepare_runs()
run=Path(tempfile.mkdtemp(prefix='receiver-unit-',dir=RUNS))
root=run/'checkout'
bare=run/'origin.git'
git(run,'init','--initial-branch=main',str(root))
git(run,'init','--bare','--initial-branch=main',str(bare))
git(root,'config','user.name','831 Local Receiver Check')
git(root,'config','user.email','receiver@example.invalid')
code=root/'发送闸门'/'放行证据.py'
code.parent.mkdir(parents=True)
code.write_bytes((source/'发送闸门'/'放行证据.py').read_bytes())
rt=root/RUNTIME
rt.parent.mkdir(parents=True)
rt.write_bytes(b'{"day":1,"test":true}')
import zlib
def chunk(tag,data):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
def img(w,h,colors):
    raw=(b'\0'+bytes(colors)*w)*h
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
asset=root/'assets'
asset.mkdir()
(asset/'first.png').write_bytes(img(40,20,[15,114,199]))
(asset/'two.png').write_bytes(img(21,45,[214,98,23]))
git(root,'add','.')
git(root,'commit','-m','Local receipt unit only')
git(root,'remote','add','origin',str(bare))
git(root,'push','origin','HEAD:refs/heads/main')
store(run/MARKER,dict(scope='仅组件运输，未执行课堂'))
svc=Service(run,root,bare,'GPT',None,None)
events=[]
text='本地受控搬运。\n![第一图](assets/first.png)\n接着看图。\n![第二图](assets/two.png)\n'
attach=[]
for name in ('first.png','two.png'):
    path='assets/'+name
    at=text.index('!['+('第一图' if name=='first.png' else '第二图'))
    attach.append(dict(path=path,start=at,end=text.index(')',at)+1,sha256=sha_file(root/path)))
wire=dict(text=text+'\n\n✅ 第1天·第1条',attachments=attach)
key='release:1:1'
wire_hash=sha(encoded(wire))
reserve=dict(approvedHead=git(root,'rev-parse','HEAD'),state=dict(runtimeSHA256=sha_file(rt)),key=key,wire=wire,intent=dict(type='事务'))
delivery=dict(key=key,reservation='only-local-transport-unit',remoteRef=BRANCH,wire=wire)
def rejects(call,word):
    try: call()
    except (ValueError,svc.e.EvidenceError) as exc:
        assert word in str(exc),exc
        events.append(str(exc))
    else: raise AssertionError(word)
rejects(lambda:svc.deliver(delivery),'没有原样授权预约')
rejects(lambda:svc.reserve(reserve),'无本演练的独立可信输入服务')
msg=student(run,'[测试]这里是实际进入测试收件数据库的学生事件。')
assert svc.find_student(dict(words='[测试]这里是实际进入测试收件数据库的学生事件。'))[0]==msg['id']
with patch.object(svc,'provider_call',return_value=dict(verified=True,payloadSHA256=wire_hash,reservationId=delivery['reservation'])):
    svc.reserve(reserve)
rejects(lambda:svc.deliver(dict(delivery,remoteHead=None,eventSHA256='0'*64)),'独立读回授权')
record=dict(day=1,M=1,类型='事务',正文SHA256=sha(text.encode()),投递SHA256=wire_hash,宿主预留=delivery['reservation'])
event=dict(kind='release',schema=1,key=key,body=text,record=record)
writer=svc.e.Ledger(root)
head=writer.append(event,None)
delivery.update(remoteHead=head,eventSHA256=sha(encoded(event)))
rejects(lambda:svc.deliver(dict(delivery,wire=dict(wire,attachments=attach[::-1]))),'没有原样授权预约')
ack=svc.deliver(delivery)
assert ack['delivered'] and ack['displayedAttachments']==attach and svc.deliver(delivery)==ack
before=sha_file(svc.db)
svc.http.shutdown()
svc2=Service(run,root,bare,'GPT',None,None)
identity=dict(side='GPT',key=key,reservation=delivery['reservation'],eventSHA256=delivery['eventSHA256'],
              payloadSHA256=wire_hash,releaseCommit=head,remoteRef=BRANCH)
recovered=svc2.lookup(identity)
assert recovered['readOnly'] and recovered['receipt']==ack
assert svc2.lookup(dict(identity,key='not-present'))['status']=='unknown'
assert sha_file(svc2.db)==before
with closing(connection(svc2.db,True)) as conn:
    count=conn.execute('select count(*) from delivery').fetchone()[0]
    assert received_range(conn,1,0,[ack])[0][2]==ack
    with closing(sqlite3.connect(':memory:')) as sample:
        conn.backup(sample)
        second_wire=encoded(dict(text='[测试]续段\n\n✅ 第1天·第2条',attachments=[]))
        second_ack=dict(messageId='test-receiver-release:1:2',payloadSHA256=sha(second_wire))
        sample.execute('INSERT INTO delivery VALUES(?,?,?,?,?)',('release:1:2',b'{}',second_wire,
                       sample.execute('SELECT at FROM delivery').fetchone()[0],encoded(second_ack)))
        sample.commit()
        assert [row[0] for row in received_range(sample,1,1,[ack,second_ack])]==[1,2]
        for change in [
            'DELETE FROM media WHERE indexInMessage=0',
            'UPDATE media SET indexInMessage=5 WHERE indexInMessage=0',
            "UPDATE media SET content=x'00' WHERE indexInMessage=1",
        ]:
            sample.execute(change)
            rejects(lambda:received_range(sample,1,1,[ack,second_ack]),'实际附件数量、顺序或字节')
            sample.rollback()
        rejects(lambda:received_range(sample,1,1,[dict(ack,noUnapprovedEvents=False),second_ack]),'原放行的收件回执不同')
assert count==1
png=svc2.screens/'release-1-1.png'
assert png.is_file() and sha_file(png)==ack['readbackScreenshotSHA256']
svc2.http.shutdown()
result=dict(scope='仅收件组件实测；预约来自明确的试验夹具；未使用真实端能力或审单',
            gitHead=head,dbSHA256=before,studentEvent=msg,rows=count,screenshot=str(png),
            screenshotSHA256=sha_file(png),受控收件范围核回=dict(回执=1,原图=2,续段核同日旧实收=True,
              副本旧段附件拒例=3,副本旧段直接回执差异拒例=1),错误拦截=events)
store(run/'结果.json',result)
print(str(run/'结果.json'))
