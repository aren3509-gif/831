import json,hashlib,importlib.util,subprocess
from pathlib import Path
R=Path('/workspace/831');D=Path('/workspace/scratch/r14');S=R/'方案/系统维护/20261112-第12轮方法主干/段4';F='方案/30天任务配置.json'
original=subprocess.check_output(['git','show','HEAD:'+F],cwd=R);cur=(R/F).read_bytes();a=json.loads(original);b=json.loads(cur)
def diffs(a,b,p=''):
 if a==b:return []
 if isinstance(a,dict) and isinstance(b,dict) and a.keys()==b.keys():return sum([diffs(a[k],b[k],p+'/'+k) for k in a],[])
 if isinstance(a,list) and isinstance(b,list) and len(a)==len(b):return sum([diffs(x,y,p+'/'+str(i)) for i,(x,y) in enumerate(zip(a,b))],[])
 return [{'pointer':p,'original':a,'accidental':b}]
rows=diffs(a,b)
assert len(rows)==52 and all(x['pointer'].startswith('/R5NecessaryUnits/') and x['pointer'].endswith(('/sourceRef/sha256','/sourceRef/valueSHA256')) and all(isinstance(x[k],str) and len(x[k])==64 for k in ('original','accidental')) for x in rows)
sha=lambda x:hashlib.sha256(x).hexdigest();rt=R/'方案/课堂执行/正式课堂运行证据R5.json';rt_before=rt.read_bytes();assert sha(rt_before)=='dbc7e83226e618d2700768ef13d10dec93d214a7d07fe4cf4796f69747b28e81'
(D/'accidental-config.json').write_bytes(cur)
(R/F).write_bytes(original)
s=importlib.util.spec_from_file_location('r14fix',R/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
seen=json.loads((R/'.git/r12-rebind-seen.json').read_text());head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip();old_hash=sha(original);intermediate=set(seen[head][F])|{sha(cur)};mapping={h:old_hash for h in intermediate if h!=old_hash};changed={}
for rel in m.binding_set():
 raw=(R/rel).read_bytes()
 if rel.endswith('.json'):
  obj,fmt=m.fmt_of(raw);n=m.rebind_json(obj,mapping,{F:old_hash})
  if n:m.save_json(rel,obj,fmt);changed[rel]=n
 else:
  txt=raw.decode('utf-8');new=txt
  for h in mapping:new=new.replace(h,old_hash)
  if new!=txt:(R/rel).write_text(new);changed[rel]='current Markdown SHA only'
m.derive_once()
assert (R/F).read_bytes()==original and rt.read_bytes()==rt_before
report={'passed':True,'scope':'恢复本段工具误改的冻结配置及其当前哈希链；不迁移运行账或学习事实','configurationBeforeAccidentalSHA256':old_hash,'accidentalSHA256':sha(cur),'configurationRestoredSHA256':sha((R/F).read_bytes()),'accidentalDifferences':rows,'restoredCurrentBindings':changed,'intermediateConfigHashes':sorted(intermediate),'runtimeSHA256Unchanged':sha(rt.read_bytes()),'authority':'配置sourceAuthority明确当前来源以registration/admission核实；R5NecessaryUnits构造元数据不由现行课堂消费者读取，当前活动/阶段/材料sourceRefs保持新稿并另逐项实核。','guard':'R12工具禁止apply/propagate/rebind/admit改变冻结配置；排程另走授权与审查，不降低运行一致性检查。'}
(S/'冻结配置恢复核验.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print({'configRestored':old_hash,'accidentalDiffs':len(rows),'currentFilesRebound':len(changed),'runtimeUnchanged':True})
