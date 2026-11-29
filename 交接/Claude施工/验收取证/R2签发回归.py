"""在临时数据库核实判后重领及改稿后重领。运行 python3 -B 本文件。"""
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root / '发送闸门/本地宿主'))
import 本地输入服务 as service


def check(side):
    with tempfile.TemporaryDirectory() as directory:
        run = Path(directory)
        provider = service.Provider(run, side)
        path = run / 'packet.json'
        packet = dict(写稿人='作者甲', 草稿='第01天/专项讲解.md',
                      草稿SHA256=service.sha('第一版'.encode()))
        path.write_text(json.dumps(packet, ensure_ascii=False), encoding='utf-8')

        def issue(who):
            return service.issue_review_number(run, path, who, '回归模型', '回归强度')

        first = issue('评阅乙')
        proof = provider.handle('verify-review', dict(reviewId=first, packetSHA256=service.sha(service.encoded(packet)),
            reviewer='评阅乙', model='回归模型', effort='回归强度', author='作者甲', reportSHA256=service.sha(b'review')))
        assert proof['verified'] and proof['runId'] == first
        print(side, '首次签发及交回审单成功')
        for version, reviewer in [('第一版', '评阅乙'), ('第二版', '评阅乙'), ('第二版', '评阅乙（子代理）')]:
            packet['草稿SHA256'] = service.sha(version.encode())
            path.write_text(json.dumps(packet, ensure_ascii=False), encoding='utf-8')
            try:
                issue(reviewer)
            except ValueError as exc:
                assert str(exc) == '该审查者已对本稿给过结论，改稿或重审须换人', exc
                print(side, version, reviewer, str(exc))
            else:
                raise AssertionError('应拒绝重领')
        assert issue('评阅丙') != first
        with sqlite3.connect(provider.db) as db:
            assert db.execute('select count(*) from review_number').fetchone()[0] == 2
        print(side, '改稿后换人签发成功，数据库只含两个已签发号码')


if __name__ == '__main__':
    print('程序基线', subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'], text=True).strip())
    for endpoint in ('GPT', 'Claude'):
        check(endpoint)
