"""Harness tests: fake R5 fixtures only. NOT actual repo-R5 execution.

The real-code test is `python r5_readonly_probe.py --repo-root <full checkout>`.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from r5_readonly_probe import (AUTHORITY, GATE, R5, REG, RUN, VERSION,
                               ProbeFailure, run_isolated_probe,
                               validate_source_checkout, pick_registered_student_material)

# Code executes *only* in the temp directory created by each unit test.
STUB = r'''from pathlib import Path
import hashlib
import json
B=Path(__file__).resolve().parents[2]
_r8_queue_wiring=_r10_grouped_guard=_r10_actual_time_module=1
_r11_depth_module=_r11_day_close_module=_r11_conditional_module=1

def inspect_current():
    src=(B/'AGENTS.md').read_bytes()
    expected=json.loads((B/'方案/课堂执行/R5当前升级准入.json').read_text())['approvedSourceHashes']['AGENTS.md']
    errors=[] if hashlib.sha256(src).hexdigest()==expected else ['来源不存在或已改变：AGENTS.md']
    return dict(allowed=not errors,reasons=errors,readOnly=True,studentFactsWritten=0)

def check_request(registry,runtime,request):
    errors=[]
    if not (runtime.get('authorization',{}).get('explicitFormalStart') and
            runtime.get('authorization',{}).get('sourceUserMessage') and
            runtime.get('authorization',{}).get('grantedAfterUpgrade')):
        errors.append('缺升级后用户明确正式开课授权')
    if runtime.get('formalStarted') is not True:
        errors.append('正式课程未启动')
    if request.get('materialId') not in [x['materialId'] for x in registry.get('materials',[])]:
        errors.append('材料未登记，不能临时改发未审稿')
    return errors
'''


class ReadOnlyProbeHarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='831-probe-harness-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'checkout'
        for p in (R5, REG, RUN, GATE, VERSION, AUTHORITY, Path('AGENTS.md')):
            (self.root / p).parent.mkdir(parents=True, exist_ok=True)
        (self.root / R5).write_text(STUB, encoding='utf-8')
        (self.root / REG).write_text(json.dumps({
            'activities': [{'activityId': 'D1-A', 'day': 1}],
            'materials': [{'activityId': 'D1-A', 'stageId': 'D1-S',
                           'materialId': 'D1-M', 'audience': 'student'}],
        }), encoding='utf-8')
        (self.root / RUN).write_text(json.dumps({
            'formalStarted': True, 'day': 1,
            'authorization': {'explicitFormalStart': True,
                              'sourceUserMessage': 'test-only',
                              'grantedAfterUpgrade': True},
        }), encoding='utf-8')
        (self.root / Path('AGENTS.md')).write_text('fake fixture; no real lessons\n',encoding='utf-8')
        h = hashlib.sha256((self.root / 'AGENTS.md').read_bytes()).hexdigest()
        (self.root / GATE).write_text(json.dumps({'approvedSourceHashes': {'AGENTS.md': h}}),
                                     encoding='utf-8')
        (self.root / VERSION).write_text('{}', encoding='utf-8')
        (self.root / AUTHORITY).write_text('{}', encoding='utf-8')

    def test_harness_passes_four_fail_closed_assertions_on_stub(self):
        result = run_isolated_probe(self.root)
        self.assertEqual(result['status'], 'PASS')
        self.assertTrue(all(x['passed'] for x in result['checks'].values()))
        self.assertFalse(result['actualMessageSent'])
        self.assertFalse(result['learningRecordUpdated'])
        self.assertFalse(result['positiveTeachingCaseExecuted'])

    def test_real_source_checkout_controls_remain_exact(self):
        before = {str(p): (self.root / p).read_bytes()
                  for p in (R5, REG, RUN, GATE, VERSION, AUTHORITY)}
        run_isolated_probe(self.root)
        self.assertEqual(before, {str(p): (self.root / p).read_bytes()
                                  for p in (R5, REG, RUN, GATE, VERSION, AUTHORITY)})
        self.assertNotIn('831-PROBE-TEMPORARY-TAMPER', (self.root / 'AGENTS.md').read_text())

    def test_incomplete_checkout_refused(self):
        (self.root / GATE).unlink()
        with self.assertRaisesRegex(ProbeFailure, 'INCOMPLETE_831_CHECKOUT'):
            validate_source_checkout(self.root)

    def test_no_current_day_registered_material_refused(self):
        with self.assertRaisesRegex(ProbeFailure, 'NO_CURRENT_DAY'):
            pick_registered_student_material({'activities':[], 'materials':[]}, 1)

    def test_missing_authorization_check_is_detected(self):
        path=self.root/R5
        content=path.read_text(encoding='utf-8')
        path.write_text(content.replace("errors.append('缺升级后用户明确正式开课授权')",
                                        "errors.append('BROKEN_UNAUTHORIZED_IS_ALLOWED')"), encoding='utf-8')
        with self.assertRaisesRegex(ProbeFailure, 'REAL_R5_NEGATIVE_NOT_PROVED'):
            run_isolated_probe(self.root)

    def test_missing_source_hash_check_is_detected(self):
        p=self.root/R5
        body=p.read_text(encoding='utf-8')
        p.write_text(body.replace("errors=[] if hashlib.sha256(src).hexdigest()==expected else ['来源不存在或已改变：AGENTS.md']",
                                  "errors=[]"), encoding='utf-8')
        with self.assertRaisesRegex(ProbeFailure, 'REAL_R5_SOURCE_HASH_NOT_REJECTED'):
            run_isolated_probe(self.root)

    def test_symlinked_sensitive_control_is_refused(self):
        other = self.root / 'replacement.json'
        other.write_text('{}',encoding='utf-8')
        (self.root / GATE).unlink()
        (self.root / GATE).symlink_to(other)
        with self.assertRaisesRegex(ProbeFailure, 'SYMLINKED_CONTROL'):
            validate_source_checkout(self.root)


if __name__ == '__main__':
    unittest.main()