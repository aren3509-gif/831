"""候选补丁机械预检，不能代替数学及教学审核；只读仓库。"""
import json
from pathlib import Path
ROOT=Path('/workspace/831');D=Path(__file__).parent
p=json.loads((D/'patch.json').read_text());seen=set();cache={}
for o in p['ops']:
 assert o['op']=='rewrite' and o['pointer'].endswith(('/teacherText','/teacherAnswer'))
 assert not any(k in o['pointer'].lower() for k in ['histor','studentprompt','output','minutes','stage'])
 k=(o['file'],o['pointer']);assert k not in seen;seen.add(k)
 if o['file'] not in cache:cache[o['file']]=json.loads((ROOT/o['file']).read_text(encoding='utf-8-sig'))
 x=cache[o['file']]
 for k in o['pointer'].lstrip('/').split('/'):
  k=k.replace('~1','/').replace('~0','~');x=x[int(k)] if isinstance(x,list) else x[k]
 assert isinstance(x,str) and isinstance(o['value'],str) and o['value'].strip()
print(json.dumps({'passed':True,'scope':'机械指针与改动范围预检，不是内容验收','ops':len(p['ops']),'files':len(cache),'mathReviewed':False,'teachingReviewed':False},ensure_ascii=False))
