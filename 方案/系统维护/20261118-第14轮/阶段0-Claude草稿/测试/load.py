import importlib.util, json, sys
from pathlib import Path
ROOT=Path(sys.argv[1]) if len(sys.argv)>1 else Path('.')
def load(root=ROOT):
    spec=importlib.util.spec_from_file_location('gate',root/'方案/课堂执行/课堂准入核验R5.py')
    g=importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    reg=json.loads((root/'方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
    run=json.loads((root/'方案/课堂执行/正式课堂运行证据R5.json').read_text(encoding='utf-8-sig'))
    return g,reg,run
