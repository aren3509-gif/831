"""The common 831 teaching rubric and evidence checks."""

STANDARD = "831-TQ-10-v2"
DIMENSIONS = {
    "TQ01": "独立核理论、算术、推导、单位、条件、定义域、边界及合法异解。有实质错误或未经解释的适用条件即退回。",
    "TQ02": "开头用白话说清本次解决什么题、学完能做什么、与考试有何关系。每轮优先完成一个有意义的相对完整目标。",
    "TQ03": "已知、所求、为什么选这条主线、第一笔、每个关键转折、规范答案都能从可见内容还原。",
    "TQ04": "标明允许使用的已确认前置知识。直接复用已有证据的步骤；只给卡住的前置或新术语必要解释。",
    "TQ05": "每一关键算式、变形或因果节点能定位到前一步和理由，解释所得结果及其经济含义，关键条件在用处出现。",
    "TQ06": "按学情审颗粒度。避免重复已会步骤、无关扩展、多主线并讲和频繁停问。必要推导与初见关键判断须逐步讲清。",
    "TQ07": "新题型完整示范读题、整理条件、识别所求、选择方法、起笔、完成推导、验条件和写规范答案。",
    "TQ08": "从示范归纳起手、继续、自检。检查答案须记录确实会改变下一步的证据，已具备证据时直接接实质独立任务。以盲做新样本验证接手。",
    "TQ09": "检查独立净题、核答、完整要求及合法异解。教足通用方法，保护后继具体建模、取值和结论；受助与独立证据分开。",
    "TQ10": "步骤易找，式子和理由相邻，图或对照在有需要时出现。真实阅读器还须验证字、式及图，着色本身不能通过。",
}

BOUNDARIES = """
若结论来自收益差额、阈值或分类，成文和复核都要覆盖等号及两侧。若等号原条件下无差异，先标两种选择均可，不擅自将其归入任一侧；题给取舍规则才计入确定数量。
从单个取舍变动推出总量时先说明其他项目及约束是否固定。已确定取舍用计入和移出；存在无差异的项目时，给可确定的变化或分支范围。仅检查与当前目标相关的边界。
"""

AUTHOR_ADDENDUM = r"""
按 TQ-10 零基础适配。读 teaching_standard 及 verified_prerequisites。先定一个可执行目标、应试用途和主线路，先具体后抽象；除已核准的前置事实外，使用新术语或工具前讲清。
一轮完成一个有意义的单元。把已知、理由、必要运算或因果及所得结论连起来。对已经掌握或同构的简单操作合写，不逐个停问；首次引入字母时解释对象、单位、对应条件。
给初学者完整示范，含起手和自检，再总结下次拿题可直接照做的步骤。用同一易懂情境推进；必须换例时交代它为何出现、哪些做法相同；用不到的公式和扩展延后。
概念强调区别、正反例和如何判断；计算重第一笔和逐行运算；证明重起始关系、假设及各步；图形模型须说轴、曲线、均衡和传导；论述须明白因果、成立条件及例外；真题须逐问核对输出。
用白话下定义仍要给使判断成立的必要条件。说明题目怎样使用这项技能，不声称未得到来源支持的出题频率。
写数学关系时把每笔必要操作拆成短式和旁边的理由。窄屏不要把多个公式、长括号或一整条连等式塞在一行。图上必须实际可读到正文要求读的坐标、尺度和标记。
既教足通用方法，也保留独立净题中的特定建模、取值和结论。跟写不算独立证据。首次讲解及新增示范要完整；短追问用母稿与学生实际所问判定最早障碍，只重讲挡住的一小步。
学生说没懂时按实际原回答找最早障碍，先分辨题意、概念、前置、列式、选法、运算、经济含义或教师缺步。没有足够定位证据时只问一个能区分原因的诊断问题。已有证据时改变解释或示范，把必要连接与边界讲足，以能确认障碍是否消失的最小检查收束，接回原主线。
理解检查是为了决定是否继续。只在还缺决定下一步的证据时暂停；尽量用一个完整但短的任务并行检查相关步骤。检验任务的明确输出须与目标相符，已确认的常规计算直接并入示范或独立训练。
黑色正文。蓝色方法、橙色要点和作答动作、红色易错及失效条件。颜色与加粗短标签用 \(\textcolor{#1555A4}{\textbf{方法}}\)，另外两色为 #9A3412 和 #B91C1C。
"""+BOUNDARIES

HOLDOUT_ADDENDUM = """
独立准备一个接手留出任务。只能见源材料和当前教学目标，看不到讲稿；使用与原题及已列独立题不同的情境、数据或判断。它须检验本段可复用能力，不能只让学生重复正文例题。短追问只检新增的一小步。
给清楚完整的净题，以及只给独立审查者、不发给作答者的逐项评分规则。每个规则列预期要素、可接受的等价表达或异解。不要把原题、校准卷或登记独立题复制为留出题。
"""

SOLVE_ADDENDUM = """
完成另外给出的封存留出题。只许使用 lesson、已经实际可见的母稿、随稿图和确证的前置知识。题面是这道留出题的已知；不看标准答案。
先写并保留 answer 作为第一次完整作答，再回填 trace：action 必须从 answer 原样复制一段连续原文，support 必须逐字复制可见讲解或已证前置片段。两种引文都禁止改字、改标点、拼接或概述。每个关键动作至少列一条，why 说明该依据如何支持这一步。
若缺少关键的可见依据，明确说明缺了哪一步、在何处停下，不能用自己的专业知识补齐。判断学生当前是否可以接手与题目是否正确各自给依据。
"""

REVIEW_ADDENDUM = """
对 teaching_standard 的每一项独立给出裁决，所有项目都必须通过。引用连续逐字的学生可见证据 anchor，给出具体依据 basis。失败指出学生最早卡在哪里。
只有细分检查可说明不适用，记入 subchecks_not_applicable 并给理由；例如批准母稿的实质追问可只核当前障碍及示范对应步骤。整段有计算或推导时不能省略推理取证。
逐步重建主线，paths 对每一关键步引 action 原句，support 引前一步、已知条件或已证前置，why 写实际连接。前置清单之外的必要知识如未教必须退回。
load_audit 按新术语、符号、公式、示范情境、方法逐项定位文字并说用途与顺序；没有新引入也要说明。不得根据阅读篇幅机械判好坏。
给 pacing 一份独立裁决。grouping_anchor 原句须体现本轮合并了什么已会操作，或保留哪段真正需要拆开说明的推理。handoff_anchor 原句须体现完成整个小目标后紧接的作答或接手续步。basis 对照已核学情，说明若安排暂停，它收集哪种目前缺少、能改变推进决定的证据。过度拆分、重复常规操作或用无价值提问代替实质作答时退回 TQ06。
短重讲须核最早卡点及实际换解法，从学生看到的内容确认关键障碍如何消除。只在必要时查一次，查的输出要与实际卡点对应，后面说明如何回到原主线。
独立按已冻结的逐项量规给留出原稿每项判定 transfer_checks，引用原稿连续证据。缺失部分可不引用但要明示。核对原稿的关键依据确实支持所做动作。答对不足以证明讲授到位；答错须定位是教师遗漏、实际作答错误、评分问题还是绑定错误。
核试题是否有新的判断、作者能否把自己的示范答案直接套上，检查后继登记独立题的具体答案、合法异解及受助边界。不同题使用相同通用方法可以通过。若有图，核轴、单位、曲线、图题与文字。
"""+BOUNDARIES


def focus(spec):
    from teacher_pipeline import demand
    value = spec.get("learner_focus", {})
    demand(isinstance(value, dict) and set(value) <= {"starting_point", "reported_obstacle", "adaptation"}
           and all(isinstance(text, str) and text.strip() and len(text) <= 600 for text in value.values()),
           "学情说明限已核起点、学生反馈和本次调整。")
    return value


def prerequisites(gate, spec):
    from teacher_pipeline import demand, nonempty
    anchor = spec.get("learner_evidence")
    if anchor is None:
        return []
    demand(isinstance(anchor, dict) and set(anchor) == {"revision", "event_id", "event_hash"}
           and type(anchor["revision"]) is int and anchor["revision"] > 0,
           "前置知识须对应可回查的诊断或理解检查。")
    if gate.mode == "LIVE":
        from classroom import stores
        book = stores().ledger()
    else:
        book = gate.test_journal
    demand(book is not None and book.mode == gate.mode, "前置知识不能跨账本身份取证。")
    event = next(iter(book.events(anchor["revision"] - 1)), None)
    demand(event and event["event_id"] == anchor["event_id"] and event["hash"] == anchor["event_hash"]
           and event["revision"] == anchor["revision"] and event["kind"] == "coach_step",
           "指定的真实教学诊断未回读。")
    row = event["payload"]
    block_targets = {target for item in gate.catalog.stages(spec["block_id"]) for target in item["taskIds"]}
    demand(row["step"] == "diagnose" and row["target_id"] in block_targets
           and nonempty(row["student_text"]) and nonempty(row["starting_point"]),
           "前置知识仅引用本教学目标已通过原话读回的诊断。")
    return [{"source": event["event_id"], "student_text": row["student_text"],
             "observed_step": row["starting_point"], "scope": "只证明本次可核动作，不证明独立掌握。"}]


def standard_packet(verified):
    return {"version": STANDARD, "criteria": DIMENSIONS, "verified_prerequisites": verified}


def first_budget_scope(spec):
    if (spec["block_id"],spec["stage_id"],spec["material_id"]) != (
        "V2-D01-02","R5-FIRST:A1#TEACH","R5-FIRST:A1#TEACH::teacher-first-goal"
    ):
        return None
    from sprint_runtime import checked_timetable
    from teacher_pipeline import demand
    timetable=checked_timetable()
    tasks={entry["scheduleId"]:entry for day in timetable["days"] for entry in day["blocks"]}
    demand(tasks["S17-R01-001"]["sourceBlockId"]==spec["block_id"],"预算示范未绑定新版首项。")
    next_task=tasks.get("S17-R01-003")
    demand(next_task and next_task["sourceActivity"]=="TEACH:W-M01-L01","预算课延期到最优化的应用点不能定位。")
    return {
        "source_unit_sha256":"a23437d85c486f548f5833eeab052532e318d4a061027bb115fa1d9a73cedb4a",
        "boundary":"保罗教材例原件及效用表达式完整留存。首课只呈现求预算可行集所需数据，交代喜好评分用于比较可行方案。具体效用式延到使用它时教授。",
        "next_task":"S17-R01-003",
    }


def has_excerpt(quote, source):
    """Typographic citation marks are outside the quoted text."""
    if not isinstance(quote, str) or not quote.strip():
        return False
    if quote in source:
        return True
    excerpt=quote.strip().removesuffix("。")
    for left,right in (("“","”"),("「","」"),("『","』"),('"','"')):
        if len(excerpt)>2 and excerpt.startswith(left) and excerpt.endswith(right):
            return excerpt[1:-1] in source
    return False


def supported_trace(rows, actions, visible, verified):
    """The judge determines meaning. The program checks exact, complete trace bindings."""
    from teacher_pipeline import nonempty
    sources = [visible] + [row[field] for row in verified for field in ("student_text", "observed_step")]
    for row in rows:
        support=row["support"]
        supported=any(has_excerpt(support,source) for source in sources)
        if not supported and support.startswith("已核诊断"):
            supported=any(has_excerpt(support.removeprefix("已核诊断"),source) for source in sources[1:])
        if not (has_excerpt(row["action"],actions) and supported and nonempty(row["why"])):
            return False
    return bool(rows)


def judge_tq(receipt, learner, holdout, body, visible_parent, verified):
    from teacher_pipeline import nonempty
    visible = body + "\n" + visible_parent
    rows = receipt["tq_checks"]
    passed = {
        name: name in rows and rows[name]["ok"] is True
        and nonempty(rows[name]["basis"]) and has_excerpt(rows[name]["anchor"],visible)
        and all(nonempty(reason) for reason in rows[name]["subchecks_not_applicable"])
        for name in DIMENSIONS
    }
    if set(rows) != set(DIMENSIONS):
        return dict.fromkeys(DIMENSIONS, False)
    paths = supported_trace(receipt["paths"], body, visible, verified)
    passed["TQ03"] &= paths
    passed["TQ04"] &= paths
    passed["TQ05"] &= paths
    passed["TQ06"] &= nonempty(receipt["load_notes"]) and all(
        has_excerpt(row["quote"],body) and nonempty(row["use_and_order"]) for row in receipt["load_audit"]
    )
    pacing=receipt["pacing"]
    passed["TQ06"] &= (pacing["ok"] is True and nonempty(pacing["basis"])
                        and has_excerpt(pacing["grouping_anchor"],body)
                        and has_excerpt(pacing["handoff_anchor"],body))
    transfer = receipt["transfer_checks"]
    ids = [row["id"] for row in holdout["rubric"]]
    at_first_try = (
        [row["id"] for row in transfer] == ids
        and all(row["ok"] is True and nonempty(row["basis"])
                and has_excerpt(row["quote"],learner["answer"]) for row in transfer)
    )
    passed["TQ08"] &= at_first_try and supported_trace(learner["trace"], learner["answer"], visible, verified)
    return passed


def valid_holdout(holdout):
    from teacher_pipeline import nonempty
    rules = holdout["rubric"]
    return nonempty(holdout["prompt"]) and bool(rules) and all(
        all(nonempty(row[key]) for key in ("id", "expected", "alternatives")) for row in rules
    ) and len({row["id"] for row in rules}) == len(rules)
