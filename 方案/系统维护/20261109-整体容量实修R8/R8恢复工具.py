"""R8恢复工具：默认仅预览；--recover显式构包/隔离恢复，不安装或发布控制。
纯路径/活依赖扫描沿用已审R6函数，未导入或执行旧安装器main/install/recover。
最终输入和私有两控制均由主控提供；本工具不得创建准入批准。
"""
from pathlib import Path, PurePosixPath
import argparse, hashlib, json, os, subprocess, sys, zipfile
sys.dont_write_bytecode=True
U=Path(__file__).resolve().parent; B=U.parents[2]
GATE='方案/课堂执行/R5当前升级准入.json'; STATE='系统状态.json'
REG='方案/课堂执行/已审课堂活动登记R5.json'; RUNTIME='方案/课堂执行/正式课堂运行证据R5.json'
GATE_CODE='方案/课堂执行/课堂准入核验R5.py'; INDEX='方案/课堂执行/当前任务只读索引R6.py'
FROZEN=U/'R8最终冻结源清单.json'; BASE=U/'R8当前源基线.json'
R6_MANIFEST=B/'方案/系统维护/20261108-余量负荷与48范围整合/R6恢复包清单.json'
PRIVATE_CONTROLS=U/'待发布控制'; ARCHIVE=U/'R8当前执行恢复包.zip'
MANIFEST=U/'R8恢复包清单.json'; RECOVERY_REPORT=U/'R8恢复实际读回.json'
RESTORE=U/'本轮恢复核验副本'
# 旧函数只读取这些叶证据，不递归旧安装/候选；R8安装证据须由冻结清单列明。
EVIDENCE_NAMES=(); AFTER_INSTALL_EVIDENCE=()
INSTALL_REPORT=U/'R8安装实际读回.json'; TRANSACTION=U/'R8安装事务清单.json'
ROLLBACK=U/'R8安装必要前态.zip'; INSTALLED=U/'R8安装完成标志.json'

# 复用源SHA256: f78ad404d5378add35578f8af8417356eece3f7ab035080516f10caa4d768519

RELEASE_REF_FIELDS = ('teachingDeliverySourceRefs', 'answerDeliverySourceRefs',
                      'failureReturnSourceRefs', 'frameworkAfterFeedbackSourceRefs')

BLOCKED_PARTS = {'候选执行树', '联合候选', '排程安装候选树', '__pycache__', '本轮恢复核验副本', '恢复核验副本'}

PROVENANCE_FIELDS = {
    'sourceBindings', 'fullOriginalAnswerRef', 'adoptedAndDerivedLocations', 'frozenFullSolutionRefs',
    'fullTeacherAnswerRef', 'originalOutputMap', 'fullWorkedAnswerRef', 'originalFullAnswerRefs',
    'fullAnswerRef', 'originalAnswerRefs', 'teacherAnswerSource', 'teacherFullAnswerRef',
    'teacherAnswerSources', 'actualFullSolutionLocations', 'teacherAnswerRefs', 'teacherAnswerRef',
    'originalDetailedProof', 'originalRef', 'legacyAnswerLocation', 'otherSourcesPolicy', 'otherSources',
    'originalSourceEvidence',
    'firstCleanQuestionOriginalSource',
    'textbookEvidence',
    'sourceEvidence',
    'approvedReuseDesignInput',
    'sourcePages',
    'sourceLocator',
    'originalPdfBindings',
}

BASELINE_AUDIT_LEAVES = (
    '方案/系统维护/20261107-112条增量实质整改/宏观工具审修/2023配方间接效用规范显示非作者复核.json',
    '方案/系统维护/20261107-112条增量实质整改/最终增量独审/问题闭环/当前90项与新增问题证据收口候选.json',
    '方案/系统维护/20261107-复验整合R5/教学整合/首批四组可安装精确差分.json',
    '方案/系统维护/20261107-复验整合R5/新增Max复查/内容/十五旧事件实际材料与历史采纳依据复核.json',
    '资料/教学备课/审定复用/原题与方法核证/宏观独立复核.json',
    '资料/教学备课/审定复用/原题与方法核证/微观后半独立复核.json',
    '资料/教学备课/R5完整复验/CROSS桥首用补清R5.json',
)

LEGACY_R6_AUDIT_LEAVES=('方案/系统维护/20261108-余量负荷与48范围整合/本轮基线与当前状态.json', '方案/系统维护/20261108-余量负荷与48范围整合/主控排程冻结输入.json', '方案/系统维护/20261108-余量负荷与48范围整合/非作者最终实物角色来源核验R6.json', '方案/系统维护/20261108-余量负荷与48范围整合/现行控制关键语义非作者核验R6.json', '方案/系统维护/20261108-余量负荷与48范围整合/当前实物结构预算与事实核验.json', '方案/系统维护/20261108-余量负荷与48范围整合/R6来源精确绑定差分.json', '方案/系统维护/20261108-余量负荷与48范围整合/关键内容独审/关键内容非作者实审.json', '方案/系统维护/20261108-余量负荷与48范围整合/关键内容独审/最终读回机械核查.json', '方案/系统维护/20261108-余量负荷与48范围整合/关键内容独审/关键内容最终接续独审.json', '方案/系统维护/20261108-余量负荷与48范围整合/关键内容独审/只读定位器恢复根关键代码独审.json', '方案/系统维护/20261108-余量负荷与48范围整合/只读索引恢复定位非作者核验R6.json', '方案/系统维护/20261108-余量负荷与48范围整合/结构联合非作者复核.json', '方案/系统维护/20261108-余量负荷与48范围整合/三项实际源非作者复核.json', '方案/系统维护/20261108-余量负荷与48范围整合/七模板当前公共池内存实跑R6.json', '方案/系统维护/20261108-余量负荷与48范围整合/公共池运行适配实审.json', '方案/系统维护/20261108-余量负荷与48范围整合/官方来源实际复查.json', '方案/系统维护/20261108-余量负荷与48范围整合/税后收入讲前输入实修.json', '方案/系统维护/20261108-余量负荷与48范围整合/税后收入净题自足条件实修.json', '方案/系统维护/20261108-余量负荷与48范围整合/实际来源四源元数据实修.json', '方案/系统维护/20261108-余量负荷与48范围整合/R6装后正式路径实物核验.json', '方案/系统维护/20261108-余量负荷与48范围整合/关键内容独审/R6安装恢复发布关键代码独审.json', '方案/系统维护/20261108-余量负荷与48范围整合/R6安装实际读回.json', '方案/系统维护/20261108-余量负荷与48范围整合/R6安装事务清单.json')


def require(ok, message):
    if not ok:
        raise ValueError(message)

def enc(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def sha_bytes(raw):
    return hashlib.sha256(raw).hexdigest()

def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def relative(value):
    require(isinstance(value, str) and bool(value.strip()), '依赖缺少文件路径')
    text = value.replace('\\', '/').split('#', 1)[0]
    while '//' in text:
        text = text.replace('//', '/')
    root = B.as_posix()  # B来自已resolve的脚本根；不为每个重复引用再次遍历Windows目录。
    if text.lower().startswith((root + '/').lower()):
        text = text[len(root) + 1:]
    if text.startswith('带学系统/'):
        text = text[len('带学系统/'):]
    parts = PurePosixPath(text).parts
    require(text and ':' not in text and not text.startswith('/') and '..' not in parts,
            '文件路径须限于本系统根：' + value)
    require(not (set(parts) & BLOCKED_PARTS), '拒绝施工候选根、恢复副本或缓存依赖：' + value)
    require(not text.endswith(('.pyc', '.pyo', '.tmp', '.runtime-lock-v2', '.recovery-lock')),
            '拒绝临时缓存/锁文件：' + value)
    return PurePosixPath(text).as_posix()

def safe_path(root, rel):
    rel = relative(rel)
    path = (root / rel).resolve()
    require(path.is_relative_to(root.resolve()), '解析后文件越界：' + rel)
    return path

def empty_formal(root):
    runtime = read_json(safe_path(root, RUNTIME))
    require(runtime.get('formalStarted') is False, '正式课堂已经启动，拒绝本次准备安装/恢复')
    require(all(runtime.get(k) is None for k in ('formalStartDate', 'formalEndDate', 'day', 'checkpoint', 'actualNetMinutes')),
            '正式日期、日号、断点或用时不为空')
    auth = runtime.get('authorization', {})
    require(auth.get('explicitFormalStart') is False and auth.get('grantedAfterUpgrade') is False
            and auth.get('sourceUserMessage') is None, '已有正式开课授权或授权状态不明确')
    for key in ('activeAttempts', 'frozenDrafts', 'completedStages', 'deliveryRoundChecks', 'completeBaselines',
                'completeTaskBaselines', 'recoveryFailures', 'continuationReviews', 'continuations',
                'recoveredStageReadiness', 'formalResults', 'exposureRecords'):
        require(key in runtime and not runtime[key], '正式运行集合不是明确空状态：' + key)
    require(runtime.get('recoveryRevision') == 0 and runtime.get('recoveryActiveExecution') is None,
            '正式恢复运行已发生，不得按课前空状态处理')
    state_path = safe_path(root, STATE)
    if state_path.is_file():
        state = read_json(state_path)
        require(state.get('formalTeachingStarted') is False, '系统状态与正式未开课事实冲突')
    return dict(formalStarted=False, formalStartDate=None, formalEndDate=None, day=None,
                runtimeSHA256=sha_file(safe_path(root, RUNTIME)))

def verify_facts(root, facts):
    found = {}
    for rel, expected in facts.items():
        path = safe_path(root, rel)
        require(path.is_file() and sha_file(path) == expected, '真实事实发生变化，拒绝覆盖：' + rel)
        found[rel] = expected
    empty_formal(root)
    return found

def skip_dependency_key(key):
    low = key.lower()
    return ('historical' in low or low.startswith(('prior', 'previous', 'retired')) or key in {
        'before', 'beforeControls', 'baselineFileHashes', 'baselineSHAs', 'protectedRealFacts',
        'inputBindings', 'sourceAndAuthorVerification', 'generationState', 'generationStatus',
        'generationRemainingGates', 'currentContentProofIndex', 'currentIncrementAudit',
        'approvedPlans', 'approvedBaseline', 'frozenBaselineBeforeUserSupplement',
        'scopeInputBeforeRouteInstall', 'sourceHashes', 'unchangedDetailedExecution',
        'reviewEvidence', 'authorMechanicalChecks', 'currentBudgetDerivation', 'current112OriginalSubmission'})

def recovery_sources(hashes, facts, rows, *, overlay=False, control_overrides=None, diagnostic_issues=None):
    """当前已安装实物的依赖闭包。所有包内路径保持相对B，不采纳O或旧恢复副本兜底。"""
    output_names = {p.relative_to(B).as_posix() for p in (ARCHIVE, MANIFEST, RECOVERY_REPORT, ROLLBACK, INSTALLED)}
    sources, queue, reasons, parsed, queued, external_textbooks, hash_cache = {}, [], {}, set(), set(), [], {}
    external_index = {}
    normalized_cache, path_cache = {}, {}
    control_overrides = control_overrides or {}
    require(not set(control_overrides) - {GATE, STATE}, '只允许GATE/STATE两个控制文件私有覆盖')
    require(diagnostic_issues is None or overlay, '实际恢复不得降低活引用签名检查；诊断收集仅限非写入O预演')
    leaves = {(U / name).relative_to(B).as_posix() for name in EVIDENCE_NAMES}
    leaves.update((U / name).relative_to(B).as_posix() for name in AFTER_INSTALL_EVIDENCE)
    leaves.update(BASELINE_AUDIT_LEAVES)
    leaves.add(INSTALL_REPORT.relative_to(B).as_posix())
    leaves.add(TRANSACTION.relative_to(B).as_posix())

    def add(value, reason, expected=None, follow=False):
        if value not in normalized_cache:
            normalized_cache[value] = relative(value)
        rel = normalized_cache[value]
        require(rel not in output_names, '恢复输出/回滚包不能回入恢复负载造成自签或循环：' + rel)
        if rel not in path_cache:
            path_cache[rel] = control_overrides.get(rel) or (overlay_path(rel) if overlay else safe_path(B, rel))
        path = path_cache[rel]
        if not path.is_file() and diagnostic_issues is not None:
            issue = dict(kind='missing', file=rel, referenceOwner=reason)
            if issue not in diagnostic_issues:
                diagnostic_issues.append(issue)
            return
        require(path.is_file(), '当前恢复依赖缺失，不能回读候选根凑材料：' + rel + '；引用位置=' + reason)
        if expected is not None:
            if path not in hash_cache:
                hash_cache[path] = sha_file(path)
            if hash_cache[path] != expected and diagnostic_issues is not None:
                issue = dict(file=rel, referenceOwner=reason, expectedSHA256=expected, actualSHA256=hash_cache[path])
                if issue not in diagnostic_issues:
                    diagnostic_issues.append(issue)
            else:
                require(hash_cache[path] == expected, '当前活依赖签名不符：' + rel + '；引用位置=' + reason)
        if rel not in sources:
            sources[rel] = path
            reasons[rel] = [reason]
        elif reason not in reasons[rel]:
            reasons[rel].append(reason)
        if follow and rel not in leaves and rel not in queued and rel not in parsed:
            queue.append(rel)
            queued.add(rel)

    for rel in sorted(set(hashes) | set(rows) | set(facts) | {GATE, STATE, 'AGENTS.md', GATE_CODE, INDEX}):
        add(rel, '583只读基线、当前安装、正式运行或12事实', follow=rel in rows or rel == GATE)
    for path in sorted((B / '方案/课堂执行').glob('*.py')):
        add(path.relative_to(B).as_posix(), '当前课堂实际运行代码')
    for name in EVIDENCE_NAMES:
        add((U / name).relative_to(B).as_posix(), '本轮必要当前实审/审计证据')
    for name in AFTER_INSTALL_EVIDENCE:
        path = U / name
        if path.is_file():
            add(path.relative_to(B).as_posix(), '本轮装后正式路径实物核验叶证据')
        else:
            require(overlay, '缺装后正式路径实物核验：' + name)
    add(Path(__file__).resolve().relative_to(B).as_posix(), '本轮安装恢复执行方法')
    if INSTALL_REPORT.is_file():
        add(INSTALL_REPORT.relative_to(B).as_posix(), '本轮精确安装实际读回')
        add(TRANSACTION.relative_to(B).as_posix(), '本轮不可变安装事务前态及续装依据')
    # 安装实际读回由R8冻结清单/evidenceLeaves严格绑定，不猜旧完成标志。

    while queue:
        owner = queue.pop(0)
        queued.remove(owner)
        parsed.add(owner)
        path = sources[owner]
        if path.suffix.lower() != '.json':
            continue
        document = read_json(path)
        # 准入尚为旧false时，预演不把旧批准源签名套到新O；实际恢复绝不跳过最终gate。
        if overlay and owner == GATE and GATE not in control_overrides:
            continue

        def walk(value, context='', provenance=None):
            if isinstance(value, list):
                for item in value:
                    walk(item, context, provenance)
            elif isinstance(value, dict):
                for key in ('readSourceHashes', 'approvedSourceHashes'):
                    mapping = value.get(key)
                    if isinstance(mapping, dict):
                        for target, digest in mapping.items():
                            add(target, owner + ':' + key, digest, follow=key == 'readSourceHashes')
                target = value.get('file')
                if not isinstance(target, str):
                    target = value.get('path')
                strict = context.lower().endswith(('sourcerefs', 'sourceref'))
                typed_ref = any(k in value for k in ('sha256', 'fileSHA256', 'sourceSHA256', 'sourceFileSHA256', 'jsonPointer', 'pointer'))
                if isinstance(target, str) and (strict or typed_ref):
                    # current sourceRefs严格核签；审查报告的历史before/after签名不冒充当前源签名。
                    expected = value.get('sha256', value.get('fileSHA256')) if strict and provenance is None else None
                    # 此一旧提案按其同目录文件名写cleanTask/核答；规范课堂源已是完整路径。
                    # 不做全局别名查找，也不改普通sourceRefs的系统根相对语义。
                    if (owner == '方案/系统维护/20261107-复验整合R5/复验/原24范围完整复验执行候选.json'
                            and context in ('cleanTask', 'completeTeacherAnswer')
                            and target in ('首批KEEP完整范围合并候选.json', '原24范围完整复验执行候选.json')):
                        target = (PurePosixPath(owner).parent / target).as_posix()
                        local = overlay_path(target) if overlay else safe_path(B, target)
                        require(local.is_file(), '旧提案同目录依赖缺失：' + target)
                        linked = read_json(local)
                        pointer = value.get('jsonPointer', value.get('pointer', ''))
                        for part in pointer.strip('/').split('/') if pointer else []:
                            part = part.replace('~1', '/').replace('~0', '~')
                            linked = linked[int(part)] if isinstance(linked, list) else linked[part]
                    if provenance in PROVENANCE_FIELDS and value.get('sha256'):
                        for old, current in (
                            ('资料/证据/handbook-assets/pages/', '资料/参考与原页/已有原页图/'),
                            ('资料/证据/tmp/qa/', '资料/考情与真题分析/原问分析/核题补充页图/')):
                            if target.startswith(old):
                                migrated = current + target[len(old):]
                                migrated_path = overlay_path(migrated) if overlay else safe_path(B, migrated)
                                require(migrated_path.is_file() and sha_file(migrated_path) == value['sha256'],
                                        '旧页图迁移路径不能按相同文件名冒认：' + target)
                                target, expected = migrated, value['sha256']
                                break
                    try:
                        normalized = relative(target)
                        if (normalized.lower().endswith('.pdf') and owner != REG and
                                provenance in PROVENANCE_FIELDS and context not in RELEASE_REF_FIELDS):
                            raise ValueError('原资料PDF只保来源身份，不复制整书进入当前执行包')
                        if normalized.startswith(('831手册word版/', '831经济综合相关资料/')):
                            raise ValueError('旧项目根相对来源不属于当前B执行根')
                    except ValueError:
                        # 原教材外部PDF只保来源边界，不读出B、不打包全书，也不冒称便携容灾。
                        target_parts = set(PurePosixPath(target.replace('\\', '/')).parts)
                        require(not target_parts & BLOCKED_PARTS,
                                '当前源不可依赖候选/恢复副本根：'+owner+':'+context+' -> '+target)
                        external_pdf = target.replace('\\', '/').lower().endswith('.pdf')
                        is_original_provenance = (owner != REG and provenance in PROVENANCE_FIELDS and
                            context not in RELEASE_REF_FIELDS)
                        if is_original_provenance:
                            note = dict(owner=owner, fields=[context], provenanceField=provenance, originalFile=target,
                                statedSHA256=value.get('sha256'), includedInArchive=False,
                                externallyReadOrVerifiedByThisTool=False,
                                boundary='原教材/既有设计来源身份保留；独立只读来源仍在B外，本包不包含或验证该外部依赖')
                            key = (owner, target)
                            if key not in external_index:
                                external_textbooks.append(note)
                                external_index[key] = note
                            elif context not in external_index[key]['fields']:
                                external_index[key]['fields'].append(context)
                        else:
                            if diagnostic_issues is not None:
                                issue = dict(kind='outside-root', file=target, referenceOwner=owner+':'+context)
                                if issue not in diagnostic_issues:
                                    diagnostic_issues.append(issue)
                            else:
                                raise ValueError('恢复活依赖越界或指候选根：'+owner+':'+context+' -> '+target)
                    else:
                        add(target, owner + ':' + context, expected, follow=provenance is None)
                for key, item in value.items():
                    if skip_dependency_key(key) or key in ('readSourceHashes', 'approvedSourceHashes'):
                        continue
                    next_provenance = provenance or (key if key in PROVENANCE_FIELDS else None)
                    if owner.startswith('资料/教学备课/首教净题面/') and key in ('source', 'teacherAnswer'):
                        next_provenance = 'firstCleanQuestionOriginalSource'
                    if owner.startswith('资料/教学备课/审定复用/') and key == 'input':
                        next_provenance = 'approvedReuseDesignInput'
                    if key in RELEASE_REF_FIELDS:
                        next_provenance = None
                    walk(item, key, next_provenance)

        walk(document)
    return dict(sorted(sources.items())), reasons, external_textbooks


def input_contract():
    """只消费主控最终冻结及非作者批准；不生成或改写任何控制。"""
    frozen=read_json(FROZEN)
    require(frozen.get('schema')=='R8-final-recovery-input-v1','最终冻结清单版本不明确')
    source_hashes=frozen.get('sourceHashes'); facts=frozen.get('protectedFacts')
    require(isinstance(source_hashes,dict) and source_hashes,'缺最终实际执行源哈希')
    require(isinstance(facts,dict) and len(facts)==12,'须准确保全12事实')
    require(facts==read_json(BASE).get('protectedFacts'),'最终12事实与R8开工实际事实不符')
    out={p.relative_to(B).as_posix() for p in (ARCHIVE,MANIFEST,RECOVERY_REPORT,FROZEN)}
    banned=set(facts)|{GATE,STATE}|out
    require(not set(source_hashes)&banned,'来源签名不得包含控制/动态事实/恢复输出或冻结清单自身')
    require({REG,'方案/30天任务配置.json',GATE_CODE,INDEX,Path(__file__).resolve().relative_to(B).as_posix()}<=set(source_hashes),
            '最终来源清单缺真实执行入口或本恢复工具')
    for rel,digest in source_hashes.items():
        require(relative(rel)==rel,'来源路径须为规范根相对路径')
        require(sha_file(safe_path(B,rel))==digest,'最终来源尚未安装或已漂移：'+rel)
    verify_facts(B,facts)
    require(read_json(safe_path(B,GATE)).get('fullAdmission') is False,'B准入须在隔离恢复通过前保持false')
    controls=frozen.get('controls',{})
    require(set(controls)=={GATE,STATE},'仅接受主控两份私有最终控制哈希')
    private={rel:safe_path(PRIVATE_CONTROLS,rel) for rel in controls}
    found={p.relative_to(PRIVATE_CONTROLS).as_posix() for p in PRIVATE_CONTROLS.rglob('*') if p.is_file()}
    require(found=={GATE,STATE},'私有控制目录只能含两份规范原字节文件')
    for rel,p in private.items():require(sha_file(p)==controls[rel],'主控私有控制字节不符：'+rel)
    gate,state=read_json(private[GATE]),read_json(private[STATE])
    require(gate.get('fullAdmission') is True and gate.get('approvedSourceHashes')==source_hashes,
            '私有最终GATE必须已由主控批准并精确绑定冻结源清单')
    require(gate.get('formalStarted') is False and gate.get('classroomReleaseAllowed') is False and
            all(gate.get(k) is None for k in ('formalStartDate','formalEndDate','currentFormalDay')),
            '私有GATE不得授开课或建立正式日期')
    require(state.get('formalTeachingStarted') is False and state.get('currentFormalDay') is None and
            all(state.get('target',{}).get(k) is None for k in ('startDate','endDate')),
            '私有STATE必须保持未开课空日期')
    review=frozen.get('nonAuthorReview',{})
    review_rel=relative(review.get('file')); review_path=safe_path(B,review_rel)
    require(sha_file(review_path)==review.get('sha256'),'非作者审查证据已漂移')
    report=read_json(review_path)
    require((report.get('allPassed') is True or report.get('passed') is True) and not report.get('errors'),
            '非作者关键工具/最终源审查尚未通过')
    require(report.get('toolSHA256')==sha_file(Path(__file__)) and report.get('sourceHashes')==source_hashes,
            '非作者审查未准确绑定当前恢复工具与最终执行源')
    require(report.get('controls')==controls,
            '非作者审查未准确绑定两份最终控制文件')
    closure_roots=frozen.get('closureRoots')
    require(isinstance(closure_roots,list) and {REG,'方案/30天任务配置.json'}<=set(closure_roots) and
            set(closure_roots)<=set(source_hashes),'须明确完整实际活依赖递归根，至少REG/CFG')
    evidence=frozen.get('evidenceLeaves')
    require(isinstance(evidence,list) and review_rel in evidence,'最终审查须列入不递归历史候选的叶证据')
    for rel in evidence:require(relative(rel)==rel and safe_path(B,rel).is_file(),'证据叶路径不合法或缺失')
    seed=read_json(R6_MANIFEST).get('files',[])
    require(len(seed)==637 and len({x['file'] for x in seed})==637,'旧R6仅复用637文件名单，身份不符')
    names={relative(x['file']) for x in seed}|set(source_hashes)|set(facts)|set(evidence)|{FROZEN.relative_to(B).as_posix()}
    require(not names&{ARCHIVE.relative_to(B).as_posix(),MANIFEST.relative_to(B).as_posix(),RECOVERY_REPORT.relative_to(B).as_posix()},
            '恢复输出不得回入负载')
    # 旧清单只作文件名缺省；一律读取当前B，不读取旧ZIP或旧副本，不使用旧hash替当前。
    for rel in names:require(safe_path(B,rel).is_file(),'当前实际恢复种子缺失：'+rel)
    global BASELINE_AUDIT_LEAVES
    BASELINE_AUDIT_LEAVES=tuple(set(BASELINE_AUDIT_LEAVES)|set(LEGACY_R6_AUDIT_LEAVES)|set(evidence)|{FROZEN.relative_to(B).as_posix()})
    sources,reasons,external=recovery_sources(dict.fromkeys(names),facts,dict.fromkeys(closure_roots),control_overrides=private)
    signatures={rel:dict(sha256=sha_file(p),bytes=p.stat().st_size) for rel,p in sources.items()}
    require(not set(signatures)&{ARCHIVE.relative_to(B).as_posix(),MANIFEST.relative_to(B).as_posix(),RECOVERY_REPORT.relative_to(B).as_posix()},
            '闭包包含自指恢复输出')
    return frozen,facts,private,sources,signatures,reasons,external


READ_ONLY_RUNNER=r'''
import pathlib,runpy,json,sys,os
root=pathlib.Path(sys.argv[1]).resolve();original=pathlib.Path(sys.argv[2]).resolve()
mode=sys.argv[3];reads=set();denied=[]
def audit(event,args):
    if event=='open':
        target=args[0]
        if not isinstance(target,(str,bytes,os.PathLike)):return
        path=pathlib.Path(os.fsdecode(target)).resolve();text=args[1] or '';flags=args[2] or 0
        if (isinstance(text,str) and any(c in text for c in 'wax+')) or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
            denied.append('write:'+str(path));raise PermissionError('恢复验收禁止写文件')
        if path.is_relative_to(original) and not path.is_relative_to(root):
            denied.append('outside:'+str(path));raise PermissionError('恢复验收禁止回读B/其它候选或旧副本')
        if path.is_relative_to(root):reads.add(path.relative_to(root).as_posix())
    elif event in ('os.remove','os.rmdir','os.mkdir','os.rename','os.replace','os.link','os.symlink','os.truncate','os.chmod','os.utime','subprocess.Popen','os.system','socket.connect'):
        denied.append(event);raise PermissionError('恢复验收禁止变更/外发/派生进程')
sys.addaudithook(audit)
if mode=='gate':
    ns=runpy.run_path(str(root/'方案/课堂执行/课堂准入核验R5.py'),run_name='R8_restored_gate_readonly')
    assert pathlib.Path(ns['B']).resolve()==root
    value=ns['inspect_current']()
else:
    ns=runpy.run_path(str(root/'方案/课堂执行/当前任务只读索引R6.py'),run_name='R8_restored_index_readonly')
    assert pathlib.Path(ns['ROOT']).resolve()==root
    value=ns['build'](sys.argv[4],1,'teacher')
assert not denied,denied
print(json.dumps(dict(result=value,readFiles=sorted(reads),deniedOperations=denied,auditHookActive=True),ensure_ascii=False))
'''


def run_readonly(mode,activity=''):
    proc=subprocess.run([sys.executable,'-B','-c',READ_ONLY_RUNNER,str(RESTORE),str(B),mode,activity],
        cwd=RESTORE,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8'),
        capture_output=True,text=True,encoding='utf-8',timeout=180)
    require(proc.returncode==0,'隔离'+mode+'执行失败：'+proc.stderr[-6000:])
    value=json.loads(proc.stdout)
    require(value.get('auditHookActive') is True and value.get('deniedOperations')==[],'隔离I/O审计未生效或发生被拒访问')
    return value


def verify_zip(path,signatures):
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        require(len(infos)==len(signatures) and len({i.filename for i in infos})==len(infos),'ZIP重复或缺项')
        require({i.filename for i in infos}==set(signatures),'ZIP成员集合不一致')
        for info in infos:
            require(not info.is_dir() and relative(info.filename)==info.filename,'ZIP成员路径非规范文件')
            require(((info.external_attr>>16)&0o170000)!=0o120000,'ZIP不得包含符号链接')
            h=hashlib.sha256();size=0
            with z.open(info) as f:
                for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk);size+=len(chunk)
            require(dict(sha256=h.hexdigest(),bytes=size)==signatures[info.filename],'ZIP逐字读回失败：'+info.filename)


def verify_payload(root,signatures):
    files={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    require(files==set(signatures),'恢复副本缺文件或混入其它/缓存文件')
    for rel,row in signatures.items():
        p=safe_path(root,rel)
        require(not p.is_symlink() and p.stat().st_size==row['bytes'] and sha_file(p)==row['sha256'],'恢复副本字节不符：'+rel)


def atomic_write(path,raw):
    temp=path.with_name(path.name+'.R8-writing')
    require(not temp.exists(),'已有待核中间文件：'+str(temp))
    with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    os.replace(temp,path)


def reject_body(value):
    if isinstance(value,list):
        for item in value:reject_body(item)
    elif isinstance(value,dict):
        require(value.get('bodyIncluded') is not True and not set(value)&{'netQuestion','teacherFullAnswer','studentPromptForDelivery','teachingTextForDelivery'},
                '只读索引返回了教学正文')
        for item in value.values():reject_body(item)


def recover():
    frozen,facts,private,sources,signatures,reasons,external=input_contract()
    snapshots={FROZEN:sha_file(FROZEN),BASE:sha_file(BASE),R6_MANIFEST:sha_file(R6_MANIFEST)}
    require(not RESTORE.is_symlink() and not (hasattr(RESTORE,'is_junction') and RESTORE.is_junction()) and
            RESTORE.resolve()==RESTORE.absolute() and RESTORE.resolve().is_relative_to(U.resolve()),'恢复目标越界或为重解析目录')
    # 固定恢复位置若已存在，只接受同一完整字节；不递归删除、不覆盖旧事实或暂缓副本。
    if RESTORE.exists():verify_payload(RESTORE,signatures)
    temp=ARCHIVE.with_name(ARCHIVE.name+'.R8-writing')
    require(not temp.exists(),'已有待核恢复ZIP中间文件')
    with zipfile.ZipFile(temp,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for rel,source in sources.items():
            require(sha_file(source)==signatures[rel]['sha256'],'压缩前当前源漂移：'+rel)
            z.write(source,arcname=rel)
    verify_zip(temp,signatures);os.replace(temp,ARCHIVE);verify_zip(ARCHIVE,signatures)
    manifest=dict(schema='R8-recovery-payload-v1',scope='R6的637文件名+当前冻结源+当前活依赖+12事实；全部取已装B，只有两控制取私有原字节',
        files=[dict(file=rel,**row,identity=reasons.get(rel,[])) for rel,row in signatures.items()],
        sourceHashes=frozen['sourceHashes'],protectedFacts=facts,finalControlSHA256=frozen['controls'],
        externalTextbookDependencies=external,boundaries=['不复制原书库，不证明异地任意设备容灾','报告/清单/ZIP均包外，不自签或互签','12事实只限当前未开课快照，不可覆盖未来课堂事实'])
    if not RESTORE.exists():
        RESTORE.mkdir(parents=True)
        with zipfile.ZipFile(ARCHIVE) as z:
            for rel in signatures:
                dest=safe_path(RESTORE,rel);dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(rel) as src,dest.open('xb') as dst:
                    for chunk in iter(lambda:src.read(1024*1024),b''):dst.write(chunk)
    verify_payload(RESTORE,signatures);verify_facts(RESTORE,facts)
    gate=run_readonly('gate');value=gate['result']
    require(value.get('allowed') is False and value.get('readOnly') is True and value.get('studentFactsWritten')==0 and
        value.get('reasons')==['正式学习尚未开始；不自动建立日期和学习结果'],
        '恢复gate必须静态准备检查全过且只因未开课拒绝；实际='+json.dumps(value,ensure_ascii=False))
    registry=read_json(safe_path(RESTORE,REG));first=min(registry['activities'],key=lambda a:(a['day'],a['order']))
    require(first['activityId']=='TOOL:T02.base:budget' and first['stages'][0]['stageId']=='R5-FIRST:A1#TEACH','当前第一轮不是已审A1，须重新核入口')
    index=run_readonly('index',first['activityId']);located=index['result']
    require(located.get('activityId')==first['activityId'] and located.get('step')==1 and located.get('stage',{}).get('stageId')==first['stages'][0]['stageId'] and
        located.get('formalStarted') is False and located.get('dayIsPlannedOnly') is True and located.get('allowed') is not True,'实际只读索引未正确定位A1或越权')
    reject_body(located)
    verify_payload(RESTORE,signatures);verify_facts(RESTORE,facts);verify_facts(B,facts)
    for rel,source in sources.items():require(sha_file(source)==signatures[rel]['sha256'],'运行期间当前源/私有控制漂移：'+rel)
    for path,digest in snapshots.items():require(sha_file(path)==digest,'运行期间冻结/基线清单漂移')
    require(read_json(safe_path(B,GATE)).get('fullAdmission') is False,'恢复结束前B准入被提前发布')
    # 仅此刻落成功包外证据；两控制仍留私有目录，由独立发布事务消费准确字节。
    atomic_write(MANIFEST,enc(manifest))
    result=dict(schema='R8-actual-recovery-readback-v1',allPassed=True,filesVerified=len(signatures),
        archive=ARCHIVE.relative_to(B).as_posix(),archiveSHA256=sha_file(ARCHIVE),manifest=MANIFEST.relative_to(B).as_posix(),manifestSHA256=sha_file(MANIFEST),
        frozenSourceManifest=FROZEN.relative_to(B).as_posix(),frozenSourceManifestSHA256=snapshots[FROZEN],
        sourceHashes=frozen['sourceHashes'],finalControlSHA256=frozen['controls'],realStudentFactsPreserved=facts,
        restoredGate=gate,restoredReadOnlyIndex=index,staticPreparationPassed=True,formalState=empty_formal(RESTORE),
        temporaryCopy=str(RESTORE),formalStarted=False,studentFactsWritten=False,finalControlsPublishedToB=False,
        preparationAdmissionGrantedByTool=False,oldDeferredCopiesTouched=False,
        nextRequiredAction='主控独立发布事务消费本报告与同哈希私有两控制，先STATE后GATE；本工具不发布。',boundaries=manifest['boundaries'])
    atomic_write(RECOVERY_REPORT,enc(result));return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--recover',action='store_true');args=parser.parse_args()
    try:
        if args.recover:result=recover()
        else:
            frozen,facts,private,sources,signatures,reasons,external=input_contract()
            result=dict(status='只读冻结后恢复预览；未构包/解包/运行/发布',files=len(sources),bytes=sum(x['bytes'] for x in signatures.values()),
                currentInstalledSourcesVerified=True,protectedFacts=facts,finalControlSHA256=frozen['controls'],formalStarted=False,studentFactsWritten=False)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except Exception as exc:
        result=dict(allPassed=False,status='失败关闭；不记恢复通过、不安装或发布',errorType=type(exc).__name__,error=str(exc),formalStarted=None,studentFactsWritten=False)
        if args.recover:atomic_write(U/'R8恢复失败记录.json',enc(result))
        print(json.dumps(result,ensure_ascii=False,indent=2));return 1


if __name__=='__main__':raise SystemExit(main())
