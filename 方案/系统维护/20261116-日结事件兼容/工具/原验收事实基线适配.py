"""只适配原保真校验的真实运行快照；原11项判据及旧验收器逐字复用。
旧ZIP不改，新ZIP仅manifest期望SHA；真实封存原账和两可信事务单列普通证据。
原runner的模板收紧仍按原参数传给原scan_publication；不改显示、数值或引用判据。
"""
import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[4]
_ORIGINAL = '方案/系统维护/20261114-第13轮提分/批次1/工具/只读验收.py'
_ORIGINAL_SHA = 'ab03ca2f66999a25cf5364cf4a41630110852005bcab1709e5274b7b67c6dfa7'
_NEW_SNAPSHOT = '方案/系统维护/20261116-日结事件兼容/证据原件/本批真实事实基线.zip'
_NEW_SNAPSHOT_SHA = '4afe4bed9b62d8c62b921fb74b78fe96d6a0cbeb5a2020d48a2eae1f91953ddf'
_EXPECTED_RUNTIME_SHA = '876d71e5072b60b4252147f12b6ba93e2c893987f482a934c3ef3d88c6855848'
assert hashlib.sha256((_ROOT / _ORIGINAL).read_bytes()).hexdigest() == _ORIGINAL_SHA
_spec = importlib.util.spec_from_file_location('unchanged_original_acceptance', _ROOT / _ORIGINAL)
_original = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_original)
for _name, _value in vars(_original).items():
    if not _name.startswith('__'):
        globals()[_name] = _value


def preservation(rd):
    raw = rd.raw(_NEW_SNAPSHOT)
    need(sha(raw) == _NEW_SNAPSHOT_SHA, '本批事实快照不是独审精确版本')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        need(archive.namelist() == ['manifest.json'], '事实凭据不得带系统/恢复payload')
        manifest = json.loads(archive.read('manifest.json'))
    need(manifest['unchangedRuntimeSHA256'] == _EXPECTED_RUNTIME_SHA and
         sha(rd.raw(manifest['runtimeEvidence']['file'])) == _EXPECTED_RUNTIME_SHA,
         '单列原账不是已可信补登封存版本')
    for ref in manifest['trustedTransactionReceipts']:
        need(sha(rd.raw(ref['file'])) == ref['sha256'], '可信事务回执原件已变')
    previous = _original.SNAPSHOT
    try:
        _original.SNAPSHOT = _NEW_SNAPSHOT
        result = _original.preservation(rd)
    finally:
        _original.SNAPSHOT = previous
    result['runtimeSnapshotProvenance'] = dict(
        originalAcceptanceSHA256=_ORIGINAL_SHA, newSnapshot=_NEW_SNAPSHOT,
        snapshotSHA256=_NEW_SNAPSHOT_SHA, trustedRuntimeSHA256=_EXPECTED_RUNTIME_SHA,
        meaning='仅将维护前已真实发生的补登/封存账作为本次静态保真基线；原11项判据完整执行。')
    return result


def scan_publication(rd, rows, slash_rel, original_rel):
    previous = _original.TEMPLATES
    try:
        _original.TEMPLATES = TEMPLATES
        return _original.scan_publication(rd, rows, slash_rel, original_rel)
    finally:
        _original.TEMPLATES = previous
