"""在临时目录复现实际 R5 拒绝和历史工作观察支持的双许可。无课堂写入、签字或投递。"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HISTORICAL = 'f2220d5859c014ce73d51d6afb757314aea8ac04'
STAGE = 'R5-FIRST:B2#ROUND#EXPLAIN'
PATCH = Path(__file__).with_name('接手题并入讲解双来源.patch')


def git(directory, *args):
    return subprocess.check_output(['git', '-C', str(directory), *args])


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run(program, approved):
    with tempfile.TemporaryDirectory(prefix='831-handoff-pair-') as tmp:
        root = Path(tmp)/'课堂副本'
        commit = git(approved,'rev-parse','HEAD').decode().strip()
        subprocess.run(['git','clone','--quiet','--no-local','--no-checkout',str(approved),str(root)],check=True)
        subprocess.run(['git','-C',str(root),'fetch','--quiet','--no-tags',str(approved),commit],check=True)
        subprocess.run(['git','-C',str(root),'checkout','--quiet','--detach',commit],check=True)
        for f in [program/'发送闸门.py',*(program/'发送闸门').rglob('*')]:
            dest = root/f.relative_to(program)
            if f.is_file() and not dest.exists() and '__pycache__' not in f.parts:
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(f,dest)
        if 'def handoff_pair(' not in (root/'发送闸门.py').read_text():
            subprocess.run(['git','apply',str(PATCH)],cwd=root,check=True)
        spec=importlib.util.spec_from_file_location('paired_gate',root/'发送闸门.py')
        g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
        original=g.class_gate().gate
        assert original.inspect_current()['allowed']
        reg=g.registry()
        plan=g.prepared_plan(1)
        row=next(x for x in plan.values() if x['stage']==STAGE and x.get('接手题绑定'))
        stage, source, body=row['stage'],row['source'],row['body']
        teach,question=source.split(g.HANDOFF_JOIN)
        old_body,_,tu,_=g.project_source(teach,reg,1)
        prompt,_,qu,mat=g.project_source(question,reg,1)
        assert row['接手题绑定']==[g.handoff_binding(mat,prompt)]
        assert g.project_source(source,reg,1)[2]==tu+qu
        assert g.handoff_body(old_body+'\n\n'+prompt,prompt)==old_body+'\n\n'+prompt
        assert not any(x['kind']=='接手题' and x['material_id']==mat['materialId'] for x in plan.values())
        independent=next(x for x in plan.values() if x['kind']=='净题')
        assert g.admitted_equal(teach+g.HANDOFF_JOIN+independent['source'],body,reg,stage=stage,day=1)
        assert g.admitted_equal(source,old_body,reg,stage=stage,day=1)
        assert g.admitted_equal(source,body+'。',reg,stage=stage,day=1)
        assert g.project_source(independent['source'],reg,1)[0]==independent['body']
        full_sources=[x['source'] for x in plan.values()]
        assert not g.coverage(1,reg,full_sources)
        draft=g.PREP/'第01天'/row['filename']
        draft.parent.mkdir(parents=True,exist_ok=True)
        raw=f"---\n类型：讲解\n阶段：{stage}\n来源：{source}\n写稿人：仓外备课复测\n---\n"+body
        temp=draft.with_suffix('.fixture');temp.write_text(raw);temp.replace(draft)
        packets=[]
        for slot in (1,2):
            output=Path(tmp)/f'packet-{slot}.json'
            op=subprocess.run([sys.executable,'-B',str(root/'发送闸门.py'),'审查包',str(draft),'--序号',str(slot),'--输出',str(output)],cwd=root,capture_output=True,text=True)
            assert op.returncode==0,(op.stdout,op.stderr)
            packet=json.loads(output.read_bytes())
            assert packet['正文']==body and packet['本条接手原题']==prompt and packet['接手题绑定']==row['接手题绑定']
            packets.append(dict(slot=slot,SHA256=sha(output.read_bytes()),questions=len(packet['逐项'])))
        assert packets[0]['SHA256']!=packets[1]['SHA256'] and g.required_reviews('讲解',0,True)==2
        original_sha=sha((approved/g.RUNTIME).read_bytes())
        closed={}
        rejected=g.admitted_equal(source,body,reg,True,stage,day=1,projection=closed)
        assert rejected and not closed
        # 同一许可数据库下，只把副本的运行输入切换至保存的普通日观察位置。
        historical=git(approved,'show',HISTORICAL+':'+g.RUNTIME)
        state=json.loads(historical)
        observed_at=state['occupiedClock']['lastObservedAtUTC']
        compute=original.recovery.occupied_remaining_now
        original.recovery.occupied_remaining_now=lambda rt,observed_at_utc=None:compute(rt,observed_at_utc or observed_at)
        g.save_json(g.RUNTIME,state)
        old=g.admitted_equal(source,body,reg,True,stage,day=1)
        assert any('缺真实已耗分钟' in x['msg'] for x in old),old
        ev=state['completedStages'][stage]['actualEvidence']
        observation=next(o for o in state['occupiedClock']['observations'] if o['observationId']==ev['observationId'])
        assert observation['phase']=='work' and observation['evidence'].startswith('讲解阶段'+stage+'：')
        assert observation['toUTC']==ev['observedAtUTC']
        # 仅作为有据配置用例，将已有计时物化为 R5 原接口要求的两个阶段索引。
        state['stageSpentNetMinutes'][stage]=observation['elapsedMinutes']
        state['stageTimingEvidence'][stage]=[observation]
        g.save_json(g.RUNTIME,state)
        proof={}
        allowed=g.admitted_equal(source,body,reg,True,stage,day=1,projection=proof)
        assert not allowed and proof['接手题绑定']==row['接手题绑定'],allowed
        requests=[]
        for digest in proof['requests']:
            q=json.loads((g.SESS/'请求'/(digest+'.json')).read_bytes())
            assert g.evidence.digest(q)==digest
            requests.append(q)
        assert [q['source'] for q in requests]==[teach,question]
        bad=next(x for x in plan.values() if x['stage']=='R5-FIRST:B3#TEACH' and x.get('接手题绑定'))
        part=bad['source'].split(g.HANDOFF_JOIN)[1]
        question_text,_,_,m=g.project_source(part,reg,1)
        prior=g.admitted_equal(part,question_text,reg,True,m['stageId'],day=1)
        assert any('缺真实正式前置：R5-FIRST:B3#TEACH' in x['msg'] for x in prior),prior
        assert original_sha==sha((approved/g.RUNTIME).read_bytes())
        return dict(实际批准来源提交=git(approved,'rev-parse','HEAD').decode().strip(),
                    程序基准=git(program,'rev-parse','HEAD').decode().strip(),程序SHA256=sha((root/'发送闸门.py').read_bytes()),
                    备课SHA256=sha((root/'发送闸门/逐日备课.py').read_bytes()),公开审查包=packets,
                    原课件登记及独立净题完整覆盖=True,接手内嵌无重复=True,
                    合并稿= dict(名称=row['filename'],来源=source,正文SHA256=g.sha_text(body),绑定=row['接手题绑定']),
                    已封存账实际拒绝=rejected,历史提交=HISTORICAL,历史账SHA256=sha(historical),观察时刻=observed_at,
                    原历史账未补索引实际拒绝=old,阶段计时观察=observation,两份只读准入请求=requests,
                    两份请求SHA256=proof['requests'],双来源绑定摘要=proof['requestSHA256'],
                    新目标前置未完成实际拒绝=prior,正式账SHA256=original_sha,
                    范围='完整原R5读批准源、组合备课及两个公开审查包。正例使用隔离的历史观察索引夹具；未生成审单或投递回执。')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('program',type=Path);parser.add_argument('approved',type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.program.resolve(),args.approved.resolve()),ensure_ascii=False,indent=2))
