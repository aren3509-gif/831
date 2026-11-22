"""对照候选与正式基线的明确监控、指定教学和本维护目录的现行文稿。"""
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path

candidate, base = (Path(s) for s in sys.argv[1:])
rules = json.loads((candidate/'发送闸门/规则.json').read_text())
mon = rules['监控']
files = set(mon['markdown']) | set(mon['节选']) | set(mon['json']) | set(mon['三表'])
files.update({'开课简报.py','开课简报基准.json','系统状态.json','教学内容记录/内容索引.md',
              '方案/课堂执行/核验R12当前接续.py','资料/教学备课/R5每日开场/第01天.md',
              '资料/教学备课/逐日实施稿/第01天.md','资料/教学备课/首段/首课教师执行稿-R5.md'})
maintenance = candidate/'方案/系统维护/20261121-发送闸门'
files.update(f.relative_to(candidate).as_posix() for f in maintenance.glob('*.md'))
keywords = (
    '未启动 未开课 首课 初始 发送防错 自查 发前 五行 续 Astra 交接状态 已验证有效做法',
    '做不到 无法 开不出 停下报告 停下告诉 请用户换 找变通 自审代替 残余 边界 防不了 拦不住 只能靠 事后发现 不能保证 尽量 原则上',
)
groups = [s.split() for s in keywords]
def get(root, name):
    path = root / name
    if path.exists():
        return path.read_bytes()
    return b''
out = {}
for name in sorted(files):
    before, after = get(base,name), get(candidate,name)
    old, new = [b.decode('utf-8-sig').splitlines() for b in (before,after)]
    same_rows = set()
    old_same_rows = set()
    for tag, i, end_i, j, end_j in difflib.SequenceMatcher(None,old,new,autojunk=False).get_opcodes():
        if tag == 'equal':
            same_rows.update(range(j+1,end_j+1))
            old_same_rows.update(range(i+1,end_i+1))
    def matching(lines, same):
        res=[]
        for i,line in enumerate(lines,1):
            hits=[[word for word in group if word in line] for group in groups]
            if any(hits):
                res.append(dict(行=i,原文=line,冲突关键词=hits[0],完成性关键词=hits[1],原字节对应行=i in same))
        return res
    out[name] = dict(
        基线SHA256=hashlib.sha256(before).hexdigest(),候选SHA256=hashlib.sha256(after).hexdigest(),
        基线命中=matching(old,old_same_rows),候选命中=matching(new,same_rows))
print(json.dumps(out,ensure_ascii=False,indent=2))
