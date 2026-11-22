"""只读判定前检及要求命令的中断现场。"""
import json
import os
import stat
from contextlib import closing

from 受控收件 import connection
from 闸门启动 import module
from 隔离 import RUNTIME, encoded, git, need, read, sha, sha_file

REQ='发送闸门/追加/课中新要求.json'
OPEN='.git/831-gate-open.json'


def load_optional(path):
    return read(path) if path.is_file() else None


def guard(root,kind,day):
    session=f'发送闸门/会话/第{day:02d}天.json'
    excluded={session,REQ} if kind=='新要求' else set()
    tracked=git(root,'diff','--no-renames','--name-only','-z','HEAD',bytes_out=True)
    extra=git(root,'ls-files','--others','--exclude-standard','-z',bytes_out=True)
    entries=[]
    for name in sorted({p.decode() for p in (tracked+extra).split(b'\0') if p}-excluded):
        path=root/name
        if path.is_symlink():
            entry=['link',os.readlink(path)]
        elif path.is_file():
            entry=[stat.S_IMODE(path.stat().st_mode),sha_file(path)]
        else:
            entry=['absent']
        entries.append([name,entry])
    local=['.git/831-teaching-session','.git/831-gate-pending.json']
    if kind=='新要求':
        local.append(OPEN)
    fixed=dict(worktree=sha(encoded(entries)),index=sha(git(root,'ls-files','--stage','-z',bytes_out=True)),
               local={p:sha_file(root/p) if (root/p).is_file() else None for p in local})
    if kind=='前检':
        return dict(fixed=fixed,opening=load_optional(root/OPEN))
    return dict(fixed=fixed,session=load_optional(root/session),requirements=load_optional(root/REQ))


def recorded(run,side,op,payload,event_id):
    path=run/'收件操作.jsonl'
    if not path.is_file():
        return False
    with path.open() as stream:
        for line in stream:
            row=json.loads(line)
            if (row.get('operation')==op and row.get('ok') is True and row.get('payloadSHA256')==sha(encoded(payload))
                    and row.get('sourceId')==event_id and row.get('side')==side):
                return True
    return False


def decide(run,kind,before,after,old,new,state,item,day,side,words):
    need(old['fixed']==new['fixed'],'上次操作以外的文件、暂存区或本地凭据已改变')
    mutable={'preflight'} if kind=='前检' else {'sessionSHA256','dirty'}
    need(all(encoded(before[k])==encoded(after[k]) for k in before if k not in mutable) and not after['pending'],
         '上次操作以外的课堂或远端状态已改变')
    if encoded(old)==encoded(new) and encoded(before)==encoded(after):
        return 'retry'
    event=state['openingEvent' if kind=='前检' else 'requirementEvent']
    original=words if kind=='前检' else item['words']
    with closing(connection(run/'收件.sqlite3',True)) as con:
        row=con.execute('SELECT id,at,body FROM student ORDER BY rowid DESC LIMIT 1').fetchone()
        need(row and row==(event['id'],event['atUTC'],original.encode()),'当前受控收件库最新原话不同')
    if kind=='前检':
        pre=new['opening'] or {}
        request=pre.get('request',{})
        need(pre.get('original')==event['id'] and request.get('day')==day and request.get('side')==side
             and request.get('words')==original and request.get('runtimeSHA256')==before['protected'][RUNTIME]
             and recorded(run,side,'preflight-open',request,event['id']),'前检缺本端原始请求与持久收件回执')
        gate=module(run/'checkout'/'发送闸门.py','recovered_open_gate')
        runtime=gate.runtime()
        expected={'request':request,'original':event['id']}
        if runtime.get('day',1)!=day:
            expected['carryover']=gate.day_carryover_preimage(runtime,runtime['occupiedClock'])
        need(encoded(pre)==encoded(expected),'前检带入的历史欠项与原运行账不同')
        return 'done'
    start,session=old['session'],new['session']
    need(isinstance(start,dict) and isinstance(session,dict) and start['day']==day and start['side']==side,
         '无法定位要求对应的原会话')
    base={k:v for k,v in start.items() if k!='待处置要求'}
    need(start.get('待处置要求') in (None,event['id']) and
         encoded(session) in (encoded(base),encoded(dict(base,待处置要求=event['id']))),
         '会话含本条原话以外的更改')
    scope=dict(类型=[v.strip() for v in item.get('types','').split(',') if v.strip()],禁用=item.get('禁止',[]),
               必含=item.get('必含',[]),取代=item.get('取代',''))
    need(recorded(run,side,'verify-user-requirement',dict(day=day,words=original,scope=scope),event['id']),
         '缺同一次原话和作用范围的独立核准回执')
    if encoded(old['requirements'])==encoded(new['requirements']) and session.get('待处置要求')==event['id']:
        return 'retry'
    prior=(old['requirements'] or {'items':[]})['items']
    rows=new['requirements']['items']
    need(len(rows)==len(prior)+1 and encoded(rows[:-1])==encoded(prior) and set(new['requirements'])=={'items'},
         '要求账含本条以外的改动')
    record=rows[-1]
    need(all(record.get(k)==v for k,v in scope.items()) and record['宿主原话号']==event['id'] and record['原话']==original
         and record['天']==day and record['登记端']==side and record['起始编号']==before['releases']+1
         and record['前缀SHA256']==sha(encoded(prior)) and recorded(run,side,'register-requirement-event',
             {k:v for k,v in record.items() if k!='宿主登记号'},record['宿主登记号']), '缺原要求的逐字登记凭据')
    return 'retry' if '待处置要求' in session else 'done'
