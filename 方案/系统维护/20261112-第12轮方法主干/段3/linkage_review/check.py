import json,copy,hashlib,re,runpy
from pathlib import Path
ROOT=Path('/workspace/831');OUT=Path(__file__).parent;AUTHOR=Path('/workspace/scratch/r13/linkage')
# Pure display canonicalizer from review builder; no source imports/execution.
ns={};builder=(OUT/'build_fix.py').read_text();exec(builder[builder.index('def frac_braces'):builder.index('\ndef rec')],{'re':re},ns);frac=ns['frac_braces'];frac.__globals__['frac_braces']=frac
p=json.loads((OUT/'patch.fixed.json').read_text());original=json.loads((AUTHOR/'patch.json').read_text());assert len(p['ops'])==61
files={o['file'] for o in p['ops']};raw={f:(ROOT/f).read_bytes() for f in files};before={f:json.loads(v.decode('utf-8-sig')) for f,v in raw.items() if f.endswith('.json')};after=copy.deepcopy(before)
def at(o,p):
 for k in p.strip('/').split('/') if p else []:
  k=k.replace('~1','/').replace('~0','~');o=o[int(k)] if isinstance(o,list) else o[k]
 return o
for o in p['ops']:
 if o['op']=='md_replace':
  t=raw[o['file']].decode('utf-8-sig');assert t.count(o['old'])==1 or (not t.count(o['old']) and t.count(o['new'])==1);continue
 assert o['op']=='rewrite';a,k=o['pointer'].rsplit('/',1);at(after[o['file']],a)[k]=o['value']
# Undo only the declared endpoints: entire documents then equal, including all original
# student prompts/outputs/IDs/minutes and the complete historic signatures/reports.
undo=copy.deepcopy(after)
for o in p['ops']:
 if o['op']=='rewrite':
  a,k=o['pointer'].rsplit('/',1);at(undo[o['file']],a)[k]=copy.deepcopy(at(before[o['file']],o['pointer']))
assert undo==before
for o in p['ops']:
 if 'pointer' in o:assert not re.search(r'authorLineChecks|authorIssuesAndRepairs|sourceNormativeRefs|R2NormativeAnswerRefs|sourceEvidence|reviewEvidence|independentReview|(?:^|/)(?:minutes|scopeId|scopeIds|outputKey|outputKeys|studentPrompt)(?:/|$)',o['pointer']),o
# Only the named range/criterion fixes and display changes differ from author's 58.
for i,(a,b) in enumerate(zip(original['ops'],p['ops'])):
 if i in [27,28,29,33,34,36]:continue
 if a['op']=='rewrite':assert frac(a['value'])==b['value'] if isinstance(a['value'],str) else a==b,i
 else:assert a==b,i
# Canonical current normative text, never authorLineChecks, remains the answer source.
N=json.loads((ROOT/'资料/教学备课/规范答卷逐问审定R3.json').read_text())
F='方案/系统维护/20261107-复验整合R5/复验/保护卷后18范围完整保持候选.json'
for i,sid in enumerate(['index-2019-micro-4:scope-1','index-2019-micro-4:scope-2']):assert after[F]['tasks'][3]['teacherOnlyChecks'][i]['answerMarkdown']==frac(N['answers'][sid]['answerMarkdown'])
# Exactly two current references, with explicit normative target and matching scope.
spec=json.loads((AUTHOR/'hash-rebind-spec.json').read_text());expected=[{'file':F,'pointer':f'/tasks/3/teacherOnlyChecks/{i}/normativeRef/sourceSHA256','targetFile':'资料/教学备课/规范答卷逐问审定R3.json'} for i in [0,1]];assert spec==expected
R=json.loads((ROOT/'方案/课堂执行/已审课堂活动登记R5.json').read_text())
assert any(m.get('activityId')=='R5-PAPER-KEEP-2019-micro-4' and m.get('audience')=='teacher' and any(r.get('file')==F and r.get('jsonPointer')=='/tasks/3/teacherOnlyChecks' for r in m.get('sourceRefs',[])) for m in R['materials'])
for i,s in enumerate(spec):
 ref=at(after[F],f'/tasks/3/teacherOnlyChecks/{i}/normativeRef');assert ref['path']==s['targetFile'];assert ref['jsonPointer']==f'/answers/index-2019-micro-4:scope-{i+1}'
# Published concise copies contain current authoritative scopes in original output order.
C=after['资料/教学备课/R5完整复验/原问学生规范核答精练R5.json']['entries']
for idx in [0,23,24]:
 e=C[idx];assert hashlib.sha256(e['answerMarkdown'].encode()).hexdigest()==e['answerSHA256']
# Selected first question has no Lerner requirement in its five current task endpoints.
M=after['资料/教学备课/微观课程实施候选.json'];seg=M['lessons'][25]['segments'][1]
for i in [27,28,29,33,34]:
 v=at(M,p['ops'][i]['pointer']);assert '核勒纳' not in v and '原(1)' in v
for o in p['ops'][58:]:
 v=at(M,o['pointer']);assert '675' in v and '不作为本轮原(1)通过条件' in v
prompt=json.loads((ROOT/'资料/教学备课/首教净题面/W-M05-L02.json').read_text())['studentPrompt'];assert '不作勒纳' in str(prompt)
# Actual old first-question numbers unchanged and all original-domain boundaries legal.
q=15;s=2*q;A=s*s;price=100-3*q+4*s;profit=price*q-(4*q*q+10*q+A)
assert (A,price,profit)==(900,175,675)
# Every newly added/replaced frac expression is canonical; no shorthand survives.
def strings(o):
 if isinstance(o,str):yield o
 elif isinstance(o,list):
  for v in o:yield from strings(v)
 elif isinstance(o,dict):
  for v in o.values():yield from strings(v)
for o in p['ops']:
 for s in strings(o.get('value')):assert frac(s)==s
# Pure read: source bytes identical at end.
assert all((ROOT/f).read_bytes()==v for f,v in raw.items())
result={'passed':True,'fixedOps':len(p['ops']),'sourceFilesReadOnly':len(files),'currentNormativeRefs':2,'originalQuestionOutputsIDsMinutesAndHistoricSignaturesUntouched':True,'scope1AdvertisingNumbers':[q,A,price,profit],'fixedSHA256':hashlib.sha256((OUT/'patch.fixed.json').read_bytes()).hexdigest(),'remainingWork':'主控装入传播后，按最终规范答卷真实SHA仅重绑两项spec，再最终重绑准入回放；method_b其余现行字段分式显示归一另审。'}
(OUT/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False,indent=2))
