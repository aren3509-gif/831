"""切全部监控规则文件为条目（原型）。"""
import hashlib, json, re
from pathlib import Path

MD_FILES = [
    'AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md', '方案/带学规则.md', '方案/课堂执行/正式教学新会话交接.md',
    '方案/课堂执行/模型与强度切换规则.md', '方案/课堂执行/正式教学新会话交接-模型策略补充.md',
    '方案/系统维护/20261110-评价闭环R11/R11真实课堂接线说明.md', '协作入口.md', '方案/课堂执行/第13轮提分规则.md',
    '方案/课堂执行/第13轮开头练与周限时练执行.md', '手机课堂记录/831讲课框架.md', '手机课堂记录/系统改进约定.md',
    '方案/课堂执行/系统教师问题闭环/实际执行说明.md', '方案/课堂执行/日结三方复盘与次日改进闭环.md',
    '方案/课堂执行/课堂发送前核对.md', '方案/课堂执行/个性化持续改进闭环.md', '方案/课堂执行/分轮准入字段与执行R5.md',
    '方案/课堂执行/已认可讲解与课堂组织基准.md', '方案/课堂执行/教学执行与接续检查.md', '方案/课堂执行/教师判读核答与课堂走查.md',
    '方案/课堂执行/课前证据复用与恢复执行.md', '方案/课堂执行/预留整卷取舍与核卷执行.md', '方案/课堂执行/现行与历史版本边界R8.md',
    '方案/课堂执行/R8局部队列操作.md', '方案/课堂执行/第12轮教师优先级/分值优先级与落后处置.md',
    '手机课堂记录/方法调整/第12轮-主干方法表.md', '手机课堂记录/方法调整/消费者选择主干方法.md', '资料/教学备课/教师使用入口.md',
    '资料/教学备课/同类训练组织与答卷释放.md', '资料/教学备课/任务类型与条件选法R5.md', '方案/30天带学规划.md',
    '方案/2024宏观第一题_增补执行.md', '交接状态.md', '从这里开始.md', '接续.md',
]
JSON_FILES = ['方案/带学规则.json', '方案/课堂执行/模型与强度切换规则.json', '当前版本.json']
TABLES = ['方案/课堂执行/系统教师问题闭环/教师问题与预防表.json', '方案/课堂执行/系统教师问题闭环/系统问题与预防表.json',
          '方案/课堂执行/系统教师问题闭环/用户卡点逐条关联与预防.json']
ROUND14 = '方案/系统维护/20261118-第14轮/阶段0-规则发布/第14轮执行指令原文.md'
APPENDICES = ('## 附录A', '## 附录B', '## 附录D', '## 附录E')


def fp(s):
    return hashlib.sha256(re.sub(r'\s+', ' ', s.strip()).encode()).hexdigest()


def md_units(text):
    """返回 [(节标题, 条目原文)]。节＝“## ”；条目＝段落、列表项（含缩进续行）、表格行、三级标题。"""
    out, sec, buf = [], '(文首)', []

    def flush():
        t = '\n'.join(buf).strip()
        if t:
            out.append((sec, t))
        buf.clear()
    for line in text.splitlines():
        s = line.rstrip()
        if re.match(r'^#{1,2} ', s):
            flush(); sec = s.strip(); continue
        if s.startswith('### ') or s.startswith('#### '):
            flush(); out.append((sec, s.strip())); continue
        if not s.strip():
            flush(); continue
        if s.lstrip().startswith('|'):
            flush()
            if not re.fullmatch(r'\|[\s|:-]+\|?', s.strip()):
                out.append((sec, s.strip()))
            continue
        if re.match(r'^(\s*)([-*+]|\d+[.、)]|[（(]\d+[)）])\s', s):
            if buf and not re.match(r'^\s', s):
                flush()
            elif buf and re.match(r'^\s', s) and not re.match(r'^\s*([-*+]|\d+[.、)])\s', buf[0]):
                flush()
            elif buf and re.match(r'^(\s*)([-*+]|\d+[.、)])\s', s) and len(re.match(r'^\s*', s).group()) <= len(re.match(r'^\s*', buf[0]).group()):
                flush()
        buf.append(s)
    flush()
    return out


def leaves(x, p=''):
    if isinstance(x, str):
        yield p, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v, p + '/' + str(k).replace('~', '~0').replace('/', '~1'))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from leaves(v, p + '/' + str(i))


def collect(root):
    root = Path(root)
    items = []
    for f in MD_FILES:
        for sec, t in md_units((root / f).read_text(encoding='utf-8-sig')):
            items.append(dict(file=f, section=sec, text=t, fp=fp(t)))
    text = (root / ROUND14).read_text(encoding='utf-8')
    keep = False
    for sec, t in md_units(text):
        if sec.startswith('## 附录'):
            keep = sec.startswith(APPENDICES)
        if keep and sec.startswith(APPENDICES):
            items.append(dict(file=ROUND14, section=sec, text=t, fp=fp(t)))
    for f in JSON_FILES:
        d = json.loads((root / f).read_text(encoding='utf-8-sig'))
        for p, v in leaves(d):
            if len(v.strip()) < 2:
                continue
            items.append(dict(file=f, section='/' + p.split('/')[1] if p else '/', text=p + '：' + v, fp=fp(p + '：' + v)))
    for f in TABLES:
        d = json.loads((root / f).read_text(encoding='utf-8-sig'))
        for it in d['items']:
            t = json.dumps(it, ensure_ascii=False, sort_keys=True)
            items.append(dict(file=f, section=it['id'], text=t, fp=fp(t), rowId=it['id']))
    return items


if __name__ == '__main__':
    import collections
    it = collect('/home/claude/831')
    c = collections.Counter(x['file'] for x in it)
    for k, v in c.most_common():
        print(v, k)
    print('total', len(it), 'unique fp', len({x['fp'] for x in it}))
