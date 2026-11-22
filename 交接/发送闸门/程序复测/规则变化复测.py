"""仓外 Git 裸库与持久 SQLite 收件试验；平台身份及收口审查使用显式协议夹具。"""
import sqlite3,base64,contextlib,copy,hashlib,importlib.util,io,json,shutil,subprocess,sys,tempfile
from pathlib import Path
from types import SimpleNamespace as NS

src=Path(sys.argv[1]).resolve()
records={}
def assert_case(k,v,details=None):
    records[k]={'通过':bool(v),'观察':details}
    assert v,(k,details)
def cmd(*args):
    return subprocess.run(['git',*args],cwd=root,check=True,capture_output=True).stdout.decode().strip()
def entry(*args):
    out=io.StringIO()
    with contextlib.redirect_stdout(out):
        rc=g.main(list(args))
    return rc,out.getvalue()
def test_entry(name,allowed,*args,reason=''):
    rc,output=entry(*args)
    assert_case(name,(rc==0)==allowed and reason in output,output[:250])
def facts():
    return g.evidence.digest({g.rel(f):g.sha_file(f) for base in ('学习记录','手机课堂记录') for f in (root/base).rglob('*') if f.is_file()})
def save_draft(day,kind,body,name):
    p=g.SESS/'草稿'/('第%02d天'%day)/(name+'.md')
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text('---\n类型：'+kind+'\n写稿人：仓外工程试验\n---\n'+body)
    return g.rel(p)
def append(f,row):
    old=g.load_json(g.ADD/f,default={'items':[]})
    old['items'].append(row)
    g.save_json(g.ADD/f,old)
def bind_host(side,op,payload,field='verified'):
    if op=='verify-user-requirement':
        assert payload['words'] in msg
        return {'userMessageId':msg[payload['words']],'original':payload['words'],'boundScopeSHA256':g.evidence.digest(payload['scope']), 'observedAt':'2026-11-22T08:00:00+08:00'}
    if op=='register-requirement-event':
        m=payload['宿主原话号']
        assert m==msg[payload['原话']]
        event_id='试验已登记-'+m
        raw=g.evidence.encoded(payload)
        with contextlib.closing(sqlite3.connect(db)) as conn,conn:
            conn.execute('insert or ignore into requirements values(?,?,?)',(m,event_id,raw))
            assert (raw,)==conn.execute('select event from requirements where id=?',(event_id,)).fetchone()
        return dict(eventId=event_id,boundPayloadSHA256=hashlib.sha256(raw).hexdigest())
    if op=='read-requirement-event':
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
            row=conn.execute('select event from requirements where id=?',(payload['eventId'],)).fetchone()
        if row is None or row[0]!=g.evidence.encoded(payload['event']):raise g.GateError('原登记不能核回')
        return dict(readOnly=True,eventId=payload['eventId'],boundPayloadSHA256=hashlib.sha256(row[0]).hexdigest())
    if op=='verify-dayend-rule-version':
        service['versions'].append(payload['version'])
        return {'attestationId':'试验-'+payload['version'][:10], 'boundPayloadSHA256':g.evidence.digest(payload)}
    if op=='reserve-release':
        def original_event(row, expected):
            actual = dict(row)
            event_id = actual.pop('宿主登记号')
            if expected.get(event_id) != g.evidence.encoded(actual):
                raise g.GateError('试验宿主：预留中的要求与原登记不同')

        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
            saved = dict(conn.execute('select id,event from requirements'))
        for row in payload['pendingRequirements']:
            original_event(row, saved)
        result = dict(reservationId='预留'+payload['key'],payloadSHA256=g.evidence.digest(payload['wire']),
            noUnapprovedEvents=True,studentContextVerified=True,previousImagesVerified=True,currentStageVerified=True,clockVerified=True,requirementsVerified=True)
        proof = payload.get('requirementScopeProof')
        service['reservations'].append((payload['intent']['type'], copy.deepcopy(proof)))
        if proof is not None:
            typ, prefix = proof['type'], proof['requirementPrefix']
            assert typ == payload['intent']['type']
            assert g.evidence.digest(prefix) == payload['state']['requirementsSHA256']
            assert len(prefix) == payload['state']['requirementsCount']
            all_types = set(g.ONSPOT_TYPES + g.SEALED_TYPES + g.NO_REVIEW)
            scopes = {}
            for index, row in enumerate(prefix):
                original_event(row, saved)
                assert row['前缀SHA256'] == g.evidence.digest(prefix[:index])
                declared = set(row['类型']) if row['类型'] else all_types
                old = row.get('取代')
                if old in scopes:
                    if row.get('取代按类型'):
                        scopes[old] = scopes[old] - declared
                        if not scopes[old]:
                            del scopes[old]
                    else:
                        del scopes[old]
                scopes[row['id']] = declared
            assert list(scopes) == [row['id'] for row in payload['pendingRequirements']]
            assert [rid for rid, types in scopes.items() if typ in types] == proof['effectiveRequirementIds']
            if service['scopeReply'] == '错摘要':
                result['boundRequirementScopeSHA256'] = '0'*64
            elif service['scopeReply'] == '核准':
                result['boundRequirementScopeSHA256'] = g.evidence.digest(proof)
        return result
    if op=='deliver-release':
        event=json.loads(subprocess.run(['git','--git-dir',str(bare),'show',payload['releaseCommit']+':event.json'],check=True,capture_output=True).stdout)
        assert event['key']==payload['key'] and g.evidence.digest(event)==payload['eventSHA256']
        raw=g.evidence.encoded(payload['wire'])
        assert g.evidence.digest(payload['wire'])==event['record']['投递SHA256']
        with contextlib.closing(sqlite3.connect(db)) as conn,conn:
            conn.execute('insert into delivery values(?,?,?)',(event['key'],payload['releaseCommit'],raw))
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as reader:
            row=reader.execute('select wire from delivery where id=?',(event['key'],)).fetchone()
        assert bytes(row[0])==raw
        return dict(delivered=True,messageId=payload['key'],payloadSHA256=hashlib.sha256(row[0]).hexdigest(),
            noUnapprovedEvents=True,displayedAttachments=json.loads(row[0])['attachments'])
    if op=='replay-historical-release':
        r=payload['record']
        key='release:%d:%d'%(r['day'],r['M'])
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as reader:
            commit,wire=reader.execute('select oid,wire from delivery where id=?',(key,)).fetchone()
        event=json.loads(subprocess.run(['git','--git-dir',str(bare),'show',commit+':event.json'],check=True,capture_output=True).stdout)
        if event['record']!=r:
            raise g.GateError('仓外回放输入与持久放行不符')
        assert json.loads(wire)['text']==g.printable(event['body'],r['day'],r['M'])
        pack=g.verify_rule_package(payload['rulePackage'])
        assert pack['版本']==r['规则版本'] and g.sha_file(root/'发送闸门.py')==pack['文件SHA256']['发送闸门.py']
        active,loader=g.active_requirements,g.load_json
        def snapshot_json(path,default=None):
            name=g.rel(path) if Path(path).is_absolute() else str(path)
            if name in pack['文件SHA256']:
                data=g.version_bytes(pack,name)
                if data is not None:return json.loads(data)
                if default is not None:return default
            return loader(path,default)
        g.load_json=snapshot_json;g.active_requirements=lambda reqs=None, **kwargs:active(payload['requirementPrefix'] if reqs is None else reqs, **kwargs)
        try:
            failures=g.body_checks(event['body'],r['类型'],r['day'],g.rules(),g.registry(),None,'',r['放行前']['answering'],stage=r['阶段'],source=r['来源'])[0]
            if failures:raise g.GateError('历史字节重跑机械检查失败：'+str(failures))
        finally:g.load_json=loader;g.active_requirements=active
        return dict(reconciledAtOriginalRevision=True,releaseSHA256=g.evidence.digest(r),ruleAttestationId=r.get('日结追加核准',{}).get('attestationId'))
    if op=='replay-economics':return {'verified':True}
    raise AssertionError(op)
with tempfile.TemporaryDirectory(prefix='831-24-仓外-') as td:
    root=Path(td)/'测试检出'
    shutil.copytree(src,root,ignore=shutil.ignore_patterns('.git','__pycache__'))
    bare=Path(td)/'验收.git';subprocess.run(['git','init','--bare','-q',str(bare)],check=True)
    db=Path(td)/'独立收件.sqlite'
    with contextlib.closing(sqlite3.connect(db)) as conn,conn:conn.execute('create table delivery(id text primary key,oid text not null,wire blob not null)')
    with contextlib.closing(sqlite3.connect(db)) as con,con:con.execute('create table requirements(mid text primary key,id text unique,event blob not null)')
    cmd('init','-q');cmd('config','user.email','test@invalid');cmd('config','user.name','规则试验');cmd('remote','add','origin',str(bare));cmd('add','-A');cmd('-c','user.email=test@invalid','-c','user.name=规则试验','commit','-qm','无远端试验基线')
    spec=importlib.util.spec_from_file_location('test_gate_24',root/'发送闸门.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
    before_facts=facts();runtime_sha=g.sha_file(root/g.RUNTIME)
    baseline=g.record_version();chainfile=g.ADD/'规则版本链.json'
    cmd('add',g.rel(chainfile));cmd('-c','user.email=test@invalid','-c','user.name=规则试验','commit','-qm','登记基线规则包')
    service={'versions':[],'reservations':[],'scopeReply':'核准'}
    msg={'以后事务不要说稍等':'课堂测试消息一','更正为事务必须说稍等':'课堂测试消息二','工程范围试验':'课堂测试消息三','以后事务和接手报告须用收到':'课堂测试消息四','只将接手报告更正为稍等':'课堂测试消息五','更正上一项要求的实际适用范围':'课堂测试消息六','以后事务和净题都带收到':'课堂测试消息七','只重定事务的必含项':'课堂测试消息八'}
    # 安装能力、授课权、外部宿主和账本是组件夹具；使用实际规则读取、验前缀、封包、回放及落盘逻辑。
    g.native_ok=bind_host
    g.verify_capability=lambda side:None
    g.hold_authority=lambda side:None
    g.backtrace_problems=lambda:[]
    g.token=lambda:'仓外演练非课堂令牌'
    clock={'day':1,'occupiedMinutes':3}
    g.runtime=lambda:dict(day=clock['day'],occupiedClock=clock)
    g.receipt_now=lambda:{'pendingCandidates':[]}
    g.day_admitted_texts=lambda reg,day:[]
    # 仅收口的独立审查/经济学签发不在本测试范围；不会生成正式审单。
    base_reviews=g.reviews_for
    g.reviews_for=lambda p,r,b,t,n,*a,**kw:([{'file':'仓外演练收口审单','runId':'仓外试验'}],[]) if t=='收口' else base_reviews(p,r,b,t,n,*a,**kw)
    base_econ=g.economics_evidence
    g.economics_evidence=lambda *a:({'goldId':'仓外夹具'} if a[2]=='收口' else base_econ(*a))
    s=g.load_session(1);s.update(state='open',side='GPT',segments=[{'端':'GPT'}]);g.save_session(s)
    ok1=save_draft(1,'事务','收到。','事务一')
    no1=save_draft(1,'事务','稍等。','事务二')
    close=save_draft(1,'收口','今天到这里。','收口')
    test_entry('第1条按旧规则走核命令',True,'核',ok1)
    test_entry('课中禁止更新考核池',False,'考核锚点','--片段','则','--来源','测试',reason='课中不能更新')
    test_entry('可信原话登记新要求',True,'新要求','以后事务不要说稍等','--类型','事务','--禁用','稍等')
    req=g.append_requirements()[0]
    assert_case('登记保留真实消息号和下一编号',req['宿主原话号']==msg[req['原话']] and req['起始编号']==2)
    test_entry('同一要求重试保持原编号',True,'新要求','以后事务不要说稍等','--类型','事务','--禁用','稍等',reason=req['id'])
    assert_case('幂等重试只一行',len(g.append_requirements())==1)
    test_entry('下一条违反新要求被F22拒绝',False,'核',no1,reason='F22')
    test_entry('下一条满足新要求通过',True,'核',ok1)
    test_entry('第二次原话的适用类型拼错即不得生效',False,'新要求','工程范围试验','--类型','不存在',reason='未知消息类型')
    test_entry('未完成处置时阻断下一次放行',False,'核',ok1,reason='尚未逐条处置')
    test_entry('同一原话修正范围解除待处置',True,'新要求','工程范围试验','--类型','小结','--必含','工程范围内容')
    test_entry('登记同时用于事务和接手报告的要求',True,'新要求','以后事务和接手报告须用收到','--类型','事务,接手报告','--必含','收到')
    scoped=g.append_requirements()[-1]
    test_entry('只改接手报告且保事务原要求',True,'新要求','只将接手报告更正为稍等','--类型','接手报告','--必含','稍等',
               '--取代',scoped['id'],'--冲突处置',scoped['id']+'=以新要求为准，原话只更正接手报告')
    assert_case('未被取代的事务保留原登记字节且旧项退出被取代的接手报告',
                scoped in g.active_requirements(typ='事务') and scoped not in g.active_requirements(typ='接手报告')
                and scoped in g.active_requirements())
    # 课外登记的下一日并未生成真实会话或记作开课；只检跨日 F22。
    first_day=g.load_session(1);first_day['state']='closed';g.save_session(first_day)
    cmd('add',g.rel(g.session_path(1)),g.rel(g.ADD/'课中新要求.json'))
    cmd('commit','-qm','跨日演练保存此前会话原件')
    official=list(g.append_requirements())
    event_path=g.ADD/'课中新要求.json'
    fake=dict(official[0],id='伪要求',宿主原话号='伪造',取代=official[0]['id'],原话='无需禁用',禁用=[],前缀SHA256=g.evidence.digest(official))
    fake.pop('宿主登记号')
    g.save_json(event_path,{'items':official+[fake]})
    test_entry('未发生新放行时普通对账也拒绝只追加伪要求',False,'对账','--文件',g.rel(event_path),reason='缺原宿主登记')
    fake['宿主登记号']=official[0]['宿主登记号']
    g.save_json(event_path,{'items':official+[fake]})
    test_entry('冒用真登记号的要求也禁止普通保存',False,'对账','--文件',g.rel(event_path),reason='原登记不能核回')
    try:g.active_requirements();refused=False
    except g.GateError:refused=True
    assert_case('不能先应用冒名要求再等待保存时检查',refused)
    g.save_json(event_path,{'items':official})
    clock['day']=2
    s2=g.load_session(2);s2.update(state='open',side='GPT',segments=[{'端':'GPT'}]);g.save_session(s2)
    no2=save_draft(2,'事务','稍等。','次日事务')
    test_entry('下一课程日继续按同一要求拒绝',False,'核',no2,reason='F22')
    scope2=save_draft(2,'事务','好的。','次日部分取代检查')
    test_entry('跨日后仍拒绝缺被保留必含项的事务',False,'核',scope2,reason='课中新要求必含：收到')
    ok2=save_draft(2,'事务','收到。','次日正例')
    test_entry('跨日后满足保留义务的事务可投递',True,'核',ok2)
    assert_case('本稿义务未改变时宿主请求保旧结构',service['reservations'][-1]==('事务',None))
    s2=g.load_session(2)
    s2['state']='closed';g.save_session(s2)
    # current_session 取最后一个已创建的日文件，本例不再模拟课时倒退。
    s2['state']='open';g.save_session(s2)
    test_entry('拒绝无交集的取代',False,'新要求','更正上一项要求的实际适用范围','--类型','讲解','--必含','稍等','--取代',scoped['id'],reason='适用类型无交集')
    test_entry('修复前次范围请求',True,'新要求','更正上一项要求的实际适用范围','--类型','事务','--必含','收到','--取代',scoped['id'],
               '--冲突处置',scoped['id']+'=以新要求为准，只改已有重合类型')
    test_entry('取代不存在的要求不能生效',False,'新要求','更正为事务必须说稍等','--类型','事务','--必含','稍等','--取代','不存在',reason='实际生效')
    test_entry('直接叠加相反要求不得生效',False,'新要求','更正为事务必须说稍等','--类型','事务','--必含','稍等',reason='相冲突')
    test_entry('显式取代并解决对应冲突',True,'新要求','更正为事务必须说稍等','--类型','事务','--必含','稍等','--取代',req['id'],'--冲突处置',req['id']+'=以新要求为准，学生这次明确更正原话')
    new2=save_draft(2,'事务','收到，稍等。','次日同时保留未撤要求')
    test_entry('取代后原先被拦的事务按新要求通过',True,'核',new2)
    test_entry('宿主登记同时适用事务与净题的测试要求',True,
               '新要求','以后事务和净题都带收到','--类型','事务,净题','--必含','收到')
    rule_two=g.append_requirements()[-1]
    test_entry('按签字范围只取代事务，对净题继续保原事件',True,
               '新要求','只重定事务的必含项','--类型','事务','--必含','收到','--取代',rule_two['id'],
               '--冲突处置',rule_two['id']+'=以新要求为准，只改事务范围')
    original_count=len(g.load_session(2)['releases'])
    for reply in ('缺回绑','错摘要'):
        service['scopeReply']=reply
        test_entry('宿主范围'+reply+'不投递',False,'核',new2,reason='可信宿主未核准本稿按原事件计算的取代范围')
        assert len(g.load_session(2)['releases'])==original_count
    service['scopeReply']='核准'
    test_entry('只排除本稿被取代义务并核回全量原事件后投递',True,'核',new2)
    typ, proof=service['reservations'][-1]
    release=g.load_session(2)['releases'][-1]
    assert_case('实际投递绑定按稿型原事件证明，原宽范围事件保持逐字',
                typ=='事务' and rule_two in proof['requirementPrefix']
                and rule_two['id'] not in proof['effectiveRequirementIds']
                and release['要求范围核准SHA256']==g.evidence.digest(proof))
    close=save_draft(2,'收口','今天到这里。\n\n改进指令：无待改项','收口')
    test_entry('实际日结开始入口',True,'日结开始')
    note='\n'.join(f'{kind}：\n好的：暂无证据。\n不足：暂无证据。' for kind in ('学生','讲课','系统'))+'\n改进指令：无待改项'
    test_entry('仓外日报经正常命令写入当次交接',True,'日报','--分析',note)
    last_req=g.append_requirements()[-1]
    assert_case('本日新要求未转入已确认落点前在日结列出',g.pending_requirement_confirmations(2)==[x['id'] for x in g.append_requirements() if x['天']==2])
    test_entry('指向没有执行的检查不能确认要求',False,'确认对照',last_req['id'],'--检查','Q-假的','--确认人','测试端',reason='实际执行')
    test_entry('日结用原话和取代关系确认实际F22落点',True,'确认对照',last_req['id'],'--确认人','测试端',reason='F22')
    for rid in g.pending_requirement_confirmations(2):
        test_entry('逐个确认额外范围试验要求',True,'确认对照',rid,'--确认人','测试端')
    assert_case('完成确认后本日要求没有遗漏',not g.pending_requirement_confirmations(2))
    sample={'id':'24-日结新增','日':2,'草稿':'---\n类型：收口\n---\n本次示例。','期望':'审查必问 Q-24-日结','来源':'仓外数据化新增例'}
    question={'id':'Q-24-日结','q':'是否已对本次示例逐条查明','anchor':'全文','types':['收口'],'na':False}
    append('回归样例.json',sample)
    # 单独检查新增回归数据，完整既有套件由另列回归证据覆盖。
    original_self=g.self_test
    cases_before=g.load_json(g.ADD/'回归样例.json')['items'][:-1]
    original_regression=g.regression_results
    def differential():
        normal=g.load_json
        def load(path,default=None):
            doc=normal(path,default)
            if Path(path)==g.ADD/'回归样例.json':
                assert doc['items'][:len(cases_before)]==cases_before
                return {'items':doc['items'][len(cases_before):]}
            return doc
        g.load_json=load
        try:return original_regression()
        finally:g.load_json=normal
    g.self_test=lambda:[x[0] for x in g.mapping_problems()]+[i for i,exp,got,ok in differential() if not ok]
    test_entry('日结仅有回归但新增问题未入包不放行',False,'核',close,reason='日结新增落点')
    append('审查项细化.json',question)
    # 当日机械拦截样例也须同时有具体审查问题，且作用于相应稿型。
    staged=g.load_json(g.ADD/'回归样例.json')
    mechanical=dict(sample,id='4-当日漏网',期望='拦 F16',草稿='---\n类型：讲解\n---\n这是一段讲解。')
    staged['items'].append(mechanical)
    for reference in (None, 'Q-24-日结'):
        if reference: mechanical['审查落点']=reference
        g.save_json(g.ADD/'回归样例.json',staged)
        last=differential()[-1]
        assert_case('当日回归拒绝'+('错稿型审查项' if reference else '遗漏审查项'),not last[-1] and '适用的具体审查项' in last[2])
    added_q=dict(question,id='Q-4-标题',q='本段讲解的标题是否明确比较对象？',types=['讲解'])
    append('审查项细化.json',added_q)
    mechanical['审查落点']=added_q['id']
    g.save_json(g.ADD/'回归样例.json',staged)
    last=differential()[-1]
    assert_case('当日漏网原文实际触发目标F16且有相应细化审查项',last[-1] and 'F16' in last[2])
    staged=g.load_json(g.ADD/'回归样例.json')
    deferred=copy.deepcopy(sample);deferred.update(id='24-待程序化',期望='待程序化',七项指令='仓外待办七项',审查落点='Q-24-日结')
    staged['items'].append(deferred);g.save_json(g.ADD/'回归样例.json',staged)
    assert_case('待程序化问题须有当天实际适用的必审Q及交接',all(v[-1] for v in differential()))
    staged['items'][-1].pop('审查落点');g.save_json(g.ADD/'回归样例.json',staged)
    assert_case('只列交接待办没有当天落点即拒绝',not differential()[-1][-1])
    staged['items'].pop();g.save_json(g.ADD/'回归样例.json',staged)
    test_entry('日结新增问题落地后第一次收口可核',True,'核',close)
    first=g.load_session(2)['releases'][-1]
    append('机械规则.json',{'id':'MR24-2','类型':['事务'],'正则':'不合格示例','说明':'日结新增第二处问题'})
    test_entry('未提交第二次追加也能经审核收口',True,'核',close)
    s=g.load_session(2);second=s['releases'][-1];rows=g.load_json(chainfile)['items']
    assert_case('同次保存前两个不同版本依序生效',len(rows)==3 and first['规则版本']!=second['规则版本'] and len(service['versions'])==2)
    assert_case('收口附测试宿主不可串用的版本回执',all(r['日结追加核准']['version']==r['规则版本'] for r in (first,second)))
    check=g.replay_new_releases(s['releases'],{'releases':[]})
    assert_case('旧事务、带范围核准事务与两次新版收口取原包全过程回放',not check,check)
    for case,change in (
            ('需核准的历史记录漏掉摘要',lambda r:r.pop('要求范围核准SHA256')),
            ('需核准的历史记录改写摘要',lambda r:r.update(要求范围核准SHA256='0'*64)),
            ('未改变本稿范围时夹入摘要',lambda r:r.update(要求范围核准SHA256='0'*64))):
        mutated=copy.deepcopy(s['releases'])
        needs_scope=not case.startswith('未改变')
        row=next(row for row in mutated if ('要求范围核准SHA256' in row)==needs_scope)
        change(row)
        readback=g.replay_new_releases(mutated,{'releases':[]})
        assert_case(case+'被实际规则前缀拒绝',
            '第%d条放行的适用要求范围核准与原事件不符'%row['M'] in readback,readback)
    # 已发原件中的核准号必须由回放宿主独立返回。只改回放证明的读回号。
    saved_native=g.native_ok
    def bad_approval(side,op,payload,field='verified'):
        result=saved_native(side,op,payload,field)
        if op=='replay-historical-release':result['ruleAttestationId']='另一核准号'
        return result
    g.native_ok=bad_approval
    bad=g.replay_new_releases(s['releases'],{'releases':[]})
    assert_case('日结核准号串用被历史读回阻止',any('核准号' in x for x in bad),bad)
    g.native_ok=saved_native
    old=copy.deepcopy(g.append_requirements());edited=copy.deepcopy(old);edited[0]['原话']+='改'
    g.save_json(g.ADD/'课中新要求.json',{'items':edited})
    err=g.replay_new_releases(s['releases'],{'releases':[]});assert_case('改原话保留同一ID仍被原文前缀拒绝',any('前缀' in x for x in err),err)
    g.save_json(g.ADD/'课中新要求.json',{'items':old})
    tab=g.load_json(g.ADD/'审查项细化.json');backup=copy.deepcopy(tab);tab['items'][-1]['q']+='改'
    g.save_json(g.ADD/'审查项细化.json',tab)
    test_entry('未保存的前一次追加行被改也拒绝',False,'核',close,reason='逐项追加')
    g.save_json(g.ADD/'审查项细化.json',backup)
    copied=copy.deepcopy(rows);path=next(iter(copied[-1]['差异字节']));copied[-1]['差异字节'][path]=base64.b64encode(b'wrong').decode();g.save_json(chainfile,{'items':copied})
    err=g.replay_new_releases(s['releases'],{'releases':[]});assert_case('规则源字节包被替换无法回放',any('内容' in x for x in err),err)
    g.save_json(chainfile,{'items':rows})
    monitored=g.rules()['监控']['markdown'][0];f=root/monitored;orig=f.read_bytes();f.write_bytes(orig+'\n\n## 临时新增条目\n\n课堂测试新增规则须确认落点。\n'.encode())
    test_entry('直接改受保护监控源不能作为日结追加收口',False,'核',close,reason='先保护装入')
    g.current_items(refresh=True)
    assert_case('新监控条目和节自动进入未确认清单',any(x[1].get('text','').startswith('课堂测试新增规则') and x[0]=='未确认' for x in g.mapping_problems()))
    f.write_bytes(orig)
    # 仓外新增第31天一个活动和一份材料，复用实际第30天净题字节作为合成登记来源。
    s['state']='closed';g.save_session(s);s1=g.load_session(1);s1['state']='closed';g.save_session(s1)
    reg=g.registry();a=next(a for a in reg['activities'] if a['day']==30)
    a2=copy.deepcopy(a);a2['day']=31;a2['activityId']='延期测试活动';st=a2['stages'][0];srcid=st['stageId'];st['stageId']='延期测试阶段'
    item=copy.deepcopy(next(m for m in reg['materials'] if m['stageId']==srcid));item.update(stageId=st['stageId'],activityId=a2['activityId'],materialId='延期测试材料')
    reg['activities'].append(a2);reg['materials'].append(item);g.save_json(root/g.REGISTRY,reg)
    newopen=root/g.OPENING.format(31);newopen.write_bytes((root/g.OPENING.format(30)).read_bytes().replace('第30天'.encode(),'第31天'.encode()))
    test_entry('仓外登记第31天及新增材料通过正常备课入口',True,'备课','31')
    plan=g.load_json(g.PREP/'第31天'/'备课来源.json')
    assert_case('第31天清单从登记取到指定新增材料',any(i['material']=='延期测试材料' for i in plan['items']),[(i['file'],i['material']) for i in plan['items']])
    assert_case('仓外准备尚未双审绝无第31天封存',not (g.PREP/'第31天'/'封存清单.json').exists())
    head,events=g.evidence.Ledger(root).read()
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as reader:
        delivered=reader.execute('select id,oid,wire from delivery order by rowid').fetchall()
    assert_case('临时裸Git授权链与SQLite独立只读收件逐个吻合',len(events)==len(delivered)>0 and all(ev['key']==k and ev['record']['投递SHA256']==hashlib.sha256(w).hexdigest() for ev,(k,oid,w) in zip(events,delivered)),{'head':head,'收件':[(k,oid) for k,oid,w in delivered]})
    assert_case('学习记录和运行账全程原字节一致',facts()==before_facts and g.sha_file(root/g.RUNTIME)==runtime_sha)
print(json.dumps({'范围':'仓外测试宿主、真实临时裸Git和持久SQLite并独立只读读回；核、日结入口、版本包及重放使用候选程序；历史按签包及要求前缀重跑正文机械检查，宿主平台资格/逐项原生审批/经济学签发为夹具；旧回归沿用独立回归证据，日结实跑新增回归。','通过':len(records),'断言':records},ensure_ascii=False,indent=2))
