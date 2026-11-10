"""核可见消息/逐轮原文/逐条承接、附件、冻结和本轮系统未改；不改系统。"""
from pathlib import Path
import argparse, hashlib, json, sys
sys.dont_write_bytecode=True
H=Path(__file__).resolve().parent
B=H.parents[2]
EXCLUDED={'交接冻结清单.json','交接覆盖核验.json','当前接续核验.json','交接独立复核.json','最终交接验收.json'}
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def members():return {p.relative_to(H).as_posix():sha(p) for p in H.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name not in EXCLUDED}

def inspect(construction=False):
    checks=[];counts={}
    def test(name,ok,detail=None):checks.append(dict(name=name,passed=bool(ok),detail=detail))
    for label in ['原会话','本会话']:
        folder=H/'原始会话'/label;doc=load(folder/'官方可见消息.json')
        users=load(folder/'用户消息.json');agents=load(folder/'助手可见回复.json');index=load(folder/'逐轮索引.json')
        users2=[];agents2=[]
        for ti,turn in enumerate(doc['turns'],1):
            ref=f'T{ti:03d}';lines=[f'# {label} {ref}',f"turnId: {turn['id']}",f"status: {turn['status']}",'']
            for mi,msg in enumerate(turn['messages'],1):
                row=dict(ref=f'{label}-{ref}-M{mi:03d}',turnId=turn['id'],messageId=msg['id'],type=msg['type'],phase=msg.get('phase'),originalText=msg['text'],content=msg.get('content'))
                (users2 if msg['type']=='userMessage' else agents2).append(row)
                lines.extend([f"## {row['ref']} {msg['type']} {msg.get('phase') or ''}",msg['text'] or '', ''])
            actual=H/'逐轮原文'/label/(ref+'.md')
            test(f'{label}/{ref}逐轮正文与官方可见消息等值',actual.is_file() and actual.read_text(encoding='utf-8')=='\n'.join(lines))
            test(f'{label}/{ref}无未取回消息页',not turn.get('pageFields'),turn.get('pageFields'))
        test(label+'用户与助手提取逐条等值',users==users2 and agents==agents2)
        test(label+'全轮次索引完整且官方分页结束',len(index)==len(doc['turns']) and len({t['id'] for t in doc['turns']})==len(doc['turns']) and doc['nextCursor'] is None)
        test(label+'只读官方读取且存储更新时间未改',doc['readOnly'] is True and doc['unchangedStoredUpdateTime'] is True and 'thread/read' in doc['methods'])
        table=load(H/(label+'逐条承接核对.json'))
        if isinstance(table,dict):table=table.get('items',table.get('entries',table.get('messages',[])))
        byref={row['ref']:row for row in table}
        bad=[u['ref'] for u in users if u['ref'] not in byref or byref[u['ref']].get('originalText')!=u['originalText']]
        test(label+'用户逐条承接无缺漏无重复且原文逐字相同',len(table)==len(byref)==len(users) and not bad,dict(count=len(users),bad=bad))
        counts[label]=dict(turns=len(doc['turns']),users=len(users),agents=len(agents))
    attachment_issues=[]
    for row in load(H/'附件留存清单.json'):
        if row['available'] and (not (B/row['file']).is_file() or sha(B/row['file'])!=row['sha256']):attachment_issues.append(row['ref'])
    test('实际附件留存字节一致',not attachment_issues,attachment_issues)
    frozen=load(H/'交接冻结清单.json')
    test('全部交接正文及脚本与冻结清单一致',members()==frozen['files'])
    if construction:
        baseline=load(H/'系统未改基线.json');drift=[f for f,s in baseline['files'].items() if not (B/f).is_file() or sha(B/f)!=s]
        test('本次交接未改现行系统及事实',not drift,dict(files=len(baseline['files']),drift=drift))
    return dict(passed=all(t['passed'] for t in checks),checks=checks,counts=counts,constructionUnchangedCheck=construction,
                readOnly=True,formalStarted=False,studentFactsWritten=False,recoveryPerformed=False,
                boundary='覆盖与字节核验，不替代语义实审；未来合法更新不由本包旧基线否决，当前版本另核。')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--construction',action='store_true');a=p.parse_args()
    if a.freeze:write(H/'交接冻结清单.json',dict(files=members(),boundary='仅本包冻结，非当前教学准入；不含自引用及另签回执'))
    result=inspect(a.construction)
    write(H/'交接覆盖核验.json',result)
    print(json.dumps(dict(passed=result['passed'],checks=len(result['checks']),counts=result['counts'],failed=[t for t in result['checks'] if not t['passed']]),ensure_ascii=False))
    sys.exit(0 if result['passed'] else 1)
