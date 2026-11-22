"""仅在临时无远端仓库施工。演练宿主按预登记的两种摘要核请求，不签发真实平台审单。"""
import contextlib, copy, importlib.util, io, json, subprocess, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

_fixture_spec = importlib.util.spec_from_file_location('scoped_review_fixture', Path(__file__).with_name('仓外审单逐项回读.py'))
_review_fixture = importlib.util.module_from_spec(_fixture_spec)
_fixture_spec.loader.exec_module(_review_fixture)

src=Path(sys.argv[1]).resolve()
spec=importlib.util.spec_from_file_location('gate_supplement_test',src/'发送闸门.py')
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
e=g.evidence
results={}
def check(name, value):
    results[name]=bool(value)
    assert value,name
def command(*args):
    return subprocess.run(['git',*args],cwd=g.ROOT,check=True,capture_output=True)
def commit(name):
    command('add','.')
    command('-c','user.name=test','-c','user.email=test@invalid','commit','-qm',name)
def seal():
    with contextlib.redirect_stdout(io.StringIO()):
        try: return g.cmd_seal(SimpleNamespace(day=1))
        except (g.GateError,e.EvidenceError): return 1
def packet(question=None,n=1):
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        g.cmd_packet(SimpleNamespace(draft=str(p),n=n,question=question,out=None))
    return json.loads(buf.getvalue())
def q(id,typ='开场'):
    return dict(id=id,types=[typ],anchor='全文',q='请给出明确判断'+id,na=True)
def report(pk,slot,label,kind):
    bad=[x['id'] for x in pk['考核'] if x['id'].startswith('B')][0]
    good=[x['id'] for x in pk['考核'] if x['id'].startswith('G')][0]
    row=dict(写稿人='测试老师',审查者='测试审人'+str(slot),审查端='GPT',审查序号=slot,独立方式='独立会话',
             草稿SHA256=pk['草稿SHA256'],考核池长度=pk['考核池长度'],考核池前缀SHA256=pk['考核池前缀SHA256'],
             模型='试验模型',强度='试验强度',宿主审查号=label,逐项={s['id']:{'判':'不适用','理由':'合成材料中没有对应的情形'} for s in pk['逐项']},
             逐处={},结论='通过',考核={good:{'判':'过'},bad:{'判':'不过','错处原文':'错处','违反条文':['F01'],'逐条说明':{'F01':'这句错处违反测试条文'}}})
    if '补审依据' in pk:row['补审依据']=pk['补审依据']
    f=p.with_name(p.stem+'.'+kind+'-'+label+'.json')
    g.save_json(f,row)
    db[label]=(e.digest(pk),e.digest(row),dict(independent=True,blind=True,runId='运行-'+label,
        reviewerPrincipal='身份-'+str(slot), authorPrincipals=['作者测试账号'],delegatorPrincipal='委托测试账号',
        freshRun=True,challengeId='已签发挑战-'+label,challengeVerified=True,model=row['模型'],effort=row['强度']))
    scoped_reviews[label] = (copy.deepcopy(pk),copy.deepcopy(row))
    return f
def host(side,op,payload):
    if op=='verify-review-semantics':
        ref=payload['review']
        packet, saved=scoped_reviews[ref['reviewId']]
        return _review_fixture.read_test_verdict(g,side,payload,host(side,'verify-review',ref),packet,saved)
    assert side=='GPT' and op=='verify-review'
    a,b,r=db[payload['reviewId']]
    if (a,b)!=(payload['packetSHA256'],payload['reportSHA256']):raise e.EvidenceError('试验宿主：实际原签摘要不同')
    return r
def original():
    return g.load_json(manifest)['items'][0]
def state(ok):
    return not bool(g.supplementary_reviews_missing(ok))
db={}
scoped_reviews={}
real_plan=g.prepared_plan(1)
day_folder=g.PREP/'第01天'
day_open=day_folder/'001-开场.md'
lecture=day_folder/'002-讲解.md'
r1=g.make_packet(day_open,plan=real_plan)
r2=g.make_packet(lecture,plan=real_plan)
actual_rules=g.rules()
old_rules=g.rules
g.rules=lambda:actual_rules
next(q for q in actual_rules['审查项'] if q['id']=='Q-E01')['q']+='临时合成变更'
c1=g.make_packet(day_open,plan=real_plan)
c2=g.make_packet(lecture,plan=real_plan)
check('第1天001实际开场包只标识改动的Q-E01',set(g.changed_questions_since(r1,c1))=={'Q-E01'})
check('第1天002实际讲解包排除仅开场适用的变化',g.changed_questions_since(r2,c2)=={})
qextra=q('Q-临时','开场')
actual_rules['审查项'].append(qextra)
c3=g.make_packet(day_open,plan=real_plan)
check('第1天新增适用问题的原指纹为空',g.changed_questions_since(c1,c3)['Q-临时'][0] is None)
g.rules=old_rules
source_rows=g.append_requirements
both=dict(id='试验第一项', 原话='本次仅试验原范围', 类型=['开场','讲解'], 必含=[], 禁用=[])
replacement=dict(id='试验第二项',原话='只改讲解范围',类型=['讲解'],取代=both['id'],取代按类型=True,必含=[],禁用=[])
g.append_requirements=lambda:[both]
before_open=g.make_packet(day_open,plan=real_plan)
before_lecture=g.make_packet(lecture,plan=real_plan)
g.append_requirements=lambda:[both,replacement]
after_open=g.make_packet(day_open,plan=real_plan)
after_lecture=g.make_packet(lecture,plan=real_plan)
check('正式类型包对未被取代的开场逐项字节相同',before_open['逐项']==after_open['逐项'])
changed=g.changed_questions_since(before_lecture,after_lecture)
check('受影响的讲解包只补替换后新增适用的问题',
      list(changed)==['Q-R-试验第二项'] and changed['Q-R-试验第二项'][0] is None)
legacy=dict(replacement)
legacy.pop('取代按类型')
check('原宿主已登记的无范围标记事件不改解释',g.active_requirements([both,legacy],typ='开场')==[])
g.append_requirements=source_rows
with tempfile.TemporaryDirectory(prefix='831-补审-无远端-') as td:
    g.ROOT=Path(td)
    g.G=g.ROOT/'发送闸门';g.PREP=g.G/'备课';g.SESS=g.G/'会话';g.ADD=g.G/'追加'
    d=g.PREP/'第01天';d.mkdir(parents=True)
    p=d/'001-开场.md';manifest=d/'封存清单.json'
    p.write_text('---\n类型：开场\n写稿人：测试老师\n来源：试验\n阶段：试验\n---\n这是演练的第一个问题。这是演练的第二个问题。\n')
    command('init','-q')
    pool=[dict(id='B'+str(i),片段='错处',坏=True,锚点长度=2,锚点指纹=g.sha_text('错处'),针对条文='F01') for i in range(20)]
    pool += [dict(id='G'+str(i),片段='好例',坏=False) for i in range(4)]
    g.save_json(g.ADD/'考核池.json',dict(items=pool))
    rule=dict(审查项=[q('Q1'),q('Q2'),q('Q3','小结')],术语表=[],审查作答要求='完成独立审查')
    g.rules=lambda:rule
    g.rules_version=lambda *args:e.digest(rule)
    g.public_rule_catalog=lambda r:{'F01':{'名称':'测试条文'}}
    g.registry=lambda:{}
    g.current_items=lambda refresh=False:[]
    g.confirmations=lambda:{}
    g.prepared_plan=lambda day:{p.name:{'kind':'开场','stage':'试验','source':'试验','body':g.read_draft(p)[3]}}
    g.premeasure=lambda *a:None
    g.admitted_equal=lambda *a,**kw:[]
    g.body_checks=lambda *a,**kw:([],0,[])
    g.economics_local=lambda *a:{'失败':[]}
    g.economics_evidence=lambda *a:{'payloadSHA256':'样例'}
    g.project_source=lambda *a:(None,'测试',None,None)
    g.coverage=lambda *a:[]
    e.host_request=host
    for n in [1,2]:report(packet(n=n),n,'原签'+str(n),'审查')
    db['原签2'][2]['challengeId']=db['原签1'][2]['challengeId']
    check('两个不同基础审查运行不能复用一次性挑战',seal()!=0)
    db['原签2'][2]['challengeId']='已签发挑战-原签2'
    check('初版正常封存命令收两份逐字绑定原签',seal()==0)
    commit('试验基线')
    it=original()
    full_packets = {n:packet(n=n) for n in (1,2)}
    rv = g.load_json(p.with_name(p.stem+'.审查-原签1.json'))
    pk = full_packets[1]
    pool_path = g.ADD/'考核池.json'
    original_pool = g.load_json(pool_path)
    enlarged = copy.deepcopy(original_pool)
    enlarged['items'].append(dict(id='池末追加',片段='追加好例',坏=False))
    g.save_json(pool_path,enlarged)
    check('末尾合法追加不改变原包的抽题和有效签单',not g.validate_review(rv,pk,'GPT'))
    changed = copy.deepcopy(enlarged)
    changed['items'][0],changed['items'][1]=changed['items'][1],changed['items'][0]
    g.save_json(pool_path,changed)
    check('即使历史包与审单一致也拒绝原池顺序变化',bool(g.validate_review(rv,pk,'GPT')))
    g.save_json(pool_path,original_pool)
    wrong_packet=copy.deepcopy(pk)
    wrong_packet['考核'][0]['片段']+='改'
    check('原包的考核字句必须符合实际抽取样本',bool(g.validate_review(rv,wrong_packet,'GPT')))
    real_clause='逐项核对真实原句'
    check('后一处完整分句可用作引用',g.clause_aligned(real_clause,'应'+real_clause+'中所述。'+real_clause+'。'))
    check('只有句中片段仍拒绝',not g.clause_aligned(real_clause,'应'+real_clause+'中所述。'))
    rule['审查项'][2]['q']+='仅对小结生效'
    check('不适用类型变化保留旧双签',state(it) and seal()==0)
    rule['审查项'][0]['q']+='第一轮变化'
    rule['审查项'][1]['anchor']='全文'
    rule['审查项'][1]['q']+='另一处变化'
    check('两项变化锁住未重封成品',len(g.supplementary_reviews_missing(it))==2 and seal()!=0)
    pa=packet('Q1',1)
    check('逐项问题包绑定稿件路径哈希与旧新指纹版本',len(pa['逐项'])==1 and set(pa['补审依据'])==set('草稿 草稿SHA256 问题 原版本 新版本 原指纹 新指纹'.split()))
    f=report(pa,1,'甲1','补审')
    check('一个肯定答卷不能覆盖两个问题',seal()!=0)
    f2=report(packet('Q1',2),2,'甲2','补审')
    check('两份答卷只够各自参与的那一项',seal()!=0)
    report(packet('Q2',1),1,'乙1','补审')
    report(packet('Q2',2),2,'乙2','补审')
    check('旁存齐全仍必须整日重封',not state(it))
    for field,old in [('reviewerPrincipal','身份-1'),('runId','运行-甲1'),('blind',False),('independent',False),
                      ('model','另一型号'),('effort','另一档位'),('delegatorPrincipal','身份-2'),
                      ('authorPrincipals',['其他作者','身份-2']),('authorPrincipals',[]),
                      ('challengeId',''),('challengeId','已签发挑战-甲1'),('challengeId','已签发挑战-原签1'),('freshRun',False),('challengeVerified',False)]:
        record=db['甲2'][2];v=record[field];record[field]=old
        check('阻断伪双审-'+field+'-'+str(old),seal()!=0)
        record[field]=v
    for other in ('原签1','乙1'):
        candidate=db['甲2'][2]; saved=candidate['runId'];candidate['runId']=db[other][2]['runId']
        check('阻断复用另一审查运行-'+other,seal()!=0)
        candidate['runId']=saved
    rr=g.load_json(f2)
    for field in ('草稿','草稿SHA256','原指纹','新指纹','原版本','新版本','问题'):
        bad=copy.deepcopy(rr);bad['补审依据'][field]='错配'
        g.save_json(f2,bad)
        check('阻断补审串用-'+field,seal()!=0)
    g.save_json(f2,rr)
    check('两项四份宿主摘要匹配后重封',seal()==0)
    it2=original()
    check('重封后回放原签与四份单问题签单',state(it2) and len(it2['补审'])==4)
    check('重封清单遗漏未提交补审文件时不能开课',not g.sealed_status(1,committed=True)[1])
    planned={g.rel(f) for f in p.parent.glob(p.stem+'.补审-*.json')}
    check('保存计划须含四份未提交补签',len(g.seal_storage_problems(it2))==4 and not g.seal_storage_problems(it2, planned))
    commit('第一次补签')
    check('保存后从Git逐份核回稿件及全部审单',g.sealed_status(1,committed=True)[1])
    rule['审查项'][2]['q']+='再改无关范围'
    check('无关新版本可单独读回旧补审',state(it2) and seal()==0)
    rule['审查项'][0]['q']+='第二轮变化'
    pb=packet('Q1')
    check('第二轮沿用最近已审问题指纹及对应版本',pb['补审依据']['原指纹']==pa['补审依据']['新指纹'] and pb['补审依据']['原版本']==pa['补审依据']['新版本'])
    check('第二轮只锁再受影响的一问',len(g.supplementary_reviews_missing(it2))==1)
    for k in (1,2):report(packet('Q1',k),k,'丙'+str(k),'补审')
    check('第二轮新旧链和另一问有效双签可共同回放',seal()==0 and state(original()) and len(original()['补审'])==6)
    it3=original()
    altered=copy.deepcopy(it3);altered['补审'][0]['新版本']='假版本'
    try:state(altered);blocked=False
    except g.GateError:blocked=True
    check('阻断封存后改补审规则版本',blocked)
    commit('保存第二轮补签')
    manifest.unlink()
    commit('撤下旧版整日清单')
    check('清单撤下后旧签只供追溯，不能据此开课',
          not g.sealed_status(1,committed=True)[1] and g.last_saved_seal(p.parent)['items'][0] == it3)
    p.write_bytes(p.read_bytes()+b'!')
    check('正文一字变化须重新完整双审',seal()!=0)
    preserved={f:f.read_bytes() for f in p.parent.glob(p.stem+'.审查-*.json')}
    for k in (1,2):report(packet(n=k),k,'新全审'+str(k),'审查')
    check('改稿两份新全审重封后重新起算',seal()==0 and not original()['补审'])
    check('撤下清单再重封仍将原两份整审和六份补签留在历史',
          {r['file'] for r in original()['历史审单']} == {r['file'] for r in it3['审查'] + it3['补审']})
    check('另存新全审后所有旧审单逐字保留',all(f.read_bytes()==raw for f,raw in preserved.items()))
    saved_file=next(iter(preserved))
    saved_bytes=saved_file.read_bytes()
    saved_file.write_text('{}')
    check('历史签单被覆盖时整日复验拒绝',not g.sealed_status(1)[1])
    check('新全审写入旧签名路径时重封拒绝',seal()!=0)
    saved_file.write_bytes(saved_bytes)
    commit('改稿新签')
    check('新旧全审单共存时再次封存选中当前两份',seal()==0 and len(original()['审查'])==2)
    before_legacy_files={g.ROOT/row['file']:(g.ROOT/row['file']).read_bytes() for row in original()['审查']}
    before_legacy_db=copy.deepcopy(db)
    before_legacy_scoped=copy.deepcopy(scoped_reviews)
    # 模拟上一格式存在的真实签包序列：签名服务的原始载荷和审单逐字校验。
    stored_legacy={}
    for k in (1,2):
        pk=packet(n=k);pk.pop('规则版本')
        label='新全审'+str(k)
        report(pk,k,label,'审查')
        stored_legacy[label]=pk
    legacy=original()
    for row in legacy['审查']:row.pop('challengeId')
    legacy.pop('原签审查包');legacy.pop('原审规则版本')
    legacy['补审']=[dict(项=['Q1','Q2'],宿主审查号='泛肯定')]
    for row in legacy['审查']:
        row['sha256']=g.sha_file(g.ROOT/row['file'])
    check('旧版无原包但当前可重建时直接核原签',state(legacy))
    rule['审查项'][0]['q']+='第三轮变化'
    def old_host(side,op,payload):
        if op=='read-review-packet':
            return dict(verified=True,packet=stored_legacy[payload['reviewId']])
        return host(side,op,payload)
    e.host_request=old_host
    recovered=g.recover_original_packets(legacy)
    gaps=g.supplementary_reviews_missing(recovered)
    check('旧版原包从签发端取回后只锁一个变化问题',len(gaps)==1 and 'Q1' in gaps[0]['msg'])
    skew=copy.deepcopy(stored_legacy['新全审1']);skew['正文']+='改'
    stored_legacy['新全审1']=skew
    try:g.recover_original_packets(legacy);blocked=False
    except (g.GateError,e.EvidenceError):blocked=True
    check('旧版取回伪原包再次核原签后拒绝',blocked)
    assembler_spec=importlib.util.spec_from_file_location('trial_assembler',src/'发送闸门/日计划组装.py')
    assembler=importlib.util.module_from_spec(assembler_spec);assembler_spec.loader.exec_module(assembler)
    rule['机械检查']=[]
    row=dict(filename='001-开场.md',kind='开场',stage='试验阶段',source='试验来源',body='旧稿正文',
             material_id='试验材料',fields=[])
    planned_day=dict(day=2,items=[row],excluded=[])
    assembler.reconcile_directory(g,2,planned_day,True)
    folder=g.PREP/'第02天';full=folder/'001-开场.审查-试验.json';supp=folder/'001-开场.补审-试验.json'
    full.write_text('旧全审字节');supp.write_text('旧补审字节')
    (folder/'封存清单.json').write_text('{}')
    row['body']='新稿正文'
    assembler.reconcile_directory(g,2,planned_day,True)
    check('仓外备课变稿保留旧全审补审文件原路径原字节',full.read_text()=='旧全审字节' and supp.read_text()=='旧补审字节')
    check('仓外备课后标记旧封存失效并见新正文',not (folder/'封存清单.json').exists() and (folder/'001-开场.md').read_text().endswith('新稿正文'))
    e.host_request=host
    for path, value in before_legacy_files.items():path.write_bytes(value)
    db.update(before_legacy_db)
    scoped_reviews.update(before_legacy_scoped)
    rule['审查项'][0]['q']=rule['审查项'][0]['q'].removesuffix('第三轮变化')
    previous_rules=copy.deepcopy(rule['审查项'])
    original_reviews=original()['审查']
    previous_fp=original()['封存适用审查项']['Q2']
    rule['审查项']=[r for r in rule['审查项'] if r['id']!='Q2']
    check('单独撤题后其余原签仍有效且可不新增签单重封',state(original()) and seal()==0)
    check('重新封存记录适用问题集合且保两份原签',
          'Q2' not in original()['封存适用审查项'] and original()['审查']==original_reviews)
    commit('重封保留其余原签并存撤后有效题目范围')
    rule['审查项']=previous_rules
    check('恢复同字节的旧题也按撤后封存的适用集合重新核这个问题',
          not state(original()) and seal()!=0 and packet('Q2')['补审依据']['原指纹']==previous_fp)
    for k in (1,2):report(packet('Q2',k),k,'回退新增问'+str(k),'补审')
    check('恢复一问只补该问两份新签并复用其余原审',
          seal()==0 and state(original()) and original()['审查']==original_reviews)
print(json.dumps({'范围':'隔离组件及封存、审查包命令；演练签名服务，非平台签发，非正式封存','通过':sum(results.values()),'项目':results},ensure_ascii=False,indent=2))
