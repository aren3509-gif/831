"""核回指定整合提交的真实 R5 双许可与正常「取」前置。只操作新建仓外复制。"""
import argparse
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch


REVISION = 'ff198e04b63e479cdcf28af514312a1437f4a21a'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
STAGES = ('R5-FIRST:B2#ROUND#EXPLAIN', 'R5-FIRST:A3#ROUND#EXPLAIN')


def git(root, *args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.PIPE)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(archive, replay_inputs):
    out = Path(tempfile.mkdtemp(prefix='831-ff-exact-handoff-',dir='/tmp'))
    root, repo = out/'checkout',out/'program-git'
    before = sha(replay_inputs/RUNTIME)

    def link_untouched(src,dest):
        return shutil.copyfile(src,dest) if Path(src).name=='正式课堂运行证据R5.json' else os.link(src,dest)

    shutil.copytree(replay_inputs,root,copy_function=link_untouched,ignore=shutil.ignore_patterns('.git','__pycache__'))
    subprocess.run(['git','clone','--quiet','--shared','--no-checkout',str(archive),str(repo)],check=True)
    git(repo,'update-ref','--no-deref','HEAD',REVISION)
    git(repo,'remote','remove','origin')
    (repo/'.git').replace(root/'.git')
    git(root,'read-tree',REVISION)
    for file in ('发送闸门.py','发送闸门/逐日备课.py','发送闸门/规则.json'):
        path = root/file
        temp = path.with_suffix('.exact')
        temp.write_bytes(git(archive,'show',REVISION+':'+file))
        temp.replace(path)
    spec = importlib.util.spec_from_file_location('exact_handoff_release',root/'发送闸门.py')
    g = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = g
    spec.loader.exec_module(g)
    reg, rt = g.registry(), g.runtime()
    observation = rt['occupiedClock']['lastObservedAtUTC']
    original_remaining = g.class_gate().recovery.occupied_remaining_now
    g.class_gate().recovery.occupied_remaining_now = lambda state, observed_at_utc=None: original_remaining(state,observed_at_utc or observation)
    plan = g.prepared_plan(1)
    release_trials = []
    seal = root/'发送闸门/备课/第01天/封存清单.json'
    seal.parent.mkdir(parents=True,exist_ok=True)
    g.save_session(dict(day=1,side='GPT',state='open',releases=[]))
    trial_files = [g.rel(seal)]
    seal_items = []
    for index,stage in enumerate(STAGES,1):
        row = next(item for item in plan.values() if item['stage']==stage and item.get('接手题绑定'))
        source, body = row['source'],row['body']
        text, src_sha, _, material = g.project_source(source,reg,1)
        assert text==body
        draft = seal.parent/f'仓外前置拒例-{index}.md'
        draft.write_text(f'---\n类型：讲解\n阶段：{stage}\n来源：{source}\n写稿人：隔离前置试验\n---\n'+body)
        trial_files.append(g.rel(draft))
        seal_items.append(dict(序号=index,阶段=stage,类型='讲解',来源=source,正文SHA256=g.sha_text(body),
                               来源SHA256=src_sha,材料=row['material_id'],接手题绑定=row['接手题绑定'],
                               草稿=g.rel(draft),草稿SHA256=g.sha_file(draft),审查=[]))
        projection = {}
        permit = g.admitted_equal(source,body,reg,live=True,stage=stage,day=1,projection=projection)
        hits,_,_ = g.body_checks(body,'讲解',1,g.rules(),reg,material,first_block=row['first_block'],stage=stage,source=source)
        release_trials.append(dict(阶段=stage,正文SHA256=g.sha_text(body),接手题绑定=row['接手题绑定'],
            原双许可拒因=permit,两请求=projection.get('requests',[]),程序正文问题=hits))
    g.save_json(seal,dict(items=seal_items))
    git(root,'add','--',*trial_files)
    git(root,'-c','user.name=831 isolated trial','-c','user.email=fixture@example.invalid','commit','--quiet','-m','仅供通过正常取入口重现前置拒因')
    writes=[]
    with patch.multiple(g,verify_capability=lambda *_:None,remote_session=lambda *_,**__:None,head_rules_differ=lambda:False,
                        do_release=lambda *_,**__:writes.append('意外到达投递')):
        for number, row in enumerate(release_trials,1):
            argv=['取','--序号',str(number)]
            with redirect_stdout(io.StringIO()) as captured:
                status=g.main(argv)
            row['正常取']=dict(参数=argv,退出=status,原输出=captured.getvalue().strip())
            assert status==1 and '日结回执：当前配置与运行绑定不一致' in row['正常取']['原输出']
    assert not writes and not g.load_session(1)['releases'] and before==sha(replay_inputs/RUNTIME)==sha(root/RUNTIME)
    return dict(固定程序=REVISION,核心SHA256=sha(root/'发送闸门.py'),旧观察运行账SHA256=before,
        原始观察UTC=observation,历史当前阶段=rt['currentStageId'],原账配置=rt.get('sourceConfigSHA256'),
        当前登记配置=reg.get('sourceConfigSHA256'),实际放行数=0,实际核答数=0,结果=release_trials,隔离目录=str(out),
        范围='历史B2观察装入仓外计时输入，原R5两条取材请求真实运行；宿主/规则启用前置隔离，正常取未到封存双审和投递。')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('program',type=Path)
    parser.add_argument('replay_inputs',type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.program.resolve(),args.replay_inputs.resolve()),ensure_ascii=False,indent=2))
