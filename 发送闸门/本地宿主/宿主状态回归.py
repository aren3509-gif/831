"""用临时目录验证宿主状态及启停，监听只在隔离路径与本机回环。"""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import signal
import socket
import socketserver
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import 启动 as host
import 受控收件 as receiver


FAKE_SERVICE = '''
import json
import os
from pathlib import Path
import signal
import socket
import sys
import time

a = dict(zip(sys.argv[3::2], sys.argv[4::2]))
side = a['--端']
run = Path(sys.argv[2])
folder = Path(a['--端点目录']) if '--端点目录' in a else run/'ipc'/'provider'
folder.mkdir(parents=True, exist_ok=True, mode=0o700)
address = folder/(side+'.sock')
config = run/'受控进程.json'
saved = False
def stop(*_):
    raise SystemExit(0)
signal.signal(signal.SIGTERM, stop)
with socket.socket(socket.AF_UNIX) as srv, socket.socket(socket.AF_INET) as http:
    srv.bind(str(address))
    try:
        address.chmod(0o600)
        srv.listen()
        if '--输入服务' in a:
            http.bind(('127.0.0.1', 0))
            http.listen()
            pending = config.with_suffix('.tmp')
            pending.write_text(json.dumps(dict(pid=os.getpid(), side=side,
                                               http=f'http://127.0.0.1:{http.getsockname()[1]}',
                                               hasLocalInputService=True)))
            os.replace(pending, config)
            saved = True
        while True:
            connection, _ = srv.accept()
            with connection:
                if connection.recv(1):
                    print('状态检查意外发送载荷', flush=True)
    finally:
        if saved:
            config.unlink(missing_ok=True)
        address.unlink(missing_ok=True)
'''


class HostTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='831-h-')))
        self.shared = self.base / 'shared'
        self.shared.mkdir()
        self.shared.chmod(0o755)
        self.checkout = self.base / 'co'
        self.checkout.mkdir()
        (self.checkout / '发送闸门').mkdir()
        for source in ('发送闸门.py', '发送闸门/放行证据.py', '发送闸门/完整正文排版.py',
                       '发送闸门/katex.json', '发送闸门/图片边距.py'):
            (self.checkout / source).write_bytes(b'fixture')
        scripts = self.base / 'scripts'
        scripts.mkdir()
        stack.enter_context(patch.multiple(host, HOST_UID=os.geteuid(), ROOT=self.checkout,
                                           NATIVE=self.shared / '831-native', HERE=scripts,
                                           RUNTIME=self.shared / '831-local-host'))
        stack.enter_context(patch.object(host, 'origin', return_value='file:///fake'))
        self.children = []
        spawn = host.spawn

        def track(*args):
            child = spawn(*args)
            self.children.append(child)
            return child

        stack.enter_context(patch.object(host, 'spawn', side_effect=track))
        for script in host.SCRIPTS.values():
            (scripts / script).write_text(FAKE_SERVICE)
        self.addCleanup(lambda: [host.end_child(child) for child in self.children])

    def test_both_sides_and_missing_paths(self):
        self.assertEqual(host.inspect('GPT')[0], host.ABSENT)
        self.assertFalse(host.NATIVE.exists())
        with redirect_stdout(StringIO()):
            self.assertEqual(host.start('GPT'), 0)
            self.assertEqual(host.start('Claude'), 0)
            total = len(self.children)
            self.assertEqual(host.start('GPT'), 0)
            self.assertEqual(len(self.children), total)
            logs = {path: path.read_bytes() for path in host.RUNTIME.glob('*/*.log')}
            for side in ('GPT', 'Claude'):
                self.assertEqual(host.inspect(side)[0], host.READY)
            self.assertEqual({path: path.read_bytes() for path in logs}, logs)
            self.assertEqual(host.stop('GPT'), 0)
            self.assertEqual(host.inspect('GPT')[0], host.ABSENT)
            self.assertEqual(host.inspect('Claude')[0], host.READY)
            self.assertEqual(host.stop('Claude'), 0)
        self.assertEqual(host.inspect('Claude')[0], host.ABSENT)
        self.assertEqual(stat.S_IMODE(self.shared.stat().st_mode), 0o755)

    def test_bad_status_and_external_process_preserved(self):
        side = 'GPT'
        paths = host.endpoints(side)
        host.NATIVE.mkdir()
        with socket.socket(socket.AF_UNIX) as foreign:
            foreign.bind(str(paths['receiver']))
            paths['receiver'].chmod(0o600)
            foreign.listen()
            self.assertEqual(host.inspect(side)[0], host.BROKEN)
            with self.assertRaisesRegex(ValueError, '先核实'):
                host.start(side)
            with self.assertRaisesRegex(ValueError, '先核实'):
                host.stop(side)
            self.assertTrue(paths['receiver'].is_socket())
            self.assertEqual(len(self.children), 0)
        paths['receiver'].unlink()
        with redirect_stdout(StringIO()):
            host.start(side)
        self.assertEqual(host.inspect(side)[0], host.READY)
        marker = host.runtime_dir(side) / '进程.json'
        record = host.info(side)
        (self.base / 'other').mkdir()
        with patch.object(host, 'ROOT', self.base / 'other'):
            self.assertIn('其他检出', host.inspect(side)[1])
        with subprocess.Popen(['sleep', '60']) as external:
            try:
                host.store(marker, record | {'provider': external.pid})
                self.assertEqual(host.inspect(side)[0], host.BROKEN)
                with self.assertRaisesRegex(ValueError, '不是本宿主'):
                    host.stop(side)
                self.assertIsNone(external.poll())
            finally:
                external.terminate()
        marker.write_text('{')
        self.assertEqual(host.inspect(side)[0], host.BROKEN)
        host.store(marker, record)
        paths['provider'].unlink()
        self.assertIn('缺少宿主套接字', host.inspect(side)[1])
        with socket.socket(socket.AF_UNIX) as replacement:
            replacement.bind(str(paths['provider']))
            paths['provider'].chmod(0o600)
        self.assertIn('已被替换', host.inspect(side)[1])
        with self.assertRaisesRegex(ValueError, '已被替换'):
            host.stop(side)
        self.assertTrue(all(child.poll() is None for child in self.children))

    def test_failed_start_reaps_only_current_children(self):
        script = host.HERE / host.SCRIPTS['receiver']
        script.write_text('raise SystemExit(7)')
        with self.assertRaisesRegex(ValueError, '收件端未就绪'):
            host.start('GPT')
        self.assertEqual(len(self.children), 2)
        self.assertTrue(all(child.poll() is not None for child in self.children))
        self.assertEqual(host.inspect('GPT')[0], host.ABSENT)
        script.write_text(FAKE_SERVICE)
        with patch.object(host, 'store', side_effect=OSError('无法保存进程记录')):
            with self.assertRaisesRegex(OSError, '无法保存'):
                host.start('GPT')
        self.assertEqual(len(self.children), 4)
        self.assertTrue(all(child.poll() is not None for child in self.children))
        self.assertEqual(host.inspect('GPT')[0], host.ABSENT)
        with redirect_stdout(StringIO()):
            self.assertEqual(host.start('GPT'), 0)
            self.assertEqual(host.stop('GPT'), 0)

    def test_formal_and_isolated_receiver_directory_modes(self):
        run = self.base / 'run'
        run.mkdir()
        run.chmod(0o755)
        app = SimpleNamespace(origin='http://127.0.0.1', http=SimpleNamespace(shutdown=lambda: None))
        formal = SimpleNamespace(command='服务-正式', 端='GPT', 端点目录=str(host.NATIVE),
                                 输入服务=None, 输入进程=None)
        isolated = SimpleNamespace(command='服务', 端='GPT', 输入服务=None, 输入进程=None)

        def serving(server):
            s = Path(server.server_address).lstat()
            self.assertTrue(stat.S_ISSOCK(s.st_mode))
            self.assertEqual(stat.S_IMODE(s.st_mode), 0o600)

        with (patch.object(receiver, 'Service', return_value=app),
              patch.object(socketserver.UnixStreamServer, 'serve_forever', serving),
              patch.object(receiver.signal, 'signal'), redirect_stdout(StringIO())):
            receiver.serve(run, self.checkout, '', formal)
            self.assertEqual(stat.S_IMODE(self.shared.stat().st_mode), 0o755)
            self.assertFalse(host.NATIVE.stat().st_mode & 0o022)
            receiver.serve(run, self.checkout, '', isolated)
            self.assertEqual(stat.S_IMODE(run.stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE((run / 'ipc').stat().st_mode), 0o700)
            host.NATIVE.rmdir()
            host.NATIVE.symlink_to(run, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, '目录类型'):
                receiver.serve(run, self.checkout, '', formal)
            self.assertEqual(stat.S_IMODE(run.stat().st_mode), 0o755)

    def test_bad_directories_without_process_record(self):
        side = 'GPT'
        provider = host.endpoints(side)['provider'].parent
        for path, valid, invalid in ((self.shared, 0o755, 0o777), (host.NATIVE, 0o755, 0o777),
                                     (host.RUNTIME, 0o755, 0o777), (host.runtime_dir(side), 0o700, 0o755),
                                     (provider.parent, 0o755, 0o775), (provider, 0o700, 0o755)):
            with self.subTest(path=path):
                path.mkdir(parents=True, exist_ok=True)
                path.chmod(invalid)
                code, detail = host.inspect(side)
                self.assertEqual(code, host.BROKEN)
                self.assertIn(str(path), detail)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), invalid)
                path.chmod(valid)
                self.assertEqual(host.inspect(side)[0], host.ABSENT)

    def test_config_write_failure_cleans_only_bound_socket(self):
        side = 'GPT'
        run = self.base / 'run'
        run.mkdir()
        address = host.endpoints(side)['receiver']
        config = run / '受控进程.json'
        app = SimpleNamespace(origin='http://127.0.0.1:43210', http=SimpleNamespace(shutdown=lambda: None))
        formal = SimpleNamespace(command='服务-正式', 端=side, 端点目录=str(host.NATIVE),
                                 输入服务=None, 输入进程=None)

        with (patch.object(receiver, 'Service', return_value=app), patch.object(receiver.signal, 'signal'),
              redirect_stdout(StringIO()), socket.socket(socket.AF_UNIX) as replacement):
            def fail_store(path, data):
                self.assertEqual(path.name, config.name)
                self.assertEqual(path.parent.parent, run)
                self.assertFalse(config.exists())
                self.assertTrue(address.is_socket())
                raise OSError('配置写入失败')

            with patch.object(receiver, 'store', side_effect=fail_store):
                with self.assertRaisesRegex(OSError, '配置写入失败'):
                    receiver.serve(run, self.checkout, '', formal)
            self.assertFalse(address.exists())
            self.assertFalse(config.exists())

            with patch.object(socketserver.UnixStreamServer, 'serve_forever', return_value=None):
                receiver.serve(run, self.checkout, '', formal)
            self.assertFalse(address.exists())
            self.assertFalse(config.exists())

            def replace_socket_then_fail(path, data):
                address.unlink()
                replacement.bind(str(address))
                fail_store(path, data)

            with patch.object(receiver, 'store', side_effect=replace_socket_then_fail):
                with self.assertRaisesRegex(OSError, '配置写入失败'):
                    receiver.serve(run, self.checkout, '', formal)
            self.assertTrue(address.is_socket())

    def test_readiness_requires_current_receiver_config(self):
        side = 'GPT'
        state = host.state_dir(side)
        config = state / '受控进程.json'
        marker = host.runtime_dir(side) / '进程.json'
        script = host.HERE / host.SCRIPTS['receiver']
        script.write_text(FAKE_SERVICE.replace('            os.replace(pending, config)',
                          '            while not (run/"允许保存").exists():\n'
                          '                time.sleep(0.02)\n'
                          '            os.replace(pending, config)'))
        check_config = host.check_receiver_config
        saw_wait = False

        def allow_after_wait(side, pid):
            nonlocal saw_wait
            if not config.exists():
                self.assertFalse(marker.exists())
                saw_wait = True
                (state / '允许保存').touch()
            check_config(side, pid)

        with (patch.object(host, 'check_receiver_config', side_effect=allow_after_wait), redirect_stdout(StringIO())):
            self.assertEqual(host.start(side), 0)
        self.assertTrue(saw_wait)
        original = json.loads(config.read_text())
        for reason, bad in (('缺失', None), ('损坏', '{'), ('进程号', original | {'pid': original['pid'] + 1}),
                            ('端别', original | {'side': 'Claude'}),
                            ('输入服务', original | {'hasLocalInputService': False}),
                            ('HTTP 地址', original | {'http': 'http://127.0.0.1:0'})):
            with self.subTest(reason=reason):
                if bad is None:
                    config.unlink()
                else:
                    config.write_text(bad if isinstance(bad, str) else json.dumps(bad))
                code, detail = host.inspect(side)
                self.assertEqual(code, host.BROKEN)
                self.assertIn('受控进程.json', detail)
                with self.assertRaisesRegex(ValueError, '先核实'):
                    host.start(side)
        self.assertEqual(len(self.children), 2)
        host.store(config, original)
        self.assertEqual(host.inspect(side)[0], host.READY)
        with redirect_stdout(StringIO()):
            self.assertEqual(host.stop(side), 0)

        script.write_text(FAKE_SERVICE.replace('hasLocalInputService=True', 'hasLocalInputService=False'))
        wait_ready = host.wait_ready

        def short_wait(side, role, path, child, log, seconds):
            return wait_ready(side, role, path, child, log, min(seconds, 2))

        with patch.object(host, 'wait_ready', side_effect=short_wait):
            with self.assertRaisesRegex(ValueError, '收件端未就绪.*未登记输入服务'):
                host.start(side)
        self.assertFalse(marker.exists())
        self.assertEqual(host.inspect(side)[0], host.ABSENT)

    def test_stop_without_endpoint_requires_instance_proof(self):
        side = 'GPT'
        with redirect_stdout(StringIO()):
            self.assertEqual(host.start(side), 0)
        original = host.info(side)
        provider, old_receiver = self.children
        host.end_child(old_receiver)
        log = host.runtime_dir(side) / '收件端.log'
        address = host.endpoints(side)['receiver']
        replacement = host.spawn(side, 'receiver', log, *host.receiver_args(side, provider.pid, host.origin()))
        _, replacement_start = host.wait_ready(side, 'receiver', address, replacement, log, 5)
        self.assertNotEqual(replacement_start, original['startTimes']['receiver'])
        address.unlink()
        marker = host.runtime_dir(side) / '进程.json'
        reused_pid = original | {'receiver': replacement.pid}
        host.store(marker, reused_pid)
        with self.assertRaisesRegex(ValueError, '出生标识不符'):
            host.stop(side)
        legacy = {key: value for key, value in reused_pid.items() if key != 'startTimes'}
        host.store(marker, legacy)
        with self.assertRaisesRegex(ValueError, '缺少出生标识和可核验的原端点'):
            host.stop(side)
        self.assertIsNone(replacement.poll())
        self.assertIsNone(provider.poll())
        self.assertEqual(host.info(side), legacy)

        host.store(marker, reused_pid | {'startTimes': original['startTimes'] | {'receiver': replacement_start}})
        with redirect_stdout(StringIO()):
            self.assertEqual(host.stop(side), 0)
        self.assertEqual(host.inspect(side)[0], host.ABSENT)

    def test_bad_state_directory_without_any_process_record(self):
        side = 'GPT'
        state = host.state_dir(side)
        state.mkdir(parents=True)
        state.chmod(0o777)
        self.assertFalse((state / '受控进程.json').exists())
        self.assertFalse((host.runtime_dir(side) / '进程.json').exists())
        code, detail = host.inspect(side)
        self.assertEqual(code, host.BROKEN)
        self.assertIn(str(state), detail)
        with self.assertRaisesRegex(ValueError, '先核实'):
            host.start(side)
        self.assertEqual(self.children, [])
        self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o777)
        state.chmod(0o700)
        self.assertEqual(host.inspect(side)[0], host.ABSENT)

    def test_receiver_interruption_or_replacement_during_initialization(self):
        run = self.base / 'run'
        run.mkdir()
        address = host.endpoints('GPT')['receiver']
        config = run / '受控进程.json'
        app = SimpleNamespace(origin='http://127.0.0.1:43210', http=SimpleNamespace(shutdown=lambda: None))
        formal = SimpleNamespace(command='服务-正式', 端='GPT', 端点目录=str(host.NATIVE),
                                 输入服务=None, 输入进程=None)
        bind = socketserver.UnixStreamServer.server_bind
        link = os.link

        def interrupt_after_bind(server):
            bind(server)
            os.kill(os.getpid(), signal.SIGINT)

        def interrupt_after_publish(source, target):
            link(source, target)
            if target == config:
                os.kill(os.getpid(), signal.SIGINT)

        def replace_after_publish(source, target):
            link(source, target)
            if target == config:
                replacement = run / '外部进程.json'
                replacement.write_bytes(b'foreign config\n')
                os.replace(replacement, config)

        with (patch.object(receiver, 'Service', return_value=app), redirect_stdout(StringIO()),
              patch.object(socketserver.UnixStreamServer, 'serve_forever') as running):
            cases = ((socketserver.UnixStreamServer, 'server_bind', interrupt_after_bind, SystemExit),
                     (os, 'link', interrupt_after_publish, SystemExit),
                     (os, 'link', replace_after_publish, ValueError))
            for owner, name, fault, failure in cases:
                with self.subTest(fault=fault.__name__):
                    running.reset_mock()
                    with patch.object(owner, name, fault), self.assertRaises(failure):
                        receiver.serve(run, self.checkout, '', formal)
                    running.assert_not_called()
                    self.assertFalse(address.exists())
                    self.assertEqual(list(run.glob('.收件-*')), [])
                    self.assertEqual(list(host.NATIVE.glob('.收件-*')), [])
                    if fault is replace_after_publish:
                        self.assertEqual(config.read_bytes(), b'foreign config\n')
                        config.unlink()
                    self.assertFalse(config.exists())

                    def confirm_listener():
                        host.check_endpoint(address, Path('/proc') / str(os.getpid()))
                        self.assertEqual(json.loads(config.read_text())['pid'], os.getpid())

                    running.side_effect = confirm_listener
                    receiver.serve(run, self.checkout, '', formal)
                    running.assert_called_once()
                    self.assertFalse(address.exists())
                    self.assertFalse(config.exists())

    def test_status_requires_current_unix_and_receiver_http_listeners(self):
        side = 'GPT'
        with redirect_stdout(StringIO()):
            self.assertEqual(host.start(side), 0)
        provider, child = self.children
        logs = {path: path.read_bytes() for path in host.RUNTIME.glob('*/*.log')}
        state = host.state_dir(side)
        config = state / '受控进程.json'
        original_config = json.loads(config.read_text())
        with socket.socket(socket.AF_INET) as foreign_http:
            foreign_http.bind(('127.0.0.1', 0))
            port = foreign_http.getsockname()[1]
            host.store(config, original_config | {'http': f'http://127.0.0.1:{port}'})
            for listening in (False, True):
                with self.subTest(foreign_http_listening=listening):
                    if listening:
                        foreign_http.listen()
                    code, detail = host.inspect(side)
                    self.assertEqual(code, host.BROKEN)
                    self.assertIn('没有本次收件进程的监听', detail)
        host.store(config, original_config)
        self.assertEqual(host.inspect(side)[0], host.READY)

        marker = host.runtime_dir(side) / '进程.json'
        legacy = {key: value for key, value in host.info(side).items() if key != 'endpoints'}
        host.store(marker, legacy)
        self.assertEqual(host.inspect(side)[0], host.READY)
        path = host.endpoints(side)['receiver']
        moved = path.with_suffix('.原端点')
        path.rename(moved)
        try:
            host.check_endpoint(moved, Path('/proc') / str(child.pid))
            with socket.socket(socket.AF_UNIX) as foreign_unix:
                foreign_unix.bind(str(path))
                path.chmod(0o600)
                code, detail = host.inspect(side)
                self.assertEqual(code, host.BROKEN)
                self.assertIn('无法连接当前宿主套接字监听', detail)
                foreign_unix.listen()
                code, detail = host.inspect(side)
                self.assertEqual(code, host.BROKEN)
                self.assertIn('由其他进程监听', detail)
                self.assertIsNone(child.poll())
                self.assertIsNone(provider.poll())
                self.assertEqual({path: path.read_bytes() for path in logs}, logs)
        finally:
            moved.replace(path)
        with redirect_stdout(StringIO()):
            self.assertEqual(host.stop(side), 0)


if __name__ == '__main__':
    unittest.main()
