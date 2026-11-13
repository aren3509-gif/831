import json,re,copy,hashlib
from pathlib import Path
OUT=Path('/workspace/scratch/r13/linkage_review');D=Path('/workspace/scratch/r13/linkage')
p=json.loads((D/'patch.json').read_text());orig=copy.deepcopy(p)
task='交原(1)的广告费A、销量Q、价格p及逐层求导的全域最优依据，代回原收入与成本核利润；原配方仅作验算。原(2)不属于本轮交付。'
for i in [27,33,34]:p['ops'][i]['value']=task
p['ops'][28]['value']='请学生说明当前所求并接手：'+task+'定位第一处不能成立的解释或第一笔；预设风险仅为只返s没A，不直接诊断。'
p['ops'][29]['value']='回W-M05-L02-S02：Q=15，s=30，A=900，p=175；让学生完成本次原(1)的全部输出和全域最优依据。原(2)仅在另行实际触发时按原身份接续。'
criterion=r'本轮原(1)：\(Q^*=15\)、\(s^*=30\)、\(A^*=900\)、\(p^*=175\)，代回原收入与成本得利润\(675\)。固定\(Q\ge0\)时，\(4Qs-s^2\)对\(s\ge0\)严格凹且唯一最高在\(s=2Q\)；代回\(90Q-3Q^2\)，在\(Q\ge0\)唯一最高为\(Q=15\)，覆盖非负边界。原(2)的勒纳指标仅在另行实际触发时按原身份、范围和计时后接，不作为本轮原(1)通过条件。'
file='资料/教学备课/微观课程实施候选.json';base='/lessons/25/segments/1'
for suffix in ['/barrierExecution/withdrawnRecheck/expectedResponse','/completeGoalCheck/teacherCriterion','/completeGoalCheck/nextDayCheck/criteria']:
 p['ops'].append({'op':'rewrite','file':file,'pointer':base+suffix,'value':criterion})
# TeX allows one-token arguments, but the actual phone framework requires braces on both.
def frac_braces(s):
 def arg(s,pos):
  while pos<len(s) and s[pos].isspace():pos+=1
  if s[pos]=='{':
   start=pos;depth=1;pos+=1
   while depth:
    if s[pos]=='{':depth+=1
    elif s[pos]=='}':depth-=1
    pos+=1
   return s[start:pos],pos
  if s[pos]=='\\':
   m=re.match(r'\\[A-Za-z]+|\\.',s[pos:]);return '{'+m.group()+'}',pos+len(m.group())
  return '{'+s[pos]+'}',pos+1
 start=0;out=''
 while True:
  m=re.search(r'\\frac',s[start:])
  if not m:return out+s[start:]
  n=start+m.start();a,pos=arg(s,n+5);b,end=arg(s,pos)
  out+=s[start:n]+r'\frac'+frac_braces(a)+frac_braces(b);start=end

def rec(x):
 if isinstance(x,str):return frac_braces(x)
 if isinstance(x,list):return [rec(v) for v in x]
 if isinstance(x,dict):return {k:rec(v) for k,v in x.items()}
 return x
for o in p['ops']:
 if o['op']=='rewrite':o['value']=rec(o['value'])
p['ops'][36]['value']=r'质量与社会目标：\(q\in[0,6]\)，\(p=(6-q)m\)，成本为\(m^2\)；企业\((q,m)=(3,\frac{9}{2})\)，社会\((q,m)=(6,9)\)。先对\(m\)求导核凹性与非负边界，再代回用导数符号查\(q\)全域。'
p['note']=p.get('note','')+'；非作者差分复核修正：原(1)范围/当前核答条件闭合，分式双花括号，关键关系数学定界；数学含义不变。'
(OUT/'patch.fixed.json').write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n')
(OUT/'changes.json').write_text(json.dumps({'replacedExistingOps':[27,28,29,33,34,36],'addedPointers':[o['pointer'] for o in p['ops'][58:]],'fractionOnlyOps':[i for i,(a,b) in enumerate(zip(orig['ops'],p['ops'])) if a!=b and i not in [27,28,29,33,34,36]],'sha256':hashlib.sha256((OUT/'patch.fixed.json').read_bytes()).hexdigest()},ensure_ascii=False,indent=2)+'\n')
print((OUT/'changes.json').read_text())
