import importlib.util,json,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path('/workspace/831')
s=importlib.util.spec_from_file_location('audit_tool',ROOT/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
with tempfile.TemporaryDirectory(prefix='tool-audit-',dir='/workspace/scratch/r12') as td:
 t=Path(td);m.ROOT=t
 f=t/'target.json';f.write_text('{"v":1}');a=m.current_target_json('target.json');assert a=={'v':1}
 assert m.current_target_json('target.json') is a
 f.write_text('{"v":2}');b=m.current_target_json('target.json');assert b=={'v':2} and b is not a
 f.write_text('{')
 try:m.current_target_json('target.json')
 except json.JSONDecodeError:pass
 else:raise AssertionError('bad JSON hidden')
 f.write_text('\ufeff{"v":2}',encoding='utf-8');c=m.current_target_json('target.json');assert c=={'v':2} and c is not b
 # 重绑读取以新字节算指针哈希，外层旧内容映射不改变，目标被写回后重算。
 h=m.sha('target.json');ref={'file':'target.json','sha256':h,'jsonPointer':'/v','valueSHA256':'x'}
 assert m.rebind_json(ref,{}, {'target.json':h})==1 and ref['valueSHA256']==m.value_hash(2)
 f.write_text('{"v":3}');h2=m.sha('target.json');ref['sha256']=h2
 assert m.rebind_json(ref,{}, {'target.json':h2})==1 and ref['valueSHA256']==m.value_hash(3)
 # 目标缺失仍抛错误，不借旧缓存给值。
 f.unlink()
 try:m.current_target_json('target.json')
 except FileNotFoundError:pass
 else:raise AssertionError('missing target hidden')
 # 可信当前调用者只用walk_pointer/value_hash读缓存，不修改缓存对象。
 assert 'current_target_json(f)' in (ROOT/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py').read_text()
 def put(rel,obj):
  p=t/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
 (t/'figure.bin').write_bytes(b'unchanged-figure')
 oldcat={'sha256':'old-upstream','goals':['unaltered-content'],'price':200}
 curcat=dict(oldcat,sha256='new-upstream')
 put(m.CATALOG,curcat)
 oldreport={'constructedPublicationBindings':[{'file':'figure.bin','sha256':m.sha('figure.bin')},{'file':m.CATALOG,'sha256':'oldcatsha'}]}
 put('old.json',oldreport)
 reg={'R11ConditionalDepthBinding':{'reportRef':{'file':'old.json','sha256':m.sha('old.json')}}}
 put(m.REGISTRY,reg);(t/m.REGCOPY).parent.mkdir(parents=True,exist_ok=True)
 with patch.object(m,'head_bytes',return_value=json.dumps(oldcat).encode()):m.cmd_attest_r11cond('report.json','GPT 独立测试身份')
 report=json.loads((t/'report.json').read_text());assert report['reviewer']=='GPT 独立测试身份'
 assert report['runtimeApproved'] is False and report['wholeSystemAdmissionApproved'] is False and report['formalClassAuthorized'] is False
 assert report['mechanicalProof']['nonHashContentEqual'] is True
 # 更改实际非哈希正文不可只声明重绑：确保仍拒。
 put(m.REGISTRY,reg);put(m.CATALOG,dict(curcat,price=201))
 with patch.object(m,'head_bytes',return_value=json.dumps(oldcat).encode()):
  try:m.cmd_attest_r11cond('bad-report.json')
  except SystemExit:pass
  else:raise AssertionError('changed content accepted')
 assert not (t/'bad-report.json').exists()
 put(m.CATALOG,curcat);(t/'figure.bin').write_bytes(b'changed-figure')
 with patch.object(m,'head_bytes',return_value=json.dumps(oldcat).encode()):
  try:m.cmd_attest_r11cond('bad-figure-report.json')
  except SystemExit:pass
  else:raise AssertionError('changed figure accepted')
 assert not (t/'bad-figure-report.json').exists()
print(json.dumps({'passed':True,'scope':'SHA缓存按实际字节失效/同SHA复用/坏JSON及缺文件不掩盖/rebind指针新值/显式reviewer/正文与图变化仍拒','repositoryWritten':False},ensure_ascii=False))
