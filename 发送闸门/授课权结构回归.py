"""用仓外合成 Git 库回归授课权端别、历史补核和接管读回。"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / '发送闸门/本地宿主'))
import 受控收件 as receiver


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = load('gate_d10', '发送闸门.py')
sync = load('sync_d10', '协作同步.py')
LOCK = gate.TEACHING_LOCK
STAMP = '2026-11-28T17:00:00+08:00'
REASON = '合成接管'
NO_LOCK = {'holder': None, 'since': None, 'history': []}
GIT_ENV = os.environ | {
    'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull, 'GIT_ALLOW_PROTOCOL': '',
}
BAD_LOCKS = (
    ('缺字段', {'history': [], 'since': None}, '缺少 holder 字段'),
    ('未知端', {'holder': 'Other', 'history': [], 'since': None}, 'holder 是未知端别'),
    ('非字典', [], '必须是 JSON 对象'),
    ('错型', {'holder': ['Claude'], 'history': [], 'since': None}, 'holder 类型错误'),
)


def git(root, *args):
    return subprocess.run(['git', *args], cwd=root, env=GIT_ENV,
                          capture_output=True, check=True).stdout


def oid(root):
    return git(root, 'rev-parse', 'HEAD').decode().strip()


def active(side, previous=None, history=()):
    kind = 'claim' if previous is None else 'takeover'
    event = dict(event=kind, actor=side, at=STAMP, previousHolder=previous, reason=REASON if previous is not None else None)
    return dict(holder=side, since=STAMP, history=[*history, event], sessionHash=gate.sha_text(side))


class D10(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix='831-d10-history-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        git(self.root, 'init', '-q')
        git(self.root, 'config', 'user.name', 'D10 Test')
        git(self.root, 'config', 'user.email', 'test@example.invalid')
        self.enterContext(patch.dict(os.environ, {'GIT_ALLOW_PROTOCOL': ''}))
        self.enterContext(patch.object(gate, 'ROOT', self.root))
        self.enterContext(patch.object(gate, 'ADD', self.root / '发送闸门/追加'))
        self.enterContext(patch.object(sync, 'ROOT', self.root))
        self.enterContext(patch.object(gate, 'token', return_value='Claude'))

    def record(self, lock=None, *, other=False):
        path = self.root / LOCK
        if lock is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(json.dumps(lock, ensure_ascii=False), encoding='utf-8')
        if other:
            (self.root / 'untested-receipt.txt').write_text('合成普通差分', encoding='utf-8')
        git(self.root, 'add', '-A')
        git(self.root, 'commit', '-qm', 'D10 synthetic', '--allow-empty')
        return oid(self.root)

    def replay(self, base):
        with patch.object(gate, 'checked_installation', return_value=base), \
             patch.object(gate, 'historical_confirmation') as exemption:
            problems = gate.backtrace_problems()
        exemption.assert_not_called()
        return problems

    def test_legal_gpt_claude_explicit_release_and_first_no_file(self):
        base = self.record()
        self.assertEqual(gate.teaching_lock_at(base), NO_LOCK)
        self.assertEqual(sync.lock_at(base), NO_LOCK)
        gpt = active('GPT')
        gpt_rev = self.record(gpt)
        claude = active('Claude', 'GPT', gpt['history'])
        claude_rev = self.record(claude)
        self.assertEqual(gate.current_takeover_commit('Claude'), (claude_rev, claude['history'][-1]))
        self.assertEqual(self.replay(base), [])
        for side, rev in (('GPT', gpt_rev), ('Claude', claude_rev)):
            self.assertEqual(gate.teaching_lock_at(rev)['holder'], side)
            self.assertEqual(sync.lock_at(rev)['holder'], side)
        released = dict(holder=None, since=None, releasedAt=STAMP, releasedBy='Claude',
                        history=[*claude['history'], dict(actor='Claude', event='release', at=STAMP)])
        released_rev = self.record(released)
        self.assertIsNone(gate.teaching_lock_at(released_rev)['holder'])
        self.assertIsNone(sync.lock_at(released_rev)['holder'])
        with self.assertRaisesRegex(gate.GateError, '须持有当前授课权'):
            gate.hold_authority(None)
        self.record(active('GPT', history=released['history']))
        self.assertEqual(self.replay(base), [])

    def test_four_invalid_as_current_and_parent_in_history(self):
        for label, malformed, why in BAD_LOCKS:
            with self.subTest(label=label):
                base = self.record(NO_LOCK)
                bad_rev = self.record(malformed, other=True)
                with self.assertRaisesRegex(gate.evidence.EvidenceError, why):
                    gate.hold_authority('Claude')
                with self.assertRaises(RuntimeError):
                    sync.lock_at(bad_rev)
                direct = self.replay(base)
                self.assertEqual(len(direct), 1)
                self.assertIn(bad_rev[:8], direct[0])
                self.assertIn(LOCK, direct[0])
                self.assertIn(why, direct[0])
                prior_side = malformed.get('holder') if isinstance(malformed, dict) else None
                child = self.record(active('Claude', prior_side))
                parent = self.replay(bad_rev)
                self.assertEqual(len(parent), 1)
                self.assertIn(bad_rev[:8], parent[0])
                self.assertIn(child[:8], parent[0])
                self.assertIn(why, parent[0])
                self.assertFalse(gate.evidence.lock_transition(malformed, active('Claude', prior_side)))
                if prior_side is not None:
                    with self.assertRaisesRegex(gate.evidence.EvidenceError, why):
                        gate.current_takeover_commit('Claude')
                (self.root / 'untested-receipt.txt').unlink()

    def test_direct_historical_repair_and_existing_exemption_never_use_malformed_lock(self):
        for label, malformed, why in BAD_LOCKS:
            with self.subTest(label=label):
                base = self.record(NO_LOCK)
                bad = self.record(malformed)
                following = self.record(malformed, other=True)
                self.record(active('Claude'))
                row = dict(commit=following, parent=bad, paths=['untested-receipt.txt'],
                           auditId='synthetic-only', side='Claude')
                receipts = gate.ADD / '补核回执.json'
                receipts.parent.mkdir(parents=True, exist_ok=True)
                receipts.write_text(json.dumps({'items': [row]}), encoding='utf-8')
                with patch.object(gate, 'native_ok') as native, \
                     patch.object(gate, 'checked_installation', return_value=base):
                    with self.assertRaisesRegex(gate.evidence.EvidenceError, why):
                        gate.historical_confirmation(following, bad, row['paths'])
                    for target in (bad, following):
                        with self.assertRaisesRegex(gate.evidence.EvidenceError, why) as error:
                            gate.repair_commit(target)
                        self.assertIn(bad[:8], str(error.exception))
                        self.assertIn(LOCK, str(error.exception))
                    issues = gate.backtrace_problems()
                    self.assertTrue(any(following[:8] in issue and why in issue for issue in issues))
                native.assert_not_called()
                receipts.unlink()
                (self.root / 'untested-receipt.txt').unlink()

    def test_native_readback_matches_holders_and_rejects_malformed(self):
        for side, other in (('GPT', 'Claude'), ('Claude', 'GPT')):
            parent_doc = active(other)
            parent = self.record(parent_doc)
            child_doc = active(side, other, parent_doc['history'])
            child = self.record(child_doc)
            self.assertTrue(self.host_stop(side, parent, child)['verified'])
        for label, malformed, why in BAD_LOCKS:
            with self.subTest(label=label):
                previous = oid(self.root)
                bad = self.record(malformed)
                with self.assertRaisesRegex(gate.evidence.EvidenceError, why):
                    self.host_stop(side, previous, bad)
                plausible = self.record(child_doc)
                with self.assertRaisesRegex(gate.evidence.EvidenceError, why):
                    self.host_stop(side, bad, plausible)

    def host_stop(self, side, parent, child):
        provider = dict(verified=True, kind='断线接管', original=REASON, eventId=child, takeoverCommit=child)
        host = SimpleNamespace(root=self.root, witness=self.root, side=side, provider_call=lambda *args: provider)
        payload = {'day': 1, 'takeover': child}
        session_data = {'side': side, 'day': 1, 'segments': [{'at': '2026-11-28T16:00:00+08:00'}]}
        host.e = gate.evidence

        def read_git(root, *args, **kwargs):
            if args[0] in ('fetch', 'merge-base'):
                self.assertEqual(root, self.root)
                return ''
            return receiver_git(root, *args, **kwargs)

        receiver_git = receiver.git
        self.assertEqual(git(self.root, 'rev-parse', f'{child}^').decode().strip(), parent)
        with patch.object(receiver, 'read', side_effect=[{'day': 1}, session_data]), \
             patch.object(receiver, 'git', side_effect=read_git):
            return receiver.Service.stop_event(host, 'resolve-stop-event', payload)


if __name__ == '__main__':
    unittest.main()
