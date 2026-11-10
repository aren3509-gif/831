"""只读当前版本/同批验收与正式准入；不把交接历史快照当新权威。"""
from pathlib import Path
import hashlib, importlib.util, json, sys
sys.dont_write_bytecode=True
H=Path(__file__).resolve().parent
B=H.parents[2]

def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def inspect():
    checks=[]
    def test(name,ok,detail=None):checks.append(dict(name=name,passed=bool(ok),detail=detail))
    version=load(B/'当前版本.json'); gate=load(B/'方案/课堂执行/R5当前升级准入.json')
    state=load(B/'系统状态.json');reg=load(B/version['current']['registry']);cfg=load(B/version['current']['configuration'])
    test('当前版本与规则登记配置状态一致',all(x.get('executionVersion')==version['executionVersion'] for x in (gate,state,reg,cfg)))
    test('本版整体准备通过且已知准备缺陷为空',gate.get('fullAdmission') is True and not gate.get('remainingKnownPreparationDefects') and state.get('ready') is True)
    sources=gate.get('approvedSourceHashes',{});drift=[]
    for rel,digest in sources.items():
        p=(B/rel).resolve()
        if not p.is_relative_to(B.resolve()) or not p.is_file() or sha(p)!=digest:drift.append(rel)
    test('当前批准来源实际全部匹配',bool(sources) and not drift,dict(count=len(sources),drift=drift))
    def current_file(rel):
        p=(B/rel).resolve()
        if not p.is_relative_to(B.resolve()):raise ValueError('当前凭证路径越根')
        return p
    installation=current_file(version['current']['installation']);receipt=load(installation)
    review_path=current_file(gate['rootAdoption']['review']);review=load(review_path)
    actual_path=current_file(gate['currentFinalActualCheck']);actual=load(actual_path)
    test('安装清单属于同一当前版本',receipt.get('executionVersion')==version['executionVersion'] and receipt.get('allPassed') is True and
         gate['installationManifest']==version['current']['installation'])
    test('同批整版非作者审查通过并绑定安装回执',review.get('passed') is True and review.get('installationApproved') is True and
         review.get('overallPreparationApproved') is True and not review.get('errors') and receipt.get('nonAuthorReviewSHA256')==sha(review_path))
    test('同批装后实物验收通过且精确绑定',actual.get('passed') is True and not actual.get('errors') and receipt.get('actualReadbackSHA256')==sha(actual_path))
    installed_drift=[rel for rel,digest in review.get('candidateHashes',{}).items() if not (B/rel).is_file() or sha(B/rel)!=digest]
    test('本版全部安装实物仍是批准字节',bool(review.get('candidateHashes')) and not installed_drift,dict(files=len(review.get('candidateHashes',{})),drift=installed_drift))
    spec=importlib.util.spec_from_file_location('831_current_handoff_gate',B/'方案/课堂执行/课堂准入核验R5.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    admission=module.inspect_current()
    formal=load(B/'方案/课堂执行/正式课堂运行证据R5.json')
    if formal.get('formalStarted') is not True:
        test('未开课时只因尚未开始而拒释放',admission.get('allowed') is False and admission.get('readOnly') is True and
             admission.get('reasons')==['正式学习尚未开始；不自动建立日期和学习结果'],admission)
        test('未开课控制不设日期和日号',gate.get('formalStarted') is False and gate.get('formalStartDate') is None and gate.get('formalEndDate') is None and gate.get('currentFormalDay') is None)
    else:
        test('已有课堂时不以交接快照重置原事实',admission.get('allowed') is True,admission)
    return dict(passed=all(x['passed'] for x in checks),checks=checks,executionVersion=version['executionVersion'],
                formalStarted=formal.get('formalStarted') is True,studentFactsWritten=False,recoveryPerformed=False,
                boundary='只读当前准备及正式门。个人速度、保持、迁移、成绩未知；不授开课、不恢复。',
                currentEvidence=dict(installation=installation.relative_to(B).as_posix(),review=review_path.relative_to(B).as_posix(),actual=actual_path.relative_to(B).as_posix()))

if __name__=='__main__':
    result=inspect();print(json.dumps(result,ensure_ascii=False,indent=2));sys.exit(0 if result['passed'] else 1)
