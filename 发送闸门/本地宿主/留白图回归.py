"""仓外确定性回归。许可和授权日志使用定值，准入投影、附件、SQLite 和浏览器走实际入口。"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
import zlib

import 受控收件 as receiver
from 闸门启动 import module


def png_chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def fixture_png(color, scanlines, before=(), after=(), *, depth=8):
    header = png_chunk(b'IHDR', struct.pack('>IIBBBBB', 8, 6, depth, color, 0, 0, 0))
    image = png_chunk(b'IDAT', zlib.compress(b''.join(b'\0' + row for row in scanlines)))
    return b'\x89PNG\r\n\x1a\n' + header + b''.join(before) + image + b''.join(after) + png_chunk(b'IEND', b'')


class PaddedDelivery(TestCase):
    def setUp(self):
        self.g = g = module(Path(__file__).resolve().parents[2] / '发送闸门.py', 'padding_regression_gate')
        g.extractor_keys()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        g.ROOT, g.OUTBOUND = root, root / '发送闸门/出站图'
        self.material = dict(materialId='m', stageId='s', activityId='a', audience='student', contentType='teaching',
                             sourceRefs=[dict(file='原件.json', jsonPointer='/text')])
        self.wide, self.plain = '资料/边线.png', '资料/空边.png'
        (root / '资料').mkdir()
        for name in (self.wide, self.plain):
            rows = [bytearray([255] * 48 * 4) for _ in range(32)]
            x = 0 if name == self.wide else 20
            rows[10][4*x:4*x+3] = bytes(3)
            (root / name).write_bytes(g.margins.encode_rgba(48, 32, rows))
        # 模拟另一台机器生成并提交的同一 PNG 像素流，固定已提交副本的精确字节。
        compress = g.margins.zlib.compress
        with patch.object(g.margins.zlib, 'compress', side_effect=lambda raw, level: compress(raw, 1)):
            canonical = g.outbound_copy(self.wide, create=True)['path']
        self.committed = {canonical: (root / canonical).read_bytes()}
        self.assertNotEqual(self.committed[canonical], g.margins.padded((root / self.wide).read_bytes())[0])
        self.start_patch(patch.object(g, 'head_bytes', side_effect=self.committed.get))
        self.body = '甲\n\n![一](D:/ChatGPT/831手册/带学系统/' + self.wide + ')\n\n乙\n\n![二](' + self.plain + ')\n\n![三](' + self.wide + ')'
        g.save_json('原件.json', dict(text=self.body))
        for file in (g.RUNTIME, '当前版本.json', '方案/30天任务配置.json', '系统状态.json'):
            g.save_json(file, {})
        g.save_json(g.REGISTRY, dict(materials=[self.material], activities=[dict(activityId='a', day=1)]))
        self.request = root / '请求.json'
        g.save_json(self.request, dict(action='release', audience='student', day=1, activityId='a', stageId='s',
                                       materialId='m', source='材料 m｜全部主字段'))
        self.permit = g.ClassroomAdmission(SimpleNamespace(inspect_current=lambda **_: dict(
            allowed=True, readOnly=True, studentFactsWritten=0)))
        g.SESS, g._GATE_MOD = root / '会话', self.permit
        self.start_patch(patch.object(g, 'rules_version', return_value='fixture'))
        self.register_figures([self.wide, self.plain])

    def start_patch(self, context):
        self.addCleanup(context.stop)
        return context.start()

    def register_figures(self, names):
        g = self.g
        rows = [dict(path=name, sha256=g.sha_file(self.root / name)) for name in names]
        g.save_json(g.FIGURES, dict(items=[dict(displayFiles=rows)]))
        g.save_json(g.ADMISSION_FILE, dict(approvedSourceHashes={
            name: g.sha_file(self.root / name) for name in (g.FIGURES, g.REGISTRY, '原件.json')}))

    def test_admission(self):
        g = self.g
        source = '材料 m｜全部主字段'
        self.assertEqual(g.admitted_equal(source, self.body, g.registry(), live=True, stage='s', day=1), [])
        result = self.permit.inspect_current(self.request)
        wide, plain, repeat = result['attachments']
        self.assertEqual([g.attachment_original(i)[0] for i in (wide, plain, repeat)],
                         [self.wide, self.plain, self.wide])
        self.assertNotEqual(wide['start'], repeat['start'])
        self.assertEqual(wide['path'], repeat['path'])
        self.assertEqual(set(plain), {'path', 'sha256', 'start', 'end'})
        for name in (self.wide, wide['path'], self.plain):
            self.assertEqual(result['projection']['files'][name], g.sha_file(self.root / name))
        self.register_figures([wide['path'], self.plain])
        hits = g.admitted_equal(source, self.body, g.registry(), live=True, stage='s', day=1)
        self.assertEqual([row['code'] for row in hits], ['F23'])
        with self.assertRaisesRegex(g.GateError, '登记图指纹不同'):
            self.permit.inspect_current(self.request)
        self.register_figures([self.wide, self.plain])
        (self.root / wide['path']).write_bytes((self.root / self.plain).read_bytes())
        with self.assertRaisesRegex(g.GateError, '已提交的精确字节不同'):
            self.permit.inspect_current(self.request)
        with self.assertRaisesRegex(g.GateError, '版本改变'):
            g.verify_release_projection(result['projection'], self.body, result['attachments'])
        self.committed[wide['path']] = (self.root / wide['path']).read_bytes()
        with self.assertRaisesRegex(g.GateError, '确定性生成结果不符'):
            self.permit.inspect_current(self.request)

    def test_transparent_samples_and_padding(self):
        margins = self.g.margins

        def trns(data):
            return png_chunk(b'tRNS', data)

        cases = [
            (0, b'\xff', b'\x00', b'\x80', (trns(b'\x00\xff'),),
             ('ffffff00', '000000ff', '808080ff')),
            (2, b'\xff\xf0\xe0', b'\x00\x00\x00', b'\xff\xf0\xe1', (trns(b'\x00\xff\x00\xf0\x00\xe0'),),
             ('fff0e000', '000000ff', 'fff0e1ff')),
            (3, b'\x00', b'\x02', b'\x01', (png_chunk(b'PLTE', b'\xff\xff\xff\x00\x11\x22\xff\xff\xff'),
                                             trns(b'\x00\x80')),
             ('ffffff00', 'ffffffff', '00112280')),
            (4, b'\xff\x00', b'\xff\xff', b'\x80\x20', (),
             ('ffffff00', 'ffffffff', '80808020')),
            (6, b'\xff\xff\xff\x00', b'\xff\xff\xff\xff', b'\x00\x11\x22\x20', (),
             ('ffffff00', 'ffffffff', '00112220')),
        ]
        for color, ground, edge, inner, chunks, colors in cases:
            with self.subTest(color=color):
                rows = [ground * 8] * 6
                rows[2] = edge + ground * 3 + inner + ground * 3
                original = fixture_png(color, rows, before=chunks)
                copy, offset = margins.padded(original)
                self.assertEqual(offset, (24, 12))
                self.assertTrue(margins.preserved(original, copy, offset))
                bg, border, interior = map(bytes.fromhex, colors)
                blank = b'\0' + bg * 56
                expected = [blank] * 30
                expected[14] = b'\0' + bg * 24 + border + bg * 3 + interior + bg * 27
                self.assertEqual(struct.unpack_from('>II', copy, 16), (56, 30))
                self.assertEqual(zlib.decompress(copy[41:-16]), b''.join(expected))

    def test_invalid_or_unsupported_png_fails_outbound(self):
        palette = png_chunk(b'PLTE', b'\xff\xff\xff\x00\x00\x00')
        trns = png_chunk(b'tRNS', b'\x00')
        corrupt = trns[:-1] + bytes([trns[-1] ^ 1])
        rows = [bytes(8)] * 6
        fixtures = [
            fixture_png(3, rows, (palette, corrupt)),
            fixture_png(3, rows, (palette, trns, trns)),
            fixture_png(3, rows, (palette,), (trns,)),
            fixture_png(3, rows, (trns, palette)),
            fixture_png(3, rows, (palette, png_chunk(b'tRNS', b'\0\0\0'))),
            fixture_png(3, [b'\x02' * 8] * 6, (palette, trns)),
            fixture_png(0, rows, (trns,)),
            fixture_png(0, rows, (png_chunk(b'tRNS', b'\x01\x00'),)),
            fixture_png(2, [bytes(24)] * 6, (png_chunk(b'tRNS', b'\0' * 5),)),
            fixture_png(2, [bytes(24)] * 6, (png_chunk(b'tRNS', b'\0' * 4 + b'\x01\0'),)),
            fixture_png(4, [bytes(16)] * 6, (trns,)),
            fixture_png(6, [bytes(32)] * 6, (trns,)),
            fixture_png(0, [bytes(16)] * 6, depth=16),
            fixture_png(0, rows, (png_chunk(b'acTL', struct.pack('>II', 1, 0)),)),
        ]
        for i, data in enumerate(fixtures):
            with self.subTest(fixture=i):
                (self.root / self.wide).write_bytes(data)
                with self.assertRaisesRegex(self.g.GateError, '图片格式无法核查留白'):
                    self.g.attachment_manifest(f'![图]({self.wide})')

    def test_repeat_reuses_generation_only_for_current_exact_bytes(self):
        g = self.g
        body = f'![一]({self.wide})\n\n![二]({self.wide})'
        with (patch.object(g.margins, 'padded', wraps=g.margins.padded) as generate,
              patch.object(g.margins, 'preserved', wraps=g.margins.preserved) as preserve,
              patch.object(g.margins, 'same_padded_png', wraps=g.margins.same_padded_png) as match):
            first, second = g.attachment_manifest(body)
            self.assertEqual((generate.call_count, preserve.call_count, match.call_count), (1, 1, 1))
        self.assertNotEqual(first['start'], second['start'])
        self.assertEqual(first['sha256'], second['sha256'])
        original = self.root / self.wide
        initial = original.read_bytes()
        other = (self.root / self.plain).read_bytes()

        def replace_source(name):
            original.write_bytes(other)
            return self.committed.get(name)

        with patch.object(g, 'head_bytes', side_effect=replace_source):
            _, second = g.attachment_manifest(body)
        self.assertEqual(second['path'], self.wide)
        self.assertEqual(second['sha256'], g.sha_bytes(other))
        original.write_bytes(initial)
        target = self.root / first['path']

        def replace_copy(name):
            current = target.read_bytes()
            target.write_bytes(other)
            return current

        with patch.object(g, 'head_bytes', side_effect=replace_copy):
            with self.assertRaisesRegex(g.GateError, '确定性生成结果不符'):
                g.attachment_manifest(body)

    def test_delivery_retry_readback(self):
        g = self.g
        service = receiver.Service.__new__(receiver.Service)
        service.root, service.screens, service.db = self.root, self.root, self.root / '收件.sqlite3'
        service.side, service.layout_gate = 'GPT', g
        receiver.prepare(service.db)
        server = ThreadingHTTPServer(('127.0.0.1', 0), service.handler())
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        service.origin = 'http://127.0.0.1:' + str(server.server_port)
        key, head = 'release:1:1', '1' * 40
        wire = dict(text=g.printable(self.body, 1, 1), attachments=self.permit.inspect_current(self.request)['attachments'])
        deadline = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        record = dict(day=1, M=1, 类型='讲解', 宿主预留='fixture', teachingDeadlineUTC=deadline)
        event = dict(key=key, kind='release', record=record, body=self.body)
        service.ledger = SimpleNamespace(root=self.root, read=lambda **_: (head, [event]))
        self.start_patch(patch.object(receiver, 'git', return_value=head))

        def authorize(attachments):
            content = dict(wire, attachments=attachments)
            record['投递SHA256'] = g.evidence.digest(content)
            with closing(receiver.connection(service.db)) as con, con:
                con.execute('INSERT OR REPLACE INTO reservation VALUES (?,?,?)', (key, 'fixture', receiver.encoded(content)))
                con.execute('INSERT OR REPLACE INTO reservation_clock VALUES (?,?)', (key, deadline))
            return dict(key=key, reservation='fixture', wire=content, remoteRef=receiver.BRANCH, remoteHead=head,
                        eventSHA256=g.evidence.digest(event), teachingDeadlineUTC=deadline)

        attachments = wire['attachments']
        for wrong in (list(reversed(attachments)), [dict(attachments[0], start=0), *attachments[1:]],
                      [dict(attachments[0], path=self.plain), *attachments[1:]],
                      [*attachments[:2], dict(attachments[2], 原图SHA256='0' * 64)],
                      [*attachments[:2], dict(attachments[2], 留白=list(map(float, attachments[2]['留白'])))]):
            with self.assertRaisesRegex(ValueError, '原文图位'):
                service.deliver(authorize(wrong))
        with closing(receiver.connection(service.db, True)) as con:
            self.assertEqual(con.execute('SELECT count(*) FROM delivery').fetchone(), (0,))
        payload = authorize(attachments)
        identity = dict(key=key, side='GPT', reservation='fixture', eventSHA256=payload['eventSHA256'],
                        payloadSHA256=g.evidence.digest(wire), releaseCommit=head, remoteRef=receiver.BRANCH)
        with patch.object(service, 'render', side_effect=RuntimeError('模拟浏览器中断')):
            with self.assertRaisesRegex(RuntimeError, '模拟浏览器中断'):
                service.deliver(payload)
        self.assertEqual(service.lookup(identity)['status'], 'unknown')
        receipt = service.deliver(payload)
        self.assertEqual(service.deliver(payload), receipt)
        self.assertEqual(service.lookup(identity)['receipt'], receipt)
        with closing(receiver.connection(service.db, True)) as con:
            self.assertEqual(len(receiver.received_range(con, 1, 0, [receipt])), 1)
        display = receiver.read(self.root / 'release-1-1.显示读回.json')
        self.assertEqual(set(display['widths']), {str(width) for width in g.WIDTHS})
        self.assertEqual(display['confirmedImages'], 3)
        previous = dict(key=key, eventSHA256=payload['eventSHA256'], payloadSHA256=identity['payloadSHA256'],
                        messageId=receipt['messageId'])
        follow = dict(text=g.printable('后续测试', 1, 2), attachments=[])
        request = dict(key='release:1:2', approvedHead=head, state=dict(runtimeSHA256=g.sha_file(self.root / g.RUNTIME)),
                       wire=follow, intent=dict(type='讲解'), teachingDeadlineUTC=deadline, previousImageExpectation=previous)
        service.provider_call = lambda operation, p: dict(verified=True, payloadSHA256=g.evidence.digest(p['wire']),
                                                          reservationId='next', teachingDeadlineUTC=deadline)
        readback = service.reserve(request)['previousImageReadback']
        self.assertEqual(g.verified_previous_images(event, previous, readback)['displayedAttachments'], attachments)
        for wrong in (list(reversed(attachments)), [dict(attachments[0], 原图=self.plain), *attachments[1:]]):
            with self.assertRaises(g.GateError):
                g.verified_previous_images(event, previous, dict(readback, displayedAttachments=wrong))
        # 早于留白改版的四字段回执，仍按当时的原信封只读核回。
        old = [dict(path=source, sha256=digest, start=row['start'], end=row['end'])
               for row in attachments for source, digest in [g.attachment_original(row)]]
        old_identity = dict(previous, payloadSHA256=g.evidence.digest(dict(wire, attachments=old)))
        old_readback = dict(identity=old_identity, readOnly=True, displayedAttachments=old)
        self.assertEqual(g.verified_previous_images(event, old_identity, old_readback), old_readback)


if __name__ == '__main__':
    main()
