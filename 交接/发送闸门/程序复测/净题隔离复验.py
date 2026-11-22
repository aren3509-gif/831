"""python3 -B 净题隔离复验.py /tmp/无远端候选 [上一轮逐输出核答.py]；不改课件与运行账，不推送。"""
import importlib.util,json,re,subprocess,sys
from collections import Counter
from pathlib import Path
root=Path(sys.argv[1]).resolve()
assert root.is_relative_to('/tmp') and not subprocess.check_output(['git','-C',str(root),'remote']).strip()
s=importlib.util.spec_from_file_location('g',root/'发送闸门.py');g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
reg,rt,R=g.registry(),g.runtime(),g.rules();protected=g.sha_file(root/g.RUNTIME)
def result(x):return [{'代号':h['code'],'原因':h['msg']} for h in x]
def read_dataset():
    grouped=[]
    for f in sorted((root/'发送闸门/备课/第01天').glob('*.md')):
        _,_,h,b=g.read_draft(f)
        if h['类型'] not in ['净题','接手题']: continue
        text,_,_,m=g.project_source(h['来源'],reg,1);assert text==b
        grouped.append((f.name,1,h['类型'],h['来源'],m,b))
    m=g.material_by_id(reg,'R5-GE-R2#WRITE::clean-necessary-task');src='材料 '+m['materialId']+'｜全部主字段'
    return grouped+[('真实第18天交换盒空图',18,'净题',src,m,g.project_source(src,reg,18)[0])]
rows=read_dataset();inventory=[];guard=[]
g.premeasure(x[-1] for x in rows)
for name,day,kind,src,mat,b in rows:
    originals=g.original_sentences(reg,mat) if kind=='净题' else ()
    checks,extra,w=g.body_checks(b,kind,day,R,reg,mat,originals=originals,stage=mat['stageId'],source=src)
    static=g.admitted_equal(src,b,reg,stage=mat['stageId'],day=day)
    live=g.admitted_equal(src,b,reg,live=True,stage=mat['stageId'],day=day)
    assert not static and all(q['code']=='F23' for q in live)
    if day==1: assert not checks
    else: assert {q['code'] for q in checks}=={'F03','F05','F09'}
    inventory.append(dict(稿=name,课程日=day,类型=kind,登记类型=mat['contentType'],材料=mat['materialId'],正文SHA256=g.sha_text(b),
                          双审最低份数=g.required_reviews(kind,extra,True),正文问题=result(checks),静态来源一致=not static,
                          真实当次准入=result(live),有序图=g.attachment_manifest(b),四宽整稿=w['整稿']))
assert Counter(row['登记类型'] for row in inventory if row['课程日']==1)=={'netQuestion':21,'neutralTimerAdministration':1}
mat=next(x[4] for x in rows if x[0].startswith('055'));src='材料 '+mat['materialId']+'｜全部主字段'
text=g.project_source(src,reg,1)[0];orig=g.original_sentences(reg,mat);stage=mat['stageId']
frame='## 题目\n\n'+text+'\n\n## 作答要求\n\n请准备纸笔。'
d18=rows[-1]; clean=g.question_figures(d18[4]); leg=g.attachment_manifest(d18[5])[0]; assert leg['sha256']==next(iter(clean.values()))
teachers=[(m,fi) for m in reg['materials'] if m['activityId'] in {a['activityId'] for a in reg['activities'] if a['day']==1} for fi in g.figure_instructions(m) if m.get('audience')=='teacher']
assert teachers
variants=[('作答要求夹提示',frame+'先画辅助线。','F17'),('标题括注夹提示',frame.replace('## 题目','## 题目（先画辅助线）'),'F17'),('节名夹提示',frame.replace('## 作答要求','## 作答提示'),'F17'),
          ('答案陈述',frame+'正确答案是第二项。','F17'),('附别题学生图',frame+'\n![原题图]('+leg['path']+')','F12')]
for _,fi in teachers:
    path=fi.get('path',fi.get('file'));variants.append(('第1天教师图挪作净题'+str(path),frame+'\n![原题图]('+path+')','F12'))
for label,b,code in variants:
    hits=g.check_net_question(b,R,orig,{})[0]+g.check_images(b,g.question_figures(mat),'净题')
    assert code in {h['code'] for h in hits},(label,hits)
    guard.append(dict(用例=label,结果=result(hits)))
alt=d18[5].replace('![本轮交换盒空图：按上方题面标轴、点和曲线]','![正确答案是第二项]')
assert alt!=d18[5] and g.check_net_question(alt,R,(),clean)[0]
guard.append(dict(用例='真实登记原图的替代文字夹答案',结果=result(g.check_net_question(alt,R,(),clean)[0])))
for label,changes in [('标教师专用',dict(teacherOnly=True)),('禁发学生',dict(sendToStudent=False)),('错阶段',dict(releaseStageId='other')),('标答案图',dict(answerFigure=True))]:
    m=dict(d18[4],figureReleaseInstructions=[dict(g.figure_instructions(d18[4])[0],**changes)])
    fs=g.check_images(d18[5],g.question_figures(m),'净题');assert any(h['code']=='F12' for h in fs)
    guard.append(dict(用例=label,结果=result(fs)))
packet=g.material_by_id(reg,'TEACH:W-A02-L01#R5-FULL-WRITE-P1::clean-ordered-packet')
fields,_=g.material_fields(packet)
assert len(fields)==2
short='材料 '+packet['materialId']+'｜字段 1-1'
fs=g.admitted_equal(short,g.project_source(short,reg,3)[0],reg,stage=packet['stageId'],day=3)
assert '完整保留' in fs[0]['msg']
guard.append(dict(用例='少发第3天真实两字段题面的第二字段',结果=result(fs)))
for a,b in [('x^{2}','x_{2}'),('a^{bc}','a^{b}c'),('x×y','xy')]:
    assert g.canon(a)!=g.canon(b)
guard.append(dict(用例='上下标、分组、乘法原样对照',正确=True))
blank={'day':1,'state':'open','releases':[]}
pending={'day':1,'state':'open','releases':[dict(类型='净题',阶段=stage,M=1,day=1)]}
state={'day':1,'activeAttempts':{stage:{'writeClosed':False,'attemptId':'SIMULATED-OPEN'}},'frozenDrafts':{}}
assert not g.independent_question_problems(reg,state,blank,'净题',stage)
guard.append(dict(用例='模拟真实登记独立attempt已开，可先发正确完整净题',正确=True))
for typ in ('读题核对','答疑','重讲','规范答卷','小结','纯判定'):
    fs=g.independent_question_problems(reg,state,pending,typ,stage)
    assert fs and fs[0]['code']=='F27'
    guard.append(dict(用例='独立题开放时'+typ,结果=result(fs)))
assert not g.independent_question_problems(reg,state,pending,'事务',stage)
assert not g.check_transaction('收到，稍等',True,R,[])
guard.append(dict(用例='开放时合规事务收到稍等',正确=True))
gstage=next(x[4]['stageId'] for x in rows if x[2]=='接手题')
gs=dict(day=1,activeAttempts={gstage:{'attemptId':'SIM-GUIDED','writeClosed':False}})
assert not g.independent_question_problems(reg,gs,dict(pending,releases=[dict(类型='接手题',阶段=gstage)]),'读题核对',gstage)
guard.append(dict(用例='甲型接手中的读题核对',正确=True))
q='## 题目\n\n下列哪一项正确？\nA. 第一项。\nB. 第二项。\nC. 第三项。\nD. 第四项。'
orig={g.canon(v) for v in g.sentences(q)}
assert not g.check_generic(q,R,orig) and not g.check_net_question(q,R,orig,{})[0]
guard.append(dict(用例='四选项程序夹具，无真实题身份',正确=True))
cache={};candidates=[]; markers=re.compile(r'单选|多选|选择题|哪一项|选项|下列[^。\n]{0,35}(?:正确|错误)|选出[^。\n]{0,15}(?:正确|错误)')
materials=[m for m in reg['materials'] if m.get('audience')=='student' and m.get('contentType')=='netQuestion']
for m in materials:
    fields,_=g.material_fields(m,cache);b='\n'.join(x['text'] for x in fields)
    if markers.search(b) or re.search(r'(?:^|[\s；。])[AＡ][.．、:：）)]',b) and re.search(r'[BＢ][.．、:：）)]',b):
        candidates.append(dict(材料=m['materialId'],日=m.get('plannedDay')))
idx=g.load_json(g.INDEX)['members']
idx_candidates=sum(bool(markers.search(' '.join(str(x.get(k,'')) for k in ('completeTask','givenConditions','scopeConditions')))) for x in idx)
regression=g.regression_results()
assert all(x[-1] for x in regression)
evidence={}
if len(sys.argv)>2:
    # 复用原程序到封存核答材料断言止，日结/交接不计入第16条。
    shared=Path(sys.argv[2]); code,sep,_=shared.read_text().partition('# 日结只测')
    assert sep and '封存核答无绑定拒' in code
    evidence_program=code+"\nprint(json.dumps(results,ensure_ascii=False))"
    proof=json.loads(subprocess.check_output([sys.executable,'-B','-c',evidence_program,str(root)]))
    assert all(proof.values())
    evidence=dict(总数=len(proof),结果=proof,原复验脚本SHA256=g.sha_file(shared),边界='复用原始逐输出和规范答卷片段；经济学回执为测试替身。')
assert g.sha_file(root/g.RUNTIME)==protected
print(json.dumps(dict(核心SHA256=g.sha_file(root/'发送闸门.py'),范围='仓外只读R5和静态程序；课堂未开，封存、学生送达和实际独审均为0。开放attempt用明确测试状态。',运行账SHA256=protected,
                     真实材料=inventory,隔离核验=guard,逐输出复用=evidence,回归通过=len(regression),登记净题扫描=len(materials),
                     选择题文本候选=candidates,教师全量训练索引条数=len(idx),历年索引选择题词命中数=idx_candidates,
                     当前结论='未整条通过。第1天静态实际21份全核并另核中性计时；登记内未找到可确认选择题；D18登记图可解码显图，真实整条仍有排版错误，该图不是历年原题图证据；全日实发和逐稿双审尚未发生。'),
                 ensure_ascii=False,indent=2))
