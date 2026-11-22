"""只复验精确保存、已送达后继和提交前中断。使用轻量仓外 Git。"""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import 保存与日志读回复验 as fixture


def local_repositories(source, work):
    client = fixture.init(work / '本地检出')
    remote = fixture.init(work / '受控远端', bare=True)
    fixture.origin(client, remote)
    shutil.copyfile(source / '协作同步.py', client / '协作同步.py')
    with contextlib.chdir(client):
        sync = fixture.load(client / '协作同步.py', 'ending_independent')
    stamp = sync.now()
    token = '仅仓外定点保存试验'
    lock = dict(holder='GPT', since=stamp, sessionHash=sync.token_hash(token),
                history=[dict(event='claim', actor='GPT', at=stamp)])
    sync.write_lock(lock)
    sync.SESSION_FILE.write_text(token)
    add_commit(client, '试验基准')
    base = fixture.git(client, 'rev-parse', 'HEAD')
    fixture.git(client, 'push', '--quiet', 'origin', base + ':refs/heads/main')
    return client, remote, sync, lock, base


def add_commit(repo, message):
    fixture.git(repo, 'add', '-A')
    fixture.git(repo, 'commit', '--quiet', '-m', message)
    return fixture.git(repo, 'rev-parse', 'HEAD')


def capture(func):
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        func()
    return json.loads(text.getvalue())


def explicit_push_and_successor(source, work):
    repo, remote, sync, _, base = local_repositories(source, work)
    file = repo / '仓外观察.txt'
    file.write_text('第一次保存内容。')
    a = add_commit(repo, '固定保存 A')
    file.write_text('相同检出中随后写入的 B。')
    b = add_commit(repo, '后继保存 B')
    assert sync.push_and_readback(a) == a
    assert fixture.git(remote, 'rev-parse', 'refs/heads/main') == a != b
    assert fixture.git(repo, 'rev-parse', 'HEAD') == b
    fixture.git(repo, 'push', '--quiet', 'origin', b + ':refs/heads/main')
    fixture.git(repo, 'checkout', '--quiet', '--detach', a)
    request = SimpleNamespace(base=base, actor='GPT', message='固定保存 A',
                             release=False, stop=False, files=[file.name], dry_run=False)
    record = dict(request=sync.save_request(request), tree=fixture.git(repo, 'rev-parse', a + '^{tree}'),
                  checks=1, commitMessage='固定保存 A')
    pending = sync.SESSION_FILE.with_name('831-pending-save.json')
    sync.store_save(pending, record)

    def no_push(*_):
        raise AssertionError('已送达且有真实后继时不能推送')

    with patch.object(sync, 'push_and_readback', no_push):
        result = capture(lambda: sync.retry_save(request, pending))
        repeated = capture(lambda: sync.retry_save(request, pending))
    assert result == repeated and result['commit'] == a and result['nextBase'] == b
    assert fixture.git(remote, 'rev-parse', 'refs/heads/main') == b
    assert fixture.git(repo, 'rev-parse', 'HEAD') == a
    assert not fixture.git(repo, 'status', '--porcelain')
    return dict(已精确推送=a, 独立后继=b, 精确推送没有送B=True, 后继重试只读=True,
                重试保同一A=True, 原检出HEAD未移位=True)


def interrupted_commit(source, work, hard):
    repo, remote, sync, lock, base = local_repositories(source, work)
    file = repo / '仓外观察.txt'
    file.write_text('中断前原始待保存内容。')
    actual = file.read_bytes()
    original_lock = (repo / sync.LOCK).read_bytes()
    request = SimpleNamespace(base=base, actor='GPT', message='中断恢复试验', release=not hard,
                             stop=False, files=[file.name], dry_run=False)
    sync.check = lambda: 1
    real_git = sync.git
    pending = sync.SESSION_FILE.with_name('831-pending-save.json')

    def stop_at_commit(*words):
        if words[0] == 'commit':
            if hard:
                os._exit(73)
            assert json.loads((repo / sync.LOCK).read_bytes())['holder'] is None
            raise KeyboardInterrupt
        return real_git(*words)

    if hard:
        pid = os.fork()
        if pid == 0:
            with patch.object(sync, 'git', stop_at_commit):
                sync.commit_save(request, lock, {file.name})
            os._exit(1)
        assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 73 and pending.is_file()
    else:
        try:
            with patch.object(sync, 'git', stop_at_commit):
                sync.commit_save(request, lock, {file.name})
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError('预期的提交前中断未触发')
        assert not pending.exists() and not real_git('diff', '--cached', '--name-only')
    assert real_git('rev-parse', 'HEAD') == base
    assert fixture.git(remote, 'rev-parse', 'refs/heads/main') == base
    assert file.read_bytes() == actual
    assert (repo / sync.LOCK).read_bytes() == original_lock and sync.mine(lock, 'GPT')
    if hard:
        proposed = json.loads(pending.read_bytes())['tree']
        result = capture(lambda: sync.retry_save(request, pending))
        assert real_git('rev-parse', result['commit'] + '^{tree}') == proposed
    else:
        result = capture(lambda: sync.commit_save(request, lock, {file.name}))
    assert not pending.exists()
    assert fixture.git(remote, 'rev-parse', 'refs/heads/main') == result['commit']
    assert real_git('show', '-s', '--format=%P', result['commit']) == base
    assert file.read_bytes() == actual
    assert sync.SESSION_FILE.is_file() is hard
    assert sync.lock_at(result['commit'])['holder'] == ('GPT' if hard else None)
    return dict(提交前原状态保留=True, 实际读回提交=result['commit'], 只提交一次=True,
                提交前准备记录恢复=hard, 释放权重试按原锁规则落地=not hard)


def main():
    fixture.configure_git()
    source = Path(sys.argv[1]).resolve()
    digest = hashlib.sha256((source / '协作同步.py').read_bytes()).hexdigest()
    assert digest == '808c463544b9f56ffc1e5c750007606c42e12a64bfbaa6ed7f04f3f3db2e100b'
    with tempfile.TemporaryDirectory(prefix='831-ending-independent-') as directory:
        work = Path(directory)
        sub = [work / name for name in ('按提交推送并只读后继', '硬中断', '键盘中断')]
        for path in sub:
            path.mkdir()
        cases = {
            'A与B精确推送和后继只读': explicit_push_and_successor(source, sub[0]),
            '提交前硬中断': interrupted_commit(source, sub[1], True),
            '提交前键盘中断': interrupted_commit(source, sub[2], False),
        }
    print(json.dumps(dict(
        协作同步SHA256=digest, 通过=True, 实测=cases,
        范围='真实协作保存、Git命令和仓外裸库；提交打断为指定在Git提交前的组件故障；安装自检边界用夹具。'),
        ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
