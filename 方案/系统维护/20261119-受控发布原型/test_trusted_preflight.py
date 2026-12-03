"""Tests using a synthetic Git checkout and FAKE R5: NOT real 831 approval."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import unittest

from release_adapter import ReleaseDenied, ReleaseRequest
from trusted_source import SourceBinding, ReviewedGitSource, read_exact_json_string, safe_path
from trusted_r5_preflight import InstalledR5Preflight, R5_SCRIPT, RUNTIME, GATE, VERSION, REGISTRY


def run(*cmd: str, cwd: Path) -> str:
    return subprocess.run(list(cmd), cwd=cwd, capture_output=True,
                          text=True, check=True).stdout.strip()


class SyntheticCheckout(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix='831-test-fixture-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        run('git', 'init', '-q', cwd=self.root)
        run('git', 'config', 'user.name', '831 synthetic test', cwd=self.root)
        run('git', 'config', 'user.email', 'synthetic@example.invalid', cwd=self.root)
        self.data_path = '资料/教学备课/测试正文.json'
        self.exact = '仅用于单元测试的课程正文，不是831真实教学内容。'.encode('utf-8')
        self.source_data = json.dumps({'rounds': [{'teacherText': self.exact.decode('utf-8'),
                                                   'teacherTextDuplicate': self.exact.decode('utf-8'),
                                                   'teacherOnly': '不能发的私注'}]},
                                      ensure_ascii=False).encode('utf-8')
        self.write(self.data_path, self.source_data)
        gate = {'fullAdmission': True, 'approvedSourceHashes': {
            self.data_path: sha256(self.source_data).hexdigest(),
        }}
        self.write(GATE, json.dumps(gate).encode('utf-8'))
        self.write(RUNTIME, json.dumps({'formalStarted': True, 'day': 1,
                                        'authorization': {'explicitFormalStart': True, 'grantedAfterUpgrade': True,
                                                          'sourceUserMessage': 'synthetic-only'},
                                        'occupiedClock': {'closed': False}}).encode())
        self.write('授课权.json',json.dumps({'holder':'SyntheticTeacher','since':'synthetic-only'}).encode())
        self.write(VERSION, b'{}')
        self.write(REGISTRY, b'{}')
        self.write(R5_SCRIPT, b'''import argparse, json
p = argparse.ArgumentParser()
p.add_argument('--request'); args = p.parse_args()
r = json.load(open(args.request, encoding='utf-8'))
print(json.dumps({'allowed':r.get('materialId')=='m' and r.get('action')=='release',
 'reasons':[] if r.get('materialId')=='m' else ['fake denial'],
 'readOnly':True,'studentFactsWritten':0}))
''')
        run('git', 'add', '.', cwd=self.root)
        run('git', 'commit', '-qm', 'mock fixed source', cwd=self.root)
        self.commit = run('git', 'rev-parse', 'HEAD', cwd=self.root)
        self.req = ReleaseRequest('attempt-1', 'a', 's', 'm', 'student', self.exact, 'draft-user')
        self.binding = SourceBinding('a', 's', 'm', 'student', self.data_path,
                                     '/rounds/0/teacherText', sha256(self.source_data).hexdigest())

    def write(self, name: str, value: bytes):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)

    def checked(self, request=None, binding=None):
        return ReviewedGitSource(self.root, self.commit, binding or self.binding).extract(request or self.req)

    def denied(self, code: str, fn):
        with self.assertRaises(ReleaseDenied) as observed:
            fn()
        self.assertEqual(observed.exception.code, code)

    def test_source_exact_valid(self):
        self.assertEqual(self.checked(), self.exact)

    def test_source_modified_rejected(self):
        self.write(self.data_path, self.source_data + b' ')
        self.denied('APPROVED_SOURCE_HASH_MISMATCH', self.checked)

    def test_current_gate_hash_mismatch_rejected(self):
        gate = json.loads((self.root / GATE).read_text())
        gate['approvedSourceHashes'][self.data_path] = 'f' * 64
        self.write(GATE, json.dumps(gate).encode('utf-8'))
        self.denied('APPROVED_SOURCE_HASH_MISMATCH', self.checked)

    def test_reviewed_file_digest_mismatch_rejected(self):
        b = replace(self.binding, reviewed_file_sha256='e' * 64)
        self.denied('APPROVED_SOURCE_HASH_MISMATCH', lambda: self.checked(binding=b))

    def test_unapproved_file_rejected(self):
        self.write('资料/教学备课/other.json', self.source_data)
        b = replace(self.binding, relative_path='资料/教学备课/other.json')
        self.denied('SOURCE_NOT_IN_CURRENT_R5_APPROVAL', lambda: self.checked(binding=b))

    def test_wrong_material_rejected(self):
        r = replace(self.req, material_id='other')
        self.denied('SOURCE_BINDING_NOT_FOR_REQUEST', lambda: self.checked(request=r))

    def test_edited_draft_rejected(self):
        r = replace(self.req, payload=self.exact+b'!')
        self.denied('ACTUAL_STUDENT_TEXT_MISMATCH', lambda: self.checked(request=r))

    def test_invalid_pointer_rejected(self):
        b = replace(self.binding, json_pointer='/rounds/0/teacherOnly')
        self.denied('ACTUAL_STUDENT_TEXT_MISMATCH', lambda: self.checked(binding=b))
        b = replace(self.binding, json_pointer='/rounds/0')
        self.denied('SOURCE_POINTER_NOT_STRING', lambda: self.checked(binding=b))
        b = replace(self.binding, json_pointer='/missing')
        self.denied('SOURCE_POINTER_NOT_RESOLVED', lambda: self.checked(binding=b))

    def test_path_traversal_and_symlink_rejected(self):
        self.denied('UNSAFE_SOURCE_PATH', lambda: safe_path(self.root, '../secret'))
        self.denied('UNSAFE_SOURCE_PATH', lambda: safe_path(self.root, '/etc/passwd'))
        link = self.root / 'link.json'
        link.symlink_to(self.root / self.data_path)
        self.denied('SYMLINKED_SOURCE_FORBIDDEN', lambda: safe_path(self.root, 'link.json'))

    def test_git_pinned_object_mismatch_rejected(self):
        edited = self.source_data.replace('课程正文'.encode('utf-8'), '课程内容'.encode('utf-8'))
        self.write(self.data_path, edited)
        gate = json.loads((self.root / GATE).read_text())
        gate['approvedSourceHashes'][self.data_path] = sha256(edited).hexdigest()
        self.write(GATE, json.dumps(gate).encode('utf-8'))
        b = replace(self.binding, reviewed_file_sha256=sha256(edited).hexdigest())
        req = replace(self.req, payload='仅用于单元测试的课程内容，不是831真实教学内容。'.encode('utf-8'))
        self.denied('PINNED_COMMIT_SOURCE_DIFFERS', lambda: self.checked(request=req,binding=b))

    def test_json_pointer_escaping(self):
        value = {'a/b': {'x~y': '精确正文'}}
        self.assertEqual(read_exact_json_string(json.dumps(value,ensure_ascii=False).encode(),'/a~1b/x~0y'),
                         '精确正文'.encode())
        self.denied('SOURCE_POINTER_NOT_RESOLVED', lambda:read_exact_json_string(b'{}','/bad~2'))

    def test_real_gate_harness_fake_positive(self):
        port = InstalledR5Preflight(self.root, self.commit, self.binding, 'SyntheticTeacher')
        snap = port.preflight(self.req)
        self.assertEqual(snap.material_sha256, sha256(self.exact).hexdigest())
        self.assertEqual(port.source_bytes(self.req, snap), self.exact)

    def test_real_gate_harness_fake_r5_denial(self):
        port = InstalledR5Preflight(self.root, self.commit, self.binding, 'SyntheticTeacher')
        req = replace(self.req, material_id='not-registered')
        b = replace(self.binding, material_id='not-registered')
        port = replace(port, binding=b)
        self.denied('ACTUAL_INSTALLED_R5_DENIED', lambda: port.preflight(req))

    def test_real_gate_changed_runtime_denied(self):
        port = InstalledR5Preflight(self.root, self.commit, self.binding, 'SyntheticTeacher')
        snap = port.preflight(self.req)
        self.write(RUNTIME, (self.root / RUNTIME).read_bytes()+b' ')
        self.denied('RELEASE_RUNTIME_CHANGED', lambda: port.source_bytes(self.req,snap))

    def test_real_gate_checkout_new_commit_denied(self):
        self.write('extra.txt', b'changed')
        run('git', 'add', 'extra.txt', cwd=self.root)
        run('git', 'commit', '-qm', 'new version', cwd=self.root)
        port = InstalledR5Preflight(self.root, self.commit, self.binding, 'SyntheticTeacher')
        self.denied('TEACHING_CHECKOUT_NOT_PINNED', lambda:port.preflight(self.req))

    def test_real_gate_exec_failure_denied(self):
        port = InstalledR5Preflight(self.root, self.commit, self.binding, 'SyntheticTeacher',
                                    python_executable='/path/that/does/not/exist/python')
        self.denied('REAL_R5_EXECUTION_UNAVAILABLE', lambda:port.preflight(self.req))


    def test_real_gate_without_teaching_holder_denied(self):
        port = InstalledR5Preflight(self.root,self.commit,self.binding,'SyntheticTeacher')
        self.write('授课权.json',json.dumps({'holder':None,'since':None}).encode())
        self.denied('TEACHING_AUTHORITY_NOT_HELD',lambda:port.preflight(self.req))

    def test_real_gate_closed_clock_denied(self):
        port = InstalledR5Preflight(self.root,self.commit,self.binding,'SyntheticTeacher')
        runtime=json.loads((self.root/RUNTIME).read_text())
        runtime['occupiedClock']['closed']=True
        self.write(RUNTIME,json.dumps(runtime).encode())
        self.denied('CLASSROOM_CLOCK_NOT_ACTIVE',lambda:port.preflight(self.req))

    def test_real_gate_modification_of_r5_code_denied(self):
        port = InstalledR5Preflight(self.root,self.commit,self.binding,'SyntheticTeacher')
        self.write(R5_SCRIPT,(self.root/R5_SCRIPT).read_bytes()+b'\n# changed\n')
        self.denied('TEACHING_CHECKOUT_CODE_OR_SOURCES_DIRTY',lambda:port.preflight(self.req))

    def test_real_gate_untracked_module_denied(self):
        port = InstalledR5Preflight(self.root,self.commit,self.binding,'SyntheticTeacher')
        self.write('方案/课堂执行/unsigned.py',b'\n# not pinned\n')
        self.denied('TEACHING_CHECKOUT_UNTRACKED_FILES',lambda:port.preflight(self.req))


if __name__ == '__main__':
    unittest.main()