"""Read-only *real installed R5* negative probe for a complete local 831 checkout.

Never runs the original checkout's teaching transactions. This module copies the
checkout to a disposable directory, loads the actual R5 module *from that copy*
(including its normal installed wrappers), and checks fail-closed conditions.

This tool is NOT a TrustedPort implementation and cannot publish anything.
It never sets formal authorization or writes student facts even in its clone.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

R5 = Path('方案/课堂执行/课堂准入核验R5.py')
REG = Path('方案/课堂执行/已审课堂活动登记R5.json')
RUN = Path('方案/课堂执行/正式课堂运行证据R5.json')
GATE = Path('方案/课堂执行/R5当前升级准入.json')
VERSION = Path('当前版本.json')
AUTHORITY = Path('授课权.json')
CONTROLS = (R5, REG, RUN, GATE, VERSION, AUTHORITY)


class ProbeFailure(RuntimeError):
    pass


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ProbeFailure('JSON_NOT_OBJECT')
    return value


def validate_source_checkout(root: Path) -> None:
    if not root.is_dir() or any(not (root / p).is_file() for p in CONTROLS):
        raise ProbeFailure('INCOMPLETE_831_CHECKOUT')
    # Never traverse symlinks in the sensitive control tree or allow a symlinked root.
    if root.is_symlink() or any((root / p).is_symlink() for p in CONTROLS):
        raise ProbeFailure('SYMLINKED_CONTROL_NOT_ALLOWED')


def copy_to_isolation(source: Path, destination: Path) -> None:
    # Copy all approved sources; omitting files could change real R5 inspection.
    # Git internals and bytecode caches are not source inputs.
    shutil.copytree(source, destination, symlinks=True,
                    ignore=shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '*.pyo'))
    # No symlink is permitted in the copy: no module/source should escape it.
    if any(p.is_symlink() for p in destination.rglob('*')):
        raise ProbeFailure('SOURCE_CONTAINS_SYMLINK')


def load_installed_r5(isolated_root: Path) -> Any:
    module_path = isolated_root / R5
    spec = importlib.util.spec_from_file_location('r5_isolated_readonly_probe', module_path)
    if spec is None or spec.loader is None:
        raise ProbeFailure('R5_MODULE_LOAD_SPEC_FAILED')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(module.B).resolve() != isolated_root.resolve():
        raise ProbeFailure('R5_ROOT_NOT_ISOLATED')
    for name in ('inspect_current', 'check_request'):
        if not callable(getattr(module, name, None)):
            raise ProbeFailure('INSTALLED_R5_API_MISSING:' + name)
    # R5 source has several wrappers installed at import time. Verify the last
    # known set of wrapper modules was installed, rather than the naked R5 API.
    required = ('_r8_queue_wiring', '_r10_grouped_guard', '_r10_actual_time_module',
                '_r11_depth_module', '_r11_day_close_module', '_r11_conditional_module')
    if any(not hasattr(module, name) for name in required):
        raise ProbeFailure('R5_INSTALLED_WRAPPER_CHAIN_INCOMPLETE')
    return module


def pick_registered_student_material(registry: dict, current_day: Any) -> dict:
    days = {a.get('activityId'): a.get('day') for a in registry.get('activities', [])}
    for m in registry.get('materials', []):
        if m.get('audience') == 'student' and days.get(m.get('activityId')) == current_day:
            if all(m.get(k) for k in ('materialId', 'stageId', 'activityId')):
                return m
    raise ProbeFailure('NO_CURRENT_DAY_REGISTERED_STUDENT_MATERIAL')


def denial_from_actual_check(mod: Any, registry: dict, runtime: dict, request: dict,
                             expected_marker: str) -> dict:
    errors = mod.check_request(registry, runtime, request)
    if not isinstance(errors, list):
        raise ProbeFailure('R5_CHECK_REQUEST_INVALID_RETURN')
    matched = [str(e) for e in errors if expected_marker in str(e)]
    if not matched:
        raise ProbeFailure('REAL_R5_NEGATIVE_NOT_PROVED:' + expected_marker)
    # Report only test names/markers, not student draft or protected materials.
    return {'passed': True, 'denialMarker': expected_marker, 'errorCount': len(errors)}


def run_isolated_probe(source_root: Path) -> dict:
    source_root = Path(source_root).expanduser().resolve(strict=True)
    validate_source_checkout(source_root)
    initial = {str(p): digest(source_root / p) for p in CONTROLS}
    with tempfile.TemporaryDirectory(prefix='831-r5-negative-readonly-') as working:
        isolated = Path(working) / '831'
        copy_to_isolation(source_root, isolated)
        mod = load_installed_r5(isolated)
        runtime = load_json(isolated / RUN)
        registry = load_json(isolated / REG)
        gate = load_json(isolated / GATE)

        # Real read-only installed entrypoint. Its current answer may be allow or
        # deny: no permission is manufactured for a positive case.
        inspection = mod.inspect_current()
        if not isinstance(inspection, dict) or not isinstance(inspection.get('allowed'), bool):
            raise ProbeFailure('REAL_R5_INSPECT_INVALID_RESULT')
        if inspection.get('readOnly') is not True or inspection.get('studentFactsWritten') != 0:
            raise ProbeFailure('REAL_R5_INSPECT_NOT_READ_ONLY')
        material = pick_registered_student_material(registry, runtime.get('day'))
        request = dict(action='release', audience='student',
                       activityId=material['activityId'], stageId=material['stageId'],
                       materialId=material['materialId'])
        # All modifications below are in-memory and never grant teaching rights.
        invalid_auth_runtime = copy.deepcopy(runtime)
        invalid_auth_runtime['authorization'] = {}
        invalid_auth_runtime['upgradeFullyAdmitted'] = True
        missing_auth = denial_from_actual_check(mod, registry, invalid_auth_runtime, request,
                                                '缺升级后用户明确正式开课授权')

        missing_start_runtime = copy.deepcopy(runtime)
        missing_start_runtime['formalStarted'] = False
        missing_start_runtime['upgradeFullyAdmitted'] = True
        missing_start = denial_from_actual_check(mod, registry, missing_start_runtime, request,
                                                 '正式课程未启动')

        invalid_material = dict(request, materialId='__831_PROBE_UNREGISTERED_MATERIAL__')
        missing_material = denial_from_actual_check(mod, registry, runtime, invalid_material,
                                                    '材料未登记')

        approved = gate.get('approvedSourceHashes', {})
        tamper_rel = 'AGENTS.md'
        if tamper_rel not in approved or not (isolated / tamper_rel).is_file():
            raise ProbeFailure('APPROVED_SOURCE_FIXTURE_UNAVAILABLE')
        tampered = isolated / tamper_rel
        before = tampered.read_bytes()
        try:
            tampered.write_bytes(before + b'\n# 831-PROBE-TEMPORARY-TAMPER\n')
            corrupt = mod.inspect_current()
            if corrupt.get('allowed') is not False or not any(
                    '来源不存在或已改变' in str(e) for e in corrupt.get('reasons', [])):
                raise ProbeFailure('REAL_R5_SOURCE_HASH_NOT_REJECTED')
        finally:
            tampered.write_bytes(before)
        # The temp-copy source was restored; original checkout remained untouched.
        if digest(isolated / tamper_rel) != approved[tamper_rel]:
            raise ProbeFailure('TEMP_SOURCE_RESTORE_FAILED')

        result = dict(
            probe='831-real-installed-R5-read-only-negative-v1',
            status='PASS',
            isolatedClone=True,
            actualInstalledR5Loaded=True,
            sourceChecksumVerified=True,
            actualInspectionAllowed=inspection['allowed'],
            actualInspectionReasonCount=len(inspection.get('reasons', [])),
            runtimeFormalStarted=runtime.get('formalStarted'),
            runtimeDay=runtime.get('day'),
            checks=dict(noAuthorization=missing_auth,
                        noFormalStart=missing_start,
                        missingMaterial=missing_material,
                        approvedSourceTamper=dict(passed=True,
                                                  denialMarker='来源不存在或已改变')),
            positiveTeachingCaseExecuted=False,
            actualMessageSent=False,
            learningRecordUpdated=False,
        )
    final = {str(p): digest(source_root / p) for p in CONTROLS}
    if final != initial:
        raise ProbeFailure('SOURCE_CONTROLS_CHANGED_DURING_PROBE')
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description='831 isolated, read-only real R5 negative probe')
    parser.add_argument('--repo-root', required=True, type=Path,
                        help='full local checkout of 831; only a copied temp tree is imported')
    args = parser.parse_args()
    try:
        result = run_isolated_probe(args.repo_root)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except Exception as exc:
        # Do not leak draft contents or sensitive runtime in exception output.
        print(json.dumps(dict(probe='831-real-installed-R5-read-only-negative-v1',
                              status='BLOCKED', code=type(exc).__name__,
                              reason=str(exc) if isinstance(exc, ProbeFailure) else 'ISOLATED_R5_EXCEPTION',
                              actualMessageSent=False, learningRecordUpdated=False),
                         ensure_ascii=False, sort_keys=True))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())