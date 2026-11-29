"""从现行课堂、稿件和审查包生成只读教师指令。"""
import json
from pathlib import Path
import shlex
import subprocess
import sys


FIELDS = ('责任人', '目标', '可见输入', '执行动作', '权限边界', '交付物', '通过条件', '退回处理')
STAGES = {
    '接手': ('主控', '核对本会话可维护的课程日和停点', '远端 main、授课权、开课简报、最近闸门日报和真实运行账',
           '通过协作同步接手，回读远端提交和持权；核简报日号、停点、待交/待核原稿、确认码和规则变化。',
           '他会话持权时停在只读核对。领取授课权后仍须核学生当次开课原话。',
           '实际提交、会话凭据、简报确认码和具体待办',
           '简报与原只读回执的课程日、停点和待办一致，缺项有出处。',
           '持权不符走协作接管；停点或原稿不符先回原流水、宿主投递和原稿核查。'),
    '备课': ('作者', '交付同一完整目标的可审图文', '当日登记、课段顺序、原题字段、已学词、原反馈和现行规则',
           '按登记来源重建并逐问复算；先用当前对象解释术语，判断条件后再使用，核同条接手、图位及手机四宽。',
           '备课在课外进行；受保护的题面、方法和规范答卷按课堂时点释放。学生看到的净题只含完整题面和要求。',
           '同一稿版的正文、逐问复算和图文顺序',
           '日、阶段、来源区间、类型、正文和登记一致；完整目标讲清后才接手。',
           '回原题、教师表达或图位修最早断点，再按修改后的来源生成当前稿。'),
    '冷读': ('新冷读者', '找出初学者第一次读不懂的位置', '本稿学生侧图文、已学词及允许查阅的真实反馈',
           '按学生看到的先后逐句读本条，逐张打开配图；记下原句、第一次受阻处、读图依据和改动必要性。',
           '只发本轮冷读包指定输入；作者、已读本段者和正式独审者不得代冷读。',
           '绑定草稿和冷读轮的首次逐句原件',
           '该稿图文绑定、首件和新读者身份可核，必须改的问题清零。',
           '保留首件，必改交作者；改稿后交未读过该段的合格新读者。'),
    '独审': ('独立审查者', '按正式审查包判定本稿全部适用项', '先收学生正文和图片，交本人顺读原件后收正式包及适用的同版冷读证据',
           '先按学生顺序读正文和每张图，记顺序及首个障碍。取得后卷后独立复算，逐项、逐处引原句，分别答考核并提交首次原件。',
           '同端独立、互盲；不得由作者或本版冷读者代审。首次回执原样保全。',
           '带身份、逐项、逐处和考核的首次原件',
           '原闸门核版本、图文、题源、身份和考核；备课稿两份有效独审，现场按原类型和情形定额。',
           '正文有错交作者，审单自身无效走首次退件并保留原件，换合格审者。'),
    '取稿': ('主控', '验证实际停点和应取的唯一封存成品', '真实停点、同一日已提交封存、原图文及实际投递流水',
           '核对课段和预定封存序号；正文实收后须绑定学生当次继续事件才能取合并小结；本批正反运行用隔离检出。',
           '真实取稿会进入放行流程；教师演练使用隔离检出。规范答卷按原核答绑定，重发按实际原号。',
           '所选成品的原闸门退出结果、放行正文和顺序证据',
           '正确项经原闸门放行；错序、缺审和失效材料按原因拦截，失败修复后在隔离检出复验。',
           '按原判回课序、来源、作者、独审或投递核回，核清原项再继续。'),
    '课堂': ('持权教师', '按真实触发完成一条交付并核实实发', '当次学生原话、当前停点、原冻结稿和放行及平台投递记录',
           '分别核对开课、继续、原号重发、现场稿或回执核回。只按放行图文和编号发送，核回文字及每张图的呈现。',
           '原准入、授课权和宿主凭据均照常核；候选、示例或代答不能登记为学生事实。',
           '本条放行结果、平台投递与图显回执，或明确待核的原编号',
           '实际原话和编号绑定同一次事件；已入日志而缺本端回执须先核回原号，前条核清才进后条。',
           '无真实触发就等待；缺回执走核回投递、核回过程或接管，保留原稿和规定停点。'),
    '保存': ('主控与独立流程审查者', '让保存后的远端可复原本次课堂成果', '本次差分、原保存基线、授课凭据、闸门对账和独立流程证据',
           '在协作同步按同一基线预演和保存；正常对账检查应列文件，日末或中停依批准路径检查并回读远端。',
           '真实保存由当前持权会话办理。教师隔离试验不写进真实课堂流水。',
           '独立核查原件、预演结果、保存提交和远端读回',
           '对账通过，远端 main 能核回实际保存提交，放行及会话逐项可对账。',
           '原件或文件绑定不符，保全现场及首次原件；远端已前进则按原基线核差异再处理。'),
    '验收': ('主控', '逐项核对整改在正常入口生效', '问题原件、精确差分、同版独审、测试事件和实际运行输出',
           '逐项核对实际入口应过、应拦及故障恢复；对照原判，主控亲核并保留可重跑证据。',
           '教师验收、平台证据、学生真实结果和模型用量按各自证据记录。',
           '逐项原判、证据、影响范围、待核和退回去向',
           '每个通过项都有同版正常入口证据；学生结果以原实际运行或作答凭证为准。',
           '归回具体责任人；修复后复跑失败点及受影响正常路径。'),
}
COMMAND_STAGES = {
    '状态': '接手', '接管补记': '接手', '备课': '备课', '出站图': '备课', '冷读包': '冷读',
    '审查包': '独审', '首次收件': '独审', '首次退件': '独审', '首次原件': '独审', '封存': '独审',
    '考核锚点': '独审', '取': '取稿', '开课': '课堂', '核': '课堂', '核回投递': '课堂',
    '核回过程': '课堂', '记录过程': '课堂', '显示核对': '课堂', '新要求': '课堂',
    '对账': '保存', '日结开始': '保存', '日结检查': '保存', '日报': '验收',
    '自检': '验收', '环境自检': '验收', '端能力验证': '验收', '外部核验': '验收',
    '放行日志核验': '验收', '对照表': '验收', '确认对照': '验收', '有效做法': '验收',
}
TRIGGER = '维护、教师演练和交接示例只用于教师准备。开课、指定原号重发和课内继续各用学生实际触发。'
DISPATCH = ('确定性检查先用本地工具；精确未变的证据按原范围复用。可独立的任务并行，'
            '按现行模型与强度规则选择能胜任的可用配置，记录实际选择、采用范围和同口径用时。')
ROLE_STAGE = {'主控': '取稿', '作者': '备课', '冷读': '冷读', '独审': '独审'}


def stage_card(stage):
    values = STAGES.get(stage)
    if not isinstance(values, tuple) or len(values) != len(FIELDS):
        raise ValueError(f'{stage}阶段的主控指令字段不全')
    card = {'环节': stage, **dict(zip(FIELDS, values))}
    validate_stage_card(stage, card)
    return card


def validate_stage_card(stage, card):
    if (not isinstance(card, dict) or set(card) != {'环节', *FIELDS} or card['环节'] != stage
            or any(not isinstance(card[k], str) or not card[k].strip() for k in FIELDS)
            or tuple(card[k] for k in FIELDS) != STAGES.get(stage)):
        raise ValueError(f'{stage}阶段的主控指令格式或内容无效')


def locate(gate, value):
    path, raw, header, body = gate.read_draft(value)
    day_match = gate.REVIEW_DAY.fullmatch(path.parent.name)
    gate.need(path.resolve() == path and path.suffix == '.md' and gate.review_folder(path.parent) and day_match,
              '请选择当前备课目录或会话草稿目录中的原稿')
    fixed = path.parent.parent == gate.PREP
    day = int(path.parent.name[1:-1])
    declared = header.get('天') or str(day)
    gate.need(day >= 1 and declared.isascii() and declared.isdecimal() and int(declared) == day and header.get('类型'),
              '稿头的课程日或类型与草稿目录不一致')
    return path, raw, header, body, day, fixed


def current_context(gate, day=None, *, live=False):
    raw = (gate.ROOT / gate.RUNTIME).read_bytes()
    rt = json.loads(raw)
    actual_day = rt.get('day')
    gate.need(type(actual_day) is int and actual_day >= 1, '实际运行账缺有效课程日')
    day = actual_day if day is None else day
    gate.need(type(day) is int and 1 <= day <= 30, '课程日须为1至30的整数')
    state = gate.load_session(day)
    head = gate.git('rev-parse', 'HEAD').strip()
    lock = gate.teaching_lock_at(head)
    releases = state.get('releases', [])
    last = releases[-1] if releases else None
    stage = rt.get('currentStageId')
    context = {'天': day, '实际运行日': actual_day, '正式已开始': rt.get('formalStarted') is True,
               '持权端': lock.get('holder'), '会话端': state.get('side'), '会话状态': state.get('state'),
               '运行账阶段': stage, '实际停点': None,
               '放行流水': last['M'] if last else None, '最近课堂条号': gate.classroom_number(last) if last else None,
               '本日时钟已封存': bool((rt.get('occupiedClock') or {}).get('closed')) if day == actual_day else None,
               '运行账SHA256': gate.sha_bytes(raw), '会话SHA256': gate.evidence.digest(state),
               '基准提交': head}
    if live and actual_day == day:
        try:
            receipt = gate.receipt_now() if rt.get('formalStarted') is True else {}
            position = gate.read_opening_plan(rt, receipt, day)
            gate.need(gate.sha_file(gate.ROOT / gate.RUNTIME) == context['运行账SHA256'] and gate.load_session(day) == state
                      and gate.git('rev-parse', 'HEAD').strip() == head, '核只读停点时运行账、会话或提交发生变化，须重读')
            context.update(实际停点=position['stop'], 待核阶段=sorted(position['pending']), 下一步=position['next'],
                           停点核验='按当前开课简报和原只读回执核对')
        except (gate.GateError, gate.evidence.EvidenceError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            context.update(实际停点=None, 停点核验=f'待核：{exc}', 下一步='核清正常开课简报或原只读回执中的停点，再进行受影响操作。')
    return context


def draft_context(gate, draft):
    path, raw, header, body, day, fixed = draft
    return {'路径': gate.rel(path), '天': day, '类型': header['类型'], '阶段': header.get('阶段'),
            '来源': header.get('来源'), '草稿SHA256': gate.sha_text(raw), '正文SHA256': gate.sha_text(body),
            '冷读适用': header['类型'] in gate.cold.COLD_TYPES, '固定备课稿': fixed}


def package_handoffs(gate, draft_path, packet=None, *, cold_packet=None, packet_source=None, number=1,
                     output=None, role=None, identities=(), dispatch=False, first_read=None):
    roles = gate.load_module('发送闸门/分角色派工.py', 'gate831_role_dispatch')
    return roles.handoffs(gate, draft_path, packet, cold_packet=cold_packet, packet_source=packet_source,
                          packet_number=number, output=output, role=role, identities=identities,
                          dispatch=dispatch, prepared=True, first_read=first_read)


def print_handoffs(tasks, roles):
    print('【教师侧·本稿派工】 ' + json.dumps({role: tasks[role] for role in roles}, ensure_ascii=False), file=sys.stderr)


def show(gate, args):
    draft = locate(gate, args.draft) if args.draft else None
    gate.need(not args.role or draft, '核验派发须给出本次草稿')
    gate.need(args.role or not (args.reviewer or args.session or args.out), '代号、会话和输出仅用于本次派发')
    gate.need(not args.session or args.reviewer, '会话须绑定接收人代号')
    first_read = getattr(args, 'first_read', None)
    gate.need(first_read is None or args.role == '独审', '顺读件仅用于本人领取独审后卷')
    gate.need(args.role != '独审' or (args.reviewer and args.session), '独审须登记本人稳定号和独立会话')
    gate.need(not args.question or (draft and args.role in (None, '独审') and args.stage in (None, '独审')),
              '补审须给出本稿，并在审查环节查看或派发')
    day = args.day
    if draft:
        gate.need(day is None or day == draft[4], '指定课程日与本次草稿所在日不符')
        day = draft[4]
    stage = args.stage or (ROLE_STAGE[args.role] if args.role else '独审' if args.question else '备课' if draft else '接手')
    gate.need(not args.role or stage == ROLE_STAGE[args.role], '派发角色与指定环节不符')
    cards = [stage_card(name) for name in STAGES]
    card = stage_card(stage)
    context = current_context(gate, day, live=not args.role)
    result = {'教师专用': True, '当前': context, '当前指令': card, '课堂边界': TRIGGER,
              '派工策略': DISPATCH, '全程验收': cards}
    if draft:
        detail = draft_context(gate, draft)
        path, raw, header, body, day, fixed = draft
        detail['规则版本'] = gate.rules_version()
        detail['原审查入口'] = '封存、取' if draft[5] else '核'
        result['本稿'] = detail
        card['本次对象'] = detail
        use_formal_packet = args.question or (args.role not in ('冷读', '作者')
                                              and (args.role == '独审' or header['类型'] not in gate.NO_REVIEW))
        if fixed and not use_formal_packet:
            gate.confirm_prepared(path, header, body, gate.prepared_plan(day), raw=raw)
        packet = gate.make_packet(path, args.number) if use_formal_packet else None
        if args.question:
            packet = gate.packet_with_supplement(packet, args.question)
        gate.need(args.role != '冷读' or detail['冷读适用'], '本稿类型不适用冷读')
        cold_packet = gate.cold_packet_for(path, raw, body, header) if args.role == '冷读' else None
        if packet:
            gate.need(packet['规则版本'] == detail['规则版本'] and packet['草稿SHA256'] == detail['草稿SHA256'],
                      '核本稿期间规则或稿件发生变化，须重读')
            detail['适用审查项'] = [q['id'] for q in packet['逐项']]
            detail['审查序号'] = args.number
        identities = (({'稳定号': args.reviewer, '会话': args.session},) if args.session else
                      (args.reviewer,) if args.reviewer else ())
        tasks = package_handoffs(gate, path, packet, cold_packet=cold_packet, number=args.number,
                                 output=args.out, role=args.role, identities=identities, dispatch=bool(args.role),
                                 first_read=first_read)
        if args.role:
            result = {'教师专用': True, '派发': tasks[args.role]}
        else:
            gate.need(all(task['本次绑定']['草稿哈希'] == detail['草稿SHA256']
                          and task['本次绑定']['版本'] == detail['规则版本'] for task in tasks.values()),
                      '核本稿派工期间规则或稿件发生变化，须重读')
            result['分角色派工'] = tasks
    else:
        card['本次对象'] = context
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
    else:
        for key, value in result.items():
            if key == '全程验收':
                print(key, file=sys.stderr)
                for row in value:
                    print(f"  {row['环节']}（{row['责任人']}） {row['通过条件']} {row['退回处理']}", file=sys.stderr)
            elif key != '教师专用':
                print(f'{key} {json.dumps(value, ensure_ascii=False)}', file=sys.stderr)
    return 0


def notify(gate, args):
    stage = COMMAND_STAGES.get(args.cmd)
    if not stage:
        return
    draft = locate(gate, args.draft) if getattr(args, 'draft', None) else None
    day = getattr(args, 'day', None)
    if draft:
        day = draft[4]
    context = current_context(gate, day, live=args.cmd == '状态')
    subject = f"第{context['天']}天"
    detail = ['--天', str(context['天'])]
    if draft:
        subject += ' ' + gate.rel(draft[0])
        if draft[2].get('阶段'):
            subject += '，稿件阶段 ' + draft[2]['阶段']
        detail.extend(('--稿', gate.rel(draft[0])))
    if args.cmd == '状态':
        subject += '，停点 ' + (context['实际停点'] or '待核')
    elif context['运行账阶段'] and context['实际运行日'] == context['天']:
        subject += '，运行账阶段 ' + context['运行账阶段']
    index = getattr(args, 'index', None)
    if index is not None:
        subject += f' 封存序号 {index}'
    if args.cmd == '审查包':
        detail.extend(('--序号', str(args.n)))
        if args.question:
            detail.extend(('--补审', args.question))
    stages = (stage, '课堂') if args.cmd == '取' else (stage,)
    for current_stage in stages:
        card = stage_card(current_stage)
        command = shlex.join(['python3', '-B', '发送闸门.py', '主控指令', '--环节', current_stage, *detail])
        fields = ' '.join(f'{field}：{card[field]}' for field in FIELDS[1:])
        if args.cmd in ('日报', '显示核对'):
            fields += ' 教师先读原号已登记的显示观察与截图，再用原号核回平台；已有材料由教师取用，缺证记待核。'
        verify = context.get('停点核验')
        if verify and verify.startswith('待核'):
            fields += f' 停点核验：{verify}'
        print(f"【教师侧·{args.cmd}·{card['责任人']}】{subject}，持权端 {context['持权端'] or '空闲'}。"
              f"{fields} 详见 {command}", file=sys.stderr)
