"""用临时 git 索引枚举指定提交。输出路径、行、关键词和摘要，省略原始正文。"""
import argparse
import ast
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('candidate', type=Path)
parser.add_argument('revision')
parser.add_argument('--overlay', action='append', default=[], help='将明确列出的已跟踪路径替换为工作树实物')
args = parser.parse_args()
root = args.candidate.resolve()
revision = subprocess.check_output(['git', '-C', root, 'rev-parse', '--verify', args.revision + '^{commit}']).decode().strip()

CONFLICT = '未启动 未开课 首课 初始 发送防错 自查 发前 五行 续 Astra 交接状态 已验证有效做法'.split()
REQUIREMENT = '做不到 无法 开不出 停下报告 停下告诉 请用户换 找变通 自审代替 残余 边界 防不了 拦不住 只能靠 事后发现 不能保证 尽量 原则上'.split()
EXTRA = '未正式开始 尚未正式开课 停止Astra 禁用Max 不调用Max 待实施 可降级 允许降级 无法保证 能力不足 人工接管 改由人工 人工补做 走过场 不作阻断 不挡课堂 程序尚未覆盖 教师实审 当前课前 准确接续 专心净分钟'.split()
C04 = re.compile(r'"(?:currentFormalDay|formalTeachingStarted|formalStarted|formalStartDate|currentRuntimeAuthority|classroomReleaseAllowed)"\s*:')
TEXT = {'.md', '.markdown', '.json', '.jsonl', '.py', '.txt', '.csv', '.tsv', '.yml', '.yaml', '.sh', '.toml', '.rst', '.xml', '.html'}
TOP_SYSTEM = {'AGENTS.md','AGENTS.override.md','CLAUDE.md','831_mobile.py','协作同步.py','协作入口.md',
              '发送闸门.py','从这里开始.md','接续.md','当前版本.json','系统状态.json','交接状态.md',
              '授课权.json','手机仓库核验.py','逐日正文精确来源与段落映射.json'}
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
ADMISSION = '方案/课堂执行/R5当前升级准入.json'
MAINT = '方案/系统维护/20261121-发送闸门/'
PRESERVE = {MAINT + '施工指令原文.md', MAINT + '用户决定记录.md'}
EVIDENCE_ONLY = {'发送闸门/追加/对照确认.json', '手机课堂记录/交接历史.md', '手机课堂记录/D1日结-教师自查.md',
                 '手机课堂记录/D1课堂时序.md', MAINT + 'README.md'}
EVIDENCE_DIRS = {
    '审查','审计','独立复核','非作者复审','方案复审','审查原件','证据原件','准备过程原始日志','核验依据','验收记录',
    '实际一键验收','新检出验收','实际验收','追溯','逐轮原文','准入请求','审定依据','程序复测','审图','原问回执',
    '精确after','精确before',
}
HISTORY_DIRS = {'保留快照','历史快照','首轮隔离准备','原会话','本会话'}
EVIDENCE_FILE = re.compile(
    r'\.(?:审查-|原签|审单)|审查记录|独立审查|非作者(?:复查|实审|复核)|装后(?:验收|读回|核验)'
    r'|证据(?:原件|清单|汇总)|(?:复验|验收|回放|演练).*(?:结果|实测|回执)|(?:结果|实测|回执)\.(?:jsonl?|md|txt)$'
)
SIGNALS = {
    '授课状态直述': re.compile(r'(?:还[未没]|尚未|仍未|未曾|没有)(?:正式|实际|真实)?(?:开课|开始(?:上课|正式)|启动(?:正式)?(?:课程|教学)?)|当前(?:是|为)?未开课|本轮.{0,12}未开课|正式(?:课|30天|课堂|教学).{0,8}未(?:开始|启动)'),
    '发送检查表述': re.compile(r'发(?:送)?前.{0,24}(?:自查|检查|自检|自核)|发送防错|每段.{0,12}发送自查'),
    '允许降级候选': re.compile(r'自审代替|防不了|拦不住|只能靠|事后发现|(?:做不到|无法|开不出|能力不足).{0,28}(?:停下(?:报告|告诉)|请用户|改由|找变通|降级|自审|手动|人工|事后)|(?:尽量|原则上).{0,12}(?:核对|独审|审核|审查|验证|过闸|放行|做到|执行)|(?:程序|系统).{0,15}(?:尚未覆盖|覆盖不到).{0,24}由教师.{0,8}(?:自审|实审)|可降级|允许降级|走过场|不作阻断|不挡课堂'),
    '旧固定模型候选': re.compile(r'(?:停用|停止|不调用|禁止|不用|不使用).{0,12}(?:Astra|Max|Ultra)|(?:固定|只准|只用).{0,12}Sol.{0,4}High', re.I),
    '旧日结写入候选': re.compile(r'(?:更新|修改|写入|追加到).{0,16}(?:交接状态\.md|讲课框架)|不重讲不重写|小总结.{0,12}五行'),
}

with TemporaryDirectory(prefix='831-clause2-index-') as folder:
    env = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / 'index'), GIT_OPTIONAL_LOCKS='0')
    subprocess.run(['git', '-C', root, 'read-tree', revision], env=env, check=True)
    index = subprocess.check_output(['git', '-C', root, 'ls-files', '--stage', '-z'], env=env)
paths = {}
for item in filter(None, index.split(b'\0')):
    metadata, raw_name = item.split(b'\t', 1)
    mode, blob, stage = metadata.decode().split()
    assert stage == '0'
    paths[os.fsdecode(raw_name)] = (mode, blob)
overlays = {}
for path in args.overlay:
    aimed = (root / path).resolve(strict=True)
    assert path in paths and aimed.is_relative_to(root) and aimed.is_file()
    overlays[path] = aimed.read_bytes()

batch = subprocess.Popen(['git', '-C', root, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def read_blob(path):
    if path in overlays:
        return overlays[path]
    mode, blob = paths[path]
    assert mode in ('100644', '100755')
    batch.stdin.write((blob + '\n').encode())
    batch.stdin.flush()
    returned, kind, size = batch.stdout.readline().decode().split()
    assert returned == blob and kind == 'blob'
    data = batch.stdout.read(int(size))
    assert batch.stdout.read(1) == b'\n'
    return data


def read_text(path):
    return read_blob(path).decode('utf-8-sig')


def text_digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def in_domain(path):
    if path in ('开课简报.py', '开课简报基准.json'):
        return '开课简报'
    if path.startswith(('方案/系统维护/', '交接/')):
        return '维护资料'
    if path.startswith(('资料/', '教学内容记录/', '学习记录/', '发送闸门/备课/')):
        return '教学资料'
    if path in TOP_SYSTEM or path.startswith(('方案/', '手机课堂记录/', '发送闸门/')):
        return '系统规则及入口'
    return '仓库管理'


gate_rules = json.loads(read_text('发送闸门/规则.json'))['监控']
monitored = set(gate_rules['markdown']) | set(gate_rules['节选']) | set(gate_rules['json']) | set(gate_rules['三表'])
brief_node = next(node for node in ast.parse(read_text('开课简报.py')).body
                  if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'RULE_FILES'
                                                          for target in node.targets))
brief_files = set(ast.literal_eval(brief_node.value))
mandatory = monitored | brief_files | {MAINT + '给GPT的续做指令.md', MAINT + '闸门方案.md', '系统状态.json'}
registry = json.loads(read_text('方案/课堂执行/已审课堂活动登记R5.json'))
approved = set(json.loads(read_text(ADMISSION))['approvedSourceHashes'])
catalog = set(registry.get('sourceConfigHashes', {}))
policy_chain = json.loads(read_text('方案/会话交接/政策版本链.json'))
old_policy_dirs = tuple(row['directory'] + '/' for row in policy_chain['versions'] if row['version'] < max(
    node['version'] for node in policy_chain['versions']))
sealed = set()
for path in paths:
    if path.startswith('发送闸门/备课/') and path.endswith('/封存清单.json'):
        sealed.add(path)
        sealed.update(row['草稿'] for row in json.loads(read_text(path))['items'] if row.get('草稿'))


def exclusion(path):
    p = PurePosixPath(path)
    folders = set(p.parts[:-1])
    if '原型' in folders and path not in mandatory:
        return '旧原型'
    if path in sealed or path in PRESERVE or path.startswith(old_policy_dirs) or folders & {'冻结源','v1原件'}:
        return '原签封存、旧模型政策链或用户原文'
    if paths[path][0] not in ('100644', '100755') or p.suffix.lower() not in TEXT:
        return '二进制、其他非文本格式或非普通文件'
    if in_domain(path) == '仓库管理':
        return '仓库管理文件'
    if path in (RUNTIME, ADMISSION):
        return '真实运行账或冻结准入记录，仅结构化读取'
    if path in mandatory:
        return ''
    if folders & HISTORY_DIRS or any('快照' in part for part in folders) or p.name.startswith('参考-数学二'):
        return '历史快照及逐轮原件'
    if (path in EVIDENCE_ONLY or folders & EVIDENCE_DIRS or EVIDENCE_FILE.search(p.name)
            or p.name.startswith('最终新检出开课简报')
            or path.startswith(('学习记录/', '手机课堂记录/准入请求/'))):
        return '审查、验收、学生事实或其他留存证据'
    if path.startswith('方案/会话交接/20261110-双会话完整交接/') or p.name.endswith(('接手说明-旧.md','旧版.md')):
        return '历史交接包'
    return ''


counts = defaultdict(Counter)
words = defaultdict(Counter)
inventory = []
for path in sorted(paths):
    domain = in_domain(path)
    authority = [name for name, files in [('闸门监控', monitored), ('简报规则', brief_files), ('准入保护', approved),
                                          ('登记源配置', catalog)] if path in files]
    reason = exclusion(path)
    counts[domain]['跟踪文件'] += 1
    if reason:
        counts[domain]['排除：' + reason] += 1
        inventory.append(dict(路径=path, 范围=domain, 排除=reason, 绑定=authority))
        continue
    try:
        text = read_text(path)
    except UnicodeError:
        reason = '无法解码的跟踪文本'
        counts[domain]['排除：' + reason] += 1
        inventory.append(dict(路径=path, 范围=domain, 排除=reason, 绑定=authority))
        continue
    rows = []
    counts[domain]['扫描文件'] += 1
    lines = text.splitlines()
    counts[domain]['扫描行'] += len(lines)
    section = None
    for number, text_line in enumerate(lines, 1):
        if re.match(r'#{1,6}\s', text_line):
            section = number
        old = [term for term in CONFLICT if term in text_line]
        completion = [term for term in REQUIREMENT if term in text_line]
        extra = [term for term in EXTRA if term in text_line]
        keys = [name for name, patt in SIGNALS.items() if patt.search(text_line)]
        if path in ('系统状态.json','方案/带学规则.json','方案/课堂执行/模型与强度切换规则.json') and C04.search(text_line):
            keys.append('状态结构字段')
        if old or completion or extra or keys:
            counts[domain]['命中行'] += 1
            if keys:
                counts[domain]['优先复核行'] += 1
            words[domain].update(old + completion + extra)
            rows.append(dict(行=number, 节行=section, 冲突词=old, 完成性词=completion, 补充词=extra,
                             筛选=keys, 行SHA256=text_digest(text_line)))
    counts[domain]['命中文件'] += bool(rows)
    inventory.append(dict(路径=path, 范围=domain, 绑定=authority, 行数=len(lines), Git对象=paths[path][1], 命中=rows))
runtime = json.loads(read_text(RUNTIME))
system = json.loads(read_text('系统状态.json'))
admission = json.loads(read_text(ADMISSION))
status_keys = ('formalStarted','formalStartDate','formalEndDate','day','formalTeachingStarted','currentFormalDay','classroomReleaseAllowed')
structured = {name: {key: mapping[key] for key in status_keys if key in mapping} for name,mapping in [
    ('运行账（权威）', runtime), ('系统状态顶层', system), ('系统状态当前运行权威', system.get('currentRuntimeAuthority',{})),
    ('准入历史字段', admission),
]}
batch.stdin.close()
assert batch.wait() == 0
print(json.dumps(dict(候选提交=revision, 工作树覆盖={p: hashlib.sha256(raw).hexdigest() for p,raw in overlays.items()},
    跟踪文件=len(paths), 当前监控范围缺失=sorted(mandatory-set(paths)),
    关键词=dict(冲突=CONFLICT, 完成性=REQUIREMENT, 补充=EXTRA), 分区计数=counts, 分区词频=words,
    状态字段对照=structured, 文件=inventory),
    ensure_ascii=False, separators=(',', ':')))
