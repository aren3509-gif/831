"""Rehearse an exact reviewed-input package using original public maintenance commands.

This is an external author-side preparation check. It never calls the one-click
worker, run_chain, auth functions, or any publication path, and has no credential.
"""
import argparse
import contextlib
import importlib.util
import json
from pathlib import Path
import subprocess

spec = importlib.util.spec_from_file_location('r14_package_helpers', Path(__file__).with_name('prepare.py'))
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', type=Path, required=True)
    ap.add_argument('--origin', type=Path, required=True)
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--overlay', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    base = h.configure(a.config)
    origin, root, overlay, out = (getattr(a, k).resolve() for k in ('origin', 'root', 'overlay', 'out'))
    h.need(root.parent == h.TASK_ROOT and root.name.startswith('r14-prepare') and not root.exists(), 'New separate preparation checkout required')
    h.need(not out.exists() and not out.is_relative_to(root), 'New external evidence directory required')
    manifest = json.loads((overlay / 'assembly.json').read_bytes())
    h.need(manifest['assembled'] is True and manifest['formalInstallPerformed'] is False, 'Not an isolated preparation package')
    h.need(manifest['baseCommit'] == base and manifest.get('courseDay') == h.DAY,
           'Package is not bound to this exact actual E and course day')
    subprocess.run(['git', 'clone', '--no-hardlinks', '--quiet', str(origin), str(root)], check=True)
    h.check_context(root)
    h.need(not h.changes(root) and not (root / '.git/831-teaching-session').exists(), 'Preparation must start clean with no teaching credential')
    out.mkdir(parents=True)
    inputs = {item['file']: item['sha256'] for item in manifest['inputs']}
    for rel, digest in inputs.items():
        h.need(rel.startswith(h.BATCH + '/') and not (root / rel).exists(), 'Inputs must be entirely new evidence for this course day')
        raw = (overlay / rel).read_bytes()
        h.need(h.sha(raw) == digest, 'Input changed: ' + rel)
        h.write(root / rel, raw)
    bundle = json.loads((root / manifest['bundle']['file']).read_bytes())
    h.need(h.sha((root / manifest['bundle']['file']).read_bytes()) == manifest['bundle']['sha256'], 'Bundle changed')
    h.need(bundle['baseCommit'] == manifest['baseCommit'] and bundle['schema'] == '831-r13-reviewed-edit-bundle-v1', 'Wrong bundle schema/base')
    for rel, digest in bundle['preconditions'].items():
        raw = h.head(root, rel)
        h.need((h.sha(raw) if raw is not None else None) == digest, 'Exact base precondition changed: ' + rel)
    immutable = dict(inputs)
    refs = list(bundle['tools'].values()) + bundle['patches'] + bundle.get('propagate', [])
    refs += [bundle[key] for key in ('admitSpec', 'baseline', 'numericReview', 'slashReview')]
    if bundle.get('originalTermReview'):
        refs.append(bundle['originalTermReview'])
    for ref in refs:
        h.need(h.sha((root / ref['file']).read_bytes()) == ref['sha256'], 'Exact input/tool reference changed: ' + ref['file'])
        immutable[ref['file']] = ref['sha256']
    acc = h.loadmod(root, h.ACC, 'r14_package_original_acceptance')
    old_protected = {rel: acc.protected_spans((root / rel).read_bytes())
                     for rel in bundle['publishPaths'] if rel.endswith('.json') and (root / rel).exists()}
    frozen = {u['sourceRef']['file'] for u in json.loads((root / h.CONFIG).read_bytes())['R5NecessaryUnits']}
    def checkpoint():
        h.check_protected(root)
        for rel, digest in immutable.items():
            h.need(h.sha((root / rel).read_bytes()) == digest, 'Immutable input/tool changed: ' + rel)
        extra = set(h.changes(root)) - set(inputs) - set(bundle['publishPaths'])
        h.need(not extra, 'Unlisted output change: ' + ', '.join(sorted(extra)))
        for rel in frozen:
            h.need((root / rel).read_bytes() == h.head(root, rel), 'Frozen source changed: ' + rel)
        for rel, old_spans in old_protected.items():
            current = acc.protected_spans((root / rel).read_bytes())
            h.need(all(pointer in current and current[pointer] == value for pointer, value in old_spans.items()),
                   'Original protected historical/signature bytes changed: ' + rel)
    for i, ref in enumerate(bundle['patches'], 1):
        h.run(root, out, f'01-apply-{i}', h.R12, 'apply', ref['file'])
        checkpoint()
    for i, ref in enumerate(bundle.get('propagate', []), 1):
        h.run(root, out, f'02-propagate-{i}', h.R12, 'propagate', ref['file'])
        checkpoint()
    h.run(root, out, '03-rebind', h.R12, 'rebind')
    checkpoint()
    h.preserve_admit(root, out, root / bundle['admitSpec']['file'], '04-admit')
    checkpoint()
    readback = out / '05-actual-readback.json'
    h.run(root, out, '05-verify', h.R12, 'verify', str(readback), bundle['baseline']['file'])
    rb = json.loads(readback.read_bytes())
    acc.TEMPLATES = tuple(dict.fromkeys(t.rstrip('。；;') for t in acc.TEMPLATES))
    baseline = json.loads((root / bundle['baseline']['file']).read_bytes())['results']
    registry = json.loads((root / h.REG).read_bytes())
    schema = acc.compare_results(baseline, baseline, [m['materialId'] for m in registry['materials']])
    replay = rb['checks']['全部材料准入回放']
    h.need(schema['passed'] and replay.get('requests') == 3546 and replay.get('differences') == {}
           and all(v.get('passed') is True for v in rb['checks'].values()), 'Original exact package verify failed')
    rows = h.extract(root, out, '06-publication')
    with contextlib.chdir(root):
        rd = acc.Reader(root)
        scan = acc.scan_publication(rd, rows, bundle['slashReview']['file'], bundle.get('originalTermReview', {}).get('file'))
        h.write(out / '06-display.json', scan)
        numeric = acc.numeric_review(rd, rows, bundle['numericReview']['file'])
        h.write(out / '06-numerics.json', numeric)
        h.need(scan['passed'] and numeric['passed'], 'Actual complete-package review binding or publication scan failed')
        current = acc.reference_positions(rd, False)
        previous = acc.reference_positions(rd, True)
        preservation = acc.preservation(rd)
        h.write(out / '08-preservation.json', preservation)
        h.need(preservation['passed'] and not rd.changed(), 'Original complete-package preservation failed')
    actual_command = json.loads(h.run(root, out, '07-reference-current', h.REFCHECK).stdout)
    old_command = json.loads(h.run(root, out, '07-reference-head', h.REFCHECK, '--head').stdout)
    encode = lambda obj: json.dumps(obj, ensure_ascii=False, sort_keys=True)
    old_positions = {encode(row) for row in previous}
    added = [row for row in current if encode(row) not in old_positions]
    references = {'passed': actual_command['mismatchedRefs'] == len(current) <= len(previous) == old_command['mismatchedRefs'] and not added,
                  'headCount': len(previous), 'currentCount': len(current), 'newPositions': added}
    h.write(out / '07-references.json', references)
    h.need(references['passed'], 'Reference mismatch regression in exact package')
    continuity = json.loads(h.run(root, out, '08-continuity', bundle['tools']['continuity']['file']).stdout)
    h.need(continuity.get('passed') is True, 'Original exact-package continuity failed')
    checkpoint()
    with contextlib.chdir(root):
        h.need(not rd.changed(), 'Read-only input drift')
    changed_outputs = [rel for rel in h.changes(root) if rel not in inputs]
    result = {'passed': True, 'kind': 'isolated-exact-inputs-original-public-tools-rehearsal', 'courseDay': h.DAY,
              'baseCommit': manifest['baseCommit'], 'bundleSHA256': manifest['bundle']['sha256'],
              'actualReplayRequests': replay['requests'], 'replayDifferences': replay['differences'],
              'publishedFields': len(rows), 'numericReviewPassed': numeric['passed'], 'publicationScanPassed': scan['passed'],
              'continuityPassed': continuity['passed'], 'preservationPassed': preservation['passed'],
              'inputsPreserved': len(inputs), 'changedPublishPaths': changed_outputs,
              'teachingCredentialPresent': False, 'formalOneClickExecuted': False,
              'remotePublicationPerformed': False,
              'outputs': {rel: h.sha((root / rel).read_bytes()) for rel in changed_outputs}}
    h.write(out / 'exact-package-rehearsal.json', result)
    print(json.dumps({key: result[key] for key in ('passed', 'baseCommit', 'bundleSHA256', 'actualReplayRequests',
                     'publishedFields', 'inputsPreserved', 'formalOneClickExecuted')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
