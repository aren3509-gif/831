import copy
import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch

root = Path(sys.argv[1]).resolve()
assert root.is_relative_to('/tmp') and root.name=='base'
spec = importlib.util.spec_from_file_location('g',root/'发送闸门.py')
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
reg = g.registry()
mat = g.material_by_id(reg, 'R5-FIRST:A3#ROUND#EXPLAIN::teacher-goal')
src = '材料 '+mat['materialId']+'｜全部主字段'
body = g.project_source(src,reg,1)[0]
args = dict(live=True, stage=mat['stageId'], day=1)
media = g.attachment_manifest(body)
assert len(media) == 1
results = []
gate = g.class_gate()
permit = dict(allowed=True, readOnly=True, studentFactsWritten=0,reasons=[])

def row(name, hits, reject):
    assert bool(hits) == reject and all(x['code']=='F23' for x in hits), (name,hits)
    results.append(dict(样本=name,预期拒绝=reject,实得=hits))

with patch.object(gate.gate,'inspect_current',return_value=permit):
    binding={}
    row('替换底层时间/授权判断的单元正例，当前正式基准第1天A3，真实单图及来源',g.admitted_equal(src,body,reg,projection=binding,**args),False)
    assert g.sha_text(body)==binding['bodySHA256'] and binding['attachments']==media
    admitted = dict(permit,studentText=body,attachments=media,projection=binding)
    for title, change in [('缺本次取文字段',{}),('多一个空格',dict(admitted,studentText=body+' ')),
            ('缺一图',dict(admitted,attachments=media[1:])),('额外重复一图',dict(admitted,attachments=media+media)),
            ('图位偏移',dict(admitted,attachments=[dict(media[0],start=media[0]['start']+1)])),
            ('图片指纹替换',dict(admitted,attachments=[dict(media[0],sha256='0'*64)])),
            ('同稿绑定其他请求',dict(admitted,projection=dict(binding,requestSHA256='0'*64)))]:
        with patch.object(gate,'inspect_current',return_value=dict(permit,**change)):
            row(title,g.admitted_equal(src,body,reg,**args),True)
    p = g.SESS/'请求'/(binding['requestSHA256']+'.json')
    original=p.read_bytes()
    try:
        p.write_bytes(original+b' ')
        try: g.verify_release_projection(binding,body,media)
        except g.GateError as exc: row('准入到投递间请求字节变化',[g.hit('F23',str(exc))],True)
        else: raise AssertionError('未拦')
    finally: p.write_bytes(original)
fig = next(path for path,sha in g.figure_registry(reg).items() if path != media[0]['path'] and (root/path).is_file() and g.sha_file(root/path)==sha)
two = body+'\n第二张测试图\n![第二图]('+fig+')'
two_media = g.attachment_manifest(two)
two_binding = dict(binding,bodySHA256=g.sha_text(two),attachments=two_media)
g.verify_release_projection(two_binding,two,two_media)
row('两张真实图组合成测试信封，顺序正确',[],False)
try: g.verify_release_projection(two_binding,two,two_media[::-1])
except g.GateError as exc: row('同一测试信封的两张实际图倒序',[g.hit('F23',str(exc))],True)
else: raise AssertionError('倒序未拦')
print(json.dumps(dict(正文SHA256=g.sha_text(body),有序附件=media,用例=results),ensure_ascii=False,indent=2))
