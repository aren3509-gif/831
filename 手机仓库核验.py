"""831 仓库接续核验：在原 831_mobile.py 之上，承认用户明确删除的历史恢复包。仅 Python 标准库。
用法：python3 -I 手机仓库核验.py 系统根目录"""
import importlib.util
import json
import sys
from pathlib import Path

REMOVALS = '手机删除记录.json'
ALLOWED = {'方案/系统维护/20261108-余量负荷与48范围整合/R6当前执行恢复包.zip',
           '方案/系统维护/20261109-整体容量实修R8/R8当前执行恢复包.zip'}
# 用户同意日结时直接维护的学习记录文件（不在课堂准入签名内）
MUTABLE = {'资料/卡点表/831学习卡点与解决方法.xlsx',
           '学习记录/个人档案/学习卡点与教学响应.json'}


def load_mobile(root):
    spec = importlib.util.spec_from_file_location('mobile831', root / '831_mobile.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify(root):
    root = Path(root).resolve()
    m = load_mobile(root)
    manifest = m.base_manifest(m.load(m.inside(root, m.BASE)))
    removed = {}
    p = root / REMOVALS
    if p.is_file():
        doc = m.load(p)
        m.demand(doc.get('format') == '831-mobile-user-removals-v1' and doc.get('baseId') == manifest['baseId']
                 and doc.get('authorization', {}).get('sourceUserMessage'), '删除记录格式或基线不符')
        for rel, info in doc['removed'].items():
            m.demand(rel in ALLOWED and manifest['files'].get(rel) == info, '删除记录含不允许的文件：' + rel)
            m.demand(not m.inside(root, rel).exists(), '删除记录所列文件仍存在：' + rel)
        removed = doc['removed']
    # 除运行账与用户删除的历史恢复包外，所有基线文件逐字节一致
    for rel, info in manifest['files'].items():
        if rel in removed or rel == m.RUNTIME or rel in MUTABLE:
            continue
        f = m.inside(root, rel)
        m.demand(f.is_file() and f.stat().st_size == info['bytes'] and m.sha(f) == info['sha256'],
                 '基线文件丢失或已变：' + rel)
    current = m.state_receipt(root, manifest)
    return {'passed': True, 'baseId': manifest['baseId'], 'checkedFiles': len(manifest['files']) - len(removed) - 1 - len(MUTABLE),
            'userRemoved': sorted(removed), 'current': current}


if __name__ == '__main__':
    print(json.dumps(verify(sys.argv[1]), ensure_ascii=False, indent=2, default=str))
