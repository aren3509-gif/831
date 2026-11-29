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
import re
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
    '发送闸门/说明.md',
]
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
KINDS = {'teach-demonstrate': '讲', 'guided-write': '跟写', 'guided-feedback': '反馈', 'freeze-draft': '冻结',
         'preview': '预览'}

DIGEST = """\
1. 授权（AGENTS.md、CLAUDE.md）：开课状态、日号和断点读现行运行账；已有正式学习史时，按当次口令及可信事务接续。仅首次空账初始化使用“正式开课”。维护、迁移、旧口令均不启动真实课堂。
2. 放行（带学规则.md 对应条款、CLAUDE.md）：任何正式材料释放、结果登记前，先用 方案/课堂执行/课堂准入核验R5.py 对当前活动、阶段、材料核准；材料、题目、答卷、图、帮助、时间、评分范围分开。831_mobile.py locate 只是位置索引，不是放行。工具或核验失败就停，不靠记忆发材料。
3. 教法（带学规则.md 对应条款）：每轮一个完整小目标。先呈现完整题面，说清求什么；用当前对象、数字、单位解释新词；分清原给条件、推得事实、采用解释。顺序：所求→条件与合法范围→眼前结构→选法与第一笔理由（只用已给或已教信息）→连续推导→回题检查→完整接手。数学式当场给全，分数用横线。
4. 分轮（AGENTS.md、带学规则.md 对应条款）：两长工具按当前目标逐轮 讲→写→冻结→核答，前轮真实核答核清后才进后轮；各轮保自己的尝试、最终稿和冻结绑定，汇合时保全两轮全部输出；不借共同尝试或局部快照冒充整工具就绪。半稿、求助先保真记录，课堂等待照计时。
5. 净题与图（带学规则.md 对应条款）：独立阶段只发学生净题，不夹答案、方法标题、提示图。需要图时实际展示并解释轴、单位、对象、变化和经济含义；含答案图只在讲解或冻结后核答时出现。
6. 核答（带学规则.md 对应条款）：原问全部输出核完，才给规范答卷、同型框架、小结（三者同一主线）。半稿、求助、最终稿、未答、对教师表达的批评分开记；错误最终稿照样保存并核答；未答不记错。
7. 遇阻（带学规则.md 对应条款）：先查教师自己的表达、题面、图是否展示、条件是否够下第一笔；教师造成的困惑不记学生错。修最早断点，让学生补一段，再撤新增提示复验；局部修复只记该断点，不冒充独立、保持、迁移。
8. 证据边界（带学规则.md、正式教学新会话交接.md）：读过、交卷、正确、独立、保持、迁移、限时各有证据，一次正确不算掌握。保持须真实完整无提示成功基线、同稿版本内容与实际核答绑定、到本次真实开始至少2自然日，且核答后至少2实际学习日；缺日期锚可练习但不给保持。20条类型复验不授原问保持；四来源报告只登记自身11输出5目标。代表题/短检不授关联原问全范围保持；换数或已教分支不算未见迁移。2019/2023卷先180分钟限时冻结，再44/9分钟无提示续做，限时稿不回填。
9. 时间（带学规则.md、系统改进约定.md）：每日300分钟总占用包括讲、写、交流、核答、短休、课堂等待与切换说明；明确离开且有真实起止证据才停表。到上限停在完整目标处报告；仅用户实时明确继续才续，超时照实记，不压必要教学、不挤后日或擅加总天数。补救只用本日未花未预约公共池；第1天续另起时段不重置旧钱包；到300分钟停在完整目标处报告，用户当次明确继续才可信续时，超时照实记、不占后日300分钟。
10. 记录（R11真实课堂接线说明.md）：运行事务、锁和版本比较走原可信入口；深化、共因补救、普通联合核答（begin-original-check→observe→finish-original-check）、日结（read_r11_day_receipt、clock-close-day）按该说明对应节，用到时读该节。教师模拟不写正式记录。
11. 每日开场（带学规则.md、831讲课框架.md）：开场仅发附录E四块：今天要拿下的考试任务、从题目倒推的主线与学习顺序、每部分为什么学、今天要交的东西与计划时长。真实断点和当前欠项写进接手报告。开场单发一条，待学生回复再进入教学。
12. 表达（带学规则.json currentTeachingExpressionCorrection、dialogueTeachingPacing）：一句目标，按条件含义→可用关系与理由→接回原问连续讲清，再给一组接手。首次完整题面，之后不重复日程；陌生词先说本题含义用途，采用解释说清允许什么、如何用于解题。优先同题续讲，不无端换例子、不倾倒或挤牙膏。过闸核：一个可接手阶段、相邻因果能接上、第一笔只依眼前条件。
13. 图（带学规则.json visualTeaching）：预算分配、曲线移动、约束区域、时序、概率、分支等图更清楚的内容主动配经核验的真图，先说看哪里、认轴和单位，再沿图讲并接回原题；不只给文件名或“见图”，不装饰凑图，独练不借图暗示。
14. 卡点（带学规则.json barrierInformedTeaching）：开讲前从卡点表筛本任务适用条目和个人已出现的问题，在使用处主动预防；课中只当场改讲，卡点表和档案在日结统一更新；复现按不同任务或跨日计，标的是任务风险，不给人贴标签。
15. 条件（带学规则.md 对应条款）：必要条件首次使用前判断、操作处引用、解后核对；分母不为零、正财富、内点、稳态可行性等不能求完才补。
16. 试课与接手（带学规则.md 对应条款）：试课零正式内容和分钟抵扣，试课正确只帮助选讲法和保留曝光，不能先测后跳讲正式内容；同一次正式学习已正确的步骤可连贯调用。接手任务必须自足：全部给定式、参数、单位、定义域、概率、支付规则和所求随题出现。
17. 框架与异解（带学规则.md 对应条款）：同型框架要教识别条件、第一笔、逐步产物、失效分支和本类检查，不能用几句口号；异解按条件和推理审，不要求照抄主解；没有官方评分依据时不编分数，不称官方满分答案。用户要求把已尝试题完整重讲并附答卷时直接响应。
18. 模型（模型与强度切换规则.md、CLAUDE.md）：只推荐当前软件实际能选的模型和强度；GPT 端默认 GPT-6.1 Sol＋High，Claude 端用能稳定达到原质量的常用模型，不把一端的型号套到另一端。遇阻先诊断教师表达和题面，再考虑升级；切换前说明“建议切换到什么、原因、本轮范围、何时换回”，完成后主动提醒换回；未见切换证据不说已切换。切换不产生节余或学习结果，课堂内切换时间计入300分钟。
19. 提分规则（第13轮提分规则.md）：每天开头错题间隔重写、文字题回忆、读题快练；教学类读题练先写三行，独立净题不另加步骤提示；讲少练多，必要条件及分支随主线讲清；求导先写公式、解完代回；核答给估计得分率和丢分原因；有时间冲突先保真实账、依赖及必要输出，逐项核实可支付的重排或回补；第7、14、21、28天周复盘。
20. 课程日与日结分工（系统改进约定.md、带学规则.md/json）：用户2026-11-18 05:27原话“我打算重启第一天，从开场白开始重新教我”，第1天按“第1天重启”从开场白完整重教（取代2026-11-16“甲”所定第1天续的课堂顺序）：开场白→A1讲解（不重做）→T08讲解→各冻结原稿在对应位置补核答（只核原稿、给得分率和丢分原因，不重抄）→A2/A3/B1讲解与补核→B2→B3→原日表4—11；已有记录全部保留，重讲记复习、旧证据和时间不变，可分多次续段上完。第二轮问题2原话“甲”（2026-11-16 08:38）选到300分钟停完整目标报告，当次明确继续才可信续时，超时照实记、不占后日300分钟；政策选择不代现场继续证据。clock-continue-day保day=1、旧封存及公共池账，原欠项实核清且续段封存后才用advance_occupied_day进2。“开始今天的课／开始第1天／重启第1天”都按第1天重启接续；“开始第2天”但仍有欠项时先报告请确认，不自动换日。授课端日结直接保存当天真实学习记录、闸门日报与只追加文件；交接写入日报交接节，有效做法须关联放行及学生反馈证据后追加到“发送闸门/追加/已验证有效做法.json”。受保护的框架和其余系统文件由GPT按七项维护指令装入。大小只参考优先级，已有授权不反复问，真实冲突先报告。
21. 讲课预防与三表（831讲课框架.md、系统教师问题闭环/实际执行说明.md）：按任务及真实信号筛学习卡点、教师T和系统S，共证据而分责任；旧关闭不代新防线通过。逐段由发送闸门核对：具体对象先于命名、主法连贯、操作先讲目的和想到的依据、工具覆盖接手、交付明确、图式手机可读、续讲完成才换段。卡住先查教师/材料/显示，课中改讲，日结登记维护；独立题提交前不发思路或防错提示。备课择优并核核心关系适用范围，一小块一个主要新对象，核答新词先释义；快法只在适用且示范后用。数二经验不搬编号、预算或学习史。上传/报日号/维护不等于开课，必读未完先停；收口同一理由只提示一次，用户选继续就照常教，新硬边界依约定。
22. 全系统要求、已讲与重讲（系统改进约定.md 本会话要求的全系统适用、带学规则.md、831讲课框架.md）：本会话全部要求覆盖全系统备课、教学、记录、维护、验收及以后每一天。每个讲解段和完整目标均有按实际已教内容写的小结；独立题、复验、限时题在交稿冻结及核答后给。备课逐段核A到K、完整应试输出、实际取材、数值、手机显示、真图及独审；课中留实际已教和未完，小结与接手按真实已教核，重讲完整重发当前段。学生说乱、断、看不懂先查教师；日结按真实证据逐条核。
23. 日结五步与次课验收（日结三方复盘与次日改进闭环.md）：每次含中停，学生/讲课/系统各有证据的好坏；有效讲法固化，其他维护七项指令原样进闸门日报交接节和收口消息，GPT核验推送释放。日结逐条登记落实证据、待办和对应责任；核完日报、自检和对账再释放。次课首条是自动接手报告。昨日改进X/Y/Z逐项读提交与文件，另发独审消息；第1天无昨日则不发，续段有待核稿先收核。当天必须落实的改动先完成并核验。日结消息：提交号→所学→三方好坏→完整指令→今晚复习卡。

### 发送闸门（当前执行，优先于旧的发送做法）
领取授课权后，开课或续段先做闸门自检，再执行原可信事务和后检。按《发送闸门/说明.md》，准入材料用“取”，当场消息用“核”；发前自查、发送防错动作以过闸代替。日结写闸门日报交接节和有证据的追加项，协作保存自动对账，释放前完成日结检查。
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


def rule_status_lines():
    status, changed = rule_check()
    lines = status.splitlines()
    if changed:
        lines.append('以下规则文件**开讲前必须读**；读完运行 python3 -B 开课简报.py --记录已读 "读了什么"（只记本会话）：')
        lines.extend(changed)
    else:
        lines.append('监控的规则文件均为摘要已覆盖的版本。仍须按第七节在用到时读对应原文。')
    lines.append('全新会话（不是两个固定上课会话之间的切换）不享受免读：先完整读所有监控规则文件、当天全部材料原文，再开课。用户要求“把系统全部读一遍”；按文件清单逐份读完，长文件分段读取并记录断点，全部读完后开课。')
    return lines


def stage_seq(stages):
    out = []
    for s in stages:
        k = s['kind']
        name = KINDS.get(k) or ('完整写' if 'write' in k else '核答' if ('feedback' in k or 'check' in k) else k)
        out.append(f"{name}{s['minutes']:g}")
    return '→'.join(out)


def completed_ids(state, receipt=None):
    """以实际完成证据为准；当前课程日采用可信回执的执行判定。"""
    done = {sid for sid, fact in (state.get('completedStages') or {}).items()
            if fact.get('formal') is True and fact.get('complete') is True and fact.get('actualEvidence')}
    if receipt:
        done.difference_update(row['reference'] for row in receipt['pendingCandidates']
                               if row.get('kind') == 'unconfirmed-stage')
    return done


def day_activities(reg, day):
    return sorted((a for a in reg['activities'] if a['day'] == day), key=lambda a: a.get('order', 0))


def first_plan_step(activity, done):
    return next((i for i, stage in enumerate(activity['stages'], 1) if stage['stageId'] not in done), None)


def restart_active(state):
    clock = state.get('occupiedClock') or {}
    history = (state.get('occupiedContinuationHistory') or {}).get('1', [])
    policy = clock.get('restartPolicy') or {}
    return (state.get('day') == 1 and bool(history) and clock.get('continuationSession') == len(history)
            and policy.get('choice') == '重启第1天' and history[-1].get('restartPolicy') == policy)


def awaiting_first_restart(state, pending):
    clock = state.get('occupiedClock') or {}
    return (state.get('formalStarted') is True and state.get('day') == 1
            and clock.get('closed') is True and not restart_active(state)
            and bool(pending or (clock.get('closeEvidence') or {}).get('pendingWork')))


def plan_focus(reg, state, receipt, day, done):
    if not receipt or receipt.get('day') != day:
        return None
    stage = receipt.get('currentStageId')
    attempts = state.get('activeAttempts') or {}
    attempt = attempts.get(stage, {})
    if any(row.get('kind') == 'actual-breakpoint' and row.get('reference') == stage
           for row in receipt['pendingCandidates']):
        return stage
    if day == 1:
        if restart_active(state):
            if attempt and attempt.get('writeClosed') is not True:
                return stage
            if stage and stage not in done:
                return restart_submission_focus(reg, state, day, stage, attempts)
            return None
        return stage if stage not in done else None
    first = day_plan_selection(reg, day, done)
    if first:
        activity, _, previous = first
        closed = attempts.get(previous['stageId'], {})
        if closed.get('writeClosed') is True and closed.get('writeCloseEvidence') and any(
                st['stageId'] == stage and st['kind'] == 'freeze-draft' for st in activity['stages']):
            return stage
    return None


def registered_write_freezes(reg, day, activity_id):
    for task in reg.get('learningTasks', []):
        events = task.get('executionEvents')
        if events:
            # 按写作日和实际活动选择本次执行事件；同一任务可在数日各有一稿。
            for event in events:
                if (event.get('plannedDay') == day and event.get('activityId') == activity_id
                        and event.get('writeStageId') and event.get('freezeStageId')):
                    yield event['writeStageId'], event['freezeStageId']
        elif (task.get('plannedDay') == day and task.get('costOwner') == activity_id
              and task.get('writeStageId') and task.get('freezeStageId')):
            yield task['writeStageId'], task['freezeStageId']


def registered_freeze_writes(reg, day, activity_id, freeze_stage):
    return {write for write, freeze in registered_write_freezes(reg, day, activity_id) if freeze == freeze_stage}


def closed_write_attempt(attempt, activity_id):
    return bool(attempt.get('activityId') == activity_id and attempt.get('attemptId')
                and attempt.get('startedEvidence') and attempt.get('writeClosed') is True
                and attempt.get('writeCloseEvidence'))


def restart_submission_focus(reg, state, day, stage, attempts):
    """重启续段已收稿时，按当前登记阶段定位，作答身份仍归原写作阶段。"""
    selected = day_plan_selection(reg, day, set(), focus=stage)
    if not selected or selected[2]['stageId'] != stage:
        return None
    activity, step, _ = selected
    aid = activity['activityId']
    freeze_writes = registered_freeze_writes(reg, day, aid, stage)
    if any(row['stageId'] in freeze_writes and closed_write_attempt(attempts.get(row['stageId'], {}), aid)
           for row in activity['stages'][:step]):
        return stage
    write_stages = {row['stageId'] for row in activity['stages'][:step - 1] if 'write' in row['kind']}
    for draft in (state.get('frozenDrafts') or {}).values():
        binding = draft.get('taskBinding') or {}
        if (draft.get('frozen') is True and binding.get('activityId') == aid and binding.get('checkStageId') == stage
                and binding.get('attemptId') and binding.get('writeStageId') in write_stages):
            return stage
    return None


def day_plan_selection(reg, day, done, *, report_progress=True, focus=None):
    activities = day_activities(reg, day)
    if focus:
        for activity in activities:
            for step, stage in enumerate(activity['stages'], 1):
                if stage['stageId'] == focus:
                    return activity, step, stage
    for activity in activities:
        step = first_plan_step(activity, done) if report_progress else 1
        if step:
            return activity, step, activity['stages'][step - 1]
    return None


def opening_plan(reg, state, receipt, day, done):
    """简报和闸门校验共用原日表选段及进度显示。"""
    state = state or {}
    if day == 1 and awaiting_first_restart(state, (receipt or {}).get('pendingCandidates')):
        return False, None, day_plan_selection(reg, day, done, report_progress=False)
    focus = plan_focus(reg, state, receipt, day, done)
    report_progress = day != 1 or state.get('formalStarted') is not True
    if not report_progress and receipt and receipt.get('day') == day and not restart_active(state):
        first = day_plan_selection(reg, day, done, report_progress=False)
        report_progress = bool(receipt.get('recordedStages') or (first and focus and focus != first[2]['stageId']))
    resume = day_plan_selection(reg, day, done, report_progress=report_progress, focus=focus)
    return report_progress, focus, resume


def plan_steps(reg, day, done, selection, *, report_progress, focus):
    return [(a, selection[1] if focus and selection and a == selection[0] else
             first_plan_step(a, done) if report_progress else None)
            for a in day_activities(reg, day)]


def plan_row(activity, step, *, report_progress):
    aid = activity['activityId']
    status = ('原计划' if not report_progress and step is None else
              '已完成' if step is None else f'从第{step}段起')
    return (
        f"{activity['order']}. {aid}｜{activity['minutes']:g}分｜{status}｜{stage_seq(activity['stages'])}",
        f"   定位：python3 -B 831_mobile.py locate . '{aid}' {step or 1}",
    )


def checked_locator(index, activity, step):
    aid = activity['activityId']
    stage_id = activity['stages'][step - 1]['stageId']
    loc = index(ROOT, aid, step)
    if (loc['plannedDay'], loc['activityId'], loc['step'], loc['stage']['stageId']) != (
            activity['day'], aid, step, stage_id):
        raise ValueError(f'只读索引返回的日号、活动或阶段不符：第{activity["day"]}天 {aid} 第{step}段 {stage_id}')
    return loc


def legacy_material_entry(loc):
    groups = {'讲稿': set(), '学生净题': set(), '核答': set(), '补救': set()}
    for material in loc.get('activityRoleMap', []):
        role = material.get('role', '')
        key = ('补救' if role.startswith('recovery') else '学生净题' if material.get('audience') == 'student'
               else '核答' if 'answer' in role else '讲稿')
        groups[key].update(item['file'].removeprefix(str(ROOT) + '/')
                           for item in material.get('sourceLocations', []))
    entry = '；'.join(f"{key}：{'、'.join(sorted(paths))}"
                    for key, paths in groups.items() if paths and key != '补救')
    if groups['补救']:
        entry += '；另备局部补救材料（用到时 locate）'
    return entry


def plan_table_intro(day, total, state, pending):
    cfg = next((d for d in load('方案/30天任务配置.json')['days'] if d['day'] == day), {})
    lines = [f"## 五、第{day}天原日表与时间（原计划合计 {cfg.get('capacityMinutes', 300):g} 分）"]
    if (state.get('formalStarted') is True and state.get('day') == 1
            and (pending or (state.get('occupiedClock') or {}).get('continuationSession'))):
        lines.append('- 第1天重启会重讲已讲过的讲解阶段，重讲记复习，旧证据和已花时间不变；下列分钟是原日表设计值，不是重启已花分钟或保证可在300分钟内学完。每个续段到300分钟停在完整目标处报告，用户当次明确继续才可信续时，超时照实记、不占后日300分钟。')
    lines.append(f"- 固定活动 {cfg.get('fixedMinutes', total):g} 分｜开收 {cfg.get('openingMinutes', 0):g} 分｜必要短休 "
                 f"{cfg.get('necessaryRestMinutes', 0):g} 分｜公共补救/等待池 {cfg.get('repairReserveMinutes', 0):g} 分"
                 f"｜其他 {cfg.get('otherFlexMinutes', 0):g} 分。以上是计划点估，实际用时按真实时钟。")
    if day == 1:
        lines.append('- 首课教师稿：资料/教学备课/首段/首课教师执行稿-R5.md（开课前完整读）')
        lines.append('- 第1天独立作答前只说明计时和交卷；题面随完整写阶段发出，冻结及核答后给规范答卷并展示最低费用图。')
    lines.append('- 阶段按登记真实顺序列出（讲/跟写/反馈/完整写/冻结/核答 + 分钟），逐轮完成，不跳段：')
    return lines


def verify_day_plan(content, day, steps, resume, state, pending, *, report_progress):
    """第五节逐组核对同一个活动行和定位行，其他各节不参与日表解析。"""
    table = re.search(rf'^## 五、第{day}天原日表与时间（.*?(?=^## 六、)', content, re.M | re.S)
    if table is None:
        raise ValueError(f'简报缺少第{day}天原日表定位节')
    lines = table[0].rstrip('\n').splitlines()
    intro = plan_table_intro(day, sum(a['minutes'] for a, _ in steps), state, pending)
    if lines[:len(intro)] != intro:
        raise ValueError(f'简报第{day}天原日表开头不一致')
    rows = iter(lines[len(intro):])
    line = next(rows, None)
    for a, step in steps:
        aid = a['activityId']
        row, locator = plan_row(a, step, report_progress=report_progress)
        # 旧版仅在阶段序列前多写“阶段：”，活动的显示步号仍须相同。
        prefix, stage_sequence = row.rsplit('｜', 1)
        if line not in (row, f'{prefix}｜阶段：{stage_sequence}'):
            raise ValueError(f'简报缺原日表选段或选段不符：第{day}天活动 {aid} 的日表显示或选段不一致')
        line = next(rows, None)
        legacy_entry = None
        if line and line.startswith('   入口：'):
            legacy_entry = line.removeprefix('   入口：')
            line = next(rows, None)
        if line != locator:
            raise ValueError(f'简报缺原日表定位或定位不符：第{day}天活动 {aid} 的定位命令与第{step or 1}段不一致')
        line = next(rows, None)
        selected = resume and a == resume[0]
        if line and line.startswith('   （定位失败：') and line.endswith('；开讲前必须先解决）'):
            if selected:
                raise ValueError(f'简报第{day}天恢复点标记定位失败：{aid}')
            line = next(rows, None)
        check_entry = legacy_entry not in (None, '无单独材料文件（按登记阶段）')
        if selected or check_entry:
            try:
                loc = checked_locator(mobile().index, a, step or 1)
                if check_entry and legacy_entry != legacy_material_entry(loc):
                    raise ValueError('旧版材料入口与登记来源不一致')
            except Exception as exc:
                raise ValueError(f'简报第{day}天活动 {aid} 无法实际定位：{exc}') from exc
    if line is not None:
        raise ValueError(f'简报第{day}天原日表含额外活动或定位内容')


def day_plan(position):
    m = mobile()
    lines, total = [], 0
    for a, step in position['plan_steps']:
        total += a['minutes']
        lines.extend(plan_row(a, step, report_progress=position['plan_progress']))
        try:
            checked_locator(m.index, a, step or 1)
        except Exception as exc:
            lines.append(f'   （定位失败：{exc}；开讲前必须先解决）')
    return total, lines


def pending_lines(label, pending):
    """完整逐项列举，可逆字典去重，不截断封存事实。"""
    rows = [f'- {label} {len(pending)} 项' + ('：' if pending else '（无）')]
    if not pending:
        return rows
    definitions = []
    def code(value):
        raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
        if raw not in definitions:
            definitions.append(raw)
        return f'值{definitions.index(raw) + 1}'
    items = []
    for row in pending:
        if not isinstance(row, dict):
            items.append('  · ' + json.dumps(row, ensure_ascii=False))
            continue
        identity = row.get('id')
        reference = row.get('reference')
        expected = (identity.removeprefix('STAGE:').removeprefix('ASSESSMENT:GUIDED:')
                    if isinstance(identity, str) else None)
        cells = [str(identity), code(row.get('kind')), code(row.get('reason'))]
        if reference != expected:
            cells.append('reference=' + json.dumps(reference, ensure_ascii=False))
        extra = {k: v for k, v in row.items() if k not in ('id', 'kind', 'reason', 'reference')}
        if extra:
            cells.append(json.dumps(extra, ensure_ascii=False))
        items.append('  · ' + '｜'.join(cells))
    rows.append('  每行＝id｜kind字典值｜reason字典值；reference默认是id去掉STAGE:或ASSESSMENT:GUIDED:前缀，例外单列。')
    rows += [f'  值{i}＝{raw}' for i, raw in enumerate(definitions, 1)]
    return rows + items



def supplemental_check_names(pending):
    """只按当前回执列原已学目标；历史核答补登成功后自动消失。"""
    labels = (
        ('ASSESSMENT:R5-FIRST:A1', 'A1（先核历史补登）'),
        ('ASSESSMENT:R5-TOOL:T08.base:powers', 'T08乘方'),
        ('ASSESSMENT:GUIDED:R5-FIRST:A2#ROUND', 'A2跟写'),
        ('ASSESSMENT:GUIDED:R5-FIRST:A3#ROUND', 'A3跟写'),
        ('ASSESSMENT:GUIDED:R5-FIRST:B1#ROUND', 'B1跟写'),
    )
    identities = {row.get('id') for row in pending if isinstance(row, dict)
                  and row.get('kind') == 'pending-full-feedback'}
    return [name for identity, name in labels if identity in identities]


def current_agreements():
    """只摘现行有效原文；旧分工及已被取代的讲课结构不打印。"""
    text = (ROOT / '手机课堂记录/系统改进约定.md').read_text(encoding='utf-8')
    names = ('用户最新明确的课程日与日结分工', '超时由用户决定是否继续', '全新会话先读全系统')
    sections = []
    for part in text.split('\n## ')[1:]:
        if part.startswith(names):
            # 同日接续四步全文保留在原文；此处不重复第三节的接续摘要。
            current = part.split('\n### ', 1)[0].strip()
            paragraphs = [p for p in current.split('\n\n')
                          if not p.startswith(('课程日不按自然日期追进度', '第二轮问题2用户已选甲。', '每天日结复盘三方：', '以下旧约定的大小边界', '本次维护先按原稿和课堂时序'))]
            if part.startswith('超时由用户决定是否继续'):
                quote = next(line for line in current.splitlines() if line.startswith('用户原话：'))
                sections.append('### ' + current.splitlines()[0] + '\n' + quote + '\n完整执行要点见原文同名节；旧“第1天续的可信接续顺序”第2条仅保留时钟接线，第1天的课堂顺序按重启决定。')
            else:
                sections.append('### ' + '\n\n'.join(paragraphs))
    return ('全文：手机课堂记录/系统改进约定.md；以下摘录现行有效的课程日、分工、超时和新会话条款；其余有效要求见第三节及原文。\n\n'
            + '\n\n'.join(sections))


def gate_handover(root):
    """从课程日报读取交接正文；首次闸门日结前使用原交接索引。"""
    folder = root / '发送闸门/日报'
    reports = {}
    for path in folder.glob('第*天.md'):
        match = re.fullmatch(r'第([0-9]+)天[.]md', path.name)
        if match is None:
            continue
        day = int(match.group(1))
        if day < 1 or day in reports:
            raise ValueError(f'闸门日报日号异常或重复：{path.name}')
        reports[day] = path
    if reports:
        path = reports[max(reports)]
        lines = path.read_text(encoding='utf-8-sig').splitlines()
        sections = []
        for i, line in enumerate(lines):
            if not re.fullmatch(r'## 交接(?:[（(].+[）)])?\s*', line):
                continue
            analysis_section = '教师分析' in line
            end = len(lines) if analysis_section else next(
                (j for j in range(i + 1, len(lines)) if re.match(r'^#{1,2}\s', lines[j])), len(lines))
            body = '\n'.join(lines[i + 1:end]).strip()
            if not body:
                raise ValueError(f'闸门日报缺少交接正文：{path.name} {line}')
            sections.append(line + '\n' + body)
            if analysis_section:
                break
        if not sections:
            raise ValueError(f'最新闸门日报没有交接节：{path.name}')
        out = ['- 最新闸门日报：' + path.relative_to(root).as_posix(), *sections]
    else:
        out = ['- 尚无闸门日报；首次闸门日结前按原交接索引核对真实运行账。', (root / '交接状态.md').read_text(encoding='utf-8-sig').strip()]

    practices = root / '发送闸门/追加/已验证有效做法.json'
    if not practices.is_file():
        if not reports:
            return out
        history = subprocess.run(['git', '--no-optional-locks', 'log', '--full-history', '-1',
                                  '--format=%H', 'HEAD', '--', practices.relative_to(root).as_posix()],
                                 cwd=root, capture_output=True)
        if history.returncode:
            raise ValueError('无法核对已验证有效做法的保存历史')
        if history.stdout.strip():
            raise ValueError('缺少已登记的有效做法追加文件，请按保存历史核对')
        rows = []
    else:
        rows = json.loads(practices.read_text(encoding='utf-8-sig'))['items']
    if not isinstance(rows, list):
        raise ValueError('已验证有效做法清单格式错误')
    out.append(f'- 闸门追加有效做法：{len(rows)}项')
    for row in rows:
        if not isinstance(row, dict) or not row.get('做法') or not row.get('证据'):
            raise ValueError('追加有效做法缺正文或放行证据')
        out.append(f"  - {row['做法']}（证据：{json.dumps(row['证据'], ensure_ascii=False)}）")
    return out


def value_line(label, value, limit=400):
    text = json.dumps(value, ensure_ascii=False) if value else ''
    return f"- {label}：{(text[:limit] + ('…' if len(text) > limit else '')) if value else '无'}"


def restart_point_lines(state, pending):
    clock = state.get('occupiedClock') or {}
    if state.get('day') != 1 or not (pending or (clock.get('closeEvidence') or {}).get('pendingWork')):
        return []
    if restart_active(state):
        sent = dict.fromkeys(row['stageId'] for row in state.get('day1RestartReviewDeliveries', [])
                             if row.get('day') == 1 and row.get('stageId'))
        return ['- 下一起点：**第1天重启已开始**。按实际发送、各稿补核和当前只读回执核对下一段。',
                f"- 已登记的第1天复习发送：{'、'.join(sent) or '无'}。"]
    if not awaiting_first_restart(state, pending):
        return []
    names = supplemental_check_names(pending)
    return ['- 下一起点：**第1天已封存有未完，须取得本次真实续课授权；重启从开场白开始，按重启教稿完整重教**；' +
            ('冻结原稿（' + '、'.join(names) + '）在各自讲解之后的核答位置补核答，只核原稿、不要求重抄；' if names else '') +
            '顺序与操作见《方案/带学规则.md》“第1天重启”一节及第三节第20条。']


def plan_resume_line(day, resume):
    if resume:
        return f"- 第{day}天计划恢复点：{resume[0]['activityId']} 第{resume[1]}段（{resume[2]['stageId']}，{resume[2]['kind']}）。"
    return f'- 第{day}天计划阶段均已完成；若上面无事务、欠时和未完，按日结处理。'


def opening_action_line(position):
    return '- 闸门接续动作：' + position['next'].removeprefix('下一步：')


def report_footer(code, timestamp):
    return (f'简报标识：{code}（生成于 {timestamp} 北京时间；只标识本次简报内容，不证明已读或已获准入）\n'
            '向用户报告：版本、正式状态与日号、真实恢复点、需读的规则改动（如有）、简报标识。'
            '用户已下达开课口令时，按闸门前检、原可信事务和后检接续；全部通过才允许教学。\n')


def opening_session_plan(state, receipt, day):
    spec = importlib.util.spec_from_file_location('gate831_brief_opening', ROOT / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    try:
        return gate.read_opening_plan(state, receipt, day)
    except gate.GateError as exc:
        raise ValueError(str(exc)) from exc


def build():
    out = []
    state = load(RUNTIME)
    version = load('当前版本.json')['executionVersion']
    formal = state.get('formalStarted') is True
    day = state.get('day') if formal else 1
    lock_path = ROOT / '授课权.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8')) if lock_path.is_file() else {}
    done = completed_ids(state) if formal else set()
    plan_day = day
    pending = []

    out.append('# 831开课简报（现场生成）')
    out.append('\n## 一、当前状态与真实停点（以运行账为准）')
    out.append(f"- 版本：{version}｜授课权：{lock.get('holder') or '空闲'}（{lock.get('since') or ''}）")
    if formal:
        clock = state.get('occupiedClock') or {}
        sealed = clock.get('closed') is True
        seal_verified = False
        out.append(f"- 正式课：已开始，开始日 {state.get('formalStartDate')}，当前第{day}天"
                   f"{'（本日已封存）' if sealed else ''}；正式结果 {len(state.get('formalResults', []))} 条")
        if day == 1:
            out.append('- **处理顺序**：先核活跃事务、欠时和进行中的真实尝试，再按实际发送、未完回执和下列恢复点推进。'
                       '本节任一项读取失败就停下诊断，不开讲。')
        else:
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
            out.append(value_line(label, value, limit))
        out.append('- 活跃事务（运行账直读）：')
        show('  补救执行中', state.get('recoveryActiveExecution'))
        show('  条件深化执行中', state.get('extensionActiveExecution'))
        show('  普通联合核答执行中', state.get('originalCheckActiveExecution'))
        out.append('- 未结欠时（运行账直读）：')
        show('  条件深化欠时', state.get('extensionTimeDebts'))
        show('  普通欠时', state.get('normalTimeDebt'))
        show('  整卷欠时', state.get('paperTimeDebt'))
        carried = state.get('pendingWorkFromPreviousDay') or []
        out.append(f'- 上一时段带入的未完快照：{len(carried)}项；当前未完以下列回执/封存清单逐项为准，旧快照保留在运行账pendingWorkFromPreviousDay及occupiedContinuationHistory，不能靠删快照记完成。' if carried else '- 上一时段带入的未完：无')
        historical_pending, rec = [], None
        current_verified = False
        if sealed:
            ok = gate is not None and clock.get('closedSHA256') == gate.recovery.object_sha(
                {k: v for k, v in clock.items() if k != 'closedSHA256'})
            ev = clock.get('closeEvidence') or {}
            if not ok:
                out.append('- **本日封存校验不一致：先诊断，不要换日或开讲。**')
            else:
                seal_verified = True
                historical_pending = ev.get('pendingWork') or []
                out.append(f"- 本日已正常封存（校验一致）；历史封存快照 {len(historical_pending)} 项原样保留在运行账occupiedClock.closeEvidence.pendingWork，不因后续补登回写。当前未完另按下列实时回执计算，历史nextStart也仅供追溯。")
        if not sealed or seal_verified:
            try:
                rec = gate.read_r11_day_receipt()
                pending = rec['pendingCandidates']
                if not isinstance(pending, list):
                    raise ValueError('当前回执未完清单结构异常')
                current_verified = True
                done = completed_ids(state, rec)
                out.append(f"- 当前只读回执：状态 {rec.get('status')}｜当前阶段 {rec.get('currentStageId')}")
                out += pending_lines('当前回执未完清单', pending)
                show('条件深化待完成（回执）', rec.get('conditionalDepthPending'), 800)
                out.extend(restart_point_lines(state, pending))
            except Exception as exc:
                out.append(f'- **当前回执读取失败：{str(exc)[:200]}。历史封存快照不能代替当前状态；先诊断，不开讲、不换日。**')
        att = {k: v for k, v in (state.get('activeAttempts') or {}).items()
               if not isinstance(v, dict) or not v.get('writeClosed')}
        frz = state.get('frozenDrafts') or {}
        out.append(f"- 进行中的尝试：{('、'.join(list(att)[:8]) or '无')}")
        out.append(f"- 已冻结稿：{len(frz)} 份{('（最近：' + '、'.join(list(frz)[-5:]) + '）') if frz else ''}；已完成阶段 {len(done)} 段")
        if (seal_verified and current_verified and not clock.get('openContinuation') and gate.recovery.day_number(day + 1)
                and (day != 1 or not (pending or historical_pending))):
            plan_day = day + 1
        try:
            if not current_verified:
                raise ValueError('缺经过核验的当前只读回执')
            opening = opening_session_plan(state, rec, plan_day)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            total = sum(a['minutes'] for a in day_activities(load(REGISTRY), plan_day))
            plan_lines = ['- 停点待核，暂缓定位。']
            out.append(f'- **第{day}天停点核对失败：{exc}。先诊断，再定位。**')
        else:
            total, plan_lines = day_plan(opening)
            out.append(opening_action_line(opening))
            if opening['show_plan_resume']:
                out.append(plan_resume_line(plan_day, opening['plan']))
        cp = json.dumps(state.get('checkpoint'), ensure_ascii=False)
        out.append(f"- 运行账 checkpoint 历史定位原文（不代替上述按真实阶段计算的恢复点）：{cp[:1200]}{'…（截断，需要时读运行账）' if len(cp) > 1200 else ''}")
    else:
        total, plan_lines = day_plan(opening_session_plan(state, {}, day))
        out.append('- 正式课：未开始（须用户明说“正式开课”）。今日恢复点：第1天第1项第1段。')
        ov = load('学习记录/个人档案/学习总览.json').get('currentCheckpoint', {})
        out.append(f"- 课前试课停点（仅用于用户说“恢复试课”）：{ov.get('case')}｜待答：{ov.get('pendingOutput')}｜已收作答：{ov.get('learnerResponseReceived')}")
    out.extend(gate_handover(ROOT))

    out.append('\n## 二、规则变化检查')
    out.extend(rule_status_lines())

    out.append('\n## 三、必守规则摘要（每条注明原文出处，冲突以原文为准）')
    out.append(DIGEST)

    out.append('\n## 四、用户约定（现行有效原文摘录，优先执行）\n')
    out.append(current_agreements())

    out.append('')
    out += plan_table_intro(plan_day, total, state, pending)
    out += plan_lines

    out.append('\n## 六、学习状态')
    ov = load('学习记录/个人档案/学习总览.json')
    for item in ov.get('errorAndBarrierRegister', {}).get('latestOpen', []):
        out.append(f'- 待验证：{item}')
    out.append('- 卡点依据：资料/卡点表/831学习卡点与解决方法.xlsx；学习记录/个人档案/学习卡点与教学响应.json（开讲前筛本任务相关条目；日结时更新）')
    out.append('- 手机课堂记录：手机课堂记录/')

    out.append('\n## 七、按需必读（用到才读，但用到必须读原文）')
    out.append('- 开讲前必读：手机课堂记录/831讲课框架.md、方案/课堂执行/系统教师问题闭环/实际执行说明.md；按本任务读取三表当前相关项，由发送闸门逐段执行发送前检查，日结保真实证据。')
    out.append('- 每个活动开讲前：用该项“定位”命令（步号按当前段）取精确位置，完整读该段讲稿原文，完成当次准入核验并从闸门取封存成品后发送；学生净题与核答分开，核答在冻结后才读出给学生。')
    out.append('- 补救、深化、联合核答、日结：读 R11真实课堂接线说明.md 对应节。')
    out.append('- 保持、复验、迁移、限时判定前：读 方案/带学规则.md 对应条款及正式教学新会话交接.md 对应段。')
    out.append('- 写规范答卷、同型框架、核异解或改讲接手任务前：读 方案/带学规则.md 对应条款。')
    out.append('- 考虑切换模型时：读 方案/课堂执行/模型与强度切换规则.md。')
    out.append('- 原题、图、规范答卷：只从登记的原文件读取，不凭记忆复述。')

    text = '\n'.join(out) + '\n'
    code = sha_bytes(text.encode())[:8]
    bj = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')
    text += '\n## 八、接手报告（必须照做）\n' + report_footer(code, bj)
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
    dirty = []
    for name in RULE_FILES:
        path = ROOT / name
        read_status, blob = git('show', 'HEAD:' + name)
        if not path.is_file() or read_status != 0 or sha_bytes(blob) != sha(path):
            dirty.append(name)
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
