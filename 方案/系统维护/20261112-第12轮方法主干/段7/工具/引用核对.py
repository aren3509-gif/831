import gzip
"""Read-only provenance-aware source audit. JSON to stdout only; no writes, imports of repo code, or Git mutations."""
import argparse,json,pathlib,subprocess,hashlib,re,collections
AUTO_ROOT=next((p for p in pathlib.Path(__file__).resolve().parents if(p/'协作入口.md').is_file()),pathlib.Path.cwd())
ap=argparse.ArgumentParser();ap.add_argument('--root',default=str(AUTO_ROOT));ap.add_argument('--rev',default='worktree');ap.add_argument('--head',action='store_true');ap.add_argument('--include-path-provenance',action='store_true',default=True);ap.add_argument('--file-scheme-only',action='store_true');ap.add_argument('--baseline');a=ap.parse_args();a.rev='HEAD' if a.head else a.rev;a.include_path_provenance=not a.file_scheme_only;R=pathlib.Path(a.root).resolve();histprefix=('方案/系统维护/','方案/会话交接/','学习记录/','手机课堂记录/');cache={}; parsed={};hashes={};values={};HEX=re.compile('[0-9a-f]{64}\\Z')
def H(b):return hashlib.sha256(b).hexdigest()
def VH(x):return H(x.encode() if isinstance(x,str) else json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def read(f):
 if f not in cache:
  if a.rev=='worktree':
   p=(R/f).resolve();cache[f]=p.read_bytes() if p.is_relative_to(R)and p.is_file() else None
  else:
   p=subprocess.run(['git','show',a.rev+':'+f],cwd=R,capture_output=True);cache[f]=p.stdout if p.returncode==0 else None
 return cache[f]
def FH(f):
 if f not in hashes:hashes[f]=H(read(f))
 return hashes[f]
def J(f):
 if f not in parsed:parsed[f]=json.loads(read(f).decode('utf-8-sig'))
 return parsed[f]
def get(x,p):
 if p in ('','/'):return x
 if not isinstance(p,str) or not p.startswith('/') or re.search(r'~(?:[^01]|$)',p):raise ValueError('pointer syntax')
 for k in p[1:].split('/'):
  k=k.replace('~1','/').replace('~0','~');x=x[int(k)] if isinstance(x,list) else x[k]
 return x
def kind(f,p):
 if f.startswith(histprefix) or any('histor' in str(k).lower() or k in ['authorLineChecks','R2NormativeAnswerRefs','sourceNormativeRefs'] for k in p):return 'historical'
 if any('retired' in str(k).lower() for k in p):return 'retired'
 if f=='方案/30天任务配置.json' and p[:1]==('R5NecessaryUnits',):return 'frozen-construction'
 return 'current'
base=J('831-base-manifest.json');gate=J('方案/课堂执行/R5当前升级准入.json');files=sorted(f for f in set(base['files'])|set(gate['approvedSourceHashes']) if f.endswith('.json') and not f.startswith(histprefix));counts=collections.Counter();issues=collections.Counter();byowner={};examples=[];gapindex=[];unsealed=collections.Counter()
def walk(x,f,p=()):
 if isinstance(x,dict):
  file=x.get('file') or (x.get('path')if a.include_path_provenance else None);typ=kind(f,p)
  if isinstance(file,str) and (isinstance(x.get('sha256'),str) or isinstance(x.get('valueSHA256'),str)) and not file.startswith(('D:','/')):
   counts[typ]+=1;err=[];raw=read(file);info={'owner':f,'at':'/'+ '/'.join(str(k).replace('~','~0').replace('/','~1')for k in p),'kind':typ,'schema':'file'if isinstance(x.get('file'),str)else'path','target':file,'storedFileSHA256':x.get('sha256'),'storedValueSHA256':x.get('valueSHA256')}
   if raw is None:err.append('missing-target')
   else:
    info['actualFileSHA256']=FH(file)
    if 'sha256'in x and x['sha256']!=FH(file):err.append('file')
    aliases=[k for k in ['jsonPointer','pointer'] if k in x]
    if any(not isinstance(x[k],str) for k in aliases) or len(aliases)==2 and x[aliases[0]]!=x[aliases[1]]:err.append('pointer-alias')
    elif aliases:
     q=x[aliases[0]];info['pointer']=q
     try:
      if file.endswith('.json'):v=get(J(file),q)
      elif q in ('','/'):v=raw.decode('utf-8-sig')
      else:raise ValueError('nonJSON nonempty pointer')
      key=(file,q)
      if key not in values:values[key]=VH(v)
      info['actualValueSHA256']=values[key]
      if 'valueSHA256'in x and x['valueSHA256']!=values[key]:err.append('value')
     except (KeyError,IndexError,TypeError,ValueError,UnicodeError) as e:err.append('pointer:'+type(e).__name__)
    elif 'valueSHA256'in x:err.append('value-without-pointer')
   if err:
    issues[typ]+=1;byowner.setdefault(f,collections.Counter())[typ]+=1;info['issues']=err
    if typ in ('current','frozen-construction'):gapindex.append([typ,info['schema'],f,info['at'],file,info.get('pointer'),err])
    # Current/frozen failures retained in full; historical/retired only representative bounded examples.
    if typ in ('current','frozen-construction') and info['schema']=='file' or sum(z['kind']==typ and z['schema']==info['schema'] for z in examples)<8:examples.append(info)
  elif isinstance(file,str) and any(k in x for k in ['jsonPointer','pointer']):unsealed[typ]+=1
  for k,v in x.items():walk(v,f,p+(k,))
 elif isinstance(x,list):
  for i,v in enumerate(x):walk(v,f,p+(i,))
for f in files:
 try:walk(J(f),f)
 except (ValueError,UnicodeError,TypeError) as e:raise SystemExit('cannot parse owner '+f+': '+str(e))
identity=subprocess.check_output(['git','rev-parse','HEAD'if a.rev=='worktree'else a.rev],cwd=R,text=True).strip()
baseline_diff=None
if a.baseline:
 bp=pathlib.Path(a.baseline);bb=bp.read_bytes();bd=json.loads(gzip.decompress(bb)if bp.suffix=='.gz'else bb);old=bd.get('gapIndex',[])if isinstance(bd,dict)else bd;
 if not isinstance(old,list):raise SystemExit('baseline must be report object or gap-index array')
 key=lambda x:json.dumps(x,ensure_ascii=False,separators=(',',':'));oldset={key(x)for x in old};newset={key(x)for x in gapindex};baseline_diff={'baselineSHA256':H(bb),'addedCount':len(newset-oldset),'removedCount':len(oldset-newset),'added':[json.loads(x)for x in sorted(newset-oldset)],'removed':[json.loads(x)for x in sorted(oldset-newset)]}
print(json.dumps({'readOnly':True,'tree':a.rev,'commit':identity,'boundJSONOwners':len(files),'auditorSHA256':H(pathlib.Path(__file__).read_bytes()),'gapIndex':gapindex,'baselineDifference':baseline_diff,'sealedRefsByKind':dict(counts),'mismatchRefsByKind':dict(issues),'mismatchedRefs':sum(v for k,v in issues.items()if k in ('current','frozen-construction')),'pathProvenanceIncluded':a.include_path_provenance,'byFile':{f:sum(n for k,n in v.items()if k in ('current','frozen-construction'))for f,v in byowner.items()if any(k in ('current','frozen-construction')for k in v)},'mismatchesByOwner':{f:dict(v)for f,v in byowner.items()},'unsealedLocatorsByKind':dict(unsealed),'examples':examples,'method':'Default includes both file and path lexical seals, missing targets and value-only aliases. No generated source is name-excluded to force zero. Lexical category current means not explicitly marked history/retired; actual current publication is checked separately by the reproduction pack and semantic catalogue. Every sealed target reads actual file bytes; both pointer aliases and value-only refs are checked. NonJSON empty/root pointer means raw UTF8 string, not JSON parsing. Historical/retired findings are provenance, not instruction to refresh old fingerprints.'},ensure_ascii=False,indent=2))
