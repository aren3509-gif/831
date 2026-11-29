"""仓外只读验收。合成收件行只测试实际 831 校验器，不能证明平台或手机收件。"""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/workspace/831-施工')
HEAD = '01250db7394dc07a1c813165491fd3c4f314f935'
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, GIT_ALLOW_PROTOCOL='file')
STAMP = '2026-11-28T09:00:00+00:00'
PYSYS = sys.executable


def run(root, *args, expect=0):
    p = subprocess.run(args, cwd=root, env=ENV, capture_output=True, text=True)
    print(f'{shlex_join(args)} [退出 {p.returncode}]')
    if p.stdout:
        print(p.stdout.strip())
    if p.stderr:
        print(p.stderr.strip())
    assert p.returncode == expect, p.returncode
    return p.stdout.strip()


def shlex_join(args):
    return ' '.join(map(str, args))


def git(root, *args):
    p = subprocess.run(['git', *args], cwd=root, env=ENV, capture_output=True, check=True, text=True)
    return p.stdout.strip()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def lock(holder):
    return dict(holder=holder, since=STAMP,
                history=[dict(event='claim', actor=holder, at=STAMP, previousHolder=None, reason=None)],
                sessionHash='0'*64)


def d6(root, gate):
    print('=== D6 平台适配器现况及端别对照 ===')
    if any((Path('/run/831-native') / f'{side}.sock').exists() for side in ('GPT', 'Claude')):
        print('本机已有原生平台适配器，本脚本不触达')
    else:
        for side in ('GPT', 'Claude'):
            identity = dict(side=side, key='release:1:1', reservation='synthetic',
                            eventSHA256='0'*64, payloadSHA256='1'*64,
                            releaseCommit='2'*40, remoteRef=gate.evidence.BRANCH)
            try:
                gate.lookup_release_receipt(side, identity)
            except gate.evidence.EvidenceError as exc:
                print(f'原投递只读查询 {side}: {exc}')
                assert '待核独立来源：lookup-release' in str(exc)
            else:
                raise AssertionError('无适配器应停在待核独立来源')
    session = root/'发送闸门/会话/第01天.json'
    session.parent.mkdir(parents=True)
    shot = root/'手机课堂记录/d6-synthetic.txt'
    shot.write_text('[测试] 算法输入字节', encoding='utf-8')
    for number, (label, value) in enumerate((
            ('GPT', lock('GPT')), ('Claude', lock('Claude')), ('缺 holder', {}),
            ('未知端', lock('Other')), ('非字典', [])), 1):
        (root/'授课权.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        git(root, 'add', '授课权.json')
        git(root, '-c', 'user.name=831 test', '-c', 'user.email=test@example.invalid',
            'commit', '--quiet', '-m', '[测试] D6 锁样本')
        try:
            checked = gate.teaching_lock_at()['holder']
        except gate.evidence.EvidenceError as exc:
            print(f'{label} 独立锁校验：{str(exc).split(" 的 ", 1)[-1]}')
            assert number >= 3
        else:
            print(f'{label} 独立锁校验：{checked}')
            assert checked == label and number <= 2
        release = dict(M=number, day=1)
        if 'holder' in value:
            release['端'] = value['holder']
        session.write_text(json.dumps(dict(day=1, releases=[release])), encoding='utf-8')
        out = run(root, PYSYS, '-B', '发送闸门.py', '显示核对', '--天', '1', '--条', str(number),
                  '--截图', '手机课堂记录/d6-synthetic.txt', '--结论', '完整')
        assert '手机显示：完整' in out
    print('同一个显示核对入口对五类输入一律登记；独立授课权校验仅接受 GPT、Claude。')


def d8(root, gate, receiver):
    print('=== D8 本地整段收件实际校验器 ===')
    service = receiver.Service.__new__(receiver.Service)
    service.db = root/'d8-fixture.sqlite3'
    receiver.prepare(service.db)
    proofs, identities, bodies, media = [], [], [], []
    for num in range(1, 4):
        key = f'release:1:{num}'
        raw = f'[测试] 正确图{num}'.encode()
        media.append(raw)
        body = dict(text=gate.printable(f'[测试] 第{num}条', 1, num),
                    attachments=[dict(path='测试/同名图.png', sha256=receiver.sha(raw), start=0, end=1)])
        body_bytes = receiver.encoded(body)
        bodies.append(body_bytes)
        identity = dict(key=key, side='GPT', payloadSHA256=receiver.sha(body_bytes),
                        eventSHA256=('%d' % num)*64, releaseCommit=('%d' % num)*40,
                        remoteRef=receiver.BRANCH, reservation='synthetic-'+str(num))
        identities.append(identity)
        proofs.append(dict(messageId='test-receiver-'+key, payloadSHA256=identity['payloadSHA256'],
                           displayedAttachments=body['attachments'], delivered=True, noUnapprovedEvents=True))
    with closing(receiver.connection(service.db)) as con:
        def load_rows(missing=(), wrong=None, wrong_kind='图字节'):
            with con:
                con.execute('DELETE FROM media')
                con.execute('DELETE FROM delivery')
                for num, (identity, proof, body, raw) in enumerate(zip(identities, proofs, bodies, media), 1):
                    if num in missing:
                        continue
                    key = identity['key']
                    data = body.decode().replace('[测试]', '[测验]').encode() if num == wrong and wrong_kind == '正文' else body
                    picture = b'[test] wrong image' if num == wrong and wrong_kind == '图字节' else raw
                    con.execute('INSERT INTO delivery VALUES (?,?,?,?,?)',
                                (key, receiver.encoded(identity), data, STAMP, receiver.encoded(proof)))
                    con.execute('INSERT INTO media VALUES (?,?,?,?)', (key, 0, picture, 'image/png'))

        def batch(label):
            try:
                rows = receiver.received_range(con, 1, 0, proofs)
            except ValueError as exc:
                print(f'{label}: {exc}')
                return str(exc)
            print(f'{label}: {[x[0] for x in rows]}')
            return [x[0] for x in rows]

        def individual(num):
            try:
                result = service.lookup(identities[num-1])['status']
            except ValueError as exc:
                result = str(exc)
            print(f'单条只读查回第{num}条: {result}')
            return result

        load_rows()
        assert batch('全齐正确') == [1, 2, 3]
        load_rows(wrong=3)
        assert '实际附件数量、顺序或字节' in batch('只错第三条图')
        for wrong_kind, wanted in (('图字节', '实际附件数量、顺序或字节'), ('正文', '信封字节')):
            load_rows(missing=(2,), wrong=3, wrong_kind=wrong_kind)
            seen = batch(f'第2条整缺，第3条{wrong_kind}错')
            assert '应为 release:1:2，实为 release:1:3' in seen and wanted not in seen
            assert individual(1) == 'delivered'
            assert individual(2) == 'unknown'
            assert wanted in individual(3)
        load_rows(missing=(3,), wrong=2)
        assert '实际附件数量、顺序或字节' in batch('第2条图错，第3条整缺')


def main():
    with TemporaryDirectory(prefix='831-d6-d8-') as tmp:
        root = Path(tmp)/'repo'
        git(Path(tmp), 'clone', '--quiet', '--shared', '--no-checkout', str(SOURCE), str(root))
        git(root, 'checkout', '--quiet', '--detach', HEAD)
        git(root, 'remote', 'remove', 'origin')
        assert not git(root, 'remote')
        print(f'隔离基准 {git(root, "rev-parse", "HEAD")}；无远端')
        sys.path.insert(0, str(root/'发送闸门/本地宿主'))
        import 受控收件 as receiver
        gate = load(root/'发送闸门.py', 'dut831')
        d6(root, gate)
        d8(root, gate, receiver)
        run(root, PYSYS, '-B', '发送闸门/授课权结构回归.py', '-v')


if __name__ == '__main__':
    main()
