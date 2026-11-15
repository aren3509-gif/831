"""831 开课简报：新会话接手时读的精简入口。只读仓库数据，仅标准库。

用法（仓库根目录）：
  python3 -B 开课简报.py                       输出简报（每次从真实数据现场生成）
  python3 -B 开课简报.py --记录已读 "读了什么"   本会话读完简报列出的规则改动后记录（只存本检出，不影响别的会话）
  python3 -B 开课简报.py --更新摘要基准 "改了什么"   作者改完摘要后登记“待复核”基准（不具免读效力）
  python3 -B 开课简报.py --复核通过 "谁、何时复核"  另一端非作者复核通过后，把待复核基准转为已复核（才具免读效力）

简报是索引和摘要，不是放行：材料释放仍以课堂准入核验R5.py为准；摘要与原文冲突以原文为准。
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / '开课简报基准.json'
RULE_FILES = [
    'AGENTS.md', 'AGENTS.override.md', 'CLAUDE.md', '当前版本.json',
    '方案/带学规则.md', '方案/带学规则.json', '方案/课堂执行/正式教学新会话交接.md',
    '方案/课堂执行/模型与强度切换规则.md', '方案/课堂执行/模型与强度切换规则.json',
    '方案/课堂执行/正式教学新会话交接-模型策略补充.md',
    '方案/系统维护/20261110-评价闭环R11/R11真实课堂接线说明.md', '协作入口.md',
    '方案/课堂执行/第13轮提分规则.md',
    '方案/课堂执行/第13轮开头练与周限时练执行.md',
    '手机课堂记录/831讲课框架.md',
    '手机课堂记录/系统改进约定.md',
    '方案/课堂执行/系统教师问题闭环/实际执行说明.md',
    '方案/课堂执行/日结三方复盘与次日改进闭环.md',
]
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
KINDS = {'teach-demonstrate': '讲', 'guided-write': '跟写', 'guided-feedback': '反馈', 'freeze-draft': '冻结',
         'preview': '预览'}

DIGEST = """\
1. 授权（AGENTS.md、CLAUDE.md）：正式课须用户当次新消息明说“正式开课”才开第1天（开课程序 start_formal_from_live_user 只认这四字）；迁移命令、截图、旧口令都不算。已开课后以运行账为准，禁止重开第1天。
2. 放行（带学规则.md 第31行、CLAUDE.md）：任何正式材料释放、结果登记前，先用 方案/课堂执行/课堂准入核验R5.py 对当前活动、阶段、材料核准；材料、题目、答卷、图、帮助、时间、评分范围分开。831_mobile.py locate 只是位置索引，不是放行。工具或核验失败就停，不靠记忆发材料。
3. 教法（带学规则.md 第13—17行）：每轮一个完整小目标。先呈现完整题面，说清求什么；用当前对象、数字、单位解释新词；分清原给条件、推得事实、采用解释。顺序：所求→条件与合法范围→眼前结构→选法与第一笔理由（只用已给或已教信息）→连续推导→回题检查→完整接手。数学式当场给全，分数用横线。
4. 分轮（AGENTS.md、带学规则.md 第31行）：两长工具按当前目标逐轮 讲→写→冻结→核答，前轮真实核答核清后才进后轮；各轮保自己的尝试、最终稿和冻结绑定，汇合时保全两轮全部输出；不借共同尝试或局部快照冒充整工具就绪。半稿、求助先保真记录，课堂等待照计时。
5. 净题与图（带学规则.md 第17、21行）：独立阶段只发学生净题，不夹答案、方法标题、提示图。需要图时实际展示并解释轴、单位、对象、变化和经济含义；含答案图只在讲解或冻结后核答时出现。
6. 核答（带学规则.md 第19、27行）：原问全部输出核完，才给规范答卷、同型框架、小结（三者同一主线）。半稿、求助、最终稿、未答、对教师表达的批评分开记；错误最终稿照样保存并核答；未答不记错。
7. 遇阻（带学规则.md 第27行）：先查教师自己的表达、题面、图是否展示、条件是否够下第一笔；教师造成的困惑不记学生错。修最早断点，让学生补一段，再撤新增提示复验；局部修复只记该断点，不冒充独立、保持、迁移。
8. 证据边界（带学规则.md 第23—25、43—47行，正式教学新会话交接.md）：读过、交卷、正确、独立、保持、迁移、限时各自要证据，一次做对不等于掌握。保持身份须同时满足：真实成功的完整无提示基线、同一份稿的版本内容与实际核答时间绑定、与本次真实开始作答相隔至少2个自然日、且核答后至少2个实际学习日——间隔够了只是必要条件，不能单凭间隔记保持；缺日期锚不阻练习，只不给保持。20条类型复验只是安全完整任务到保护原问的类型检验，不是该原问重做，不授原问保持；4来源政策分析报告只登记自身11输出5目标，不代授原问保持。代表题、短检不授关联原问全范围保持；换数或已教分支不冒未见迁移。2019/2023保护卷先180分钟限时冻结，再分别44/9分钟无提示续做，限时稿不回填。
9. 时间（带学规则.md 第9、29行）：每天总占用300分钟上限，讲解、动笔、交流、核答、短休、课堂中等模型、模型切换说明的时间都计入；只有用户明确离开并有起止记录才停表。超时照实记，停后续，按未完动作重排，不压必要教学、不加第31天。补救只用本日未花未预约的公共池额度。
10. 记录（R11真实课堂接线说明.md）：运行事务、锁和版本比较走原可信入口；深化、共因补救、普通联合核答（begin-original-check→observe→finish-original-check）、日结（read_r11_day_receipt、clock-close-day）按该说明对应节，用到时读该节。教师模拟不写正式记录。
11. 开场（带学规则.json dailyOpeningPresentation）：当天开场说清主题用途，用表列顺序、学什么做什么、预计分钟、独立产物和真实断点；学生面前不用内部编号；整卷开场不泄题型。开场表只在开场或用户要求时出现，之后回到每轮短讲。
12. 表达（带学规则.json currentTeachingExpressionCorrection、dialogueTeachingPacing；来自用户反馈“太长、不好懂、逻辑不顺”）：一句本轮目标，几段短文按“条件含义→可用关系及理由→接回原问”讲清，再给一组相连动作。首次题面完整，之后不重复全题和日程；陌生词先就本题说具体意思和用途再给名称；采用解释要说清允许什么、对解题有什么用（如“允许买半份，数量可写0.5”）；优先同题续讲，不无端换例子；不一次倾倒，也不挤牙膏、不逐句问懂不懂。发出前自查：只有一个能接手的推理阶段吗？每个结论能从相邻条件得到吗？第一笔理由来自眼前条件吗？
13. 图（带学规则.json visualTeaching）：预算分配、曲线移动、约束区域、时序、概率、分支等图更清楚的内容主动配经核验的真图，先说看哪里、认轴和单位，再沿图讲并接回原题；不只给文件名或“见图”，不装饰凑图，独练不借图暗示。
14. 卡点（带学规则.json barrierInformedTeaching）：开讲前从卡点表筛本任务适用条目和个人已出现的问题，在使用处主动预防；课中只当场改讲，卡点表和档案在日结统一更新；复现按不同任务或跨日计，标的是任务风险，不给人贴标签。
15. 条件（带学规则.md 第15行）：必要条件首次使用前判断、操作处引用、解后核对；分母不为零、正财富、内点、稳态可行性等不能求完才补。
16. 试课与接手（带学规则.md 第7、17行）：试课零正式内容和分钟抵扣，试课正确只帮助选讲法和保留曝光，不能先测后跳讲正式内容；同一次正式学习已正确的步骤可连贯调用。接手任务必须自足：全部给定式、参数、单位、定义域、概率、支付规则和所求随题出现。
17. 框架与异解（带学规则.md 第19行）：同型框架要教识别条件、第一笔、逐步产物、失效分支和本类检查，不能用几句口号；异解按条件和推理审，不要求照抄主解；没有官方评分依据时不编分数，不称官方满分答案。用户要求把已尝试题完整重讲并附答卷时直接响应。
18. 模型（模型与强度切换规则.md、CLAUDE.md）：只推荐当前软件实际能选的模型和强度；GPT 端默认 GPT-6.1 Sol＋High，Claude 端用能稳定达到原质量的常用模型，不把一端的型号套到另一端。遇阻先诊断教师表达和题面，再考虑升级；切换前说明“建议切换到什么、原因、本轮范围、何时换回”，完成后主动提醒换回；未见切换证据不说已切换。切换不产生节余或学习结果，课堂内切换时间计入300分钟。
8. 提分规则（第13轮提分规则.md）：每天开头错题间隔重写、文字题回忆、读题快练；动笔前写读题三行；讲少练多，备查段默认不讲；求导先写公式、解完代回；核答给估计得分率和丢分原因；超时按优先级移入回补池并记录；第7、14、21、28天周复盘。
19. 讲课预防与三表（831讲课框架.md、系统教师问题闭环/实际执行说明.md）：开讲前核系统材料和本任务相关卡点；每段发前核教师防线，具体对象先于命名、说法主法连贯、操作先讲目的和怎么想到、工具范围覆盖接手、交付明确、图式手机可读，必讲续讲完成才换段。学习卡点、教师T、系统S分责任，已有逐条关联索引串证据与下一步；学生卡住先查教师/材料/显示，课中仅改讲法，日结登记与维护。乙型独立题提交前不发思路或个性防错提示，旧表关闭不等于新防线通过；快捷步骤只在确实适用并演示后使用，不强加快法三问。备课按原选法门槛择优并检查核心关系能否继续适用，一小块一个主要新对象，核答新词也先释义；上传/报日号/维护不是开课，必读未完先停。三表按环节与真实信号检索，共证据而分责任，重点清单不预填；同一收口理由只提示一次，用户选继续后照常教，实质新硬边界仍依原约定。
20. 课程日与日结分工（系统改进约定.md、带学规则.md/json最新条款）：用户说开第几天就是第几天，不按自然日期追进度；停课不自动换日或压缩赶课。真实记录用于定位和保留未完，具体前置与准入仍核，不伪造完成。每天按真实反馈及学习、教学情况反查全系统相关正文与副本，小修改Claude直接改并核验保存，大修改Claude写清证据、范围、改法、保留边界及验收指令交GPT；已有明确授权不反复问，真实逻辑冲突先报告。
21. 实际已讲与重讲（831讲课框架.md）：备课先按固定规则自行走完示范和接手；课中后台留实际演示、条件、范围、图与未完清单，发送/接手/核清分开。小结与接手按真实已教核，重讲完整重发当前段，未到核答不泄露答案；学生说乱、断、看不懂先查教师，不推断困倦；日结按真实反馈时间顺序逐条对证据。
22. 日结五步与次课验收（日结三方复盘与次日改进闭环.md）：每次含中途停止，学生/讲课/系统各写有证据的好坏；真实有效讲法固化框架，讲稿等由Claude写七项完整指令交GPT维护，原样放交接和日结消息；GPT施工后核验推送释放，来不及逐条未完成并保真交接。次课首条报昨日改进X/Y/Z并逐项读提交与文件；已知错误/缺准入仍停受影响内容。日结消息按提交号→所学→三方好坏→完整指令→今晚复习卡。
"""


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha(p):
    return sha_bytes(p.read_bytes())


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8-sig'))


def git(*args):
    p = subprocess.run(['git', *args], cwd=ROOT, capture_output=True)
    return p.returncode, p.stdout


def mobile():
    spec = importlib.util.spec_from_file_location('mobile831_brief', ROOT / '831_mobile.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def session_file():
    rc, out = git('rev-parse', '--absolute-git-dir')
    return Path(out.decode().strip()) / '831-brief-read.json' if rc == 0 else None


def session_read():
    f = session_file()
    return json.loads(f.read_text(encoding='utf-8')) if f and f.is_file() else {}


def baseline():
    """返回 (已复核基准或None, 待复核基准或None)。旧格式（无 reviewed 字段）一律视为待复核。"""
    if not BASELINE.is_file():
        return None, None
    b = json.loads(BASELINE.read_text(encoding='utf-8'))
    if 'reviewed' in b or 'pending' in b:
        return b.get('reviewed'), b.get('pending')
    return None, b


def rule_check():
    """返回 (摘要状态说明, [每个需读文件的说明])。"""
    b, pending = baseline()
    b = b or {}
    covers = b.get('digestCovers', {})
    commit = b.get('commit')
    read = session_read()
    lines = []
    for f in RULE_FILES:
        p = ROOT / f
        if not p.is_file():
            lines.append(f'- {f}：文件缺失，先诊断')
            continue
        cur = sha(p)
        if covers.get(f) == cur:
            continue
        if read.get(f) == cur:
            lines.append(f'- {f}：摘要未覆盖此版本，但本会话已读过（{read.get("_note", "")[:40]}）')
            continue
        diff_ok = False
        if commit and f in covers:
            rc, old = git('show', f'{commit}:{f}')
            diff_ok = rc == 0 and sha_bytes(old) == covers[f]  # 基准提交中的文件必须正是摘要覆盖的版本
        if diff_ok:
            lines.append(f'- {f}：摘要未覆盖此改动，必须读改动部分：git diff {commit} -- "{f}"（上下文不清再读全文）')
        else:
            lines.append(f'- {f}：摘要未覆盖此版本，且无法可靠取得差分，必须完整读原文')
    digest_ok = bool(b) and b.get('digestSHA256') == sha_bytes(DIGEST.encode())
    status = (f"已复核基准：{b.get('updatedAt', '无') if b else '尚无（所有监控文件须读全文）'}"
              + (f"｜{b.get('auditNote', '')}｜复核：{b.get('reviewNote', '')}" if b else ''))
    if pending:
        status += f"\n待复核基准（不具免读效力）：{pending.get('updatedAt')}｜{pending.get('auditNote', '')}"
    if b and not digest_ok:
        status += '\n**摘要正文自上次复核后已改动：开讲前须对照第三节各条所注原文完整核实。**'
    return status, lines


def stage_seq(stages):
    out = []
    for s in stages:
        k = s['kind']
        name = KINDS.get(k) or ('完整写' if 'write' in k else '核答' if ('feedback' in k or 'check' in k) else k)
        out.append(f"{name}{s['minutes']:g}")
    return '→'.join(out)


def completed_ids(state):
    c = state.get('completedStages') or {}
    if isinstance(c, dict):
        return set(c)
    return {x.get('stageId') if isinstance(x, dict) else x for x in c}


def day_plan(day, done):
    reg = load(REGISTRY)
    acts = sorted((a for a in reg['activities'] if a['day'] == day), key=lambda a: a.get('order', 0))
    m = mobile()
    lines, total, resume = [], 0, None
    for a in acts:
        total += a['minutes']
        groups = {'讲稿': set(), '学生净题': set(), '核答': set(), '补救': set()}
        step = next((i for i, s in enumerate(a['stages'], 1) if s['stageId'] not in done), None)
        if step and resume is None:
            resume = (a['activityId'], step, a['stages'][step - 1])
        try:
            loc = m.index(ROOT, a['activityId'], step or 1)
            for rm in loc.get('activityRoleMap', []):
                role = rm.get('role', '')
                key = ('补救' if role.startswith('recovery') else '学生净题' if rm.get('audience') == 'student'
                       else '核答' if 'answer' in role else '讲稿')
                groups[key].update(l['file'].replace(str(ROOT) + '/', '') for l in rm.get('sourceLocations', []))
            entry = '；'.join(f"{k}：{'、'.join(sorted(v))}" for k, v in groups.items() if v and k != '补救')
            if groups['补救']:
                entry += '；另备局部补救材料（用到时 locate）'
        except Exception as exc:
            entry = f'（定位失败：{exc}；开讲前必须先解决）'
        state = '已完成' if step is None else f'从第{step}段起'
        lines.append(f"{a['order']}. {a['activityId']}｜{a['minutes']:g}分｜{state}｜阶段：{stage_seq(a['stages'])}\n"
                     f"   入口：{entry or '无单独材料文件（按登记阶段）'}\n"
                     f"   定位：python3 -B 831_mobile.py locate . '{a['activityId']}' {step or 1}")
    return total, lines, resume


def build():
    out = []
    state = load(RUNTIME)
    version = load('当前版本.json')['executionVersion']
    formal = state.get('formalStarted') is True
    day = state.get('day') if formal else 1
    lock_path = ROOT / '授课权.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8')) if lock_path.is_file() else {}
    done = completed_ids(state)
    plan_day = day
    total, plan_lines, resume = day_plan(day, done)

    out.append('# 831开课简报（现场生成）')
    out.append('\n## 一、当前状态与真实停点（以运行账为准）')
    out.append(f"- 版本：{version}｜授课权：{lock.get('holder') or '空闲'}（{lock.get('since') or ''}）")
    if formal:
        clock = state.get('occupiedClock') or {}
        sealed = clock.get('closed') is True
        out.append(f"- 正式课：已开始，开始日 {state.get('formalStartDate')}，当前第{day}天"
                   f"{'（本日已封存）' if sealed else ''}；正式结果 {len(state.get('formalResults', []))} 条")
        out.append('- **处理顺序**：活跃事务 → 未结欠时 → 欠项与未完（含上日带入、条件深化待完成）→ 进行中尝试 → 计划恢复点。'
                   '前一类有内容时先处理它，不从后面另起；本节任一项读取失败就停下诊断，不开讲。')
        gate = None
        try:
            spec = importlib.util.spec_from_file_location('gate831_brief', ROOT / '方案/课堂执行/课堂准入核验R5.py')
            gate = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(gate)
        except Exception as exc:
            out.append(f'- **课堂准入模块加载失败：{str(exc)[:200]}。先诊断，不要开讲或发材料。**')

        def show(label, value, limit=400):
            text = json.dumps(value, ensure_ascii=False) if value else ''
            out.append(f"- {label}：{(text[:limit] + ('…' if len(text) > limit else '')) if value else '无'}")
        out.append('- 活跃事务（运行账直读）：')
        show('  补救执行中', state.get('recoveryActiveExecution'))
        show('  条件深化执行中', state.get('extensionActiveExecution'))
        show('  普通联合核答执行中', state.get('originalCheckActiveExecution'))
        out.append('- 未结欠时（运行账直读）：')
        show('  条件深化欠时', state.get('extensionTimeDebts'))
        show('  普通欠时', state.get('normalTimeDebt'))
        show('  整卷欠时', state.get('paperTimeDebt'))
        show('上一日带入的未完', state.get('pendingWorkFromPreviousDay'), 800)
        if sealed:
            ok = gate is not None and clock.get('closedSHA256') == gate.recovery.object_sha(
                {k: v for k, v in clock.items() if k != 'closedSHA256'})
            ev = clock.get('closeEvidence') or {}
            if not ok:
                out.append('- **本日封存校验不一致：先诊断，不要换日或开讲。**')
            else:
                out.append('- 本日已正常封存（封存校验一致）。下一步只能按原可信换日流程 advance_occupied_day 明确进入下一日：'
                           '须原样带入下列未完清单，并实核次日开场与后继排程；不按日期自动换日、不重开本日。')
                show('  封存时的未完清单', ev.get('pendingWork'), 1200)
                show('  教师核定的下一起点', ev.get('nextStart'), 400)
        else:
            try:
                rec = gate.read_r11_day_receipt()
                out.append(f"- 日结只读回执：状态 {rec.get('status')}｜当前阶段 {rec.get('currentStageId')}")
                pend = rec.get('pendingCandidates') or []
                out.append(f"- 回执欠项 {len(pend)} 项" + ('：' if pend else '（无）'))
                for row in pend[:15]:
                    out.append(f"  · {row.get('id')}｜{row.get('kind')}｜{str(row.get('reason'))[:120]}")
                if len(pend) > 15:
                    out.append(f'  · ……另 {len(pend) - 15} 项，须运行 read_r11_day_receipt 读全')
                show('条件深化待完成（回执）', rec.get('conditionalDepthPending'), 800)
            except Exception as exc:
                out.append(f'- **日结只读回执生成失败（本日未封存）：{str(exc)[:200]}。先诊断，不要开讲或发材料。**')
        att = state.get('activeAttempts') or {}
        frz = state.get('frozenDrafts') or {}
        out.append(f"- 进行中的尝试：{('、'.join(list(att)[:8]) or '无')}")
        out.append(f"- 已冻结稿：{len(frz)} 份{('（最近：' + '、'.join(list(frz)[-5:]) + '）') if frz else ''}；已完成阶段 {len(done)} 段")
        if sealed and day < 30:
            plan_day = day + 1
            total, plan_lines, resume = day_plan(plan_day, done)
        if resume:
            out.append(f"- 第{plan_day}天计划恢复点：{resume[0]} 第{resume[1]}段（{resume[2]['stageId']}，{resume[2]['kind']}）。")
        else:
            out.append(f'- 第{plan_day}天计划阶段均已完成；若上面无事务、欠时和未完，按日结处理。')
        cp = json.dumps(state.get('checkpoint'), ensure_ascii=False)
        out.append(f"- 运行账 checkpoint 原文：{cp[:1200]}{'…（截断，需要时读运行账）' if len(cp) > 1200 else ''}")
    else:
        out.append('- 正式课：未开始（须用户明说“正式开课”）。今日恢复点：第1天第1项第1段。')
        ov = load('学习记录/个人档案/学习总览.json').get('currentCheckpoint', {})
        out.append(f"- 课前试课停点（仅用于用户说“恢复试课”）：{ov.get('case')}｜待答：{ov.get('pendingOutput')}｜已收作答：{ov.get('learnerResponseReceived')}")
    out.append('- 交接状态.md 是索引，与上面运行账不符时以运行账为准，先停下核对并告诉用户。全文：\n')
    out.append((ROOT / '交接状态.md').read_text(encoding='utf-8').strip())

    status, need = rule_check()
    out.append('\n## 二、规则变化检查')
    out.append(status)
    if need:
        out.append('以下规则文件**开讲前必须读**；读完运行 python3 -B 开课简报.py --记录已读 "读了什么"（只记本会话）：')
        out += need
    else:
        out.append('监控的规则文件均为摘要已覆盖的版本。仍须按第七节在用到时读对应原文。')

    out.append('\n## 三、必守规则摘要（每条注明原文出处，冲突以原文为准）')
    out.append(DIGEST)

    out.append('\n## 四、用户约定（原文全文，优先执行）\n')
    out.append((ROOT / '手机课堂记录/系统改进约定.md').read_text(encoding='utf-8').strip())

    cfg = next((d for d in load('方案/30天任务配置.json')['days'] if d['day'] == plan_day), {})
    out.append(f"\n## 五、第{plan_day}天日表与时间（当天合计 {cfg.get('capacityMinutes', 300):g} 分）")
    out.append(f"- 固定活动 {cfg.get('fixedMinutes', total):g} 分｜开收 {cfg.get('openingMinutes', 0):g} 分｜必要短休 "
               f"{cfg.get('necessaryRestMinutes', 0):g} 分｜公共补救/等待池 {cfg.get('repairReserveMinutes', 0):g} 分"
               f"｜其他 {cfg.get('otherFlexMinutes', 0):g} 分。以上是计划点估，实际用时按真实时钟。")
    if plan_day == 1:
        out.append('- 首课教师稿：资料/教学备课/首段/首课教师执行稿-R5.md（开课前完整读）')
    out.append('- 阶段按登记真实顺序列出（讲/跟写/反馈/完整写/冻结/核答 + 分钟），逐轮完成，不跳段：')
    out += plan_lines

    out.append('\n## 六、学习状态')
    ov = load('学习记录/个人档案/学习总览.json')
    for item in ov.get('errorAndBarrierRegister', {}).get('latestOpen', []):
        out.append(f'- 待验证：{item}')
    out.append('- 卡点依据：资料/卡点表/831学习卡点与解决方法.xlsx；学习记录/个人档案/学习卡点与教学响应.json（开讲前筛本任务相关条目；日结时更新）')
    out.append('- 手机课堂记录：手机课堂记录/')

    out.append('\n## 七、按需必读（用到才读，但用到必须读原文）')
    out.append('- 开讲前必读：手机课堂记录/831讲课框架.md、方案/课堂执行/系统教师问题闭环/实际执行说明.md；按本任务读取三表当前相关项，逐段执行发送自查，日结保真实证据。')
    out.append('- 每个活动开讲前：用该项“定位”命令（步号按当前段）取精确位置，完整读该段讲稿原文，过准入核验后再发材料；学生净题与核答分开，核答在冻结后才读出给学生。')
    out.append('- 补救、深化、联合核答、日结：读 R11真实课堂接线说明.md 对应节。')
    out.append('- 保持、复验、迁移、限时判定前：读 方案/带学规则.md 第23—25、43—47行及正式教学新会话交接.md 对应段。')
    out.append('- 写规范答卷、同型框架、核异解或改讲接手任务前：读 方案/带学规则.md 第15—19行。')
    out.append('- 考虑切换模型时：读 方案/课堂执行/模型与强度切换规则.md。')
    out.append('- 原题、图、规范答卷：只从登记的原文件读取，不凭记忆复述。')

    text = '\n'.join(out) + '\n'
    code = sha_bytes(text.encode())[:8]
    bj = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')
    text += (f'\n## 八、接手报告（必须照做）\n简报标识：{code}（生成于 {bj} 北京时间；只标识本次简报内容，不证明已读或已获准入）\n'
             '向用户报告：版本、正式状态与日号、真实恢复点、需读的规则改动（如有）、简报标识。'
             '然后等用户指令；用户已说“开始”的，报告后直接开讲。\n')
    return text


def record_read(note):
    f = session_file()
    if not f:
        raise SystemExit('不在 Git 检出中，无法记录本会话已读。')
    data = session_read()
    data.update({rel: sha(ROOT / rel) for rel in RULE_FILES if (ROOT / rel).is_file()})
    data['_note'] = note
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': True, 'scope': '仅本检出', 'note': note}, ensure_ascii=False))


def write_baseline(reviewed, pending):
    BASELINE.write_text(json.dumps({
        'meaning': '已复核＝摘要第三节已对照这些版本的规则文件写成并经非作者复核，才免除重读；待复核不免读。都不代表任何会话已读',
        'reviewed': reviewed, 'pending': pending}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def approve(note):
    if len(note.strip()) < 6:
        raise SystemExit('请写明复核方、时间及结论。')
    reviewed, pending = baseline()
    if not pending:
        raise SystemExit('没有待复核基准。')
    now = {f: sha(ROOT / f) for f in RULE_FILES if (ROOT / f).is_file()}
    if now != pending['digestCovers'] or sha_bytes(DIGEST.encode()) != pending['digestSHA256']:
        raise SystemExit('规则文件或摘要正文已不是待复核时的版本；须重新登记并复核。')
    rc, head = git('rev-parse', 'HEAD')
    head = head.decode().strip()
    for f, h in pending['digestCovers'].items():  # 锚定到当前提交，且该提交中的文件正是所复核版本
        rc2, old = git('show', f'{head}:{f}')
        if rc != 0 or rc2 != 0 or sha_bytes(old) != h:
            raise SystemExit(f'当前提交中的 {f} 不是所复核版本（可能未提交）；先提交再复核。')
    write_baseline(dict(pending, commit=head, reviewNote=note.strip(),
                        reviewedAt=datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')), None)
    print(json.dumps({'passed': True, 'scope': '已复核基准生效，须随 save 推送'}, ensure_ascii=False))


def update_baseline(note):
    demand_note = note.strip()
    if len(demand_note) < 10:
        raise SystemExit('请写明：摘要按哪些规则改动更新了什么。')
    rc, out = git('rev-parse', 'HEAD')
    dirty = [f for f in RULE_FILES if git('diff', '--quiet', 'HEAD', '--', f)[0] != 0]
    if rc != 0 or dirty:
        raise SystemExit('规则文件有未提交改动，先单独提交规则改动再更新基准（否则差分基点不准）：' + '、'.join(dirty))
    reviewed, _ = baseline()
    write_baseline(reviewed, {
        'digestCovers': {f: sha(ROOT / f) for f in RULE_FILES if (ROOT / f).is_file()},
        'digestSHA256': sha_bytes(DIGEST.encode()),
        'commit': out.decode().strip() if rc == 0 else None,
        'updatedAt': datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M'),
        'auditNote': demand_note,
    })
    print(json.dumps({'passed': True, 'scope': '待复核基准，不具免读效力；复核通过后运行 --复核通过'}, ensure_ascii=False))


if __name__ == '__main__':
    args = sys.argv[1:]
    if args[:1] == ['--记录已读']:
        record_read(' '.join(args[1:]) or '未写说明')
    elif args[:1] == ['--复核通过']:
        approve(' '.join(args[1:]))
    elif args[:1] == ['--更新摘要基准']:
        update_baseline(' '.join(args[1:]))
    else:
        sys.stdout.write(build())
