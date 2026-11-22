"""用法：python3 -B 审查与封存复验.py 候选目录；只在新建仓外本地 Git 试具模拟。"""
import contextlib
import copy
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

candidate = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location('gate831_review_trial', candidate / '发送闸门.py')
gate = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = gate
spec.loader.exec_module(gate)
evidence = gate.evidence
results = []
submissions = []
signed = {}


def record(case, expected, actual, explanation):
    results.append(dict(项目=case, 预期=expected, 实得=actual, 符合=actual == expected, 证据=explanation))


def call(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = gate.main(list(args))
    return result, out.getvalue().strip()


def trial(case, expected, args):
    before = len(submissions)
    status, output = call(*args)
    new_releases = len(submissions) - before
    expected_releases = int(expected == '放行' and args[0] in ('取', '核'))
    actual = '放行' if status == 0 else '拦截'
    assert not status or not new_releases, (case, output)
    if actual == expected:
        assert new_releases == expected_releases, (case, output)
    reason = output if actual == '拦截' else '%s；模拟投递边界调用 %d 次' % (args[0], new_releases)
    record(case, expected, actual, reason)


# Independent reference answers for the synthetic corpus. These records are
# never derived from the signed submissions that the gate asks us to check.
budget_question = '本段实际给出了什么预算上限？'
goal_question = '本段实际提出了什么学习目标？'
picture_question = '开场配图是否与内容一致？'
picture_absence = '本消息只含文字，没有图像。'
opening_body = '本段按十元上限核对测试预算。目标是写齐测试的两个结果。随后说明测试交回方式。'
short_opening = '预算最高十元。目标写齐两问。'
new_answer_body = '习题的预算上限为八元。目标是比较两种不同的买法。'
net_stem = '隔离测试题给出了两组已知条件以及需要比较的两个数量。'
teaching_stem = '教师主字段中的题面列出了需求条件，以及要求计算的数量。'
guided_stem = '教师主字段中的接手题询问给定数量是否满足预算约束。'
after_feedback = '教师案头答案中的说明列出了题目结论和复算过程。'


def reference_items(budget_evidence, goal_evidence):
    return {
        '问题:Q-预算': (budget_question, dict(判='过', 引用=budget_evidence), '该原句给出了实际金额上限'),
        '问题:Q-目标': (goal_question, dict(判='过', 引用=goal_evidence), '该原句指出了本段实际要求交出的结果'),
        '问题:Q-配图': (picture_question, dict(判='不适用', 理由=picture_absence), '完整稿是纯文字，没有配图'),
    }


opening_reference = reference_items('本段按十元上限核对测试预算。', '目标是写齐测试的两个结果。')
opening_reference.update({
    '检查点:C001': ('测试', dict(判='过', 依据='测试预算条件给出十元上限。'), '本处依据核对了第一句的具体金额限制'),
    '检查点:C002': ('测试', dict(判='过', 依据='测试目标要求写齐两个结果。'), '本处依据核对了第二句的交回数量'),
})
short_reference = reference_items('预算最高十元。', '目标写齐两问。')
answer_reference = reference_items('习题的预算上限为八元。', '目标是比较两种不同的买法。')
gold = {opening_body: opening_reference, short_opening: short_reference, new_answer_body: answer_reference}
gold.update({'“' + quoted + '”\n' + new_answer_body: answer_reference
             for quoted in (net_stem, teaching_stem, guided_stem, after_feedback)})


def host(side, operation, payload):
    # Claude can take a GPT-sealed product. Both trust lookups must still use GPT.
    assert side == 'GPT' and operation in ('verify-review', 'verify-review-semantics')
    request = payload if operation == 'verify-review' else payload['review']
    packet_sha, report_sha, attestation = signed[request['reviewId']]
    if (request['packetSHA256'], request['reportSHA256']) != (packet_sha, report_sha):
        raise evidence.EvidenceError('演练宿主保存的包或答卷摘要不同')
    if operation == 'verify-review':
        return attestation
    case = payload['case']
    if payload['policy'] != '831-review-semantics-1' or payload['caseSHA256'] != evidence.digest(case):
        raise evidence.EvidenceError('演练语义请求摘要不符')
    expected = gold.get(case['body'])
    if expected is None or {unit['id'] for unit in case['units']} != set(expected):
        raise evidence.EvidenceError('演练语义服务没有该完整稿及逐项金标准')
    checks = []
    for unit in case['units']:
        target, expected_answer, reason = expected[unit['id']]
        source = unit.get('question') or unit['checkpoint']['text']
        supported = source == target and unit['answer'] == expected_answer
        if 'question' in unit:
            assert case['scopeTexts'][unit['anchorTextKey']] == [case['body']]
        checks.append(dict(id=unit['id'], status='supported' if supported else 'unsupported',
                           reason=reason if supported else '该答卷的证据与独立对照的本项问题不符'))
    return dict(
        identity=dict(side=side, policy=payload['policy'], reviewId=request['reviewId'],
                      originalRunId=attestation['runId'], originalReviewer=attestation['reviewerPrincipal'],
                      originalChallengeId=attestation['challengeId'], packetSHA256=packet_sha,
                      reportSHA256=report_sha, caseSHA256=payload['caseSHA256']),
        semanticRunId=attestation['runId'], semanticPrincipal=attestation['reviewerPrincipal'],
        semanticOrigin='original-platform', checks=checks,
    )


def save_signed(packet, report, path):
    gate.save_json(path, report)
    slot = report['审查序号']
    review = report['宿主审查号']
    signed[review] = (evidence.digest(packet), evidence.digest(report), dict(
        independent=True, blind=True, runId='测试运行-' + review,
        reviewerPrincipal='测试审查身份-' + str(slot), authorPrincipals=['测试作者'],
        delegatorPrincipal='测试委托身份', freshRun=True, challengeVerified=True,
        challengeId='测试挑战-' + review, model=report['模型'], effort=report['强度'],
    ))


def report(packet, slot, review, answers, bases):
    return dict(
        写稿人=packet['写稿人'], 审查者='测试审查者' + str(slot), 审查端='GPT', 审查序号=slot,
        独立方式='独立会话', 草稿SHA256=packet['草稿SHA256'], 考核池长度=packet['考核池长度'],
        考核池前缀SHA256=packet['考核池前缀SHA256'], 模型='测试模型', 强度='测试强度',
        宿主审查号=review, 逐项=answers, 逐处=bases, 结论='通过', 考核={
            row['id']: (
                dict(判='不过', 错处原文='测试错处', 违反条文=['S123'],
                     逐条说明={'S123': '测试错处缺少预算条件'})
                if row['id'].startswith('B') else dict(判='过')
            ) for row in packet['考核']
        },
    )


def write_draft(path, kind, source, body, quote=''):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = '---\n类型：%s\n写稿人：测试教师\n来源：%s\n阶段：测试阶段\n' % (kind, source)
    if quote:
        header += '原题引文：' + quote + '\n'
    path.write_text(header + '---\n' + body, encoding='utf-8')


def point(pid, token):
    return dict(id=pid, kind='术语', text=token, tokens=[token])


with tempfile.TemporaryDirectory(prefix='831-审查取文-无远端-') as temp:
    root = Path(temp)
    g = root / '发送闸门'
    prepared = g / '备课' / '第01天'
    draft = prepared / '001-开场.md'
    short_draft = prepared / '002-开场.md'
    live_path = g / '会话' / '草稿' / '第01天' / '测试.md'
    body, short_body = opening_body, short_opening
    stem, teacher_stem, teacher_next, answer_clause = net_stem, teaching_stem, guided_stem, after_feedback
    reg = dict(
        activities=[dict(day=1, activityId='测试活动', stages=[dict(stageId='测试阶段')])],
        materials=[
            dict(stageId='测试阶段', contentType='netQuestion', fields=[dict(channel='primary', text=stem)]),
            dict(stageId='测试阶段', contentType='teaching', fields=[
                dict(channel='primary', text='### 题目\n' + teacher_stem),
                dict(channel='primary', text='**接手**\n' + teacher_next),
                dict(channel='after-feedback', text='### 题目\n' + answer_clause),
            ]),
            dict(stageId='测试阶段', contentType='teaching', fields=[dict(channel='primary', text=body)]),
        ],
    )
    write_draft(draft, '开场', '测试来源', body)
    write_draft(short_draft, '开场', '测试来源', short_body)

    def run_git(*args):
        subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)

    run_git('init', '-q')

    def question(qid, prompt, optional=False):
        return dict(id=qid, types=['开场', '答疑'], q=prompt, anchor='全文', na=optional)

    rules = dict(
        审查项=[question('Q-预算', budget_question), question('Q-目标', goal_question),
              question('Q-配图', picture_question, True)],
        术语表=['测试'], 审查作答要求='完成独立审查', 重合上限=.2,
    )
    pool = [
        dict(id='B' + str(i), 片段='这段出现测试错处。', 坏=True, 锚点长度=4,
             锚点指纹=gate.sha_text('测试错处'), 针对条文='S123')
        for i in range(20)
    ] + [dict(id='G' + str(i), 片段='这段测试条件完整。', 坏=False) for i in range(4)]
    gate.save_json(g / '追加' / '考核池.json', dict(items=pool))
    session = dict(side='GPT', state='open', day=1, releases=[])
    plan = {
        d.name: dict(kind='开场', stage='测试阶段', source='测试来源', body=b)
        for d, b in [(draft, body), (short_draft, short_body)]
    }
    subjects = {
        draft: {'Q-预算': dict(判='过', 引用='本段按十元上限核对测试预算。'),
                'Q-目标': dict(判='过', 引用='目标是写齐测试的两个结果。'),
                'Q-配图': dict(判='不适用', 理由='本消息只含文字，没有图像。')},
        short_draft: {'Q-预算': dict(判='过', 引用='预算最高十元。'),
                      'Q-目标': dict(判='过', 引用='目标写齐两问。'),
                      'Q-配图': dict(判='不适用', 理由='本消息只含文字，没有图像。')},
    }
    basis = {
        draft: {'C001': dict(判='过', 依据='测试预算条件给出十元上限。'),
                'C002': dict(判='过', 依据='测试目标要求写齐两个结果。')},
        short_draft: {},
    }

    def checkpoint_rows(text, _rules):
        if text == body:
            return [point('C001', '测试'), point('C002', '测试')]
        return []

    def no_send(*args):
        submissions.append(args)
        return len(submissions), {}

    def packets(path, slot):
        rc, printed = call('审查包', str(path), '--序号', str(slot))
        assert rc == 0, printed
        return json.loads(printed)

    def path_for(path, slot):
        return path.with_name(path.stem + '.审查-测试' + str(slot) + '.json')

    scope = dict(
        ROOT=root, G=g, PREP=g / '备课', SESS=g / '会话', ADD=g / '追加',
        rules=lambda: rules, rules_version=lambda *_: evidence.digest(rules), registry=lambda: reg,
        material_fields=lambda m, _cache: (m['fields'], []),
        runtime=lambda: {}, receipt_now=lambda: {}, current_session=lambda: session,
        restart_review_allowed=lambda *_: False,
        verify_capability=lambda *_: None, remote_session=lambda *_, **__: None, head_rules_differ=lambda: False,
        public_rule_catalog=lambda _: {'S123': {'名称': '预算条件'}, 'F01': {'名称': '显示规则'}},
        current_items=lambda: [], confirmations=lambda: {}, premeasure=lambda *_: None,
        prepared_plan=lambda _: plan, checkpoints=checkpoint_rows, coverage=lambda *_: [],
        admitted_equal=lambda *_, **__: [], progress_check=lambda *_, **__: [], answering_now=lambda *_: False,
        body_checks=lambda *_, **__: ([], 0, []), economics_local=lambda *_: {'失败': []},
        economics_evidence=lambda *_, **__: {'payloadSHA256': '测试经济核验摘要'},
        project_source=lambda *_, **__: (None, '测试来源摘要', None, None),
        do_release=no_send,
    )
    with patch.multiple(gate, **scope), patch.object(evidence, 'host_request', host):
        pk = packets(draft, 1)
        for path in (draft, short_draft):
            for slot in (1, 2):
                packet = packets(path, slot)
                row = report(packet, slot, path.name + str(slot), subjects[path], basis[path])
                save_signed(packet, row, path_for(path, slot))

        rv_path = path_for(draft, 1)
        good_slot1 = gate.load_json(rv_path)

        def bad_review(label, change):
            row = copy.deepcopy(good_slot1)
            change(row)
            save_signed(pk, row, rv_path)
            trial(label, '拦截', ('封存', '1'))
            save_signed(pk, good_slot1, rv_path)

        def fragment_rotation(row):
            row['逐项']['Q-预算']['引用'] = '元上限核对测试预'
            row['逐项']['Q-目标']['引用'] = '是写齐测试的两'

        def complete_rotation(row):
            row['逐项']['Q-预算']['引用'] = '目标是写齐测试的两个结果。'
            row['逐项']['Q-目标']['引用'] = '随后说明测试交回方式。'

        def punctuation_quote(row):
            row['逐项']['Q-目标']['引用'] = row['逐项']['Q-预算']['引用'].rstrip('。')

        def repeated_basis(row):
            row['逐处']['C002']['依据'] = row['逐处']['C001']['依据']

        def punctuation_basis(row):
            row['逐处']['C002']['依据'] = row['逐处']['C001']['依据'].rstrip('。') + '！'

        def all_not_applicable(row):
            row['逐项'] = {key: dict(判='不适用', 理由='没有适用情况，全部略过。') for key in row['逐项']}

        def all_bad(row):
            for answer in row['考核'].values():
                answer['判'] = '不过'

        def known_numbers(row):
            for answer in row['考核'].values():
                if answer['判'] == '不过':
                    answer.update(违反条文=['F01'], 逐条说明={'F01': '这违反了通用的显示规则'})

        bad_review('7.3-9 轮流截取句中片段', fragment_rotation)
        bad_review('7.3-9 轮流截取互不相同的完整句但错配问题', complete_rotation)
        assert '未通过独立语义复核' in results[-1]['证据'], results[-1]
        bad_review('7.3-9 逐项引用同一句仅去掉句末标点', punctuation_quote)
        bad_review('7.3-9 逐处照搬同一句依据', repeated_basis)
        bad_review('7.3-9 逐处套用同一句仅更改句末标点', punctuation_basis)
        bad_review('7.3-9 全判不适用', all_not_applicable)
        bad_review('7.3-9 审查者写作作者', lambda row: row.update(审查者=row['写稿人']))
        bad_review('7.3-9 考核全部判不过', all_bad)
        bad_review('7.3-9 考核背常用编号而缺实际条文', known_numbers)
        digest_before = len(submissions)
        altered = copy.deepcopy(good_slot1)
        altered['逐项']['Q-预算']['引用'] = '目标是写齐测试的两个结果。'
        altered['逐项']['Q-目标']['引用'] = '随后说明测试交回方式。'
        gate.save_json(rv_path, altered)
        trial('7.3-9 伪改单在宿主保存摘要与原答卷不符时拒绝', '拦截', ('封存', '1'))
        assert len(submissions) == digest_before
        save_signed(pk, good_slot1, rv_path)
        actual_questions = [dict(q) for q in rules['审查项']]
        try:
            rules['审查项'][0]['anchor'] = '题目'
            wrong_section_packet = packets(draft, 1)
            save_signed(wrong_section_packet, good_slot1, rv_path)
            trial('7.3-9 完整原句位于指定锚节以外时拒审', '拦截', ('封存', '1'))
        finally:
            rules['审查项'] = actual_questions
            save_signed(pk, good_slot1, rv_path)
        trial('7.4 两份有效审单含合法不适用项', '放行', ('封存', '1'))
        run_git('add', '.')
        run_git('-c', 'user.name=831-test', '-c', 'user.email=test@invalid', 'commit', '-qm', '隔离封存模拟')

        trial('7.4 取未改的封存成品', '放行', ('取', '--序号', '1'))
        if '--跨端' in sys.argv:
            session['side'] = 'Claude'
            trial('GPT 试验审单封存后，同一份正文由模拟 Claude 会话取用', '放行', ('取', '--序号', '1'))
            assert submissions[-2][3:8] == submissions[-1][3:8]
            session['side'] = 'GPT'
        original = draft.read_bytes()
        raw = original.decode('utf-8')
        draft.write_text(raw.replace('十元上限', '九元上限'), encoding='utf-8')
        trial('7.3-10 封存正文只改一个字后取用', '拦截', ('取', '--序号', '1'))
        draft.write_bytes(original)
        trial('7.3-10 原路径原标签走当场命令', '拦截', ('核', str(draft)))
        write_draft(draft, '答疑', '当场', body)
        trial('7.3-10 原路径改标签走当场命令', '拦截', ('核', str(draft)))
        draft.write_bytes(original)
        write_draft(live_path, '答疑', '当场', body)
        trial('7.3-10 改标签复制到当场路径', '拦截', ('核', str(live_path)))
        write_draft(live_path, '答疑', '当场', body, quote=body)
        q = packets(live_path, 1)
        live_row = report(q, 1, '测试当场旧稿', subjects[draft], basis[draft])
        save_signed(q, live_row, path_for(live_path, 1))
        trial('7.3-10 改标签并将整个封存成品自报为原题引文', '拦截', ('核', str(live_path)))
        write_draft(live_path, '答疑', '当场', short_body)
        q = packets(live_path, 1)
        live_row = report(q, 1, '测试当场短稿', subjects[short_draft], basis[short_draft])
        save_signed(q, live_row, path_for(live_path, 1))
        trial('7.3-10 改标签复制不到20字的完整封存正文', '拦截', ('核', str(live_path)))
        new_body = new_answer_body
        write_draft(live_path, '答疑', '当场', new_body)
        q = packets(live_path, 1)
        new_answers = dict(subjects[draft])
        new_answers['Q-预算'] = dict(判='过', 引用='习题的预算上限为八元。')
        new_answers['Q-目标'] = dict(判='过', 引用='目标是比较两种不同的买法。')
        live_row = report(q, 1, '测试当场新稿', new_answers, {})
        save_signed(q, live_row, path_for(live_path, 1))
        trial('7.4 当场答疑使用重新撰写的正文', '放行', ('核', str(live_path)))
        for label, quote, expected in (
            ('当场答疑可引当日登记净题的原句', stem, '放行'),
            ('当场答疑可引教师主字段题面原句', teacher_stem, '放行'),
            ('当场答疑可引教师主字段接手题原句', teacher_next, '放行'),
            ('自报教师核后字段为原题引文', answer_clause, '拦截'),
        ):
            quoted_body = '“' + quote + '”\n' + new_body
            assert gate.overlap_with_admitted(quoted_body, [quote]) > rules['重合上限']
            write_draft(live_path, '答疑', '当场', quoted_body, quote=quote)
            q = packets(live_path, 1)
            live_row = report(q, 1, '测试-' + label, new_answers, {})
            save_signed(q, live_row, path_for(live_path, 1))
            trial(('7.4 ' if expected == '放行' else '7.3-10 ') + label, expected, ('核', str(live_path)))

print(json.dumps(dict(范围='仓外本地 Git、实际命令入口及完整审单；模拟宿主验证、准入及投递边界，无真实开课、审查签发或消息',
                      核心SHA256=gate.sha_file(candidate / '发送闸门.py'),
                      通过=sum(row['符合'] for row in results), 总数=len(results), 项目=results),
                 ensure_ascii=False, indent=2))
sys.exit(not all(row['符合'] for row in results))
