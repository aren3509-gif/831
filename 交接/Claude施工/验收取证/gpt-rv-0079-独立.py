from contextlib import closing
import difflib
import hashlib
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

V4 = Path('/workspace/scratch/831-D78修复-v4')
V3 = Path('/workspace/scratch/831-D78修复-v3')
BASE = 'edb9d00a330f37287f5a53f7c13cf5843b421f01'
MAIN = Path('/workspace/831-施工')
RECV = Path('发送闸门/本地宿主/受控收件.py')
OBS = Path('发送闸门/本地宿主/观测输入.py')
RUNS = Path('/tmp') / f'831-gate-runs-{os.getuid()}'
BORROW = RUNS / 'rv0065-2kdx4iqr/origin.git/objects'
AT = '2026-11-28T09:01:00+00:00'
DEADLINE = '2026-11-28T09:10:00+00:00'
SHA = 'a1f6936dc3e035c56cd83050ad366126230076e0e4786ca706a8f94f4ecd0df8'
ENV = {key: value for key, value in os.environ.items()
       if not key.startswith('GIT_') and key not in ('PYTHONPATH', 'PYTHONSTARTUP', 'GH_TOKEN', 'GITHUB_TOKEN', 'SSH_AUTH_SOCK')}
ENV.update(GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
           GIT_AUTHOR_NAME='D8 independent fixture', GIT_AUTHOR_EMAIL='d8@example.invalid',
           GIT_COMMITTER_NAME='D8 independent fixture', GIT_COMMITTER_EMAIL='d8@example.invalid')
os.environ.clear()
os.environ.update(ENV)


def git(root, *args, input=None):
    return subprocess.check_output(['git', *args], cwd=root, text=True, input=input).strip()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def checkout(root, bare):
    git(root.parent, 'clone', '--quiet', '--no-checkout', '--shared', str(V4), str(root))
    git(root, 'remote', 'set-url', 'origin', str(bare))
    git(root, 'sparse-checkout', 'set', '--no-cone', '--stdin', input='\n'.join((
        '/发送闸门.py', '/发送闸门/*.py', '/发送闸门/本地宿主/',
        '/方案/课堂执行/*.py',
    ))+'\n')
    git(root, 'checkout', '--quiet', '--detach', BASE)
    assert git(root, 'status', '--porcelain') == ''


def readback(run, root, number):
    sys.path.insert(0, str(root / RECV.parent))
    import 受控收件 as receiver
    from 闸门启动 import module
    gate = module(root / '发送闸门.py', 'rv0079_gate')
    encoded = receiver.encoded
    db = run / '收件.sqlite3'
    runtime = root / receiver.RUNTIME
    session = root / '发送闸门/会话/第01天.json'
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runtime.write_bytes(encoded(dict(day=1, occupiedClock=dict(day=1, lastObservedAtUTC=AT))))
    session.parent.mkdir(parents=True, exist_ok=True)
    ledger = gate.evidence.Ledger(root)
    originals = {}
    head = None
    for n, side in ((1, 'GPT'), (2, 'Claude'), (3, 'GPT')):
        key = f'release:1:{n}'
        body = f'[测试] 第{n}条正文\n复习〔图一〕再证〔图二〕'
        if n == 2:
            body += '\n\n✅ 第1天·第2条\n\n✅ 第1天·第2条'
        media = tuple(f'合成样本 {n}/{i}'.encode() for i in range(2))
        attachments = [dict(path='合成.png', start=16+i*6, end=20+i*6, sha256=sha(raw)) for i, raw in enumerate(media)]
        wire = dict(text=gate.printable(body, 1, n), attachments=attachments)
        assert wire['text'] == body + f'\n\n✅ 第1天·第{n}条'
        payload = sha(encoded(wire))
        record = dict(day=1, M=n, 类型='讲解', 端=side, 宿主预留=f'original-{n}',
                      正文SHA256=sha(body.encode()), 投递SHA256=payload, teachingDeadlineUTC=DEADLINE)
        event = dict(schema=1, kind='release', key=key, body=body, record=record)
        head = ledger.append(event, head)
        identity = dict(key=key, side=side, reservation=record['宿主预留'], remoteRef=receiver.BRANCH,
                        releaseCommit=head, eventSHA256=sha(encoded(event)), payloadSHA256=payload)
        proof = dict(delivered=True, noUnapprovedEvents=True, messageId=f'test-{n}', payloadSHA256=payload,
                     displayedAttachments=attachments, teachingDeadlineUTC=DEADLINE, acceptedAtUTC=AT)
        originals[n] = (key, body, wire, media, event, identity, proof)
    assert ledger.read() == (head, [row[4] for row in originals.values()])
    session.write_bytes(encoded(dict(day=1, segments=[{'开始前放行数': 0}],
                                     releases=[row[4]['record'] for row in originals.values()],
                                     投递回执=[row[6] for row in originals.values()])))

    with subprocess.Popen([sys.executable, '-B', str(RECV), '服务', str(run), '--端', 'GPT'], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            ready, _, _ = select.select([process.stdout], [], [], 20)
            assert ready and process.stdout.readline().decode().strip() == str(run/'受控进程.json'), (
                process.stderr.read().decode() if process.poll() is not None else '监听启动超时')
            def observe(label, present=(1, 2, 3), wrong=0, *, footer=None, typo=False,
                        mixed=False, no_proof=False, broken_wire=False, source=1,
                        swap_identity=False, body_number=False):
                with closing(sqlite3.connect(db)) as con, con:
                    con.execute('DELETE FROM media')
                    con.execute('DELETE FROM delivery')
                    for n in present:
                        key, body, wire, media, _, identity, proof = originals[n]
                        if n == wrong:
                            text = body.replace('正文', '错文', 1) if typo else body
                            if body_number:
                                text = text.replace('第1天·第2条', '第1天·第8条', 1)
                            wire = dict(wire, text=text + footer.format(n=n))
                            if swap_identity:
                                first_identity = originals[1][5]
                                identity = dict(identity, eventSHA256=first_identity['eventSHA256'],
                                                releaseCommit=first_identity['releaseCommit'])
                            if mixed:
                                wire['attachments'] = list(reversed(wire['attachments']))
                                media = tuple(reversed(media))
                                identity = dict(identity, reservation='错误预约')
                            if no_proof:
                                proof = None
                        raw = b'{' if n == wrong and broken_wire else encoded(wire)
                        con.execute('INSERT INTO delivery VALUES (?,?,?,?,?)',
                                    (key, encoded(identity), raw, AT, encoded(proof) if proof else None))
                        for i, content in enumerate(media):
                            con.execute('INSERT INTO media VALUES (?,?,?,?)', (key, i, content, 'image/png'))
                watched = [db, session, runtime]
                before = [sha(path.read_bytes()) for path in watched]
                try:
                    answer = receiver.receiver_clock_input(run, 'GPT',
                        dict(day=1, operation='clock-observe', source=dict(release=source)))
                except ValueError as error:
                    answer = str(error)
                    assert not any(token in answer for token in ('[测试]', '复习', '再证', '错文', '❎'))
                else:
                    assert answer['source']['id'] == f'test-{source}'
                    assert answer['source'] == answer['parameters']['clock_observation']['evidence']['boundary']
                assert [sha(path.read_bytes()) for path in watched] == before
                print(f'{label} | {answer if isinstance(answer,str) else answer["source"]}', flush=True)
                if not wrong:
                    assert isinstance(answer, dict), answer
                if wrong:
                    assert isinstance(answer, str) and f'release:1:{wrong}' in answer
                    assert '已核：release:1:1。' in answer and '整条未收' in answer
                    if not swap_identity:
                        assert '信封字节与原放行不同' in answer
                return answer

            observe('GPT 正例', source=3)
            observe('Claude 同编号类尾标正例', source=2)
            base = '\n\n✅ 第1天·第9条'
            icon = '\n\n❎ 第1天·第9条'
            typo_issue = '受控收件正文与独立原放行不同：release:1:3（首个差异在第1行第9字符）；'
            for label, footer in (('原编号数值错', base), ('0077 成对反例', icon)):
                a = observe(label + ' A', (1, 3), 3, footer=footer, mixed=True)
                b = observe(label + ' B', (1, 3), 3, footer=footer, mixed=True, typo=True)
                if label == '0077 成对反例' and number == 3:
                    assert a == b
                else:
                    assert typo_issue in b and b.replace(typo_issue, '') == a
                for report in (a, b):
                    for probe in ('release:1:2（整条未收）', '信封附件项目、图位或顺序',
                                  '第1张顺序或字节不同', '第2张顺序或字节不同',
                                  '独立原放行冲突：release:1:3（reservation）'):
                        assert probe in report
            missing_sep = '\n✅ 第1天·第{n}条'
            pair_a = observe('一换行 A，正文正常', (1, 3), 3, footer=missing_sep, mixed=True)
            pair_b = observe('一换行 B，仅再改正文同一字符', (1, 3), 3, footer=missing_sep, mixed=True, typo=True)
            if number == 4:
                assert '末尾放行编号与独立原放行不同' in pair_a
                assert '边界不清' in pair_b and '实收全文首个差异在第1行第9字符' in pair_b
                assert typo_issue not in pair_b
            observe('外层尾标整段缺，正文另错', (1, 3), 3, footer='', typo=True, mixed=True)
            observe('Claude 类尾标留在正文内，外层原编号缺', (1, 2), 2, footer='')
            observe('Claude 类尾标照旧，外层换标记，正文另错', (1, 2), 2,
                    footer='\n\n❎ 第1天·第{n}条', typo=True)
            numbered_body = observe('Claude 正文内类尾标编号被改，外层编号原样', (1, 2), 2,
                                    footer='\n\n✅ 第1天·第{n}条', body_number=True)
            assert '正文与独立原放行不同：release:1:2（首个差异在第4行第8字符）' in numbered_body
            assert '末尾放行编号不同' not in numbered_body and '末尾放行编号与独立原放行不同' not in numbered_body
            bad_id = observe('同批缺条，实存项缺回执且两项独立身份被换', (1, 3), 3,
                             footer='\n\n✅ 第1天·第{n}条', no_proof=True, swap_identity=True)
            assert '缺呈现回执' in bad_id and 'eventSHA256、releaseCommit' in bad_id
            damaged = observe('信封不可解析，呈现回执也缺时仍能核独立项', (1, 3), 3,
                              footer='', mixed=True, no_proof=True, broken_wire=True)
            assert all(probe in damaged for probe in ('缺呈现回执', '信封格式不符',
                       '第1张顺序或字节不同', '第2张顺序或字节不同', 'reservation'))
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
    for name in ('受控收件','隔离','闸门启动','可见排版','受控小结许可'):
        sys.modules.pop(name, None)
    sys.path.pop(0)


def main():
    assert sha((V4/'.git/d8-evidence/D8四稿.patch').read_bytes()) == SHA
    print(f'四稿 SHA-256 {SHA}；基线 {BASE}；从既有隔离裸远端借用只读对象，稀疏检出', flush=True)
    assert BORROW.is_dir()
    before = subprocess.check_output(['git','show',f'b52f1328:{RECV}'], cwd=MAIN, text=True)
    after = (V4/RECV).read_text()
    delta = ''.join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                        fromfile=f'a/{RECV}', tofile=f'b/{RECV}'))
    with TemporaryDirectory(prefix='rv0079-index-') as index_path:
        env = ENV | {'GIT_INDEX_FILE': str(Path(index_path) / 'index')}
        subprocess.run(['git', 'read-tree', 'b52f1328'], cwd=MAIN, env=env, check=True)
        subprocess.run(['git', 'apply', '--cached', '--check', '-'], cwd=MAIN, env=env,
                       input=delta, text=True, check=True)
    print('b52f1328 三到四局部差分适用检查通过；未改施工检出', flush=True)
    for number, source in ((3, V3), (4, V4)):
        with TemporaryDirectory(dir=RUNS, prefix='rv0079-') as path:
            run = Path(path)
            root, bare = run/'checkout', run/'origin.git'
            git(run, 'init', '--quiet', '--bare', str(bare))
            (bare/'objects/info/alternates').write_text(str(BORROW)+'\n')
            checkout(root, bare)
            patch = source/f'.git/d8-evidence/D8{"三" if number==3 else "四"}稿.patch'
            git(root, 'apply', '--check', str(patch))
            git(root, 'apply', str(patch))
            git(root, 'diff', '--check')
            print(f'{number} 稿对象：'+' '.join(git(root, 'hash-object', str(file)) for file in (RECV, OBS)), flush=True)
            (run/'隔离副本.json').write_text('{"purpose":"gpt-rv-0079 synthetic local IPC"}')
            readback(run, root, number)


if __name__ == '__main__':
    main()
