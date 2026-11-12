"""第1天教师框架改写：纯数值与指针/题面不变核验。只读仓库，在内存中模拟补丁。"""
import json,copy,hashlib,importlib.util
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace
ROOT=Path('/workspace/831'); HERE=Path(__file__).parent
patch=json.loads((HERE/'patch.json').read_text());cache={}
def ptr(o,p):
 if not p:return o
 for q in p.lstrip('/').split('/'):
  q=q.replace('~1','/').replace('~0','~');o=o[int(q)] if isinstance(o,list) else o[q]
 return o
original={}
for op in patch['ops']:
 assert op['op']=='rewrite'
 assert not any(x in op['pointer'].lower() for x in ('histor','studentprompt','guidedprompt','output'))
 if op['file'] not in cache:
  cache[op['file']]=json.loads((ROOT/op['file']).read_text(encoding='utf-8-sig'));original[op['file']]=copy.deepcopy(cache[op['file']])
 assert isinstance(ptr(cache[op['file']],op['pointer']),(str,list))
 parent,last=op['pointer'].rsplit('/',1);obj=ptr(cache[op['file']],parent);obj[last]=op['value']
# 所有除实际改写字段之外的JSON结构、题面、键值均应不变。
def leaves(o,p=''):
 if isinstance(o,dict):
  for k,v in o.items():yield from leaves(v,p+'/'+str(k).replace('~','~0').replace('/','~1'))
 elif isinstance(o,list):
  for i,v in enumerate(o):yield from leaves(v,p+'/'+str(i))
 else:yield p,o
changed={(x['file'],x['pointer']) for x in patch['ops']}
def permitted(f,p):return any(f==a and (p==b or p.startswith(b+'/')) for a,b in changed)
for f,d in cache.items():
 a=dict(leaves(original[f]));b=dict(leaves(d)); assert a.keys()==b.keys()
 assert all(a[p]==b[p] or permitted(f,p) for p in a)
# 原规范答案逐项数值：预算、幂、国民核算、价格及行为。
assert F('0.1')*4+F('0.25')*2==F('0.9')
assert F('0.1')*8+F('0.25')*2==F('1.3')
assert 2*3+4==10 and 12-2==10
assert F(3)**-2==F(1,9) and 27**(2/3)>8.9999999
I=1200-720-180-(-60);Yd=1200-240;Sp=Yd-720;Sg=240-180;S=Sp+Sg
assert (I,Yd,Sp,Sg,S,S-I)==(360,960,240,60,300,-60)
assert [F(900)/p for p in (F('1.5'),F('1.8'),F('1.8'))]==[600,500,500]
assert (F('1.8')/F('1.5')-1,F('1.8')/F('1.8')-1)==(F(1,5),0)
assert F('0.8')*10==8
for alpha,beta,B in [(F(1,2),F(1,4),12000),(F(3,5),F(1,5),12000)]:
 M=F(B)/(alpha+beta*(1-alpha));C=alpha*M;D=(1-alpha)*M;R=beta*D
 assert C+D==M and C+R==B and C/D==alpha/(1-alpha)
for beta in (F(1,4),F(1),F(5,4)):
 a1,a2=F(1,5),F(2,5);d1=beta+(1-beta)*a1;d2=beta+(1-beta)*a2
 assert d2-d1==(1-beta)*(a2-a1)
assert F(1,3)+F(2,3)==1 and F(2,3)+F(1,4)==F(11,12)
assert F(12000)*F(4,3)==16000 and F(12000)*F(25,17)==F(300000,17)
# 暂停函数仅在临时合成副本上验证，不产生个人事实。
s=importlib.util.spec_from_file_location('pause_rec',ROOT/'方案/课堂执行/补救槽运行R5.py');rec=importlib.util.module_from_spec(s);s.loader.exec_module(rec)
rt=json.loads((ROOT/'方案/课堂执行/正式课堂运行证据R5.json').read_text(encoding='utf-8-sig'));old=copy.deepcopy(rt)
t=rt['occupiedClock']['lastObservedAtUTC'];msg={'messageId':'SYNTHETIC','text':'合成测试离开课堂处理无关事务'};review={'pausePurpose':'user-left-class-for-unrelated-business','quotedEvidence':msg['text'],'sourceMessageId':'SYNTHETIC','actualSourceInspection':True}
p=rec.pause_occupied(rt,t,'SYNTHETIC-OBS','other',msg,review)
assert p['occupiedClock']['paused'] and rt==old
r=rec.resume_occupied(p,t,{'source':'合成测试返回'})
assert not r['occupiedClock']['paused'] and not rec.check_occupied_clock(r,allow_overrun=True)
for bad in ({},dict(review,quotedEvidence='并未出现的原话'),dict(review,actualSourceInspection=False)):
 try:rec.pause_occupied(rt,t,'SYNTHETIC-OBS','other',msg,bad)
 except ValueError:pass
 else:raise AssertionError('错误暂停证据未拦截')
print(json.dumps({'passed':True,'ops':len(patch['ops']),'changedFiles':len(cache),'immutableLeavesUnchanged':True,'numericChecks':['预算','幂','宏观六输出','实际余额与通胀','行为有限变化','货币比例与边界','缩放次数'],'pauseSyntheticOnly':True},ensure_ascii=False))
