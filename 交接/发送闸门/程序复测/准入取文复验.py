"""用法：python3 -B 准入取文复验.py 候选目录；只在新建 /tmp 复本中运行，不发消息。"""
import datetime
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

candidate=Path(sys.argv[1]).resolve()
work=Path(tempfile.mkdtemp(prefix='831-admission-replay-',dir='/tmp'))
protected=['方案/课堂执行/正式课堂运行证据R5.json','方案/课堂执行/课堂准入核验R5.py']
def hashes(root):
    return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in protected}
def checkout(name,commit):
    tree=work/name
    tree.mkdir()
    producer=subprocess.Popen(['git','-C',str(candidate),'archive',commit],stdout=subprocess.PIPE)
    subprocess.run(['tar','-xf','-','-C',str(tree)],stdin=producer.stdout,check=True)
    producer.stdout.close()
    assert producer.wait()==0
    for item in ['发送闸门.py','方案/课堂执行/第1天原稿补核答可信接线.py','方案/系统维护/20261112-第12轮方法主干/段7/工具/实际发布字段抽取.py']:
        if not (tree/item).exists():
            (tree/item).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(candidate/item,tree/item)
    shutil.copytree(candidate/'发送闸门',tree/'发送闸门')
    spec=importlib.util.spec_from_file_location('g',tree/'发送闸门.py')
    g=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    return g
original=hashes(candidate)
g=checkout('base','fdf86581fa483800b862487f71b0789d68d17d4c')
before=hashes(g.ROOT)
unit=json.loads(subprocess.check_output([sys.executable,'-B',str(Path(__file__).with_name('有序图例.py')),str(g.ROOT)]))
def inspect(g,mid,expect_pass):
    reg=g.registry()
    mat=g.material_by_id(reg,mid)
    src='材料 '+mid+'｜字段 1-1'
    text=g.project_source(src,reg,1)[0]
    binding={}
    hits=g.admitted_equal(src,text,reg,live=True,stage=mat['stageId'],day=1,projection=binding)
    assert (not hits)==expect_pass and bool(binding)==expect_pass,(mid,hits)
    return dict(材料=mid,通过=not hits,问题=hits,正文SHA256=binding.get('bodySHA256'),有序附件=binding.get('attachments'))
A1='R5-FIRST:A1#TEACH::teacher-first-goal'
B2='R5-FIRST:B2#ROUND#GUIDED-WRITE::clean-guided-task'
closed=[inspect(g,mid,False) for mid in (A1,B2)]
assert hashes(g.ROOT)==before
h=checkout('history','eff81fac945a8e5f1681e93cef87c59860583bf2')
history_before=hashes(h.ROOT)
live_clock=inspect(h,B2,False)
stamp=datetime.datetime.fromisoformat(h.runtime()['occupiedClock']['lastObservedAtUTC'].replace('Z','+00:00'))
class ReplayClock(datetime.datetime):
    @classmethod
    def now(cls,tz=None):
        return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)
with patch('datetime.datetime',ReplayClock):
    replay=[inspect(h,A1,False),inspect(h,B2,True)]
global_sources=json.loads(subprocess.check_output(
    [sys.executable,'-B',str(Path(__file__).with_name('全包来源复验.py')),str(h.ROOT)]))
assert hashes(h.ROOT)==history_before and hashes(candidate)==original
print(json.dumps(dict(核心SHA256=hashlib.sha256((g.ROOT/'发送闸门.py').read_bytes()).hexdigest(),候选受保护文件=original,
                     正式基准封存日只读取文=closed,历史提交='eff81fac945a8e5f1681e93cef87c59860583bf2',
                     历史提交受保护文件=history_before,历史快照当前时钟=live_clock,回放时钟=stamp.isoformat(),
                     历史课中只读准入=replay,全包来源复验=global_sources,本次不启动课堂=True,原件未变=True,单元用例=unit),ensure_ascii=False,indent=2))
