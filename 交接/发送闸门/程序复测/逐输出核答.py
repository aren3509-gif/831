"""就地复测只用 /tmp 无远端候选副本。经济学回执为测试替身；无实际课堂、发送或独审。"""
import copy, importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch
root=Path(sys.argv[1]).resolve()
assert root.is_relative_to('/tmp') and not subprocess.check_output(['git','-C',root,'remote']).strip()
spec=importlib.util.spec_from_file_location('gate',root/'发送闸门.py')
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
reg,rt=g.registry(),g.runtime()
drafts={};g.submission_index(rt,drafts=drafts)
ident,fd=next((k,v) for k,v in drafts.items() if k[0].startswith('TOOL:T08'))
td=Path(tempfile.mkdtemp(dir=root)); results={}
def test(name,result):
    results[name]=bool(result)
    assert result,name
key=ident[0]; original=fd['actualDraft']; items=original.splitlines()
r={'day':1,'M':1,'类型':'事务','阶段':ident[3],'收稿':'文字 sha256='+g.sha_text(original)+' 阶段='+ident[3]}
def record(lines,which=None,questions=None,verdicts=None,typ='纯判定',path='test.md',alter=None):
    body=('【核答】\n' if typ=='纯判定' else '')+'\n'.join(lines)
    raw='---\n类型：'+typ+'\n---\n'+body
    p=td/path;p.write_bytes(raw.encode())
    scope=g.assessment_scope(reg,rt,ident,fd,body)
    keys=scope['注册输出'];q=scope['补核小问']
    def receive(_side,_op,payload):
        claims=[dict(quote=line,outputKey=keys[oi],questionId=q[qi],correct=True,studentVerdict=verdict,
                sourceRef='隔离测试登记',method='测试替身',result='本测试的逐项结论') for line,oi,qi,verdict in zip(lines,
                which if which is not None else [0,0,1],questions if questions is not None else [0,1,2],verdicts or ['correct']*3)]
        return dict(goldId='fixture',sourceEvidenceId='test',verifierRunId='test-run',verifierPrincipal='test-principal',
                    independentOfDraftAndReviews=True,allClaimsAndConditionsVerified=True,boundPayloadSHA256=g.evidence.digest(payload),
                    claimSetSHA256=g.evidence.digest(claims),claims=claims,assessmentSHA256=g.evidence.digest(payload['逐输出核答']))
    with patch.object(g,'native_ok',receive):
        gold=g.economics_evidence(raw,body,typ,ident[4],'当场','GPT',[],scope)
    ev=dict(day=1,M=2,类型=typ,阶段=ident[4],草稿=g.rel(p),草稿SHA256=g.sha_text(raw),正文SHA256=g.sha_text(body),学生原答='冻结稿 '+key,作答绑定=g.binding_fields(ident),经济学核验=gold)
    if alter:alter(ev)
    return ev
def state(rows):
    return dict(day=1,state='日结中',中停=False,segments=[{}],releases=rows)
def evaluation(ck):
    session=state([r,ck]); _,_,checked,errors=g.submission_events(session,rt,reg)
    return ident in checked,errors
lines=[g.CIRCLED[i]+'〈'+x+'〉：对' for i,x in enumerate(items)]
full=record(lines,path='full.md');test('真实T08三小问两注册输出核清',evaluation(full)==(True,[]))
test('A1原登记旧核可发规范答卷',not g.answer_release_problems(state([]),reg,rt,{k:v for k,v in drafts.items() if k[0].startswith('R5-FIRST:A1')}))
test('T08未核禁规范答卷及小结',bool(g.answer_release_problems(state([r]),reg,rt,{ident:fd})))
test('T08逐项核清可发规范答卷及小结',not g.answer_release_problems(state([r,full]),reg,rt,{ident:fd}))
test('只核首项仍待核',not evaluation(record(lines[:1]))[0])
test('只核第一与第三项虽覆盖两注册输出仍拒',not evaluation(record([lines[0],lines[2]],which=[0,1],questions=[0,2]))[0])
test('不同编号重复同一原话仍拒',not evaluation(record([lines[0],lines[1].replace(items[1],items[0]),lines[2]]))[0])
test('同一编号重复仍拒',not evaluation(record([lines[0],lines[1].replace('②','①'),lines[2]]))[0])
test('原题小问编号正确但冒用其他注册输出拒',not evaluation(record(lines,which=[1,0,0]))[0])
test('两处真引文调换所在小问拒',not evaluation(record([g.CIRCLED[i]+'〈'+items[j]+'〉：对' for i,j in enumerate([1,0,2])]))[0])
test('数值子串不能代表该问的完整数值',not evaluation(record([lines[0].replace('1/9','9'),*lines[1:]]))[0])
# 同一学生确实写两次相同的值，在不同的位置分别核验。这里只测机械位置规则。
repeat_text='9\n9\n定义依据'
repbody='【核答】\n①〈9〉：错\n②〈9〉：对\n③〈定义依据〉：漏'
repscope=g.assessment_scope(reg,rt,ident,fd,repbody)
repfd=dict(fd,actualDraft=repeat_text)
task=next(x for x in reg['learningTasks'] if x['taskId']==repscope['任务'])
repscope['小问绑定']=g.historical_question_bindings(task,repscope['补核小问'],repfd)
claimrows=[dict(quote=line,outputKey=row['输出'],questionId=row['小问'],studentVerdict=v,correct=True,
            method='测试',sourceRef='模拟数据',result='逐值测试') for line,row,v in zip(repbody.splitlines()[1:],
            repscope['小问绑定'],['incorrect','correct','unanswered'])]
repgold=dict(full['经济学核验'],assessmentSHA256=g.evidence.digest(repscope),claims=claimrows,claimSetSHA256=g.evidence.digest(claimrows))
g.verify_assessment(dict(类型='纯判定',经济学核验=repgold),repbody,repscope,repfd)
test('不同真实位置的相同数值可分别核答',True)
test('小问不得冒用另一小问',not evaluation(record(lines,questions=[0,0,2]))[0])
test('逐核结果与发文对错不符拒',not evaluation(record(lines,verdicts=['incorrect','correct','correct']))[0])
test('含待核结果不可记全核',not evaluation(record(lines,verdicts=['pending-review','correct','correct']))[0])
test('替换正文指纹拒',not evaluation(record(lines,alter=lambda e:e.update(正文SHA256='0'*64)))[0])
test('借另一冻结稿核验拒',not evaluation(record(lines,alter=lambda e:e['经济学核验'].update(assessmentSHA256='0'*64)))[0])
test('仅引首句以核答反馈登记仍拒',not evaluation(record(['已核第一问。'],typ='核答反馈'))[0])
photoident,photo=next((k,v) for k,v in drafts.items() if k[0].startswith('R5-FIRST:A3'))
photo_scope=g.assessment_scope(reg,rt,photoident,photo,'只读')
test('A3照片稿从权威补核模块取四个小问',len(photo_scope['补核小问'])==4 and len(photo_scope['注册输出'])==1)
photo_body='\n'.join('该问已查阅照片原件 '+q for q in photo_scope['补核小问'])
photo_scope=g.assessment_scope(reg,rt,photoident,photo,photo_body)
photo_claims=[dict(quote=line,outputKey=row['输出'],questionId=row['小问'],studentVerdict='partial',correct=True,
              method='模拟判读',sourceRef='模拟照片指纹',result='分项测试') for line,row in zip(photo_body.splitlines(),photo_scope['小问绑定'])]
photo_gold=dict(full['经济学核验'],assessmentSHA256=g.evidence.digest(photo_scope),claims=photo_claims,claimSetSHA256=g.evidence.digest(photo_claims))
g.verify_assessment(dict(类型='核答反馈',经济学核验=photo_gold),photo_body,photo_scope,photo)
test('照片稿独审核答格式可核齐一注册输出四个小问',True)
sealed=record(['负幂项正确。','分数幂项正确。','零的负幂定义判断正确。'],typ='核答材料',path='sealed.md')
sealed['分稿核答']=[{k:sealed.pop(k) for k in ['学生原答','作答绑定','经济学核验']}]
test('封存反馈逐稿核回实际正文',evaluation(sealed)==(True,[]))
test('封存核答无绑定拒',not evaluation(dict(sealed,分稿核答=[]))[0])
# 日结只测待核/交接局部；其它独立守卫使用程序原状，宿主停课与离线自检在这里隔离。
close=dict(day=1,M=3,类型='收口'); ss=state([r,close])
report=td/'第01天.md'
closing_path=td/'fixture-close.md'
closing_path.write_text('---\n类型：收口\n---\n### 给GPT的改进指令\n无待改项。\n\n### 今晚复习卡\n按已学范围复习。\n')
close.update(草稿=g.rel(closing_path),草稿SHA256=g.sha_file(closing_path))
analysis='\n\n'.join('### '+sector+'\n- 好的：暂无可核证据。\n- 不好的：暂无可核证据。' for sector in ('学生','讲课','系统'))
analysis+='\n\n### 给GPT的改进指令（第1天）\n无待改项。\n'
def end(stop,reportwait):
    ss['中停']=stop
    ss['中停凭据']=dict(kind='用户停课', eventId='模拟停课事件', original='测试停课') if stop else None
    with patch.object(g,'REPORT',td),patch.object(g,'load_session',return_value=ss),patch.object(g,'verified_stop',return_value=stop),patch.object(g,'self_test',return_value=[]):
        facts=g.daily_facts(ss,rt,reg,g.receipt_now(),[] if reportwait=='无' else [reportwait])
        report.write_text('## 漏网问题\n\n- 无\n\n## 交接（事实部分由闸门生成）\n\n'+'\n'.join(facts)+'\n\n## 交接（教师分析与七项指令）\n\n'+analysis)
        return g.dayend_check(stop,[g.rel(report),*g.daily_product_paths(1)])
wait=g.waiting_submissions(ss,rt);test('待核列出准确稿版本',any(ident[5] in w for w in wait))
test('中停交接列出两注册输出与三个确切小问',all(q in wait[0] for q in g.assessment_scope(reg,rt,ident,fd,'')['注册输出']+g.assessment_scope(reg,rt,ident,fd,'')['补核小问']))
with patch.object(g,'current_session',return_value=ss),patch.object(g,'save_session') as store:
    try:
        g.cmd_dayend_start(type('Args',(),dict(stop=False))())
    except g.GateError as exc:
        test('不把待核稿锁在只能发收口事务的日结状态', '待核作答' in str(exc) and not store.called)
    else:
        raise AssertionError('待核时进入了普通日结')
test('普通日结拦已收未核',any('普通日结仍有待核' in x for x in end(False,'、'.join(wait))))
test('中停日报伪称无待核拒',any('日报交接的待核作答' in x for x in end(True,'无')))
test('中停如实列稿和版本可交接',not end(True,'、'.join(wait)))
ss['releases']=[r,full,close]
test('齐核后普通日结通过',not end(False,'无'))
new=copy.deepcopy(rt);new['frozenDrafts'][key]['draftVersionId']='NEW-TEST-VERSION'
test('未收新版本必须报告',any('未收稿' in x for x in g.waiting_submissions(state([]),new)))
prior=state([r]); future=dict(day=2,releases=[dict(full,day=2,M=1,草稿=full['草稿'])])
with patch.object(g,'prior_saved_sessions',return_value=iter([prior])):
    _,_,checked,errors=g.submission_events(future,rt,reg)
    test('次日可核前一天已收稿',ident in checked and not errors)
test('原始运行账字节相同',g.sha_file(root/g.RUNTIME)=='045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529')
print(json.dumps(dict(说明='仓外局部程序样例，经济学回执与停课事件使用测试替身，无实际课堂、投递或独审',核心SHA256=g.sha_file(root/'发送闸门.py'),通过=sum(results.values()),总数=len(results),结果=results),ensure_ascii=False,indent=2))
