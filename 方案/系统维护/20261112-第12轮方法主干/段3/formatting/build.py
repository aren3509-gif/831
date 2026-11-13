"""只将本批当前字段中TeX frac的两个参数显式分组，不改参数token或其他文字。"""
import json,re,hashlib
from pathlib import Path
ROOT=Path('/workspace/831')
OUT=Path(__file__).resolve().parent
CMD=re.compile(r'\\frac(?![A-Za-z])\s*')

def atom(text,i):
 while i<len(text) and text[i].isspace():i+=1
 if i>=len(text):raise ValueError('frac缺参数')
 if text[i]=='{':
  start=i+1;depth=1;j=start
  while j<len(text):
   if text[j]=='\\' and j+1<len(text) and text[j+1] in '{}':j+=2;continue
   if text[j]=='{':depth+=1
   elif text[j]=='}':
    depth-=1
    if depth==0:return text[start:j],j+1
   j+=1
  raise ValueError('frac参数未闭合')
 if text[i]=='\\':
  m=re.match(r'\\(?:[A-Za-z]+|.)',text[i:])
  if not m:raise ValueError('frac转义参数错误')
  return m.group(),i+len(m.group())
 if text[i] in '}_^':raise ValueError('frac参数不是可安全分组的token')
 return text[i],i+1

def group_fracs(text):
 out=[];end=0
 for m in CMD.finditer(text):
  if m.start()<end:continue
  a,i=atom(text,m.end());b,j=atom(text,i)
  out.append(text[end:m.start()]);out.append('\\frac{'+group_fracs(a)+'}{'+group_fracs(b)+'}')
  end=j
 out.append(text[end:])
 return ''.join(out)

def transform(o):
 if isinstance(o,str):return group_fracs(o)
 if isinstance(o,list):return [transform(x) for x in o]
 if isinstance(o,dict):return {k:(v if 'histor' in k.lower() or k in {'authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs'} else transform(v)) for k,v in o.items()}
 return o

def ptr(o,p):
 for k in p.strip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');o=o[int(k)] if isinstance(o,list) else o[k]
 return o

def main():
 base=ROOT/'方案/系统维护/20261112-第12轮方法主干/待装入候选'
 files=[base/p for p in json.loads(Path('/workspace/scratch/r13/selected.json').read_text()) if p!='tools/patch.json']
 files += [Path('/workspace/scratch/r13/tools_audit/patch.fixed.json'),Path('/workspace/scratch/r13/linkage_review/patch.fixed.json')]
 keys=set()
 for f in files:
  for op in json.loads(f.read_text())['ops']:
   if op['op'] in ('rewrite','set-new') and op['file'].endswith('.json'):keys.add((op['file'],op['pointer']))
 cache={};ops=[];proof=[]
 for f,p in sorted(keys):
  if f not in cache:cache[f]=json.loads((ROOT/f).read_text(encoding='utf-8-sig'))
  old=ptr(cache[f],p);new=transform(old)
  if old!=new:
   # canonical grouping is idempotent and leaves all non-frac text/token contents intact.
   assert transform(new)==new,(f,p)
   ops.append({'op':'rewrite','file':f,'pointer':p,'value':new})
   proof.append({'file':f,'pointer':p,'old':old,'new':new})
 (OUT/'patch.json').write_text(json.dumps({'lesson':'本批数学显示分式显式分组','note':'仅TeX frac双参数花括号；不改数学token/文字/题面','ops':ops},ensure_ascii=False,indent=1)+'\n')
 (OUT/'proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=1)+'\n')
 print('显示分组字段',len(ops))
if __name__=='__main__':main()
