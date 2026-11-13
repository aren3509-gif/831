"""只读核R12增量接续与原模型政策；不改旧政策、事实、准入或课堂授权。

从仓库根运行：python3 -I -B 方案/课堂执行/核验R12当前接续.py
可用 --root 指向另一个独立检出。只向stdout输出；所有凭证由当前Gate精确指向。
旧R11政策核验器失败仍是失败，本工具不会改其返回值或伪造旧receipt字段。
"""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
sys.dont_write_bytecode = True

SCHEMA = '831-r12-maintenance-continuity-v1'
REVIEW_SCHEMA = '831-r12-independent-review-summary-v1'
POLICY = '831-MODEL-POLICY-20261110-01'
REG = '方案/课堂执行/已审课堂活动登记R5.json'
CFG = '方案/30天任务配置.json'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
GATE = '方案/课堂执行/R5当前升级准入.json'
POLICY_DIR = '方案/会话交接/20261110-模型切换规则补充'
HISTORY_DIR = '方案/会话交接/20261110-双会话完整交接'
SHA256 = re.compile(r'^[0-9a-f]{64}$')
COMMIT = re.compile(r'^[0-9a-f]{40}$')
REQUIRED_EVIDENCE = {
    'adoptedPatches', 'independentReviewSummary', 'migration',
    'preservation', 'fullReadback', 'week1Materials'
}
REQUIRED_READBACK = {
    '手机仓库核验', '课堂准入当前', '第1天日结回执', '全部材料准入回放', '只读定位'
}

class CheckError(ValueError):
    pass

def need(ok, message):
    if not ok:
        raise CheckError(message)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def value_digest(value):
    raw = value.encode('utf-8') if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return digest(raw)

def pointer(value, path):
    need(isinstance(path, str) and (not path or path.startswith('/')), '非法JSON pointer')
    if not path:
        return value
    for part in path[1:].split('/'):
        part = part.replace('~1', '/').replace('~0', '~')
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value

class Reader:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.observed = {}
        self.raw_cache = {}
        self.json_cache = {}
    def path(self, relative):
        need(isinstance(relative, str) and relative and not Path(relative).is_absolute(), '凭证须为仓库相对路径')
        target = (self.root / relative).resolve()
        need(target.is_relative_to(self.root), '凭证路径越过831根')
        return target
    def raw(self, relative):
        if relative not in self.raw_cache:
            raw = self.path(relative).read_bytes()
            self.raw_cache[relative] = raw
            self.observed[relative] = digest(raw)
        return self.raw_cache[relative]
    def sha(self, relative):
        return digest(self.raw(relative))
    def load(self, relative):
        if relative not in self.json_cache:
            self.json_cache[relative] = json.loads(self.raw(relative).decode('utf-8-sig'))
        return self.json_cache[relative]
    def ref(self, ref, approved=None, json_required=True):
        need(isinstance(ref, dict) and set(ref) == {'file', 'sha256'}, '凭证引用必须恰为file/sha256')
        need(isinstance(ref['sha256'], str) and SHA256.fullmatch(ref['sha256']), '凭证SHA格式错误')
        need(self.sha(ref['file']) == ref['sha256'], '凭证字节不匹配：' + ref['file'])
        if approved is not None:
            need(approved.get(ref['file']) == ref['sha256'], '凭证不在当前批准源封签中：' + ref['file'])
        return self.load(ref['file']) if json_required else self.raw(ref['file'])
    def module(self, relative, name):
        # Freeze the exact code bytes used in this read-only inspection.
        self.raw(relative)
        spec = importlib.util.spec_from_file_location(name, self.path(relative))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    def unchanged(self):
        return [p for p, old in self.observed.items()
                if not self.path(p).is_file() or digest(self.path(p).read_bytes()) != old]

def inspect(root):
    rd = Reader(root)
    checks = []
    def test(name, ok, detail=None):
        checks.append(dict(name=name, passed=bool(ok), detail=detail))
        need(ok, name)

    # The original seven files and their non-author review/readback remain untouched.
    policy_manifest_rel = POLICY_DIR + '/政策冻结清单.json'
    policy_review_rel = POLICY_DIR + '/非作者审查.json'
    policy_receipt_rel = POLICY_DIR + '/安装与读回.json'
    mf, pr, pi = (rd.load(p) for p in (policy_manifest_rel, policy_review_rel, policy_receipt_rel))
    required_policy = {
        'AGENTS.override.md', '方案/课堂执行/模型与强度切换规则.md',
        '方案/课堂执行/模型与强度切换规则.json', '方案/课堂执行/正式教学新会话交接-模型策略补充.md',
        POLICY_DIR + '/给新会话的指令.txt', POLICY_DIR + '/本次授权与采用边界.md',
        POLICY_DIR + '/核验模型策略接续.py'
    }
    files = mf.get('files', {})
    test('原七文件模型政策身份、范围与实际字节',
         mf.get('policyId') == POLICY and mf.get('scope') == 'model-routing-only' and
         mf.get('approvesTeachingPreparation') is False and set(files) == required_policy and
         all(rd.sha(p) == h for p, h in files.items()))
    test('原模型政策非作者审查与安装读回精确链',
         pr.get('policyId') == pi.get('policyId') == POLICY and
         pr.get('passed') is True and pr.get('nonAuthor') is True and pr.get('errors') == [] and
         pr.get('teachingPreparationApprovedByThisReview') is False and
         pr.get('manifestSHA256') == pi.get('manifestSHA256') == rd.sha(policy_manifest_rel) and
         pr.get('reviewedHashes') == pi.get('actualHashes') == files and
         pi.get('reviewSHA256') == rd.sha(policy_review_rel) and pi.get('passed') is True and
         pi.get('scope') == 'model-routing-only' and pi.get('studentFactsWritten') is False and
         pi.get('recoveryPerformed') is False)
    hist = rd.module(HISTORY_DIR + '/核验交接.py', 'r12_original_handoff')
    original_history = hist.inspect(construction=False)
    test('原双会话交接原文与冻结继续有效，旧676施工基线不冒当前源',
         original_history.get('passed') is True and original_history.get('constructionUnchangedCheck') is False)
    # Observe the original archive members too; the legacy inspector itself does not write.
    frozen_history = rd.load(HISTORY_DIR + '/交接冻结清单.json')
    for rel, expected in frozen_history['files'].items():
        need(rd.sha(HISTORY_DIR + '/' + rel) == expected, '原交接冻结漂移：' + rel)

    version, gate, registry, config, runtime = (rd.load(p) for p in (
        '当前版本.json', GATE, REG, CFG, RUN))
    contract = version.get('executionVersion')
    mr = version.get('maintenanceRound', {})
    test('R12维护身份与执行合同分开且当前控制一致',
         mr.get('round') == 12 and mr.get('id') == 'R12-20261112' and
         gate.get('maintenanceRound') == mr['id'] and
         all(x.get('executionVersion') == contract for x in (gate, registry, config)) and
         version.get('current', {}).get('registry') == REG and
         version.get('current', {}).get('configuration') == CFG)
    sources = gate.get('approvedSourceHashes', {})
    test('当前整体准备准入与来源清单存在', gate.get('fullAdmission') is True and
         gate.get('remainingKnownPreparationDefects') == [] and bool(sources))
    for relative, expected in sources.items():
        need(isinstance(expected, str) and SHA256.fullmatch(expected) and rd.sha(relative) == expected,
             '当前批准来源漂移：' + relative)

    current = gate.get('currentMaintenanceEvidenceRef')
    evidence = rd.ref(current, sources)
    test('当前增量证据schema及执行/维护身份',
         evidence.get('schemaVersion') == SCHEMA and evidence.get('maintenanceRound') == 'R12' and
         evidence.get('executionVersion') == contract and evidence.get('passed') is True and
         isinstance(evidence.get('baseCommit'), str) and COMMIT.fullmatch(evidence['baseCommit']) and
         isinstance(evidence.get('stageName'), str) and bool(evidence['stageName']) and
         set(evidence.get('evidence', {})) == REQUIRED_EVIDENCE)
    refs = evidence['evidence']
    docs = {key: rd.ref(refs[key], sources) for key in sorted(REQUIRED_EVIDENCE)}
    pm = docs['adoptedPatches']
    test('采用补丁清单对应本次安装基准', pm.get('base') == evidence['baseCommit'])
    patches = pm.get('patches')
    need(isinstance(patches, list) and patches, '精确采用补丁清单为空')
    patch_hashes = []
    for row in patches:
        need(isinstance(row, dict) and row.get('adopted') is True and
             isinstance(row.get('sha256'), str) and SHA256.fullmatch(row['sha256']) and
             rd.sha(row['repositoryFile']) == row['sha256'], '采用补丁路径/字节/状态失配')
        need(sources.get(row['repositoryFile']) == row['sha256'], '采用补丁未封入当前源')
        patch_hashes.append(row['sha256'])
    need(len(set(patch_hashes)) == len(patch_hashes), '补丁重复，不能借重复项冒覆盖')
    rs = docs['independentReviewSummary']
    rows = rs.get('patchReviews')
    test('非作者内容实审汇总身份明确且通过',
         rs.get('schemaVersion') == REVIEW_SCHEMA and rs.get('passed') is True and
         rs.get('nonAuthor') is True and rs.get('errors') == [] and isinstance(rows, list) and bool(rows))
    approved_patch_hashes = set()
    for row in rows:
        need(isinstance(row, dict) and row.get('passed') is True and row.get('nonAuthor') is True and
             row.get('patchSHA256') in patch_hashes, '独审未绑定实际采用补丁')
        review_ref = row.get('reviewRef')
        need(isinstance(review_ref, dict) and isinstance(review_ref.get('file'), str)
             and review_ref['file'].endswith('.json'), '实际独审凭证必须是JSON，MD只可作附文')
        review_doc = rd.ref(review_ref, sources)
        reviewed_hashes = review_doc.get('reviewedPatchSHA256s')
        bound = review_doc.get('patchSHA256') == row['patchSHA256'] or (
            isinstance(reviewed_hashes, list) and bool(reviewed_hashes) and
            all(isinstance(h, str) and SHA256.fullmatch(h) for h in reviewed_hashes) and
            row['patchSHA256'] in reviewed_hashes)
        need(review_doc.get('passed') is True and review_doc.get('nonAuthor') is True and bound,
             '实际独审JSON必须明确通过、非作者并绑定本项采用补丁SHA')
        approved_patch_hashes.add(row['patchSHA256'])
    test('每个实际采用补丁都有精确非作者实审引用', approved_patch_hashes == set(patch_hashes))

    for key in ('migration', 'preservation'):
        test(key + '实际证明通过', docs[key].get('passed') is True)
    preservation_checks = docs['preservation'].get('checks')
    test('保真证明有实项且全部通过', isinstance(preservation_checks, dict) and bool(preservation_checks) and
         all(v is True for v in preservation_checks.values()))
    # Never pin today's runtime to an installation-period preservation SHA.
    frozen_refs = config.get('R5NecessaryUnits')
    need(isinstance(frozen_refs, list) and len(frozen_refs) == 53, '必要共同单元不是53项')
    frozen_files = set()
    for unit in frozen_refs:
        ref = unit.get('sourceRef', {})
        frozen_files.add(ref.get('file'))
        need(rd.sha(ref['file']) == ref.get('sha256'), '冻结构造原源文件字节不符')
        need(value_digest(pointer(rd.load(ref['file']), ref.get('jsonPointer'))) == ref.get('valueSHA256'),
             '冻结构造原源的指针值不符')
    test('冻结课表53个原引用与7原源实物均可读且一致', len(frozen_files) == 7)

    installation_rel = gate.get('installationManifest')
    test('版本及准入指向同一R12装入记录', installation_rel == version['current'].get('installation') == mr.get('installation'))
    need(installation_rel in sources, '装入记录未在当前源封签')
    record = rd.load(installation_rel)
    need(record.get('format') == '831-R12-install-record-v1' and isinstance(record.get('stages'), list) and record['stages'],
         '不是受支持的R12逐段装入记录')
    latest = record['stages'][-1]
    test('当前证据明确对应最新实际安装阶段', latest.get('stage') == evidence['stageName'] and
         latest.get('baseCommit') == evidence['baseCommit'])
    matched = []
    for rel, row in latest.get('files', {}).items():
        if rel not in sources or rel in {RUN, GATE, installation_rel} or rel.startswith(('学习记录/', '手机课堂记录/')) or rel == '交接状态.md':
            continue
        after = row.get('after') if isinstance(row, dict) else None
        need(isinstance(after, dict) and after.get('sha256') == sources[rel] == rd.sha(rel) and
             after.get('bytes') == len(rd.raw(rel)), '当前安装后静态实物漂移：' + rel)
        matched.append(rel)
    test('最新安装after与当前批准静态实物精确一致', bool(matched), dict(checked=len(matched)))

    rb = docs['fullReadback']
    test('当前全量装后回执路径与当前维护入口一致',
         refs['fullReadback']['file'] == gate.get('currentFinalActualCheck') == mr.get('actualCheck'))
    rb_checks = rb.get('checks', {})
    test('全量装后具备全部强制检查且通过', REQUIRED_READBACK <= set(rb_checks) and
         all(isinstance(v, dict) and v.get('passed') is True for v in rb_checks.values()))
    replay = rb_checks['全部材料准入回放']
    test('全材料双角色回放完整且未丢放行/异常/请求',
         replay.get('requests') == 2 * len(registry.get('materials', [])) and
         replay.get('lostAllowed') == [] and replay.get('exceptions') == [] and
         replay.get('removedRequests') == [] and replay.get('differences') == {})
    wk = docs['week1Materials']
    test('第一周静态材料证明绑定当前登记且无错误', wk.get('passed') is True and
         wk.get('registrySHA256') == rd.sha(REG) and wk.get('bindingFailures') == [] and
         wk.get('projectionFailures') == [] and wk.get('firstWriteMissingGuides') == [] and
         wk.get('actualMaterialImageFailures') == [] and
         wk.get('projectionMissingFields') == [] and
         wk.get('structuralChecks', {}).get('failures') == [] and
         all(wk.get('currentContextReplay', {}).get(k) == [] for k in (
             'exceptions', 'wrongDayGuardFailures', 'teacherAnswerFrozenFailures', 'conditionalRecoveryFailures')))

    # Independently reread actual current publication refs, including future-day
    # materials whose release is intentionally still blocked by real prerequisites.
    ref_count = 0
    def current_ref(ref):
        nonlocal ref_count
        need(isinstance(ref, dict), '当前来源引用不是对象')
        need(rd.sha(ref['file']) == ref.get('sha256'), '当前材料文件SHA不符：' + ref['file'])
        if 'jsonPointer' in ref:
            value = pointer(rd.load(ref['file']), ref['jsonPointer'])
            if 'valueSHA256' in ref:
                need(value_digest(value) == ref['valueSHA256'], '当前材料指针值SHA不符：' + ref['file'])
        elif 'valueSHA256' in ref:
            need(False, '有值封签却无指针，不能冒已核具体值')
        ref_count += 1
    for activity in registry.get('activities', []):
        for ref in activity.get('sourceRefs', []):current_ref(ref)
        for stage in activity.get('stages', []):
            for ref in stage.get('sourceRefs', []):current_ref(ref)
    for mat in registry.get('materials', []):
        for field in ('sourceRefs', 'teachingDeliverySourceRefs'):
            for ref in mat.get(field, []):current_ref(ref)
    for task in registry.get('learningTasks', []):
        for ref in task.get('sourceRefs', []):current_ref(ref)
    for route in registry.get('scopeRoutes', []):
        for ref in route.get('currentSourceRefs', []):current_ref(ref)
    test('所有当前课堂发布来源逐文件及已有值封签再核', ref_count > 0, dict(refs=ref_count))

    api = rd.module('方案/课堂执行/课堂准入核验R5.py', 'r12_current_classroom_gate')
    admission = api.inspect_current()
    formal = runtime.get('formalStarted') is True
    test('真实当前准入，不以政策或接手记录自行授权',
         admission.get('allowed') is True if formal else
         admission.get('allowed') is False and admission.get('reasons') == ['正式学习尚未开始；不自动建立日期和学习结果'])
    clock = runtime.get('occupiedClock') or {}
    if formal and clock.get('closed') is True:
        errors = api.recovery.check_occupied_clock(runtime, allow_overrun=True)
        sealed = {k: v for k, v in clock.items() if k != 'closedSHA256'}
        close_evidence = clock.get('closeEvidence') or {}
        test('已封日本日按原时钟及封存指纹核，不重建开放日回执', not errors and
             clock.get('closedSHA256') == api.recovery.object_sha(sealed) and
             isinstance(close_evidence.get('dayReceipt'), dict) and
             close_evidence.get('teacherReviewedAllPending') is True and
             bool(close_evidence.get('pendingReviewEvidence')) and
             isinstance(close_evidence.get('pendingWork'), list) and
             isinstance(close_evidence.get('nextStart'), dict))
        live_receipt = dict(status='closed-day-sealed', day=runtime.get('day'),
                            pending=len(close_evidence['pendingWork']))
    else:
        receipt = api.read_r11_day_receipt()
        test('实际运行只读回执可生成且日号一致',
             receipt.get('status') == 'not-started' if not formal else receipt.get('day') == runtime.get('day'))
        live_receipt = dict(status=receipt.get('status'), day=receipt.get('day'),
                            pending=len(receipt.get('pendingCandidates', [])))
    changed = rd.unchanged()
    test('本次只读核验观察到的输入起止不漂移', not changed, changed)
    return dict(passed=True, adopted=True, schemaVersion=SCHEMA, executionVersion=contract,
                maintenanceRound='R12', formalStarted=formal, currentDay=runtime.get('day'),
                liveReceipt=live_receipt, checks=checks, readOnly=True,
                studentFactsWritten=False, recoveryPerformed=False, sourceFilesObserved=len(rd.observed),
                boundary='只读政策冻结、当前增量安装/差分实审与实际课堂来源；不把旧失败改为通过，不授开课、换日、作答或个人学习效果。')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        result = inspect(args.root)
    except Exception as error:
        result = dict(passed=False, adopted=False, readOnly=True, studentFactsWritten=False,
                      recoveryPerformed=False, error=f'{type(error).__name__}: {error}')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['passed'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
