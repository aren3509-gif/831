"""Only add explicit groups around the two existing TeX fraction arguments.
No slash, symbol, number, operator or word is replaced. Unknown token arity,
unescaped TeX comments, verbatim environments and macro definitions fail.
"""
import re
FRACTION=re.compile(r'\\(?:dfrac|tfrac|frac)(?![A-Za-z])')
ZERO_ARG=set('alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega infty partial nabla ell'.split())
class FractionSyntaxError(ValueError):pass
def grouped(text,start):
 depth=1;i=start+1
 while i<len(text):
  if text[i]=='\\':
   i+=1
   if i<len(text)and not text[i].isalpha():i+=1
   else:
    while i<len(text)and text[i].isalpha():i+=1
   continue
  if text[i]=='{':depth+=1
  elif text[i]=='}':
   depth-=1
   if depth==0:return text[start+1:i],i+1,True
  i+=1
 raise FractionSyntaxError('unclosed fraction argument group')
def atom(text,start):
 i=start
 while i<len(text)and text[i].isspace():i+=1
 if i==len(text):raise FractionSyntaxError('missing fraction argument')
 if text[i]=='{':return grouped(text,i)
 if text[i]=='\\':
  m=re.match(r'\\([A-Za-z]+|[^A-Za-z])',text[i:])
  if not m or m[1]not in ZERO_ARG:raise FractionSyntaxError('unknown or argument-taking ungrouped command near '+text[i:i+30])
  return m[0],i+len(m[0]),False
 if re.fullmatch(r'[A-Za-z0-9\u0370-\u03ff]',text[i]):return text[i],i+1,False
 raise FractionSyntaxError('unsafe ungrouped fraction atom near '+text[i:i+30])
def normalise(text):
 # Narrow standard-TeX domain: comments can change how braces/newlines parse.
 # Reject them before producing any transformation, rather than guessing.
 if FRACTION.search(text):
  for n,ch in enumerate(text):
   if ch!='%':continue
   j=n-1;slashes=0
   while j>=0 and text[j]=='\\':slashes+=1;j-=1
   if slashes%2==0:raise FractionSyntaxError('unescaped percent/comment outside supported TeX domain')
  if re.search(r'\\(?:verb(?:\*|(?=[^A-Za-z]))|(?:newcommand|renewcommand|def|catcode)(?![A-Za-z]))',text) or '\\begin{verbatim}' in text:
   raise FractionSyntaxError('verbatim or macro definitions outside supported TeX domain')
 out=[];i=0;changes=[]
 while True:
  m=FRACTION.search(text,i)
  while m:
   j=m.start()-1;slashes=0
   while j>=0 and text[j]=='\\':slashes+=1;j-=1
   if slashes%2==0:break
   m=FRACTION.search(text,m.end())
  if not m:out.append(text[i:]);break
  out.append(text[i:m.start()]);num,nend,ng=atom(text,m.end());den,dend,dg=atom(text,nend)
  nn,nc=normalise(num);dd,dc=normalise(den)
  old=text[m.start():dend]
  if ng and dg and not nc and not dc:new=old
  else:new=m[0]+'{'+nn+'}{'+dd+'}'
  if old!=new:changes.append({'before':old,'after':new,'sameExistingTeXArguments':True})
  out.append(new);i=dend
 return ''.join(out),changes

def self_check():
 cases=[(r'\frac12',r'\frac{1}{2}'),(r'\frac q2',r'\frac{q}{2}'),(r'\frac{1}{1-\alpha}',r'\frac{1}{1-\alpha}'),(r'\frac\alpha b',r'\frac{\alpha}{b}'),(r'\tfrac95',r'\tfrac{9}{5}'),(r'\frac{\frac12}{x}',r'\frac{\frac{1}{2}}{x}'),(r'\\frac12',r'\\frac12'),(r'\\\frac12',r'\\\frac{1}{2}')]
 for a,b in cases:assert normalise(a)[0]==b,(a,normalise(a),b)
 for a in [r'\frac',r'\frac{a',r'\frac\sqrt{x}y',r'\frac-12', '\\frac{a% }\nb}{c}',r'\frac12 10%',r'\verb|\frac12|',r'\def\frac#1#2{#2}\frac12']:
  try:normalise(a)
  except FractionSyntaxError:pass
  else:raise AssertionError('unsafe atom accepted '+a)
 for a,b in cases:
  assert normalise(normalise(a)[0])[0]==b
 assert normalise(r'\frac12 10\%')[0]==r'\frac{1}{2} 10\%'
 return len(cases)+9
if __name__=='__main__':
 import json
 print(json.dumps({'passed':True,'purpose':'TeX grouping only, not mathematical or slash-format approval','meaningfulCases':self_check()}))
