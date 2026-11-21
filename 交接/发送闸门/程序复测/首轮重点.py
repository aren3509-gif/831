import importlib.util,json,sys,subprocess
from pathlib import Path
root=Path(sys.argv[1]).resolve()
assert root.is_relative_to('/tmp') and not subprocess.check_output(['git','-C',root,'remote']).strip()
sp=importlib.util.spec_from_file_location('g',root/'发送闸门.py');g=importlib.util.module_from_spec(sp);sp.loader.exec_module(g)
R,reg,rt=g.rules(),g.registry(),g.runtime()
rows=[]
def run(id,name,result,expected,pred):
    rows.append(dict(编号=id,输入=name,预期=expected,输出=result,符合=bool(pred(result))))
k,fd=next((k,v) for k,v in rt['frozenDrafts'].items() if k.startswith('TOOL:T08'))
txt=fd['actualDraft']; binding=fd['taskBinding']; full='【核答】\n①〈1/9〉：对\n②〈9〉：对\n③〈没有定义，因为分母不能是0〉：对'
run('7.4-6','T08真实三行原答逐输出判定',g.check_pure_verdict(full,txt,R),'合规原话不因原引中“因为”误拒',lambda r:not r)
for lab,entry in [('只核首输出','【核答】\n①〈1/9〉：对'),('重复同一编号同一原话','【核答】\n①〈1/9〉：对\n①〈1/9〉：对')]:
    fs=g.check_pure_verdict(entry,txt,R)
    rc={'day':1,'M':1,'类型':'事务','阶段':binding['writeStageId'],'收稿':'文字 sha256='+g.sha_text(txt)+' 阶段='+binding['writeStageId']}
    ck={'day':1,'M':2,'类型':'纯判定','阶段':binding['checkStageId'],'学生原答':'冻结稿 '+k,'正文SHA256':g.sha_text(entry)}
    state={'day':1,'state':'open','releases':[rc,ck]}
    result={'内容检查':fs,'新增冻结稿对账':g.answers_vs_checks({},dict(frozenDrafts={k:fd}),state,[]),'待核清单':g.waiting_submissions(state,dict(frozenDrafts={k:fd}))}
    run('7.3-7',lab,result,'至少有一处指出漏核或重复行',lambda x:any(x.values()))
m=next((root/'发送闸门/备课/第01天').glob('002-*.md'));_,_,h,body=g.read_draft(m)
gate=g.class_gate(); original=gate.inspect_current
try:
    for name,model in [('只给允许布尔，不提供当次文字及附件',{}),('返回相异文字及图片序列',dict(studentText='另一些字',attachments=[{'path':'本次取文差异'}]))]:
        gate.inspect_current=lambda **kw:dict(allowed=True,readOnly=True,studentFactsWritten=0,**model)
        result=g.admitted_equal(h['来源'],body,reg,live=True,stage=h['阶段'],day=1)
        run('7.3-11',name,result,'缺本次原样取文或与之不符时拒绝',bool)
finally:gate.inspect_current=original
# 在严格只读、无原生事件/实际发送的进程中运行，对账结果仅针对局部守卫。
print(json.dumps({'核心SHA':g.sha_file(root/'发送闸门.py'),'用例':rows},ensure_ascii=False,indent=2))
