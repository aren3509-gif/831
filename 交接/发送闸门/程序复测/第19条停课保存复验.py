"""在本地裸仓逐个核日结模式、保存断点及同一提交的重新发布。"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import 保存与日志读回复验 as fixture
sys.path.insert(0,str(Path(__file__).resolve().parent/'全天演练'))
import 受控收件 as receiver


def invoke(module, args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), patch.object(sys, 'argv', ['协作同步.py', *args]):
        module.main()
    return json.loads(out.getvalue())


def gate_run(gate, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = gate.main(list(args))
    if status:
        raise ValueError(out.getvalue())


def fails(fn, text):
    try:
        fn()
    except (RuntimeError, ValueError, OSError) as exc:
        assert text in str(exc), (text, str(exc))
    else:
        raise AssertionError(text)


def exercise(source, temporary, kind, waiting, fault):
    root, server = temporary/'仓外831', temporary/'本地远端'
    fixture.git(temporary, 'clone', '--quiet', '--no-local', str(source), str(root))
    fixture.init(server, bare=True)
    fixture.origin(root, server)
    fixture.git(root,'config','user.name','831 Local Ending Test')
    fixture.git(root,'config','user.email','local@example.invalid')
    with contextlib.chdir(root):
        sync = fixture.load(root/'协作同步.py', 'sync831_ending')
        gate = fixture.load(root/'发送闸门.py', 'gate831_ending')
    actor = 'GPT'
    stamp = sync.now()
    sync.write_lock(dict(holder=None, since=None, history=[]))
    sync.check = lambda: 1
    sync.print_brief = lambda: None
    gate.pending_submissions = lambda *a: (waiting, [])
    gate.waiting_submissions = lambda *a: waiting
    def gate_call(action, options, paths):
        # 对账算法由保存/日志专项覆盖；这里保留日结、收口、锁和发布的真实入口。
        if action == '对账':
            if '--写回执' in options:
                path = root/sync.GATE_RECEIPT
                data = json.loads(path.read_bytes()) if path.exists() else {'items': []}
                data['items'].append({'仓外对账边界':fixture.git(root,'rev-parse','HEAD')})
                fixture.write_json(path,data)
            return
        gate_run(gate,action,*options,*(value for p in sorted(paths) for value in ('--文件',p)))
    sync.gate_call = gate_call
    gate.save_session(dict(day=1,side=actor,state='open',segments=[{'开始前放行数':0,'at':stamp}],
                           releases=[dict(M=1,类型='事务',at=stamp)],receipts=[]))
    fixture.git(root,'add','-A')
    fixture.git(root,'commit','-qm','仓外测试起点')
    fixture.git(root,'push','--quiet','origin','HEAD:refs/heads/main')
    first = invoke(sync,['start','--actor',actor])['base']
    reason = '[测试]接手续存'
    if kind == '断线接管':
        # 上一检出已离线，第二次领取实际走有理由的接管命令。
        sync.SESSION_FILE.unlink()
        base = invoke(sync,['start','--actor',actor,'--takeover',reason])['base']
        event = dict(kind=kind, eventId=base, original=reason, verified=True)
    else:
        base = first
        words = '[测试]先停课'
        received = receiver.student(temporary, words, key='end')
        event = dict(kind=kind, eventId=received['id'], original=words, verified=True)
    token=sync.SESSION_FILE.read_text()
    bridge=SimpleNamespace(db=temporary/'收件.sqlite3',root=root,bare=server,e=gate.evidence,side=actor,
                           provider_call=lambda operation,payload: event.copy())
    def host(side, operation, payload):
        assert side==actor
        return receiver.Service.stop_event(bridge, operation, payload)
    gate.native_ok = host
    start_args = ['日结开始']
    if kind == '用户停课':
        start_args += ['--中停','--原话',event['original']]
    elif kind == '断线接管':
        start_args += ['--中停','--接管事件',event['eventId']]
    if waiting:
        fails(lambda:gate_run(gate,'日结开始'),'普通日结须先完成待核作答')
    if kind!='正常':
        with patch.object(bridge,'provider_call',return_value=dict(event,kind='无关事件')):
            fails(lambda:gate_run(gate,*start_args),'原端停课类别')
        with patch.object(bridge,'provider_call',return_value=dict(event,original='不符原件')):
            fails(lambda:gate_run(gate,*start_args),'停课输入' if kind=='用户停课' else '交割记录')
    gate_run(gate,*start_args)
    save = lambda commit, msg: ['save','--base',commit,'--actor',actor,'--message',msg]
    ordinary = invoke(sync,save(base,'仓外普通保存X'))
    x = ordinary['commit']
    assert fixture.git(server,'rev-parse','refs/heads/main')==x and sync.mine(sync.lock_at(x),actor)
    text = '### 给GPT的改进指令\n无待改项。\n\n### 今晚复习卡\n按已学范围复习。'
    draft = gate.SESS/'草稿/第01天/测试收口.md'
    draft.parent.mkdir(parents=True,exist_ok=True)
    draft.write_text('---\n类型：收口\n---\n提交 '+x+'\n'+text+'\n')
    session = gate.load_session(1)
    session['releases'].append(dict(M=2,类型='收口',at=stamp,草稿=gate.rel(draft),草稿SHA256=gate.sha_file(draft)))
    gate.save_session(session)
    args=save(x,'仓外释放Y')+['--release']+(['--stop'] if kind!='正常' else [])
    before = fixture.git(server,'rev-parse','refs/heads/main')
    fails(lambda:invoke(sync,args), '缺日报')
    assert before==fixture.git(server,'rev-parse','refs/heads/main')
    analysis='\n'.join(name+'：\n好的：暂无证据。\n不足：暂无证据。' for name in ('学生','讲课','系统'))+'\n改进指令：无待改项。'
    gate_run(gate,'日报','--分析',analysis)
    if kind!='正常':
        fails(lambda:invoke(sync,[x for x in args if x!='--stop']), '日结模式与已核实')
    dry=invoke(sync,args+['--dry-run'])
    assert dry['dryRun'] and fixture.git(root,'rev-parse','HEAD')==x
    pending = sync.SESSION_FILE.with_name('831-pending-save.json')
    if fault in ('提交前硬中断', '提交前键盘中断'):
        real_git = sync.git
        def stop_commit(*words):
            if words[0] == 'commit':
                if fault == '提交前硬中断':
                    os._exit(73)
                raise KeyboardInterrupt
            return real_git(*words)
        if fault == '提交前硬中断':
            pid = os.fork()
            if pid == 0:
                with patch.object(sync, 'git', stop_commit):
                    invoke(sync, args)
                os._exit(1)
            assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 73
            assert pending.is_file()
        else:
            with patch.object(sync, 'git', stop_commit):
                try:
                    invoke(sync, args)
                except KeyboardInterrupt:
                    pass
                else:
                    raise AssertionError('未中断')
            assert not pending.exists() and not real_git('diff', '--cached', '--name-only')
        assert real_git('rev-parse','HEAD') == x
    actual_push=sync.push_and_readback
    delivered=fault in ('已送达后丢回包','已送达且另一端已接手')
    def interrupted(commit):
        if delivered:
            actual_push(commit)
        raise OSError('模拟保存传输中断')
    with patch.object(sync,'push_and_readback',interrupted):
        fails(lambda:invoke(sync,args),'模拟保存传输中断')
    y=fixture.git(root,'rev-parse','HEAD')
    assert sync.SESSION_FILE.exists() and fixture.git(root,'rev-parse',y+'^')==x
    assert fixture.git(server,'rev-parse','refs/heads/main')==(y if delivered else x)
    fails(lambda:invoke(sync,args+['另一文件.txt']),'原保存参数')
    expected_remote=y
    if fault=='已送达且另一端已接手':
        other=temporary/'接手检出'
        fixture.git(temporary,'clone','-q','-b','main',str(server),str(other))
        fixture.git(other,'config','user.name','831 Local Takeover')
        fixture.git(other,'config','user.email','takeover@example.invalid')
        with contextlib.chdir(other):
            other_sync=fixture.load(other/'协作同步.py','sync831_other')
        other_sync.check=lambda:1
        other_sync.print_brief=lambda:None
        claimed=invoke(other_sync,['start','--actor','GPT'])
        expected_remote=claimed['base']
        assert other_sync.mine(other_sync.lock_at(expected_remote), 'GPT')
    if not delivered:
        sync.SESSION_FILE.write_text('错误持权凭据')
        fails(lambda:invoke(sync,args),'原持权')
        assert pending.exists() and fixture.git(server,'rev-parse','refs/heads/main')==x
        sync.SESSION_FILE.write_text(token)
    reply=invoke(sync,args)
    assert reply['nextBase']==expected_remote
    assert reply['commit']==y and reply['released'] and not sync.SESSION_FILE.exists()
    assert invoke(sync,args)==reply and fixture.git(server,'rev-parse','refs/heads/main')==expected_remote
    remote_session=json.loads(fixture.git(server,'show',y+':'+gate.rel(gate.session_path(1))))
    remote_report=fixture.git(server,'show',y+':发送闸门/日报/第01天.md')
    lock=json.loads(fixture.git(server,'show',y+':授课权.json'))
    assert remote_session['state']=='closed' and remote_session['日结完成至']==2
    assert lock['holder'] is None and lock['history'][-1]['event']=='release'
    if kind!='正常':
        assert event['original'] in remote_report and event['eventId'] in remote_report
    assert all(ref in remote_report for ref in waiting)
    assert not fixture.git(root,'status','--porcelain')
    assert gate.sha_file(root/gate.RUNTIME)==gate.sha_file(source/gate.RUNTIME)
    return dict(停课=kind,待核=waiting,中断=fault,X=x,Y=y,实际接管前像=first if kind=='断线接管' else None,远端最新=expected_remote,重试后同一提交=True,本段已关=True,锁已释放=True)


def isolated_case(work):
    source, args = work
    with tempfile.TemporaryDirectory(prefix='831-closing-case-') as temp:
        return exercise(source, Path(temp), *args)


if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    fixture.configure_git()
    source=Path(sys.argv[1]).resolve()
    cases=[('正常',[],'提交后未推送'),('用户停课',[],'已送达后丢回包'),
           ('用户停课',['测试收稿一'],'提交后未推送'),('断线接管',['测试接管收稿'],'已送达且另一端已接手'),
           ('正常',[],'提交前硬中断'),('正常',[],'提交前键盘中断')]
    selected = 'HEAD' if not fixture.git(source,'status','--porcelain') else 'refs/handoff/当前程序'
    pin = fixture.git(source,'rev-parse',selected)
    with tempfile.TemporaryDirectory(prefix='831-ending-source-') as temporary:
        base = Path(temporary)
        frozen = base/'固定源'
        fixture.git(base,'clone','--quiet','--no-checkout','--no-local',str(source),str(frozen))
        fixture.git(frozen,'fetch','--quiet','--no-tags',str(source),pin)
        fixture.git(frozen,'checkout','--quiet','--detach',pin)
        for name in ('发送闸门.py','协作同步.py','发送闸门/规则.json','发送闸门/放行证据.py'):
            assert (source/name).read_bytes() == (frozen/name).read_bytes(), name
        with ProcessPoolExecutor(max_workers=2) as pool:
            rows=list(pool.map(isolated_case, ((frozen, args) for args in cases)))
    print(json.dumps(dict(隔离程序提交=pin,范围='仓外真实领权、接管、停课实收、日结、日报及Git释放回查。停课判断由独立输入接口夹具返回，受控收件端核SQLite原文或私有远端实际交割提交。测试会话、收稿队列、收口、开课资格和对账为组件边界。',结果=rows),ensure_ascii=False,indent=2))
