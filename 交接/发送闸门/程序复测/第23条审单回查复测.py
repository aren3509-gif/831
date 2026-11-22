"""在无远端隔离检出复测第 23 条审单回查；原生适配器不替换。"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
root=Path(sys.argv[1]).resolve()
entry=Path(__file__).with_name('第23条审单回查.py')
assert not subprocess.check_output(['git','-C',str(root),'remote']).strip(), '须用无远端隔离检出'
runtime=root/'方案/课堂执行/正式课堂运行证据R5.json'
runtime_original=hashlib.sha256(runtime.read_bytes()).hexdigest()
spec=importlib.util.spec_from_file_location('review23',root/'发送闸门.py')
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
with tempfile.TemporaryDirectory(prefix='审单回查试验-',dir=root/'发送闸门') as scratch:
    folder=Path(scratch)
    draft=folder/'试验事务.md'
    original='---\n类型：事务\n写稿人：测试老师\n---\n收到，稍等。\n'.encode()
    draft.write_bytes(original)
    packet=g.make_packet(draft)
    assert not packet['逐项'] and not packet['逐处']
    pool={row['id']:row for row in g.load_json(g.ADD/'考核池.json')['items']}
    answers={}
    for sample in packet['考核']:
        row=pool[sample['id']]
        if not row['坏']:
            answers[row['id']]={'判':'过'}
            continue
        text=sample['片段']
        length=row['锚点长度']
        anchor=next(text[i:i+length] for i in range(len(text)-length+1)
                    if g.sha_text(text[i:i+length])==row['锚点指纹'])
        rule=row['针对条文']
        answers[row['id']]=dict(判='不过',错处原文=anchor,违反条文=[rule],
                                   逐条说明={rule:f'该处原文为{anchor}，按{packet["公共条文目录"][rule]["名称"]}应拦。'})
    review=dict(写稿人=packet['写稿人'],审查者='合成测试人',独立方式='子代理',审查端='GPT',
                草稿SHA256=packet['草稿SHA256'],考核池长度=packet['考核池长度'],考核池前缀SHA256=packet['考核池前缀SHA256'],
                模型='合成占位',强度='合成占位',宿主审查号='合成无此签发',审查序号=1,
                逐项={},逐处={},考核=answers,结论='通过')
    assert not g.validate_review(review,packet,'GPT'),g.validate_review(review,packet,'GPT')
    checks={}
    for title,mutate,needle in (
        ('自审',lambda r:r.update(审查者=r['写稿人']),'写稿人与审查者须不同'),
        ('改稿沿用旧审查',lambda r:draft.write_bytes(original+'改。\n'.encode()),'草稿审查后改过即作废'),
        ('考核判错',lambda r:r['考核'][packet['考核'][0]['id']].update(判='错误测试判定'),'考核'),
        ('缺型号',lambda r:r.pop('模型'),'实际模型、强度'),
        ('无可信原端',lambda r:None,'缺少本端可信原生课堂适配器'),
    ):
        draft.write_bytes(original)
        row=copy.deepcopy(review)
        mutate(row)
        report=folder/('试验事务.审查-'+title+'.json')
        report.write_text(json.dumps(row,ensure_ascii=False,indent=2)+'\n')
        proc=subprocess.run(
            [sys.executable,'-B',str(entry),'--候选',str(root),'--草稿',str(draft.relative_to(root)),
             '--审单',str(report.relative_to(root)),'--端','GPT'],check=False,text=True,capture_output=True)
        result=json.loads(proc.stdout)
        assert proc.returncode==1 and not result['原端通过'], (title,proc,result)
        assert any(needle in reason for reason in result['原因']), (title,proc,result)
        assert result['草稿SHA256']==hashlib.sha256(draft.read_bytes()).hexdigest()
        checks[title]=dict(退出码=proc.returncode,结果=result)
    draft.write_bytes(original)
    assert hashlib.sha256(runtime.read_bytes()).hexdigest()==runtime_original
    print(json.dumps(dict(
        候选提交=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip(),
        测试范围='无远端隔离检出、结构测试草稿及合成审单，真实原生接口无替身；不发起授课或封存。',
        正式运行账SHA256=runtime_original, 有效原生正例=0,项目=checks),ensure_ascii=False,indent=2))
