import datetime
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch
sys.dont_write_bytecode=True
root=Path(sys.argv[1]).resolve()
assert root.parent.name.startswith('831-admission-replay-') and root.parent.parent==Path('/tmp')
p=root/'发送闸门.py'
s=importlib.util.spec_from_file_location('g',p)
g=importlib.util.module_from_spec(s)
s.loader.exec_module(g)
reg=g.registry()
mid='R5-FIRST:B2#ROUND#GUIDED-WRITE::clean-guided-task'
m=g.material_by_id(reg,mid)
source='材料 '+mid+'｜字段 1-1'
body=g.project_source(source,reg,1)[0]
binding={}
stamp=datetime.datetime.fromisoformat(g.runtime()['occupiedClock']['lastObservedAtUTC'].replace('Z','+00:00'))
class ReplayClock(datetime.datetime):
    @classmethod
    def now(cls,tz=None):
        return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)
with patch('datetime.datetime',ReplayClock):
    hits=g.admitted_equal(source,body,reg,live=True,stage=m['stageId'],day=1,projection=binding)
    assert not hits and binding
    key=g.INDEX
    assert key not in binding['files'] and key not in g.rule_files()
    actual=g.load_json(g.ADMISSION_FILE)['approvedSourceHashes'][key]
    request=g.SESS/'请求'/(binding['requestSHA256']+'.json')
    f=root/key
    raw=f.read_bytes()
    assert g.sha_bytes(raw)==actual
    try:
        f.write_bytes(raw+b' ')
        try: g.verify_release_projection(binding,body,g.attachment_manifest(body))
        except g.GateError as ex: message=str(ex); assert key in message
        else: raise AssertionError('全包准入源变更未拦')
        direct=g.class_gate().gate.inspect_current(request_path=str(request))
        assert direct['allowed'] is False and any(key in reason for reason in direct['reasons']),direct
        result=dict(历史实测时钟=stamp.isoformat(),原准入通过=True,文件=key,原字节=actual,
                    改后字节=g.sha_file(f),改后候选二次校验通过=False,候选拒因=message,同请求重新运行真实R5=direct,
                    证据范围='只在本次 /tmp 历史档中改一空格再逐字节恢复，无课堂动作、无送达')
    finally:
        f.write_bytes(raw)
    assert g.sha_file(f)==actual
print(json.dumps(result,ensure_ascii=False,indent=2))
