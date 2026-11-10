"""831 开课简报：新会话接手时一次读完的精简入口。只读，仅标准库。

用法（仓库根目录）：
  python3 -B 开课简报.py              输出简报（每次从真实数据现场生成，不会过期）
  python3 -B 开课简报.py --记录已读   规则文件改动后，会话已完整读过改动文件，更新基准

简报不替代原规则：规则文件相对基准有改动时，简报会列出必须完整重读的文件；
材料释放仍以课堂准入核验R5.py为准，简报不是放行。
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / '开课简报基准.json'
RULE_FILES = [
    'AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md', '当前版本.json',
    '方案/带学规则.md', '方案/带学规则.json', '方案/课堂执行/正式教学新会话交接.md',
    '方案/系统维护/20261110-评价闭环R11/R11真实课堂接线说明.md', '协作入口.md',
]
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'

DIGEST = """\
1. 授权：正式课须用户当次新消息明说“正式开课”才开第1天（开课程序只认这四字）；迁移命令、截图、旧口令都不算。已开课后以运行账为准，禁止重开第1天。
2. 放行：任何正式材料释放、结果登记前，先用 方案/课堂执行/课堂准入核验R5.py 对当前活动/阶段/材料核准；材料、题目、答卷、图、帮助、时间、评分范围分开。831_mobile.py locate 只是位置索引，不是放行。工具或核验失败就停，不靠记忆发材料。
3. 教法：每轮一个完整小目标。先呈现完整题面，说清求什么；用当前对象、数字、单位解释新词；分清原给条件、推得事实、采用解释。顺序：所求→条件与合法范围→眼前结构→选法与第一笔理由（只用已给/已教信息）→连续推导→回题检查→完整接手。连续讲清再发一组接手，不整包倾倒，也不一笔一问。数学式当场给全，分数用横线。
4. 独立阶段只发学生净题，不夹答案、方法标题、提示图。需要图时实际展示并解释轴、单位、对象、变化和经济含义；含答案图只在讲解或冻结后核答时出现。
5. 核答：原问全部输出核完，才给规范答卷、同型框架、小结（三者同一主线）。半稿、求助、最终稿、未答、对教师表达的批评分开记；错误最终稿照样保存并核答；未答不记错。
6. 遇阻：先查教师自己的表达、题面、图是否展示、条件是否够下第一笔；教师造成的困惑不记学生错。修最早断点，让学生补一段，再撤新增提示复验；局部修复不冒充独立、保持、迁移。
7. 证据：读过、交卷、正确、独立、保持、迁移、限时各自要证据，一次做对不等于掌握；保持须隔2个自然日且2个学习日。2019/2023保护卷先180分钟限时冻结，再分别44/9分钟无提示续做，限时稿不回填。
8. 时间：每天总占用300分钟上限，讲解、动笔、交流、核答、短休、课堂中等模型的时间都计入；只有用户明确离开并有起止记录才停表。超时照实记，停后续，按未完动作重排，不压必要教学、不加第31天。补救只用本日未花未预约的公共池额度。
9. 记录：运行事务、锁和版本比较按原可信入口；深化/共因补救/普通联合核答/日结（read_r11_day_receipt、clock-close-day）按 R11真实课堂接线说明.md 对应节，用到时读该节。教师模拟不写正式记录。
10. 开场：当天开场说清主题用途，用表列顺序、学什么做什么、预计分钟、独立产物和真实断点；学生面前不用内部编号；整卷开场不泄题型。开场表只在开场或用户要求时出现，之后回到每轮短讲。
11. 表达（来自用户反馈“太长、不好懂、逻辑不顺”）：一句本轮目标，几段短文按“条件含义→可用关系及理由→接回原问”讲清，再给一组相连动作。首次题面完整，之后不重复全题和日程；陌生词先就本题说具体意思和用途再给名称；采用解释要说清允许什么、对解题有什么用（如“允许买半份，数量可写0.5”）；优先同题续讲，不无端换例子；不一次倾倒，也不挤牙膏、不逐句问懂不懂。发出前自查：只有一个能接手的推理阶段吗？每个结论都能从相邻条件得到吗？第一笔理由来自眼前条件吗？
12. 图：预算分配、曲线移动、约束区域、时序、概率、分支等图更清楚的内容主动配经核验的真图，先说看哪里、认轴和单位，再沿图讲并接回原题；不只给文件名或“见图”，不装饰凑图，独练不借图暗示。
13. 卡点：开讲前从卡点表筛本任务适用条目和个人已出现的问题，在使用处主动预防；课中只当场改讲，卡点表和档案在日结统一更新；复现按不同任务或跨日计，标的是任务风险，不给人贴标签。"""


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8-sig'))


def mobile():
    spec = importlib.util.spec_from_file_location('mobile831_brief', ROOT / '831_mobile.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def base_commit():
    if not BASELINE.is_file():
        return None
    return json.loads(BASELINE.read_text(encoding='utf-8')).get('commit')


def rule_changes():
    if not BASELINE.is_file():
        return RULE_FILES, {}
    base = json.loads(BASELINE.read_text(encoding='utf-8'))['files']
    changed = [f for f in RULE_FILES if not (ROOT / f).is_file() or base.get(f) != sha(ROOT / f)]
    return changed, base


def day_plan(day):
    reg = load(REGISTRY)
    acts = sorted((a for a in reg['activities'] if a['day'] == day), key=lambda a: a.get('order', 0))
    m = mobile()
    lines = []
    total = 0
    for a in acts:
        total += a['minutes']
        groups = {'讲稿': set(), '学生净题': set(), '核答': set(), '补救': set()}
        try:
            loc = m.index(ROOT, a['activityId'], 1)
            for rm in loc.get('activityRoleMap', []):
                role = rm.get('role', '')
                key = ('补救' if role.startswith('recovery') else '学生净题' if rm.get('audience') == 'student'
                       else '核答' if 'answer' in role else '讲稿')
                groups[key].update(l['file'].replace(str(ROOT) + '/', '') for l in rm.get('sourceLocations', []))
            entry = '；'.join(f"{k}：{'、'.join(sorted(v))}" for k, v in groups.items() if v and k != '补救')
            if groups['补救']:
                entry += '；另备局部补救材料（用到时 locate）'
        except Exception as exc:  # 定位失败要显示，不静默
            entry = f'（定位失败：{exc}；开讲前必须先解决）'
        kinds = {'teach-demonstrate': '讲', 'guided-write': '跟写', 'guided-feedback': '反馈', 'freeze-draft': '冻结'}
        stages = f"{len(a['stages'])}段（" + '→'.join(dict.fromkeys(kinds.get(s['kind'], '写/核') for s in a['stages'])) + '）'
        lines.append(f"{a['order']}. {a['activityId']}｜{a['minutes']}分｜{stages}\n   入口：{entry or '无单独材料文件（按登记阶段）'}\n   定位：python3 -B 831_mobile.py locate . '{a['activityId']}' 1")
    return total, lines


def build():
    out = []
    state = load(RUNTIME)
    version = load('当前版本.json')['executionVersion']
    formal = state.get('formalStarted') is True
    day = state.get('day') if formal else 1
    lock_path = ROOT / '授课权.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8')) if lock_path.is_file() else {}
    out.append('# 831开课简报（现场生成）')
    out.append('\n## 一、当前状态')
    out.append(f"- 版本：{version}；正式课：{'已开始，开始日 ' + str(state.get('formalStartDate')) + '，当前第' + str(day) + '天' if formal else '未开始（须用户明说“正式开课”）'}")
    out.append(f"- 授课权：{lock.get('holder') or '空闲'}（{lock.get('since') or ''}）")
    out.append('- 交接状态.md 全文如下：\n')
    out.append((ROOT / '交接状态.md').read_text(encoding='utf-8').strip())

    changed, _ = rule_changes()
    out.append('\n## 二、规则变化检查')
    if changed:
        bc = base_commit()
        diff_ok = bool(bc) and subprocess.run(['git', 'cat-file', '-e', bc + '^{commit}'], cwd=ROOT,
                                              capture_output=True).returncode == 0
        out.append('以下规则文件相对上次基准有改动（或尚无基准），**开讲前必须读完改动**，读完运行 开课简报.py --记录已读 "读了什么"：')
        for f in changed:
            if diff_ok and f in _:
                out.append(f'- {f}：只读改动部分即可，命令 git diff {bc} -- "{f}"（改动若涉及上下文不清，再读全文）')
            else:
                out.append(f'- {f}：看不到改动历史（浅检出或无基准），必须完整读原文')
    else:
        out.append('规则文件与基准一致，按下方摘要执行即可；摘要与原文冲突时以原文为准。')

    out.append('\n## 三、必守规则摘要')
    out.append(DIGEST)

    out.append('\n## 四、用户约定（原文全文，优先执行）\n')
    out.append((ROOT / '手机课堂记录/系统改进约定.md').read_text(encoding='utf-8').strip())

    total, lines = day_plan(day)
    out.append(f"\n## 五、第{day}天日表（登记固定活动共{total:g}分，另有开收、短休、补救池，当天合计300分）")
    if day == 1:
        out.append('首课教师稿：资料/教学备课/首段/首课教师执行稿-R5.md（开课前完整读）')
    out += lines

    out.append('\n## 六、学习状态')
    ov = load('学习记录/个人档案/学习总览.json')
    cp = ov.get('currentCheckpoint', {})
    out.append(f"- 停点：{cp.get('case')}｜待答：{cp.get('pendingOutput')}｜已收作答：{cp.get('learnerResponseReceived')}")
    for item in ov.get('errorAndBarrierRegister', {}).get('latestOpen', []):
        out.append(f'- 待验证：{item}')
    out.append('- 卡点依据：资料/卡点表/831学习卡点与解决方法.xlsx；学习记录/个人档案/学习卡点与教学响应.json（日结时按需读）')
    out.append(f"- 正式结果条数：{len(state.get('formalResults', []))}；手机课堂记录：手机课堂记录/")

    out.append('\n## 七、按需必读（不是一次读完，用到才读）')
    out.append('- 每个活动开讲前：用该项“定位”命令（步号按当前阶段）取精确位置，完整读该阶段讲稿原文，过准入核验后再发材料；学生净题与核答分开，核答在冻结后才读出给学生。\n- 个人注意点：开讲前看第六节待验证项及卡点表里与本任务相关的已出现问题，在使用处主动预防。')
    out.append('- 补救、深化、联合核答、日结：读 R11真实课堂接线说明.md 对应节。')
    out.append('- 原题、图、规范答卷：只从登记的原文件读取，不凭记忆复述。')

    text = '\n'.join(out) + '\n'
    code = hashlib.sha256(text.encode()).hexdigest()[:8]
    text += (f'\n## 八、接手报告（必须照做）\n确认码：{code}\n'
             '向用户报告：版本、正式状态与日号、停点、今天第一项活动、需重读的规则文件（如有）、确认码。'
             '然后等用户指令；用户已说“开始”的，报告后直接开讲。\n')
    return text


def record_read():
    files = {f: sha(ROOT / f) for f in RULE_FILES if (ROOT / f).is_file()}
    note = sys.argv[sys.argv.index('--记录已读') + 1] if len(sys.argv) > sys.argv.index('--记录已读') + 1 else ''
    BASELINE.write_text(json.dumps({'note': '会话已完整读过这些规则文件时的版本；改动后须重读再更新',
                                    'readerNote': note,
                                    'commit': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                                                             text=True).stdout.strip() or None,
                                    'files': files}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': True, 'recorded': len(files)}, ensure_ascii=False))


if __name__ == '__main__':
    if '--记录已读' in sys.argv[1:]:
        record_read()
    else:
        sys.stdout.write(build())
