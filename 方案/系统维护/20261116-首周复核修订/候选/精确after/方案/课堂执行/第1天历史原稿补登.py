"""第1天五份历史原稿的窄范围可信补登。

只接受随本轮审查冻结的原运行账与原件，不重放过去时钟，不按计划猜实耗。
收稿仍调用原 freeze_trusted_learning_draft，提交仍走原运行锁/CAS。
四份旧跟写只有已保存的发题/提交/核答时序，没有独立净作答计时；历史attempt
明写timingUnknown，不创建actualUsedMinutes、stageTimingEvidence或扣费观察。
闭合的attempt为原冻结身份绑定所需，保留在activeAttempts但writeClosed=true。
默认预演；主控验收采纳后 --apply --expected-runtime-sha 才写原运行账。
"""
import argparse
import sys
sys.dont_write_bytecode = True
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

B = Path(__file__).resolve().parents[2]
FOLDER = Path('方案/系统维护/20261116-首周复核修订')
RUNTIME = Path('方案/课堂执行/正式课堂运行证据R5.json')
REGISTRY = Path('方案/课堂执行/已审课堂活动登记R5.json')
MANIFEST = FOLDER / '历史补登清单.json'
# 本轮独审按这些精确字节复核，不能替换清单扩大补登范围。
MANIFEST_SHA = '7ce05e92170eb83989c542239ef46fb247245e583d118f7c5d7a5fc195c977da'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_gate():
    spec = importlib.util.spec_from_file_location('d1_historical_gate', B / '方案/课堂执行/课堂准入核验R5.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    return gate


def read_sources():
    if sha(B / MANIFEST) != MANIFEST_SHA:
        raise ValueError('历史补登清单不是本轮已核版本')
    manifest = json.loads((B / MANIFEST).read_text())
    source = B / FOLDER / '证据原件/补登前正式运行账.json'
    if sha(source) != manifest['originalRuntimeSHA256']:
        raise ValueError('原运行账证据变化')
    for path, digest in manifest['sources'].items():
        if sha(B / path) != digest:
            raise ValueError('原件字节变化：' + path)
    if len(manifest['items']) != 5:
        raise ValueError('只允许指定五份历史稿')
    return manifest


def draft_record(gate, manifest, item, version):
    path = B / item['file']
    mid = 'HISTORICAL:D1:' + item['submittedAt'] + ':' + item['file']
    attachments = ([dict(sourceRef=item['file'], sha256=manifest['sources'][item['file']])]
                   if path.suffix == '.jpg' else [])
    raw_text = None if attachments else path.read_text(encoding='utf-8')
    message = dict(messageId=mid, text=raw_text or '', attachmentRefs=attachments)
    review = dict(intent='final', sourceMessageId=mid,
                  completionBasis='completeResponseToAssignedSubmission',
                  reason='旧课堂时序的跟写提交及当面核答证明这是当时最终交稿；有漏问也原样冻结，不补答案。')
    if attachments:
        review['attachmentInspectionEvidence'] = item['actualAssessment']
    else:
        review['quotedEvidence'] = raw_text.splitlines()[0]
    record = dict(frozen=True, draftVersionId=version, actualDraft=raw_text,
                  attachmentRefs=attachments, submittedAsFinal=True, intent='final',
                  studentMessage=message, intentReview=review,
                  historicalSubmissionEvidence=dict(
                      sourceLog='手机课堂记录/D1课堂时序.md',
                      submittedAt=item['submittedAt'], checkTimeEvidence=item['checkTimeEvidence'],
                      timestampPrecision='既存时序为分钟精度；非新观察、非重新计时',
                      actualAssessment=item['actualAssessment'],
                      helpStatus='按原课堂跟写与求助记录保留，未授独立/保持/迁移',
                      minuteCreditGranted=False, learningCreditGranted=False,
                      originalFile=item['file'], originalFileSHA256=manifest['sources'][item['file']]))
    record['draftContentSHA256'] = gate.draft_content_sha256(record)
    record['submissionBinding'] = dict(
        sourceMessageId=mid, draftVersionId=version,
        draftContentSHA256=record['draftContentSHA256'],
        actualSourceInspection=item['file'] + ' 原件实际核读；' + item['actualAssessment'])
    errors = gate.check_final_frozen_submission(record)
    if errors:
        raise ValueError('；'.join(errors))
    return record


def transform(gate, registry, runtime):
    manifest = read_sources()
    if gate.recovery.object_sha(runtime) != gate.recovery.object_sha(json.loads(
            (B / FOLDER / '证据原件/补登前正式运行账.json').read_text())):
        raise ValueError('此窄范围补登只能从已核原账执行一次；原账已变须重新核对，不能重跑覆盖')
    authorization = runtime.get('authorization', {})
    if not (authorization.get('explicitFormalStart') is True and authorization.get('sourceUserMessage') and authorization.get('grantedAfterUpgrade')):
        raise ValueError('缺原正式开课授权，不能补写正式学习记录')
    if (runtime.get('formalStarted') is not True or runtime.get('day') != 1 or
            runtime.get('occupiedClock', {}).get('closed') or runtime.get('normalTimeDebt')):
        raise ValueError('不符真实已开课第1天且未封存、无未结普通欠时的原状态')
    new = copy.deepcopy(runtime)
    rows = []
    for item in manifest['items']:
        task = gate.resolve_learning_task_event(registry, new, item['taskId'])
        sid = task['writeStageId']
        check = runtime.get('completedStages', {}).get(task['checkStageId'], {})
        if not (check.get('complete') is True and check.get('formal') is True and check.get('actualEvidence')):
            raise ValueError('缺原当面核答证据：' + task['checkStageId'])
        if sid in runtime.get('completedStages', {}):
            raise ValueError('禁止覆盖已有完成阶段：' + sid)
        if item['taskId'] == 'R5-FIRST:A1':
            attempt = new['activeAttempts'][sid]
            if not (attempt.get('writeClosed') is True and attempt.get('writeCloseEvidence') and
                    attempt.get('timingObservations') and not attempt['writeCloseEvidence'].get('unfinishedActions')):
                raise ValueError('A1原可信收稿/计时/欠时结算未完成，不能绕过')
            version = attempt['writeCloseEvidence']['draftVersionId']
        else:
            if sid in new.get('activeAttempts', {}):
                raise ValueError('禁止改签已有尝试：' + sid)
            aid = 'HISTORICAL-D1:' + hashlib.sha256(sid.encode()).hexdigest()[:24]
            version = 'HISTORICAL-DRAFT:' + manifest['sources'][item['file']]
            # 只补建原时序可证的收稿身份，不伪造时钟锚、扣费、净作答分钟。
            new.setdefault('activeAttempts', {})[sid] = dict(
                attemptId=aid, activityId=task['costOwner'], writeStageId=sid,
                sourceConfigSHA256=registry['sourceConfigSHA256'], writeClosed=True,
                timingUnknown=True, timingNote='旧课堂只有提交时刻，净作答分钟未知；不补计时、不抵扣分钟。',
                startedEvidence=dict(sourceMessageId='历史课堂时序：' + sid,
                    actualSourceInspection='手机课堂记录/D1课堂时序.md 原发题→提交→核答记录；旧课堂整体占用已存'),
                writeCloseEvidence=dict(actualSnapshotEvidence=item['file'],
                    submittedAt=item['submittedAt'], historicalReconciliationOnly=True))
        record = draft_record(gate, manifest, item, version)
        new['currentStageId'] = task['freezeStageId']
        new = gate.freeze_trusted_learning_draft(registry, new, item['taskId'], record)
        # 原冻结只授最终提交就绪；补上可回查原稿与已存在核答引用，不改旧核答。
        new['completedStages'][sid]['actualEvidence']['historicalReconciliation'] = dict(
            sourceLog='手机课堂记录/D1课堂时序.md', sourceFile=item['file'],
            sourceFileSHA256=manifest['sources'][item['file']],
            existingCheckStageId=task['checkStageId'], existingCheckSHA256=gate.recovery.object_sha(check),
            submissionTime=item['submittedAt'], existingCheckTimeEvidence=item['checkTimeEvidence'],
            identity='只补历史提交；旧核答及受助/遗漏原样保留，非新增正确、独立或保持')
        rows.append(dict(stageId=sid, freezeMilestoneId=task['freezeMilestoneId'],
                         sourceFile=item['file'], existingCheckStageId=task['checkStageId']))
    # 已完成前段后的首个未完目标，由登记日序推得，不凭历史checkpoint重开A1。
    stages = [s for a in sorted((a for a in registry['activities'] if a['day'] == 1),
                               key=lambda a: a['order']) for s in a['stages']]
    current = next(s['stageId'] for s in stages if s['stageId'] not in new['completedStages'])
    if current != 'R5-FIRST:B2#ROUND#GUIDED-WRITE':
        raise ValueError('补登后恢复点不是B2跟写：' + current)
    new['currentStageId'] = current
    # 原checkpoint保原字节；这是历史收稿断点，简报不得把它冒作当前未完点。
    new.setdefault('historicalSubmissionReconciliations', {})['D1-FIVE-SUBMISSIONS-20261116'] = dict(
        manifest=str(MANIFEST), manifestSHA256=MANIFEST_SHA, items=rows,
        originalRuntimeSHA256=manifest['originalRuntimeSHA256'], nextStageId=current,
        oldCheckpointPreserved=True, additionalMinutes=0, additionalLearningResults=0)
    allowed = {'activeAttempts', 'frozenDrafts', 'completedStages', 'currentStageId',
               'recoveryRevision', 'historicalSubmissionReconciliations'}
    for key in set(runtime) | set(new):
        if key not in allowed and runtime.get(key) != new.get(key):
            raise ValueError('历史补登越界改字段：' + key)
    for sid, fact in runtime['completedStages'].items():
        if fact != new['completedStages'][sid]:
            raise ValueError('旧核答/完成签字被改写')
    for sid, attempt in runtime['activeAttempts'].items():
        if attempt != new['activeAttempts'][sid]:
            raise ValueError('旧attempt或原计时被改写')
    return new


def execute(expected_sha, apply=False):
    gate = load_gate()
    registry = json.loads((B / REGISTRY).read_text(encoding='utf-8-sig'))
    controls = {p: sha(B / p) for p in (
        REGISTRY, Path('方案/课堂执行/R5当前升级准入.json'), Path('当前版本.json'))}

    def recheck():
        read_sources()
        if any(sha(B / p) != digest for p, digest in controls.items()):
            raise ValueError('等锁或提交期间登记/准入/版本已变')
        admission = gate.inspect_current()
        if not admission.get('allowed'):
            raise ValueError('原课堂准入未通过：' + '；'.join(admission.get('reasons', [])))

    def admitted_transform(runtime):
        recheck()
        new = transform(gate, registry, runtime)
        recheck()
        return new

    if sha(B / RUNTIME) != expected_sha:
        raise ValueError('运行账SHA不符，先读最新原账')
    if apply:
        return gate.recovery.atomic_runtime_update(B / RUNTIME, expected_sha, admitted_transform)
    return dict(beforeSHA256=expected_sha, runtime=admitted_transform(json.loads((B / RUNTIME).read_text())))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-runtime-sha', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    result = execute(args.expected_runtime_sha, args.apply)
    runtime = result.pop('runtime')
    print(json.dumps(dict(result, applied=args.apply,
        completedStages=len(runtime['completedStages']), frozenDrafts=len(runtime['frozenDrafts']),
        nextStageId=runtime['currentStageId'], additionalMinutes=0), ensure_ascii=False, indent=2))
