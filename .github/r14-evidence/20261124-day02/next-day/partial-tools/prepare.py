"""External R14 day 3-30 preparation driver; no authority or publication actions.

All reports come from actual original commands or explicitly described read-only
comparisons. No independent review is authored here. Source checkout is never
modified; --root must be a separate r14-prepare* checkout.
"""
import argparse
import contextlib
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
TASK_ROOT = Path(__file__).resolve().parent.parent
DAY = BATCH = HISTORY_KEY = STAGE = SCOPE = AUTHOR_ID = BASE_COMMIT = None
PREPARATION_CONFIG = RUNTIME_BASELINE = None
R12 = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
RUNNER = '方案/系统维护/20261114-第13轮提分/工具/一键改稿.py'
ACC = '方案/系统维护/20261118-第14轮/阶段0-规则发布/当前维护验收.py'
EXTRACTOR = '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py'
REFCHECK = '方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py'
WEEK = '方案/系统维护/20261112-第12轮方法主干/段4/检查第一周材料.py'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
REGCOPY = '资料/教学备课/R5完整复验/活动与子阶段登记.json'
CATALOG = '资料/教学备课/R11条件深化/十单元条件深化.json'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
CONFIG = '方案/30天任务配置.json'
GATE_CODE = '方案/课堂执行/课堂准入核验R5.py'
GATE = '方案/课堂执行/R5当前升级准入.json'
BASE = '831-base-manifest.json'
REMOVALS = '手机删除记录.json'
HISTORY_FIELDS = ['status', 'admissionScope', 'rootAdoption', 'currentMaintenanceEvidenceRef',
                  'currentFinalActualCheck', 'currentEvidenceFiles']
FIXED = {R12: '364ba4e414670bd2861baaf769b2326b8fa2a33b867910e877fa8ab7b1073119',
         RUNNER: '3bbb5a7ec0301572abdde728fc5383a7d4395492ee053ea70c524213855bd305',
         ACC: '7e6da1439109f9e728e4d38691ea3dae78116858e90de3fbeae8b48b3809df87'}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def enc(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else enc(value))


def git(root, *args):
    return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=root)


def configure(config_path):
    """Load actual day/E context, never synthesize a successful runtime receipt."""
    global DAY, BATCH, HISTORY_KEY, STAGE, SCOPE, AUTHOR_ID, BASE_COMMIT
    global PREPARATION_CONFIG, RUNTIME_BASELINE
    cfg = json.loads(Path(config_path).read_bytes())
    expected = {'schema', 'courseDay', 'baseCommit', 'runtimeBaselineFile',
                'authorAgent', 'stageName', 'previousSlashReview'}
    need(set(cfg) == expected and cfg['schema'] == '831-r14-local-preparation-config-v1',
         'Use the exact local preparation configuration schema')
    day, base = cfg['courseDay'], cfg['baseCommit']
    need(type(day) is int and 3 <= day <= 30, 'Only actual continuation days 3 through 30 are permitted')
    need(isinstance(base, str) and re.fullmatch(r'[0-9a-f]{40}', base),
         'Real E is missing; a draft configuration cannot execute')
    need(isinstance(cfg['runtimeBaselineFile'], str) and cfg['runtimeBaselineFile'],
         'Actual original-job baseline.json is required before any preparation')
    state_path = Path(cfg['runtimeBaselineFile']).resolve()
    state = json.loads(state_path.read_bytes())
    prefix = '方案/系统维护/20261118-第14轮/第' + str(day) + '天备课/'
    scope = 'r14-day' + str(day).zfill(2) + '-content-maintenance-no-main-merge'
    need(state.get('claimConfirmed') is True and state.get('contentBaseValidated') is True
         and state.get('contentBaseCommit') == base and state.get('courseDay') == day
         and state.get('inputPrefix') == prefix and state.get('scope') == scope
         and state.get('mergeLockPreserved') is True and state.get('previousContentPreserved') is True
         and state.get('credentialExported') is False and state.get('mainContentMerged') is False,
         'Runtime baseline is not an actual validated same-checkout E for this course day')
    need(state.get('mergeParents') == [state.get('claimCommit'), state.get('previousContentCommit')]
         and all(isinstance(state.get(k), str) and re.fullmatch(r'[0-9a-f]{40}', state[k])
                 for k in ('claimCommit', 'previousContentCommit', 'previousClaimCommit', 'expectedMain')),
         'Runtime E parent identities are incomplete')
    need(isinstance(cfg['authorAgent'], str) and cfg['authorAgent'].strip(), 'Actual preparation author identity is required')
    need(isinstance(cfg['stageName'], str) and ('第' + str(day) + '天') in cfg['stageName'],
         'Stage name must identify this actual course day')
    previous = cfg['previousSlashReview']
    if previous is not None:
        need(isinstance(previous, dict) and set(previous) == {'file', 'sha256'}
             and isinstance(previous['file'], str) and not Path(previous['file']).is_absolute()
             and '..' not in Path(previous['file']).parts
             and isinstance(previous['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', previous['sha256']),
             'Previous slash review must be an exact repository-relative original ref')
    DAY, BATCH, BASE_COMMIT = day, prefix[:-1], base
    HISTORY_KEY = 'R14HistoricalBeforeDay' + str(day).zfill(2) + 'Preparation'
    STAGE, AUTHOR_ID = cfg['stageName'], cfg['authorAgent'].strip()
    SCOPE = ('只维护第' + str(day) + '天现行教学发送字段、当天日稿/开场/规范答卷当前正文及必要当前引用；'
             '旧原题原源、旧签字、学习记录、真实运行账、课表、活动阶段与分钟及原门禁代码均不改。')
    PREPARATION_CONFIG, RUNTIME_BASELINE = cfg, state
    return base


def check_context(root):
    """Check imported real Git objects and the credential-free local boundary."""
    need(PREPARATION_CONFIG is not None, 'Configuration was not loaded')
    need(git(root, 'rev-parse', 'HEAD').decode().strip() == BASE_COMMIT, 'Checkout is not the actual declared E')
    parents = git(root, 'rev-list', '--parents', '-n', '1', BASE_COMMIT).decode().split()[1:]
    need(parents == RUNTIME_BASELINE['mergeParents'], 'E is not the real ordinary D/K merge')
    claim, prior_content = parents
    previous_claim, release = RUNTIME_BASELINE['previousClaimCommit'], RUNTIME_BASELINE['expectedMain']
    def paths(before, after):
        return {s.decode() for s in git(root, 'diff', '--name-only', '-z', before, after).split(b'\0') if s}
    need(git(root, 'rev-parse', claim + '^').decode().strip() == release
         and git(root, 'rev-parse', release + '^').decode().strip() == previous_claim
         and paths(release, claim) == {'授课权.json'}
         and paths(previous_claim, release) == {'授课权.json'}, 'Actual claim/release ancestry is not intact')
    need(git(root, 'merge-base', claim, prior_content).decode().strip() == previous_claim
         and paths(prior_content, BASE_COMMIT) == {'授课权.json'}
         and git(root, 'show', BASE_COMMIT + ':授课权.json') == git(root, 'show', claim + ':授课权.json'),
         'E does not retain D lock bytes and exactly K non-lock tree')
    gitdir = Path(git(root, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    need(gitdir.is_relative_to(root) and not (gitdir / '831-teaching-session').exists(),
         'Local preparation must be an independent clone with no teaching credential')
    for path, digest in FIXED.items():
        need(sha((root / path).read_bytes()) == digest, 'Original program bytes changed: ' + path)


def head(root, rel):
    result = subprocess.run(['git', 'show', 'HEAD:' + rel], cwd=root, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def loadmod(root, path, name):
    with contextlib.chdir(root):
        spec = importlib.util.spec_from_file_location(name, root / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def run(root, out, label, *args, allowed=(0,)):
    result = subprocess.run([sys.executable, '-I', '-B', *args], cwd=root, capture_output=True)
    write(out / (label + '.stdout.txt'), result.stdout)
    write(out / (label + '.stderr.txt'), result.stderr)
    write(out / (label + '.command.json'), {'argv': [sys.executable, '-I', '-B', *args],
                                            'returncode': result.returncode,
                                            'workingDirectory': str(root)})
    need(result.returncode in allowed, label + ' failed; see actual external logs')
    return result


def changes(root):
    raw = git(root, 'diff', 'HEAD', '--name-only', '-z')
    raw += git(root, 'ls-files', '--others', '--exclude-standard', '-z')
    return sorted({x.decode() for x in raw.split(b'\0') if x})


def check_protected(root):
    for rel in (RUNTIME, CONFIG, GATE_CODE, '授课权.json', '持有端.json'):
        old = head(root, rel)
        p = root / rel
        actual = p.read_bytes() if p.is_file() else None
        need(actual == old, 'Protected bytes changed: ' + rel)
    for rel in changes(root):
        need(not rel.lower().endswith('.py') and not rel.startswith(('学习记录/', '手机课堂记录/', '教学内容记录/')),
             'Forbidden preparation change: ' + rel)


def extract(root, out, label):
    target = out / label
    need(not target.exists(), 'Extraction output exists: ' + str(target))
    run(root, out, label, EXTRACTOR, '--root', str(root), '--out', str(target), '--days', '1:30')
    need(not json.loads((target / 'extraction-errors.json').read_bytes()), 'Extraction errors')
    need(not json.loads((target / 'unknown-containers.json').read_bytes()), 'Unknown publication containers')
    return json.loads((target / 'published-fields.json').read_bytes())


def baseline(root, out):
    need(not changes(root), 'Baseline checkout must be clean')
    helper = loadmod(root, R12, 'r14_original_baseline_r12')
    with contextlib.chdir(root):
        admission, results = helper.replay(helper.load_gate_module())
    acc = loadmod(root, ACC, 'r14_original_baseline_acceptance')
    mids = [m['materialId'] for m in json.loads((root / REG).read_bytes())['materials']]
    schema = acc.compare_results(results, results, mids)
    need(admission['allowed'] is True and schema['passed'] and len(results) == 3546,
         'Actual baseline admission or full replay schema failed')
    write(out / '改前回放.json', {'sourceCommit': git(root, 'rev-parse', 'HEAD').decode().strip(),
                                   'runtimeSHA256': sha((root / RUNTIME).read_bytes()),
                                   'admission': admission, 'results': results})
    extract(root, out, 'baseline-publication')
    check_protected(root)
    print(json.dumps({'baselineCreated': True, 'requests': len(results)}, ensure_ascii=False))


def condition(root, out):
    report_rel = BATCH + '/条件目录重绑核对.json'
    if (root / CATALOG).read_bytes() == head(root, CATALOG):
        write(out / 'condition-status.json', {'required': False})
        print('No changed conditional catalog; no attestation generated')
        return
    before = json.loads(head(root, REG))['R11ConditionalDepthBinding']
    need('historicalR11ReportRef' in before, 'Do not invent a new protected historical binding')
    run(root, out, 'condition-attestation', R12, 'attest-r11cond', report_rel,
        AUTHOR_ID + '：原命令机械重绑实测，非内容独审')
    run(root, out, 'condition-rebind', R12, 'rebind')
    report = json.loads((root / report_rel).read_bytes())
    need(report['mechanicalProof']['catalogAfterSHA256'] == sha((root / CATALOG).read_bytes()),
         'Attestation catalog digest changed after rebind')
    after = json.loads((root / REG).read_bytes())['R11ConditionalDepthBinding']
    ops = []
    for rel in (REG, REGCOPY):
        for key in ('reportRef', 'r12RebindNote'):
            if before.get(key) != after.get(key):
                need(key in before, 'Mechanical patch may not invent an unreviewed binding key')
                ops.append({'op': 'set', 'file': rel, 'pointer': '/R11ConditionalDepthBinding/' + key,
                            'value': after[key]})
    write(root / BATCH / '条件目录绑定补丁.json', {'scope': '原attest-r11cond实际生成结果的精确当前绑定；旧历史和内容不变', 'ops': ops})
    write(out / 'condition-status.json', {'required': True, 'report': report_rel,
                                          'reportSHA256': sha((root / report_rel).read_bytes()),
                                          'patch': BATCH + '/条件目录绑定补丁.json',
                                          'patchSHA256': sha((root / BATCH / '条件目录绑定补丁.json').read_bytes())})
    check_protected(root)
    print(json.dumps({'conditionalAttestationCreatedByOriginalCommand': True, 'bindingOps': len(ops)}, ensure_ascii=False))


def preserve_admit(root, out, spec, label):
    before = (root / REMOVALS).read_bytes()
    run(root, out, label, R12, 'admit', str(spec))
    original = loadmod(root, RUNNER, 'r14_original_preserve_admit_history')
    with contextlib.chdir(root):
        transition = original.preserve_admit_history(root, R12, before)
    write(out / (label + '-actual-base-transition.json'), transition)


def week_proof(root, out):
    target = out / 'original-week1'
    need(not target.exists(), 'Week1 output already exists')
    result = run(root, out, 'original-week1', WEEK, '--root', str(root), '--out-dir', str(target), allowed=(0, 1))
    raw_path = target / 'week1-static-result.json'
    raw = raw_path.read_bytes()
    report = json.loads(raw)
    failures = report['currentContextReplay']['teacherAnswerFrozenFailures']
    adjusted = copy.deepcopy(report)
    cases, unresolved = [], []
    gate = loadmod(root, GATE_CODE, 'r14_existing_frozen_drafts_readonly_gate')
    registry = json.loads((root / REG).read_bytes())
    runtime_raw = (root / RUNTIME).read_bytes()
    runtime = json.loads(runtime_raw)
    mats = {m['materialId']: m for m in registry['materials']}
    for failure in failures:
        mat = mats[failure['materialId']]
        draft_ids = list(dict.fromkeys(([mat['requiresFrozenDraft']] if mat.get('requiresFrozenDraft') else []) + (mat.get('requiresAllFrozenDrafts') or [])))
        actual = [runtime.get('frozenDrafts', {}).get(i) for i in draft_ids]
        if not actual or not all(d and not gate.check_final_frozen_submission(d) for d in actual):
            unresolved.append(failure)
            continue
        trial = copy.deepcopy(runtime)
        trial['upgradeFullyAdmitted'] = report['currentAdmission']['allowed']
        trial['frozenDrafts'] = {}
        req = {'action': 'release', 'audience': 'student', 'activityId': mat['activityId'],
               'stageId': mat['stageId'], 'materialId': mat['materialId']}
        reasons = gate.check_request(registry, trial, req)
        blocked = any('缺实际冻结原稿/附件及版本' in reason for reason in reasons)
        if not blocked:
            unresolved.append(failure)
        cases.append({'materialId': mat['materialId'], 'withActualSealedDay': failure['reasons'],
                      'withoutFrozenDraftInMemory': reasons, 'missingDraftRejected': blocked,
                      'actualFrozenDraftIds': draft_ids})
    adjusted['ordinaryVerifierFrozenCasesBeforeSeparation'] = failures
    adjusted['existingFrozenDraftCases'] = cases
    adjusted['currentContextReplay']['teacherAnswerFrozenFailures'] = unresolved
    adjusted['ordinaryVerifierReturnCode'] = result.returncode
    adjusted['ordinaryVerifierPassed'] = report['passed']
    adjusted['ordinaryVerifierSHA256'] = sha((root / WEEK).read_bytes())
    adjusted['ordinaryVerifierReportSHA256'] = sha(raw)
    adjusted['limits'].append('原脚本原始失败回执完整保留；仅将真实已有完整冻结稿的案例与缺稿负面门测试分开。后者实调原闸门，全部修改仅在深拷贝内存。')
    required_empty = [adjusted['bindingFailures'], adjusted['projectionFailures'], adjusted['firstWriteMissingGuides'],
                      adjusted['actualMaterialImageFailures'], adjusted['structuralChecks']['failures'],
                      adjusted['projectionMissingFields'], adjusted['inputSnapshot']['changesDuringCheck']]
    required_empty += [adjusted['currentContextReplay'][k] for k in
                       ('exceptions', 'wrongDayGuardFailures', 'teacherAnswerFrozenFailures', 'conditionalRecoveryFailures')]
    adjusted['passed'] = (not any(required_empty) and adjusted['cannotAdvanceUnclosedActualDay']['rejected']
                          and adjusted['currentAdmission']['allowed'] is True
                          and all(case['missingDraftRejected'] for case in cases)
                          and (root / RUNTIME).read_bytes() == runtime_raw)
    write(out / '第一周材料静态核验.json', adjusted)
    need(adjusted['passed'], 'Actual week1 checks or actual missing-draft checks failed')


def rehearse(root, out, baseline_dir):
    active = [p for p in changes(root) if not p.startswith(BATCH + '/')]
    extra = [BATCH + '/条件目录重绑核对.json'] if (root / BATCH / '条件目录重绑核对.json').exists() else []
    spec = out / 'preliminary-admit.json'
    write(spec, {'historyKey': HISTORY_KEY, 'historyFields': HISTORY_FIELDS,
                 'addApproved': sorted(set(active + extra)), 'addBase': sorted(set(active + extra)), 'gateFields': {}})
    preserve_admit(root, out, spec, 'preliminary-admit')
    readback = out / '装后核验.json'
    run(root, out, 'actual-preparation-verify', R12, 'verify', str(readback), str(baseline_dir / '改前回放.json'))
    rb = json.loads(readback.read_bytes())
    need(all(v.get('passed') is True for v in rb['checks'].values())
         and rb['checks']['全部材料准入回放']['differences'] == {}
         and rb['checks']['全部材料准入回放']['requests'] == 3546, 'Original verify failed or had differences')
    rows = extract(root, out, 'publication')
    week_proof(root, out)
    acc = loadmod(root, ACC, 'r14_current_original_acceptance')
    with contextlib.chdir(root):
        reader = acc.Reader(root)
        preservation = acc.preservation(reader)
        current, previous = acc.reference_positions(reader, False), acc.reference_positions(reader, True)
    old_rows = json.loads((baseline_dir / 'baseline-publication/published-fields.json').read_bytes())
    def outside(values):
        return {(m['day'], m['materialId'], m['publicationChannel'], row['file'], row['pointer']): row['valueSHA256']
                for row in values for m in row['materials'] if m['day'] != DAY}
    old_outside, new_outside = outside(old_rows), outside(rows)
    outside_diffs = [{'position': list(k), 'before': old_outside.get(k), 'after': new_outside.get(k)}
                     for k in sorted(set(old_outside) | set(new_outside)) if old_outside.get(k) != new_outside.get(k)]
    preservation['checks']['otherDayOutgoingFields'] = not outside_diffs
    preservation['passed'] = preservation['passed'] and not outside_diffs
    preservation['otherDayOutgoingOccurrences'] = len(old_outside)
    preservation['otherDayDifferences'] = outside_diffs
    write(out / '保真核验.json', preservation)
    need(preservation['passed'], 'Original preservation or outside-day content comparison failed')
    encode = lambda obj: json.dumps(obj, ensure_ascii=False, sort_keys=True)
    old_positions = {encode(v) for v in previous}
    new_positions = [v for v in current if encode(v) not in old_positions]
    current_command = json.loads(run(root, out, 'reference-current', REFCHECK).stdout)
    head_command = json.loads(run(root, out, 'reference-head', REFCHECK, '--head').stdout)
    migration = {'passed': current_command['mismatchedRefs'] == len(current) <= len(previous) == head_command['mismatchedRefs'] and not new_positions,
                 'headMismatches': len(previous), 'currentMismatches': len(current),
                 'newMismatchPositions': new_positions, 'actualPublishedFields': len(rows)}
    write(out / '引用迁移证明.json', migration)
    write(out / 'reference-positions.json', {'head': previous, 'current': current})
    need(migration['passed'], 'Reference positions regressed')
    numeric = []
    prior_ref = PREPARATION_CONFIG['previousSlashReview']
    need(prior_ref is not None, 'Actual previous slash review ref is required for the exact full-publication queue')
    need(sha((root / prior_ref['file']).read_bytes()) == prior_ref['sha256']
         and head(root, prior_ref['file']) == (root / prior_ref['file']).read_bytes(),
         'Previous actual slash review was changed or is not present at E')
    previous_review = acc.original.read_review(reader, prior_ref['file'], '非除法审查')
    old_slashes = {(e['file'], e['pointer'], e['valueSHA256'], e['offset'], e['token']): e
                   for e in previous_review['entries']}
    need(len(old_slashes) == len(previous_review['entries']), 'Previous actual slash review contains duplicate positions')
    slash_positions, used = [], set()
    for row in rows:
        if 'R12ReadingGuide' not in row['pointer'].split('/') and any(
                m.get('publicationChannel') in ('primary:teaching', 'primary:answer') for m in row['materials']):
            old = reader.git_raw(row['file'])
            try:
                old_value = acc.original.at(json.loads(old.decode('utf-8-sig')), row['pointer']) if old is not None else None
            except (ValueError, KeyError, IndexError, TypeError):
                old_value = None
            if old_value != row['text']:
                numeric.append(row)
        prose, _ = acc.original.masked_link_destinations(row['text'])
        for match in re.finditer('/', prose):
            key = (row['file'], row['pointer'], row['valueSHA256'], match.start(), '/')
            used.add(key)
            slash_positions.append({'file': row['file'], 'pointer': row['pointer'], 'valueSHA256': row['valueSHA256'],
                                    'offset': match.start(), 'token': '/', 'text': row['text'], 'materials': row['materials'],
                                    'priorExactReviewEntry': old_slashes.get(key)})
    write(out / 'numeric-review-queue.json', {'automaticApproval': False, 'fields': numeric})
    write(out / 'full-review-queues.json', {'automaticApproval': False, 'baseCommit': BASE_COMMIT, 'courseDay': DAY,
                                         'numericFields': numeric, 'slashPositions': slash_positions,
                                         'previousSlashReview': prior_ref,
                                         'unusedPreviousEntries': [v for k, v in old_slashes.items() if k not in used]})
    check_protected(root)
    print(json.dumps({'preparationVerified': True, 'formalInstallPerformed': False,
                      'replayRequests': 3546, 'publishedFields': len(rows),
                      'numericFieldsRequiringActualReview': len(numeric), 'currentChangedFiles': len(changes(root))}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=('baseline', 'condition', 'rehearse'))
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--config', type=Path, required=True)
    ap.add_argument('--baseline-dir', type=Path)
    args = ap.parse_args()
    args.base = configure(args.config)
    root, out = args.root.resolve(), args.out.resolve()
    need(root.parent == TASK_ROOT and root.name.startswith('r14-prepare'), 'Only separate preparation checkouts are permitted')
    need(not out.is_relative_to(root), 'All command logs must be external')
    check_context(root)
    out.mkdir(parents=True, exist_ok=True)
    if args.mode == 'baseline':
        baseline(root, out)
    elif args.mode == 'condition':
        condition(root, out)
    else:
        need(args.baseline_dir is not None, '--baseline-dir required')
        rehearse(root, out, args.baseline_dir.resolve())


if __name__ == '__main__':
    main()
