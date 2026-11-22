"""仅本地Git和SQLite测试宿主。先用正式命令恢复测试接管截图，再运行正常放行入口。"""
import contextlib,copy,io,json,sqlite3,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import 核回本地试具 as helpers
from 仓外占用时钟 import test_clock_receipt
with tempfile.TemporaryDirectory(prefix='831-takeover-receipt-',dir='/tmp') as tmp:
    root=Path(tmp)
    candidate = Path(sys.argv[1]).resolve()
    g, sender, _, _ = helpers.fixture(candidate, root, dict(activities=[], materials=[]), attachments=True)
    original_gate = helpers.read_native_module(candidate / '发送闸门.py', 'takeover_r5_runtime')
    db=root/'test.db'
    with sqlite3.connect(db) as cn:cn.execute('create table receipts(key text primary key, event text not null, ack text not null)')
    reserved=[]; delivered=[]
    def adapter(side,op,payload,field='verified'):
        if op=='reserve-release':
            reserved.append(copy.deepcopy(payload['previousDelivery']))
            proof = dict(reservationId='reserve-'+payload['key'],payloadSHA256=g.evidence.digest(payload['wire']),noUnapprovedEvents=True,
                         studentContextVerified=True,previousImagesVerified=True,currentStageVerified=True,clockVerified=True,requirementsVerified=True,
                         **test_clock_receipt(payload))
            if identity := payload.get('previousImageExpectation'):
                with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as cn:
                    stored = cn.execute('SELECT event,ack FROM receipts WHERE key=?', (identity['key'],)).fetchone()
                event, ack = map(json.loads, stored)
                assert identity == dict(key=event['key'], messageId=ack['messageId'],
                                        payloadSHA256=ack['payloadSHA256'], eventSHA256=g.evidence.digest(event))
                attachments = ack['displayedAttachments']
                assert all(g.sha_file(g.ROOT/item['path']) == item['sha256'] for item in attachments)
                proof['previousImageReadback'] = dict(identity=identity, readOnly=True, displayedAttachments=attachments)
            return proof
        if op=='verify-takeover-delivery':
            event=payload['event']
            with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as cn:
                raw,ack=cn.execute('select event,ack from receipts where key=?',(event['key'],)).fetchone()
            assert json.loads(raw)==event and payload['shotSHA256']==g.sha_file(g.ROOT/'手机课堂记录/测试接管截图.png')
            return dict(json.loads(ack),recoveredAt='2026-11-22T10:00:00Z',verified=True)
        assert op=='deliver-release'
        head,rows=g.evidence.Ledger(g.ROOT).read();event=next(x for x in rows if x['key']==payload['key'])
        assert head==payload['remoteHead'] and g.evidence.digest(event)==payload['eventSHA256']
        mid='test-'+payload['key']
        if payload['key']=='release:1:3':mid='test-release:1:1'
        ack=dict(delivered=True,messageId=mid,payloadSHA256=g.evidence.digest(payload['wire']),noUnapprovedEvents=True,
                 displayedAttachments=payload['wire']['attachments'], **test_clock_receipt(payload, delivery=True))
        delivered.append(payload['key'])
        with sqlite3.connect(db) as cn:cn.execute('insert into receipts values(?,?,?)',(payload['key'],json.dumps(event),json.dumps(ack)))
        return ack
    def settings():
        return patch.multiple(g, class_gate=original_gate.class_gate, native_ok=adapter,
                              verify_capability=lambda side: None, backtrace_problems=lambda: [],
                              receipt_now=lambda: {}, record_version=lambda: 'TEST')
    empty=dict(day=1,side='GPT',state='open',segments=[{'test':1}],releases=[])
    g.save_session(empty)
    def release(text):
        return g.do_release(g.load_session(1),'讲解','TEST',text,'fixture.md',g.sha_text(text),'当场',[],{}, {})
    with settings():release('先前的测试消息\n![图](images/a.png)')
    receiver=root/'fresh'
    helpers.git(root,'clone','--quiet',str(sender),str(receiver))
    helpers.git(receiver,'remote','set-url','origin',str(root/'origin.git'))
    helpers.git(receiver,'config','user.name','Receipt Test')
    helpers.git(receiver,'config','user.email','receipt@example.invalid')
    g=helpers.read_native_module(receiver/'发送闸门.py','takeover_reader')
    start='2026-11-22T12:00:00+08:00'
    at='2026-11-22T12:10:00+08:00'
    claim=dict(actor='GPT',event='claim',at=start,previousHolder=None,reason=None)
    prior=dict(holder='GPT',since=start,sessionHash=g.sha_text('old-lease'),history=[claim])
    helpers.put(receiver,'授课权.json',helpers.dumps(prior));helpers.git(receiver,'add','授课权.json');helpers.git(receiver,'commit','-qm','Test initial lease')
    takeover=dict(actor='GPT',event='takeover',at=at,previousHolder='GPT',reason='test reconnect')
    owner=dict(holder='GPT',since=at,sessionHash=g.sha_text('new-lease'),history=[claim,takeover])
    helpers.put(receiver,'授课权.json',helpers.dumps(owner));helpers.git(receiver,'add','授课权.json');helpers.git(receiver,'commit','-qm','Test takeover fixture')
    helpers.put(receiver,'.git/831-teaching-session',b'new-lease')
    shot='手机课堂记录/测试接管截图.png'; helpers.put(receiver,shot,(receiver/'images/a.png').read_bytes())
    g.save_session(empty)
    with settings():
        output=io.StringIO()
        with contextlib.redirect_stdout(output): assert g.main(['接管补记','--截图',shot,'--编号','1'])==0,output.getvalue()
        restored=g.load_session(1)
        old=copy.deepcopy(restored['接管回执'])
        assert len(old)==1 and not restored.get('投递回执') and old[0]['宿主回执']['displayedAttachments']
        damaged=copy.deepcopy(restored);damaged['接管回执']=[]
        calls=(len(reserved),len(delivered));g.save_session(damaged)
        try:release('不能登账')
        except g.GateError as ex:before=str(ex)
        else:raise AssertionError('残缺账本在预约前未拦')
        assert calls==(len(reserved),len(delivered))
        g.save_session(restored)
        release('接管后的下一条')
        current=g.load_session(1)
        assert old==current['接管回执'] and reserved[-1]==[old[0]['宿主回执']]
        assert len(current['releases'])==2 and len(current['投递回执'])==1
        try:release('测试撞接管消息号')
        except g.GateError as ex:duplicate=str(ex)
        else:raise AssertionError('重复消息号未拦')
        assert '已经对应其他放行' in duplicate and len(g.load_session(1)['releases'])==2 and (receiver/'.git/831-gate-pending.json').is_file()
        print(json.dumps(dict(说明='本地临时Git和SQLite测试宿主，无实际发送',核心SHA256=g.sha_file(receiver/'发送闸门.py'),
            接管测试截图对应消息的有序图数=len(old[0]['宿主回执']['displayedAttachments']),旧接管证据原样=True,正常续发后放行数=len(current['releases']),
            预约使用上条接管回执=True,损坏历史预约前拒因=before,新回执碰撞接管消息号拒因=duplicate),ensure_ascii=False,indent=2))
