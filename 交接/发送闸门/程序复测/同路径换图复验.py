"""真实备课稿在仓外副本更换同名附件，独立比较两份审查包和可复用的原签上下文。"""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

src = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='831-clause3-image-') as tmp:
    root = Path(tmp)
    subprocess.run(['cp','-a','--reflink=auto',str(src) + '/.',str(root)],check=True)
    assert not subprocess.check_output(['git','-C',root,'remote']).strip()
    spec = importlib.util.spec_from_file_location('gate_image_change',root/'发送闸门.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    path = g.PREP/'第01天'/'022-讲解.md'
    plan = g.prepared_plan(1)
    other = g.PREP/'第01天'/'089-讲解.md'
    old = g.make_packet(path,plan=plan)
    unaffected = g.make_packet(other,plan=plan)
    images = g.attachment_manifest(old['正文'])
    replacement = g.attachment_manifest(unaffected['正文'])
    original_file = root/images[0]['path']
    assert images[0]['sha256'] != replacement[0]['sha256']
    original_file.write_bytes((root/replacement[0]['path']).read_bytes())
    current = g.make_packet(path,plan=plan)
    assert old['草稿SHA256'] == current['草稿SHA256']
    affected = g.review_context(old) != g.review_context(current)
    unrelated = g.review_context(unaffected) == g.review_context(g.make_packet(other,plan=plan))
    # 输入两种真实版本格式的原包。附件核对必须在读取外部签发结论前拒绝。
    record = path.with_name(path.stem + '.审查-附件回归.json')
    with record.open('x', encoding='utf-8') as handle:
        handle.write('{}')
    _,raw,header,body = g.read_draft(path)
    old_format = {k:v for k,v in old.items() if k != '正文有序附件'}
    for packet in (old, old_format):
        archived = {g.rel(record): g.encode_review_packet(packet)}
        accepted, errors = g.reviews_for(path,raw,body,header['类型'],2,'GPT',True,archived=archived)
        assert not accepted and any('有序附件与原签不符' in hit['msg'] for hit in errors), errors
    print(json.dumps(dict(同名附件原指纹=images[0]['sha256'],新指纹=g.sha_file(original_file),
                          正文未改=True,受影响原签失效=affected,不相关原签上下文相同=unrelated,
                          当前及旧版原包均在复核附件时拒绝=True),ensure_ascii=False))
    assert affected and unrelated
