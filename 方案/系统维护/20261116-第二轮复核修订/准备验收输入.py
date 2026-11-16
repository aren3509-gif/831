"""准备本轮精确候选和原一键输入；默认只写本批候选及新的外置准备树。

capture: 保存静态候选；prepare: 已审候选在隔离树走原工具链并装配overlay；
arm: 主控亲核后，以逐文件CAS把已保存静态候选暂还原到HEAD，并装入overlay，
随后必须运行原一键，不能将arm当作安装成功。运行账、配置和旧工具从不改写。
"""
import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
BATCH = '方案/系统维护/20261116-第二轮复核修订'
OLD = '方案/系统维护/20261116-首周讲课逐段修订'
R12 = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
RUN = '方案/课堂执行/正式课堂运行证据R5.json'
TARGETS = []

PATCH = BATCH + '/候选/01-本批版本指针.json'
CAPTURE = BATCH + '/候选/精确静态候选清单.json'
PLAN = BATCH + '/装配输入清单.json'


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def relative(value):
    need(isinstance(value, str) and value and '\\' not in value, '非法相对路径')
    p = PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix() == value and all(x not in ('.', '..', '.git', '') for x in p.parts), '越界路径')
    return value


def safe(root, rel):
    path = root / relative(rel)
    need(path.resolve().is_relative_to(root.resolve()), '路径逃逸：' + rel)
    for part in (path, *path.parents):
        if part == root:
            break
        need(not part.is_symlink(), '拒绝符号链接：' + rel)
    if path.exists():
        need(path.is_file() and path.stat().st_nlink == 1, '须为独立普通文件：' + rel)
    return path


def atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def enc(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else enc(value))


def git(root, *args):
    return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=root)


def head_bytes(root, path):
    result = subprocess.run(['git', 'show', 'HEAD:' + path], cwd=root, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def loadmod(root, rel, name):
    with contextlib.chdir(root):
        spec = importlib.util.spec_from_file_location(name, root / rel)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def run(root, output, label, *argv):
    proc = subprocess.run([sys.executable, '-I', '-B', *argv], cwd=root, capture_output=True)
    write(output / (label + '.stdout.txt'), proc.stdout)
    write(output / (label + '.stderr.txt'), proc.stderr)
    need(proc.returncode == 0, label + '失败；见外置原始日志')
    return proc.stdout


def json_ops(old, new, file, pointer=''):
    need(type(old) is type(new), 'JSON类型变化须另审：' + file + pointer)
    if isinstance(old, dict):
        need(set(old) <= set(new), '不自动生成删除JSON字段：' + file + pointer)
        result = []
        for key, value in new.items():
            ptr = pointer + '/' + key.replace('~', '~0').replace('/', '~1')
            if key not in old:
                result.append(dict(op='set-new', file=file, pointer=ptr, value=value))
            elif old[key] != value:
                result += json_ops(old[key], value, file, ptr)
        return result
    return [dict(op='set', file=file, pointer=pointer, value=new)]


def capture():
    need((ROOT / '.git').is_dir(), '需在独立Git检出中执行')
    base = git(ROOT, 'rev-parse', 'HEAD').decode().strip()
    targets = []
    ops = []
    for rel in TARGETS:
        p = ROOT / rel
        need(p.is_file() and not p.is_symlink(), '最终候选缺失：' + rel)
        before, after = head_bytes(ROOT, rel), p.read_bytes()
        if before == after:
            continue
        saved = BATCH + '/候选/精确after/' + rel
        write(ROOT / saved, after)
        targets.append(dict(file=rel, beforeSHA256=sha(before) if before is not None else None,
                            afterSHA256=sha(after), candidate=saved))
        if rel.endswith('.json') and before is not None:
            ops += json_ops(json.loads(before), json.loads(after), rel)
        else:
            ops.append(dict(op='write', file=rel, overwrite=True, content=after.decode('utf-8')))
    version = json.loads(head_bytes(ROOT, '当前版本.json'))
    ops.append(dict(op='set', file='当前版本.json', pointer='/maintenanceRound/actualCheck',
                    value=BATCH + '/装后核验.json'))
    write(ROOT / PATCH, dict(scope='第二轮复核维护元数据；真实封存运行账只读保真，不含运行事实改写', ops=ops))
    write(ROOT / CAPTURE, dict(baseCommit=base, runtimeSHA256=sha((ROOT / RUN).read_bytes()),
                               targets=targets, patchSHA256=sha((ROOT / PATCH).read_bytes())))
    print(json.dumps(dict(captured=True, patch=PATCH, targets=len(targets), baseCommit=base,
                          note='须非作者实审补丁后prepare；未改运行账/准入/静态源'), ensure_ascii=False))


def prepare(args):
    output = Path(args.out).resolve()
    need(not output.exists() and not output.is_relative_to(ROOT) and not ROOT.is_relative_to(output), 'out须为新的仓库外目录且不能是仓库祖先')
    capture_doc = json.loads((ROOT / CAPTURE).read_bytes())
    base = capture_doc['baseCommit']
    need(git(ROOT, 'rev-parse', 'HEAD').decode().strip() == base, 'HEAD已变化，须重新capture并实审')
    need(sha((ROOT / RUN).read_bytes()) == capture_doc['runtimeSHA256'], '静态验收前运行事实已变，须重新取实际基线')
    review_rel = args.review
    review = json.loads((ROOT / review_rel).read_bytes())
    need(review.get('passed') is True and review.get('nonAuthor') is True and review.get('errors') == []
         and review.get('patchSHA256') == sha((ROOT / PATCH).read_bytes()), '缺精确本轮非作者签单')
    extras = json.loads(safe(ROOT, args.extra_input).read_bytes()) if args.extra_input else {}
    extra_candidates = []
    for role in ('apply', 'propagate'):
        for row in extras.get(role, []):
            raw = safe(ROOT, row['file']).read_bytes()
            sig = row['reviewRef']
            sigraw = safe(ROOT, sig['file']).read_bytes()
            doc = json.loads(sigraw)
            need(sha(sigraw) == sig['sha256'] and doc.get('passed') is True and
                 doc.get('nonAuthor') is True and doc.get('errors') == [] and
                 (doc.get('patchSHA256') == sha(raw) or sha(raw) in doc.get('reviewedPatchSHA256s', [])),
                 '额外候选缺精确独审：' + row['file'])
            extra_candidates.append(dict(file=row['file'], role=role, reviewRef=sig))
    output.mkdir(parents=True)
    origin, prep = output / 'origin', output / 'prep'
    for target in (origin, prep):
        subprocess.check_call(['git', 'clone', '--quiet', '--no-hardlinks', '--no-checkout', str(ROOT), str(target)])
        git(target, 'checkout', '--quiet', '--detach', base)
    # 已审输入及原始证据预置两个隔离树；静态课堂源仅由原apply写入prep。
    for target in (origin, prep):
        shutil.copytree(ROOT / BATCH, target / BATCH, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    helper = loadmod(origin, R12, 'prep_original_r12_baseline')
    with contextlib.chdir(origin):
        gate = helper.load_gate_module()
        admission, results = helper.replay(gate)
    need(admission['allowed'], '原始实际课堂准入失败')
    baseline = output / 'baseline.json'
    write(baseline, dict(runtimeSHA256=capture_doc['runtimeSHA256'], sourceCommit=base, results=results))
    run(prep, output, '01-apply', R12, 'apply', PATCH)
    for i, row in enumerate(extra_candidates):
        run(prep, output, '01-extra-' + str(i), R12, row['role'], row['file'])
    additional_sources = extras.get('additionalApprovedSources', [])
    patch_targets = {op['file'] for row in extra_candidates if row['role']=='apply'
                     for op in json.loads(safe(prep, row['file']).read_bytes())['ops']}
    for ref in additional_sources:
        rel = relative(ref['file'])
        need(rel in patch_targets or (rel.startswith(BATCH + '/') and rel in extras.get('supportFiles', [])),
             '额外准入来源不属于已审补丁或本批显式证据：' + rel)
        need(rel not in {RUN, '方案/30天任务配置.json', '方案/课堂执行/课堂准入核验R5.py', '授课权.json', '持有端.json', '开课简报基准.json'} and
             not rel.startswith(('学习记录/', '手机课堂记录/')), '额外准入不得改变活记录边界')
        need(sha(safe(prep, rel).read_bytes()) == ref['sha256'], '额外准入来源不是精确已审字节：' + rel)
    run(prep, output, '02-rebind', R12, 'rebind')
    for ref in additional_sources:
        need(sha(safe(prep, ref['file']).read_bytes()) == ref['sha256'], '派生后额外准入来源已变，须重新实审：' + ref['file'])
    temporary_spec = dict(historyKey='R13HistoricalBeforeSecondRoundPrepare20261116', historyFields=[],
                          addApproved=[t['file'] for t in capture_doc['targets']] + [r['file'] for r in additional_sources], addBase=[t['file'] for t in capture_doc['targets']] + [r['file'] for r in additional_sources],
                          gateFields={})
    write(output / 'temporary-prepare-admit.json', temporary_spec)
    removal_before = (prep / '手机删除记录.json').read_bytes()
    run(prep, output, '03-prepare-admit', R12, 'admit', str(output / 'temporary-prepare-admit.json'))
    original_runner = loadmod(prep, '方案/系统维护/20261114-第13轮提分/工具/一键改稿.py', 'prep_original_admit_history')
    transition = original_runner.preserve_admit_history(prep, R12, removal_before)
    write(output / '03-base-transition.json', transition)
    readback = output / 'readback.json'
    run(prep, output, '04-real-verify', R12, 'verify', str(readback), str(baseline))
    rb = json.loads(readback.read_bytes())
    need(all(v.get('passed') is True for v in rb['checks'].values()) and
         rb['checks']['全部材料准入回放'].get('differences') == {}, '静态原工具真实回放未全过/非零差分')
    acceptance_ref = extras['acceptance']
    acceptance_rel = acceptance_ref['file']
    need(sha(safe(prep, acceptance_rel).read_bytes()) == acceptance_ref['sha256'], '事实基线适配器字节不符')
    acceptance_review_ref = extras['acceptanceReview']
    acceptance_review_raw = safe(prep, acceptance_review_ref['file']).read_bytes()
    acceptance_review = json.loads(acceptance_review_raw)
    need(sha(acceptance_review_raw) == acceptance_review_ref['sha256'] and
         acceptance_review.get('passed') is True and acceptance_review.get('nonAuthor') is True and
         acceptance_review.get('errors') == [] and acceptance_review.get('acceptanceSHA256') == acceptance_ref['sha256'],
         '事实基线适配器缺当前精确非作者批准')
    acc = loadmod(prep, acceptance_rel, 'prep_original_acceptance')
    with contextlib.chdir(prep):
        rd = acc.Reader(prep)
        preservation = acc.preservation(rd)
        positions = dict(current=acc.reference_positions(rd, False), head=acc.reference_positions(rd, True))
    write(output / 'preservation.json', preservation)
    write(output / 'reference-positions.json', positions)
    need(preservation['passed'], '原保真检查未通过')
    ref_tool = '方案/系统维护/20261112-第12轮方法主干/工具/引用核对.py'
    write(output / 'ref-current.json', run(prep, output, '05-reference-current', ref_tool))
    write(output / 'ref-head.json', run(prep, output, '05-reference-head', ref_tool, '--head'))
    extractor = '方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py'
    run(prep, output, '06-extract', extractor, '--root', '.', '--out', str(output / 'publication'), '--days', '1:30')
    week_ref = extras['week1StaticReuse']
    week_raw = safe(ROOT, week_ref['file']).read_bytes()
    need(sha(week_raw) == week_ref['sha256'], '首批第一周静态证据已变')
    week = json.loads(week_raw)
    need(week.get('passed') is True and week.get('registrySHA256') == sha((prep / '方案/课堂执行/已审课堂活动登记R5.json').read_bytes()), '未变登记的首周证明不能复用')
    historical = {'方案/课堂执行/正式课堂运行证据R5.json', '831-base-manifest.json', '方案/课堂执行/R5当前升级准入.json'}
    actual_inputs = {rel: digest for rel, digest in week['inputSnapshot']['hashes'].items() if rel not in historical}
    need(all(sha(safe(prep, rel).read_bytes()) == digest for rel, digest in actual_inputs.items()), '首周材料/登记/执行代码已变，不能复用旧静态证明')
    write(output / 'week1/week1-static-result.json', week_raw)
    write(output / 'week1-reuse.json', dict(passed=True, reusedRef=week_ref,
          unchangedTeachingInputs=len(actual_inputs), registrySHA256=week['registrySHA256'],
          historicalRuntimeSHA256=week['runtimeSHA256'], currentRuntimeSHA256=capture_doc['runtimeSHA256'],
          historicalControlKeys=sorted(historical),
          meaning='首批静态材料与负面门实证按相同登记及36个非控制源精确字节复用；原H0运行/封签只保历史，当前H1封存事实另核，不伪造仍未冻结断言。'))
    old_plan = json.loads((ROOT / OLD / '装配输入清单.json').read_bytes())
    plan = dict(schema='831-r13-seal-input-plan-v1', baseCommit=base, batchDir=BATCH,
                stageName='第二轮复核：现场续时与历史核答接续',
                scope='修复现场用户明确继续的真实续时接线、历史A1逐问核答与四份已冻稿现课补核入口，并同步约定、规则、入口、简报第20条及下一起点。静态安装以876d的第1天H1封存原账为准，原clock/pending63快照、登记、教材、分钟及旧签字不动；A1真实补登由安装后另行可信执行。未变数值和第一周材料按精确字节复用，第8天及以后内容不修改',
                historyKey='R13HistoricalBeforeSecondRoundReview20261116', tools=dict(old_plan['tools'], acceptance=extras['acceptance']),
                candidates=[dict(file=PATCH, role='apply', reviewRef=dict(file=review_rel, sha256=sha((ROOT / review_rel).read_bytes())))] + extra_candidates,
                supportFiles=[CAPTURE, BATCH + '/准备验收输入.py'] + [t['candidate'] for t in capture_doc['targets']] + extras.get('supportFiles', []),
                numericReview=extras.get('numericReview', old_plan['numericReview']), slashReview=extras.get('slashReview', old_plan['slashReview']),
                remainingBatches=extras.get('remainingBatches', ['第8—30天内容未在本轮改写', '本轮规则与摘要交Claude复核后才登记复核通过']))
    for target in (origin, prep):
        write(target / PLAN, plan)
    # 使用仓库保存的已审装配器精确源码；不修改原历史文件，不更改其约束。
    source = prep / OLD / '证据原件/封签装配器精确原件.txt'
    assembler = types.ModuleType('original_exact_seal_assembler')
    assembler.__file__ = str(source)
    exec(compile(source.read_text(), str(source), 'exec'), assembler.__dict__)
    argv = ['seal', '--prep', str(prep), '--origin', str(origin), '--base', base,
            '--out', str(output / 'assembled'), '--plan', PLAN, '--baseline', str(baseline),
            '--readback', str(readback), '--preservation', str(output / 'preservation.json'),
            '--ref-current', str(output / 'ref-current.json'), '--ref-head', str(output / 'ref-head.json'),
            '--reference-positions', str(output / 'reference-positions.json'),
            '--published-fields', str(output / 'publication/published-fields.json'),
            '--week1', str(output / 'week1/week1-static-result.json')]
    previous = sys.argv
    try:
        sys.argv = argv
        assembler.main()
    finally:
        sys.argv = previous
    overlay = output / 'assembled/overlay'
    overlay_hashes = {p.relative_to(overlay).as_posix(): sha(p.read_bytes()) for p in overlay.rglob('*') if p.is_file()}
    root_preconditions = {rel: sha((ROOT / rel).read_bytes()) if (ROOT / rel).is_file() else None for rel in overlay_hashes}
    write(output / 'assembled/停放候选清单.json', dict(
        schema='831-reviewed-candidate-parking-v1', baseCommit=base,
        captureSHA256=sha((ROOT / CAPTURE).read_bytes()), prepareScriptSHA256=sha(Path(__file__).read_bytes()),
        overlay=overlay_hashes, rootPreconditions=root_preconditions))
    print(json.dumps(dict(prepared=True, formalRootWritten=False, out=str(output),
                          next='独审assembled/overlay内最终bundle，再由主控arm及原一键实跑'), ensure_ascii=False))


def _arm_locked(args):
    """只做确定性候选停放；原一键失败时候选全文仍在审定补丁和精确after中。"""
    capraw = safe(ROOT, CAPTURE).read_bytes()
    cap = json.loads(capraw)
    gitdir = Path(git(ROOT, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    sentinels = [gitdir / 'index', gitdir / '831-teaching-session']
    sentinel_before = {str(p): sha(p.read_bytes()) if p.is_file() else None for p in sentinels}

    def unchanged_controls():
        need(git(ROOT, 'rev-parse', 'HEAD').decode().strip() == cap['baseCommit'] and
             sha((ROOT / RUN).read_bytes()) == cap['runtimeSHA256'] and
             all((sha(p.read_bytes()) if p.is_file() else None) == sentinel_before[str(p)] for p in sentinels),
             'HEAD、运行账、索引或授课凭据在停放期间变化')
    need(git(ROOT, 'rev-parse', 'HEAD').decode().strip() == cap['baseCommit'], 'HEAD变化，拒绝停放候选')
    need(sha((ROOT / RUN).read_bytes()) == cap['runtimeSHA256'], '运行账变化，拒绝按旧输入准备')
    overlay = Path(args.overlay).resolve()
    need(overlay.is_dir() and not overlay.is_relative_to(ROOT) and not ROOT.is_relative_to(overlay), 'overlay须为外置实审装配目录且不能包含真实根')
    manifest_raw = (overlay.parent / '停放候选清单.json').read_bytes()
    manifest = json.loads(manifest_raw)
    signature = json.loads(safe(ROOT, args.review).read_bytes())
    bundle_raw = safe(overlay, BATCH + '/流水线输入.json').read_bytes()
    need(signature.get('passed') is True and signature.get('nonAuthor') is True and signature.get('errors') == [] and
         signature.get('bundleSHA256') == sha(bundle_raw) and signature.get('armManifestSHA256') == sha(manifest_raw),
         'arm缺最终bundle与完整overlay清单的精确非作者签单')
    need(manifest.get('schema') == '831-reviewed-candidate-parking-v1' and manifest.get('baseCommit') == cap['baseCommit'] and
         manifest.get('captureSHA256') == sha(capraw) and manifest.get('prepareScriptSHA256') == sha(Path(__file__).read_bytes()),
         '停放清单来源失配')
    need({p.relative_to(overlay).as_posix() for p in overlay.rglob('*') if p.is_file()} == set(manifest['overlay']), 'overlay路径集合变化')
    changes = {}
    # 全部CAS和完整字节先核；不调用git reset，不触索引或活记录。
    for row in cap['targets']:
        need(row['file'] in TARGETS and row['candidate'] == BATCH + '/候选/精确after/' + row['file'], '候选清单包含未授权目标')
        need(sha(safe(ROOT, row['file']).read_bytes()) == row['afterSHA256'] and
             sha(safe(ROOT, row['candidate']).read_bytes()) == row['afterSHA256'], '候选被继续编辑，拒绝停放：' + row['file'])
        raw = head_bytes(ROOT, row['file'])
        need((sha(raw) if raw is not None else None) == row['beforeSHA256'], 'HEAD原字节不符')
        changes[row['file']] = (safe(ROOT, row['file']).read_bytes(), raw)
    for rel, expected in manifest['overlay'].items():
        need(rel.startswith(BATCH + '/') or rel == '方案/系统维护/20261112-第12轮方法主干/R12装入记录.json' or
             rel in {OLD + '/数值逐字段审查-v2.json', OLD + '/非除法逐项审查-v2.json'}, 'overlay包含未授权路径：' + rel)
        path = safe(ROOT, rel)
        before = path.read_bytes() if path.is_file() else None
        raw = safe(overlay, rel).read_bytes()
        need(sha(raw) == expected and (sha(before) if before is not None else None) == manifest['rootPreconditions'][rel], 'overlay或真实根前置已变化：' + rel)
        need(rel not in changes, 'overlay与候选停放路径冲突')
        changes[rel] = (before, raw)
    journal = []
    try:
        unchanged_controls()
        for rel, (before, raw) in changes.items():
            path = safe(ROOT, rel)
            need((path.read_bytes() if path.is_file() else None) == before, '写入前CAS失败：' + rel)
            journal.append(rel)
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, raw)
        unchanged_controls()
    except BaseException:
        conflicts = []
        for rel in reversed(journal):
            try:
                path = safe(ROOT, rel)
                before, raw = changes[rel]
                if (path.read_bytes() if path.is_file() else None) != raw:
                    conflicts.append(rel)
                    continue
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic(path, before)
            except (OSError, ValueError):
                conflicts.append(rel)
        write(overlay.parent / '停放失败回滚.json', dict(passed=not conflicts, conflictsPreserved=conflicts))
        raise
    print(json.dumps(dict(armed=True, installed=False, next='运行原一键；不得把armed当已安装'), ensure_ascii=False))


def arm(args):
    gitdir = Path(git(ROOT, 'rev-parse', '--absolute-git-dir').decode().strip()).resolve()
    with (gitdir / 'r13-oneclick.lock').open('a+b') as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _arm_locked(args)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='action', required=True)
    sub.add_parser('capture')
    prep = sub.add_parser('prepare')
    prep.add_argument('--out', required=True)
    prep.add_argument('--review', required=True)
    prep.add_argument('--extra-input')
    ar = sub.add_parser('arm')
    ar.add_argument('--overlay', required=True)
    ar.add_argument('--review', required=True)
    args = ap.parse_args()
    {'capture': capture, 'prepare': lambda: prepare(args), 'arm': lambda: arm(args)}[args.action]()


if __name__ == '__main__':
    main()
