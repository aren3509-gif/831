"""只读核模型政策、独立采用证据及当时最新教学准入；不安装、不发题、不写学习事实。"""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import sys

sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
B = H.parents[2]
POLICY_ID = '831-MODEL-POLICY-20261110-01'


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project_path(relative):
    p = (B / relative).resolve()
    if not p.is_relative_to(B.resolve()):
        raise ValueError('凭证路径越过831唯一维护根')
    return p


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def inspect(phase='full'):
    if phase not in ('before-review', 'before-readback', 'full'):
        raise ValueError('未知核验阶段')
    checks = []

    def test(name, ok, detail=None):
        checks.append(dict(name=name, passed=bool(ok), detail=detail))

    manifest = load(H / '政策冻结清单.json')
    test('独立模型政策身份且非教学批准', manifest['policyId'] == POLICY_ID and
         manifest['scope'] == 'model-routing-only' and manifest['approvesTeachingPreparation'] is False)
    files = manifest['files']
    required = {
        'AGENTS.override.md',
        '方案/课堂执行/模型与强度切换规则.md',
        '方案/课堂执行/模型与强度切换规则.json',
        '方案/课堂执行/正式教学新会话交接-模型策略补充.md',
        H.relative_to(B).as_posix() + '/给新会话的指令.txt',
        H.relative_to(B).as_posix() + '/本次授权与采用边界.md',
        Path(__file__).relative_to(B).as_posix(),
    }
    test('冻结集合精确限于七个新增政策文件', set(files) == required)
    drift = [p for p, digest in files.items()
             if not project_path(p).is_file() or sha(project_path(p)) != digest]
    test('七个新增文件与本批冻结字节一致', not drift, drift)

    policy = load(B / '方案/课堂执行/模型与强度切换规则.json')
    test('所有实际可用模型强度获授权且默认Sol High',
         policy['policyId'] == POLICY_ID and
         policy['allActuallyAvailableModelsAndSupportedEffortsAuthorized'] is True and
         policy['default'] == dict(model='gpt-6.1-sol', effort='high'))
    test('建议与真实切换分清并提醒换回',
         policy['notice']['beforeEveryRecommendedMainModelOrEffortChange'] is True and
         policy['notice']['remindReturnAfterCompletion'] is True and
         policy['notice']['distinguishSuggestedUserReportedAndVerifiedSwitch'] is True and
         policy['notice']['claimAutomaticMainSessionSwitch'] is False)
    test('政策不写学习事实或授权开课',
         policy['writesLearningFacts'] is False and policy['formalStarted'] is False and
         policy['formalStartDate'] is None and policy['formalEndDate'] is None and
         policy['currentFormalDay'] is None and policy['recoveryPerformed'] is False)
    test('政策保质量、作者独审分离及真实课堂总占用',
         policy['quality']['lowerTeachingStandardsToSaveUsage'] is False and
         policy['quality']['authorAndIndependentReviewerSeparated'] is True and
         policy['classroomBudget']['dailyTotalMinutes'] == 300 and
         policy['classroomBudget']['includeSwitchingAndClassroomWait'] is True)

    old = B / '方案/会话交接/20261110-双会话完整交接'
    base = module(old / '核验当前接续.py', 'model_policy_current_teaching').inspect()
    test('独立读取当前教学版本与准入而非由新政策自授', base['passed'],
         dict(executionVersion=base['executionVersion'], checks=base['checks']))
    history_module = module(old / '核验交接.py', 'model_policy_prior_handoff')
    same_version = base['executionVersion'] == manifest['teachingVersionAtAdoption']
    history = history_module.inspect(construction=same_version)
    test('原交接冻结保留；同版时原676系统及事实未改', history['passed'],
         dict(checks=len(history['checks']), constructionUnchangedCheck=same_version,
              failed=[c for c in history['checks'] if not c['passed']]))

    if phase != 'before-review':
        review = load(H / '非作者审查.json')
        test('非作者审查明确限模型策略且通过本批全部字节',
             review['policyId'] == POLICY_ID and review['passed'] is True and
             review['errors'] == [] and review['nonAuthor'] is True and
             review['teachingPreparationApprovedByThisReview'] is False and
             review['manifestSHA256'] == sha(H / '政策冻结清单.json') and
             review['reviewedHashes'] == files)
    if phase == 'full':
        receipt = load(H / '安装与读回.json')
        test('安装读回绑定独审及全部实际政策字节',
             receipt['policyId'] == POLICY_ID and receipt['passed'] is True and
             receipt['scope'] == 'model-routing-only' and
             receipt['manifestSHA256'] == sha(H / '政策冻结清单.json') and
             receipt['reviewSHA256'] == sha(H / '非作者审查.json') and
             receipt['actualHashes'] == files and
             receipt['formalStarted'] is False and receipt['studentFactsWritten'] is False and
             receipt['recoveryPerformed'] is False)
    passed = all(x['passed'] for x in checks)
    return dict(passed=passed, phase=phase, policyId=POLICY_ID,
                adopted=passed and phase == 'full',
                executionVersion=base['executionVersion'], formalStarted=base['formalStarted'],
                readOnly=True, studentFactsWritten=False, recoveryPerformed=False,
                checks=checks, boundary='仅模型政策差分采用与当前教学准入读回；不授开课或个人学习成果。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', choices=['before-review', 'before-readback', 'full'], default='full')
    args = parser.parse_args()
    try:
        result = inspect(args.phase)
    except Exception as error:
        result = dict(passed=False, adopted=False, readOnly=True,
                      studentFactsWritten=False, error=f'{type(error).__name__}: {error}')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result['passed'] else 1)
