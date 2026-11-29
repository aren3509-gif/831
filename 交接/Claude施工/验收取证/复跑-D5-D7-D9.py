"""实际 CLI 与本地收件校验入口的隔离对照；不触达平台、真实课堂、start 或 save。"""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import runpy
import sys

common = runpy.run_path(str(Path(__file__).with_name('复跑-D6-D8.py')))
SOURCE, HEAD, STAMP, PYSYS, run, git, load = [common[k] for k in ('SOURCE','HEAD','STAMP','PYSYS','run','git','load')]


def lookup(service, identity):
    try:
        return service.lookup(identity)['status']
    except ValueError as exc:
        return str(exc)


def put_fixture(root, receiver, gate):
    service = receiver.Service.__new__(receiver.Service)
    service.db = root/'proofs-test.sqlite3'
    receiver.prepare(service.db)
    key = 'release:1:1'
    # Generate real PNG bytes, using simple solid colors to keep the fixtures tiny.
    originals = [gate.margins.encode_rgba(15, 15, [bytes((30*i,20,40,255))*15 for _ in range(15)])
                 for i in range(1,3)]
    body = '[测试] 两张图\n![一](测试/原图一.png)\n![二](测试/原图二.png)'
    attachments = [dict(path=pos.group(2), sha256=receiver.sha(raw),start=pos.start(),end=pos.end())
                   for raw,pos in zip(originals, gate.IMAGE.finditer(body), strict=True)]
    wire = receiver.encoded(dict(text=gate.printable(body, 1, 1), attachments=attachments))
    identity = dict(key=key, side='GPT', reservation='synthetic-1', payloadSHA256=receiver.sha(wire),
                    eventSHA256='1'*64, releaseCommit='2'*40, remoteRef=receiver.BRANCH)
    receipt = dict(messageId='test-receiver-'+key, payloadSHA256=identity['payloadSHA256'],
                   displayedAttachments=attachments, delivered=True, noUnapprovedEvents=True)
    with closing(receiver.connection(service.db)) as con, con:
        con.execute('INSERT INTO delivery VALUES(?,?,?,?,?)', (key,receiver.encoded(identity),wire,STAMP,receiver.encoded(receipt)))
        con.executemany('INSERT INTO media VALUES(?,?,?,?)',
                        [(key,i,raw,'image/png') for i,raw in enumerate(originals)])
    return service, key, originals, wire, identity, receipt


def d5(receiver, service, key, originals, wire, identity):
    print('=== D5 本地单条读回对照 ===',flush=True)
    assert lookup(service, identity) == 'delivered'
    print('原仓内受控授权身份: delivered')
    for label, patch in (
            ('同号重发的另一授权', {'reservation':'synthetic-resend','eventSHA256':'3'*64}),
            ('分叉缓存的另一放行提交及日志引用', {'releaseCommit':'4'*40,'remoteRef':'refs/heads/test-fork'}),
            ('另一平台线程、平台分支、放行时间及首末范围', {'threadId':'forked-thread','branchId':'forked-branch',
                 'releasedAtUTC':'2026-11-29T00:00:00+00:00','first':2,'last':5})):
        result = lookup(service, dict(identity,**patch))
        print(f'{label}: {result}')
        assert result == '查回请求不等于原持久授权身份'
    with closing(receiver.connection(service.db)) as con, con:
        con.execute('UPDATE media SET content=? WHERE key=? AND indexInMessage=1',(originals[0],key))
        con.commit()
        result=lookup(service,identity)
        print(f'同名错图（路径和图位保留，只换字节）: {result}')
        assert '实际附件数量、顺序或字节' in result
        con.execute('UPDATE media SET content=? WHERE key=? AND indexInMessage=1',(originals[1],key))
    assert lookup(service, identity) == 'delivered'
    print('平台线程、分支等附加字段被本地精确身份比较一律拒绝；本地身份没有这些字段，也没有平台正例。')


def d7(root, receiver, gate, service, key, originals, identity):
    print('=== D7 本地收件及实际显示核对、日报 CLI ===',flush=True)
    session = root/'发送闸门/会话/第01天.json'
    session.parent.mkdir(parents=True)
    releases = [dict(M=1, day=1, at=STAMP, 类型='讲解', 端='GPT'),
                dict(M=2, day=1, at=STAMP, 类型='讲解', 端='Claude')]
    session.write_text(json.dumps(dict(day=1, segments=[{}], releases=releases, state='closed'),ensure_ascii=False),encoding='utf-8')
    first_shot = '手机课堂记录/d7-测试-只见图一.png'
    second_shot = '手机课堂记录/d7-测试-原图二.png'
    (root/first_shot).write_bytes(originals[0])
    (root/second_shot).write_bytes(originals[1])
    report = root/'发送闸门/日报/第01天.md'

    def display(num, shot, result, more=(), expect=0):
        return run(root,PYSYS,'-B','发送闸门.py','显示核对','--天','1','--条',str(num),
                   '--截图',shot,'--结论',result,*more,expect=expect)

    def daily():
        run(root,PYSYS,'-B','发送闸门.py','日报','--天','1')
        result=report.read_text(encoding='utf-8').partition('## 手机显示')[2].partition('## 漏网问题')[0].strip()
        print(result)
        return result

    assert '第1、2条' in daily()
    assert lookup(service, dict(identity, key='release:1:2')) == 'unknown'
    print('本地单条只读查回（整条不存在）: unknown')
    with closing(receiver.connection(service.db)) as con, con:
        con.execute('DELETE FROM media WHERE key=? AND indexInMessage=1',(key,))
        con.commit()
        result=lookup(service,identity)
        print(f'本地单条只读查回（只缺第二张图）: {result}')
        assert '实际附件数量、顺序或字节' in result
    display(1,first_shot,'有缺',expect=1)
    display(1,first_shot,'有缺',('--说明','第2张图未显示'))
    out = daily()
    assert '第1条手机显示有缺：第2张图未显示' in out and '第2条' in out
    with closing(receiver.connection(service.db)) as con, con:
        con.execute('INSERT INTO media VALUES(?,?,?,?)',(key,1,originals[1],'image/png'))
    print(f'在同一原图位补回精确字节后本地查回: {lookup(service,identity)}')
    assert lookup(service,identity) == 'delivered'
    assert '第1条手机显示有缺：第2张图未显示' in daily()
    display(1,first_shot,'完整',expect=1)
    display(1,second_shot,'完整')
    assert '第1条手机显示有缺：第2张图未显示' in daily()
    display(2,second_shot,'完整')
    out = daily()
    assert '第1条手机显示有缺：第2张图未显示' in out and '平台显示待核' not in out
    print('同一幅文件可以登记至另一条，且原缺项在补原图和另登完整之后均仍存在。')
    return second_shot


def d9(root, gate, receiver, service, key, wire, identity, screenshot):
    print('=== D9 重复与历史原稿字节对照 ===',flush=True)
    display_store = root/'发送闸门/会话/显示核对/第01天.json'
    original = display_store.read_bytes()
    how_many = len(json.loads(original)['items'])
    for _ in range(2):
        run(root,PYSYS,'-B','发送闸门.py','显示核对','--天','1','--条','2','--截图',screenshot,'--结论','完整')
    assert display_store.read_bytes() == original
    print(f'重复同一截图登记: {how_many}→{how_many} 条，文件原字节不变')
    local_before=service.db.read_bytes()
    for _ in range(2):
        assert lookup(service,identity)=='delivered'
    assert service.db.read_bytes()==local_before
    print('重复本地只读核回两次：收件库原字节不变')
    with closing(receiver.connection(service.db)) as con, con:
        changed = wire.replace('[测试]'.encode(), '[测验]'.encode())
        assert changed != wire
        con.execute('UPDATE delivery SET wire=? WHERE key=?',(changed,key))
        con.commit()
        result=lookup(service,identity)
        print(f'本地收件原正文变动: {result}')
        assert '原持久授权' in result
        con.execute('UPDATE delivery SET wire=? WHERE key=?',(wire,key))
    assert lookup(service,identity)=='delivered'
    historical = gate.d1_feedback
    data = historical.appendix(root)
    assert data['sourceHashes']
    candidates = [name for name in data['sourceHashes'] if name.endswith('.txt') and '稿' in name]
    if candidates:
        original_name=candidates[0]
    else:
        original_name=next(iter(data['sourceHashes']))
    path=root/original_name
    content=path.read_bytes()
    assert hashlib.sha256(content).hexdigest()==data['sourceHashes'][original_name]
    print(f'固定 A1 历史附录及全部 {len(data["sourceHashes"])} 项来源原字节：通过')
    try:
        path.write_bytes(content+b'\n')
        historical.appendix(root)
    except ValueError as exc:
        print(f'仅改一份原件字节: {exc}')
        assert 'A1原始证据文件变化' in str(exc)
    else:
        raise AssertionError('变更历史原件应被拦')
    finally:
        path.write_bytes(content)
    assert historical.appendix(root)==data
    print('恢复原字节后固定附录重新通过。此验的是 A1 旧核答，不涵盖平台导入或平台历史免核。')


def main():
    with TemporaryDirectory(prefix='831-d5-d7-d9-') as tmp:
        root=Path(tmp)/'repo'
        git(Path(tmp),'clone','--quiet','--shared','--no-checkout',str(SOURCE),str(root))
        git(root,'checkout','--quiet','--detach',HEAD)
        git(root,'remote','remove','origin')
        assert not git(root,'remote')
        print(f'隔离基准 {git(root,"rev-parse","HEAD")}；无远端')
        sys.path.insert(0,str(root/'发送闸门/本地宿主'))
        import 受控收件 as receiver
        gate=load(root/'发送闸门.py','dut831')
        service,key,originals,wire,identity,_=put_fixture(root,receiver,gate)
        d5(receiver,service,key,originals,wire,identity)
        screenshot=d7(root,receiver,gate,service,key,originals,identity)
        d9(root,gate,receiver,service,key,wire,identity,screenshot)


if __name__=='__main__':
    main()
