"""主控当前实物检查。复用旧独立算法只作本轮作者复验，不改原独审报告。"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
sys.dont_write_bytecode=True
U=Path(__file__).resolve().parent;B=U.parents[2];O=U/'候选执行树'
REG='方案/课堂执行/已审课堂活动登记R5.json';CFG='方案/30天任务配置.json'
sha=lambda b:hashlib.sha256(b).hexdigest()
read=lambda p:json.loads(p.read_text('utf-8-sig'))
enc=lambda v:(json.dumps(v,ensure_ascii=False,indent=2)+'\n').encode()

def main():
 a=argparse.ArgumentParser();a.add_argument('--actual',action='store_true');args=a.parse_args()
 root=B if args.actual else O;errors=[];checks=[]
 def test(name,ok,detail=None):
  checks.append(dict(name=name,passed=bool(ok),detail=detail))
  if not ok:errors.append(dict(name=name,detail=detail))
 def source(f):return root/f if (root/f).is_file() else B/f
 r=read(source(REG));c=read(source(CFG));base=read(U/'R10当前源基线.json')
 if not args.actual:
  f=U/'独立候选接线核验.py';text=f.read_text('utf-8-sig')
  text=text.replace("U/'独立候选接线核验.json'", "U/'主控候选接线复验.json'")
  exec(compile(text,str(f),'exec'),dict(__file__=str(f),__name__='r10_author_reread_existing_algorithm'))
  reread=read(U/'主控候选接线复验.json');test('原限定接线算法本轮作者重验',not reread['issues'],reread['issues'][:20])
  filelist={p.relative_to(O).as_posix():sha(p.read_bytes()) for p in O.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
 else:
  installed=read(U/'R10安装实际读回.json');filelist={x['file']:x['sha256'] for x in installed['files']}
  test('实际安装事务已完成',installed.get('allPassed') is True)
  for f,h in filelist.items():test('安装精确字节/'+f,sha((B/f).read_bytes())==h)
 for f,h in base['protectedFacts'].items():test('真实事实保全/'+f,sha((B/f).read_bytes())==h)
 test('343活动182问425输出53共同单元',len(r['activities'])==343 and len(r['scopeRoutes'])==182 and sum(len(x['outputKeys']) for x in r['scopeRoutes'])==425 and len(c['R5NecessaryUnits'])==53)
 test('每日同一占用上限',len(r['occupiedDayPlans'])==30 and all(sum(e['minutes'] for e in p['events'])==300 for p in r['occupiedDayPlans']))
 test('预算8163.25加63加450加323.75等9000',sum(x['minutes'] for x in r['activities'])==8163.25 and sum(p['repairReserveMinutes'] for p in r['occupiedDayPlans'])==323.75)
 test('四task20条件补救材料',len(r.get('R10GroupedRecoverySpecs',[]))==4 and len([m for m in r['materials'] if str(m['materialId']).startswith('R10:GROUP:')])==20)
 test('登记镜像一致',source(REG).read_bytes()==source('资料/教学备课/R5完整复验/活动与子阶段登记.json').read_bytes())
 spec=importlib.util.spec_from_file_location('r10_current_gate',source('方案/课堂执行/课堂准入核验R5.py'))
 gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
 canonical=read(source('资料/教学备课/教师全量训练任务索引.json'))['members']
 for name,issues in [('plan',gate.check_plan(c)),('registration',gate.check_registration(r,c,canonical)),('day-budget',gate.recovery.check_day_budget(r,c,sha(source(CFG).read_bytes())))]:
  test('当前公开运行纯核验/'+name,not issues,issues)
 for f in [CFG,REG,'当前版本.json','方案/带学规则.json']:
  test('当前版本一致/'+f,read(source(f))['executionVersion']=='831-R10-20261110')
 for f in filelist:
  if f.endswith('.py'):compile(source(f).read_text('utf-8-sig'),f,'exec')
 report=dict(passed=not errors,errors=errors,checks=checks,candidateHashes=filelist,
  realFactsPreserved=base['protectedFacts'],formalStarted=False,studentFactsWritten=False,
  identity='主控作者机械复验；不替Astra Max实质复查、安装或恢复，也不证明个人用时')
 dest=U/('R10装后实际路径复核.json' if args.actual else 'R10当前实物验证.json');dest.write_bytes(enc(report))
 print(json.dumps(dict(passed=not errors,errors=errors[:12],checks=len(checks),files=len(filelist)),ensure_ascii=False))
if __name__=='__main__':main()
