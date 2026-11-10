"""仅用已安装官方组件读取两会话；只保存用户/助手可见正文及附件身份。"""
from pathlib import Path
import argparse, hashlib, json, runpy, sys
sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
B = H.parents[2]
reader = runpy.run_path(str(B/'方案/系统维护/20261109-教学训练重设计R10/会话读取/official_thread_reader.py'))

def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--exe',required=True); parser.add_argument('--transport',choices=['proxy','stdio'],default='stdio')
    a=parser.parse_args()
    r=reader['Reader'](a.exe,a.transport)
    try:
        r.call('initialize',dict(clientInfo=dict(name='831_two_chat_readonly_handoff',version='1.0.0'),capabilities=dict(experimentalApi=True)))
        r.send(dict(method='initialized',params={}))
        for label,tid in [('原会话','01a1ab80-6755-7e13-8cde-d8df9e498bbb'),('本会话','01a1c13e-a2f8-7052-9957-5a20e820c8ef')]:
            before=r.call('thread/read',dict(threadId=tid,includeTurns=False))['thread']
            turns=[]; cursor=None; pages=0
            while True:
                params=dict(threadId=tid,limit=10,sortDirection='asc',itemsView='full')
                if cursor:params['cursor']=cursor
                page=r.call('thread/turns/list',params); pages+=1
                for turn in page.get('data',[]):
                    msgs=[]
                    for item in turn.get('items',[]):
                        if item.get('type') not in ('userMessage','agentMessage'): continue
                        m=reader['text_item'](item)
                        if item.get('content') is not None:m['content']=item['content']
                        msgs.append(m)
                    turns.append(dict(id=turn.get('id'),status=turn.get('status'),startedAt=turn.get('startedAt'),completedAt=turn.get('completedAt'),messages=msgs,
                                      originalItemCount=len(turn.get('items',[])),pageFields={k:v for k,v in turn.items() if 'cursor' in k.lower() or 'hasmore' in k.lower()}))
                cursor=page.get('nextCursor')
                if not cursor:break
            after=r.call('thread/read',dict(threadId=tid,includeTurns=False))['thread']
            assert before['id']==after['id']==tid
            ids=[t['id'] for t in turns]; assert len(ids)==len(set(ids))
            doc=dict(label=label,thread={k:before.get(k) for k in ('id','name','cwd','status','createdAt','updatedAt','path')},
                     turns=turns,readOnly=True,methods=['initialize','thread/read','thread/turns/list'],pages=pages,nextCursor=None,
                     source='installed official codex app-server '+a.transport+'; all turns paginated; visible user/agent messages and user attachment metadata only',
                     excludes='reasoning, tool bodies, credentials and unrelated chats are not exported',afterRead={k:after.get(k) for k in ('id','status','updatedAt')},
                     unchangedStoredUpdateTime=before.get('updatedAt')==after.get('updatedAt'))
            dest=H/'原始会话'/label/'官方可见消息.json'; save(dest,doc)
            print(json.dumps(dict(label=label,threadId=tid,turns=len(turns),messages=sum(len(t['messages']) for t in turns),pages=pages,
                                  sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),unchanged=doc['unchangedStoredUpdateTime']),ensure_ascii=False),flush=True)
    finally:r.close()

if __name__=='__main__':main()
