import hashlib, importlib.util, json, os, subprocess, sys
from pathlib import Path
root=Path(sys.argv[1]).resolve(); baseline=Path(sys.argv[2]);out=Path(sys.argv[3]);os.chdir(root)
spec=importlib.util.spec_from_file_location('gate_compare',root/'发送闸门.py')
g=importlib.util.module_from_spec(spec);sys.modules[spec.name]=g;spec.loader.exec_module(g)
before=json.loads(baseline.read_bytes()); found=[];unchanged=0
def layout_bad(data): return any(z[1]>z[0] or any(z[2:]) for z in data.values())
for day in range(1,31):
 previous={r['文件']:r for r in before if r['日']==day}
 plan=g.prepared_plan(day);assert set(plan)==set(previous)
 for n,row in plan.items():
  orig=previous[n];assert row['stage']==orig['阶段'] and row['kind']==orig['类型']
  if row['body_sha256']==orig['正文SHA256']:
   unchanged+=1
  else:
   found.append((orig,row))
assert len(found)==24 and unchanged==5215
g.premeasure(r['body'] for _,r in found)
results=[]
for original,row in found:
 hits,md=g.check_width(row['body']); assert len(md['整稿'])==4
 assert layout_bad(original['各宽正文'])
 results.append(dict(日=original['日'],文件=original['文件'],前=original['正文SHA256'],后=row['body_sha256'],原四宽=original['各宽正文'],现四宽=md['整稿'],仍有问题=[v['code'] for v in hits]))
assert sum(x['日']==11 and x['文件']=='045-讲解.md' for x in results)==1
count=sum(not row['仍有问题'] for row in results)
assert count==21
data=dict(代码基线=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),原数=len(before),正文不变=unchanged,正文改变=len(results),改变后四宽全过=count,仍未通过=len(results)-count,逐稿=results)
out.write_text(json.dumps(data,ensure_ascii=False,indent=1)+'\n')
print('原数',len(before),'正文不变',unchanged,'差异',len(results),'四宽全部通过',count,'仍未通过',len(results)-count)
