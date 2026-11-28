"""用合成 Git 库核对保存和历史核回的完整路径。"""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
RECEIPT = '发送闸门/追加/对账回执.json'
REQUESTS = '发送闸门/会话/请求'


def module(filename, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


sync = module('协作同步.py', 'r7_sync')
gate = module('发送闸门.py', 'r7_gate')


class SavePaths(unittest.TestCase):
    def setUp(self):
        repository = tempfile.TemporaryDirectory(prefix='831-r7-')
        self.addCleanup(repository.cleanup)
        self.root = Path(repository.name)
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull))
        self.enterContext(patch.object(sync, 'ROOT', self.root))
        self.enterContext(patch.object(gate, 'ROOT', self.root))
        self.enterContext(patch.object(gate, 'ADD', self.root / '发送闸门/追加'))
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'R7 synthetic')
        self.git('config', 'core.quotePath', 'true')

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, capture_output=True, check=True).stdout

    def names(self, *args):
        return {entry.decode('utf-8') for entry in self.git(*args).split(b'\0') if entry}

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '--allow-empty', '-qm', '合成提交')
        return self.git('rev-parse', 'HEAD').decode('ascii').strip()

    def put(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
        return path

    def test_two_receipts_and_ten_other_paths(self):
        sources = [f'{REQUESTS}/原回执-{label}.json' for label in ('甲', '乙')]
        targets = [f'{REQUESTS}/归档/新回执-{label}.json' for label in ('甲', '乙')]
        other = {f'普通变更/{i:02}.txt' for i in range(10)}
        for path in (*sources, *other):
            self.put(path, f'合成旧文本 {path}\n'.encode('utf-8'))
        self.put(RECEIPT, b'{"items":[]}')
        parent = self.commit()
        self.enterContext(patch.object(gate, 'checked_installation', return_value=parent))
        for source, target in zip(sources, targets):
            (self.root / target).parent.mkdir(exist_ok=True)
            (self.root / source).rename(self.root / target)
        for path in other:
            self.put(path, f'合成新文本 {path}\n'.encode('utf-8'))

        expected = other | set(sources) | set(targets)
        self.assertEqual(len(expected), 14)
        self.assertEqual(sync.changed_paths(), expected)
        self.assertEqual(set(gate.changed_vs_head()), expected)
        self.assertEqual(set(gate.changed_vs_head([REQUESTS])), set(sources + targets))
        with self.assertRaisesRegex(RuntimeError, '没有变更或仍有未列出的文件'):
            with sync.reconcile_for_save(expected - {sources[0]}, dry_run=True, release=False, stop=False):
                self.fail('漏列移位源未被拒绝')

        self.git('add', '-A')
        self.assertEqual(self.names('-c', 'diff.renames=true', 'diff', '--cached', '--name-only', '-z'),
                         expected - set(sources))
        self.assertEqual(set(sync.git_z('diff', '--no-renames', '--cached', '--name-only', '-z')), expected)
        self.assertEqual(set(gate.changed_vs_head()), expected)
        self.assertEqual(set(gate.changed_vs_head([REQUESTS])), set(sources + targets))

        change = self.commit()
        self.assertEqual(self.names('-c', 'diff.renames=true', 'diff', '--name-only', '-z', parent, change),
                         expected - set(sources))
        self.assertEqual(set(gate.correction.changes(self.root, parent, change)), expected)
        with patch.object(gate, 'historical_confirmation', wraps=gate.historical_confirmation) as confirmation:
            self.assertIn('却没有带相符的对账回执', gate.backtrace_problems()[0])
        self.assertEqual(confirmation.call_args.args[:2], (change, parent))
        self.assertEqual(set(confirmation.call_args.args[2]), expected)
        for paths in (expected - set(sources), expected):
            files = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
                     if (self.root / name).is_file() else '已删除' for name in sorted(paths)}
            receipt = json.dumps({'items': [{'父提交': parent, '文件': files}]}, ensure_ascii=False)
            self.put(RECEIPT, receipt.encode('utf-8'))
            self.git('add', '--', RECEIPT)
            self.git('commit', '--amend', '--no-edit', '-q')
            problems = gate.backtrace_problems()
            if paths == expected:
                self.assertEqual(problems, [])
            else:
                self.assertEqual(len(problems), 3)
                self.assertIn('对账文件集与实际差分不同', problems[0])
                for source in sources:
                    self.assertTrue(any(source in problem for problem in problems[1:]))

    @unittest.skipUnless(os.name == 'posix', '需要支持回车、换行和制表符文件名')
    def test_names_preserve_whitespace_from_worktree_to_history(self):
        tracked = {' 前导空格.txt', '行\r回车.txt', '行\r\n回车换行.txt', '行\n换行.txt', '列\t制表.txt', '末尾空格.txt '}
        untracked = {' 未跟踪空格.txt'}
        for path in tracked:
            self.put(path, b'base')
        parent = self.commit()
        for path in tracked | untracked:
            self.put(path, b'next')
        self.assertEqual(sync.changed_paths(), tracked | untracked)
        self.assertEqual(set(gate.changed_vs_head()), tracked | untracked)
        before = self.git('rev-parse', 'HEAD')
        output = io.StringIO()
        with patch.object(sync, 'check', return_value=1), redirect_stdout(output):
            sync.commit_save(SimpleNamespace(dry_run=True, release=False), {}, tracked | untracked)
        self.assertEqual(set(json.loads(output.getvalue())['files']), tracked | untracked)
        self.assertEqual(self.git('rev-parse', 'HEAD'), before)
        self.assertEqual(self.git('diff', '--no-renames', '--cached', '--name-only', '-z'), b'')

        self.git('add', '-A')
        self.assertEqual(set(sync.git_z('diff', '--no-renames', '--cached', '--name-only', '-z')), tracked | untracked)
        change = self.commit()
        with patch.object(gate, 'checked_installation', return_value=parent), \
             patch.object(gate, 'historical_confirmation', return_value=False) as confirmation:
            self.assertIn('却没有带相符的对账回执', gate.backtrace_problems()[0])
        self.assertEqual(confirmation.call_args.args[:2], (change, parent))
        self.assertEqual(set(confirmation.call_args.args[2]), tracked | untracked)

    @unittest.skipUnless(os.name == 'posix', '需要支持回车和换行文件名')
    def test_snapshot_status_distinguishes_raw_untracked_paths(self):
        self.commit()
        command = ('status', '--porcelain', '--no-renames', '-z', '--untracked-files=all')
        for old, new in [('改\r名.txt', '改\n名.txt'), ('未跟踪目录/原路径.txt', '未跟踪目录/新路径.txt')]:
            with self.subTest(old=old):
                path = self.put(old, b'untracked')
                self.assertEqual(sync.git_z(*command), ['?? ' + old])
                path.rename(self.root / new)
                self.assertEqual(sync.git_z(*command), ['?? ' + new])
                (self.root / new).unlink()

    def test_snapshot_detects_a_new_file_inside_an_untracked_directory(self):
        before = self.commit()
        args = SimpleNamespace(release=False, dry_run=True)
        existing, added = '未跟踪目录/已列路径.txt', '未跟踪目录/新路径.txt'
        self.put(existing, b'untracked')
        with patch.object(sync, 'check', side_effect=lambda: self.put(added, b'new')):
            with self.assertRaisesRegex(RuntimeError, '核验期间文件发生变化'):
                sync.commit_save(args, {}, {existing})
        self.assertEqual(set(gate.changed_vs_head()), {existing, added})
        self.assertEqual(self.git('rev-parse', 'HEAD').decode('ascii').strip(), before)

    def test_retry_rechecks_untracked_after_verification(self):
        base = self.commit()
        self.put('暂存.txt', b'staged')
        self.git('add', '--', '暂存.txt')
        tree = self.git('write-tree').decode('ascii').strip()
        with patch.object(sync, 'check', return_value=1):
            sync.recheck_save(base, tree)
        with patch.object(sync, 'check', side_effect=lambda: self.put('新目录/晚到.txt', b'untracked')):
            with self.assertRaisesRegex(RuntimeError, '重验期间保存现场变化'):
                sync.recheck_save(base, tree)
        self.assertEqual(self.git('rev-parse', 'HEAD').decode('ascii').strip(), base)

    @unittest.skipUnless(os.name == 'posix', '需要支持原始字节路径的文件系统')
    def test_invalid_utf8_never_reaches_history_matching(self):
        self.put(gate.SYNC, (ROOT / gate.SYNC).read_bytes())
        parent = self.commit()
        with open(os.fsencode(self.root) + b'/git-\xff.txt', 'wb') as file:
            file.write(b'synthetic')
        for read in (sync.changed_paths, gate.changed_vs_head):
            with self.assertRaisesRegex((RuntimeError, gate.GateError), 'Git 路径不是有效 UTF-8') as error:
                read()
            self.assertIn(r'git-\xff.txt', str(error.exception))
        output = io.StringIO()
        with patch.object(gate, 'checked_installation', return_value=parent), \
             patch.object(gate, 'mapping_problems', return_value=[]), redirect_stdout(output):
            self.assertEqual(gate.main(['对账']), 1)
        self.assertIn(r"闸门拒绝：Git 路径不是有效 UTF-8：b'git-\xff.txt'", output.getvalue())
        change = self.commit()
        with patch.object(gate, 'checked_installation', return_value=parent), \
             patch.object(gate, 'historical_confirmation') as confirmation:
            problem, = gate.backtrace_problems()
            self.assertIn(change[:8], problem)
            self.assertIn(r'git-\xff.txt', problem)
            self.assertNotIn('\ufffd', problem)
        confirmation.assert_not_called()
        with self.assertRaisesRegex(gate.GateError, 'Git 路径不是有效 UTF-8'):
            gate.git_paths('diff', '--no-renames', '--name-only', '-z', parent, change)


if __name__ == '__main__':
    unittest.main()
