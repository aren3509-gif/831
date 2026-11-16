"""独立旧源只读3546改前基线；候选未稳定时不apply/admit。"""
import contextlib
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
sys.dont_write_bytecode=True
root=Path('/workspace/831');out=Path('/tmp/831-round2-prep-final');base='77de3b2e56a8e0ea73bb0ede3bcbb504b96c40b6'
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==base
assert not out.exists();out.mkdir()
for side in ('origin','prep'):
 p=out/side;subprocess.check_call(['git','clone','--quiet','--no-hardlinks','--no-checkout',str(root),str(p)]);subprocess.check_call(['git','checkout','--quiet','--detach',base],cwd=p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
run='方案/课堂执行/正式课堂运行证据R5.json';reg='方案/课堂执行/已审课堂活动登记R5.json';cfg='方案/30天任务配置.json';gatefile='方案/课堂执行/R5当前升级准入.json';ver='当前版本.json'
assert sha(root/run)=='876d71e5072b60b4252147f12b6ba93e2c893987f482a934c3ef3d88c6855848'
control=json.loads((root/gatefile).read_bytes());names={run,reg,cfg,gatefile,ver}|{p for p in control['approvedSourceHashes'] if p.endswith('.py')}
context={p:sha(root/p) for p in sorted(names)}
assert all(sha(out/'origin'/p)==digest for p,digest in context.items())
with contextlib.chdir(out/'origin'):
 spec=importlib.util.spec_from_file_location('original_before_replay',Path.cwd()/'方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);g=m.load_gate_module();admission,results=m.replay(g)
assert admission['allowed'] and len(results)==3546 and all(isinstance(v,list) and v==sorted(set(v)) and not any(e.startswith('EXC:') for e in v) for v in results.values())
assert all(sha(root/p)==digest for p,digest in context.items())
(out/'baseline.json').write_text(json.dumps(dict(runtimeSHA256=context[run],sourceCommit=base,results=results),ensure_ascii=False,indent=2)+'\n')
(out/'prebase-context.json').write_text(json.dumps(dict(baseCommit=base,observedHashes=context,readOnly=True,sourceRootsUnchanged=True,requiredRevalidationBeforeApply=True),ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(passed=True,requests=len(results),allowed=sum(not v for v in results.values()),runtimeSHA256=context[run],sourceCommit=base,rootFactsWritten=False),ensure_ascii=False))
