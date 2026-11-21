"""核对已隔离的历史错误。历史事实、原始审单和放行的效力均不由本模块改写。"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

RECEIPT = '发送闸门/追加/对账回执.json'
KINDS = ('独立新审','正常准入','3546条回放','装后核验')
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')
DIGEST = re.compile(r'[0-9a-f]{64}')


class CorrectionError(ValueError):
    pass


def require(test, message):
    if not test:
        raise CorrectionError(message)


def git(root, *args):
    result = subprocess.run(['git','--no-replace-objects','--no-optional-locks',*args],cwd=root,capture_output=True)
    require(result.returncode == 0, '无法核回历史纠正所需的Git对象或远端引用：'+args[0])
    return result.stdout


def resolve_tree(root, commit):
    return git(root,'rev-parse',commit+'^{tree}').decode().strip()


def changes(root, previous, current):
    return sorted(p.decode() for p in git(root,'diff','--no-renames','--name-only','-z',previous,current).split(b'\0') if p)


def item(root, tree, path):
    data=git(root,'ls-tree','-z',tree,'--',path).split(b'\0')
    if data==[b'']:
        return None
    require(len(data)==2 and not data[1], '纠正材料的路径匹配不唯一')
    mode,kind,object_id=data[0].split(b'\t',1)[0].split()
    require(kind==b'blob' and mode in (b'100644',b'100755'),'纠正材料须为普通文件')
    return {'mode':mode.decode(),'blob':object_id.decode(),'sha256':hashlib.sha256(git(root,'cat-file','blob',object_id.decode())).hexdigest()}


def corrective_material(path):
    # 自动恢复限于未来教学材料。课堂事实/收件、授课权、可信时钟和旧审单不属于这里。
    return (path.startswith('资料/教学备课/') and path.endswith(('.json','.md','.txt'))
            or re.fullmatch(r'发送闸门/备课/第\d+天/\d+-[^/]+\.md',path) is not None)


def facts(root, case):
    """从实际Git提交重新导出初始失败和每个依赖的前后像。"""
    target,preimage,repair=(case.get(k) for k in ('commit','parent','repair'))
    require(all(isinstance(x,str) and OID.fullmatch(x) for x in (target,preimage,repair)), '纠正记录的提交号无效')
    require(git(root,'rev-list','--parents','-n','1',target).decode().split()==[target,preimage],
            '指定的合法前像不是坏提交的唯一父提交')
    git(root,'merge-base','--is-ancestor',target,repair)
    git(root,'merge-base','--is-ancestor',repair,'HEAD')
    touched=changes(root,preimage,target)
    require(touched and all(corrective_material(p) for p in touched),
            '该提交涉及课堂事实、原回执、授课权或其他受保护状态，须由原可信纠正事务处理')
    after = git(root,'rev-list','--reverse','--parents',target+'..'+repair).decode().splitlines()
    require(after and after[-1].split()[0]==repair,'未找到隔离后的实际纠正提交')
    protected=json.loads(git(root,'show',preimage+':831-base-manifest.json'))['files']
    entries={}
    origin={}
    for path in touched:
        base=item(root,preimage,path)
        require(base is not None and protected.get(path,{}).get('sha256')==base['sha256'],
                '前像文件未由当时的正式基线保护')
        origin[path]=base
        entries[path]={'合法前像':base,'异常后像':item(root,target,path)}
    # 维护误改的失败见证可由Git本身复算：改保护文件却未配套更新基线、回执。
    require(item(root,preimage,'831-base-manifest.json')==item(root,target,'831-base-manifest.json')
            and item(root,preimage,RECEIPT)==item(root,target,RECEIPT),
            '原事件的失败不能由受保护材料和直接提交差分证明')
    dependencies=[]
    previous=target
    for line in after:
        oid,*parents=line.split()
        require(parents==[previous], '依赖历史包含合并或间断，不能自动隔离')
        changed=changes(root,previous,oid)
        require(all(p in touched or p==RECEIPT for p in changed),
                '依赖后继涉及其他状态，须独立调查其真实效果')
        require(oid==repair or RECEIPT not in changed,'中间依赖含单独保存回执，不能把它作为未经保存的材料覆盖')
        dependencies.append({'commit':oid,'parent':previous,'tree':resolve_tree(root,oid),'paths':changed})
        previous=oid
    for path,before in origin.items():
        require(item(root,repair,path)==before,'纠正后文件没有恢复到该异常提交自己的合法前像')
    require(changes(root,preimage,repair)==[RECEIPT],
            '纠正后的整个树须恢复原合法投影，课堂事实和原回执不能被覆盖')
    existing=git(root,'ls-tree','-z',preimage,'--',RECEIPT)
    old=json.loads(git(root,'show',preimage+':'+RECEIPT)) if existing else {'items':[]}
    new=json.loads(git(root,'show',repair+':'+RECEIPT))
    rows=new.get('items'); prior=old.get('items'); final=dependencies[-1]
    require(isinstance(rows,list) and isinstance(prior,list) and rows[:-1]==prior and len(rows)==len(prior)+1
            and new==dict(old,items=rows),'原回执被重写或纠正提交没有唯一新增正常回执')
    expected={p:item(root,repair,p)['sha256'] for p in final['paths'] if p!=RECEIPT}
    require(rows[-1].get('父提交')==final['parent'] and rows[-1].get('文件')==expected,
            '纠正提交新回执的父像或文件哈希不符')
    return {'commit':target,'parent':preimage,'repair':repair,'tree':resolve_tree(root,target),
            'parentTree':resolve_tree(root,preimage),'repairTree':resolve_tree(root,repair),
            'paths':touched,'files':entries,'dependencies':dependencies,'newReceipt':rows[-1]}


def get_anchor(root, target):
    require(isinstance(target,str) and OID.fullmatch(target),'纠正锚目标必须是完整提交号')
    branch='refs/heads/831历史纠正/'+target
    response=git(root,'ls-remote','--refs','origin',branch).decode().splitlines()
    if not response:
        return None
    require(len(response)==1,'纠正锚不唯一')
    commit,ref=response[0].split('\t')
    require(ref==branch and OID.fullmatch(commit),'纠正锚的远端引用无效')
    git(root,'fetch','--quiet','--no-tags','origin',commit)
    return commit


def verify_check(kind, observations):
    require(isinstance(observations,list) and observations and all(isinstance(r,dict) and r for r in observations),'纠正原始检查记录无效：'+kind)
    if kind=='独立新审':
        require(any(isinstance(r.get('reviewer'),str) and r['reviewer'].strip()
                    and r.get('decision')=='仅恢复今后投影' and isinstance(r.get('evidence'),list) and r['evidence']
                    for r in observations),'缺非作者实际观察及仅向后生效的审查意见')
        return
    require(len(observations)==1 and observations[0].get('exit')==0
            and DIGEST.fullmatch(str(observations[0].get('stdoutSHA256',''))),'原核验未实际正常退出或缺原输出指纹：'+kind)
    result=observations[0].get('result')
    require(isinstance(result,dict),'原核验输出不可解析：'+kind)
    if kind=='正常准入':
        require(result.get('allowed') is True and result.get('readOnly') is True and result.get('studentFactsWritten')==0,
                '恢复后原准入只读检查不准许当前投影')
    elif kind=='装后核验':
        require(result.get('passed') is True and result.get('baseId') and result.get('checkedFiles'),
                '恢复后手机装入基线检查失败')
    else:
        replay=result.get('全部材料准入回放',{})
        require(replay.get('requests')==3546 and replay.get('differenceCount')==0 and replay.get('passed') is True,
                '恢复后3546次准入回放存在差异或不全')


def read_anchor(root, target, known_anchor=None):
    """外部只追加链含失败见证、后续结案及真实检查原件，全程保留旧记录。"""
    anchor=get_anchor(root,target)
    require(anchor and (known_anchor is None or anchor==known_anchor),'历史纠正外部锚已缺失、改写或不匹配')
    line=git(root,'rev-list','--parents','-n','1',anchor).decode().split()
    require(len(line)==2,'纠正结案必须直接连接独立的原失败见证')
    failure=line[1]
    require(git(root,'rev-list','--parents','-n','1',failure).decode().split()==[failure],'失败见证必须是本案链起点')
    require(git(root,'ls-tree','--name-only','-z',failure)==b'finding.json\0','原失败见证混入其他文件')
    require(item(root,anchor,'finding.json')==item(root,failure,'finding.json'),'结案改写了原失败见证')
    finding=json.loads(git(root,'show',failure+':finding.json'))
    clear=json.loads(git(root,'show',anchor+':closure.json'))
    require(finding.get('disposition')=='原事件非法，禁止追认' and finding.get('failure')=='受保护材料直接改动，基线与回执未更新'
            and clear.get('disposition')=='今后投影已恢复，原事件仍非法','未按原失败和未来纠正分开结案')
    require(finding.get('commit')==clear.get('commit')==target and clear.get('failureAnchor')==failure,'纠正记录与原错误或原失败见证未绑定')
    actual=facts(root,clear)
    require(all(finding.get(k)==actual[k] for k in ('commit','parent','tree','parentTree','paths','files')),
            '失败见证的原提交、文件或合法前像不符')
    require(all(clear.get(k)==v for k,v in actual.items()),'纠正证据与依赖、恢复树或回执不符')
    reports=clear.get('checks')
    require(isinstance(reports,dict) and set(reports)==set(KINDS),'纠正缺正常准入、回放、装后核验或独立新审的原始证据')
    fixed=['finding.json','closure.json']
    for idx,kind in enumerate(KINDS):
        descriptor=reports[kind];name=f'checks/{idx}.json';fixed.append(name)
        blob=item(root,anchor,name)
        require(blob and isinstance(descriptor,dict) and descriptor.get('path')==name and descriptor.get('sha256')==blob['sha256'],
                '纠正检查原件或指纹不符：'+kind)
        report=json.loads(git(root,'show',anchor+':'+name))
        require(report.get('type')==kind and report.get('subject')==actual['repairTree']
                and report.get('target')==target,'检查原件的对象或实际观察缺失：'+kind)
        observations=report.get('observations')
        verify_check(kind,observations)
        if kind!='独立新审':
            output_name=f'checks/{idx}.stdout'
            fixed.append(output_name)
            output=item(root,anchor,output_name)
            require(output and output['sha256']==observations[0]['stdoutSHA256']
                    and json.loads(git(root,'show',anchor+':'+output_name))==observations[0]['result'],
                    '原程序标准输出与检查报告不一致：'+kind)
    listing=git(root,'ls-tree','-r','--name-only','-z',anchor).decode().split('\0')[:-1]
    require(sorted(listing)==sorted(fixed),'纠正外部锚的证据文件集合不符')
    return {'kind':'quarantined','commit':target,'parent':actual['parent'],'paths':actual['paths'],'tree':actual['tree'],
            'repair':actual['repair'],'repairTree':actual['repairTree'],'failureAnchor':failure,'anchor':anchor,
            'checks':{k:reports[k]['sha256'] for k in KINDS},
            'dependencies':[d['commit'] for d in actual['dependencies']]}


def verify_decision(row, canonical, verify):
    keys=set(canonical)
    require(all(row.get(k)==value for k,value in canonical.items()) and set(row)==keys|{'side'},'保存的纠正记录不能替换外部见证')
    # 此调用由受保护的受信服务验证签发者、独审原件、查见正常检查运行、首个合法前像。
    result=verify(row['side'],'verify-historical-correction',row)
    digest=hashlib.sha256(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    require(result.get('boundPayloadSHA256')==digest and result.get('disposition')=='prospective-only'
            and result.get('findingAnchor')==row['failureAnchor'] and result.get('reviewedAnchor')==row['anchor']
            and result.get('lastValidParent')==row['parent'] and result.get('restoredTree')==row['repairTree']
            and result.get('checks')==row['checks']
            and isinstance(result.get('failureWitness'),str) and result['failureWitness'].strip()
            and isinstance(result.get('independentCloser'),str) and result['independentCloser'].strip()
            and result['failureWitness']!=result['independentCloser'],
            '独立签发身份、原始失败或纠正后的正常验证没有核回')


def signed_roles(root, record, signers):
    """校验两个真实Git签名，并要求他们对应不同职责与不同公钥。"""
    identities=[]
    signers=str(Path(signers).resolve(strict=True))
    for oid,role in [(record['failureAnchor'],'831-history-finding'),(record['anchor'],'831-history-correction')]:
        args=('-c','gpg.format=ssh','-c','gpg.ssh.program=/usr/bin/ssh-keygen','-c','gpg.ssh.allowedSignersFile='+signers)
        git(root,*args,'verify-commit',oid)
        result=git(root,*args,'log','-1','--format=%G?%x00%GS%x00%GF',oid).decode().strip().split('\0')
        require(len(result)==3 and result[0]=='G' and result[1]==role and result[2].startswith('SHA256:'),
                '纠正锚签发者与职责不符：'+role)
        identities.append(result[2])
    require(len(set(identities))==2,'失败与纠正不能由同一把钥匙签发')
    return identities


def authenticate(root, row, canonical, native):
    """纠正签字来源只能是系统配置的受信者或受保护的宿主查证接口。"""
    require(row==dict(canonical,side=row.get('side')) and row.get('side') in ('GPT','Claude'),'纠正条目与远端锚不一致')
    config=Path('/etc/831/trusted-correction-signers')
    if config.exists():
        import stat
        for path in (config.parent,config):
            st=path.lstat()
            require(st.st_uid==0 and not stat.S_ISLNK(st.st_mode) and not st.st_mode&0o022,'纠正签名者配置的所有者或写权限无效')
        signed_roles(root,canonical,config)
        return
    # 未部署专用外部签名者时，仍须从独立运行见证服务核回这四类原件。
    verify_decision(row,canonical,native)
