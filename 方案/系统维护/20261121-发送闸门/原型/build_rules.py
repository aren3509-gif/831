"""生成 发送闸门/规则.json 与 katex.json（施工工具，不进仓库）。用法：python3 build_rules.py 仓库根"""
import base64, hashlib, json, re, sys
from pathlib import Path
sys.path.insert(0, '/tmp/proto')
from q_catalog import Q

root = Path(sys.argv[1])
G = root / '发送闸门'
G.mkdir(exist_ok=True)

reg = json.loads((root / '方案/课堂执行/已审课堂活动登记R5.json').read_text(encoding='utf-8-sig'))
KIND = {'teach-demonstrate': '讲解', 'guided-write': '跟写', 'guided-task-write': '跟写', 'freeze-draft': '交稿',
        'preview': '作答说明', 'read-complete-task': '读题'}
names = {}
for a in reg['activities']:
    seen = {}
    for s in a['stages']:
        k = s['kind']
        word = KIND.get(k) or ('核答' if 'feedback' in k or 'check' in k or 'summary' in k else ('作答' if 'write' in k else '环节'))
        t = (s.get('title') or a['activityId'])[:18]
        tag = re.search(r'#([A-Z0-9-]+?)(?:#|$)', s['stageId'])
        label = t + '｜' + word
        if label in seen.values():
            label = t + '（' + (tag.group(1) if tag else str(len(seen))) + '）｜' + word
        seen[s['stageId']] = label
        names[s['stageId']] = '第%d天 ' % a['day'] + label

F = [
 ('F01', '星号（含加粗）', '附录D'), ('F02', '后台用语与版本号', '附录D、讲课框架底线'), ('F03', '斜线', '附录D'),
 ('F04', 'Unicode上下标', '附录D'), ('F05', '裸写公式', '附录D'), ('F06', '代码格式', '附录D'), ('F07', '空小节', '附录D'),
 ('F08', '套话', '附录D'), ('F09', '英文', '附录D'), ('F10', '乱码与草稿字符', '附录D'), ('F11', '公式宽度四种手机宽实测', '附录D、B-H'),
 ('F12', '图与看图', '讲课框架、附录B-H'), ('F13', '禁写词', '附录A、讲课框架'), ('F14', '标题不用为什么', '讲课框架'),
 ('F15', '开场四块', '附录E'), ('F16', '讲解段首三句', '附录A.2'), ('F17', '净题组成', '附录A乙型、带学规则'),
 ('F18', '规范答卷不写讲解语', '讲课框架'), ('F19', '事务与接手报告', '施工方案'), ('F20', '纯判定核答', '施工指令名词'),
 ('F21', '进度', '附录B-B、带学规则'), ('F22', '课中新要求', '施工指令第4章'), ('F23', '准入一致', '施工指令第2章'),
 ('F24', '编号与节奏', '施工指令第1章、系统改进约定'), ('F25', '当场草稿头与重合', '施工指令第4章'),
 ('F26', '审查记录', '施工指令第4章'), ('F27', '冻结前不核、得分率先于答卷', '附录A乙型、第13轮提分规则'),
 ('F28', '开不出审查者时的限制', '施工指令第8章'), ('F29', '日结补的数据化禁用式', '施工指令第4章第9条'),
]
TERMS = ['效用', '边际效用', '边际替代率', '预算约束', '预算线', '无差异曲线', '需求函数', '间接效用函数', '支出函数', '收入效应',
         '替代效应', '价格弹性', '拉格朗日', '一阶条件', '二阶条件', '凹函数', '凸函数', '生产函数', '成本函数', '边际成本', '平均成本',
         '利润最大化', '完全竞争', '垄断', '纳什均衡', '帕累托', '消费者剩余', '生产者剩余', '外部性', '公共品', '国民收入', '消费函数',
         '投资乘数', '乘数', '总需求', '总供给', 'IS曲线', 'LM曲线', '货币需求', '货币供给', '通货膨胀', '菲利普斯曲线', '稳态', '黄金律',
         '可选量', '给定量', '上界', '取等', '偏导数', '导数', '幂', '指数', '对数', '比率', '份额', '最优', '约束', '预算', '定义域', '端点']
R = dict(
    说明='发送闸门核心规则。改动只能走维护装入；条目对照、回归样例、考核池等只许追加的部分在 发送闸门/追加/。',
    后台用语=['jsonPointer', 'sourceRefs', '运行账', '准入', '候选稿', '教师备注', '主控', '非作者', '装入', '作者重算', '原配方',
             '安全自编', '安全题', '保护卷', '净题', '登记', '哈希', '验收', '脚本', '后台', '冻结版本', '输出键', '计划分钟', '教师用',
             '核稿', '投影', '闸门', '放行'],
    版本号正则=r'(?<![A-Za-z])R(?:[5-9]|1[0-3])(?![0-9])',
    上下标正则=r'[⁰-₟ᴬ-ᵪ¹²³]',
    裸公式正则=r'√|\bsqrt\s*\(|\bexp\s*[\[(]|\^',
    套话正则=r'交付清单[，,、]?\s*不是解题顺序|不是解题顺序',
    乱码正则=r'�|锟斤拷|烫烫|Ã.|â€|TODO|\?\?\?|？？？|【待',
    英文白名单=['A', 'B', 'C', 'D'],
    禁写=['上次', '补充一下', '前面讲过', '原来那句改成', '第1天续'],
    开场节名=['今天要拿下的考试任务', '从题目倒推的主线', '每部分为什么学', '今天要交的东西'],
    开场禁写=['定义', '证明', '答案', '读题要点', '接手题', '规范答卷'],
    用途动词正则=r'(交出|写出|写|求|算|判断|证明|解|列|说明|得出|标出|比较|核)',
    承上正则=r'从头讲起|用到|要用|接着|沿用|沿着|用上|接上|上一段|已经得到|前面得到|前一段|刚才得到',
    答卷禁词=['第1步', '第2步', '第3步', '第一步', '第二步', '思路', '工具是', '我们先', '下面我们'],
    推理词=['所以', '因为', '可得', '因此', '由于', '于是', '从而', '推出', '得到', '意味着', '故'],
    做法词=['先把', '加到', '代入', '化成', '移项', '两边', '求导', '约掉', '乘以', '除以', '记得', '注意', '应该先', '再把', '用公式', '先'],
    术语表=TERMS,
    作答期事务成分=['稍等', '收到', '好的', '请拍照发我', '我看一下照片'],
    事务模板=[r'系统记录今天是第\d{1,2}天。', r'授课权已在(Claude|GPT)端。',
              r'这边要换到(Claude|GPT)继续，请在那边说“另一边断了，接着上”。',
              r'(稍等|收到|好的|请拍照发我|我看一下照片)([，、](稍等|收到|好的|请拍照发我|我看一下照片))*[。！]?',
              r'今天的记录已保存，提交号[0-9a-f]{7,40}。', r'休息\d{1,2}分钟，\d{1,2}:\d{2}回来继续。',
              r'收到你的(最终稿|照片)，稍等。'],
    槽位正则=dict(提交号=r'(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])', 端名=r'Claude|GPT'),
    净题标题模板=r'【独立作答】\d{4}年(微观|宏观)第\d{1,2}题(（第\d问(和第\d问)?）)?',
    净题节名=['题目', '作答要求'],
    净题标准要求=['作答完请把过程和结果一起提交，并注明是最终稿；中途求助或发草稿时直接说明。', '请准备纸笔。',
              '作答完请把过程和结果一起提交，并注明是最终稿；', '中途求助或发草稿时直接说明。'],
    提示词=['思路', '提示', '注意', '先', '记得', '可以用', '方法', '关键', '技巧', '步骤', '想一想', '回忆'],
    重合上限=0.2,
    读题快练标准句=['动笔前先写三行：问什么、给了什么、要交几项。', '写好这三行发我，我核对后你再开始做。'],
    审查项=Q,
    审查作答要求=('每一项、每一处都要回答。判“过”须引用该项锚节里按句或分句截取的正文原文，各项引用不同；'
              '判“不过”写问题；只有标明可不适用的项才能判不适用并写理由。每个检查点写这一处自己的条件、出处或复算结果，须含这一处的具体内容，'
              '不同处的依据不能相同。考核两段：坏的判不过，引出错处原文，写违反的831条文编号（T、S、卡点、讲课框架条目，最多8个）；好的判过。'
              '记录写明写稿人、审查者（不能相同，不能写作者或自审）、审查端、独立方式、草稿SHA256、考核池长度、审查序号、结论。'),
    机械检查=[dict(id=a, 名称=b, 来源=c) for a, b, c in F],
    三表分组={'教师问题与预防表.json': 'Q-T01', '系统问题与预防表.json': 'Q-S01', '用户卡点逐条关联与预防.json': 'Q-L01'},
    三表关键词={}, 三表常驻=[], 已发生问题=[],
    监控=dict(markdown=[], 节选={}, json=[], 三表=[]),
    开课口令=[r'开始第\s*\d+\s*天', r'开始今天的课', r'接着上', r'重启第\s*1\s*天', r'继续上课'],
    阶段中文名=names,
    接手报告模板='【接手报告】执行版本以系统记录为准｜正式课进行中，第{天}天｜停点：{停点}｜未完成：{未完成}｜授课端：{端}',
    协作同步SHA256='',
    装入提交='',
)
import importlib.util
spec = importlib.util.spec_from_file_location('ri', '/tmp/proto/rules_items.py'); ri = importlib.util.module_from_spec(spec); spec.loader.exec_module(ri)
R['监控'] = dict(markdown=ri.MD_FILES + ['发送闸门/说明.md'], 节选={ri.ROUND14: list(ri.APPENDICES)}, json=ri.JSON_FILES, 三表=ri.TABLES)
STOP = set('这个 一个 不是 可以 需要 已经 时候 学生 教师 本题 题目 内容 问题 不能 必须 进行 没有 或者 以及 然后 因为 所以'.split())
NONMSG = ('预算/训练/证据/恢复', '开课与历史', '定位与目标', '题源身份', '保护卷', '保持安排', '迁移安排', '完整首做身份')
kw, resident, occurred = {}, [], []
for f in ri.TABLES:
    d = json.loads((root / f).read_text(encoding='utf-8-sig'))
    for it in d['items']:
        txt = it.get('barrier') or it.get('problem') or ''
        words = [w for w in re.findall(r'[\u4e00-\u9fff]{2,4}', txt) if w not in STOP]
        kw[it['id']] = sorted(set(words))[:12]
        cat = it.get('category') or ''
        dim = it.get('dimension') or ''
        if f.endswith('卡点逐条关联与预防.json'):
            if any(x in cat for x in ('术语', '题目任务', '图表、公式')):
                resident.append(it['id'])
        elif dim and dim not in NONMSG:
            resident.append(it['id'])
        fi = it.get('factIdentity') or ''
        if fi.startswith(('已存在', '已发生', '已有')):
            occurred.append(it['id'])
R['三表关键词'], R['三表常驻'], R['已发生问题'] = kw, resident, occurred
out = G / '规则.json'
if out.exists():
    old = json.loads(out.read_text(encoding='utf-8'))
    for k in ('协作同步SHA256', '装入提交'):
        if old.get(k):
            R[k] = old[k]
out.write_text(json.dumps(R, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')

kd = Path('/tmp/proto/katex')
files = {}
for f in sorted(kd.rglob('*')):
    if f.is_file():
        raw = f.read_bytes()
        files[f.relative_to(kd).as_posix()] = dict(sha256=hashlib.sha256(raw).hexdigest(), base64=base64.b64encode(raw).decode())
pack = dict(版本='0.16.47', files=files)
pack['packSHA256'] = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
(G / 'katex.json').write_text(json.dumps(pack, ensure_ascii=False) + '\n', encoding='utf-8')
print('ok', len(names), len(files))
