"""冷读关卡：正式审查前，由不读规则文件的第三方按学生此时的知识逐句读一遍。

来源：数学二第3天第17条十二版讲解反复出现“先用后讲、题目先问的放到后面、同一结论反复交代”，
正式审查都判过，学生仍看不懂。冷读只回答“学生读到这里在做什么、能不能看懂”，与规则审查分开。
闸门生成冷读包（正文、学生已学术语、学生本段原话、前轮冷读者），冷读回执绑定冷读包摘要。
"""
import hashlib
import json
import re

COLD_TYPES = ('开场', '续段开场', '讲解', '重讲', '专练', '补救', '答疑', '核答反馈', '小结', '同型框架', '收口')
MIN_LINES = 3
A1_COLD_ROUTES = 1
R11_DEPTH_COLD_ROUTES = 1
OPENING_PREVIEW_TERMS = 1
PREVIEW_MESSAGE_TYPES = ('开场', '续段开场')
RESTART_ROUTE_FIELD = '已核答后重启路线'
RESTART_BODY_TIME = 'A1原接手题已有可信核答。重启接续讲解，前两块实收后单发本条。'
RESTART_SUMMARY_TIME = 'A1原接手题已有可信核答。本轮讲解正文完整实收后，等学生本次说“继续”才发。'
ROUTE_REQUIREMENT = (
    '包顶层的本段前文、已学术语和发送时点对应首学。请按“已核答后重启路线”独立冷读同一组正文原句。'
    '用顶层的“逐句、最早断点、必须改、可改、结论”填写首学判断，在回执的“已核答后重启路线”对象中再填写同样五项。'
    '每条路线至少检查三句，并在“学生此时”写明该路线的阅读依据。两条路线都能看懂才能通过。')
SEND_TIME = {
    '小结': '学生交了本段接手题、教师单发核答之后，学生说“继续”才发',
    '同型框架': '核答之后、学生说“继续”才发',
    '核答反馈': '学生交卷后，针对学生原答单发',
    '收口': '当天最后一项核完后',
    '开场': '当天第一条',
}
PUNCT = re.compile(r'[\s，。、；：！？,.;:!?（）()【】\[\]“”"‘’\'《》<>—\-…·]+')

ANSWER_REQUIREMENT = (
    '你只拿到这份冷读包，不读任何规则文件。按“学生已学”、“忘过的词”、“学生此前读过的本段各条”、“发送时点”和“学生原话”设想学生此刻的知识，'
    '从头逐句读正文：每读一句写下学生此时在做什么、能否看懂、卡在哪个没学过或没交代的词。'
    '“忘过的词”列出学生此前自述有时想不起的内容。空表表示此前没有已核实可列的记录。'
    '写出“最早断点”的正文原句；没有就填空字符串。对照“学生原话”逐条判断学生说过的问题会不会再出现。'
    '把会让学生看不懂或再犯原问题的地方列进“必须改”，可改可不改的列进“可改”。'
    '回执照抄冷读包SHA256、草稿SHA256、天、阶段和整个“冷读轮”对象，并写冷读者（稳定号）、冷读会话、逐句（至少3条，每条含原句和学生此时）、'
    '必须改（列表）、可改（列表）、结论（必须改为空才写过）。')


# 原第1天的自述已进入个人卡点表；同日重启的顺序另据正式选择。
PROFILE = '学习记录/个人档案/学习卡点与教学响应.json'
JOURNALS = '学习记录/每日学习'
COURSE_RULES = '方案/带学规则.json'
RESTART = '第1天重启（用户原话：“我打算重启第一天，从开场白开始重新教我”，2026-11-18 05:27）'


# 这份真实日结在 22:31 的叙述中记录了 22:33 的学生原话。
R13_JOURNAL_SHA = '02b2c1082942a448878983dc379327854f4f8b693c24bd72f1b21278d7180e80'


def journal_confirms(raw, quote, historic_r13, name):
    if not raw:
        return False
    if historic_r13 and hashlib.sha256(raw).hexdigest() == R13_JOURNAL_SHA:
        return True
    # 历史简式原件整页只记学生事件；常规日结只从日标题下直属的“学生原话”栏取证。
    event = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d 学生(?:同意；)?自述“[^“”\n]+”')
    lines = raw.decode('utf-8-sig').splitlines()
    def reports(rows):
        words = [re.sub(r'^[-*+] ', '', line) for line in rows if line.strip()]
        return quote in words and all(event.fullmatch(word) for word in words)

    if reports(lines):
        return True
    section, in_day, entries = False, False, []
    date = re.search(r'/第(\d+)天-(\d{4}-\d\d-\d\d)\.md$', name)
    fence = ''
    comment = False
    for line in lines:
        if comment:
            comment = '-->' not in line
            continue
        if '<!--' in line:
            comment = '-->' not in line.split('<!--', 1)[1]
            continue
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = ''
            continue
        if marker:
            fence = marker[1]
            continue
        # HTML 注释或原文区块可跨行覆盖标题，不能从中取证。
        if re.match(r'^ {0,3}<(?:pre|script|style|textarea|blockquote)(?:\s|>)', line, re.I):
            return False
        heading = re.fullmatch(r'(#{1,6})\s+(.+?)\s*', line)
        if heading:
            if len(heading[1]) == 1:
                title = re.fullmatch(r'第(\d+)天\s+(\d{4}-\d\d-\d\d)\s+学习情况(?:（日结分析(?:[，、](?:GPT|Claude)端)?）)?', heading[2])
                in_day = bool(date and title and int(title[1]) == int(date[1]) and title[2] == date[2])
            section = in_day and heading[1] == '##' and heading[2] == '学生原话'
        elif section:
            entries.append(line)
    return reports(entries) and sum(quote in line for line in lines) == 1


def forgotten_terms(day, read, journals, glossary, prior_read=None):
    """只列有日期的学生自述；用对应课程日的日结原话核对。词名来自安全词表。"""
    if day < 1:
        return []
    known = {}
    for name in journals:
        m = re.fullmatch(r'学习记录/每日学习/第(\d+)天-(\d{4}-\d\d-\d\d)\.md', name)
        if m:
            known.setdefault(m[2], []).append((int(m[1]), name))
    allowed = set(glossary) | {'求导公式'}
    prior_reports = json.loads((prior_read(PROFILE) if prior_read else None) or b'{}').get('selfReported', [])
    source_fields = ('id', 'evidenceStatus', 'barrier')
    prior_ids = {tuple(report.get(k) for k in source_fields) for report in prior_reports}
    labels = set()
    for row in json.loads(read(PROFILE) or b'{}').get('selfReported', []):
        stamp = re.fullmatch(r'用户(\d{4}-\d\d-\d\d) ((?:[01]\d|2[0-3]):[0-5]\d)自述，待任务验证', row.get('evidenceStatus', ''))
        if not stamp or not re.fullmatch(r'R\d+', row.get('id', '')):
            continue
        recorded = known.get(stamp[1], [])
        if len(recorded) != 1:
            continue
        source_day, name = recorded[0]
        if source_day < 1 or source_day > day:
            continue
        if source_day == day:
            # 现场先修只认该稿首次出现以前就有的自述及日结。两份当前证据仍须有效。
            before_draft = bool(prior_read and tuple(row.get(k) for k in source_fields) in prior_ids)
            restarted = False
            if day == 1 and stamp[1] + ' ' + stamp[2] < '2026-11-18 05:27':
                policy = json.loads(read(COURSE_RULES) or b'{}').get('currentUserDayAndDailyImprovement20261116', {})
                restarted = policy.get('day1Restart20261118', '').startswith(RESTART)
            if not before_draft and not restarted:
                continue
        barrier = row.get('barrier', '')
        direct = re.fullmatch(r'(?:我)?(?:有时|曾经)?(?:忘记了?|忘了|想不起)(.+?)(?:的意思)?', barrier)
        if direct and direct[1] in allowed:
            label = direct[1]
            excerpt = stamp[2] + ' 学生自述“' + barrier + '”'
        elif (row['id'], stamp[1], stamp[2], barrier) == (
                'R13', '2026-11-11', '22:33', '会求导，但有时忘记求导公式或求错'):
            # 日结原话把“求导公式”简称“公式”；只对这条已有档案作对应。
            label = '求导公式'
            excerpt = '22:33 学生同意；自述“会求导，有时忘记公式或求错”'
        else:
            continue
        historic_r13 = row['id'] == 'R13' and label == '求导公式' and not direct
        if (journal_confirms(read(name), excerpt, historic_r13, name)
                and (source_day < day or restarted or journal_confirms(prior_read(name), excerpt, historic_r13, name))):
            labels.add(label)
    return sorted(labels)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def name_key(value):
    """把“claude-cold-0003（子代理）”“claude-cold-0003 会话”归成同一键，防止换写法冒充新人。"""
    text = re.sub(r'[（(][^）)]*[）)]', '', str(value or ''))
    text = re.sub(r'(独立)?(子代理|会话|审查者|冷读者|运行)', '', text)
    return re.sub(r'[\s:：,，、]+', '', text).lower()


def plain(text):
    return PUNCT.sub('', text or '')


def receipt_files(draft):
    return sorted(draft.parent.glob(draft.stem + '.冷读-*.json'))


# 试点回执没有填天。第01天的《备课来源》及《接续说明》共同证实这一包的归属。
# 固定归档稿与原包的指纹，备课重生后仍能认回；其他缺天的回执不据阶段名推断。
UNDATED_ARCHIVE = {
    ('R5-FIRST:A1#TEACH', '5bdf8b59575a1a74f0b8a673c2ff11261c001fbccf09f70dbf7c2366c3fcf4f7',
     '8d4e6a7a7ec19f5e8381f9a1373839fe8f54d2619bc40396b0713706013ce2aa'): '1',
}


def source_days(sources, stage):
    """按备课来源中的日号、文件名、阶段、稿件指纹识别缺天旧稿；同稿归属多天则无法判定。"""
    days = {}
    for path, raw in sources:
        folder = re.fullmatch(r'第(\d+)天', path.parent.name)
        if not folder:
            continue
        source = json.loads(raw.decode('utf-8'))
        day = str(int(folder.group(1)))
        if str(source.get('day')) != day:
            continue
        for row in source.get('items', []):
            if row.get('stage') == stage:
                days.setdefault((row['file'], row['draft']), set()).add(day)
    return days


def stage_receipts(draft, header, archive, prep, tracked, tracked_sources):
    stage, day = header.get('阶段', ''), str(header.get('天', ''))

    def matching(rows, sources, known_bytes=()):
        origins = None
        for other, raw in rows:
            if raw in known_bytes:
                continue
            try:
                rv = json.loads(raw.decode('utf-8'))
            except ValueError:
                continue
            if not isinstance(rv, dict) or rv.get('阶段', '') != stage:
                continue
            receipt_day = str(rv.get('天', ''))
            if not receipt_day:
                sha = str(rv.get('草稿SHA256'))
                receipt_day = UNDATED_ARCHIVE.get((stage, sha, str(rv.get('冷读包SHA256'))), '')
                if not receipt_day and prep is not None:
                    if origins is None:
                        origins = source_days(sources, stage)
                    name = other.name.split('.冷读-', 1)[0] + '.md'
                    days = origins.get((name, sha), set())
                    if len(days) == 1:
                        receipt_day, = days
            yield raw, rv, receipt_day

    def working_receipts():
        files = set(receipt_files(draft))
        if stage:
            files.update(draft.parent.parent.rglob('*.冷读-*.json'))
            if archive is not None:
                files.update(archive.rglob('*.冷读-*.json'))
        for other in sorted(files):
            try:
                yield other, other.read_bytes()
            except OSError:
                continue

    sources = () if prep is None else ((p, p.read_bytes()) for p in prep.glob('第*天/备课来源.json'))
    # Git 前像补入历史；现场移走或改写不抹掉前轮，原字节另存不改变名单及轮号。
    known_bytes = set()
    for raw, rv, receipt_day in matching(tracked, tracked_sources):
        if receipt_day:
            known_bytes.add(raw)
        if receipt_day == day:
            yield rv
    for _, rv, receipt_day in matching(working_receipts(), sources, known_bytes):
        if receipt_day == day:
            yield rv


def round_key(rv):
    stamp = rv.get('冷读轮')
    if not isinstance(stamp, dict):
        return None
    number = stamp.get('序号')
    keys = ['阶段草稿SHA256', '前轮名单SHA256']
    if '前轮名单SHA256' not in stamp:  # 初版轮号仍计入历史
        keys.pop()
    if type(number) is not int or number < 1 or set(stamp) != {'序号', *keys}:
        return None
    values = [stamp[k] for k in keys]
    if all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v) for v in values):
        return (number, *values)
    return None


R11_ROUTE_FIELD = '条件补桥路线'
R11_ROUTE_TITLE = '本包路线'
R11_ROUTE_REQUIREMENT = (
    '这是按登记推演的阅读路线。只有前文列出的材料可用于当前判读。'
    '同题补桥属于原冻结稿上的复做，即便原规范答案未展示，也已经读题并有首次稿。'
    '如有“条件补桥路线”，逐条另写同一组正文原句的逐句、最早断点、必须改、可改、结论，'
    '用相同路线名称放进回执的“条件补桥路线”对象。任何一路的必须改未清都不得通过。')
R11_MAIN_CLOSING = '本段接手原稿已冻结；同一条核答与规范答卷确已实收，学生本次说“继续”后才发。'
R11_BRIDGE = '接手原稿已冻结，确认真实断点并完成付费定位后才进入补桥。当前讲解使用示范题。'
R11_LOCAL_CHECK = '补桥后撤下示范和新增提示，单发同一道原净题复做；本次新稿另行提交并冻结，全部输出核答后才发。'
R11_LOCAL_RETURN = R11_LOCAL_CHECK + ' 本条框架用于随本次新稿核答衔接回原目标。'


def depth_cold_specs(register):
    """首日两条补救用核答宿主锚定，取原课序和分支动作的登记身份。"""
    stages = {s['stageId']: s for a in register.get('activities', []) for s in a['stages']}
    specs = []
    for raw in register.get('R11DepthRecoverySpecs', []):
        if raw.get('taskId') not in ('R11-DEPTH-B2', 'R11-DEPTH-B3'):
            continue
        write = raw['originalWriteStageId']
        teach, = (p['stageId'] for p in stages[write]['prerequisites'])
        actions = {a['actionId']: a['materialId'] for a in raw['actions']}
        label = raw['taskId'].removeprefix('R11-DEPTH-')
        specs.append((label, (teach, write, raw['originStageId']), actions, raw['beforeEventId']))
    return specs


def depth_cold_context(rows, day, stage, specs):
    """先按主线阶段和补救动作拆路；登记顺序只用于同一动作内的分块。"""
    current = next((spec for spec in specs if stage in spec[1]), None) if day == 1 else None
    if current is None:
        return {}

    def row_order(row):
        _, _, _, kind, _, _ = row
        if kind == '小结':
            return 2
        if kind == '规范答卷':
            return 1
        return 0

    _, (_, _, current_origin), current_actions, _ = current
    own = {mid: action for action, mid in current_actions.items()}
    conditional_ids = {mid for spec in specs for mid in spec[2].values()}
    targets = [row for row in rows if row[0] == day and row[2] == stage]
    result = {}
    for target in targets:
        action = own.get(target[4])
        label = current[0]
        # 主线讲解的前文仍由正常先修词汇补充；桥内关联的是同一题原讲解及本次桥，不是同阶段稿件集合。
        previous_routes = [('', [])]
        for prior_label, prior_stages, prior_actions, next_stage in specs:
            if next_stage not in current[1]:
                continue
            prior_main = [row for row in rows if row[0] == day and row[2] in prior_stages
                          and row[4] not in conditional_ids and row[3] in ('讲解', '规范答卷', '小结', '同型框架')]
            prior_main.sort(key=row_order)
            prior_branch = [row for row in rows if row[0] == day and row[4] in
                            {prior_actions[k] for k in ('bridge', 'write', 'check', 'return')}]
            prior_lessons = [row for row in prior_main if row[3] == '讲解']
            previous_routes = [
                (f'（{prior_label}直接回主线）', prior_main),
                (f'（{prior_label}补桥，桥前未实收原答卷）', prior_lessons + prior_branch),
                (f'（{prior_label}补桥，桥前已实收原答卷）', prior_main + prior_branch),
            ]

        if action:
            main_lessons = [row for row in rows if row[0] == day and row[2] == current[1][0]
                            and row[3] == '讲解' and row[4] not in conditional_ids]
            first_answer = [row for row in rows if row[0] == day and row[2] == current_origin
                            and row[3] in ('规范答卷', '同型框架') and row[4] not in conditional_ids]
            prior_branch = [row for row in rows if row[0] == day and row[4] in own and row[1] < target[1]]
            timing = {'check': R11_LOCAL_CHECK, 'return': R11_LOCAL_RETURN}.get(action, R11_BRIDGE)
            current_routes = [
                (f'{label}补桥，未实收原答卷', main_lessons + prior_branch, timing),
                (f'{label}补桥，已实收原答卷', main_lessons + first_answer + prior_branch, timing),
            ]
        else:
            before = [row for row in targets if row[4] not in conditional_ids and row[1] < target[1]]
            timing = None
            if target[3] == '小结':
                before += [row for row in rows if row[0] == day and row[2] == current_origin
                           and row[3] in ('规范答卷', '同型框架') and row[4] not in conditional_ids]
                next_main = '接下来的主线是三商品讲解。' if label == 'B2' else '接下来的主线是三商品真题。'
                timing = R11_MAIN_CLOSING + next_main + '实际发现适用断点时，先按已登记条件补桥，再回主线。'
            current_routes = [(f'{label}主线', before, timing)]

        paths = {}
        for prior_name, prior in previous_routes:
            for title, before, timing in current_routes:
                paths[title + prior_name] = ([(row[3], row[5]) for row in prior + before], timing)
        result[target[1]] = paths
    return result


def depth_cold_packet(content, paths, terms, established):
    if not paths:
        return
    projected = {}
    for name, (messages, timing) in paths.items():
        shown = [body for _, body in messages]
        known = '\n'.join([established, *(body for kind, body in messages
                                         if kind not in PREVIEW_MESSAGE_TYPES)])
        projected[name] = {
            '学生此前读过的本段各条': '\n\n——（下一条）——\n\n'.join(shown),
            '学生已学': sorted(t for t in terms if t in known),
            '发送时点': timing or content['发送时点'],
        }
    main = next(iter(projected))
    content.update(projected.pop(main))
    content[R11_ROUTE_TITLE] = main
    if projected:
        content[R11_ROUTE_FIELD] = projected
    content['作答要求'] += R11_ROUTE_REQUIREMENT


def packet_content(draft, header, body, sha, terms, before, forgotten):
    words = header.get('学生原话', [])
    return {
        '学生此前读过的本段各条': before,
        '发送时点': SEND_TIME.get(header.get('类型', ''), '按课堂顺序发送'),
        '草稿': draft.name, '草稿SHA256': sha, '类型': header.get('类型', ''),
        '天': header.get('天', ''), '阶段': header.get('阶段', ''), '正文': body,
        '学生已学': sorted(terms), '忘过的词': forgotten, '学生原话': [words] if isinstance(words, str) else list(words),
        '作答要求': ANSWER_REQUIREMENT,
    }


def packet(draft, stage_packets, archive=None, prep=None, *, tracked=(), tracked_sources=()):
    content = stage_packets[draft.name]
    stage_sha = digest(stage_packets)
    retained = [(round_key(rv), rv) for rv in stage_receipts(draft, content, archive, prep, tracked, tracked_sources)]
    latest = max((key[0] for key, _ in retained if key), default=0)

    def prior_readers(current):
        return sorted({name_key(rv.get(field)) for key, rv in retained if not key or key != current
                       for field in ('冷读者', '冷读会话')} - {''})

    latest_keys = {key for key, _ in retained if key and key[0] == latest}
    if len(latest_keys) == 1:
        current = next(iter(latest_keys))
        prior = prior_readers(current)
        if current == (latest, stage_sha, digest(prior)):
            return dict(content, 冷读轮=dict(序号=latest, 阶段草稿SHA256=stage_sha, 前轮名单SHA256=current[2]), 前轮冷读者=prior)
    prior = prior_readers(None)
    stamp = dict(序号=latest + 1, 阶段草稿SHA256=stage_sha, 前轮名单SHA256=digest(prior))
    return dict(content, 冷读轮=stamp, 前轮冷读者=prior)


def assigned_reader_matches(receipt, recipient):
    return all(name_key(receipt.get(字段)) == name_key(recipient[键])
               for 键, 字段 in (('稳定号', '冷读者'), ('会话', '冷读会话')) if 键 in recipient)



def route_observations(receipt, body, clause_aligned):
    observations = {}
    lines = receipt.get('逐句')
    if isinstance(lines, list):
        for item in lines:
            if not isinstance(item, dict):
                continue
            quote, state = item.get('原句', ''), item.get('学生此时', '')
            if not isinstance(quote, str) or not isinstance(state, str):
                continue
            key, reading = plain(quote), plain(state)
            if len(key) >= 6 and key not in observations and clause_aligned(quote, body) and len(reading) >= 6:
                observations[key] = reading
    return observations


def problems(draft, header, body, sha, cold_packet, formal_rows, clause_aligned, *, material_check=None, assignment=None):
    """返回冷读问题列表。formal_rows 为已核过的正式审查（含审查者、宿主审查号、写稿人）。"""
    if header.get('类型') not in COLD_TYPES:
        return []
    stamp = round_key(cold_packet)
    if stamp is None:
        return ['冷读包缺有效的当前冷读轮']
    files = receipt_files(draft)
    current = []
    for f in files:
        try:
            rv = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return [f.name + '：冷读回执不是有效 JSON']
        if not isinstance(rv, dict):
            return [f.name + '：冷读回执须为 JSON 对象']
        if rv.get('草稿SHA256') == sha and round_key(rv) == stamp:
            current.append((f, rv))
    if len(current) != 1:
        return ['冷读：当前稿和冷读轮须恰有一份冷读回执（现有 %d 份）；改稿后须换新冷读者重读整段' % len(current)]
    f, rv = current[0]
    out = receipt_problems(rv, header, body, cold_packet, formal_rows, clause_aligned)
    if assignment is not None:
        if not assigned_reader_matches(rv, assignment['接收者']):
            out.append('冷读首件与本稿本轮仓外派发登记的稳定号或会话不同')
        if rv.get('学生材料SHA256') != assignment['学生材料SHA256']:
            out.append('本稿本轮已派发，冷读首件须保留登记的逐件学生材料SHA256')
    if not out and '学生材料SHA256' in rv and material_check is not None:
        if rv['学生材料SHA256'] != material_check():
            out.append('冷读回执的学生材料SHA256与当前正文、已学词、原话或配图不同')
    return [f.name + '：' + x for x in out]


def receipt_problems(rv, header, body, cold_packet, formal_rows, clause_aligned, *, allow_rejection=False):
    """复用冷读首件原有正文、身份和当轮绑定，交前检查允许保留原判退件。"""
    out = []
    strict = allow_rejection or '学生材料SHA256' in rv
    if (rv.get('草稿SHA256') != cold_packet['草稿SHA256'] or round_key(rv) != round_key(cold_packet)
            or strict and rv.get('冷读轮') != cold_packet['冷读轮']):
        out.append('冷读首件的草稿SHA256或冷读轮与本稿不同')
    if rv.get('冷读包SHA256') != digest(cold_packet):
        out.append('冷读回执没有绑定闸门当前生成的冷读包')
    if rv.get('天') != cold_packet['天'] or rv.get('阶段') != cold_packet['阶段']:
        out.append('冷读回执的天或阶段与草稿不符')
    reader, session = name_key(rv.get('冷读者')), name_key(rv.get('冷读会话'))
    if not reader or not session or strict and not all(isinstance(rv.get(k), str) for k in ('冷读者', '冷读会话')):
        out.append('冷读回执须写冷读者稳定号和冷读会话')
    taken = {name_key(header.get('写稿人')), name_key(header.get('写稿会话'))}
    for row in formal_rows:
        taken |= {name_key(row.get(k)) for k in ('审查者', '审查会话', '宿主审查号', 'principal', 'runId', '写稿人')}
    taken.discard('')
    if reader in taken or session in taken:
        out.append('冷读者或冷读会话与写稿人、正式审查者或其会话相同')
    if reader in set(cold_packet['前轮冷读者']) or session in set(cold_packet['前轮冷读者']):
        out.append('冷读者在本阶段前轮已读过，改稿后须换新冷读者')
    observations = route_observations(rv, body, clause_aligned)
    out.extend(route_problems(rv, body, observations, strict=strict, allow_rejection=allow_rejection))
    if RESTART_ROUTE_FIELD in cold_packet:
        if not isinstance(rv.get('可改'), list):
            out.append('首学路线须填写可改列表')
        alternate = rv.get(RESTART_ROUTE_FIELD)
        if not isinstance(alternate, dict) or not isinstance(alternate.get('可改'), list):
            out.append('冷读回执须单独填写“已核答后重启路线”的五项判读')
        else:
            other = route_observations(alternate, body, clause_aligned)
            out.extend('已核答后重启路线：' + issue for issue in route_problems(alternate, body, other, strict=strict,
                                                                 allow_rejection=allow_rejection))
            if other.keys() != observations.keys() or any(other[k] == v for k, v in observations.items()):
                out.append('首学和重启须各自判读同一组正文原句，写明各自的阅读依据')
    if R11_ROUTE_TITLE in cold_packet:
        variants = cold_packet.get(R11_ROUTE_FIELD, {})
        alternatives = rv.get(R11_ROUTE_FIELD, {})
        if not isinstance(rv.get('可改'), list) or not isinstance(alternatives, dict) or alternatives.keys() != variants.keys():
            out.append('条件补桥须完整填写包内各路线的独立判读')
        else:
            for name, alternate in alternatives.items():
                if not isinstance(alternate, dict) or not isinstance(alternate.get('可改'), list):
                    out.append(name + '：缺完整判读')
                    continue
                other = route_observations(alternate, body, clause_aligned)
                out.extend(name + '：' + issue for issue in route_problems(alternate, body, other, strict=strict,
                                                                 allow_rejection=allow_rejection))
                if other.keys() != observations.keys() or other == observations:
                    out.append(name + '：须独立判读同一组正文原句并写出阅读依据')
    return out


def route_problems(rv, body, observations, *, strict, allow_rejection):
    out = []
    lines = rv.get('逐句')
    if len(observations) < MIN_LINES:
        out.append('冷读逐句须至少%d条不同的正文原句，并写出学生此时在做什么' % MIN_LINES)
    first = rv.get('最早断点')
    if not isinstance(first, str) or first and (not first.strip() or first not in body):
        out.append('最早断点须写正文原句，没有则填空字符串')
    elif first and rv.get('必须改') == []:
        out.append('已指出最早断点，须列入必须改并重读')
    if strict:
        if not isinstance(lines, list) or not all(isinstance(项, dict) and all(
                isinstance(项.get(键), str) and 项[键].strip() for 键 in ('原句', '学生此时')) for 项 in lines):
            out.append('冷读逐句须为含原句、学生此时的文字对象列表')
        for 键 in ('必须改', '可改'):
            事项 = rv.get(键)
            if not isinstance(事项, list) or any(not isinstance(项, str) or not 项.strip() for 项 in 事项):
                out.append(f'冷读“{键}”须为文字列表，无则填 []')
    if allow_rejection and (rv.get('结论') not in ('过', '不过') or rv.get('结论') == '过' and rv.get('必须改') != []
                            or rv.get('结论') == '不过' and not rv.get('必须改')):
        out.append('冷读结论只能为过或不过，过时必须改填 []，不过时须列出必须改')
    if not allow_rejection and rv.get('必须改') != []:
        out.append('冷读“必须改”不为空，须改稿后换新冷读者重读')
    if not allow_rejection and rv.get('结论') != '过':
        out.append('冷读结论须为过')
    return out
