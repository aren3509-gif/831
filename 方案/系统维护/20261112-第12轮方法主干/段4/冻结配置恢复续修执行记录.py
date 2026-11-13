import json,hashlib,importlib.util,subprocess
from pathlib import Path
R=Path('/workspace/831');D=Path('/workspace/scratch/r14');S=R/'方案/系统维护/20261112-第12轮方法主干/段4';F='方案/30天任务配置.json'
original=subprocess.check_output(['git','show','HEAD:'+F],cwd=R);accidental=(D/'accidental-config.json').read_bytes();assert (R/F).read_bytes()==original
sha=lambda x:hashlib.sha256(x).hexdigest();before_runtime=(R/'方案/课堂执行/正式课堂运行证据R5.json').read_bytes();assert sha(before_runtime)=='dbc7e83226e618d2700768ef13d10dec93d214a7d07fe4cf4796f69747b28e81'
def diffs(a,b,p=''):
 if a==b:return []
 if isinstance(a,dict) and isinstance(b,dict) and a.keys()==b.keys():return sum([diffs(a[k],b[k],p+'/'+k) for k in a],[])
 if isinstance(a,list) and isinstance(b,list) and len(a)==len(b):return sum([diffs(x,y,p+'/'+str(i)) for i,(x,y) in enumerate(zip(a,b))],[])
 return [{'pointer':p,'original':a,'accidental':b}]
rows=diffs(json.loads(original),json.loads(accidental));assert len(rows)==52 and all(r['pointer'].startswith('/R5NecessaryUnits/') and r['pointer'].endswith(('/sourceRef/sha256','/sourceRef/valueSHA256')) for r in rows)
s=importlib.util.spec_from_file_location('m',R/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip();seen=json.loads((R/'.git/r12-rebind-seen.json').read_text())[head][F];mapping={h:sha(original) for h in seen if h!=sha(original)};changed={}
for rel in m.binding_set():
 raw=(R/rel).read_bytes()
 if not any(h.encode() in raw for h in mapping):continue
 if rel.endswith('.json'):
  obj,fmt=m.fmt_of(raw);n=m.rebind_json(obj,mapping,{F:sha(original)})
  if n:m.save_json(rel,obj,fmt);changed[rel]=n
 else:
  text=raw.decode('utf-8');new=text
  for h in mapping:new=new.replace(h,sha(original))
  if new!=text:(R/rel).write_text(new);changed[rel]='current hash only'
m.derive_once()
left=[]
for rel in m.binding_set():
 raw=(R/rel).read_bytes()
 if any(h.encode() in raw for h in mapping):left.append(rel)
assert not left and (R/F).read_bytes()==original and (R/m.RUNTIME).read_bytes()==before_runtime
report={'passed':True,'scope':'恢复本段误重绑冻结配置与当前哈希链；运行账/学习事实不变','base':head,'originalConfigurationSHA256':sha(original),'accidentalSHA256':sha(accidental),'restoredConfigurationSHA256':sha((R/F).read_bytes()),'accidentalDifferences':rows,'resumedCurrentBindings':changed,'remainingIntermediateConfigHashes':left,'runtimeSHA256Unchanged':sha(before_runtime),'repairExecution':'首轮已还原配置及大部分当前哈希，在无关JSON非标准格式处保守停止；未重排该文件。续修只解析确含错误中间配置哈希的两当前文件，全部中间哈希消除后再derive/正常重绑。','authority':'配置sourceAuthority明确registration/admission为当前源权威，R5NecessaryUnits不是课堂材料读取入口；最新教材来源仍逐一验证。','guard':'R12工具apply拒写配置，binding_set/propagate/rebind/admit要求冻结课表HEAD原字节；未放宽运行回执。'}
(S/'冻结配置恢复核验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print({'passed':True,'resumedFiles':len(changed),'configAndRuntimeOriginal':True})
