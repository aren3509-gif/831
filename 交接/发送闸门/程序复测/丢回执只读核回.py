"""用法：python3 -B 丢回执只读核回.py 候选目录；仅临时本地Git和SQLite测试宿主。"""
import contextlib, importlib.util, io, json, sqlite3, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timezone

import 核回本地试具 as helpers
from 仓外占用时钟 import test_clock_receipt
candidate=Path(sys.argv[1]).resolve()
results={}
with tempfile.TemporaryDirectory(prefix='831-receipt-lookup-',dir='/tmp') as tmp:
    root=Path(tmp)
    g, sender, _, _=helpers.fixture(Path(sys.argv[1]).resolve(),root,dict(activities=[],materials=[]),attachments=True)
    h=g.evidence.digest
    body='本地收件单测\n![图](images/a.png)'
    wire=dict(text=g.printable(body,1,1),attachments=g.attachment_manifest(body))
    files=(g.RUNTIME,g.REGISTRY,g.ADMISSION_FILE,g.FIGURES,'images/a.png')
    binding=dict(files={k:g.sha_file(sender/k) for k in files},bodySHA256=g.sha_text(body),attachments=wire['attachments'],rulesVersion='TEST')
    db=root/'host.db'
    with sqlite3.connect(db) as cn:
        cn.execute('create table delivery(key text primary key, identity_blob text not null, receipt_blob text not null)')
    mode=['normal']; counts=dict(deliver=0,lookup=0)
    append = g.evidence.Ledger.append
    def append_and_probe(ledger, event, parent):
        release_commit = append(ledger, event, parent)
        probe = dict(schema=1, kind='probe', key='probe:concurrent', side='GPT')
        append(ledger, probe, release_commit)
        assert append(ledger, event, parent) == release_commit
        return release_commit
    def adapter(side,operation,payload,field='verified'):
        if operation=='reserve-release':
            return dict(reservationId='local-test',payloadSHA256=h(payload['wire']),noUnapprovedEvents=True,
                        studentContextVerified=True,previousImagesVerified=True,currentStageVerified=True,
                        clockVerified=True,requirementsVerified=True, **test_clock_receipt(payload))
        if operation=='deliver-release':
            counts['deliver']+=1
            head,events=g.evidence.Ledger(sender).read()
            commit = payload['releaseCommit']
            event = json.loads(helpers.git(sender,'show',commit+':event.json'))
            assert head == payload['remoteHead'] and helpers.git(sender,'rev-parse',head+'^') == commit
            assert events == [event, dict(schema=1, kind='probe', key='probe:concurrent', side='GPT')]
            assert event['record']['投递SHA256']==h(payload['wire'])
            identity=dict(side=side,key=payload['key'],reservation=payload['reservation'],eventSHA256=h(event),
                          payloadSHA256=h(payload['wire']),releaseCommit=commit,remoteRef=g.evidence.BRANCH)
            receipt=dict(delivered=True,messageId='local-message-44',payloadSHA256=h(payload['wire']),
                         noUnapprovedEvents=True,displayedAttachments=wire['attachments'], **test_clock_receipt(payload, delivery=True))
            with sqlite3.connect(db) as cn:
                cn.execute('insert into delivery values(?,?,?)',(identity['key'],json.dumps(identity),json.dumps(receipt)))
            raise g.GateError('试验：持久收件后丢回执')
        assert operation=='lookup-release'
        counts['lookup']+=1
        if mode[0]=='unknown':return dict(verified=True,readOnly=True,status='unknown')
        if mode[0]=='undelivered':return dict(verified=True,readOnly=True,status='not-delivered')
        with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as cn:
            data=cn.execute('select identity_blob,receipt_blob from delivery where key=?',(payload['key'],)).fetchone()
        identity,receipt=map(json.loads,data)
        if mode[0]=='wrong event':identity['eventSHA256']='0'*64
        if mode[0]=='wrong commit':identity['releaseCommit']='0'*40
        if mode[0]=='wrong reservation':identity['reservation']='another'
        if mode[0]=='wrong wire':receipt['payloadSHA256']='0'*64
        if mode[0]=='wrong display':receipt['displayedAttachments']=[]
        return dict(verified=True,readOnly=mode[0]!='not read only',status='delivered',identity=identity,receipt=receipt)
    g.save_session(dict(day=1,side='GPT',state='open',segments=[{'test':1}],releases=[]))
    recovery=helpers.read_native_module(candidate/'方案/课堂执行/补救槽运行R5.py','recover_lock')
    with patch.multiple(g,native_ok=adapter,verify_capability=lambda side:None,backtrace_problems=lambda:[],
                        receipt_now=lambda:{},record_version=lambda:'TEST',rules_version=lambda:'TEST',
                        class_gate=lambda: SimpleNamespace(recovery=recovery)):
        try:
            with patch.object(g.evidence.Ledger, 'append', append_and_probe):
                g.do_release(g.load_session(1),'讲解','TEST-ADMISSION',body,'fixture.md',g.sha_text(body),'材料 TEST｜字段 1-1',[],{}, {'准入取文':binding})
        except g.GateError as exc: assert '持久收件后丢回执' in str(exc)
        else:raise AssertionError('应丢回执')
        rt = recovery.observe_occupied_time(g.runtime(), datetime.now(timezone.utc).isoformat(),
                                            '仓外收件后的新观察', 'other', '仓外核回前的当前时刻')
        (sender/g.RUNTIME).write_bytes(helpers.dumps(rt))
        assert g.sha_file(sender / g.RUNTIME) != binding['files'][g.RUNTIME]
        j=sender/'.git/831-gate-pending.json'
        assert j.is_file()
        def run():
            out=io.StringIO()
            with contextlib.redirect_stdout(out): rc=g.main(['核回投递'])
            return rc,out.getvalue().strip()
        for condition in ['unknown','undelivered','wrong event','wrong commit','wrong reservation','wrong wire','wrong display','not read only']:
            mode[0]=condition
            before=j.read_bytes()
            rc,msg=run()
            assert rc==1 and j.read_bytes()==before and not g.load_session(1)['releases'] and counts['deliver']==1,(condition,msg)
            results[condition]=msg
        mode[0]='normal'; oldlog=g.local_log_append
        def fail_once(line):raise OSError('模拟本地保存回执后、附加日志前中断')
        with patch.object(g,'local_log_append',fail_once):
            rc,msg=run()
            assert rc==1 and j.exists() and len(g.load_session(1)['releases'])==1 and counts['deliver']==1,msg
            results['核回本地落盘中断']=msg
        rc,msg=run()
        assert rc==0 and not j.exists() and counts['deliver']==1
        results['恢复且不重投']=msg
        before=counts.copy()
        rc,msg=run()
        assert rc==0 and counts==before
        results['重复查询无副作用']=msg
        sess=g.load_session(1)
        head,events=g.evidence.Ledger(sender).read()
        assert sum(row['kind']=='release' for row in events)==len(sess['releases'])==len(sess['投递回执'])==1
        assert sess['投递回执'][0]['messageId']=='local-message-44'
        print(json.dumps(dict(说明='临时本地Git授权及SQLite模拟宿主；lookup使用SQLite只读连接，无真实发送',
                              核心SHA256=g.sha_file(sender/'发送闸门.py'),模拟送达调用=counts['deliver'],
                              只读查询次数=counts['lookup'],日志条数=len(events),回执条数=len(sess['投递回执']),结果=results),ensure_ascii=False,indent=2))
