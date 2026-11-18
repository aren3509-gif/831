"""Reuse the R13 checks with the current maintenance baseline for the live ledger."""
import hashlib
import importlib.util
from pathlib import Path

ORIGINAL = '方案/系统维护/20261114-第13轮提分/批次1/工具/只读验收.py'
ORIGINAL_SHA256 = 'ab03ca2f66999a25cf5364cf4a41630110852005bcab1709e5274b7b67c6dfa7'
ROOT = Path(__file__).resolve().parents[4]
original_path = ROOT/ORIGINAL
if hashlib.sha256(original_path.read_bytes()).hexdigest() != ORIGINAL_SHA256:
    raise ValueError('原只读验收源码与已审字节不符')
spec = importlib.util.spec_from_file_location('r14_original_readonly_acceptance',original_path)
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)

Reader = original.Reader
protected_spans = original.protected_spans
compare_results = original.compare_results
reference_positions = original.reference_positions
numeric_review = original.numeric_review
TEMPLATES = original.TEMPLATES


def scan_publication(reader, rows, slash_review, original_terms):
    original.TEMPLATES = TEMPLATES
    return original.scan_publication(reader,rows,slash_review,original_terms)


def preservation(reader):
    result = original.preservation(reader)
    checks = result['checks']
    # That snapshot precedes the real classroom. Preserve it as historical evidence,
    # and check this maintenance against the ledger at the exact checked-out commit.
    historical = checks.pop('runtimeSnapshotSHA256')
    before = reader.git_raw(original.RUN)
    if before is None:
        raise ValueError('维护基线提交中缺真实运行账')
    actual = reader.raw(original.RUN)
    checks['runtimeAtMaintenanceBaseline'] = actual == before
    configuration = reader.git_raw(original.CFG)
    checks['configurationAtMaintenanceBaseline'] = (
        configuration is not None and reader.raw(original.CFG) == configuration)
    result['historicalPreparationSnapshot'] = {
        'file':original.SNAPSHOT,
        'runtimeMatchesPreparationTime':historical,
    }
    result['maintenanceBaselineRuntimeSHA256'] = original.sha(before)
    result['passed'] = all(checks.values())
    return result
