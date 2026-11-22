"""仓外定点复现。沿真实确认、自检、开课与保存对账入口，只替代不在该规则场景范围内的课堂服务。"""
import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

src = Path(sys.argv[1]).resolve()

def main(root):
    settings = json.loads((src/'发送闸门/规则.json').read_text())
    monitor = settings['监控']
    files = set(monitor['markdown']) | set(monitor['节选']) | set(monitor['json']) | set(monitor['三表'])
    files.update(('发送闸门.py','协作同步.py','方案/课堂执行/正式课堂运行证据R5.json',
                  '方案/课堂执行/已审课堂活动登记R5.json','方案/课堂执行/第1天原稿补核答可信接线.py'))
    files.update(path.relative_to(src) for path in (src/'发送闸门').rglob('*')
                 if path.is_file() and path.suffix != '.pyc' and '备课' not in path.parts)
    for name in files:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src/name, p)
    spec = importlib.util.spec_from_file_location('c2_gate',root/'发送闸门.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    subprocess.run(['git','init','-q',str(root)],check=True)
    g.git('config','user.name','仓外复验')
    g.git('config','user.email','test@invalid')

    seen = {}
    def run(*args, rc):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = g.main(list(args))
        seen[' '.join(args[:2]) + ' (#' + str(len(seen)+1) + ')'] = {'退出码':res,'输出':buf.getvalue()[:2000]}
        assert res == rc, (args,buf.getvalue(),res)
        return buf.getvalue()

    p = root/'AGENTS.md'
    baseline = p.read_text() + '\n## 仓外日期优先测试\n\n执行要求（2026-11-21）：事务必须展示收件编号。\n\n执行要求（2026-11-20）：事务务必展示收件编号。\n'
    p.write_text(baseline)
    it = [x for x in g.current_items(refresh=True) if x['section']=='## 仓外日期优先测试']
    assert len(it) == 2
    confirm_file = g.ADD/'对照确认.json'
    # 以两个相容旧条文、该文件各节真实指纹构造已确认前像；后面确认全部走真正 CLI。
    rows = g.load_json(confirm_file)
    for item in it:
        rows['items'].append(dict(id=item['id'],file=item['file'],section=item['section'],
                                  fp=item['fp'],原文=item['text'],检查=['流程'],理由='非消息层：验收前像',
                                  复核='已确认',确认人='仓外前像'))
    def make_sections():
        for section, fp in g.section_fps().items():
            if section.startswith('AGENTS.md｜'):
                yield dict(id='SEC:'+section, fp=fp, 复核='已确认',确认人='仓外前像')
    rows['items'].extend(make_sections())
    g.save_json(confirm_file,rows)
    seal = g.PREP/'第01天'/'封存清单.json'
    seal.parent.mkdir(parents=True)
    seal.write_text('{}')
    g.git('add','-A')
    g.git('commit','-qm','日期及双条文前像')

    # 只改变一个字，将较旧的、相容的“务必”变成相斥的“务不”。
    mutated = baseline.replace('事务务必展示','事务务不展示')
    assert sum(a != b for a,b in zip(baseline,mutated))==1 and len(baseline)==len(mutated)
    p.write_text(mutated)
    new = next(x for x in g.current_items(refresh=True) if '事务务不展示' in x['text'])
    old = it[0]
    assert old['id'] in {x['id'] for x in g.conflict_candidates(new,['流程'])}

    # 不模拟正常开课的签发；原 cmd_open 自检短路应先于任何原生开课命令。
    g.verify_capability = lambda side:None
    g.hold_authority = lambda side:None
    g.remote_session = lambda s, **kwargs:(None,None,[])
    g.backtrace_problems = lambda:[]
    g.token = lambda:'仅仓外测试'
    g.runtime = lambda:{'day':1}
    g.regression_results = lambda:[('对照范围外','过','过',True)]
    g.sealed_status = lambda *a,**kw:([],True,[])
    g.native_ok = lambda *a,**kw: (_ for _ in ()).throw(AssertionError(a))
    g.answers_vs_checks = lambda *a:[]
    g.runtime_vs_releases = lambda *a:[]
    g.timeline_refs = lambda *a:[]
    assert '对照：未确认｜'+new['id'] in run('开课','--原话','开始第1天','--端','GPT',rc=1)
    assert '对照未确认或不合规：未确认｜'+new['id'] in run('对账','--文件','AGENTS.md',rc=1)

    common = ('确认对照',new['id'],'--检查','流程','--理由','非消息层：验收测试','--确认人','仓外复验')
    missing = run(*common,rc=1)
    assert old['id'] in missing and '候选冲突条目' in missing and '改动（旧→新）' in missing
    assert '先问用户' in run(*common,'--冲突处置',old['id']+'=待问用户，待核时间',rc=1)
    def apply(d,rc):
        return run(*common,'--冲突处置',d,rc=rc)
    prefix=old['id']+'=已改成一致，'
    assert '旧编号' in apply(prefix+'仍采用更旧文字未改旧条文',1)
    assert '不是同文件同节' in apply(prefix+'ffffff-0123456789abcdef→'+new['id']+'，不同端均显示',1)
    assert '不在候选中或重复' in run(*common,'--冲突处置',old['id']+'=不冲突，正常理由','--冲突处置',old['id']+'=不冲突，重复说明',rc=1)
    assert '不在候选中或重复' in apply('不存在=不冲突，其他理由',1)
    assert '仍有明确相反' in apply(prefix+it[1]['id']+'→'+new['id']+'，已逐项要求显示而非隐藏',1)
    assert '明确相反' in apply(old['id']+'=不冲突，仍有合理理由',1)
    p.write_text(baseline.replace('事务务必展示','事务必须展示'))
    new=next(x for x in g.current_items(refresh=True) if '2026-11-20' in x['text'] and x['section']=='## 仓外日期优先测试')
    common=('确认对照',new['id'],'--检查','流程','--理由','非消息层：验收测试','--确认人','仓外复验')
    assert '已确认' in apply(prefix+it[1]['id']+'→'+new['id']+'，改后均要求展示收件编号',0)
    assert not any(x['id']==new['id'] for _,x in g.mapping_problems())
    confirmed = g.load_json(confirm_file)
    assert '已清理' in run('确认对照', it[1]['id'], '--删除', '--确认人', '仓外复验', rc=0)
    for section in make_sections():
        run('确认对照', section['id'], '--确认人', '仓外复验', rc=0)
    assert '保存对账通过' in run('对账', '--文件', 'AGENTS.md', rc=0)
    # 回到本案例未提交的确认行，再分别检验篡改。
    g.save_json(confirm_file, confirmed)
    rows=g.load_json(confirm_file)
    rows['items'][-1]['冲突处置'][old['id']]['修订凭据']['优先条文']['fp']='无效指纹'
    g.save_json(confirm_file,rows)
    assert any(x['id']==new['id'] and '冲突处置须重核' in why for why,x in g.mapping_problems())
    for replacement in [None, '初始对照', {}]:
        if replacement is None:
            rows['items'][-1].pop('冲突处置',None)
        else:
            rows['items'][-1]['冲突处置']=replacement
        g.save_json(confirm_file,rows)
        assert any(x['id']==new['id'] and '逐条处置实际候选' in why for why,x in g.mapping_problems())
    # 同批新增优先规则、同时修订旧条，另有相邻的等长替换。
    p.write_text(baseline.replace('事务务必展示','事务必须展示')
                 + '\n生效日期（2026-11-22）：每笔事务均应展示其对应收件号。\n')
    added=next(x for x in g.current_items(refresh=True) if x['text'].startswith('生效日期（2026-11-22）'))
    out=run(*common,'--冲突处置',old['id']+'=不冲突，保留原有要求','--冲突处置',added['id']+'=已改成一致，'+it[1]['id']+'→'+new['id']+'，旧规则现要求与新范围一致',rc=0)
    proof=g.confirmations()[new['id']]['冲突处置'][added['id']]['修订凭据']
    assert proof['优先条来源']=='本批新增' and not any(x['id']==new['id'] for _,x in g.mapping_problems())
    p.write_text(baseline.replace('事务务必展示','每笔事务必须展示').replace('事务必须展示','所有事务必须展示',1)
                 + '\n生效日期（2026-11-22）：每笔事务均应展示其对应收件号。\n')
    adjacent=[i for i in g.current_items(refresh=True) if i['section']=='## 仓外日期优先测试']
    first,second,latest=adjacent
    assert g.resolution_evidence(second,latest,it[1]['id'],second['id'],g.git('rev-parse','HEAD').strip(),
             {i['id']:i for i in g.current_items()})['修改前']['id']==it[1]['id']
    # 按真实 JSON 切条生成的指针和表结构前缀须允许核明确的条文日期。
    leaf = g.monitored_file_items('t.json','{"rules":["生效日期（2026-11-19）：必须记录。"]}',
                {'markdown':[], '节选':{},'json':['t.json'],'三表':[]})[0]
    assert g.conflict_source_date(leaf,'','')[1]=='2026-11-19'
    table = g.monitored_file_items('t.json','{"items":[{"id":"T1","生效日期":"2026-11-18"}]}',
                {'markdown':[], '节选':{},'json':[],'三表':['t.json']})[0]
    assert g.conflict_source_date(table,'','')[1]=='2026-11-18'
    # 真实监控 JSON 文件中，其他条目随后变动，原叶与原表行仍应回到各自引入提交。
    for kind in ('json','三表'):
        f=g.rules()['监控'][kind][0]
        path=root/f
        if kind=='json':
            before={'首条':'事务需要展示编号','另一条':'旧值'}
            after={'首条':'事务需要展示编号','另一条':'新值'}
        else:
            before={'items':[{'id':'T01','problem':'事务需要展示编号'},{'id':'T02','problem':'旧值'}]}
            after={'items':[{'id':'T01','problem':'事务需要展示编号'},{'id':'T02','problem':'新值'}]}
        path.write_text(json.dumps(before,ensure_ascii=False))
        g.git('add','--',f); g.git('commit','-qm','引入原条文')
        origin=g.git('rev-parse','HEAD').strip()
        path.write_text(json.dumps(after,ensure_ascii=False,indent=2))
        g.git('add','--',f); g.git('commit','-qm','仅改另一条及排版')
        base=g.git('rev-parse','HEAD').strip()
        raw=path.read_text()
        items=g.monitored_file_items(f,raw,g.rules()['监控'])
        assert g.conflict_source_date(items[0],base,raw)[2]==origin
        assert g.conflict_source_date(items[1],base,raw)[2]==base
    # 两条声明日期同日，原提交时刻可区分时继续裁决；同日同次提交须待问。
    import os
    from unittest.mock import patch
    mark='\n## 同日比较\n\n'
    older='生效日期（2026-11-18）：事务应打印。'
    newer='生效日期（2026-11-18）：事务应留存编号。'
    for together in (False,True):
        if together:
            older=older.replace('事务','当次事务'); newer=newer.replace('事务','当次事务')
        baseline=p.read_text()+mark.replace('同日比较','同日比较'+str(together))
        p.write_text(baseline+older+'\n'+('\n'+newer+'\n' if together else ''))
        g.git('add','AGENTS.md')
        with patch.dict(os.environ,{'GIT_COMMITTER_DATE':'2026-11-18T09:00:00+08:00'}):
            g.git('commit','-qm','同日旧条引入')
        if not together:
            p.write_text(p.read_text()+'\n'+newer+'\n')
            g.git('add','AGENTS.md')
            with patch.dict(os.environ,{'GIT_COMMITTER_DATE':'2026-11-18T11:00:00+08:00'}):
                g.git('commit','-qm','同日优先条引入')
        base=g.git('rev-parse','HEAD').strip()
        sec='## 同日比较'+str(together)
        prior=[i for i in g.current_items(refresh=True) if i['section']==sec]
        p.write_text(baseline+older.replace('事务应打印','事务应打印并留存编号')+'\n\n'+newer+'\n')
        all_items={i['id']:i for i in g.current_items(refresh=True)}
        edited,kept=[i for i in all_items.values() if i['section']==sec]
        try:
            result=g.resolution_evidence(edited,kept,prior[0]['id'],edited['id'],base,all_items)
        except g.GateError as exc:
            assert together and '原提交时间仍相同' in str(exc), str(exc)
        else:
            assert not together and result['旧条时间'][0]=='原提交时间' and result['同序依据'][0][0][0]=='条文日期'
    print(json.dumps({'程序SHA256': hashlib.sha256((root/'发送闸门.py').read_bytes()).hexdigest(),
                      '普通命令次数': len(seen), '命令': seen, '已核事项': [
                          '较旧条文改反时开课和保存都拦，原文改正并确认后保存通过',
                          '删处置、假初始行、篡改指纹、错号和重复候选均拦',
                          '同批新条文与原条实际修订能联验',
                          'JSON叶和三表行均回查具体条文的原提交',
                          '同日依据再按原提交区分，完全并列留待用户裁决'
                      ]}, ensure_ascii=False, indent=2))

with tempfile.TemporaryDirectory(prefix='试件-') as tmp:
    main(Path(tmp))
