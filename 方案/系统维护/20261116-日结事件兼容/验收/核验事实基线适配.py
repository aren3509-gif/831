"""原11保真项的事实基线对照及原runner模板收紧传递；只读真实根。"""
import importlib.util
import json
import sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
BATCH = Path('方案/系统维护/20261116-日结事件兼容')
def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, ROOT/rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
old = load('方案/系统维护/20261114-第13轮提分/批次1/工具/只读验收.py', 'original_acceptance')
new = load(BATCH/'工具/原验收事实基线适配.py', 'current_fact_acceptance')
runner = load('方案/系统维护/20261114-第13轮提分/工具/一键改稿.py', 'unchanged_runner')
before = old.preservation(old.Reader(ROOT))
after = new.preservation(new.Reader(ROOT))
changed = [k for k in after['checks'] if before['checks'][k] != after['checks'][k]]
assert changed == ['runtimeSnapshotSHA256']
assert before['checks']['runtimeSnapshotSHA256'] is False
assert after['passed'] and len(after['checks']) == 11 and all(after['checks'].values())
old_templates = new._original.TEMPLATES
runner.tighten_templates(new)
text = '这是交付清单，不是解题顺序'
class SyntheticReader:
    def load(self, key):
        if key == 'SYNTHETIC-NOT-REAL-REVIEW':
            return dict(passed=True, nonAuthor=True, errors=[], entries=[], scope='synthetic-test-fixture-only')
        return dict(text=text)
row = dict(file='SYNTHETIC-NOT-STUDENT-FACTS', pointer='/text', text=text, valueSHA256=old.value_sha(text))
scan = new.scan_publication(SyntheticReader(), [row], 'SYNTHETIC-NOT-REAL-REVIEW', None)
assert scan['counts']['套话'] == 1 and not scan['passed']
assert new._original.TEMPLATES == old_templates
print(json.dumps(dict(passed=True, readOnly=True, original=before, adapted=after,
    changedChecks=changed, originalElevenChecksPreserved=True,
    tightenedTemplatePropagation=dict(passed=True, syntheticFixture=True, scan=scan,
                                      originalTemplateGlobalsRestored=True),
    teachingOrRuntimeFactsWritten=False), ensure_ascii=False, indent=2))
