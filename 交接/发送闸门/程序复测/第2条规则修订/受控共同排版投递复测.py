"""仅仓外验证精确学生正文的收件呈现，预约来自组件夹具。"""
import argparse
from contextlib import closing
import json
import zipfile
from pathlib import Path
import sys
from unittest.mock import patch


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('driver',type=Path);p.add_argument('source',type=Path);p.add_argument('published',type=Path)
    a=p.parse_args();sys.path.insert(0,str(a.driver.resolve()))
    from 受控收件 import Service,connection
    from 演练 import Run,initialize
    from 隔离 import BRANCH,RUNTIME,encoded,git,sha,sha_file
    r=Run(initialize(a.source,False)); runtime=sha_file(r.root/RUNTIME)
    service=Service(r.path,r.root,r.bare,'GPT',None,None);g=service.layout_gate
    assert g
    if a.published.suffix=='.zip':
        with zipfile.ZipFile(a.published) as archive:
            raw=archive.read('students/published-fields.json')
    else:
        raw=a.published.read_bytes()
    assert sha(raw)=='9a7537bfd074e5d266cae1bf065b692a538be96d8bf03f67cffb600f701adb5f'
    rows=json.loads(raw);chosen=[q for q in rows if q['file'].endswith('既有主课与补桥逐段投影.json') and q['pointer'] in ('/goals/6/teacherText','/goals/6/guidedPrompt/context/0')]
    assert len(chosen)==2
    first,second='资料/教学备课/首段/教师图解/两商品支出比较.png','资料/教学备课/首段/教师图解/最低费用与剩余支出-R5.png'
    bodies=[q['text'] for q in chosen]+[f'[测试]排版与附件顺序。\n\n![图一]({first})\n\n公式 $a_1=2$。\n\n![图二]({second})']
    writer=g.evidence.Ledger(r.root); parent=None; result=[]; day=299
    for n,body in enumerate(bodies,1):
        key=f'release:{day}:{n}';wire=dict(text=g.printable(body,day,n),attachments=g.attachment_manifest(body)); fingerprint=sha(encoded(wire));
        reservation='test-local-display-'+str(n)
        req=dict(key=key,wire=wire,approvedHead=git(r.root,'rev-parse','HEAD'),state=dict(runtimeSHA256=runtime),intent=dict(type='事务'))
        proof=dict(verified=True,reservationId=reservation,payloadSHA256=fingerprint)
        allocated={}
        def allocate(operation,request):
            assert operation=='reserve-release' and request==req
            return allocated.setdefault(request['key'],dict(proof))
        with patch.object(service,'provider_call',side_effect=allocate):
            assert service.reserve(req)==service.reserve(req)==proof
        with closing(connection(service.db,True)) as c:
            assert len(allocated)==1 and c.execute('SELECT count(*) FROM reservation WHERE key=?',(key,)).fetchone()[0]==1
        record=dict(M=n,day=day,类型='事务',端='GPT',正文SHA256=sha(body.encode()),投递SHA256=fingerprint,宿主预留=reservation)
        event=dict(schema=1,kind='release',key=key,record=record,body=body)
        parent=writer.append(event,parent)
        delivery=dict(key=key,wire=wire,reservation=reservation,remoteHead=parent,remoteRef=BRANCH,eventSHA256=sha(encoded(event)))
        ack=service.deliver(delivery)
        with closing(connection(service.db,True)) as c:
            identity,persisted,receipt=c.execute('SELECT identity,wire,receipt FROM delivery WHERE key=?',(key,)).fetchone()
        assert persisted==encoded(wire) and json.loads(receipt)==ack and service.lookup(json.loads(identity))['receipt']==ack
        with patch.object(service,'provider_call',side_effect=AssertionError('已送达不再预约')),patch.object(service,'render',side_effect=AssertionError('已送达不再渲染')):
            assert service.deliver(delivery)==ack and service.lookup(json.loads(identity))['receipt']==ack
        with closing(connection(service.db,True)) as c:
            assert c.execute('SELECT receipt FROM delivery WHERE key=?',(key,)).fetchone()[0]==receipt
        assert set(ack)=={'delivered','messageId','payloadSHA256','noUnapprovedEvents','displayedAttachments','readbackScreenshotSHA256','environment'}
        assert ack['displayedAttachments']==wire['attachments'] and ack['payloadSHA256']==fingerprint
        evidence=json.loads((service.screens/(key.replace(':','-')+'.显示读回.json')).read_bytes())
        assert evidence['wireSHA256']==fingerprint
        assert all(value['box']==g._FULL_WIDTH[wire['text']][w] and value['visibleProjectionSHA256']==evidence['layoutSourceSHA256'] for w,value in evidence['widths'].items())
        result.append(dict(field=chosen[n-1]['pointer'] if n<3 else '合成双图',bodySHA256=sha(body.encode()),wireSHA256=fingerprint,
            visibleReceipt=evidence,measureWidths=g._FULL_WIDTH[wire['text']],renderedFormulas=len(g.maths(body)),renderedImages=len(wire['attachments']),
            chromeScreenshotSHA256=ack['readbackScreenshotSHA256'],originalWireAndReceiptReadBack=True,reservationCountAfterRetry=1,persistedReceiptBytesPreservedOnRetry=True))
    control='$$\\text{'+'M'*100+'}$$'; key=f'release:{day}:4';wire=dict(text=g.printable(control,day,4),attachments=[])
    req=dict(key=key,wire=wire,approvedHead=git(r.root,'rev-parse','HEAD'),state=dict(runtimeSHA256=runtime),intent=dict(type='事务'))
    with patch.object(service,'provider_call',side_effect=AssertionError('宽公式不得进入有副作用的宿主预约')) as host:
        try:service.reserve(req)
        except ValueError as exc: assert '四宽' in str(exc)
        else:raise AssertionError('宽公式本应拦截')
        host.assert_not_called()
    with closing(connection(service.db,True)) as c:
        assert c.execute('SELECT count(*) FROM reservation WHERE key=?',(key,)).fetchone()[0]==0 and c.execute('SELECT count(*) FROM delivery WHERE key=?',(key,)).fetchone()[0]==0
    service.http.shutdown();service.http.server_close();assert runtime==sha_file(r.root/RUNTIME)
    print(json.dumps(dict(scope='仓外候选，第299日运输组件夹具，实际SQLite、Git、Chromium、原可见文本、数学呈现和有序图验证。无正式封存或授课。',
                          rows=result,longFormula=dict(preReservationRefused=True,upstreamReservationCalls=host.call_count,reserved=0,received=0,originalMeasure=g._FULL_WIDTH[wire['text']]),runtimeSHA256=runtime),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
