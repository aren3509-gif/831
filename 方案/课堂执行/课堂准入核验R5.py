"""只读准入检查。拒绝不等于教学效果已验证；通过也不写任何学习状态。"""
from pathlib import Path
import argparse, hashlib, json, math, importlib.util

_recovery_spec = importlib.util.spec_from_file_location("r5_recovery_runtime", Path(__file__).with_name("补救槽运行R5-分轮增量.py"))
recovery = importlib.util.module_from_spec(_recovery_spec)
_recovery_spec.loader.exec_module(recovery)

B = Path(__file__).resolve().parents[2]

def finite_minutes(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0

def check_plan(plan):
    errors=[]; activities={}; days=plan.get('days',[])
    if len(days)!=30 or {d.get('day') for d in days}!=set(range(1,31)):
        errors.append('计划必须恰有第1—30日，不能出现第31/32日或重复日')
    for d in days:
        num=d.get('day'); vals=[d.get(k) for k in ['fixedMinutes','openingMinutes','repairReserveMinutes','otherFlexMinutes','capacityMinutes']]
        if not all(finite_minutes(v) for v in vals):
            errors.append(f'第{num}日分钟缺失、非有限数或为负');continue
        if vals[-1]!=300 or abs(sum(vals[:-1])-300)>1e-7:
            errors.append(f'第{num}日全部占用必须合计300净分钟')
        if d['openingMinutes']!=5 or d['repairReserveMinutes']<=0:
            errors.append(f'第{num}日须保开结5分钟及配置中明确的正补救额度，不能换成普通机动')
        total=0
        for order,a in enumerate(d.get('activities',[])):
            aid=a.get('id',a.get('activityId')); m=a.get('minutes')
            if not aid or aid in activities:errors.append(f'活动ID缺失或重复计费：{aid}')
            if not finite_minutes(m) or m<=0: errors.append(f'{aid}缺真实正分钟')
            else: total+=m
            activities[aid]=dict(day=num,order=order,minutes=m,prerequisites=a.get('prerequisites',[]))
        if abs(total-d['fixedMinutes'])>1e-7:errors.append(f'第{num}日活动和与固定预算不符')
    repair=[d.get('repairReserveMinutes') for d in days]
    if not all(finite_minutes(v) and v>0 for v in repair) or abs(sum(repair)-450)>1e-7:
        errors.append('30日补救额度必须按真实配置合计450分钟')
    for aid,a in activities.items():
        for p in a['prerequisites']:
            pid=p.get('id',p.get('activityId')); prior=activities.get(pid);gap=p.get('gapDays',0)
            if not prior:errors.append(f'{aid}前置未安排：{pid}');continue
            if not finite_minutes(gap):errors.append(f'{aid}前置间隔非法');continue
            if a['day']-prior['day']<gap or (a['day']==prior['day'] and a['order']<=prior['order']):
                errors.append(f'{aid}前置顺序/间隔不成立：{pid}')
    return errors

def check_registration(registry, plan=None, canonical_members=None):
    errors=[];acts=registry.get('activities',[]); ids={a.get('activityId') for a in acts};stages={}
    if len(ids)!=len(acts) or None in ids:errors.append('登记活动ID缺失或重复')
    for a in acts:
        used=0
        if not a.get('stages'):errors.append(f'活动没有实际子阶段：{a.get("activityId")}')
        for stage_order,s in enumerate(a.get('stages',[])):
            sid=s.get('stageId');m=s.get('minutes')
            if not sid or sid in stages:errors.append(f'子阶段ID缺失或重复：{sid}')
            stages[sid]=dict(s,activityId=a['activityId'],day=a.get('day'),activityOrder=a.get('order'),stageOrder=stage_order)
            if not finite_minutes(m) or m<=0: errors.append(f'子阶段分钟无效：{sid}')
            else:used+=m
        if not finite_minutes(a.get('minutes')) or abs(used-a.get('minutes',0))>1e-7:
            errors.append(f'子阶段必须覆盖且不超出宿主分钟：{a.get("activityId")}')
    if plan is not None:
        actual={a.get('id',a.get('activityId')):(d['day'],order,a['minutes']) for d in plan['days'] for order,a in enumerate(d['activities'],1)}
        registered={a['activityId']:(a.get('day'),a.get('order'),a.get('minutes')) for a in acts}
        if set(actual)!=set(registered):errors.append('登记与正式日表活动集合不相同')
        for aid in set(actual)&set(registered):
            if actual[aid]!=registered[aid]:errors.append(f'登记与正式日表的日号/顺序/分钟不相同：{aid}')
    routes=registry.get('scopeRoutes',[])
    if len(routes)!=182 or len({x.get('scopeId') for x in routes})!=182:errors.append('原问范围不是完整182唯一项')
    outputs=[k for x in routes for k in x.get('outputKeys',[])]
    if len(outputs)!=425 or len(set(outputs))!=425:errors.append('原输出不是完整425唯一项')
    for x in routes:
        if not x.get('outputKeys'):errors.append(f'原问没有输出：{x.get("scopeId")}')
    if canonical_members is not None:
        expected={m['scopeId']:{o['key'] for o in m['outputs']} for m in canonical_members}
        registered={r.get('scopeId'):set(r.get('outputKeys',[])) for r in routes}
        if set(expected)!=set(registered):errors.append('登记范围与实际已核原问集合不同，数量相等不能代替身份')
        for sid in set(expected)&set(registered):
            if expected[sid]!=registered[sid]:errors.append(f'登记原输出与实际题目不一致：{sid}')
    all_scopes={x['scopeId'] for x in routes}
    tasks=registry.get('learningTasks',[]);task_ids={t.get('taskId') for t in tasks}
    if len(task_ids)!=len(tasks) or None in task_ids:errors.append('教学任务ID缺失或重复')
    for t in tasks:
        if not t.get('outputKeys') or len(t['outputKeys'])!=len(set(t['outputKeys'])):
            errors.append(f'教学任务缺完整唯一输出：{t.get("taskId")}')
        if not set(t.get('comparisonTargetScopeIds',[]))<=all_scopes:
            errors.append(f'教学任务比较对象范围未知：{t.get("taskId")}')
    for sid,s in stages.items():
        if not set(s.get('scopeIds',[]))<=all_scopes:errors.append(f'子阶段绑定未知范围：{sid}')
        if not set(s.get('learningTaskIds',[]))<=task_ids:errors.append(f'子阶段绑定未知教学任务：{sid}')
        for r in s.get('prerequisites',[]):
            pid=r.get('stageId',r.get('id')) if isinstance(r,dict) else r
            prior=stages.get(pid)
            if not prior:errors.append(f'子阶段前置未登记：{sid}←{pid}');continue
            gap=r.get('minGapDays',r.get('minimumGapDays',r.get('gapDays',0))) if isinstance(r,dict) else 0
            if not finite_minutes(gap):errors.append(f'子阶段前置间隔非法：{sid}');continue
            if s['activityId']==prior['activityId']:
                if prior['stageOrder']>=s['stageOrder'] or gap>0:errors.append(f'同课实际前置晚到/自依赖：{sid}←{pid}')
            elif plan is not None:
                akey=(s['day'],s['activityOrder']);pkey=(prior['day'],prior['activityOrder'])
                if pkey>=akey or s['day']-prior['day']<gap:errors.append(f'跨课子阶段顺序/间隔不成立：{sid}←{pid}')
    if plan is not None:
        for route in routes:
            for role in [route.get('originalFirst',{}),route.get('completeBaseline',{})]+route.get('retentionEvents',[]):
                for field,owner in [('writeStageId',role.get('activityId')),('freezeStageId',role.get('freezeActivityId',role.get('activityId'))),('checkStageId',role.get('checkActivityId',role.get('activityId')))]:
                    stage=stages.get(role.get(field))
                    if not stage or stage['activityId']!=owner:errors.append(f'范围实际写冻核归属无效：{route.get("scopeId")}/{field}')
                if role.get('timedFreezeStageId'):
                    timed=stages.get(role['timedFreezeStageId'])
                    if not timed or timed['activityId']!=role.get('activityId'):
                        errors.append(f'限时稿冻结必须归本次限时写阶段：{route.get("scopeId")}')
            for event in route.get('retentionEvents',[]):
                baseline=stages.get(event.get('baselineCheckStageId'));later=stages.get(event.get('writeStageId'))
                gap=event.get('minGapDays')
                if not baseline or not later or not finite_minutes(gap) or gap<2 or later['day']-baseline['day']<gap:
                    errors.append(f'范围保持计划未留足真实基线核答后的至少2日：{route.get("scopeId")}')
    errors += recovery.check_day_budget(registry, plan)
    errors += check_delivery_round_registration(registry)
    return errors

def inspect_student_intent(message, review):
    """判读必须指回真实消息；程序只拦明显矛盾，不冒自然语言理解器。"""
    errors = []
    text = message.get('text', '')
    intent = review.get('intent')
    if intent not in ['final', 'help', 'draft', 'critique']:
        errors.append('须先判读实际意图：final/help/draft/critique')
    if not message.get('messageId') or not (text or message.get('attachmentRefs')):
        errors.append('缺实际学生消息或附件，不能凭教师代填提交意图')
    if review.get('sourceMessageId') != message.get('messageId') or not review.get('reason'):
        errors.append('意图判读未绑定本条真实消息及具体理由')
    quote = review.get('quotedEvidence')
    if quote and quote not in text:
        errors.append('意图引句不在学生原消息中')
    if not quote and not (message.get('attachmentRefs') and review.get('attachmentInspectionEvidence')):
        errors.append('缺实际原话或附件判读依据')
    # 这里只处理明确未完成/求助/教师批评，避免程序靠有式子便认成交卷。
    nonfinal_cues = ['还没写完', '尚未完成', '不是交卷', '先写到这', '只问这一', '这一步怎么', '先解释一下', '你还没讲', '你没有讲']
    if intent == 'final' and any(x in (quote or '') for x in nonfinal_cues):
        errors.append('所据当前原句仍在写/求助/批评教学，不能提前当最终提交')
    if intent == 'final' and any(x in text for x in nonfinal_cues) and not any(x in (quote or '') for x in nonfinal_cues) and not review.get('supersededTextExplanation'):
        errors.append('同条有未完/求助字句，须核其是历史引述还是当前意图，不能凭关键词或任截一句判交卷')
    if intent == 'final' and review.get('completionBasis') not in ['explicitFinalWords', 'explicitFinalSubmission', 'completeResponseToAssignedSubmission']:
        errors.append('final缺明确交卷或完整回应既定提交任务的判读依据')
    return errors


def draft_content_sha256(record):
    """绑定原文与原附件内容；版本号不是内容证据，不改写或归一化原稿。"""
    payload = {'actualDraft': record.get('actualDraft'),
               'attachmentRefs': record.get('attachmentRefs', [])}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def check_attachment_refs(record):
    errors = []
    for ref in record.get('attachmentRefs', []):
        digest = ref.get('sha256') if isinstance(ref, dict) else None
        if not (isinstance(ref, dict) and ref.get('sourceRef') and
                isinstance(digest, str) and len(digest) == 64 and
                all(c in '0123456789abcdef' for c in digest)):
            errors.append('原附件须绑定稳定来源及实际内容指纹，文件名不能代替')
    return errors


def check_frozen_content(record):
    errors = check_attachment_refs(record)
    if not (record.get('frozen') is True and record.get('draftVersionId') and
            (record.get('actualDraft') or record.get('attachmentRefs'))):
        errors.append('缺实际冻结原稿/附件及版本')
    if record.get('draftContentSHA256') != draft_content_sha256(record):
        errors.append('冻结内容指纹缺失或与原文/附件不一致')
    return errors


def check_final_frozen_submission(record):
    """保存半稿不开放核答；最终提交可以有错或漏问，不要求先做对。"""
    errors = check_frozen_content(record)
    message = record.get('studentMessage', {})
    review = record.get('intentReview', {})
    errors += inspect_student_intent(message, review)
    if record.get('submittedAsFinal') is not True or review.get('intent') != 'final':
        errors.append('只冻结了半稿/求助，尚非最终提交；不得释放完整核答')
    if record.get('intent') not in [None, 'final']:
        errors.append('冻结记录的求助/半稿身份与最终提交标记冲突')
    binding = record.get('submissionBinding', {})
    if not (binding.get('sourceMessageId') == message.get('messageId') and
            binding.get('draftVersionId') == record.get('draftVersionId') and
            binding.get('draftContentSHA256') == draft_content_sha256(record) and
            binding.get('actualSourceInspection')):
        errors.append('最终提交判读未绑定该条真实消息与这份具体原稿')
    return errors


def check_dialogue_contract(registry, runtime, request, stage):
    """局部进展与完整证据分路；逐输出受助不污染无关输出。"""
    errors = []
    action = request.get('action', 'release')
    if action not in ['recordEvidence', 'recordAssessment', 'recordProgress']:
        return errors
    message = request.get('studentMessage', {})
    review = request.get('intentReview', {})
    errors += inspect_student_intent(message, review)
    routes = {x['scopeId']: x for x in registry.get('scopeRoutes', [])}
    tasks = {x['taskId']: x for x in registry.get('learningTasks', [])}
    permitted = set()
    for sid in stage.get('scopeIds', []):
        permitted.update(routes.get(sid, {}).get('outputKeys', []))
    for tid in stage.get('learningTaskIds', []):
        permitted.update(tasks.get(tid, {}).get('outputKeys', []))
    if action == 'recordProgress':
        p = request.get('progress', {})
        if not p.get('actualSnapshot') or not p.get('draftVersionId'):
            errors.append('局部保存须保实际半稿/求助原话及版本')
        if any(p.get(k) is not None for k in ['wholeResult', 'completeBaseline', 'retentionPassed', 'transferPassed', 'officialScore']):
            errors.append('局部进展不得附整问通过/失败、完整基线或分数')
        for x in p.get('outputObservations', []):
            if x.get('outputKey') not in permitted:
                errors.append('局部观察输出不属当前实际阶段')
            if x.get('status') not in ['present-unchecked', 'correct', 'incorrect', 'unanswered', 'unclear', 'pending-review']:
                errors.append('局部输出状态不明确')
            if x.get('status') in ['correct', 'incorrect'] and not (x.get('draftEvidence') and x.get('mathematicalReason')):
                errors.append('局部对错须有原稿位置和数学依据，不能仅凭参考路线不同')
            if x.get('status') == 'incorrect' and x.get('reasonCode') == 'different-from-reference-only':
                errors.append('与范文路线不同不是错误依据')
        for h in p.get('assistanceToRecord', []):
            if not h.get('outputKeys') or not set(h['outputKeys']) <= permitted or not h.get('actualHelpContent'):
                errors.append('帮助须定位实际内容与受影响输出，不能泛记全科受助或漏记')
            active=runtime.get('activeAttempts', {}).get(stage['stageId'], {})
            if not h.get('attemptId') or h['attemptId'] != active.get('attemptId') or not active.get('startedEvidence'):
                errors.append('新增帮助未绑定真实本次尝试，不能生成以后无法追溯的受助记录')
        if request.get('teacherResponse') or request.get('newTeachingOrFeedback'):
            errors.append('保存局部记录不包含免费反馈；实际回复另走有分钟的已审发送阶段')
        return errors
    e = request.get('evidence', {})
    if review.get('intent') != 'final':
        errors.append('求助/半稿/教学批评只保存局部事实，不登记完整结果')
    if not e.get('draftVersionId') or not e.get('attemptId'):
        errors.append('完整证据缺本次实际尝试与冻结稿版本')
    attempt, source_errors = current_assessment_source(registry, runtime, request, stage)
    errors += source_errors
    checks = e.get('outputChecks', [])
    keys = [x.get('outputKey') for x in checks]
    if len(keys) != len(set(keys)) or set(keys) != set(e.get('outputKeys', [])):
        errors.append('须逐项核本次实际输出，只有输出ID清单不能记完整')
    for x in checks:
        if action == 'recordEvidence' and (x.get('status') != 'correct' or not (x.get('draftEvidence') and x.get('mathematicalReason'))):
            errors.append('本稿仍有未交/待核/错误输出，保存局部核答，不授完整通过')
        if action == 'recordAssessment':
            if x.get('status') not in ['correct', 'incorrect', 'unanswered', 'unclear', 'pending-review']:
                errors.append('最终尝试的逐输出核答状态不明')
            if x.get('status') in ['correct', 'incorrect'] and not (x.get('draftEvidence') and x.get('mathematicalReason')):
                errors.append('最终对错判读须绑定原稿与数学理由')
            if x.get('status') == 'incorrect' and x.get('reasonCode') == 'different-from-reference-only':
                errors.append('最终稿不能仅因与范文路线不同判错')
        if x.get('reasonCode') == 'reference-route-match-only':
            errors.append('核答须核合法条件、推理和全部所求，不能只匹配范文步骤')
    assisted = set()
    for h in runtime.get('outputAssistance', []):
        if not h.get('attemptId') and (not h.get('outputKeys') or set(h.get('outputKeys', [])) & set(e.get('outputKeys', []))):
            errors.append('既有帮助关联不明，须先核实际尝试归属，不能默认与本次无关')
        if h.get('attemptId') == e.get('attemptId'):
            assisted.update(h.get('outputKeys', []))
    affected = assisted & set(e.get('outputKeys', []))
    if affected and (e.get('helpLevel') == 'none' or e.get('identity') != 'assisted'):
        errors.append('本次这些输出已受实际帮助，不能登记无提示整问：' + ','.join(sorted(affected)))
    if action == 'recordAssessment':
        statuses={x.get('status') for x in checks}
        expected=('pending' if statuses & {'unclear','pending-review'} else 'incomplete' if 'unanswered' in statuses else 'incorrect' if 'incorrect' in statuses else 'correct')
        if e.get('outcome') != expected or e.get('resultScope') != 'attempt-only':
            errors.append('尝试身份与通过结果分开：最终评估须按实际输出记correct/incorrect/incomplete/pending，且只评本次尝试')
        if any(e.get(k) not in [None,False] for k in ['completeBaseline','retentionPassed','transferPassed','scopeMastered']):
            errors.append('最终尝试评估不自动建立完整基线或保持/迁移通过')
    return errors


def check_assessment_release(registry, runtime, request, material):
    """限时及无提示续做期间不插入讲解；教师自读不等于给学生。"""
    if request.get('action', 'release') not in ['release', 'resume'] or request.get('audience') != 'student':
        return []
    groups = {g['groupId']: g for g in registry.get('timedGroups', [])}
    active = [(gid, state) for gid, state in runtime.get('assessmentSessions', {}).items()
              if state.get('phase') in ['timed-writing', 'unprompted-continuation'] and not state.get('phaseFrozen')]
    errors = []
    for gid, state in active:
        group = groups.get(gid, {})
        net = material.get('contentType') == 'netQuestion' or (material.get('protection') or {}).get('content') == 'originalQuestion'
        neutral = material.get('contentType') == 'neutralTimerAdministration'
        if not group or request.get('activityId') not in group.get('activityIds', []) or not (net or neutral):
            errors.append('整卷/混合卷独立写作中不得插教或核答；先冻结当前限时稿，再另排有预算讲解')
        if not state.get('startedEvidence'):
            errors.append('独立计时状态缺真实开始依据')
    return errors


def check_continuation_slots(registry, runtime, continuation):
    """只核可信运行端已经原子登记的槽，不由只读request自占预算。"""
    return recovery.check_registered(registry, runtime, continuation)


def check_preparation_rollback(current_runtime, proposed_runtime):
    """准备文件可以回退，实际消息/原稿/曝光/帮助/计时/结果一律保留。"""
    if current_runtime != proposed_runtime:
        return ['准备回滚不得改动任何实际课堂运行事实；需更正的判读另追加更正记录，不回退原稿/曝光/帮助/计时']
    return []


def inspect_preparation_rollback_file(proposal_path):
    """真实只读入口：当前事实只从正式运行文件读，不接受请求替造current。"""
    proposal_file=Path(proposal_path).resolve();proposal_file.relative_to(B.resolve())
    proposal=json.loads(proposal_file.read_text(encoding='utf-8-sig'))
    current_file=B/'方案/课堂执行/正式课堂运行证据R5.json'
    raw=current_file.read_bytes() if current_file.exists() else None
    current=json.loads(raw.decode('utf-8-sig')) if raw is not None else {}
    current_sha=hashlib.sha256(raw).hexdigest() if raw is not None else None
    errors=[]
    if proposal.get('expectedCurrentRuntimeSHA256')!=current_sha:errors.append('回滚前实际运行字节已变，须重读当前事实')
    if 'currentRuntime' in proposal:errors.append('当前运行事实不得由回滚请求提供')
    if not isinstance(proposal.get('proposedRuntime'),dict):errors.append('缺明确拟保留的运行事实对象')
    else:errors+=check_preparation_rollback(current,proposal['proposedRuntime'])
    return {'allowed':not errors,'reasons':errors,'readOnly':True,'action':'preparation-rollback-check-only','currentRuntimeSHA256':current_sha,'classroomAdmissionGranted':False,'studentFactsWritten':0,'limit':'只读核回滚不退事实，不执行回滚、不准开课；准备文件仍须当前来源与内容核验。'}


def check_unseen_claim(registry, runtime, request):
    """未见身份查本次尝试开始前的真实曝光复核，不能由请求自报未见。"""
    e=request.get('evidence',{})
    if not e.get('claimedUnseen'):
        return []
    errors=[]
    if e.get('identity')!='transfer':
        errors.append('未见仅是迁移的附加身份，不替代独立/保持或限时身份')
    if e.get('exposed'):
        errors.append('已曝光任务不能称未见')
    target={'kind':'learningTask' if e.get('learningTaskId') else 'originalScope',
            'id':e.get('learningTaskId') or e.get('scopeId')}
    audit=runtime.get('priorExposureAudits',{}).get(e.get('attemptId'),{})
    pair=recovery.stage_index(registry).get(request.get('stageId'))
    if not pair:return ['曝光核查的当前阶段未登记']
    attempt, source_errors=current_assessment_source(registry,runtime,request,pair[1])
    errors+=source_errors
    fingerprint=attempt.get('questionFingerprint')
    valid_fingerprint=isinstance(fingerprint,str) and len(fingerprint)==64 and all(c in '0123456789abcdef' for c in fingerprint)
    if not (attempt.get('attemptId')==e.get('attemptId') and attempt.get('startedEvidence')
            and valid_fingerprint and audit.get('questionFingerprint')==fingerprint):
        errors.append('曝光核查未绑定本次实际冻结题面指纹，旧版本或请求自报不能替代')
    if not (audit.get('attemptId')==e.get('attemptId') and audit.get('target')==target
            and audit.get('completedBeforeAttemptStart') is True
            and audit.get('coversTrialAndFormal') is True
            and audit.get('sameContentDifferentIdChecked') is True
            and audit.get('questionVersionEvidence') and audit.get('historySourceEvidence')
            and audit.get('reviewReason') and isinstance(audit.get('earlierExposures'),list)):
        errors.append('缺本次开始前覆盖试课/正式及同内容异ID的实际曝光核查；未知不能称未见')
    elif audit['earlierExposures']:
        errors.append('真实曝光记录已有同任务题面/答案/方法，不能以请求exposed=false改称未见')
    return errors


"""仅供生成器拼入准入候选；无文件写入，不更改费用或学习事实。"""


def delivery_round_tasks(registry):
    return {t.get('writeStageId'): t for t in registry.get('learningTasks', []) if t.get('deliveryRounds')}


def check_delivery_round_registration(registry):
    errors=[]; seen_rounds=set(); seen_checks=set(); seen_freezes=set()
    tasks=[t for t in registry.get('learningTasks',[]) if t.get('deliveryRounds')]
    stage_map=recovery.stage_index(registry)
    if len({t.get('writeStageId') for t in tasks})!=len(tasks):
        errors.append('同一付费阶段不能重复绑定多个分轮整工具任务')
    for task in tasks:
        sid=task.get('writeStageId'); pair=stage_map.get(sid)
        if not pair or task.get('checkStageId')!=sid or task.get('freezeStageId')!=sid:
            errors.append('分轮须保原单一写冻核付费阶段');continue
        activity,stage=pair;rounds=task['deliveryRounds']; previous=None;all_outputs=[]
        if len(rounds)<2:errors.append('分轮任务至少需要两轮明确目标')
        if task.get('requiredGoalChecks')!=[q.get('feedbackCompleteMilestoneId') for q in rounds]:
            errors.append('整工具必需核答清单与实际轮次不一致')
        for order,q in enumerate(rounds):
            rid=q.get('roundId');freeze=q.get('writeFreezeMilestoneId');checked=q.get('feedbackCompleteMilestoneId')
            if (not rid or rid in seen_rounds or not freeze or freeze in seen_freezes or
                    not checked or checked in seen_checks or freeze==task.get('freezeMilestoneId') or checked==freeze):
                errors.append('分轮身份/冻结/核答里程碑缺失、重复或冒父级冻结')
            seen_rounds.add(rid);seen_freezes.add(freeze);seen_checks.add(checked)
            keys=q.get('originalOutputKeys',[])
            if not keys or len(set(keys))!=len(keys):errors.append('本轮缺完整唯一输出')
            all_outputs.extend(keys)
            if q.get('sequenceWithinPaidStage')!=order or q.get('requiredPreviousGoalCheck')!=previous:
                errors.append('分轮顺序和真实前轮核答依赖链不一致')
            mats=[m for m in registry.get('materials',[]) if m.get('stageId')==sid and m.get('deliveryRoundId')==rid]
            if sorted(m.get('contentType','') for m in mats)!=['answer','netQuestion','teaching']:
                errors.append('每轮必须恰有本轮teacher/net/answer三份准确材料')
            for m in mats:
                if (m.get('activityId')!=activity['activityId'] or m.get('sequenceWithinPaidStage')!=order or
                        m.get('requiredPreviousGoalCheck')!=previous or m.get('feedbackCompleteMilestoneId')!=checked or
                        m.get('roundOutputKeys')!=keys or m.get('roundFreezeMilestoneId')!=freeze):
                    errors.append('分轮材料与实际任务身份/输出/冻结/前轮依赖不一致')
                if m.get('contentType')=='answer':
                    if m.get('requiresFrozenDraft')!=freeze or m.get('requiresAllFrozenDrafts') not in (None,[],[freeze]):
                        errors.append('本轮核答只能绑定本轮最终冻稿，不能用前轮/父级稿替代')
                elif m.get('requiresFrozenDraft') or m.get('requiresAllFrozenDrafts'):
                    errors.append('本轮teacher/net不得夹带错误核答冻结门')
            previous=checked
        if len(all_outputs)!=len(set(all_outputs)) or set(all_outputs)!=set(task.get('outputKeys',[])):
            errors.append('分轮输出并集必须完整等于原工具且不重复')
        valid={q.get('roundId') for q in rounds}
        if any(m.get('deliveryRoundId') not in valid for m in registry.get('materials',[]) if m.get('stageId')==sid):
            errors.append('已分轮工具仍留旧flat或未知轮材料，不能绕开停点')
    return list(dict.fromkeys(errors))


def check_round_frozen(registry,runtime,task,round_spec,expected_attempt=None):
    errors=[];sid=task['writeStageId']
    active=runtime.get('activeAttempts',{}).get(sid,{})
    attempt=expected_attempt or active.get('attemptId')
    if not attempt or (expected_attempt is None and not active.get('startedEvidence')):
        errors.append('分轮稿缺当前真实整工具尝试，不能借上一轮次/试课稿')
    frozen=runtime.get('frozenDrafts',{}).get(round_spec['writeFreezeMilestoneId'],{})
    errors+=check_final_frozen_submission(frozen)
    if frozen.get('deliveryRoundId')!=round_spec['roundId'] or frozen.get('attemptId')!=attempt:
        errors.append('冻结稿不属于本次尝试的本轮，不能借前轮/整工具/旧尝试稿')
    return errors,frozen,attempt


def check_actual_round_feedback(registry,runtime,task,round_spec,expected_attempt=None):
    """只从可信运行文件取实际核答，规划顺序/请求声明都不构成完成。"""
    errors,frozen,attempt=check_round_frozen(registry,runtime,task,round_spec,expected_attempt)
    milestone=round_spec['feedbackCompleteMilestoneId']
    record=runtime.get('deliveryRoundChecks',{}).get(milestone,{})
    stage=task['writeStageId'];owner=recovery.stage_index(registry).get(stage,({},{}))[0].get('activityId')
    expected={'activityId':owner,'stageId':stage,'learningTaskId':task['taskId'],
              'deliveryRoundId':round_spec['roundId'],'attemptId':attempt,
              'sourceConfigSHA256':registry.get('sourceConfigSHA256'),
              'freezeMilestoneId':round_spec['writeFreezeMilestoneId'],
              'draftVersionId':frozen.get('draftVersionId'),'draftContentSHA256':frozen.get('draftContentSHA256')}
    if any(record.get(k)!=v or v is None for k,v in expected.items()):
        errors.append('前轮实际核答未绑定本工具/当前尝试/准确轮稿及源配置')
    day=record.get('actualDay');current=runtime.get('day')
    if record.get('formal') is not True or not recovery.day_number(day) or not recovery.day_number(current) or day>current:
        errors.append('前轮核答缺真实正式日，计划日或未来日不能代填')
    message=record.get('feedbackMessage',{})
    if (record.get('feedbackDelivered') is not True or not message.get('messageId') or not message.get('text') or
            not record.get('feedbackDeliveryEvidence')):
        errors.append('前轮没有实际已发送的核答消息和依据，不能仅凭checked布尔值')
    checks=record.get('outputChecks',[]);keys=[c.get('outputKey') for c in checks]
    expected_keys=round_spec['originalOutputKeys']
    if len(keys)!=len(set(keys)) or set(keys)!=set(expected_keys):
        errors.append('前轮核答未逐项覆盖本轮全部输出')
    for check in checks:
        status=check.get('status')
        if (status not in ('correct','corrected-with-feedback') or not check.get('draftEvidence') or
                not check.get('mathematicalReason')):
            errors.append('前轮仍有未核/错漏/不明输出，先保真实记录与断点，不跳下一轮')
        if status=='corrected-with-feedback' and not check.get('resolutionEvidence'):
            errors.append('前轮纠回须有真实返回产物依据，不凭教师说已纠正')
    if (record.get('unresolvedOutputKeys')!=[] or record.get('readyForNextRound') is not True or
            not record.get('readinessEvidence')):
        errors.append('前轮实际断点未核清，不能推进后轮')
    return list(dict.fromkeys(errors))


def delivery_round_completed_prior(registry,runtime,stage_id,default):
    """半程补救不授整阶段；后来真实全工具完成可接替局部就绪，避免永远自锁。"""
    task=delivery_round_tasks(registry).get(stage_id)
    if task is None or default.get('completionScope')!='round-only':return default
    whole=runtime.get('completedStages',{}).get(stage_id,{})
    if not (whole.get('complete') is True and whole.get('formal') is True and whole.get('actualEvidence') and
            whole.get('attemptId')==default.get('attemptId') and whole.get('attemptId') and
            whole.get('deliveryRoundCheckIds')==task.get('requiredGoalChecks') and
            whole.get('supersedesRoundOnlyReadinessSHA256')==recovery.object_sha(default)):return default
    for q in task['deliveryRounds']:
        if check_actual_round_feedback(registry,runtime,task,q,whole['attemptId']):return default
    actual=whole.get('actualCompletionDay',whole.get('actualDay'))
    checks=runtime['deliveryRoundChecks']
    lower=max([default.get('actualCompletionDay',1)]+[checks[q['feedbackCompleteMilestoneId']]['actualDay'] for q in task['deliveryRounds']])
    if not recovery.day_number(actual) or actual<lower or actual>runtime.get('day',0):return default
    return whole


def check_delivery_round_request(registry,runtime,request,stage,material):
    tasks=delivery_round_tasks(registry);task=tasks.get(stage['stageId']);errors=[]
    # 下游若用第一轮完成冒整工具前置，照实际两轮核答再次拦住。
    for requirement in stage.get('prerequisites',[]):
        pid=requirement.get('stageId',requirement.get('id')) if isinstance(requirement,dict) else requirement
        prior_task=tasks.get(pid)
        if prior_task is None:continue
        completed=delivery_round_completed_prior(registry,runtime,pid,runtime.get('recoveredStageReadiness',{}).get(pid,runtime.get('completedStages',{}).get(pid,{})))
        if completed.get('deliveryRoundCheckIds')!=prior_task.get('requiredGoalChecks') or not completed.get('attemptId'):
            errors.append('前置只有局部轮次，缺整工具全部实际核答绑定')
        for q in prior_task['deliveryRounds']:
            errors+=check_actual_round_feedback(registry,runtime,prior_task,q,completed.get('attemptId'))
    if task is None:return list(dict.fromkeys(errors))
    errors+=check_delivery_round_registration(registry)
    round_spec=next((q for q in task['deliveryRounds'] if q['roundId']==material.get('deliveryRoundId')),None)
    if round_spec is None:
        return errors+['已分轮工具禁止通过旧flat材料绕过逐轮停点']
    kind=request.get('action','release')
    releasing=kind in ('release','resume')
    if releasing and round_spec.get('requiredPreviousGoalCheck'):
        prior=next((q for q in task['deliveryRounds'] if q['feedbackCompleteMilestoneId']==round_spec['requiredPreviousGoalCheck']),None)
        if prior is None:errors.append('后轮前置核答里程碑未登记')
        else:errors+=check_actual_round_feedback(registry,runtime,task,prior)
    if releasing and material.get('contentType')=='answer':
        extra,_,_=check_round_frozen(registry,runtime,task,round_spec)
        errors+=extra
    if kind=='recordProgress':
        observations=request.get('progress',{}).get('outputObservations',[])
        if any(c.get('outputKey') not in round_spec['originalOutputKeys'] for c in observations):
            errors.append('局部轮次记录只能观察本轮输出，不能提前记后轮或整工具')
    if kind=='recordAssessment' and (request.get('teacherResponse') or request.get('newTeachingOrFeedback')):
        errors.append('保存真实评估不包含免费核答发送；反馈仍走已付阶段的release')
    if kind=='recordEvidence' and request.get('evidence',{}).get('learningTaskId')==task['taskId']:
        if round_spec['roundId']!=task['deliveryRounds'][-1]['roundId']:
            errors.append('第一轮/中间轮不能登记整工具结果；局部结果逐轮保存')
        for q in task['deliveryRounds']:
            errors+=check_actual_round_feedback(registry,runtime,task,q)
        if request.get('evidence',{}).get('identity')!='assisted' or request.get('evidence',{}).get('helpLevel') in (None,'none'):
            errors.append('分轮反馈后的整工具汇合不能冒一次未经中间反馈的整题独立作答')
    return list(dict.fromkeys(errors))


def check_request(registry, runtime, request):
    """纯函数供真实门及隔离演练共用；不接受请求中自行声明 approved。"""
    errors=[]
    errors += check_active_paper_release(registry,runtime,request)
    if runtime.get('normalTimeDebt'):errors.append('普通作答真实超耗未结清，不可继续发课或记通过')
    execution, recovery_errors = recovery.resolve_execution(registry, runtime, request)
    assessment_ready = recovery.assessment_submission_readiness(registry, runtime, request, execution, check_final_frozen_submission)
    errors += recovery_errors + recovery.blocked_request(registry, runtime, request, assessment_ready)
    if registry.get("dayBudgetSlots") or runtime.get("continuations"):
        errors += recovery.check_runtime_schedule(registry, runtime)
    if not runtime.get('upgradeFullyAdmitted'):errors.append('整轮实改与审计尚未闭合')
    authorization=runtime.get('authorization',{})
    if not (authorization.get('explicitFormalStart') is True and authorization.get('sourceUserMessage') and authorization.get('grantedAfterUpgrade')):
        errors.append('缺升级后用户明确正式开课授权')
    if runtime.get('formalStarted') is not True:errors.append('正式课程未启动')
    day=runtime.get('day')
    if not isinstance(day,int) or isinstance(day,bool) or not 1<=day<=30:errors.append('正式日号不在1—30')
    acts={a['activityId']:a for a in registry.get('activities',[])};a=acts.get(request.get('activityId'))
    if not a:return errors+['活动未在当前已审登记中']
    if a.get('day')!=day and execution is None:errors.append('活动不在当前日；需要先形成有预算的正式重排')
    st={s['stageId']:s for s in a.get('stages',[])};s=st.get(request.get('stageId'))
    if not s:return errors+['子阶段未在当前已审登记中']
    completed=runtime.get('completedStages',{})
    for requirement in s.get('prerequisites',[]):
        if isinstance(requirement,dict):
            pid=requirement.get('stageId',requirement.get('id'))
            gaps=[requirement[k] for k in ['minGapDays','minimumGapDays','gapDays'] if k in requirement]
            if not all(finite_minutes(x) for x in gaps) or len(set(gaps))>1:
                errors.append(f'前置间隔口径冲突或非法：{pid}');continue
            gap=gaps[0] if gaps else 0
        else:pid=requirement;gap=0
        prior=delivery_round_completed_prior(registry,runtime,pid,runtime.get('recoveredStageReadiness',{}).get(pid,completed.get(pid,{})))
        if assessment_ready is not None and pid==assessment_ready['writeStageId']:
            prior=assessment_ready['prior']  # 仅本次有价核答的真实提交就绪，不写全问通过
        if not (prior.get('complete') and prior.get('actualEvidence') and prior.get('formal') is True):
            errors.append(f'缺真实正式前置：{pid}')
        actual_day=prior.get('actualCompletionDay',prior.get('actualDay'))
        if gap>0:
            if not isinstance(actual_day,int) or isinstance(actual_day,bool) or not isinstance(day,int):
                errors.append(f'前置真实完成日未知，不能沿计划代填间隔：{pid}')
            elif not 1<=actual_day<=day or day-actual_day<gap:
                errors.append(f'释放前真实前置间隔不足：{pid}')
    materials={m['materialId']:m for m in registry.get('materials',[])};m=materials.get(request.get('materialId'))
    if not m:return errors+['材料未登记，不能临时改发未审稿']
    if m.get('conditionalRecoveryOnly') and execution is None:errors.append('条件回补材料必须有本次真实断点与已登记有价续接，不作正常额外作业')
    if m.get('stageId')!=s['stageId'] or m.get('activityId')!=a['activityId']:errors.append('材料不属于当前活动/子阶段')
    if not m.get('reviewEvidence'):errors.append('材料没有内容实审依据')
    errors += check_delivery_round_request(registry,runtime,request,s,m)
    kind=request.get('action','release')
    if kind not in ['release','recordEvidence','recordAssessment','recordProgress','registerContinuation','resume']:errors.append('未知准入动作')
    errors += check_dialogue_contract(registry, runtime, request, s)
    if kind in ['recordEvidence','recordAssessment']:
        errors += check_unseen_claim(registry, runtime, request)
    errors += check_assessment_release(registry, runtime, request, m)
    if kind=='registerContinuation':
        continuation=request.get('continuation',{})
        recorded = runtime.get('continuations', {}).get(continuation.get('continuationId'), {}).get('proposal', {})
        if recorded.get('originStageId')!=s['stageId']:errors.append('续接原阶段与本次实际活动不匹配')
        errors += check_continuation_slots(registry, runtime, continuation)
    if request.get('audience') not in ['student','teacher']:errors.append('接收者身份不明确')
    if m.get('audience')=='teacher' and request.get('audience')=='student':
        teaching=(m.get('releasePolicy')=='plannedTeachingBeforeIndependent' and m.get('contentType')=='teaching'
                  and m.get('teachingDeliverySourceRefs') and not m.get('requiresFrozenDraft') and not m.get('requiresAllFrozenDrafts'))
        if not teaching:
            required=m.get('requiresAllFrozenDrafts') or [m.get('requiresFrozenDraft')]
            for draft_id in required:
                frozen=required_frozen_submission(registry,runtime,m,draft_id)
                if not draft_id:
                    errors.append('教师核答未绑定所需最终提交稿')
                errors += check_final_frozen_submission(frozen)
            errors += check_bound_learning_draft(registry,runtime,m)
    protection=m.get('protection')
    if protection:
        paper=runtime.get('papers',{}).get(protection.get('paperId'),{})
        # 答案/方法须整卷冻结；保护原题只可在被登记的整卷写阶段首次释放。
        if protection.get('content') in ['answer','method','answerGraph']:
            if not paper.get('entirePaperFrozen'):errors.append('保护卷未整卷冻结，答案/方法/答案图禁止释放')
            errors += check_protected_paper_final(registry,runtime,protection.get('paperId'))
        elif protection.get('content')=='originalQuestion':
            if not (m.get('stageId')==protection.get('paperWriteStage') and paper.get('timerStarted')) and not paper.get('entirePaperFrozen'):
                errors.append('保护原题尚未到计时整卷写阶段')
        else:errors.append('保护材料身份不清')
    remaining=runtime.get('remainingNetMinutes');spent=runtime.get('stageSpentNetMinutes',{}).get(s['stageId'],0)
    if runtime.get('timeBasis')=='occupied-wall-clock-v1':
        try:remaining=recovery.occupied_remaining_now(runtime)
        except ValueError as exc:errors.append(str(exc));remaining=None
    started=s['stageId'] in runtime.get('startedStages',[])
    if started and s['stageId'] not in runtime.get('stageSpentNetMinutes',{}):errors.append('已开始阶段缺真实已耗分钟，不能按0重算')
    if finite_minutes(spent) and spent>0:
        if not started:errors.append('未开始阶段却填已耗时，状态冲突不得抵扣分钟')
        if not runtime.get('stageTimingEvidence',{}).get(s['stageId']):errors.append('已耗分钟缺实际计时依据，不得抵扣')
    if not finite_minutes(spent) or not finite_minutes(s.get('minutes')):
        errors.append('阶段时长或已耗时未知');minimum_need=None
    else:minimum_need=max(0,s['minutes']+recovery.ordinary_stage_allowance(runtime,s['stageId'])-spent)
    if execution is not None:minimum_need=execution['minimumNeed']
    # 纯保存半稿/登记续槽不发送教学，不重收未完阶段余量；实际回复另走付费release。
    if kind in ['recordProgress','registerContinuation'] or (kind=='recordAssessment' and s['stageId'] in delivery_round_tasks(registry)):minimum_need=0
    need=request.get('additionalNetMinutes',minimum_need)
    if finite_minutes(need) and finite_minutes(minimum_need) and need<minimum_need:
        errors.append('请求分钟低于已审阶段剩余分钟，不能临时改价绕过预算')
    if not finite_minutes(remaining) or not finite_minutes(need) or need>remaining:
        errors.append('剩余净分钟不足或用时未知，须先明确重排')
    if runtime.get('unresolvedInputAmbiguity') and kind=='recordEvidence':errors.append('关键题面/手写字符未核清，不得判错或记通过')
    if runtime.get('unresolvedInputAmbiguity') and kind=='recordAssessment' and request.get('evidence',{}).get('outcome')!='pending':errors.append('字形待核只能保待核评估，不能提前判错或判对')
    if kind in ['recordEvidence','recordAssessment']:
        e=request.get('evidence',{});identity=e.get('identity')
        if identity not in ['assisted','independent','retention','typeRetention','transfer','timed']:errors.append('证据身份未明确或不支持')
        if not ((e.get('actualDraft') or e.get('attachmentRefs')) and e.get('teacherCheckEvidence')):errors.append('缺实际稿或实际内容核答，不得记结果')
        errors += check_attachment_refs(e)
        if identity in ['independent','retention','typeRetention','transfer','timed'] and e.get('helpLevel')!='none':errors.append('受助产物不得登记无提示证据')
        scope={x['scopeId']:x for x in registry.get('scopeRoutes',[])}.get(e.get('scopeId'))
        learning_task_id=e.get('learningTaskId');task=None
        if learning_task_id:
            task={x['taskId']:x for x in registry.get('learningTasks',[])}.get(learning_task_id)
            if e.get('scopeId'):errors.append('教学任务与原问证据身份必须分别登记，不得凭安全任务记原问完成')
            if learning_task_id not in s.get('learningTaskIds',[]):errors.append('教学任务不属于当前阶段')
            if not task or set(e.get('outputKeys',[]))!=set(task['outputKeys']):errors.append('教学任务未交齐自身全部输出')
        else:
            if e.get('scopeId') not in s.get('scopeIds',[]):errors.append('本范围不属于当前阶段，不得借另一活动登记通过')
            if not scope or set(e.get('outputKeys',[]))!=set(scope['outputKeys']):errors.append('未交齐本原问全部输出，不得登记整范围完成')
        if identity in ['retention','typeRetention']:
            if identity=='typeRetention':
                mapping=(scope or {}).get('completeBaseline',{})
                task_id=mapping.get('learningTaskId',mapping.get('taskId'))
                base_task={x['taskId']:x for x in registry.get('learningTasks',[])}.get(task_id,{})
                if learning_task_id or not task_id or e.get('baselineLearningTaskId')!=task_id:
                    errors.append('任务类型保持须以本原问及已审安全基线配对登记')
                if e.get('scopeId') not in base_task.get('comparisonTargetScopeIds',[]):
                    errors.append('安全基线未逐输出实审为本原问的比较对象')
                if not e.get('conditionAdaptationCheckEvidence'):
                    errors.append('缺本次条件差与必要改法的实际核查，不得只凭同类标签记类型保持')
                if e.get('sameOriginalRetention') or e.get('claimedUnseen'):
                    errors.append('安全任务到原卷的类型保持不得冒同原问再次恢复或纯未见')
                baseline=runtime.get('completeTaskBaselines',{}).get(task_id,{})
                expected_baseline_outputs=set(base_task.get('outputKeys',[]))
            elif learning_task_id:
                baseline=runtime.get('completeTaskBaselines',{}).get(learning_task_id,{})
                expected_baseline_outputs=set((task or {}).get('outputKeys',[]))
            else:
                baseline=runtime.get('completeBaselines',{}).get(e.get('scopeId'),{})
                expected_baseline_outputs=set((scope or {}).get('outputKeys',[]))
            checked=baseline.get('checkDay')
            valid_check_day=isinstance(checked,int) and not isinstance(checked,bool) and isinstance(day,int) and 1<=checked<=day
            errors += check_attachment_refs(baseline)
            if not ((baseline.get('actualDraft') or baseline.get('attachmentRefs')) and baseline.get('teacherCheckEvidence') and baseline.get('formal') is True and
                    baseline.get('complete') and baseline.get('helpLevel')=='none' and valid_check_day and
                    expected_baseline_outputs and set(baseline.get('outputKeys',[]))==expected_baseline_outputs):
                errors.append('缺真实完整无提示基线')
            elif not isinstance(day,int) or day-baseline['checkDay']<2:errors.append('当前保守路线要求核答后至少2个实际课程学习日；自然日另核，不将学习日不足记为遗忘或自然时间不足')
        if identity=='transfer':
            if not e.get('changedConditions') or not e.get('requiredAdaptation'):errors.append('缺真实条件改变和改法，不能只换数字称迁移')
            if e.get('claimedUnseen') and e.get('exposed'):errors.append('已曝光任务不能称未见')
        if identity=='timed' and not (finite_minutes(e.get('actualMinutes')) and e.get('timerEvidence') and e.get('submittedBeforeDeadline')):
            errors.append('缺真实计时及限内稿，续写不能并入限时证据')
        if e.get('officialScore') is not None and not e.get('applicableOfficialMarkScheme'):
            errors.append('缺适用官方评分依据，不得给官方分值身份')
    if kind=='resume':
        cp=runtime.get('checkpoint',{})
        if not all(cp.get(k) is not None for k in ['activityId','stageId','lastCorrectLine','helpLevel','usedNetMinutes','unfinishedActions']):
            errors.append('恢复缺具体断点、帮助、已耗分钟或未完动作')
        else:
            resume_sid=execution['originStageId'] if execution is not None else s['stageId']
            resume_aid=recovery.stage_index(registry)[resume_sid][0]['activityId']
            if cp['activityId']!=resume_aid or cp['stageId']!=resume_sid:errors.append('恢复活动/阶段不匹配，不能重置或跳讲')
        if not finite_minutes(cp.get('usedNetMinutes')):errors.append('恢复已耗时间未知，不得以0重启预算')
    return list(dict.fromkeys(errors))

def inspect_current(request_path=None, continuation_path=None):
    """从唯一目录读实际控制；全审凭证和真实授权不能由请求覆写。"""
    errors=[];gate_path=B/'方案/课堂执行/R5当前升级准入.json'
    gate=json.loads(gate_path.read_text(encoding='utf-8-sig')) if gate_path.exists() else {}
    if gate.get('fullAdmission') is not True:errors.append('当前整轮未批准，禁止课堂释放')
    registry_path=B/'方案/课堂执行/已审课堂活动登记R5.json'
    registry=json.loads(registry_path.read_text(encoding='utf-8-sig')) if registry_path.exists() else {}
    if not registry:errors.append('完整已审活动/子阶段/材料登记尚未安装')
    sources=gate.get('approvedSourceHashes',{})
    if not sources:errors.append('缺当前已审来源冻结清单')
    for rel,expected in sources.items():
        p=(B/rel).resolve()
        try:p.relative_to(B.resolve())
        except ValueError:errors.append(f'来源越界：{rel}');continue
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected:errors.append(f'来源不存在或已改变：{rel}')
    plan=json.loads((B/'方案/30天任务配置.json').read_text(encoding='utf-8-sig'))
    errors+=check_plan(plan)
    errors+=recovery.check_day_budget(registry,plan,hashlib.sha256((B/'方案/30天任务配置.json').read_bytes()).hexdigest())
    if registry:
        canonical=json.loads((B/'资料/教学备课/教师全量训练任务索引.json').read_text(encoding='utf-8-sig'))['members']
        errors+=check_registration(registry,plan,canonical)
    runtime_path=B/'方案/课堂执行/正式课堂运行证据R5.json'
    runtime=json.loads(runtime_path.read_text(encoding='utf-8-sig')) if runtime_path.exists() else {}
    runtime['upgradeFullyAdmitted']=gate.get('fullAdmission') is True and not errors
    if runtime.get('formalStarted') is not True:errors.append('正式学习尚未开始；不自动建立日期和学习结果')
    if request_path:
        q=Path(request_path).resolve();q.relative_to(B.resolve());request=json.loads(q.read_text(encoding='utf-8-sig'))
        errors+=check_request(registry,runtime,request)
    if continuation_path:
        q=Path(continuation_path).resolve();q.relative_to(B.resolve());continuation=json.loads(q.read_text(encoding='utf-8-sig'))
        errors+=check_continuation_slots(registry,runtime,continuation)
    return dict(allowed=not errors,reasons=list(dict.fromkeys(errors)),readOnly=True,studentFactsWritten=0,
        limit='自动检查只拦明确规则与字节/归属冲突；表达、数学与时间估计仍需真实内容审查和课堂实测。未接到登记的自由输出不受此程序自动拦截，教师仍须执行发送前审查。')

def commit_trusted_recovery(operation, expected_runtime_sha256, continuation_id=None,
                            request=None, timing=None, checkpoint=None, timing_observation_id=None,
                            learning_task_id=None, final_draft=None, paper_id=None,
                            start_evidence=None, expected_attempt_id=None, review_id=None,
                            clock_observation=None, next_day=None, paper_requests=None, paper_evidence=None,
                            original_write_stage_id=None):
    """仅可信教师运行端调用；唯一实际控制文件；没有CLI学生写入入口。

    inspect_current 的整轮准入、材料来源冻结、正式开课授权仍为前置。
    register/close只取持久runtime审单；begin仍走check_request全部材料保护。
    finish的真实计时与原稿依据由教师写入，不能把门通过当已执行。
    """
    admission=inspect_current()
    if not admission['allowed']:
        raise ValueError('当前真实课堂尚未准入：'+'；'.join(admission['reasons']))
    reg_path=B/'方案/课堂执行/已审课堂活动登记R5.json'
    registry=json.loads(reg_path.read_text(encoding='utf-8-sig'))
    registry_sha=hashlib.sha256(reg_path.read_bytes()).hexdigest()
    def mutate(runtime):
        if hashlib.sha256(reg_path.read_bytes()).hexdigest()!=registry_sha:
            raise ValueError('已审登记在事务前变化，须重新核源')
        authorization=runtime.get('authorization',{})
        if not (runtime.get('formalStarted') is True and authorization.get('explicitFormalStart') is True
                and authorization.get('sourceUserMessage') and authorization.get('grantedAfterUpgrade')):
            raise ValueError('实际运行文件仍无正式开课授权')
        if operation=='prepare-post-assessment-recovery':return prepare_trusted_post_assessment_recovery(registry,runtime,learning_task_id,continuation_id)
        if operation=='register':return recovery.register_reviewed(registry,runtime,continuation_id)
        if operation=='begin':
            # 整轮准入来自刚核过的实际控制文件，不要求把派生布尔值写成学习事实。
            def admitted_check(reg,run,req):return check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
            return recovery.begin_execution(registry,runtime,request or {},admitted_check)
        if operation=='finish':return recovery.finish_execution(registry,runtime,timing or {},checkpoint or {})
        if operation=='settle-time-overrun':return recovery.settle_actual_time_overrun(registry,runtime,timing_observation_id)
        if operation=='start-original-write':
            def admitted_check(reg,run,req):return check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
            return start_trusted_original_write(registry,runtime,request or {},start_evidence or {},expected_attempt_id,admitted_check)
        if operation=='finish-original-write':return finish_trusted_original_write(registry,runtime,original_write_stage_id,timing or {},checkpoint or {})
        if operation=='freeze-original-draft':return freeze_trusted_original_draft(registry,runtime,original_write_stage_id,final_draft or {})
        if operation=='start-learning-write':
            def admitted_check(reg,run,req):return check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
            return start_trusted_learning_write(registry,runtime,learning_task_id,request or {},start_evidence or {},expected_attempt_id,admitted_check)
        if operation=='finish-learning-write':return finish_trusted_learning_write(registry,runtime,learning_task_id,timing or {},checkpoint or {})
        if operation=='freeze-learning-draft':return freeze_trusted_learning_draft(registry,runtime,learning_task_id,final_draft or {})
        if operation=='freeze-continuation-local-draft':return freeze_trusted_continuation_local_draft(registry,runtime,continuation_id,(request or {}).get('materialId'),final_draft or {})
        if operation=='start-mixed':
            def admitted_check(reg,run,req):return check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
            return start_trusted_mixed(registry,runtime,paper_id,request or {},paper_evidence or {},admitted_check)
        if operation=='freeze-mixed-timed':return freeze_trusted_mixed_timed(registry,runtime,paper_id,final_draft or {},paper_evidence or {})
        if operation=='start-mixed-continuation':return continue_trusted_mixed(registry,runtime,paper_id,paper_evidence or {})
        if operation=='freeze-mixed-final':return complete_trusted_mixed(registry,runtime,paper_id,final_draft or {},paper_evidence or {})
        if operation=='close-mixed-without-continuation':return close_trusted_mixed_without_continuation(registry,runtime,paper_id,paper_evidence or {})
        if operation=='start-paper':
            def admitted_check(reg,run,req):return check_request(reg,dict(run,upgradeFullyAdmitted=True),req)
            return start_trusted_paper(registry,runtime,paper_id,paper_requests or [],paper_evidence or {},admitted_check)
        if operation=='freeze-paper-timed':return freeze_trusted_paper_timed(registry,runtime,paper_id,final_draft or {},paper_evidence or {})
        if operation=='start-paper-continuation':return start_trusted_paper_continuation(registry,runtime,paper_id,paper_evidence or {})
        if operation=='freeze-paper-final':return complete_trusted_paper(registry,runtime,paper_id,final_draft or {},paper_evidence or {})
        if operation=='settle-paper-time-debt':return settle_trusted_paper_time_debt(registry,runtime,paper_id,review_id)
        if operation=='settle-normal-time-debt':return settle_trusted_normal_time_debt(registry,runtime,learning_task_id,review_id)
        if operation=='restart-learning-attempt':return restart_trusted_learning_attempt(registry,runtime,learning_task_id,review_id)
        if operation=='clock-start':return recovery.start_occupied_day(registry,runtime,**(clock_observation or {}))
        if operation=='clock-observe':return recovery.observe_occupied_time(runtime,**(clock_observation or {}))
        if operation=='clock-pause':return recovery.pause_occupied(runtime,**(clock_observation or {}))
        if operation=='clock-resume':return recovery.resume_occupied(runtime,**(clock_observation or {}))
        if operation=='clock-close-day':return recovery.close_occupied_day(runtime,**(clock_observation or {}))
        if operation=='clock-next-day':return recovery.advance_occupied_day(registry,runtime,next_day,**(clock_observation or {}))
        if operation=='close':return recovery.close_reviewed(registry,runtime,continuation_id,check_actual_round_feedback,check_final_frozen_submission)
        raise ValueError('未知可信运行事务')
    # 与新增审单/真实余时事务共用准入边界：等待运行锁期间撤销准入也必须拦住。
    controls=[B/'方案/课堂执行/R5当前升级准入.json',B/'当前版本.json']
    if not all(p.is_file() for p in controls):raise ValueError('当前准入或版本控制不存在')
    control_hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in controls}
    def recheck_admission():
        if any(not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in control_hashes.items()):
            raise ValueError('等锁或事务期间当前准入/版本控制已变')
        if not inspect_current().get('allowed'):raise ValueError('锁内当前准入已关闭或实际来源已变')
        if any(hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in control_hashes.items()):
            raise ValueError('重新核准入期间版本控制变化')
        if hashlib.sha256(reg_path.read_bytes()).hexdigest()!=registry_sha:raise ValueError('提交前登记已变')
    def admitted_mutate(runtime):
        recheck_admission()
        new=mutate(runtime)
        recheck_admission()
        return new
    committed=recovery.atomic_runtime_update(B/'方案/课堂执行/正式课堂运行证据R5.json',expected_runtime_sha256,admitted_mutate,allow_day_transition=operation=='clock-next-day')
    committed['operation']=operation
    if paper_id:
        paper=committed['runtime'].get('papers',{}).get(paper_id,{})
        committed['paperPhase']=paper.get('phase')
        committed['continuationStarted']=paper.get('phase')=='continuation'
        committed['paperTimeDebtPending']=bool(committed['runtime'].get('paperTimeDebt'))
        if paper_id.startswith('MIX:'):
            mixed=committed['runtime'].get('assessmentSessions',{}).get(paper_id,{})
            committed['mixedPhase']=mixed.get('phase')
            committed['continuationStarted']=mixed.get('phase')=='unprompted-continuation'
            committed['normalTimeDebtPending']=bool(committed['runtime'].get('normalTimeDebt'))
    return committed


"""供当前准入门拼入：防止教师把上一任务稿误放进下一任务冻结键。"""


def resolve_original_submission_event(registry, write_stage_id):
    """从真实原问路由派生本次提交身份；不增加自编任务或原问完成记录。"""
    index = recovery.stage_index(registry)
    owner, stage = index.get(write_stage_id, ({}, {}))
    if not stage or not stage.get('scopeIds'):
        raise ValueError('原问写作阶段不存在或没有准确原问范围')
    if any(g.get('groupId','').startswith('PAPER:') and owner.get('activityId') in g.get('activityIds',[])
           for g in registry.get('timedGroups',[])):
        raise ValueError('保护卷原问须走整卷真实生命周期，不能从普通单题开始入口绕过')
    candidates=[]; scopes=[]; outputs=[]
    for route in registry.get('scopeRoutes',[]):
        events=[route.get('originalFirst',{}),route.get('completeBaseline',{})]
        events+=route.get('retentionEvents',[])+route.get('actionObservations',[])
        matching=[e for e in events if e.get('writeStageId')==write_stage_id and
                  e.get('recordsProtectedOriginalFirst') is not False and not e.get('comparisonTargetScopeIds')]
        if not matching:continue
        scopes.append(route['scopeId']);outputs+=route['outputKeys']
        for e in matching:
            freeze=e.get('freezeStageId') or write_stage_id
            candidates.append((freeze,e.get('freezeMilestoneId') or freeze,e.get('checkStageId')))
    if set(scopes)!=set(stage['scopeIds']) or len(set(candidates))!=1:
        raise ValueError('本次原问写作范围或冻结/核答路由不唯一，须先修准确登记')
    freeze,milestone,check=candidates[0]
    if freeze not in index or check not in index:
        raise ValueError('原问提交没有实际付费冻结/核答阶段')
    identity='registered-condition-variant-submission' if stage.get('kind')=='complete-condition-variant-write' else 'registered-original-submission'
    return dict(taskId='ORIGINAL-WRITE:'+write_stage_id,costOwner=owner['activityId'],
                writeStageId=write_stage_id,freezeStageId=freeze,freezeMilestoneId=milestone,checkStageId=check,
                scopeIds=scopes,outputKeys=outputs,identityKind=identity,
                evidenceRule='只绑定实际范围和稿身份，不自动授原问正确、独立、保持或迁移；条件变化另据实际条件与逐输出判据判断')


def resolve_learning_task_event(registry, runtime, task_id, stage_id=None, freeze_milestone_id=None):
    """同一任务可有不同真实回做事件；按本次阶段/冻结键选，绝不任取第一项。"""
    import copy
    found = next((t for t in registry.get('learningTasks', []) if t['taskId'] == task_id), None)
    if found is None and isinstance(task_id,str) and task_id.startswith('ORIGINAL-WRITE:'):
        task=resolve_original_submission_event(registry,task_id[len('ORIGINAL-WRITE:'):])
        if freeze_milestone_id is not None and freeze_milestone_id!=task['freezeMilestoneId']:
            raise ValueError('原问当前提交与所取冻结键不符')
        return task
    if found is None:
        raise ValueError('作答任务未登记')
    task = copy.deepcopy(found)
    events = task.get('executionEvents')
    if events:
        stage_id = stage_id or runtime.get('currentStageId')
        eligible = [e for e in events if (freeze_milestone_id is not None and
                    e.get('freezeMilestoneId') == freeze_milestone_id) or
                    (freeze_milestone_id is None and stage_id in
                     [e.get(k) for k in ('writeStageId','freezeStageId','checkStageId')])]
        if len(eligible) != 1:
            raise ValueError('同任务有多次执行，必须准确选当前事件，不能任取旧稿')
        task.update(eligible[0]);task['costOwner'] = eligible[0]['activityId']
    # 旧独立FREEZE阶段本身就是其冻结键；只沿这个明确已登记阶段补运行派生值，不改历史原稿。
    if not task.get('freezeMilestoneId'):task['freezeMilestoneId']=task.get('freezeStageId')
    if not all(task.get(k) for k in ('costOwner','writeStageId','freezeStageId','freezeMilestoneId','checkStageId')):
        raise ValueError('本任务缺准确作答/冻结/核答执行字段')
    canonical = task.get('canonicalSubmissionTaskId')
    if canonical:
        # 已经按内容审定的同一稿可核不同输出身份；不复制稿或把保护比较目标变成原问。
        if not isinstance(canonical,str) or not canonical.startswith('ORIGINAL-WRITE:'):
            raise ValueError('共享提交只接受明确的本次原问主提交身份')
        primary = resolve_original_submission_event(registry,canonical[len('ORIGINAL-WRITE:'):])
        fields=('costOwner','writeStageId','freezeStageId','freezeMilestoneId','checkStageId')
        if canonical != primary['taskId'] or any(task.get(k)!=primary.get(k) for k in fields):
            raise ValueError('共享任务与主稿的活动/作答/冻结/核答阶段不相同，不能借稿')
        owner,write = recovery.stage_index(registry)[primary['writeStageId']]
        coverage=write.get('sharedSubmissionCoverage',{}).get(task_id,{})
        maps=task.get('canonicalSubmissionOutputMap',[])
        if (task_id not in write.get('learningTaskIds',[]) or
                coverage.get('canonicalSubmissionTaskId')!=canonical or
                set(coverage.get('outputKeys',[]))!=set(task.get('outputKeys',[])) or
                len(maps)!=len(task.get('outputKeys',[])) or
                {m.get('outputKey') for m in maps}!=set(task.get('outputKeys',[]))):
            raise ValueError('共享稿缺本任务逐输出覆盖登记，不能仅因同题型借稿')
        for mapping in maps:
            clean=next((m for m in registry.get('materials',[]) if m['materialId']==mapping.get('cleanMaterialId')), {})
            if (not mapping.get('sourceScopeIds') or not set(mapping['sourceScopeIds'])<=set(primary['scopeIds']) or
                    not mapping.get('actualRequiredProduct') or clean.get('stageId')!=primary['writeStageId'] or
                    clean.get('activityId')!=primary['costOwner'] or clean.get('contentType')!='netQuestion' or
                    clean.get('audience')!='student'):
                raise ValueError('共享任务输出没有落在本次准确原scope和实际净题，拒绝借用')
        task['_canonicalSubmission']=primary
    return task


def learning_draft_binding(registry, runtime, task):
    task = task.get('_canonicalSubmission',task)
    attempt = runtime.get('activeAttempts', {}).get(task['writeStageId'], {})
    binding = {'version': 1, 'activityId': task['costOwner'], 'learningTaskId': task['taskId'],
            'writeStageId': task['writeStageId'], 'freezeStageId': task['freezeStageId'],
            'checkStageId': task['checkStageId'], 'freezeMilestoneId': task['freezeMilestoneId'],
            'attemptId': attempt.get('attemptId'), 'sourceConfigSHA256': registry.get('sourceConfigSHA256')}
    if task.get('identityKind') in ['registered-original-submission','registered-condition-variant-submission']:
        binding.update(identityKind=task['identityKind'],scopeIds=task['scopeIds'],outputKeys=task['outputKeys'])
    return binding


def check_bound_learning_draft(registry, runtime, material):
    if material.get('requiredDraftBindings'):
        errors=[]
        for required in material['requiredDraftBindings']:
            errors += check_bound_learning_draft(registry,runtime,{'requiredDraftBinding':required})
        return list(dict.fromkeys(errors))
    required = material.get('requiredDraftBinding')
    if not required:
        return []  # 历史稿不伪补新身份；只对已登记严格绑定的当前候选强制。
    try:
        task = resolve_learning_task_event(registry,runtime,required.get('learningTaskId'),
                                           freeze_milestone_id=required.get('freezeMilestoneId'))
    except ValueError as exc:
        return [str(exc)]
    if required.get('version') != 1 or required.get('freezeMilestoneId') != task['freezeMilestoneId']:
        return ['核答的任务冻结绑定登记不完整']
    record = runtime.get('frozenDrafts', {}).get(task['freezeMilestoneId'], {})
    expected = learning_draft_binding(registry, runtime, task)
    active = runtime.get('activeAttempts', {}).get(task['writeStageId'], {})
    errors = check_final_frozen_submission(record)
    if not expected['attemptId'] or not active.get('startedEvidence') or record.get('taskBinding') != expected:
        errors.append('核答稿未绑定当前任务、阶段与本次尝试；不能借前轮或旧尝试稿')
    # 同内容可再次真实提交。同一WRITE批次可有多个明确分段任务；跨轮不能借旧消息。
    message = record.get('submissionBinding', {}).get('sourceMessageId')
    version = record.get('draftVersionId')
    records=list(runtime.get('frozenDrafts',{}).items())
    records += [('history:'+key+':'+str(i),value) for key,values in runtime.get('frozenDraftHistory',{}).items()
                for i,value in enumerate(values)]
    for key, other in records:
        if key == task['freezeMilestoneId']:
            continue
        if (version and other.get('draftVersionId') == version) or (message and other.get('submissionBinding', {}).get('sourceMessageId') == message):
            a, b = record.get('submissionBinding', {}), other.get('submissionBinding', {})
            other_binding = other.get('taskBinding', {})
            same_batch_parts = (other_binding.get('writeStageId') == expected['writeStageId'] and
                                other_binding.get('attemptId') == expected['attemptId'] and
                                a.get('submissionPartId') and b.get('submissionPartId') and
                                a['submissionPartId'] != b['submissionPartId'] and
                                a.get('submissionLocation') and b.get('submissionLocation') and
                                a['submissionLocation'] != b['submissionLocation'])
            if not same_batch_parts:
                errors.append('同一提交版本或消息已经属于另一冻结目标；跨轮不能借稿，同批次须有不同实际分段')
    return list(dict.fromkeys(errors))


def freeze_trusted_learning_draft(registry, runtime, learning_task_id, draft):
    """可信教师端以当前任务自动绑定，不能只把任意旧稿塞进一个新冻结键。"""
    import copy
    task = resolve_learning_task_event(registry,runtime,learning_task_id)
    errors = check_final_frozen_submission(draft)
    binding = learning_draft_binding(registry, runtime, task)
    active = runtime.get('activeAttempts', {}).get(task['writeStageId'], {})
    if (runtime.get('currentStageId') != task['freezeStageId'] or not binding['attemptId'] or
            not active.get('startedEvidence') or not active.get('writeClosed') or not active.get('writeCloseEvidence')):
        errors.append('只能在本次真实写作尝试的当前冻结阶段登记原稿')
    if runtime.get('normalTimeDebt'):
        errors.append('真实普通作答超耗尚未结清，先保存断点，不登记当前冻结就绪')
    if draft.get('taskBinding') is not None and draft['taskBinding'] != binding:
        errors.append('已有稿的任务/阶段/尝试身份不符，禁止改签为新任务')
    old = runtime.get('frozenDrafts', {}).get(task['freezeMilestoneId'])
    if old is not None:
        errors.append('当前冻结键已有原稿；保历史并走明确修订流程，不能静默覆盖')
    if errors:
        raise ValueError('\n'.join(errors))
    new = copy.deepcopy(runtime)
    record = copy.deepcopy(draft); record['taskBinding'] = binding
    new.setdefault('frozenDrafts', {})[task['freezeMilestoneId']] = record
    material = {'requiredDraftBinding': {'version': 1, 'learningTaskId': learning_task_id,
                                        'freezeMilestoneId': task['freezeMilestoneId']}}
    errors = check_bound_learning_draft(registry, new, material)
    if errors:
        raise ValueError('\n'.join(errors))
    # 仅表示本轮确已交最终稿，错误/空白也原样保留；不是正确、独立或掌握判据。
    for sid in (task['writeStageId'], task['freezeStageId']):
        new.setdefault('completedStages', {})[sid] = {
            'complete': True, 'formal': True, 'actualCompletionDay': runtime['day'],
            'actualEvidence': {'purpose': 'final-submission-readiness-only',
                               'draftVersionId': record['draftVersionId'], 'attemptId': binding['attemptId']}}
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def check_protected_paper_final(registry, runtime, paper_id):
    """保护卷必须核当前整卷最终提交，不能只看entirePaperFrozen布尔值。"""
    group = next((g for g in registry.get('timedGroups', []) if g['groupId'] == paper_id), None)
    if group is None or not paper_id.startswith('PAPER:'):
        return ['保护卷未有完整已审卷内活动登记']
    state = runtime.get('papers', {}).get(paper_id, {})
    attempt = state.get('attemptId')
    timed = runtime.get('frozenDrafts', {}).get(group['timedFreezeMilestoneId'], {})
    complete = runtime.get('frozenDrafts', {}).get(group['completeFreezeMilestoneId'], {})
    errors = check_final_frozen_submission(timed) + check_final_frozen_submission(complete)
    if not state.get('timerStarted') or not attempt or not state.get('actualTimerEvidence'):
        errors.append('保护卷缺本次整卷尝试与真实计时依据')
    for record, phase in [(timed, 'timed'), (complete, 'complete-unprompted')]:
        expected = {'paperId': paper_id, 'attemptId': attempt, 'phase': phase,
                    'sourceConfigSHA256': registry.get('sourceConfigSHA256')}
        if record.get('paperBinding') != expected:
            errors.append('保护卷稿未绑定当前整卷、限时/续稿身份及本次尝试')
    if complete.get('retainedTimedDraftVersionId') != timed.get('draftVersionId') or not timed.get('draftVersionId'):
        errors.append('整卷最终稿必须保留对应180分钟限时版本，不能回填限时稿')
    items = complete.get('questionSubmissions', [])
    keys = [q.get('activityId') for q in items if isinstance(q, dict)]
    if len(keys) != len(set(keys)) or set(keys) != set(group['activityIds']):
        errors.append('保护卷最终稿没有逐题包含全部10题提交位置；单题不能代整卷')
    for q in items:
        if (not isinstance(q, dict) or q.get('draftVersionId') != complete.get('draftVersionId') or
                q.get('draftContentSHA256') != complete.get('draftContentSHA256') or
                not q.get('actualSourceInspection') or not q.get('submissionLocation')):
            errors.append('整卷逐题位置未绑定真实最终稿及教师实读依据')
    return list(dict.fromkeys(errors))


def freeze_trusted_paper_final(registry, runtime, paper_id, draft):
    """仅绑定已保存限时稿后的真实整卷最终提交；错误/空白仍按原稿保留，不授通过。"""
    import copy
    group = next((g for g in registry.get('timedGroups', []) if g['groupId'] == paper_id), None)
    if group is None:
        raise ValueError('未知整卷')
    state = runtime.get('papers', {}).get(paper_id, {})
    timed = runtime.get('frozenDrafts', {}).get(group['timedFreezeMilestoneId'], {})
    expected = {'paperId': paper_id, 'attemptId': state.get('attemptId'), 'phase': 'complete-unprompted',
                'sourceConfigSHA256': registry.get('sourceConfigSHA256')}
    if draft.get('paperBinding') is not None and draft['paperBinding'] != expected:
        raise ValueError('其他卷/限时阶段/旧尝试稿不得改签为本次整卷最终稿')
    if group['completeFreezeMilestoneId'] in runtime.get('frozenDrafts', {}):
        raise ValueError('整卷最终稿已存在，不静默覆盖历史')
    new = copy.deepcopy(runtime); final = copy.deepcopy(draft)
    final['paperBinding'] = expected
    final['retainedTimedDraftVersionId'] = timed.get('draftVersionId')
    new.setdefault('frozenDrafts', {})[group['completeFreezeMilestoneId']] = final
    errors = check_protected_paper_final(registry, new, paper_id)
    if errors:
        raise ValueError('\n'.join(errors))
    new['papers'][paper_id]['entirePaperFrozen'] = True
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


"""普通净题的可信开始、续写与冻结前计时。只供当前候选门拼入。"""


def start_trusted_original_write(registry,runtime,request,start_evidence,expected_attempt_id=None,gate_check=None):
    task=resolve_original_submission_event(registry,request.get('stageId'))
    return start_trusted_learning_write(registry,runtime,task['taskId'],request,start_evidence,expected_attempt_id,gate_check)


def finish_trusted_original_write(registry,runtime,write_stage_id,timing,checkpoint):
    task=resolve_original_submission_event(registry,write_stage_id)
    return finish_trusted_learning_write(registry,runtime,task['taskId'],timing,checkpoint)


def freeze_trusted_original_draft(registry,runtime,write_stage_id,draft):
    task=resolve_original_submission_event(registry,write_stage_id)
    return freeze_trusted_learning_draft(registry,runtime,task['taskId'],draft)


def start_trusted_learning_write(registry, runtime, learning_task_id, request, start_evidence,
                                 expected_attempt_id=None, gate_check=None):
    import copy
    import uuid
    task = resolve_learning_task_event(registry,runtime,learning_task_id,stage_id=request.get('stageId'))
    if runtime.get('normalTimeDebt'):
        raise ValueError('真实普通作答超耗尚未结清，不能新开尝试')
    clean = next((m for m in registry.get('materials', []) if m['materialId'] == request.get('materialId')), {})
    if (request.get('activityId') != task['costOwner'] or request.get('stageId') != task['writeStageId'] or
            request.get('action', 'release') not in ('release', 'resume') or
            request.get('audience') != 'student' or clean.get('audience') != 'student' or
            clean.get('requiresFrozenDraft') or clean.get('requiresAllFrozenDrafts')):
        raise ValueError('开始普通作答只能取本任务已登记学生净题')
    errors = (gate_check or check_request)(registry, runtime, request)
    if errors:
        raise ValueError('\n'.join(errors))
    if not start_evidence or not isinstance(start_evidence, dict) or not all(
            start_evidence.get(k) for k in ('sourceMessageId', 'actualSourceInspection', 'observedStart')):
        raise ValueError('开始尝试须有本次真实发题/作答开始消息和计时依据')
    old = runtime.get('activeAttempts', {}).get(task['writeStageId'])
    if old is not None:
        if (expected_attempt_id != old.get('attemptId') or
                runtime.get('currentStageId') != task['writeStageId'] or old.get('writeClosed')):
            raise ValueError('已有尝试不能静默覆盖；恢复须明确同一尝试及当前写阶段')
        # 恢复只返回已存尝试，不重置开始时刻、原稿或累计用时。
        return copy.deepcopy(runtime)
    if expected_attempt_id is not None:
        raise ValueError('没有该历史尝试，不能把恢复当新开')
    if task['freezeMilestoneId'] in runtime.get('frozenDrafts', {}):
        raise ValueError('该任务已有最终稿；须保历史走明确新轮，不能重用旧冻结键')
    active_other = [sid for sid, a in runtime.get('activeAttempts', {}).items()
                    if sid != task['writeStageId'] and not a.get('writeClosed')]
    if active_other:
        raise ValueError('另一普通作答尚未保存断点并关闭，不并发开写')
    new = copy.deepcopy(runtime)
    new.setdefault('activeAttempts', {})[task['writeStageId']] = {
        'attemptId': 'WRITE:' + uuid.uuid4().hex, 'startedEvidence': copy.deepcopy(start_evidence),
        'activityId': task['costOwner'], 'writeStageId': task['writeStageId'],
        'sourceConfigSHA256': registry.get('sourceConfigSHA256'), 'actualUsedMinutes': 0,
        'timingObservations': [], 'writeClosed': False}
    new['currentStageId'] = task['writeStageId']
    if task['writeStageId'] not in new.setdefault('startedStages', []):
        new['startedStages'].append(task['writeStageId'])
    new.setdefault('stageSpentNetMinutes', {}).setdefault(task['writeStageId'], 0)
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def finish_trusted_learning_write(registry, runtime, learning_task_id, timing, checkpoint):
    """保存实际时间和稿位置后进入冻结阶段；超耗照实保存并阻断后续，不授作对。"""
    import copy
    task = resolve_learning_task_event(registry,runtime,learning_task_id)
    sid = task['writeStageId']
    active = runtime.get('activeAttempts', {}).get(sid, {})
    amount = timing.get('actualNetMinutes')
    observation = timing.get('observationId')
    if (runtime.get('currentStageId') != sid or not active.get('startedEvidence') or active.get('writeClosed') or
            timing.get('attemptId') != active.get('attemptId') or not observation or
            not finite_minutes(amount) or amount <= 0 or not timing.get('actualTimerEvidence') or
            not timing.get('actualWorkEvidence')):
        raise ValueError('普通作答结束缺当前真实尝试、唯一观察或实耗依据')
    if observation in {x['observationId'] for x in active.get('timingObservations', [])}:
        raise ValueError('同一普通作答计时观察不可重复扣时')
    if (checkpoint.get('activityId') != task['costOwner'] or checkpoint.get('stageId') != sid or
            not all(checkpoint.get(k) is not None for k in ('lastCorrectLine', 'helpLevel', 'unfinishedActions')) or
            not checkpoint.get('draftVersionId') or not checkpoint.get('actualSnapshotEvidence')):
        raise ValueError('普通作答须保存真实稿位置、帮助、未完动作与版本')
    before = runtime.get('daySpentNetMinutes', {}).get(str(runtime.get('day')))
    remaining = runtime.get('remainingNetMinutes')
    occupied=runtime.get('timeBasis')=='occupied-wall-clock-v1'
    if (not finite_minutes(before) or not finite_minutes(remaining) or
            (recovery.check_clock(runtime,allow_overrun=True) if occupied else abs(before+remaining-300)>1e-7)):
        raise ValueError('原当日累计时间未知或冲突，先核实，不能按零重开')
    new = copy.deepcopy(runtime)
    attempt = new['activeAttempts'][sid]
    attempt['actualUsedMinutes'] += amount
    attempt['timingObservations'].append(copy.deepcopy(timing))
    new['stageSpentNetMinutes'][sid] += amount
    new.setdefault('stageTimingEvidence', {})[sid] = copy.deepcopy(attempt['timingObservations'])
    new['daySpentNetMinutes'][str(new['day'])] = before + amount
    if not occupied:new['remainingNetMinutes'] = max(0, 300 - before - amount)
    new['checkpoint'] = copy.deepcopy(checkpoint)
    new['checkpoint']['usedNetMinutes'] = attempt['actualUsedMinutes']
    stage = recovery.stage_index(registry)[sid][1]
    booked=stage['minutes']+recovery.ordinary_stage_allowance(runtime,sid)
    actual_day=new['occupiedClock']['occupiedMinutes'] if occupied else before+amount
    if new['stageSpentNetMinutes'][sid] > booked + 1e-7 or actual_day > 300 + 1e-7:
        new.setdefault('normalTimeDebt', []).append({
            'day': new['day'], 'writeStageId': sid, 'attemptId': attempt['attemptId'],
            'observationId': observation, 'actualUsedMinutes': attempt['actualUsedMinutes'],
            'bookedMinutes': booked, 'actualDaySpentMinutes': actual_day,
            'actualSnapshotEvidence': checkpoint['actualSnapshotEvidence'], 'status': 'unsettled'})
    else:
        attempt['writeClosed'] = True
        attempt['writeCloseEvidence'] = copy.deepcopy(checkpoint)
        new['currentStageId'] = task['freezeStageId']
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    if occupied and recovery.check_clock(new,allow_overrun=True):
        raise ValueError('本次学习计时超过已保存真实总占用，先保存实际时钟观察，不伪造时间')
    return new


import copy

def settle_trusted_normal_time_debt(registry,runtime,learning_task_id,review_id):
    task=resolve_learning_task_event(registry,runtime,learning_task_id)
    sid=task['writeStageId'];attempt=runtime.get('activeAttempts',{}).get(sid,{})
    debts=[x for x in runtime.get('normalTimeDebt',[]) if x['writeStageId']==sid and x['attemptId']==attempt.get('attemptId')]
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    if len(debts)!=1 or review.get('debtSHA256')!=recovery.object_sha(debts[0]):
        raise ValueError('普通超耗结算未绑定当前尝试的完整真实债项')
    debt=debts[0]
    need=max(0,runtime['stageSpentNetMinutes'][sid]-recovery.stage_index(registry)[sid][1]['minutes']-
             recovery.ordinary_stage_allowance(runtime,sid))
    allocations=review.get('allocations',[])
    future=review.get('remainingWorkMinutes',0)
    if (len(allocations)!=1 or allocations[0].get('stageId')!=sid or not finite_minutes(future) or
            allocations[0].get('additionalMinutes')!=need+future or review.get('alreadyIncurredMinutes')!=need or
            (runtime['checkpoint'].get('unfinishedActions') and (future<=0 or not review.get('remainingConcreteWork')))):
        raise ValueError('超耗须付清真实已耗差额；未完时另给具体续写动作与正分钟')
    new=recovery.allocate_reviewed_ordinary_time(registry,runtime,review_id)
    new['normalTimeDebt']=[x for x in new['normalTimeDebt'] if x!=debt]
    new.setdefault('normalTimeDebtHistory',[]).append({'debt':copy.deepcopy(debt),'settlementReviewId':review_id})
    if not future:
        new['activeAttempts'][sid]['writeClosed']=True
        new['activeAttempts'][sid]['writeCloseEvidence']=copy.deepcopy(new['checkpoint'])
        new['currentStageId']=task['freezeStageId']
    return new


def restart_trusted_learning_attempt(registry,runtime,learning_task_id,review_id):
    """同一登记任务明确重做：原稿和原尝试入不可改历史，新稿仍走真实开始→计时→冻结。"""
    task=resolve_learning_task_event(registry,runtime,learning_task_id)
    sid=task['writeStageId'];old=runtime.get('frozenDrafts',{}).get(task['freezeMilestoneId'])
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    if (not old or review.get('kind')!='explicit-new-learning-attempt' or
            review.get('learningTaskId')!=learning_task_id or
            review.get('priorFrozenSHA256')!=recovery.object_sha(old) or
            review.get('alreadyIncurredMinutes',0)!=0 or not review.get('actualFailureAndReturnEvidence')):
        raise ValueError('重新作答须绑定真实旧稿与本次错因回补，不能把旧稿改签')
    required={task['writeStageId'],task['checkStageId']}
    if task['freezeStageId']!=task['writeStageId']:required.add(task['freezeStageId'])
    given={x['stageId']:x for x in review.get('allocations',[])}
    if not required<=set(given) or any(given[x]['additionalMinutes']<=0 for x in required):
        raise ValueError('新轮须真实付写作/提交/核答全部动作；不能用已花原轮余额再免费重做')
    new=recovery.allocate_reviewed_ordinary_time(registry,runtime,review_id)
    key=task['freezeMilestoneId']
    new.setdefault('frozenDraftHistory',{}).setdefault(key,[]).append(copy.deepcopy(old))
    del new['frozenDrafts'][key]
    active=new.setdefault('activeAttempts',{}).pop(sid,None)
    if active:new.setdefault('attemptHistory',{}).setdefault(sid,[]).append(active)
    for stage_id in required:
        done=new.setdefault('completedStages',{}).pop(stage_id,None)
        if done:new.setdefault('stageCompletionHistory',{}).setdefault(stage_id,[]).append(done)
    new['currentStageId']=sid
    new.setdefault('pendingExplicitRetries',{})[sid]={'reviewId':review_id,'previousDraftSHA256':recovery.object_sha(old)}
    return new


"""整卷真实生命周期。拼入准入模块；只改传入副本，时间观察先单独持久保存。"""


def _paper_group(registry, paper_id):
    group = next((g for g in registry.get('timedGroups', []) if g.get('groupId') == paper_id), None)
    if not group or not paper_id.startswith('PAPER:') or len(group.get('activityIds', [])) != 10:
        raise ValueError('须是已登记的完整十题保护卷')
    return group


def _paper_clock(runtime, evidence):
    errors = recovery.check_occupied_clock(runtime, allow_overrun=True)
    if errors:
        raise ValueError('\n'.join(errors))
    clock = runtime['occupiedClock']
    if (clock.get('paused') or evidence.get('observedAtUTC') != clock['lastObservedAtUTC'] or
            not evidence.get('sourceMessageId') or not evidence.get('actualSourceInspection')):
        raise ValueError('整卷阶段须先保存到本次实际时刻的占用观察，再依据真实消息操作；暂停不能继续')
    return clock


def _paper_extra_allowance(registry, runtime, group):
    return sum(recovery.ordinary_stage_allowance(runtime, stage['stageId'])
               for activity in registry['activities'] if activity['activityId'] in group['activityIds']
               for stage in activity['stages'])


def _paper_work_after(runtime, from_utc):
    # 开始、续写均定位到已落盘观察的端点，不切割或估算其中某秒。
    clock = runtime['occupiedClock']
    start = recovery._utc(from_utc)
    chosen = [x for x in clock['observations'] if recovery._utc(x['fromUTC']) >= start]
    for x in clock['observations']:
        if recovery._utc(x['fromUTC']) < start < recovery._utc(x['toUTC']):
            raise ValueError('整卷起点不是已核时间段端点，不能按估计切分实际耗时')
    return sum(x['elapsedMinutes'] for x in chosen if x['phase'] == 'work')


def _check_paper_source_ownership(runtime, draft, paper_id, attempt_id):
    """核运行账已知来源；删掉输入对象的系统绑定不能把旧消息变成新作答。"""
    version = draft.get('draftVersionId')
    message = draft.get('submissionBinding', {}).get('sourceMessageId')
    errors = []
    def walk(node):
        if isinstance(node, dict):
            if node.get('frozen') is True and node.get('draftVersionId'):
                same = ((version and node['draftVersionId'] == version) or
                        (message and node.get('submissionBinding', {}).get('sourceMessageId') == message))
                if same:
                    binding = node.get('paperBinding') or {}
                    if binding.get('paperId') != paper_id or binding.get('attemptId') != attempt_id:
                        errors.append('此消息或原稿版本已属于另一卷、另一尝试或普通任务，不能删除绑定后重新签为当前卷')
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(runtime)
    return list(dict.fromkeys(errors))


def check_active_paper_release(registry, runtime, request):
    if runtime.get('paperTimeDebt'):
        return ['整卷真实超耗已保留但尚未结清当日预算；先处理欠账，不继续发教学或登记通过']
    active = [(pid, p) for pid, p in runtime.get('papers', {}).items()
              if p.get('timerStarted') and not p.get('entirePaperFrozen')]
    if not active:
        return []
    if len(active) != 1:
        return ['同时有多个未交整卷尝试，须先核历史，不能继续发布']
    pid, paper = active[0]
    group = _paper_group(registry, pid)
    material = next((m for m in registry.get('materials', [])
                     if m.get('materialId') == request.get('materialId')), {})
    protection = material.get('protection') or {}
    if (request.get('action', 'release') not in ('release', 'resume') or
            request.get('activityId') not in group['activityIds'] or
            material.get('audience') != 'student' or protection.get('paperId') != pid or
            protection.get('content') != 'originalQuestion'):
        return ['整卷尚未最终提交，只发本卷净题；不夹带其他课程、方法、核答或通过登记']
    if paper.get('phase') not in ('timed', 'continuation'):
        return ['限时稿已存，须先按实际休息和续写入口继续，不能绕过阶段发题']
    return []


def start_trusted_paper(registry, runtime, paper_id, requests, start_evidence, gate_check=None):
    import copy
    import uuid
    group = _paper_group(registry, paper_id)
    clock = _paper_clock(runtime, start_evidence)
    if (runtime.get('day') != group['day'] or runtime.get('papers', {}).get(paper_id) or
            runtime.get('normalTimeDebt') or runtime.get('paperTimeDebt') or
            recovery.pending_time_overruns(runtime)):
        raise ValueError('整卷须在实际已安排日新开；旧尝试或未结清欠账必须先处理')
    if any(p.get('timerStarted') and not p.get('entirePaperFrozen') for p in runtime.get('papers', {}).values()):
        raise ValueError('已有未交整卷，不能并开')
    if any(not a.get('writeClosed') for a in runtime.get('activeAttempts', {}).values()):
        raise ValueError('普通作答尚未存好断点并关闭，不能并开整卷')
    base = group.get('chargedTotalMinutes')
    if not finite_minutes(base):
        raise ValueError('整卷缺真实基础预算')
    amount = base + _paper_extra_allowance(registry, runtime, group)
    rest = group.get('postTimedRestMinutes')
    if (not finite_minutes(amount) or amount < group['trainingTimedMinutes'] or
            not finite_minutes(rest) or rest <= 0 or runtime['remainingOccupiedMinutes'] < amount + rest):
        raise ValueError('本日真实剩余总占用不足已排整卷费用，不能靠停表开卷')
    keys = [r.get('activityId') for r in requests]
    if len(keys) != len(set(keys)) or set(keys) != set(group['activityIds']):
        raise ValueError('开卷必须逐一核齐十题净题，不以一题代整卷')
    new = copy.deepcopy(runtime)
    state = {'attemptId': 'PAPER-WRITE:' + uuid.uuid4().hex,
             'timerStarted': True, 'entirePaperFrozen': False, 'phase': 'timed',
             'sourceConfigSHA256': registry.get('sourceConfigSHA256'),
             'actualTimerEvidence': copy.deepcopy(start_evidence),
             'startedAtUTC': clock['lastObservedAtUTC'], 'startOccupiedMinutes': clock['occupiedMinutes'],
             'startNetMinutes': runtime['daySpentNetMinutes'][str(runtime['day'])],
             'timingDisturbed': False, 'workMinutesAccounted': 0,
             'independentPerformanceEvidencePending': True}
    new.setdefault('papers', {})[paper_id] = state
    for request in requests:
        material = next((m for m in registry.get('materials', [])
                         if m.get('materialId') == request.get('materialId')), {})
        pro = material.get('protection') or {}
        if (pro.get('paperId') != paper_id or pro.get('content') != 'originalQuestion' or
                material.get('activityId') != request['activityId'] or material.get('audience') != 'student'):
            raise ValueError('开卷请求中混有其他题、答案或教师材料')
        errors = (gate_check or check_request)(registry, new, request)
        if errors:
            raise ValueError('\n'.join(errors))
    state['admittedQuestionMaterialIds'] = [r['materialId'] for r in requests]
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def freeze_trusted_paper_timed(registry, runtime, paper_id, draft, capture_evidence):
    import copy
    group = _paper_group(registry, paper_id)
    clock = _paper_clock(runtime, capture_evidence)
    old = runtime.get('papers', {}).get(paper_id, {})
    if (not old.get('timerStarted') or old.get('phase') != 'timed' or
            group['timedFreezeMilestoneId'] in runtime.get('frozenDrafts', {})):
        raise ValueError('没有当前限时尝试，或限时原稿已存；不能补造、回填或覆盖')
    if old.get('sourceConfigSHA256') != registry.get('sourceConfigSHA256'):
        raise ValueError('当前卷的配置已变；保实际时间和原稿，先审明确迁移，不按新配置续签')
    errors = check_final_frozen_submission(draft) + _check_paper_source_ownership(
        runtime, draft, paper_id, old.get('attemptId'))
    if errors:
        raise ValueError('\n'.join(errors))
    binding = {'paperId': paper_id, 'attemptId': old['attemptId'], 'phase': 'timed',
               'sourceConfigSHA256': registry.get('sourceConfigSHA256')}
    if draft.get('paperBinding') is not None and draft['paperBinding'] != binding:
        raise ValueError('稿件属于另一卷或另一阶段，不能改签')
    elapsed = (recovery._utc(clock['lastObservedAtUTC']) - recovery._utc(old['startedAtUTC'])).total_seconds() / 60
    occupied = clock['occupiedMinutes'] - old['startOccupiedMinutes']
    work = _paper_work_after(runtime, old['startedAtUTC'])
    if elapsed < group['trainingTimedMinutes'] and capture_evidence.get('earlyFinalSubmission') is not True:
        raise ValueError('尚未到限时截止且未真实提前交卷，不能把途中草稿冻结成限时终稿')
    new = copy.deepcopy(runtime); state = new['papers'][paper_id]
    record = copy.deepcopy(draft); record['paperBinding'] = binding
    new.setdefault('frozenDrafts', {})[group['timedFreezeMilestoneId']] = record
    state.update({'phase': 'timed-frozen', 'timedDraftFrozen': True,
                  'timedCapturedAtUTC': clock['lastObservedAtUTC'],
                  'timedCaptureEvidence': copy.deepcopy(capture_evidence),
                  'actualTimedWallMinutes': elapsed, 'actualTimedOccupiedMinutes': occupied,
                  'actualTimedWorkMinutes': work, 'workMinutesAccounted': work,
                  'timedWithinLimit': elapsed <= group['trainingTimedMinutes'] + 1e-7,
                  'standardContinuousTiming': not old.get('timingDisturbed') and abs(work - elapsed) < 1e-7})
    # 非作答的等待、休息只在总占用，不能增加学习分钟；总占用本身已在前置事务入账。
    new['daySpentNetMinutes'][str(new['day'])] += work
    _paper_record_capacity_debt(registry, group, new, paper_id, capture_evidence)
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def start_trusted_paper_continuation(registry, runtime, paper_id, start_evidence):
    import copy
    group = _paper_group(registry, paper_id)
    clock = _paper_clock(runtime, start_evidence)
    paper = runtime.get('papers', {}).get(paper_id, {})
    if paper.get('phase') not in ('timed-frozen', 'continuation-deferred') or not paper.get('timedDraftFrozen'):
        raise ValueError('续写须先真实冻结限时稿，不覆盖180分钟版本')
    if runtime.get('paperTimeDebt') or runtime.get('normalTimeDebt'):
        raise ValueError('实耗欠账未处理，先保存当前状态再重排')
    rest = group.get('postTimedRestMinutes')
    if not finite_minutes(rest) or rest <= 0:
        raise ValueError('该卷缺已纳入总预算的卷后休息；课前先排实，不临时加课外时间')
    after = recovery._utc(paper['timedCapturedAtUTC'])
    observed_rest = sum(x['elapsedMinutes'] for x in clock['observations']
                        if x['phase'] == 'rest' and recovery._utc(x['fromUTC']) >= after)
    # 先识别冻稿后至入口之间已经发生的工作。即使教师没有及时点续写，也不能丢失。
    actual_more = _paper_work_after(runtime, paper['timedCapturedAtUTC'])
    previous_more = paper.get('actualContinuationWorkMinutes', 0)
    if actual_more < previous_more - 1e-7:
        raise ValueError('续写累计早于已入账事实，不能回退耗时')
    new = copy.deepcopy(runtime); state = new['papers'][paper_id]
    state['actualContinuationWorkMinutes'] = actual_more
    state['workMinutesAccounted'] = state['actualTimedWorkMinutes'] + actual_more
    new['daySpentNetMinutes'][str(new['day'])] += actual_more - previous_more
    if actual_more > previous_more:
        state.setdefault('workBeforeContinuationEntry', []).append({
            'actualMinutes': actual_more - previous_more, 'evidence': copy.deepcopy(start_evidence),
            'identity': 'actual-work-preserved-not-approved-extra-time'})
    _paper_record_capacity_debt(registry, group, new, paper_id, start_evidence)
    extra = _paper_extra_allowance(registry, runtime, group)
    available = max(0, group['chargedTotalMinutes'] + extra - paper.get('actualTimedWorkMinutes', 0) - actual_more)
    reserve = min(group['unpromptedContinuationReserveMinutes'] + extra, available)
    if observed_rest < rest or reserve <= 0 or runtime['remainingOccupiedMinutes'] < reserve:
        if actual_more > previous_more:
            state['phase'] = 'continuation-deferred'
            state['deferredReason'] = '已保入口前真实工作；休息或剩余已审核容量不足，未开始新续写'
            new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
            return new
        raise ValueError('卷后必要休息未完成或总剩余不足已排续写，不能隐形挤占')
    state.update({'phase': 'continuation', 'continuationStartedAtUTC': clock['lastObservedAtUTC'],
                  'continuationStartEvidence': copy.deepcopy(start_evidence),
                  'postTimedRestObservedMinutes': observed_rest, 'continuationAvailableMinutes': reserve})
    new['recoveryRevision'] = runtime.get('recoveryRevision', 0) + 1
    return new


def _paper_record_capacity_debt(registry, group, runtime, paper_id, evidence):
    import copy
    state = runtime['papers'][paper_id]
    actual = state.get('actualTimedWorkMinutes', 0) + state.get('actualContinuationWorkMinutes', 0)
    base = group['chargedTotalMinutes']
    allocated = _paper_extra_allowance(registry, runtime, group)
    extra = max(0, actual - base - allocated)
    if extra > 1e-7 or runtime['occupiedClock']['overrunMinutes'] > 1e-7:
        fact = {'paperId': paper_id, 'attemptId': state['attemptId'], 'day': runtime['day'],
                'actualWorkMinutes': actual, 'bookedMinutes': base + allocated,
                'baseBookedMinutes': base, 'reviewedExtraMinutes': allocated,
                'extraWorkMinutes': extra, 'totalOccupiedMinutes': runtime['occupiedClock']['occupiedMinutes'],
                'evidence': copy.deepcopy(evidence), 'status': 'unsettled'}
        fact['factSHA256'] = recovery.object_sha(fact)
        previous = runtime.get('paperTimeDebt', {}).get(paper_id)
        if previous is not None and previous != fact:
            runtime.setdefault('paperTimeDebtHistory', []).append(copy.deepcopy(previous))
        runtime.setdefault('paperTimeDebt', {})[paper_id] = fact


def complete_trusted_paper(registry, runtime, paper_id, draft, completion_evidence):
    import copy
    group = _paper_group(registry, paper_id)
    clock = _paper_clock(runtime, completion_evidence)
    state = runtime.get('papers', {}).get(paper_id, {})
    if state.get('phase') not in ('timed-frozen', 'continuation'):
        raise ValueError('整卷最终提交须接续本次限时已冻稿或已开始的无提示续写')
    if state.get('sourceConfigSHA256') != registry.get('sourceConfigSHA256'):
        raise ValueError('计时中课程配置发生变化，保稿后核迁移，不静默改签')
    timed = runtime.get('frozenDrafts', {}).get(group['timedFreezeMilestoneId'], {})
    ownership_errors = _check_paper_source_ownership(runtime, draft, paper_id, state.get('attemptId'))
    if ownership_errors:
        raise ValueError('\n'.join(ownership_errors))
    # 是否改稿不能推断是否用时；限时冻稿后的检查、思考也保实际工作分类。
    more = _paper_work_after(runtime, state['timedCapturedAtUTC'])
    if state['phase'] == 'timed-frozen':
        if (draft_content_sha256(draft) != draft_content_sha256(timed) or
                completion_evidence.get('noContinuationNeeded') is not True):
            raise ValueError('未开始续写只能明确交同一份限时原稿；改稿须真实续写与计时')
    else:
        if more <= 0:
            raise ValueError('已登记续写却无实际作答耗时；核实原稿与时间后再提交')
    # 此函数已验证真实开始/限时/续写链，基础函数再校对全部十题位置与提交意图。
    new = freeze_trusted_paper_final(registry, runtime, paper_id, draft)
    paper = new['papers'][paper_id]
    paper.update({'phase': 'complete', 'completedAtUTC': clock['lastObservedAtUTC'],
                  'actualContinuationWorkMinutes': more, 'workMinutesAccounted': state['actualTimedWorkMinutes'] + more,
                  'completionEvidence': copy.deepcopy(completion_evidence)})
    if state['phase'] == 'timed-frozen' and more > 0:
        paper['postTimedWorkWithoutContinuationEntry'] = {
            'actualMinutes': more, 'evidence': copy.deepcopy(completion_evidence),
            'identity': 'unchanged-draft-does-not-mean-zero-work;retain-actual-observations'}
    previous_more = state.get('actualContinuationWorkMinutes', 0)
    if more < previous_more - 1e-7:
        raise ValueError('最终续稿不能倒减已保存工作分钟')
    new['daySpentNetMinutes'][str(new['day'])] += more - previous_more
    final = new['frozenDrafts'][group['completeFreezeMilestoneId']]
    acts = {a['activityId']: a for a in registry['activities']}
    # 按题核答使用同一整卷原稿的真实位置；不是十份新作答或十题已做对。
    for q in final['questionSubmissions']:
        activity = acts[q['activityId']]
        for stage in activity['stages']:
            key = stage['stageId'] + '#END-FROZEN'
            if key in new['frozenDrafts']:
                raise ValueError('单题旧冻结稿已存在，不能用整卷覆盖')
            projection = copy.deepcopy(final)
            projection['wholePaperDraftReference'] = group['completeFreezeMilestoneId']
            projection['questionSubmissionLocation'] = q['submissionLocation']
            projection['projectionIdentity'] = 'same-whole-paper-final-not-a-new-student-attempt'
            new['frozenDrafts'][key] = projection
            new.setdefault('completedStages', {})[stage['stageId']] = {
                'complete': True, 'formal': True, 'actualCompletionDay': runtime['day'],
                'actualEvidence': {'purpose': 'final-submission-readiness-only',
                                   'wholePaperDraftReference': group['completeFreezeMilestoneId'],
                                   'attemptId': paper['attemptId'], 'submissionLocation': q['submissionLocation']}}
    _paper_record_capacity_debt(registry, group, new, paper_id, completion_evidence)
    return new


def check_protected_paper_final(registry, runtime, paper_id, _base_check=check_protected_paper_final):
    errors = _base_check(registry, runtime, paper_id)
    group = _paper_group(registry, paper_id)
    attempt = runtime.get('papers', {}).get(paper_id, {}).get('attemptId')
    for key in (group['timedFreezeMilestoneId'], group['completeFreezeMilestoneId']):
        record = runtime.get('frozenDrafts', {}).get(key, {})
        errors += _check_paper_source_ownership(runtime, record, paper_id, attempt)
    return list(dict.fromkeys(errors))


"""只结清已发生整卷超预约费用；保持原180稿、原整卷稿与实际学习身份。"""


def settle_trusted_paper_time_debt(registry,runtime,paper_id,review_id):
    import copy
    group=_paper_group(registry,paper_id)
    fact=runtime.get('paperTimeDebt',{}).get(paper_id,{})
    review=runtime.get('ordinaryBudgetReviews',{}).get(review_id,{})
    original={k:v for k,v in fact.items() if k!='factSHA256'}
    if (not fact or fact.get('factSHA256')!=recovery.object_sha(original) or
            review.get('paperId')!=paper_id or review.get('paperDebtSHA256')!=fact.get('factSHA256') or
            fact.get('attemptId')!=runtime.get('papers',{}).get(paper_id,{}).get('attemptId') or
            fact.get('day')!=runtime.get('day')):
        raise ValueError('整卷清算须绑定本卷本次尝试完整真实超耗事实')
    stage_ids={s['stageId'] for a in registry['activities'] if a['activityId'] in group['activityIds'] for s in a['stages']}
    allocated=sum(recovery.ordinary_stage_allowance(runtime,sid) for sid in stage_ids)
    need=max(0,fact['actualWorkMinutes']-group['chargedTotalMinutes']-allocated)
    actions=review.get('allocations',[])
    if (not actions or any(x.get('stageId') not in stage_ids for x in actions) or
            sum(x.get('additionalMinutes',0) for x in actions)!=need or need<=0 or
            review.get('alreadyIncurredMinutes')!=need):
        raise ValueError('整卷实耗清算只付本卷已发生且未支付差额；继续续写另需明确已排容量')
    new=recovery.allocate_reviewed_ordinary_time(registry,runtime,review_id)
    new.setdefault('paperTimeDebtHistory',[]).append({'fact':copy.deepcopy(fact),'settlementReviewId':review_id})
    del new['paperTimeDebt'][paper_id]
    if not new['paperTimeDebt']:new.pop('paperTimeDebt')
    return new


# ROOT_MIXED_ACTUAL_LIFECYCLE
"""混合练习实际限时稿→无提示续写稿。与保护整卷分开，不生成正确/掌握事实。"""

def _mixed_group(registry, group_id):
    g=next((g for g in registry.get('timedGroups',[]) if g.get('groupId')==group_id),None)
    if not g or not group_id.startswith('MIX:') or not g.get('actualPhaseTasks'):
        raise ValueError('须为当前明确登记两种稿件的混合限时练习')
    return g

def _mixed_task(registry,runtime,g,phase):
    return resolve_learning_task_event(registry,runtime,g['actualPhaseTasks'][phase])

def _mixed_clock(runtime,evidence):
    return _paper_clock(runtime,evidence)

def _mixed_state(registry,runtime,group_id):
    g=_mixed_group(registry,group_id);state=runtime.get('assessmentSessions',{}).get(group_id,{})
    if not state or state.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256'):
        raise ValueError('混合练习没有本次真实尝试或配置发生变化')
    return g,state

def start_trusted_mixed(registry,runtime,group_id,request,evidence,gate_check=None):
    import copy,uuid
    g=_mixed_group(registry,group_id);clock=_mixed_clock(runtime,evidence)
    task=_mixed_task(registry,runtime,g,'timed')
    if runtime.get('day')!=g['day'] or runtime.get('assessmentSessions',{}).get(group_id):
        raise ValueError('混合练习须在实际排定日新开；已有尝试保留，不能静默重启')
    if (any(not a.get('writeClosed') for a in runtime.get('activeAttempts',{}).values()) or
        any(p.get('timerStarted') and not p.get('entirePaperFrozen') for p in runtime.get('papers',{}).values()) or
        any(s.get('phase')!='complete' for s in runtime.get('assessmentSessions',{}).values())):
        raise ValueError('另一作答尚未关闭，不能并开混合计时')
    if runtime.get('normalTimeDebt') or runtime.get('paperTimeDebt'):
        raise ValueError('实耗欠账未处理，不能新开混合练习')
    if runtime['remainingOccupiedMinutes']+1e-7<g['chargedTotalMinutes']:
        raise ValueError('当日剩余不足已排限时、续写与核答，先具体重排')
    clean=next((m for m in registry['materials'] if m['materialId']==request.get('materialId')), {})
    if (request.get('stageId')!=task['writeStageId'] or request.get('activityId')!=task['costOwner'] or
        request.get('audience')!='student' or clean.get('contentType')!='netQuestion'):
        raise ValueError('混合计时开始必须发送本组完整净题')
    errors=(gate_check or check_request)(registry,runtime,request)
    if errors:raise ValueError('\n'.join(errors))
    new=copy.deepcopy(runtime);aid='MIXED:'+uuid.uuid4().hex
    new.setdefault('assessmentSessions',{})[group_id]=dict(attemptId=aid,phase='timed-writing',phaseFrozen=False,
        startedEvidence=copy.deepcopy(evidence),startedAtUTC=clock['lastObservedAtUTC'],
        startOccupiedMinutes=clock['occupiedMinutes'],sourceConfigSHA256=registry.get('sourceConfigSHA256'),
        workMinutesAccounted=0,formalStudentResults=None)
    new.setdefault('activeAttempts',{})[task['writeStageId']]=dict(attemptId=aid+':timed',
        startedEvidence=copy.deepcopy(evidence),writeClosed=False,activityId=task['costOwner'],writeStageId=task['writeStageId'],
        sourceConfigSHA256=registry.get('sourceConfigSHA256'),actualUsedMinutes=0,timingObservations=[])
    new['currentStageId']=task['writeStageId'];new.setdefault('startedStages',[]).append(task['writeStageId'])
    new.setdefault('stageSpentNetMinutes',{})[task['writeStageId']]=0
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new

def _mixed_freeze_phase(registry,runtime,group_id,draft,evidence,phase):
    import copy
    g,state=_mixed_state(registry,runtime,group_id);clock=_mixed_clock(runtime,evidence)
    expected='timed-writing' if phase=='timed' else 'unprompted-continuation'
    if state['phase']!=expected:raise ValueError('混合练习冻结次序错误；不能覆盖或跳过真实限时稿')
    task=_mixed_task(registry,runtime,g,phase)
    required_scopes=set(g['scopeIds']); locations=draft.get('scopeSubmissions',[])
    if (len(locations)!=len(required_scopes) or {v.get('scopeId') for v in locations}!=required_scopes or
        any(not v.get('submissionLocation') or v.get('status') not in ('written','blank','partial') for v in locations)):
        raise ValueError('限时/续写完整稿须逐原问定位；未完成保空白或半稿，不以漏问假装完整')
    start=state['startedAtUTC'] if phase=='timed' else state['timedCapturedAtUTC']
    work=_paper_work_after(runtime,start)
    wall=(recovery._utc(clock['lastObservedAtUTC'])-recovery._utc(start)).total_seconds()/60
    if wall<0:raise ValueError('混合练习观察时刻回退')
    if phase=='timed' and wall<g['trainingTimedMinutes'] and evidence.get('earlyFinalSubmission') is not True:
        raise ValueError('未到截止且未明确提前交卷，不能将途中稿冻结为限时最终稿')
    if phase=='continuation' and work<=0:
        raise ValueError('已开始续写但没有实际工作观察；若无需续写，用同一限时稿关闭入口')
    # 收稿可为错误/空白，但须实际最终提交意图、来源、完整文本/附件和正确当前版本。
    errors=check_final_frozen_submission(draft)
    if errors:raise ValueError('\n'.join(errors))
    new=copy.deepcopy(runtime);active=new['activeAttempts'][task['writeStageId']]
    accounted=state.get('continuationWorkAccounted',0) if phase=='continuation' else 0
    if work<accounted-1e-7:raise ValueError('不能倒减已保存的续写时间')
    new['daySpentNetMinutes'][str(new['day'])]+=work-accounted
    new['stageSpentNetMinutes'][task['writeStageId']]=work
    observation=dict(observationId='mixed:'+phase+':'+str(evidence['sourceMessageId']),actualNetMinutes=work,
        actualTimerEvidence=copy.deepcopy(evidence),actualWorkEvidence='实际占用时钟中work分类，等待/短休另计占用')
    active.update(actualUsedMinutes=work,timingObservations=[observation],writeClosed=True,
        writeCloseEvidence=dict(draftVersionId=draft['draftVersionId'],actualSnapshotEvidence=copy.deepcopy(evidence)))
    new.setdefault('stageTimingEvidence',{})[task['writeStageId']]=[observation]
    new['currentStageId']=task['freezeStageId']
    new=freeze_trusted_learning_draft(registry,new,task['taskId'],draft)
    state=new['assessmentSessions'][group_id]
    if phase=='timed':
        state.update(phase='timed-frozen',phaseFrozen=True,timedCapturedAtUTC=clock['lastObservedAtUTC'],
            actualTimedWallMinutes=wall,actualTimedWorkMinutes=work,timedWithinLimit=wall<=g['trainingTimedMinutes']+1e-7,
            standardContinuousTiming=abs(work-wall)<1e-7,timedDraftSHA256=recovery.object_sha(new['frozenDrafts'][task['freezeMilestoneId']]),
            timedDraftVersionId=draft['draftVersionId'])
    else:
        state.update(phase='complete',phaseFrozen=True,completedAtUTC=clock['lastObservedAtUTC'],
            actualContinuationWorkMinutes=work,continuationWorkAccounted=work,
            finalDraftReference=task['freezeMilestoneId'],completionEvidence=copy.deepcopy(evidence))
    booked=recovery.stage_index(registry)[task['writeStageId']][1]['minutes']+recovery.ordinary_stage_allowance(new,task['writeStageId'])
    if work>booked+1e-7 or clock['occupiedMinutes']>300+1e-7:
        new.setdefault('normalTimeDebt',[]).append(dict(day=new['day'],writeStageId=task['writeStageId'],
            attemptId=active['attemptId'],observationId=observation['observationId'],actualUsedMinutes=work,
            bookedMinutes=booked,actualDaySpentMinutes=clock['occupiedMinutes'],actualSnapshotEvidence=evidence,status='unsettled'))
        new['checkpoint']=dict(activityId=task['costOwner'],stageId=task['writeStageId'],lastCorrectLine='只定位已提交实际稿，待核答',
            helpLevel='none',unfinishedActions=[],draftVersionId=draft['draftVersionId'],actualSnapshotEvidence=evidence,usedNetMinutes=work)
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new

def freeze_trusted_mixed_timed(registry,runtime,group_id,draft,evidence):
    return _mixed_freeze_phase(registry,runtime,group_id,draft,evidence,'timed')

def continue_trusted_mixed(registry,runtime,group_id,evidence):
    import copy
    g,state=_mixed_state(registry,runtime,group_id);clock=_mixed_clock(runtime,evidence)
    if state['phase'] not in ('timed-frozen','continuation-deferred'):
        raise ValueError('先冻结真实限时稿；已开始续写不能重复开新尝试')
    task=_mixed_task(registry,runtime,g,'continuation')
    prior=_mixed_task(registry,runtime,g,'timed')
    if recovery.object_sha(runtime.get('frozenDrafts',{}).get(prior['freezeMilestoneId']))!=state['timedDraftSHA256']:
        raise ValueError('原限时稿发生改写，须核历史而不能用续稿覆盖')
    new=copy.deepcopy(runtime);newstate=new['assessmentSessions'][group_id]
    # 先存限时冻结后入口前真实思考/自检用时；不能因为尚未点击开始而丢掉。
    prior_work=_paper_work_after(runtime,state['timedCapturedAtUTC'])
    accounted=state.get('continuationWorkAccounted',0)
    if prior_work<accounted-1e-7:raise ValueError('不能倒减已经保存的续写实耗')
    new['daySpentNetMinutes'][str(new['day'])]+=prior_work-accounted
    newstate.update(phaseFrozen=False,continuationWorkAccounted=prior_work)
    active=new.setdefault('activeAttempts',{}).setdefault(task['writeStageId'],dict(attemptId=state['attemptId']+':continuation',
        startedEvidence=copy.deepcopy(evidence),writeClosed=False,activityId=task['costOwner'],writeStageId=task['writeStageId'],
        sourceConfigSHA256=registry.get('sourceConfigSHA256'),actualUsedMinutes=0,timingObservations=[]))
    if active.get('writeClosed'):raise ValueError('续写稿已关闭，不得换尝试覆盖')
    observation=dict(observationId='mixed:continuation-entry:'+str(evidence['sourceMessageId']),
        actualNetMinutes=prior_work,actualTimerEvidence=copy.deepcopy(evidence),
        actualWorkEvidence='自限时冻结起的真实work累计；既有已计部分不重复入账')
    active['actualUsedMinutes']=prior_work
    if not any(v.get('observationId')==observation['observationId'] for v in active['timingObservations']):
        active['timingObservations'].append(observation)
    new.setdefault('stageTimingEvidence',{})[task['writeStageId']]=copy.deepcopy(active['timingObservations'])
    if task['writeStageId'] not in new.setdefault('startedStages',[]):new['startedStages'].append(task['writeStageId'])
    new['currentStageId']=task['writeStageId']
    new.setdefault('stageSpentNetMinutes',{})[task['writeStageId']]=prior_work
    booked=recovery.stage_index(registry)[task['writeStageId']][1]['minutes']+recovery.ordinary_stage_allowance(new,task['writeStageId'])
    if prior_work>booked+1e-7 or clock['occupiedMinutes']>300+1e-7:
        debt=dict(day=new['day'],writeStageId=task['writeStageId'],attemptId=active['attemptId'],
            observationId=observation['observationId'],actualUsedMinutes=prior_work,bookedMinutes=booked,
            actualDaySpentMinutes=clock['occupiedMinutes'],actualSnapshotEvidence=copy.deepcopy(evidence),status='unsettled')
        debts=new.setdefault('normalTimeDebt',[])
        existing=next((v for v in debts if v.get('writeStageId')==task['writeStageId'] and v.get('attemptId')==active['attemptId']),None)
        if existing is None:debts.append(debt)
        else:existing.update(debt)
    remaining_work=max(0,booked-prior_work)
    reasons=[]
    if new.get('normalTimeDebt') or new.get('paperTimeDebt'):reasons.append('已发生实耗欠账须具体结算')
    if new['remainingOccupiedMinutes']+1e-7<remaining_work+g['feedbackMinutes']:
        reasons.append('本日余量不足尚需续写与核答，须在30日范围内具体重排')
    if reasons:
        newstate.update(phase='continuation-deferred',deferralReasons=reasons,
            remainingBookedContinuationMinutes=remaining_work,deferralEvidence=copy.deepcopy(evidence))
        new['checkpoint']=dict(activityId=task['costOwner'],stageId=task['writeStageId'],
            lastCorrectLine='真实限时稿已冻结；续写实耗已保存，尚未核答',helpLevel='none',
            unfinishedActions=['结算实际欠账或明确重排','从同次尝试继续并保存真实最终稿'],
            actualSnapshotEvidence=copy.deepcopy(evidence),usedNetMinutes=prior_work)
    else:
        newstate.update(phase='unprompted-continuation',continuationStartedEvidence=copy.deepcopy(evidence),
            continuationStartedAtUTC=clock['lastObservedAtUTC'],remainingBookedContinuationMinutes=remaining_work)
        newstate.pop('deferralReasons',None)
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new

def complete_trusted_mixed(registry,runtime,group_id,draft,evidence):
    return _mixed_freeze_phase(registry,runtime,group_id,draft,evidence,'continuation')

def close_trusted_mixed_without_continuation(registry,runtime,group_id,evidence):
    """已完整提前交卷则直接引用限时稿，不制造第二份新作答或免费自检。"""
    import copy
    g,state=_mixed_state(registry,runtime,group_id);clock=_mixed_clock(runtime,evidence)
    if state['phase']!='timed-frozen' or evidence.get('noContinuationNeeded') is not True or runtime.get('normalTimeDebt'):
        raise ValueError('无需续写须在限时冻稿后真实明确确认且无未结欠账')
    more=_paper_work_after(runtime,state['timedCapturedAtUTC'])
    if more>0:raise ValueError('限时稿后已有实际思考/核查，须走续写并保存耗时，即使没有改答案')
    new=copy.deepcopy(runtime);newstate=new['assessmentSessions'][group_id]
    timed=_mixed_task(registry,runtime,g,'timed');cont=_mixed_task(registry,runtime,g,'continuation')
    newstate.update(phase='complete',phaseFrozen=True,finalDraftReference=timed['freezeMilestoneId'],
        noContinuationNeeded=True,actualContinuationWorkMinutes=0,completionEvidence=copy.deepcopy(evidence))
    new.setdefault('completedStages',{})[cont['writeStageId']]=dict(complete=True,formal=True,actualCompletionDay=new['day'],
        actualEvidence=dict(purpose='no-continuation-needed-same-timed-draft-only',draftReference=timed['freezeMilestoneId'],evidence=copy.deepcopy(evidence)))
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new

def check_mixed_completion(registry,runtime,group_id):
    try:g,state=_mixed_state(registry,runtime,group_id)
    except ValueError as exc:return [str(exc)]
    if state['phase']!='complete':return ['混合练习尚未完整最终提交；不能提前核答或登记结果']
    timed=_mixed_task(registry,runtime,g,'timed');final=state.get('finalDraftReference')
    errors=check_bound_learning_draft(registry,runtime,{'requiredDraftBinding':dict(version=1,learningTaskId=timed['taskId'],freezeMilestoneId=timed['freezeMilestoneId'])})
    if recovery.object_sha(runtime.get('frozenDrafts',{}).get(timed['freezeMilestoneId']))!=state.get('timedDraftSHA256'):
        errors.append('已冻结限时原稿已被改写')
    expected=timed if state.get('noContinuationNeeded') else _mixed_task(registry,runtime,g,'continuation')
    if final!=expected['freezeMilestoneId']:errors.append('混合最终稿未指向本次合法阶段')
    errors+=check_bound_learning_draft(registry,runtime,{'requiredDraftBinding':dict(version=1,learningTaskId=expected['taskId'],freezeMilestoneId=expected['freezeMilestoneId'])})
    return list(dict.fromkeys(errors))

_prior_mixed_request_check=check_request
def check_request(registry,runtime,request):
    import copy
    material=next((m for m in registry.get('materials',[]) if m['materialId']==request.get('materialId')), {})
    errors=[]
    if material.get('preparationOnly') and request.get('audience')=='student':
        errors.append('完整参考资料仅供教师备课；实际课堂只释放本轮审定讲解与本轮核答')
    active=[(gid,s) for gid,s in runtime.get('assessmentSessions',{}).items()
            if gid.startswith('MIX:') and s.get('phase')!='complete']
    for gid,state in active:
        group=_mixed_group(registry,gid)
        if (request.get('action','release') not in ('release','resume') or material.get('contentType')!='netQuestion' or
            request.get('audience')!='student' or request.get('activityId') not in group['activityIds'] or
            state['phase']=='timed-frozen'):
            errors.append('混合限时稿或无提示续稿尚未完整提交，只允许本组当前净题；冻稿间隙也不插教或核答')
    group_id=material.get('mixedGroupId')
    if group_id and material.get('contentType')=='answer':
        errors+=check_mixed_completion(registry,runtime,group_id)
        state=runtime.get('assessmentSessions',{}).get(group_id,{})
        e=request.get('evidence',{})
        if request.get('action') in ('recordEvidence','recordAssessment') and e.get('identity')=='timed':
            group=_mixed_group(registry,group_id);timed=runtime.get('frozenDrafts',{}).get(group['timedFreezeMilestoneId'],{})
            if (not state.get('timedWithinLimit') or not state.get('standardContinuousTiming') or
                e.get('actualDraft')!=timed.get('actualDraft') or e.get('draftVersionId')!=timed.get('draftVersionId')):
                errors.append('限时表现必须引用本次截止内连续作答原稿；续稿或超时稿不能冒限时稿')
    return list(dict.fromkeys(errors+_prior_mixed_request_check(registry,runtime,request)))

_prior_ordinary_mixed_start=start_trusted_learning_write
def start_trusted_learning_write(registry,runtime,learning_task_id,request,start_evidence,
                                 expected_attempt_id=None,gate_check=None):
    task=resolve_learning_task_event(registry,runtime,learning_task_id,stage_id=request.get('stageId'))
    if task.get('mixedGroupId') or any(request.get('activityId') in g.get('activityIds',[])
        for g in registry.get('timedGroups',[]) if g.get('groupId','').startswith('MIX:')):
        raise ValueError('混合计时任务必须走真实限时/续写入口，不能改作普通尝试绕过截止稿')
    return _prior_ordinary_mixed_start(registry,runtime,learning_task_id,request,start_evidence,expected_attempt_id,gate_check)


"""旧净分钟配置只供历史夹具。当前配置逐日核所有占用，不硬套旧450补救。"""
_legacy_check_plan=check_plan
def check_plan(plan):
    if plan.get('timeBasis')!='occupied-wall-clock-v1':return _legacy_check_plan(plan)
    errors=[];activities={};days=plan.get('days',[])
    if len(days)!=30 or {d.get('day') for d in days}!=set(range(1,31)):
        errors.append('计划必须恰有第1—30日，不能新增天数、漏日或重复')
    keys=('fixedMinutes','openingMinutes','necessaryRestMinutes','repairReserveMinutes','otherFlexMinutes','capacityMinutes')
    for d in days:
        num=d.get('day');vals=[d.get(k) for k in keys]
        if not all(finite_minutes(v) for v in vals):errors.append(f'第{num}日费用未知/非法');continue
        if vals[-1]!=300 or abs(sum(vals[:-1])-300)>1e-7:errors.append(f'第{num}日全部课堂占用须合计300')
        if d['openingMinutes']<=0 or d['necessaryRestMinutes']<=0:errors.append(f'第{num}日须有真实开收和必要休息费用')
        total=0
        for order,a in enumerate(d.get('activities',[])):
            aid=a.get('id',a.get('activityId'));m=a.get('minutes')
            if not aid or aid in activities:errors.append('活动ID缺失或重复计费:'+str(aid))
            if not finite_minutes(m) or m<=0:errors.append(str(aid)+'缺真实正费用')
            else:total+=m
            activities[aid]=dict(day=num,order=order,minutes=m,prerequisites=a.get('prerequisites',[]))
        if abs(total-d['fixedMinutes'])>1e-7:errors.append(f'第{num}日宿主实际合计与固定费用不同')
    for aid,a in activities.items():
        for p in a['prerequisites']:
            pid=p.get('id',p.get('activityId'));prior=activities.get(pid);gap=p.get('gapDays',0)
            if not prior:errors.append(aid+'前置未安排:'+str(pid));continue
            if not finite_minutes(gap):errors.append(aid+'前置间隔非法');continue
            if a['day']-prior['day']<gap or (a['day']==prior['day'] and a['order']<=prior['order']):errors.append(aid+'前置顺序/间隔不成立:'+pid)
    if plan.get('assignments')!={aid:a['day'] for aid,a in activities.items()}:errors.append('日期映射未绑定实际活动身份')
    budget=plan.get('R5CurrentBudget',{})
    for k in keys[:-1]:
        if budget.get(k)!=sum(d.get(k,0) for d in days):errors.append('当前总账与30日实际费用不一致:'+k)
    if budget.get('totalMinutes')!=9000:errors.append('总占用不是30×300')
    return list(dict.fromkeys(errors))



def freeze_trusted_continuation_local_draft(registry,runtime,continuation_id,material_id,draft):
    """局部提交须先完成已计费写作/保存片段；不再开始或重复扣普通WRITE时间。"""
    import copy
    rec=runtime.get('continuations',{}).get(continuation_id,{})
    clean=next((m for m in registry.get('materials',[]) if m['materialId']==material_id),{})
    spec=clean.get('continuationLocalSubmission') or {}
    origin=rec.get('proposal',{}).get('originStageId');key=spec.get('freezeMilestoneId')
    if (rec.get('status')!='open' or runtime.get('recoveryActiveExecution') or
        clean.get('contentType')!='netQuestion' or clean.get('audience')!='student' or
        not key or spec.get('originWriteStageId')!=origin or runtime.get('currentStageId')!=origin or
        not spec.get('outputKeys')):raise ValueError('局部提交未处在本次真实回补写稿边界')
    errors=check_final_frozen_submission(draft)+recovery.check_clock(runtime)
    if recovery.pending_time_overruns(runtime):errors.append('实际回补超耗未清，保半稿但不登记核答就绪')
    actions={a['actionId']:a for a in rec['proposal']['unfinishedActions']}
    writes=[c for f in rec['fragments'] for c in f['chunks'] if actions[c['actionId']]['materialId']==material_id]
    if not writes or any(not recovery.chunk_done(rec,c) for c in writes):errors.append('本次局部写作/提交片段未全部真实到边界')
    proof=rec.get('chunkCompletionEvidence',{}).get(writes[-1]['chunkId'],{}) if writes else {}
    if proof.get('draftVersionId')!=draft.get('draftVersionId') or proof.get('draftContentSHA256')!=draft.get('draftContentSHA256'):
        errors.append('局部最终提交与实际完成片段的原稿版本/内容不一致')
    binding=dict(version=1,continuationId=continuation_id,originWriteStageId=origin,studentMaterialId=material_id,freezeMilestoneId=key,
        writingChunkIds=[c['chunkId'] for c in writes],sourceConfigSHA256=registry.get('sourceConfigSHA256'),outputKeys=spec['outputKeys'])
    if draft.get('taskBinding') or (draft.get('continuationBinding') and draft['continuationBinding']!=binding):errors.append('不能把别轮稿改签为本次局部回补')
    records=list(runtime.get('frozenDrafts',{}).values())+[v for vs in runtime.get('frozenDraftHistory',{}).values() for v in vs]
    for old in records:
        if old.get('draftVersionId')==draft.get('draftVersionId') or old.get('submissionBinding',{}).get('sourceMessageId')==draft.get('submissionBinding',{}).get('sourceMessageId'):
            errors.append('局部回做须实际新稿与新消息，不得复制原整目标或旧次回补')
    if errors:raise ValueError('\n'.join(dict.fromkeys(errors)))
    new=copy.deepcopy(runtime);prior=new.setdefault('frozenDrafts',{}).get(key)
    if prior:
        oldcid=prior.get('continuationBinding',{}).get('continuationId')
        if oldcid==continuation_id or new.get('continuations',{}).get(oldcid,{}).get('status')!='closed':raise ValueError('局部旧稿尚未结束，不可覆盖或重复提交')
        new.setdefault('frozenDraftHistory',{}).setdefault(key,[]).append(prior)
    frozen=copy.deepcopy(draft);frozen['continuationBinding']=binding;new['frozenDrafts'][key]=frozen
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    return new

_legacy_check_bound_learning_draft=check_bound_learning_draft
def check_bound_learning_draft(registry,runtime,material):
    return (_legacy_check_bound_learning_draft(registry,runtime,material)+
            recovery.check_continuation_local_draft(registry,runtime,material,check_final_frozen_submission))


"""核答沿本次已登记写作和实际冻结稿取证，不创造CHECK作答尝试。"""

def required_frozen_submission(registry, runtime, material, draft_id):
    """静态材料要求解析到实际原稿；无需续写时只读引用，不复制第二稿。"""
    group_id=material.get('mixedGroupId')
    if group_id:
        try:
            group,state=_mixed_state(registry,runtime,group_id)
            if (draft_id==group['completeFreezeMilestoneId'] and
                state.get('noContinuationNeeded') is True):
                if check_mixed_completion(registry,runtime,group_id):
                    return {}
                return runtime.get('frozenDrafts',{}).get(state['finalDraftReference'],{})
        except (ValueError,KeyError):
            return {}
    return runtime.get('frozenDrafts',{}).get(draft_id,{})

def current_assessment_source(registry, runtime, request, stage):
    errors=[]; e=request.get('evidence',{}); tid=e.get('learningTaskId')
    material=next((m for m in registry.get('materials',[]) if m['materialId']==request.get('materialId')), {})
    protection=material.get('protection') or {}
    attempt={}; frozen={}; timed=None
    try:
        if protection.get('paperId'):
            pid=protection['paperId'];group=_paper_group(registry,pid)
            state=runtime.get('papers',{}).get(pid,{})
            errors+=check_protected_paper_final(registry,runtime,pid)
            if tid or protection.get('content') not in ('answer','method','answerGraph'):
                errors.append('整卷核答只沿本卷原问与已登记答案阶段，不改成普通教学任务')
            is_timed=e.get('identity')=='timed'
            key=group['timedFreezeMilestoneId'] if is_timed else group['completeFreezeMilestoneId']
            frozen=runtime.get('frozenDrafts',{}).get(key,{})
            if frozen.get('paperBinding',{}).get('attemptId')!=state.get('attemptId'):
                errors.append('核答稿不属于当前整卷尝试')
            alias=runtime.get('frozenDrafts',{}).get(material.get('requiresFrozenDraft'),{})
            if (alias.get('wholePaperDraftReference')!=group['completeFreezeMilestoneId'] or
                not alias.get('questionSubmissionLocation')):
                errors.append('本原问没有当前整卷最终稿的准确作答位置')
            attempt={'attemptId':state.get('attemptId'),'startedEvidence':state.get('actualTimerEvidence')}
            if is_timed:
                timed=dict(groupId=pid,state=state,timerEvidence=state.get('actualTimerEvidence'))
        else:
            bindings=material.get('requiredDraftBindings') or ([material['requiredDraftBinding']] if material.get('requiredDraftBinding') else [])
            if tid:
                task=resolve_learning_task_event(registry,runtime,tid,stage_id=stage['stageId'])
            else:
                choices=[]
                for binding in bindings:
                    candidate=resolve_learning_task_event(registry,runtime,binding.get('learningTaskId'),freeze_milestone_id=binding.get('freezeMilestoneId'))
                    if e.get('scopeId') in candidate.get('scopeIds',[]):choices.append(candidate)
                # 混合卷同一原问的限时与续写分别取各自真实稿，不任取第一任务。
                if not choices:
                    for task_id in stage.get('learningTaskIds',[]):
                        candidate=resolve_learning_task_event(registry,runtime,task_id,stage_id=stage['stageId'])
                        if not candidate.get('mixedGroupId'):continue
                        group,state=_mixed_state(registry,runtime,candidate['mixedGroupId'])
                        if e.get('identity')=='timed':
                            if candidate.get('mixedPhase')!='timed':continue
                        elif candidate.get('freezeMilestoneId')!=state.get('finalDraftReference'):
                            continue
                        if e.get('scopeId') in group.get('scopeIds',[]):choices.append(candidate)
                if len(choices)!=1:raise ValueError('本原问核答缺唯一已登记的当前写作/冻结关系')
                task=choices[0]
            if task['checkStageId']!=stage['stageId']:
                errors.append('只能在本任务准确核答阶段登记整次评估')
            binding={'version':1,'learningTaskId':task['taskId'],'freezeMilestoneId':task['freezeMilestoneId']}
            errors+=check_bound_learning_draft(registry,runtime,{'requiredDraftBinding':binding})
            frozen=runtime.get('frozenDrafts',{}).get(task['freezeMilestoneId'],{})
            attempt=runtime.get('activeAttempts',{}).get(task['writeStageId'],{})
            if task.get('mixedGroupId'):
                gid=task['mixedGroupId'];group,state=_mixed_state(registry,runtime,gid)
                errors+=check_mixed_completion(registry,runtime,gid)
                if e.get('identity')=='timed':
                    if task.get('mixedPhase')!='timed':errors.append('限时身份不能取无提示续写稿')
                    timed=dict(groupId=gid,state=state,timerEvidence=state.get('startedEvidence'))
            elif e.get('identity')=='timed':
                errors.append('普通教学任务没有登记的限时组，不自行加限时身份')
    except (ValueError,KeyError) as exc:
        errors.append(str(exc))
    errors+=check_final_frozen_submission(frozen)
    fingerprint=draft_content_sha256(frozen)
    if (not frozen or e.get('draftVersionId')!=frozen.get('draftVersionId') or
        e.get('draftContentSHA256')!=fingerprint or draft_content_sha256(e)!=fingerprint):
        errors.append('所评版本/文本/附件不是本次实际冻结原稿，不能用改写后的正确内容替换')
    if request.get('studentMessage')!=frozen.get('studentMessage'):
        errors.append('核答所据学生原消息与本次冻结提交不一致')
    if not (attempt.get('attemptId')==e.get('attemptId') and attempt.get('startedEvidence')):
        errors.append('本次尝试未实际开始，不能用另一轮提示史或原稿代填')
    for output in e.get('outputChecks',[]):
        if (output.get('sourceDraftVersionId')!=frozen.get('draftVersionId') or
            output.get('sourceDraftContentSHA256')!=fingerprint):
            errors.append('逐输出核答必须定位同一冻结版本和内容指纹')
    if e.get('identity')=='timed':
        state=(timed or {}).get('state',{})
        if (not timed or e.get('timedGroupId')!=timed['groupId'] or
            not state.get('timedWithinLimit') or not state.get('standardContinuousTiming') or
            e.get('actualMinutes')!=state.get('actualTimedWallMinutes') or
            e.get('timerEvidence')!=timed['timerEvidence']):
            errors.append('限时核答须对应当前组真实起止、连续计时及限内原稿；续写或中断不能冒限时表现')
    return attempt,list(dict.fromkeys(errors))


def validate_registered_recovery_draft(registry, runtime, write_stage_id, freeze_milestone_id, expected_task_id=None):
    """供同锁补救事务复用准确稿核验；任务来自登记，不相信稿内自报身份。"""
    try:
        if expected_task_id:
            task=resolve_learning_task_event(registry,runtime,expected_task_id,freeze_milestone_id=freeze_milestone_id)
        else:
            choices=[t for t in registry.get('learningTasks',[]) if t.get('writeStageId')==write_stage_id and t.get('freezeMilestoneId')==freeze_milestone_id]
            if len(choices)==1:
                task=resolve_learning_task_event(registry,runtime,choices[0]['taskId'],freeze_milestone_id=freeze_milestone_id)
            elif not choices:
                task=resolve_original_submission_event(registry,write_stage_id)
            else:
                raise ValueError('回补保留原稿缺唯一已登记任务，不能按稿标签任选')
        if task['writeStageId']!=write_stage_id or task['freezeMilestoneId']!=freeze_milestone_id:
            raise ValueError('回补原稿必须属于当前准确写作与冻结阶段')
        active=runtime.get('activeAttempts',{}).get(write_stage_id,{})
        registered_owner=recovery.stage_index(registry)[write_stage_id][0]['activityId']
        if (active.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
            active.get('writeStageId')!=write_stage_id or active.get('activityId')!=registered_owner):
            raise ValueError('回补所据活跃写作本身不属于当前配置、准确写作阶段与宿主')
        errors=check_bound_learning_draft(registry,runtime,{'requiredDraftBinding':dict(version=1,learningTaskId=task['taskId'],freezeMilestoneId=freeze_milestone_id)})
        if not active.get('writeClosed') or not active.get('writeCloseEvidence'):
            errors.append('回补所据原稿缺本次真实写作结束证据')
        current_day=runtime.get('day')
        for sid in {task['writeStageId'],task['freezeStageId']}:
            done=runtime.get('completedStages',{}).get(sid,{})
            actual_day=done.get('actualCompletionDay')
            if (done.get('complete') is not True or done.get('formal') is not True or not done.get('actualEvidence') or
                not isinstance(actual_day,int) or isinstance(actual_day,bool) or
                not isinstance(current_day,int) or isinstance(current_day,bool) or not 1<=actual_day<=current_day):
                errors.append('回补所据写作或冻结没有合法已发生的完成日及实际证据：'+sid)
        return list(dict.fromkeys(errors))
    except (KeyError,ValueError) as exc:
        return [str(exc)]


# 仅由可信模块注入函数依赖，不是可由请求/运行JSON自报的批准字段。
recovery.validate_registered_frozen_draft=validate_registered_recovery_draft



def validate_closed_post_recovery_draft(registry,runtime,spec,continuation_id):
    material=next((m for m in registry.get('materials',[]) if m.get('requiredContinuationDraftBinding',{}).get('freezeMilestoneId')==spec.get('localDraftMilestoneId')), {})
    draft=runtime.get('frozenDrafts',{}).get(spec.get('localDraftMilestoneId'),{})
    result=runtime.get('postAssessmentRecoveryResults',{}).get(continuation_id,{})
    problems=recovery.check_continuation_local_draft(registry,runtime,material,check_final_frozen_submission,allow_closed=True)
    if (not material or draft.get('continuationBinding',{}).get('continuationId')!=continuation_id or
            result.get('newDraftVersionId')!=draft.get('draftVersionId') or result.get('newDraftContentSHA256')!=draft.get('draftContentSHA256')):
        problems.append('后置恢复结果未指向当前CID完整新稿的准确版本与内容')
    return list(dict.fromkeys(problems))

recovery.validate_closed_post_recovery_draft=validate_closed_post_recovery_draft


def check_post_recovery_spec(registry,spec):
    route=next((z for z in registry.get('scopeRoutes',[]) if z.get('scopeId')==spec.get('scopeId')), {})
    group=_mixed_group(registry,spec.get('sourceGroupId'))
    task=_mixed_task(registry,{},group,'timed')
    clean=next((m for m in registry.get('materials',[]) if m['materialId']==spec.get('localStudentMaterialId')), {})
    submission=clean.get('continuationLocalSubmission',{})
    slot=next((s for s in registry.get('dayBudgetSlots',[]) if s['budgetSlotId']==spec.get('budgetSlotId')), {})
    actions=spec.get('actions',[])
    if (not route or spec.get('scopeId') not in group.get('scopeIds',[]) or spec.get('outputKeys')!=route.get('outputKeys') or
            spec.get('originStageId')!=task['writeStageId'] or spec.get('sourceCheckStageId')!=task['checkStageId'] or
            not spec.get('fullScopeRebuild') or spec.get('evidenceIdentity')!='assisted-complete-rebuild' or
            [a.get('actionId') for a in actions]!=['locate','bridge','rewrite','freeze','check'] or
            [a.get('remainingMinutes') for a in actions]!=[.5,5,12,.5,7] or spec.get('minutes')!=25 or spec.get('day')!=30 or
            spec.get('localDraftMilestoneId') in {group['timedFreezeMilestoneId'],group['completeFreezeMilestoneId']} or
            submission.get('originWriteStageId')!=task['writeStageId'] or submission.get('freezeMilestoneId')!=spec.get('localDraftMilestoneId') or
            submission.get('outputKeys')!=route.get('outputKeys') or
            slot.get('budgetClass')!='repairReserveMinutes' or slot.get('day')!=30 or slot.get('minutes',0)<25 or
            spec.get('beforeEventId')!=spec.get('budgetSlotId')):
        return ['后置恢复登记必须准确覆盖源原问全部输出、新稿身份与末日25分钟额外槽']
    return []


def post_recovery_source_assessment(source_check,review):
    value=source_check;pointer=review.get('sourceAssessmentEvidencePointer')
    if not isinstance(pointer,str) or not pointer.startswith('/actualEvidence/'):
        raise ValueError('后置恢复须准确引用已发生C1核答中保存的本原问评估，不凭另写错误审单')
    try:
        for token in pointer[1:].split('/'):
            token=token.replace('~1','/').replace('~0','~')
            value=value[int(token)] if isinstance(value,list) else value[token]
    except (KeyError,ValueError,IndexError,TypeError):
        raise ValueError('源C1已发生核答中找不到本原问的准确评估位置')
    if not isinstance(value,dict) or value.get('action')!='recordAssessment':
        raise ValueError('源C1实际核答位置不是本原问逐输出最终评估')
    return value


def prepare_trusted_post_assessment_recovery(registry,runtime,task_id,continuation_id):
    """来源是已真实核答的C1最终稿。准备上下文不授结果、不花时间，也不重开旧卷。"""
    spec=next((s for s in registry.get('postAssessmentRecoverySpecs',[]) if s.get('taskId')==task_id),{})
    problems=recovery.check_runtime_schedule(registry,runtime)+recovery.check_clock(runtime)
    if (not spec or runtime.get('day')!=spec.get('day') or not continuation_id or
            continuation_id in runtime.get('continuations',{}) or continuation_id in runtime.get('postAssessmentRecoveryContexts',{}) or
            runtime.get('recoveryActiveExecution') or runtime.get('normalTimeDebt') or recovery.pending_time_overruns(runtime) or
            any(not a.get('writeClosed') for a in runtime.get('activeAttempts',{}).values())):
        problems.append('后置恢复须末日真实停点、无进行中写作或未清超耗，并使用全新CID')
    if not spec:raise ValueError('\n'.join(dict.fromkeys(problems)))
    problems+=check_post_recovery_spec(registry,spec)
    if any(c.get('taskId')==task_id or c.get('originStageId')==spec.get('originStageId')
           for c in runtime.get('postAssessmentRecoveryContexts',{}).values()):
        problems.append('同一已准备或已完成的源错误不能换CID重复恢复；保原CID和结果')
    slot=next((s for s in registry.get('dayBudgetSlots',[]) if s['budgetSlotId']==spec['budgetSlotId']),{})
    available=(slot.get('minutes',0)-runtime.get('budgetSlotSpentNetMinutes',{}).get(spec['budgetSlotId'],0)-
        runtime.get('stageSpentNetMinutes',{}).get(spec['budgetSlotId'],0)-
        sum(runtime.get('continuationSlotReservations',{}).get(spec['budgetSlotId'],{}).values())-
        recovery.ordinary_slot_committed(runtime,spec['budgetSlotId']))
    try:
        if recovery.occupied_remaining_now(runtime)+recovery.EPS<spec['minutes'] or available+recovery.EPS<spec['minutes']:
            problems.append('当前真实占用余时或末日额外槽未用余额不足完整25分钟，不能先落无价准备状态')
    except ValueError as exc:problems.append(str(exc))
    prior_stage=recovery.stage_index(registry).get(runtime.get('currentStageId'),({},{}))[0]
    if prior_stage.get('day')!=runtime.get('day'):
        problems.append('后置恢复须从本日真实停点准备，不能把旧C1当前阶段当D30停点')
    if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    group,state=_mixed_state(registry,runtime,spec['sourceGroupId'])
    problems+=check_mixed_completion(registry,runtime,group['groupId'])
    source=runtime.get('frozenDrafts',{}).get(state.get('finalDraftReference'),{})
    for key in {group['timedFreezeMilestoneId'],state.get('finalDraftReference')}:
        saved=runtime.get('frozenDrafts',{}).get(key,{})
        binding=saved.get('taskBinding',{})
        if not binding.get('learningTaskId') or not binding.get('writeStageId'):
            problems.append('后置恢复源稿缺准确登记任务与真实WRITE身份')
        else:
            problems+=validate_registered_recovery_draft(registry,runtime,binding['writeStageId'],key,expected_task_id=binding['learningTaskId'])
    review=runtime.get('postAssessmentRecoverySourceReviews',{}).get(continuation_id,{})
    checks=review.get('sourceOutputChecks',[]);source_check=runtime.get('completedStages',{}).get(spec['sourceCheckStageId'],{})
    assessment=post_recovery_source_assessment(source_check,review)
    actual=assessment.get('evidence',{})
    problems+=check_dialogue_contract(registry,runtime,assessment,recovery.stage_index(registry)[spec['sourceCheckStageId']][1])
    if (assessment.get('stageId')!=spec['sourceCheckStageId'] or actual.get('scopeId')!=spec['scopeId'] or
            actual.get('outputKeys')!=spec['outputKeys'] or actual.get('outputChecks')!=checks or
            actual.get('outcome') not in ('incorrect','incomplete') or
            actual.get('draftVersionId')!=source.get('draftVersionId') or
            actual.get('draftContentSHA256')!=source.get('draftContentSHA256')):
        problems.append('另写的恢复审单与已发生C1本原问错误评估不一致，不能改造旧核答结果')
    if (group.get('day')>=runtime['day'] or review.get('taskId')!=task_id or review.get('scopeId')!=spec['scopeId'] or
            review.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or not review.get('teacherPreparationCheck') or
            not review.get('actualFailureEvidence') or not review.get('reviewerEvidence') or not review.get('failureId') or
            review.get('draftVersionId')!=source.get('draftVersionId') or review.get('draftContentSHA256')!=source.get('draftContentSHA256') or
            review.get('sourceCheckStageSHA256')!=recovery.object_sha(source_check)):
        problems.append('后置恢复须当前C1实际最终稿及已发生核答的准确错误依据，不能捏造旧CHECK未做')
    if (source_check.get('complete') is not True or source_check.get('formal') is not True or
            not source_check.get('actualEvidence') or source_check.get('actualCompletionDay')!=group.get('day') or
            len(checks)!=len(spec['outputKeys']) or {c.get('outputKey') for c in checks}!=set(spec['outputKeys']) or
            not any(c.get('status') in ('incorrect','unanswered') for c in checks) or
            any(c.get('status') not in ('correct','incorrect','unanswered') or not c.get('draftEvidence') or not c.get('mathematicalReason') or
                c.get('sourceDraftVersionId')!=source.get('draftVersionId') or c.get('sourceDraftContentSHA256')!=source.get('draftContentSHA256') for c in checks)):
        problems.append('源C1核答尚未发生或本原问未有逐输出真实错漏，不能预填末日失败')
    source_stages={s['stageId'] for a in registry['activities'] if a['activityId'] in group['activityIds'] for s in a['stages']}
    snapshot=dict(assessmentSessions={group['groupId']:copy.deepcopy(state)},
        frozenDrafts={k:copy.deepcopy(v) for k,v in runtime.get('frozenDrafts',{}).items() if k in {group['timedFreezeMilestoneId'],group['completeFreezeMilestoneId'],state.get('finalDraftReference')}},
        activeAttempts={k:copy.deepcopy(v) for k,v in runtime.get('activeAttempts',{}).items() if k in source_stages},
        stageSpentNetMinutes={k:copy.deepcopy(v) for k,v in runtime.get('stageSpentNetMinutes',{}).items() if k in source_stages},
        stageTimingEvidence={k:copy.deepcopy(v) for k,v in runtime.get('stageTimingEvidence',{}).items() if k in source_stages},
        completedStages={k:copy.deepcopy(v) for k,v in runtime.get('completedStages',{}).items() if k in source_stages})
    origin=spec['originStageId'];previous=runtime.get('recoveryFailures',{}).get(origin,{})
    if previous and previous.get('resolved') is not True:problems.append('同一源阶段已有未结断点，先保存处理，不覆盖失败历史')
    if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    new=copy.deepcopy(runtime)
    if previous:new.setdefault('recoveryFailureHistory',{}).setdefault(origin,[]).append(copy.deepcopy(previous))
    context=dict(taskId=task_id,continuationId=continuation_id,originStageId=origin,specSHA256=recovery.object_sha(spec),
        sourceConfigSHA256=registry['sourceConfigSHA256'],sourceSnapshot=snapshot,sourceSnapshotSHA256=recovery.object_sha(snapshot),
        sourceReview=copy.deepcopy(review),sourceReviewSHA256=recovery.object_sha(review),priorRecoveredReadiness=copy.deepcopy(runtime.get('recoveredStageReadiness',{}).get(origin)),
        priorCurrentStageId=runtime.get('currentStageId'),priorCheckpoint=copy.deepcopy(runtime.get('checkpoint')),
        priorCurrentEventId=recovery.current_event(runtime),priorRecoveryCursor=copy.deepcopy(runtime.get('recoveryCursor')),
        evidenceIdentity='assisted-complete-rebuild',note='旧C1全部事实只读；本次另交完整受助稿，不授其他原问结果')
    new.setdefault('postAssessmentRecoveryContexts',{})[continuation_id]=context
    current=recovery.current_event(runtime)
    new['currentStageId']=origin
    if current:new['recoveryCursor']=dict(eventId=current,originStageId=origin,day=runtime['day'])
    new['checkpoint']=dict(activityId=recovery.stage_index(registry)[origin][0]['activityId'],stageId=origin,
        lastCorrectLine='已核旧C1真实稿；末日另做本原问完整受助重建，旧CHECK已发生',helpLevel='guided',usedNetMinutes=0,
        unfinishedActions=[a['concreteWork'] for a in spec['actions']],draftVersionId=source['draftVersionId'],
        draftContentSHA256=source['draftContentSHA256'],actualSnapshotEvidence=copy.deepcopy(review))
    new.setdefault('recoveryFailures',{})[origin]=dict(failureId=review['failureId'],resolved=False,
        actualFailureEvidence=copy.deepcopy(review['actualFailureEvidence']),unresolvedOutputKeys=spec['outputKeys'],
        identity='post-assessment-original-scope-only',postAssessmentRecoveryTaskId=task_id)
    new['recoveryRevision']=runtime.get('recoveryRevision',0)+1
    problems=recovery.check_runtime_schedule(registry,new)+recovery.check_clock(new)
    if problems:raise ValueError('\n'.join(dict.fromkeys(problems)))
    return new


"""仅现行currentToolRoundAssembly的多GOAL前置；历史deliveryRounds仍走原专门门。
原稿/尝试/配置/逐输出核答复用现有可信验证。真实CHECK须有同一时钟实付，早完不强收计划余额。
"""
_before_current_multigoal_request = check_request


def current_multigoal_specs(registry):
    tasks={t['taskId']:t for t in registry.get('learningTasks',[])};specs={}
    for owner in registry.get('activities',[]):
        assembly=owner.get('currentToolRoundAssembly',{});rounds=assembly.get('rounds',[])
        if len(rounds)<2:continue
        # 明确历史专门协议按它自己的原函数复查，不能将新GOAL规则偷偷套在旧costStage上。
        if any(tasks.get(r.get('taskId'),{}).get('deliveryRounds') for r in rounds):continue
        for i,rnd in enumerate(rounds):specs[rnd['checkStageId']]=dict(owner=owner,assembly=assembly,round=rnd,roundIndex=i,task=tasks.get(rnd.get('taskId'),{}))
    return specs


def check_current_multigoal_feedback_base(registry,runtime,spec,require_correct=True):
    owner=spec['owner'];rnd=spec['round'];task=spec['task'];sid=rnd['checkStageId'];errors=[]
    if (task.get('costOwner')!=owner['activityId'] or task.get('toolOriginalTaskId')!=spec['assembly'].get('originalTaskId') or
            task.get('toolRoundId')!=owner['activityId']+'#GOAL-'+str(spec['roundIndex']+1) or
            task.get('writeStageId')!=rnd['writeStageId'] or task.get('checkStageId')!=sid or
            task.get('freezeMilestoneId')!=rnd['freezeMilestoneId'] or task.get('outputKeys')!=rnd.get('outputKeys') or
            task.get('requiredPreviousFeedbackStageId')!=(spec['assembly']['rounds'][spec['roundIndex']-1]['checkStageId'] if spec['roundIndex'] else None)):
        return ['当前GOAL的实际任务、宿主、输出或写冻核关系不一致：'+sid]
    done=runtime.get('completedStages',{}).get(sid,{})
    day=done.get('actualCompletionDay');proof=done.get('actualEvidence',{});assessment=proof.get('actualAssessment') if isinstance(proof,dict) else None
    if (done.get('formal') is not True or
            (require_correct and (done.get('complete') is not True or done.get('readyForNextRound',True) is not True)) or not recovery.day_number(day) or not recovery.day_number(runtime.get('day')) or day>runtime['day'] or not isinstance(assessment,dict)):
        return ['前轮GOAL缺真实核清的CHECK及逐输出评估，完成标签不能解锁：'+sid]
    saved=runtime.get('currentGoalAssessments',{}).get(sid)
    if saved is not None and saved!=assessment:errors.append('前轮GOAL两份实际核答引用不一致：'+sid)
    answer=[m for m in registry.get('materials',[]) if m.get('activityId')==owner['activityId'] and m.get('stageId')==sid and
            m.get('contentType')=='answer' and m.get('requiredDraftBinding',{}).get('learningTaskId')==rnd['taskId']]
    evidence=assessment.get('evidence',{});checks=evidence.get('outputChecks',[]) if isinstance(evidence,dict) else None
    if not isinstance(evidence,dict) or not isinstance(checks,list) or any(not isinstance(c,dict) for c in checks):
        return list(dict.fromkeys(errors+['前轮GOAL逐输出评估结构无效：'+sid]))
    if (len(answer)!=1 or assessment.get('materialId')!=answer[0]['materialId'] or assessment.get('activityId')!=owner['activityId'] or
            assessment.get('stageId')!=sid or assessment.get('action') not in ('recordAssessment','recordEvidence') or
            evidence.get('learningTaskId')!=rnd['taskId'] or set(evidence.get('outputKeys',[]))!=set(rnd['outputKeys']) or
            len(checks)!=len(rnd['outputKeys']) or {c.get('outputKey') for c in checks}!=set(rnd['outputKeys']) or
            (require_correct and any(c.get('status')!='correct' for c in checks)) or
            (assessment.get('action')=='recordAssessment' and ((require_correct and evidence.get('outcome')!='correct') or evidence.get('resultScope')!='attempt-only'))):
        errors.append('前轮GOAL实际原稿仍有错漏/待核，或评估没有覆盖本轮全部输出：'+sid)
    # 保持唯一原稿校验：不另造一个只看ID/标签的宽松版本。
    errors+=validate_registered_recovery_draft(registry,runtime,rnd['writeStageId'],rnd['freezeMilestoneId'],expected_task_id=rnd['taskId'])
    stage=recovery.stage_index(registry).get(sid,({},{}))[1]
    try:errors+=check_dialogue_contract(registry,runtime,assessment,stage)
    except (KeyError,TypeError,ValueError,AttributeError):errors.append('前轮GOAL真实核答请求结构无效：'+sid)
    for origin in (rnd['writeStageId'],sid):
        failure=runtime.get('recoveryFailures',{}).get(origin,{})
        if failure and failure.get('resolved') is not True:errors.append('前轮GOAL仍有真实未恢复断点：'+origin)
    spent=runtime.get('stageSpentNetMinutes',{}).get(sid,0)
    ids=proof.get('clockObservationIds',[]);ledger=runtime.get('stageTimingEvidence',{}).get(sid,[])
    ledger=ledger if isinstance(ledger,list) else [ledger]
    ledger_ids={i for item in ledger if isinstance(item,dict) and isinstance(item.get('clockObservationIds'),list) for i in item['clockObservationIds'] if isinstance(i,str)}
    clock=runtime.get('occupiedClock',{}) if day==runtime.get('day') else runtime.get('occupiedClockHistory',{}).get(str(day),{})
    if (not recovery.minutes(spent) or spent<=0 or not isinstance(ids,list) or not ids or any(not isinstance(i,str) for i in ids) or len(ids)!=len(set(ids)) or not set(ids)<=ledger_ids or not proof.get('actualContent') or not clock or not recovery.minutes(clock.get('occupiedMinutes'))):
        errors.append('前轮GOAL CHECK未有当前真实时钟与已付核答工作，不准拿0费或完成标签解锁：'+sid)
        return list(dict.fromkeys(errors))
    # 仅在只读视图中检查历史日的时钟；不改余额、不把过去时间挪成当前容量。
    view=dict(runtime,day=day,occupiedClock=clock,remainingOccupiedMinutes=max(0,300-clock.get('occupiedMinutes',0)),remainingNetMinutes=max(0,300-clock.get('occupiedMinutes',0)))
    errors+=recovery.check_occupied_clock(view,allow_overrun=True)
    observed={o['observationId']:o for o in clock.get('observations',[])}
    if not set(ids)<=set(observed):return list(dict.fromkeys(errors+['前轮CHECK引用的真实时钟段不存在：'+sid]))
    pieces=[observed[i] for i in ids]
    active=runtime.get('activeAttempts',{}).get(rnd['writeStageId'],{});endpoints=[]
    for item in active.get('timingObservations',[]):
        timer=item.get('actualTimerEvidence',{})
        if isinstance(timer,dict) and timer.get('endUTC'):endpoints.append(timer['endUTC'])
        elif isinstance(item.get('clockEnd'),dict) and item['clockEnd'].get('lastObservedAtUTC'):endpoints.append(item['clockEnd']['lastObservedAtUTC'])
    try:
        write_end=max((recovery._utc(t) for t in endpoints)) if endpoints else None
        occupied=sum(o['elapsedMinutes'] for o in pieces);work=sum(o['elapsedMinutes'] for o in pieces if o['phase']=='work')
        if (write_end is None or work<=0 or occupied<=0 or occupied>spent+recovery.EPS or
                pieces[0]['fromUTC']!=proof.get('startUTC') or pieces[-1]['toUTC']!=proof.get('endUTC') or
                recovery._utc(pieces[0]['fromUTC'])<write_end or
                any(pieces[i]['toUTC']!=pieces[i+1]['fromUTC'] for i in range(len(pieces)-1))):
            errors.append('前轮GOAL CHECK没有在本次真实WRITE结束后执行并付费；早完可按实际正耗时，不按花满计划判核清：'+sid)
    except (KeyError,TypeError,ValueError):errors.append('前轮GOAL核答计时或当前WRITE结束时间无效：'+sid)
    return list(dict.fromkeys(errors))


def current_multigoal_required_feedback(registry,request):
    """只选本宿主后轮；原问、D30、旧deliveryRounds及宿主外消费者保原接口。"""
    if request.get('action','release') in ('recordProgress','recordAssessment'):return []
    pair=recovery.stage_index(registry).get(request.get('stageId'))
    if not pair:return []
    owner,stage=pair;specs=current_multigoal_specs(registry);needed=set()
    for sid,spec in specs.items():
        rounds=spec['assembly']['rounds']
        if owner.get('activityId')==spec['owner']['activityId']:
            for index,rnd in enumerate(rounds):
                if stage['stageId'] in (rnd['explainStageId'],rnd['writeStageId'],rnd['checkStageId']):
                    needed.update(z['checkStageId'] for z in rounds[:index])
    return sorted(needed)


def check_request(registry,runtime,request):
    errors=_before_current_multigoal_request(registry,runtime,request)
    needed=current_multigoal_required_feedback(registry,request)
    if not needed:return errors
    specs=current_multigoal_specs(registry)
    for sid in needed:errors+=check_current_multigoal_paid_feedback(registry,runtime,specs[sid])
    return list(dict.fromkeys(errors))


"""当前多GOAL有价局部恢复：保原错稿，以真实CID恢复链核准后轮。候选，未安装。"""
def check_current_multigoal_paid_feedback(registry, runtime, spec):
    return check_current_multigoal_feedback_base(registry,runtime,spec)


_before_current_multigoal_paid_feedback_recovery = check_current_multigoal_paid_feedback


def check_current_multigoal_recovered_feedback(registry, runtime, spec):
    errors=[]; rnd=spec['round']; task=spec['task']; owner=spec['owner']; sid=rnd['checkStageId']
    if (task.get('costOwner')!=owner['activityId'] or task.get('writeStageId')!=rnd['writeStageId'] or
            task.get('checkStageId')!=sid or task.get('freezeMilestoneId')!=rnd['freezeMilestoneId'] or task.get('outputKeys')!=rnd['outputKeys'] or
            task.get('toolOriginalTaskId')!=spec['assembly'].get('originalTaskId') or
            task.get('toolRoundId')!=owner['activityId']+'#GOAL-'+str(spec['roundIndex']+1)):
        return ['当前GOAL恢复任务、宿主或轮关系不一致：'+sid]
    try:
        origins=[sid,rnd['writeStageId']]
        choices=[(o,runtime.get('recoveryFailures',{}).get(o,{})) for o in origins
                 if runtime.get('recoveryFailures',{}).get(o,{}).get('resolved') is True]
        if len(choices)!=1:return ['当前GOAL缺唯一已闭合的真实局部恢复链：'+sid]
        origin,failure=choices[0]; cid=failure.get('resolutionContinuationId')
        rec=runtime.get('continuations',{}).get(cid,{}); review=rec.get('completionEvidence',{})
        proposal=rec.get('proposal',{}); ready=runtime.get('recoveredStageReadiness',{}).get(origin,{})
        if (rec.get('status')!='closed' or proposal.get('originStageId')!=origin or
                proposal.get('sourceConfigSHA256')!=registry.get('sourceConfigSHA256') or
                proposal.get('failureId')!=failure.get('failureId') or not failure.get('actualFailureEvidence') or
                runtime.get('continuationCompletionReviews',{}).get(cid)!=review or ready.get('actualEvidence')!=review or
                ready.get('complete') is not True or ready.get('formal') is not True or ready.get('continuationId')!=cid):
            return ['当前GOAL恢复的CID、失败版本、来源、审单或就绪不一致：'+sid]
        errors+=validate_registered_recovery_draft(registry,runtime,rnd['writeStageId'],rnd['freezeMilestoneId'],expected_task_id=rnd['taskId'])
        frozen=runtime.get('frozenDrafts',{}).get(rnd['freezeMilestoneId'],{})
        active=runtime.get('activeAttempts',{}).get(rnd['writeStageId'],{})
        expected=dict(learningTaskId=rnd['taskId'],checkStageId=sid,sourceConfigSHA256=registry.get('sourceConfigSHA256'),
                      attemptId=active.get('attemptId'),draftVersionId=frozen.get('draftVersionId'),draftContentSHA256=draft_content_sha256(frozen))
        if review.get('currentGoalSourceBinding')!=expected:
            errors.append('当前GOAL恢复未绑定本次准确任务、配置、attempt和原冻结稿：'+sid)
        # 原评估仍按原错稿保真；只有真实局部返回覆盖了全部错漏才可恢复。
        assessment=runtime.get('completedStages',{}).get(sid,{}).get('actualEvidence',{}).get('actualAssessment',{})
        done=runtime.get('completedStages',{}).get(sid,{})
        proof=done.get('actualEvidence',{});day=done.get('actualCompletionDay')
        saved=runtime.get('currentGoalAssessments',{}).get(sid)
        answers=[m for m in registry.get('materials',[]) if m.get('activityId')==owner['activityId'] and m.get('stageId')==sid and m.get('contentType')=='answer' and m.get('requiredDraftBinding',{}).get('learningTaskId')==rnd['taskId']]
        if (done.get('formal') is not True or not recovery.day_number(day) or day>runtime['day'] or
                (saved is not None and saved!=assessment) or len(answers)!=1 or assessment.get('materialId')!=answers[0]['materialId'] or
                set(assessment.get('evidence',{}).get('outputKeys',[]))!=set(rnd['outputKeys']) or not proof.get('endUTC')):
            errors.append('当前GOAL恢复的原核答、实际日期、双引用或材料身份不一致：'+sid)
        stage=recovery.stage_index(registry)[sid][1]
        errors+=check_dialogue_contract(registry,runtime,assessment,stage)
        if (assessment.get('action') not in ('recordAssessment','recordEvidence') or assessment.get('stageId')!=sid or
                assessment.get('activityId')!=owner['activityId'] or assessment.get('evidence',{}).get('learningTaskId')!=rnd['taskId']):
            errors.append('当前GOAL恢复缺本次原稿的真实核答事实：'+sid)
        original={c['outputKey']:c for c in assessment.get('evidence',{}).get('outputChecks',[])}
        returned=review.get('returnedOutputChecks',[]); repaired={c.get('outputKey') for c in returned}
        outputs=set(rnd['outputKeys'])
        if (set(original)!=outputs or not repaired or not repaired<=outputs or
                repaired!=set(failure.get('unresolvedOutputKeys',[])) or
                any(original[k].get('status')!='correct' for k in outputs-repaired)):
            errors.append('当前GOAL局部恢复未覆盖全部错漏，或冒用其他轮输出：'+sid)
        local=review.get('actualRecoveryDraft',{})
        errors+=check_final_frozen_submission(local)
        if local.get('draftContentSHA256')!=draft_content_sha256(local):errors.append('当前GOAL恢复新稿内容签名失配：'+sid)
        if any(c.get('sourceDraftVersionId')!=local.get('draftVersionId') or c.get('sourceDraftContentSHA256')!=draft_content_sha256(local) for c in returned):
            errors.append('当前GOAL返回逐输出核答没有定位同一真实局部新稿：'+sid)
        if local.get('draftVersionId')==frozen.get('draftVersionId') or local.get('studentMessage',{}).get('messageId')==frozen.get('studentMessage',{}).get('messageId'):
            errors.append('当前GOAL恢复须有真实新局部稿和新消息，不得改签旧稿：'+sid)
        for other in origins:
            f=runtime.get('recoveryFailures',{}).get(other,{})
            if f and f.get('resolved') is not True:errors.append('当前GOAL还有未恢复断点：'+other)
        # 重放原close全部检查，仅操作深副本，不改余额或原历史。
        view=copy.deepcopy(runtime);view['continuations'][cid]['status']='open';view['continuations'][cid].pop('completionEvidence',None)
        view['recoveryFailures'][origin]['resolved']=False;view['recoveryFailures'][origin].pop('resolutionContinuationId',None)
        closed=recovery.close_reviewed(registry,view,cid,check_actual_round_feedback,check_final_frozen_submission)
        if closed.get('recoveredStageReadiness',{}).get(origin)!=ready:
            errors.append('当前GOAL补后就绪不能由原close合同重新核出：'+sid)
        seen=set(); write_ends=[e.get('actualTimerEvidence',{}).get('endUTC') or e.get('clockEnd',{}).get('lastObservedAtUTC') for e in active.get('timingObservations',[])]
        write_end=max(recovery._utc(e) for e in write_ends if e)
        work=0
        for frag in rec.get('fragments',[]):
            for chunk in frag.get('chunks',[]):
                for timing in rec.get('chunkTimingEvidence',{}).get(chunk['chunkId'],[]):
                    day=timing.get('actualExecutionDay');clock=runtime.get('occupiedClock',{}) if day==runtime.get('day') else runtime.get('occupiedClockHistory',{}).get(str(day),{})
                    clockview=dict(runtime,day=day,occupiedClock=clock,remainingOccupiedMinutes=max(0,300-clock.get('occupiedMinutes',0)),remainingNetMinutes=max(0,300-clock.get('occupiedMinutes',0)))
                    errors+=recovery.check_occupied_clock(clockview,allow_overrun=True)
                    obs={o['observationId']:o for o in clock.get('observations',[])};ids=timing.get('clockObservationIds',[])
                    if not ids or len(ids)!=len(set(ids)) or set(ids)&seen or not set(ids)<=set(obs):
                        errors.append('当前GOAL恢复缺唯一真实实付时钟段：'+sid);continue
                    seen.update(ids);pieces=[obs[i] for i in ids];amount=sum(o['elapsedMinutes'] for o in pieces);work+=sum(o['elapsedMinutes'] for o in pieces if o['phase']=='work')
                    if (amount<=0 or abs(amount-timing.get('actualNetMinutes',-1))>recovery.EPS or
                            timing.get('actualTimerEvidence',{}).get('observations')!=pieces or
                            recovery._utc(pieces[0]['fromUTC'])<max(write_end,recovery._utc(proof.get('endUTC'))) or
                            any(pieces[i]['toUTC']!=pieces[i+1]['fromUTC'] for i in range(len(pieces)-1))):
                        errors.append('当前GOAL恢复时钟、当前WRITE与实际占用不一致：'+sid)
        if not seen or work<=0:errors.append('当前GOAL局部恢复未有真实正耗时工作：'+sid)
    except (KeyError,TypeError,ValueError,AttributeError) as exc:
        errors.append('当前GOAL局部恢复证据未核清：'+str(exc))
    return list(dict.fromkeys(errors))


def check_current_multigoal_paid_feedback(registry, runtime, spec):
    original=_before_current_multigoal_paid_feedback_recovery(registry,runtime,spec)
    if not original:return []
    # 只能替补原稿完成/正确状态；身份、前轮关系、原CHECK真核答及实付时钟一律共用基础核验。
    base_errors=check_current_multigoal_feedback_base(registry,runtime,spec,require_correct=False)
    if base_errors:return list(dict.fromkeys(original+base_errors))
    recovery_errors=check_current_multigoal_recovered_feedback(registry,runtime,spec)
    return original+recovery_errors if recovery_errors else []

# 可信公开close只取CID：本绑定由当前已核原稿派生，教师无需手填新字段。
_before_current_goal_bound_close = recovery.close_reviewed


def close_current_goal_bound_recovery(registry, runtime, continuation_id, round_feedback_validator=None, final_submission_check=None):
    record=runtime.get('continuations',{}).get(continuation_id,{})
    origin=record.get('proposal',{}).get('originStageId')
    choices=[s for s in current_multigoal_specs(registry).values()
             if origin in (s['round']['writeStageId'],s['round']['checkStageId'])]
    if not choices:
        return _before_current_goal_bound_close(registry,runtime,continuation_id,round_feedback_validator,final_submission_check)
    if len(choices)!=1:raise ValueError('当前GOAL关闭缺唯一已登记写作/核答任务')
    rnd=choices[0]['round']
    errors=validate_registered_recovery_draft(registry,runtime,rnd['writeStageId'],rnd['freezeMilestoneId'],expected_task_id=rnd['taskId'])
    if errors:raise ValueError('\n'.join(errors))
    frozen=runtime['frozenDrafts'][rnd['freezeMilestoneId']]
    active=runtime['activeAttempts'][rnd['writeStageId']]
    binding=dict(learningTaskId=rnd['taskId'],checkStageId=rnd['checkStageId'],sourceConfigSHA256=registry.get('sourceConfigSHA256'),
                 attemptId=active['attemptId'],draftVersionId=frozen['draftVersionId'],draftContentSHA256=draft_content_sha256(frozen))
    review=runtime.get('continuationCompletionReviews',{}).get(continuation_id,{})
    if 'currentGoalSourceBinding' in review and review['currentGoalSourceBinding']!=binding:
        raise ValueError('当前GOAL关闭审单已有原稿绑定与真实当前稿冲突，不得覆盖旧证据')
    view=copy.deepcopy(runtime)
    view.setdefault('continuationCompletionReviews',{}).setdefault(continuation_id,{})['currentGoalSourceBinding']=binding
    local=review.get('actualRecoveryDraft',{})
    errors=check_final_frozen_submission(local)
    if local.get('draftContentSHA256')!=draft_content_sha256(local):errors.append('当前GOAL关闭的真实局部新稿内容签名失配')
    if errors:raise ValueError('\n'.join(errors))
    # 原CID自己的持久动作产物才证明该局部稿实际产生；不读取会继续变化的全局checkpoint。
    acts={a['actionId']:a for a in record.get('proposal',{}).get('unfinishedActions',[])}
    mats={m['materialId']:m for m in registry.get('materials',[])}
    chunks_by_action={a:[] for a in acts}
    for frag in record.get('fragments',[]):
        for chunk in frag.get('chunks',[]):chunks_by_action.setdefault(chunk['actionId'],[]).append(chunk)
    action_types=[mats.get(a.get('materialId'),{}).get('contentType') for a in record.get('proposal',{}).get('unfinishedActions',[])]
    if 'netQuestion' not in action_types:raise ValueError('当前GOAL关闭缺真实局部修写动作')
    first_write=action_types.index('netQuestion')
    if action_types[first_write+1:].count('answer')<2:
        raise ValueError('当前GOAL关闭须有不同的核答与返回动作，不按分片数量凑动作')
    for action in record['proposal']['unfinishedActions'][first_write:]:
        chunks=chunks_by_action.get(action['actionId'],[])
        if not chunks:raise ValueError('当前GOAL局部动作缺真实执行片段')
        # 早期分片可保真实半稿；本动作全部片段是否实付/完成仍由原close核。
        # 只用该动作最后完成边界的真实产物绑定最终局部稿，不改早期快照。
        chunk=chunks[-1]
        end=record.get('chunkCompletionEvidence',{}).get(chunk['chunkId'],{})
        snapshot=end.get('actualSnapshotEvidence',{})
        if not (end.get('draftVersionId')==local['draftVersionId'] and
                end.get('draftContentSHA256')==draft_content_sha256(local) and isinstance(snapshot,dict) and
                snapshot.get('actualDraft')==local.get('actualDraft') and snapshot.get('sourceMessage')==local.get('studentMessage')):
            raise ValueError('当前GOAL关闭的局部稿未由本CID修写/核答/返回各动作最后真实产物共同定位')
    # 仅派生身份定位，不代写对错、数学理由或返回内容；已有冲突定位必须拒绝。
    for check in view['continuationCompletionReviews'][continuation_id].get('returnedOutputChecks',[]):
        for key,value in [('sourceDraftVersionId',local['draftVersionId']),('sourceDraftContentSHA256',draft_content_sha256(local))]:
            if key in check and check[key]!=value:raise ValueError('当前GOAL关闭的逐输出定位与真实局部稿冲突')
            check[key]=value

    # 返回原close完整检查并在同一个原CAS中写回审单、关闭与补后就绪；失败不落半份绑定。
    return _before_current_goal_bound_close(registry,view,continuation_id,round_feedback_validator,final_submission_check)


recovery.close_reviewed = close_current_goal_bound_recovery


_before_r8_capability_claims = check_request
_before_r8_version_inspection = inspect_current

def inspect_current(request_path=None,continuation_path=None):
    result=_before_r8_version_inspection(request_path,continuation_path)
    try:
        version=json.loads((B/'当前版本.json').read_text(encoding='utf-8-sig'))
        gate=json.loads((B/'方案/课堂执行/R5当前升级准入.json').read_text(encoding='utf-8-sig'))
        registry=json.loads((B/'方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
        config=json.loads((B/'方案/30天任务配置.json').read_text(encoding='utf-8-sig'))
        state=json.loads((B/'系统状态.json').read_text(encoding='utf-8-sig'))
        expected='831-R11-20261110'
        if (version.get('executionVersion')!=expected or any(d.get('executionVersion')!=expected for d in (gate,registry,config,state)) or
            version.get('current',{}).get('registry')!='方案/课堂执行/已审课堂活动登记R5.json' or
            version.get('current',{}).get('configuration')!='方案/30天任务配置.json'):
            raise ValueError('当前版本清单、准入、登记和配置不属于同一已审执行版')
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        result['reasons']=list(dict.fromkeys(result.get('reasons',[])+['新旧版本边界未核清：'+str(exc)]));result['allowed']=False
    return result

_r8_claim_spec = importlib.util.spec_from_file_location('r8_capability_claims', Path(__file__).with_name('能力复验声明核验R8.py'))
_r8_claim_module = importlib.util.module_from_spec(_r8_claim_spec)
_r8_claim_spec.loader.exec_module(_r8_claim_module)

def _r8_attach_actual_start(runtime,record):
    try:
        record['actualStartAnchor']=_r8_claim_module.capture_start(runtime,record['attemptId'])
    except (ValueError,KeyError,TypeError,AttributeError) as exc:
        record['actualStartAnchorUnavailable']='开始日期未核清；不阻本次练习，但不得据此授保持：'+str(exc)

_before_r8_started_learning = start_trusted_learning_write
def start_trusted_learning_write(registry,runtime,learning_task_id,request,start_evidence,expected_attempt_id=None,gate_check=None):
    task=resolve_learning_task_event(registry,runtime,learning_task_id,stage_id=request.get('stageId'))
    existed=runtime.get('activeAttempts',{}).get(task['writeStageId'])
    new=_before_r8_started_learning(registry,runtime,learning_task_id,request,start_evidence,expected_attempt_id,gate_check)
    if runtime.get('timeBasis')=='occupied-wall-clock-v1' and not existed:
        active=new['activeAttempts'][task['writeStageId']]
        _r8_attach_actual_start(runtime,active)
    return new

_before_r8_started_paper = start_trusted_paper
def start_trusted_paper(registry,runtime,paper_id,requests,evidence,gate_check=None):
    new=_before_r8_started_paper(registry,runtime,paper_id,requests,evidence,gate_check)
    if runtime.get('timeBasis')=='occupied-wall-clock-v1' and not runtime.get('papers',{}).get(paper_id):
        paper=new['papers'][paper_id]
        _r8_attach_actual_start(runtime,paper)
    return new

_before_r8_started_mixed = start_trusted_mixed
def start_trusted_mixed(registry,runtime,group_id,request,evidence,gate_check=None):
    new=_before_r8_started_mixed(registry,runtime,group_id,request,evidence,gate_check)
    if runtime.get('timeBasis')=='occupied-wall-clock-v1':
        group=new['assessmentSessions'][group_id];_r8_attach_actual_start(runtime,group);anchor=group.get('actualStartAnchor')
        for active in new.get('activeAttempts',{}).values():
            if anchor and active.get('attemptId')==group['attemptId']+':timed':active['actualStartAnchor']=dict(anchor,attemptId=active['attemptId'])
    return new

_before_r8_continue_mixed = continue_trusted_mixed
def continue_trusted_mixed(registry,runtime,group_id,evidence):
    new=_before_r8_continue_mixed(registry,runtime,group_id,evidence)
    anchor=new.get('assessmentSessions',{}).get(group_id,{}).get('actualStartAnchor')
    if anchor:
        group=new['assessmentSessions'][group_id]
        for active in new.get('activeAttempts',{}).values():
            if active.get('attemptId')==group['attemptId']+':continuation':active['actualStartAnchor']=dict(anchor,attemptId=active['attemptId'])
    return new

def check_request(registry, runtime, request):
    errors = _before_r8_capability_claims(registry, runtime, request)
    if request.get('action') in ('recordEvidence', 'recordAssessment'):
        try:
            errors += _r8_claim_module.check_claims(registry, runtime, request, check_attachment_refs)
            errors += _r8_claim_module.check_retention_dates(registry, runtime, request)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            errors.append('能力声明结构未核清，禁止授证：' + str(exc))
    return list(dict.fromkeys(errors))

_r8_queue_spec = importlib.util.spec_from_file_location('r8_queue_trusted_wiring',Path(__file__).with_name('R8局部队列可信接线.py'))
_r8_queue_wiring = importlib.util.module_from_spec(_r8_queue_spec)
_r8_queue_spec.loader.exec_module(_r8_queue_wiring)
_r8_queue_wiring.install(globals())

_r10_grouped_spec = importlib.util.spec_from_file_location('r10_grouped_trusted_guard',Path(__file__).with_name('R10共因审单可信接线.py'))
_r10_grouped_guard = importlib.util.module_from_spec(_r10_grouped_spec)
_r10_grouped_spec.loader.exec_module(_r10_grouped_guard)
_r10_grouped_guard.install(globals())
_r10_actual_time_spec = importlib.util.spec_from_file_location('r10_actual_time_reclaim',Path(__file__).with_name('R10真实余时回收.py'))
_r10_actual_time_module = importlib.util.module_from_spec(_r10_actual_time_spec)
_r10_actual_time_spec.loader.exec_module(_r10_actual_time_module)
_r10_actual_time_module.install(globals())
_r11_depth_spec = importlib.util.spec_from_file_location('r11_depth_trusted_wiring',Path(__file__).with_name('R11深化可信接线.py'))
_r11_depth_module = importlib.util.module_from_spec(_r11_depth_spec)
_r11_depth_spec.loader.exec_module(_r11_depth_module)
_r11_depth_module.install(globals())
_r11_day_close_spec = importlib.util.spec_from_file_location('r11_day_receipt',Path(__file__).with_name('R11日结只读回执.py'))
_r11_day_close_module = importlib.util.module_from_spec(_r11_day_close_spec)
_r11_day_close_spec.loader.exec_module(_r11_day_close_module)
_r11_day_close_module.install(globals())
_r11_conditional_spec = importlib.util.spec_from_file_location('r11_conditional_depth',Path(__file__).with_name('R11条件深化可信接线.py'))
_r11_conditional_module = importlib.util.module_from_spec(_r11_conditional_spec)
_r11_conditional_spec.loader.exec_module(_r11_conditional_module)
_r11_conditional_module.install(globals())
if __name__=='__main__':
    parser=argparse.ArgumentParser();modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--request');modes.add_argument('--continuation');modes.add_argument('--preparation-rollback');args=parser.parse_args()
    result=inspect_preparation_rollback_file(args.preparation_rollback) if args.preparation_rollback else inspect_current(args.request,args.continuation)
    print(json.dumps(result,ensure_ascii=False,indent=2))
