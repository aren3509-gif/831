"""非作者：隔离样例与实际proof参数token/非frac正文保真核对；不写仓库。"""
import importlib.util,json,re,hashlib
from pathlib import Path
from difflib import SequenceMatcher
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('format_author',HERE/'build.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
cases={
 r'\frac12':r'\frac{1}{2}',
 r'\frac{a}b':r'\frac{a}{b}',
 r'\frac a {b+c}':r'\frac{a}{b+c}',
 r'\frac\alpha\beta':r'\frac{\alpha}{\beta}',
 r'\frac123':r'\frac{1}{2}3',
 r'x^{\frac12}+y_1':r'x^{\frac{1}{2}}+y_1',
 r'\frac{\frac12}{\frac34}':r'\frac{\frac{1}{2}}{\frac{3}{4}}',
 r'\frac{{x}}{y}':r'\frac{{x}}{y}',
 r'\frac{\left\{a\right\}}b':r'\frac{\left\{a\right\}}{b}',
 r'\fraction12 \tfrac12':r'\fraction12 \tfrac12',
 '文字甲\\frac 1 2文字乙':'文字甲\\frac{1}{2}文字乙',
 r'\frac{ x }{ y }':r'\frac{ x }{ y }',
 r'\frac{a_{i}+b^2}{c_{j}}':r'\frac{a_{i}+b^2}{c_{j}}',
 '前文 {不动}\n\\frac{a}2\n后文':'前文 {不动}\n\\frac{a}{2}\n后文',
 r'\frac1\%':r'\frac{1}{\%}',
 r'\frac1\ 2':r'\frac{1}{\ }2',
}
for old,new in cases.items():
 assert m.group_fracs(old)==new,(old,m.group_fracs(old),new)
 assert m.group_fracs(new)==new
for bad in [r'\frac',r'\frac1',r'\frac{a}{b',r'\frac_12',r'\frac1^2']:
 try:m.group_fracs(bad)
 except ValueError:pass
 else:raise AssertionError('缺参数或非安全参数未停止:'+bad)
# Separate token recognizer records the fraction tree: grouped single arguments are normalized,
# but arbitrary surrounding groups/text remain significant. No use of author's atom/group_fracs.
TOK=re.compile(r'\\[A-Za-z]+|\\[^A-Za-z]|[^\\]',re.S)
def lex(x):return TOK.findall(x)
def canonical(x):
 ts=lex(x);n=len(ts)
 def seq(i,end=False):
  out=[]
  while i<n:
   t=ts[i]
   if t=='}':
    if not end:raise AssertionError('unmatched brace')
    return tuple(out),i+1
   if t=='{':
    a,i=seq(i+1,True);out.append(('group',a));continue
   if t=='\\frac':
    a,i=arg(i+1);b,i=arg(i);out.append(('frac',a,b));continue
   out.append(t);i+=1
  if end:raise AssertionError('missing closing brace')
  return tuple(out),i
 def arg(i):
  while i<n and ts[i].isspace():i+=1
  if i>=n:raise AssertionError('missing argument')
  if ts[i]=='{':return seq(i+1,True)
  return (ts[i],),i+1
 return seq(0)[0]
for a,b in cases.items():assert canonical(a)==canonical(b),(a,b)
def leaves(o,p=()):
 if isinstance(o,dict):
  for k,v in o.items():yield from leaves(v,p+(k,))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from leaves(v,p+(i,))
 else:yield p,o
out={'passed':True,'isolatedSamples':len(cases),'rejectSamples':5,'buildSHA256':hashlib.sha256((HERE/'build.py').read_bytes()).hexdigest(),'sourceRepositoryWritten':False}
proof=HERE/'proof.json'
if proof.exists():
 rows=json.loads(proof.read_text());patch=json.loads((HERE/'patch.json').read_text())
 assert len(rows)==len(patch['ops']);changed=0
 for row,op in zip(rows,patch['ops']):
  assert (row['file'],row['pointer'],row['new'])==(op['file'],op['pointer'],op['value'])
  a=dict(leaves(row['old']));b=dict(leaves(row['new']));assert a.keys()==b.keys()
  for p,v in a.items():
   nv=b[p]
   if v==nv:continue
   assert isinstance(v,str) and isinstance(nv,str)
   assert canonical(v)==canonical(nv),(row['file'],row['pointer'],p)
   assert m.group_fracs(v)==nv
   # The formatter cannot rewrite a single nonbrace, nonwhitespace character.
   assert re.sub(r'[{}\s]','',v)==re.sub(r'[{}\s]','',nv)
   changed+=1
  assert not any(k in row['pointer'].lower() for k in ['studentprompt','givenconditions','scopeconditions','formal课堂运行','histor','authorlinechecks'])
 out.update(proofRows=len(rows),changedStringLeaves=changed,proofSHA256=hashlib.sha256(proof.read_bytes()).hexdigest(),patchSHA256=hashlib.sha256((HERE/'patch.json').read_bytes()).hexdigest())
(HERE/'independent-proof.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(out,ensure_ascii=False))
