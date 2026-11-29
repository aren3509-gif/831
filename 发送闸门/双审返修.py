"""从现行正式首收核回两份独审，主控裁定后固定一份作者合单。"""
import json
import re
from types import SimpleNamespace


def read_original(gate, draft, target, draft_sha):
    first, rejection = gate.checked_first_review(target)
    gate.need(first is not None, '须使用该稿正式首次收件记录：' + target.name)
    original = gate.review_artifacts(target)[0]
    raw = gate.review_file_bytes(original)
    gate.need(first['草稿SHA256'] == draft_sha and gate.sha_bytes(raw) == first['原件SHA256'],
              '首次原卷对应其他稿版或字节不同：' + target.name)
    identity = dict(文件=gate.rel(original), SHA256=first['原件SHA256'], 首收提交=first['仓外提交'])
    packet = {}
    row, problems = gate.adjudicate_first_review(draft, target, False, raw, allow_body_failure=True, packet_out=packet)
    if row is None:
        try:
            report = json.loads(raw.decode('utf-8-sig'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            report = None
        report_packet = None
        if isinstance(report, dict) and report.get('草稿SHA256') == draft_sha:
            report_packet = (report, packet or gate.make_packet(draft))
        return identity, raw, None, report_packet, rejection['拒因'] if rejection else problems
    report = json.loads(raw.decode('utf-8-sig'))
    identity.update(序号=row['审查序号'], 审查端=report['审查端'], 宿主运行=row['runId'])
    return identity, raw, row, (report, packet), []


def findings(gate, report, packet):
    body = packet['正文']
    points = {point['id']: point for point in packet['逐处']}
    questions = {question['id']: question for question in packet['逐项']}
    figures = [point['id'] for point in gate.figure_review_points(packet)]
    for group in ('逐项', '逐处'):
        answers = report.get(group)
        if not isinstance(answers, dict):
            continue
        expected = questions if group == '逐项' else points
        for number, answer in answers.items():
            if number not in expected or not isinstance(answer, dict) or answer.get('判') != '不过':
                continue
            note = answer.get('问题') or answer.get('依据')
            quote = answer.get('位置') or answer.get('引用')
            location = None
            if number in figures:
                image = packet['正文有序附件'][figures.index(number)]
                location = {'第几图': figures.index(number) + 1, '文件': image['path'], 'SHA256': image['sha256']}
            else:
                point = points.get(number)
                if not quote and point:
                    quote = point['text'].strip()
                if not quote and isinstance(note, str):
                    # 旧卷原判有时在问题说明中引用了本条；只采用唯一可定位的原句。
                    quotes = {text for text in re.findall(r'[“「]([^”」\n]+)[”」]', note)
                              if gate.clause_aligned(text, body) and body.count(text) == 1}
                    if len(quotes) == 1:
                        quote = quotes.pop()
                if isinstance(quote, str) and len(quote.strip()) >= 6 and body.count(quote) == 1:
                    if point is None:
                        in_scope = any(gate.clause_aligned(quote, text) for text in gate.review_anchor(packet, questions[number]))
                    else:
                        in_scope = quote in point['text'] or point['text'].strip() in quote
                    if in_scope:
                        location = {'原文': quote, '位置': body.index(quote)}
            patch = answer.get('最小改法')
            check = answer.get('复验标准')
            yield group, number, location, note, patch, check


def collect(gate, args):
    reviewers = args.reviewers
    gate.need(len(reviewers) <= 2 and len(set(reviewers)) == len(reviewers), '请分别指定两份正式首收的不同代号')
    slots = [gate.review_slot(SimpleNamespace(draft=args.draft, reviewer=reviewer, supplement=False))
             for reviewer in reviewers]
    draft, raw, head, _ = gate.read_draft(args.draft)
    gate.need(gate.review_folder(draft.parent) and draft.resolve() == draft and
              gate.required_reviews(head.get('类型'), False, draft.parent.parent == gate.PREP) == 2,
              '双审返修仅用于正常入口要求两份正式独审的草稿')
    result = {'草稿': gate.rel(draft), '草稿SHA256': gate.sha_text(raw), '正式首次原件': []}
    originals = []
    invalid = []
    clues = []
    for _, target in slots:
        identity, original, verified, report_packet, problems = read_original(gate, draft, target, result['草稿SHA256'])
        result['正式首次原件'].append(identity)
        if report_packet:
            for group, number, location, note, patch, check in findings(gate, *report_packet):
                if location and isinstance(note, str) and note.strip():
                    clues.append(dict(原件SHA256=identity['SHA256'], 审卷有效=verified is not None,
                                      类别=group, 编号=number, 定位=location, 原判=note))
        if problems:
            invalid.append(dict(原件=identity, 原审卷拒因=problems))
        else:
            originals.append((target, original, identity, verified, *report_packet))
    gate.need(not args.confirm or (not invalid and len(originals) == 2), '两份有效同版原卷收齐后方可确认合单')
    if invalid:
        return dict(result, 状态='审卷失效，保留首件并补齐有效同版原卷', 审卷失效=invalid,
                    待亲核正文线索=clues,
                    主控后续='失效卷不能充签。可立即查对原稿与规则，独立核实后合并反馈，不把线索当正式判决。')
    if len(originals) < 2:
        return dict(result, 状态='待齐同版两份有效正式首次原件')

    originals.sort(key=lambda original: original[2]['序号'])
    _, _, a, sig_a, report_a, packet_a = originals[0]
    _, _, b, sig_b, report_b, packet_b = originals[1]
    result['正式首次原件'] = [a, b]
    gate.need(a['SHA256'] != b['SHA256'] and a['审查端'] == b['审查端']
              and all(sig_a[key] != sig_b[key] for key in ('principal', 'runId', 'challengeId', '审查序号')),
              '两份原卷须为同端不同序号的独立审查，不能重复原件、审者、运行或挑战')
    # 每卷依其实际抽题独立核过引文口径。比较同稿时保留共同的考核池和规则版本。
    per_reviewer = {'考核', '考核引文口径'}
    common = {key: value for key, value in packet_a.items() if key not in per_reviewer}
    gate.need(common == {key: value for key, value in packet_b.items() if key not in per_reviewer},
              '两份原卷未绑定同一规则、正文和有序附件')
    result['共同审查内容SHA256'] = gate.evidence.digest(common)
    result['规则版本'] = common['规则版本']

    disputed = []
    pending = []
    repairs = {}
    for index, (_, _, identity, _, report, packet) in enumerate(originals):
        peer_report = (report_b, report_a)[index]
        for group, number, location, note, patch, check in findings(gate, report, packet):
            prior = dict(原件SHA256=identity['SHA256'], 类别=group, 编号=number, 原判=note)
            peer = peer_report[group][number]['判']
            if peer != '不过':
                disputed.append(dict(prior, 另一卷=peer))
            if not location or not all(isinstance(value, str) and value.strip() for value in (note, patch, check)):
                pending.append(dict(prior, 已核位置=location, 最小改法=patch, 复验标准=check))
                continue
            repair = dict(定位=location, 最小改法=patch.strip(), 复验标准=check.strip())
            row = repairs.setdefault(gate.evidence.digest(repair), dict(repair, 原判来源=[]))
            row['原判来源'].append(prior)
    if pending:
        gate.need(not args.confirm, '存在未定位到本条或未给改法、复验标准的原判')
        return dict(result, 状态='正文原判待主控核清', 待核=pending, 原判分歧=disputed, 已定位=list(repairs.values()))
    if not repairs:
        gate.need(not args.confirm, '两份原卷均未提出正文必改')
        return dict(result, 状态='两份正式原卷均通过，仍走原放行入口')

    card = dict(result, 责任人='作者', 必改=list(repairs.values()), 原判分歧=disputed,
                新版复验='修订稿及其图片重新出包。原卷保留原判，不能充作新版独审。')
    payload = gate.review_record_bytes(card)
    checksum = gate.sha_bytes(payload)
    if not args.confirm:
        return dict(result, 状态='待主控逐项裁定并确认', 作者合单预览=card, 合单SHA256=checksum)
    gate.need(args.confirm == checksum, '确认摘要不同，请用本次两份原卷重新预览')
    gate.need(draft.read_bytes() == raw.encode('utf-8') and all(
        gate.review_file_bytes(gate.review_artifacts(target)[0]) == original and
        gate.checked_first_review(target)[1] is None and
        gate.make_packet(draft, identity['序号'], packet['考核池长度']) == packet
        for target, original, identity, _, _, packet in originals), '确认期间稿件、已首收原卷或审查依据已变化')
    directory = gate.ROOT.parent / ('.831-返修合单-' + gate.sha_text(str(gate.ROOT)))
    directory.mkdir(mode=0o700, exist_ok=True)
    gate.need(directory.resolve() == directory and directory.is_dir(), '作者合单须放在本检出的仓外目录')
    output = directory / (result['共同审查内容SHA256'] + '.json')
    old = gate.review_file_bytes(output)
    gate.freeze_review_bytes(output, payload)
    return dict(result, 状态='已固定作者合单' if old is None else '同一作者合单已固定',
                作者合单=str(output), 合单SHA256=checksum)
