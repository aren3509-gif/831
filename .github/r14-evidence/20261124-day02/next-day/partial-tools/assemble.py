"""Assemble configured day 3-30 inputs from actual evidence and independent reviews.

This author-side script does not sign a review, execute a historical installer,
call the one-click worker, or modify the source checkout. It writes only a new
external overlay plus exact review copies in a separate preparation checkout.
"""
import argparse
import contextlib
import copy
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

spec = importlib.util.spec_from_file_location('r14_preparation_helpers', Path(__file__).with_name('prepare.py'))
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

VERSION = '当前版本.json'
BRIEF = '开课简报基准.json'
INSTALL = '方案/系统维护/20261112-第12轮方法主干/R12装入记录.json'
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--config', type=Path, required=True)
    ap.add_argument('--baseline-dir', type=Path, required=True)
    ap.add_argument('--evidence-dir', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    a.base = h.configure(a.config)
    STAGE, SCOPE = h.STAGE, h.SCOPE
    root, out = a.root.resolve(), a.out.resolve()
    baseline_dir, ev = a.baseline_dir.resolve(), a.evidence_dir.resolve()
    h.need(root.parent == h.TASK_ROOT and root.name.startswith('r14-prepare'), 'Must use a separate preparation checkout')
    h.need(not out.exists() and not out.is_relative_to(root), 'Output must be a new external directory')
    h.check_context(root)
    h.check_protected(root)
    plan = json.loads(a.plan.read_bytes())
    h.need(plan['baseCommit'] == a.base, 'Plan must bind the actual claim commit')
    batch = h.BATCH + '/'
    files = {}
    def put(name, data):
        rel = batch + name
        p = PurePosixPath(rel)
        h.need(p.as_posix() == rel and all(s not in ('.', '..', '.git') for s in p.parts), 'Unsafe new input path')
        raw = data if isinstance(data, bytes) else h.enc(data)
        h.need(rel not in files or files[rel] == raw, 'Conflicting input content: ' + rel)
        files[rel] = raw
        return rel
    def read_current(rel):
        return files.get(rel, (root / rel).read_bytes() if (root / rel).is_file() else None)
    def ref(rel):
        raw = read_current(rel)
        h.need(raw is not None, 'Missing exact source: ' + rel)
        return {'file': rel, 'sha256': h.sha(raw)}
    def supplied(key, name):
        return put(name, Path(plan[key]).read_bytes())
    content_rel = supplied('contentPatch', '完整教稿R12补丁.json')
    review_rel = supplied('contentReview', '完整教稿非作者审单.json')
    numeric_rel = supplied('numericReview', '正式数值审单.json')
    slash_rel = supplied('slashReview', '非除法逐项审查.json')
    supplied('readme', 'README.md')
    review = json.loads(files[review_rel])
    content_sha = h.sha(files[content_rel])
    h.need(review.get('passed') is True and review.get('nonAuthor') is True and review.get('errors') == []
           and (review.get('patchSHA256') == content_sha or content_sha in review.get('reviewedPatchSHA256s', [])),
           'No real independent review bound to the final content patch')
    h.need(isinstance(review.get('reviewer'), str) and review['reviewer'].strip()
           and not review['reviewer'].startswith(h.AUTHOR_ID), 'Preparation author cannot sign this content review')
    for name, source in plan.get('supportFiles', {}).items():
        put(name, Path(source).read_bytes())
    original_term_rel = None
    if plan.get('originalTermReview'):
        original_term_rel = supplied('originalTermReview', '原题原词逐项审查.json')
    baseline_raw = (baseline_dir / '改前回放.json').read_bytes()
    baseline = json.loads(baseline_raw)
    h.need(baseline.get('sourceCommit') == a.base, 'Actual baseline replay is not bound to this commit')
    put('改前回放.json', baseline_raw)
    for name in ('保真核验.json', '引用迁移证明.json', '第一周材料静态核验.json', '装后核验.json'):
        raw = (ev / name).read_bytes()
        doc = json.loads(raw)
        if name == '装后核验.json':
            h.need(doc.get('checks') and all(v.get('passed') is True for v in doc['checks'].values())
                   and doc['checks']['全部材料准入回放']['requests'] == 3546
                   and doc['checks']['全部材料准入回放']['differences'] == {}, 'Actual readback was not fully passing')
        else:
            h.need(doc.get('passed') is True, 'Actual evidence has not passed: ' + name)
        put(name, raw)
    raw_readback = files[batch + '装后核验.json']
    supplemental_rel = supplied('readbackSupplement', '四宽显示与实际取材.json')
    supplemental = json.loads(files[supplemental_rel])
    h.need(supplemental.get('passed') is True and supplemental.get('sourceCommit') == a.base
           and supplemental.get('contentPatchSHA256') == content_sha
           and supplemental.get('overflowOrParseErrors') == 0
           and supplemental.get('renderSourceValuesExactlyEqualActualReadback') is True,
           'Actual display/readback evidence does not bind this final patch')
    rb = json.loads(raw_readback)
    rb['originalReadbackSHA256'] = h.sha(raw_readback)
    rb['scope'] = '原R12隔离准备实际六项回执原样保留，并附实际取材及四宽图文回执；正式采用以原一键独立事务为准。'
    rb['checks']['第' + str(h.DAY) + '天实际取材及四宽图文核验'] = dict(supplemental, evidenceRef=ref(supplemental_rel))
    files[batch + '装后核验.json'] = h.enc(rb)
    week = json.loads(files[batch + '第一周材料静态核验.json'])
    h.need(week['registrySHA256'] == h.sha((root / h.REG).read_bytes()), 'Week1 evidence is stale')
    rows = json.loads((ev / 'publication/published-fields.json').read_bytes())
    # Exact reviewer documents become real files in this isolated preparation
    # checkout solely so the unmodified Reader can bind them to actual values.
    for rel in (numeric_rel, slash_rel, original_term_rel):
        if rel is None:
            continue
        target = root / rel
        h.need(not target.exists() or target.read_bytes() == files[rel], 'Do not overwrite a different existing review')
        h.write(target, files[rel])
    acc = h.loadmod(root, h.ACC, 'r14_actual_review_binding')
    acc.TEMPLATES = tuple(t.rstrip('。；;') for t in acc.TEMPLATES)
    with contextlib.chdir(root):
        rd = acc.Reader(root)
        numeric_result = acc.numeric_review(rd, rows, numeric_rel)
        scan_result = acc.scan_publication(rd, rows, slash_rel, original_term_rel)
        schema_result = acc.compare_results(baseline['results'], baseline['results'],
                                           [m['materialId'] for m in json.loads((root / h.REG).read_bytes())['materials']])
        drift = rd.changed()
    h.write(ev / 'actual-numeric-binding.json', numeric_result)
    h.write(ev / 'actual-publication-scan.json', scan_result)
    h.need(numeric_result['passed'] and scan_result['passed'] and schema_result['passed'] and not drift,
           'Actual scan, numeric review binding, baseline schema, or input stability failed')
    condition_path = root / batch / '条件目录重绑核对.json'
    condition_ops = []
    if condition_path.is_file():
        put('条件目录重绑核对.json', condition_path.read_bytes())
        condition_patch = root / batch / '条件目录绑定补丁.json'
        condition_ops = json.loads(condition_patch.read_bytes())['ops']
        h.need(all(op['op'] == 'set' and op['file'] in (h.REG, h.REGCOPY)
                   and op['pointer'] in ('/R11ConditionalDepthBinding/reportRef', '/R11ConditionalDepthBinding/r12RebindNote')
                   for op in condition_ops), 'Unexpected conditional mechanical patch')
    adopted = {'base': a.base, 'patches': [{'repositoryFile': content_rel,
                                           'sha256': content_sha, 'adopted': True}]}
    put('采用补丁清单.json', adopted)
    put('内容非作者审查汇总.json', {
        'schemaVersion': '831-r12-independent-review-summary-v1',
        'passed': review['passed'], 'nonAuthor': review['nonAuthor'], 'errors': review['errors'],
        'patchReviews': [{'patchSHA256': content_sha, 'passed': review['passed'],
                          'nonAuthor': review['nonAuthor'], 'reviewRef': ref(review_rel)}],
        'sourceSummaryRef': ref(batch + '非作者实审原始汇总.json'),
        'meaning': '仅索引已实际收到的精确非作者内容审单；本装配脚本没有签发独审。机械发布指针另由最终入口技术实审覆盖。'})
    # The parent packages actual intermediate preparation and browser records;
    # byte-preserve that archive, including earlier failures and raw week1 output.
    zip_path = Path(plan['intermediateArchive']).resolve()
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        h.need(names and all('.git' not in PurePosixPath(n).parts and not n.endswith('.py') for n in names),
               'Evidence archive must not contain checkout metadata or executable source')
    put('中间材料.zip', zip_path.read_bytes())
    evidence = {'schemaVersion': '831-r12-maintenance-continuity-v1', 'maintenanceRound': 'R12',
                'executionVersion': json.loads(h.head(root, VERSION))['executionVersion'],
                'passed': all(json.loads(files[batch + p]).get('passed', True) is True for p in
                              ('保真核验.json', '引用迁移证明.json', '第一周材料静态核验.json')),
                'baseCommit': a.base, 'stageName': STAGE,
                'scope': SCOPE + '；本目录是实际隔离准备证据，正式采用另取原一键事务。',
                'evidence': {k: ref(batch + name) for k, name in (
                    ('adoptedPatches', '采用补丁清单.json'), ('independentReviewSummary', '内容非作者审查汇总.json'),
                    ('migration', '引用迁移证明.json'), ('preservation', '保真核验.json'),
                    ('fullReadback', '装后核验.json'), ('week1Materials', '第一周材料静态核验.json'))}}
    put('当前接续证据.json', evidence)
    r12 = h.loadmod(root, h.R12, 'r14_original_exact_format')
    version, version_fmt = r12.fmt_of(h.head(root, VERSION))
    version['maintenanceRound']['actualCheck'] = batch + '装后核验.json'
    version['maintenanceRound']['report'] = batch + 'README.md'
    version_raw = r12.dump(version, version_fmt)
    brief, brief_fmt = r12.fmt_of(h.head(root, BRIEF))
    brief['pending']['digestCovers'][VERSION] = h.sha(version_raw)
    brief_raw = r12.dump(brief, brief_fmt)
    output_files = {rel for rel in h.changes(root) if not rel.startswith(batch)
                    and rel not in (h.GATE, h.BASE, h.REMOVALS)}
    output_files.update((VERSION, BRIEF, INSTALL))
    h.need(not any(rel.lower().endswith('.py') or rel.startswith(('学习记录/', '手机课堂记录/', '教学内容记录/')) for rel in output_files),
           'Forbidden static output')
    pointer_rel = batch + '发布接续指针补丁.json'
    spec_rel = batch + '封签说明.json'
    sources = sorted(set(files) | output_files | {spec_rel, pointer_rel})
    gate = json.loads(h.head(root, h.GATE))
    seal = {'historyKey': h.HISTORY_KEY, 'historyFields': h.HISTORY_FIELDS,
            'addApproved': sources, 'addBase': sources,
            'gateFields': {
                'status': STAGE + '；精确内容独审与隔离准备已通过，正式采用以原一键事务为准。',
                'admissionScope': SCOPE, 'currentIncrementWork': batch + 'README.md',
                'currentFinalActualCheck': batch + '装后核验.json',
                'currentMaintenanceEvidenceRef': ref(batch + '当前接续证据.json'),
                'rootAdoption': {'version': STAGE, 'review': batch + '内容非作者审查汇总.json',
                                 'installation': INSTALL, 'actualCheck': batch + '装后核验.json',
                                 'recovery': None, 'status': '真实隔离实测及精确内容独审；正式原一键回执另取'},
                'currentEvidenceFiles': list(dict.fromkeys(gate.get('currentEvidenceFiles', []) + sources))},
            'contentReview': ref(batch + '内容非作者审查汇总.json')}
    put('封签说明.json', seal)
    final_static = {VERSION: version_raw, BRIEF: brief_raw}
    record, record_fmt = r12.fmt_of(h.head(root, INSTALL))
    h.need(all(s.get('stage') != STAGE for s in record['stages']), 'This installation stage already exists')
    after_rows = {}
    for rel in sources:
        if rel in (INSTALL, pointer_rel):
            continue
        before = h.head(root, rel)
        after = final_static.get(rel, read_current(rel))
        h.need(after is not None, 'Missing actual static after: ' + rel)
        after_rows[rel] = {'before': {'sha256': h.sha(before), 'bytes': len(before)} if before is not None else None,
                           'after': {'sha256': h.sha(after), 'bytes': len(after)}}
    stage = {'stage': STAGE, 'baseCommit': a.base, 'at': rb['at'],
             'note': '实际隔离准备after；原一键会从同一真实E独立重做全部原工具链。未提交、未推主干、未写课堂事实。',
             'patches': [content_rel], 'files': after_rows}
    pointer_ops = condition_ops + [
        {'op': 'set', 'file': VERSION, 'pointer': '/maintenanceRound/actualCheck', 'value': batch + '装后核验.json'},
        {'op': 'set', 'file': VERSION, 'pointer': '/maintenanceRound/report', 'value': batch + 'README.md'},
        {'op': 'set', 'file': BRIEF, 'pointer': '/pending/digestCovers/当前版本.json', 'value': h.sha(version_raw)},
        {'op': 'append', 'file': INSTALL, 'pointer': '/stages', 'value': stage}]
    put('发布接续指针补丁.json', {'ops': pointer_ops})
    tools = {
        'r12': h.R12, 'reference': h.REFCHECK, 'extractor': h.EXTRACTOR,
        'continuity': '方案/课堂执行/核验R12当前接续.py',
        'phone': '手机仓库核验.py', 'sync': '协作同步.py', 'acceptance': h.ACC}
    publish = sorted(output_files | {h.GATE, h.BASE, h.REMOVALS})
    bundle = {'schema': '831-r13-reviewed-edit-bundle-v1', 'baseCommit': a.base, 'actor': 'GPT',
              'tools': {key: ref(rel) for key, rel in tools.items()},
              'patches': [ref(content_rel), ref(pointer_rel)], 'propagate': [],
              'admitSpec': ref(spec_rel), 'baseline': ref(batch + '改前回放.json'),
              'numericReview': ref(numeric_rel), 'slashReview': ref(slash_rel),
              'publishPaths': publish,
              'preconditions': {rel: h.sha(h.head(root, rel)) if h.head(root, rel) is not None else None for rel in publish}}
    if original_term_rel:
        bundle['originalTermReview'] = ref(original_term_rel)
    bundle_rel = put('流水线输入.json', bundle)
    out.mkdir(parents=True, exist_ok=False)
    for rel, raw in files.items():
        h.write(out / rel, raw)
    h.write(out / 'assembly.json', {'assembled': True, 'courseDay': h.DAY, 'baseCommit': a.base,
                                    'bundle': {'file': bundle_rel, 'sha256': h.sha(files[bundle_rel])},
                                    'inputs': [{'file': rel, 'sha256': h.sha(raw)} for rel, raw in sorted(files.items())],
                                    'publishPaths': publish,
                                    'formalInstallPerformed': False, 'nonAuthorApprovalIssued': False,
                                    'next': '在真实E的新检出按原公开工具预演精确包，独立审核最终bundle并提供真实入口签证，然后交同job原一键。'})
    print(json.dumps({'assembled': True, 'inputs': len(files), 'publishPaths': len(publish),
                      'bundleSHA256': h.sha(files[bundle_rel]), 'formalInstallPerformed': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
