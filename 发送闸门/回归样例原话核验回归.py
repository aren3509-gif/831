"""在仓外合成库经过自检和只读日结入口核验 R6。"""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location('gate_r6', ROOT / '发送闸门.py')
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
REAL_DAILY_ANALYSIS = gate.daily_analysis_issues
REAL_BODY_CHECKS = gate.body_checks
BASE_RULES = gate.load_json(ROOT / '发送闸门/规则.json')
OPENING_PATTERNS = BASE_RULES['开课口令']

SAMPLES = '发送闸门/追加/回归样例.json'
STUDENT_SOURCE = '手机课堂记录/合成学员事件.txt'
SYNTHETIC_SOURCE = '发送闸门/合成回归材料/样例库.json'
FIGURE = '资料/合成图.png'
FULL = '合成学员把松果暂存甲盒，再配两枚纸星。\n随后换蓝纸核点。\n'
OLD_SPAN = '再配两枚纸星'
NEW_SPAN = '暂存甲盒'
ADDED = '仓外合成学生说先把黄筹放入空罐，再取一枚紫筹。'
ADDED_SPAN = '把黄筹放入空罐'
SESSION_SOURCE = '发送闸门/会话/第02天.json'
PROGRESS_FIELD = '/过程记录/0/request/studentMessage/text'
EXPLANATION = '选择木筹作为合成对象。'
QUESTION = 'Q-R6'


def draft(body, header=''):
    return f'---\n类型：讲解\n{header}---\n{body}'


DRAFTS = {
    'clean': draft(EXPLANATION),
    'whole': draft('独立场景。\n' + FULL + '结束。'),
    'header': draft(EXPLANATION, '学生原答文字：引用' + OLD_SPAN + '\n'),
    'located': draft('该次记录含' + NEW_SPAN + '这一段。'),
    'old': draft(OLD_SPAN),
    'image': draft('![合成图](' + FIGURE + ')\n' + EXPLANATION),
}


class RegressionOriginTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix='831-r6-regression-')))
        self.enterContext(patch.dict(os.environ, {
            'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_SYSTEM': os.devnull,
            'GIT_ALLOW_PROTOCOL': '',
        }))
        self.git('init', '-q')
        self.git('config', 'user.name', 'R6 synthetic')
        self.git('config', 'user.email', 'r6@example.invalid')
        self.put('.git/831-teaching-session', '仓外合成凭据')
        self.put('发送闸门/主控指令.py', (ROOT / '发送闸门/主控指令.py').read_text(encoding='utf-8'))
        self.put_json(gate.RUNTIME, {'day': 1})
        self.put(STUDENT_SOURCE, FULL)
        self.put_json(SYNTHETIC_SOURCE, {'cases': DRAFTS})
        self.put(FIGURE, '合成图片字节')
        self.image_source = {'文件': FIGURE, '图片SHA256': gate.sha_file(self.root / FIGURE)}
        self.put(gate.SYNC, '合成协作文件')
        self.put_json('发送闸门/katex.json', {'files': {}, 'packSHA256': gate.sha_text('{}')})
        self.put_json('发送闸门/追加/审查项细化.json', {'items': [
            {'id': QUESTION, 'q': '合成审题', 'types': ['讲解']},
        ]})
        self.source_commit = self.snapshot(parent=False)
        self.legacy = [
            {'id': '旧合成', '期望': '过', '草稿': DRAFTS['clean'], '来源': '旧来源沿用'},
            {'id': '旧图', '期望': '过', '草稿': DRAFTS['image'], '来源': self.image_source},
            {'id': '旧历史', '期望': '过', '草稿': DRAFTS['old'], '来源': self.original(OLD_SPAN)},
        ]
        self.use()
        self.base = self.snapshot()
        replacements = {
            'ROOT': self.root, 'ADD': self.root / '发送闸门/追加', 'REPORT': self.root / '发送闸门/日报',
            'SESS': self.root / '发送闸门/会话',
            'KATEX': self.root / '发送闸门/katex.json', 'REGRESSION_BASE': self.base,
            'REGRESSION_STUDENT_FILES': (STUDENT_SOURCE,), 'REGRESSION_RETAINED_QUOTES': (3,),
        }
        for key, value in replacements.items():
            self.enterContext(patch.object(gate, key, value, create=True))
        session = {'day': 1, 'segments': [{}], 'releases': [{'M': 1, '类型': '收口'}], 'state': '日结中'}
        isolated = {
            'runtime': {'day': 1}, 'expected_day': (1, False), 'registry': {},
            'rules': {**BASE_RULES, '审查项': [], '协作同步SHA256': gate.sha_file(self.root / gate.SYNC)},
            'mapping_problems': [], 'current_items': [], 'figure_registry': {FIGURE: self.image_source['图片SHA256']},
            'pending_submissions': ([], []), 'load_session': session, 'receipt_now': {},
            'daily_facts': [], 'daily_analysis_issues': ([], ''), 'daily_product_paths': [],
            'changed_vs_head': [], 'pending_requirement_confirmations': [],
        }
        for key, result in isolated.items():
            self.enterContext(patch.object(gate, key, return_value=result))
        self.measured = []
        self.enterContext(patch.object(gate, 'premeasure', side_effect=self.measured.extend))
        self.enterContext(patch.object(gate, 'body_checks', return_value=([], 0, {})))
        self.put_json('发送闸门/追加/考核池.json', {'items': [{'id': f'合成考核{i}', '坏': i < 20} for i in range(24)]})

    def git(self, *args):
        result = subprocess.run(['git', *args], cwd=self.root, capture_output=True, check=True)
        return result.stdout.decode().strip()

    def snapshot(self, *, parent=True, update=True):
        self.git('add', '-A')
        tree = self.git('write-tree')
        parents = ['-p', self.git('rev-parse', 'HEAD')] if parent else []
        commit = self.git('commit-tree', tree, *parents, '-m', 'R6 synthetic snapshot')
        if update:
            self.git('update-ref', 'HEAD', commit)
        return commit

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')

    def put_json(self, name, content):
        self.put(name, json.dumps(content, ensure_ascii=False) + '\n')

    def location(self, file, pointer, value, span, commit=None):
        start = value.index(span)
        return {'文件': file, '提交': commit or self.source_commit, '字段': pointer, '起': start, '止': start + len(span),
                '字段SHA256': gate.sha_text(value), '片段SHA256': gate.sha_text(span)}

    def original(self, span=FULL):
        return self.location(STUDENT_SOURCE, '', FULL, span)

    def new(self, case='clean', **fields):
        raw = DRAFTS[case]
        synthetic = self.location(SYNTHETIC_SOURCE, '/cases/' + case, raw, raw)
        return {'id': '新样例', '期望': '过', '草稿': raw, '合成出处': synthetic, **fields}

    def use(self, *additional):
        self.put_json(SAMPLES, {'items': [*self.legacy, *additional]})

    def save_student_progress(self, *, role='student', bound=True, reconciled=True, text=None):
        text = ADDED if text is None else text
        payload = gate.sha_text('隔离合成题的信封')
        binding = dict(studentMessageId='test-student-r6', day=2, stage='test-stage', activityId='test-activity',
                       attemptId='test-attempt', question=dict(key='release:2:1', messageId='test-question',
                       payloadSHA256=payload if bound else '0' * 64))
        message = dict(messageId=binding['studentMessageId'], text=text, attachmentRefs=[])
        if role != 'student':
            message['role'] = role
        request = dict(action='recordProgress', activityId=binding['activityId'], stageId=binding['stage'],
                       studentMessage=message, intentReview=dict(intent='draft', sourceMessageId=message['messageId']),
                       progress=dict(actualSnapshot=text, draftVersionId=gate.evidence.digest(binding)))
        row = dict(binding=binding, request=request, 登记端='GPT', 观察UTC='2026-01-02T00:00:00+00:00')
        row['本端核验'] = gate.sign(row)
        session = {'day': 2, 'releases': [dict(类型='净题', 阶段=binding['stage'], day=2, M=1, 投递SHA256=payload)],
                   '投递回执': [dict(messageId='test-question', payloadSHA256=payload)],
                   '过程记录': [row]}
        return self.save_student_session(session, reconciled)

    def save_student_session(self, session, reconciled=True):
        self.put_json(SESSION_SOURCE, session)
        if reconciled:
            parent = self.git('rev-parse', 'HEAD')
            receipt = gate.ADD / '对账回执.json'
            rows = gate.load_json(receipt, default={'items': []})
            gate.write_save_receipt(receipt, rows, parent, {SESSION_SOURCE: gate.sha_file(self.root / SESSION_SOURCE)})
        return self.snapshot()

    def run_gate(self, command, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = gate.main([command, *args])
        return code, output.getvalue()

    def assert_private_rejection(self, command='自检'):
        code, output = self.run_gate(command)
        self.assertEqual(code, 1)
        self.assertIn('含已核实的学生原话或定位片段', output)
        for private in (FULL.strip(), OLD_SPAN, NEW_SPAN, ADDED, ADDED_SPAN):
            self.assertNotIn(private, output)

    def report(self):
        lines = ['## 漏网问题', '', *gate.daily_miss_lines(1), '',
                 '## 交接（事实部分由闸门生成）', '', gate.DAILY_ANALYSIS_HEADING, '']
        self.put('发送闸门/日报/第01天.md', '\n'.join(lines))

    def test_old_clean_and_image_execute_while_verified_history_exits(self):
        code, output = self.run_gate('自检')
        self.assertEqual(code, 0, output)
        self.assertIn('执行回归 2 条', output)
        self.assertIn('保留 1 条历史记录', output)
        self.assertNotIn(OLD_SPAN, self.measured)
        self.assertTrue(gate.sample_source_matches(self.image_source, gate.parse_draft(DRAFTS['image'])[1]))
        self.assertFalse(gate.sample_source_matches(dict(self.image_source, 图片SHA256='0' * 64),
                                                    gate.parse_draft(DRAFTS['image'])[1]))

    def test_clean_new_samples_still_require_independent_synthetic_evidence(self):
        self.report()
        self.use(self.new(), self.new(日=1, 来源=self.original(NEW_SPAN), 审查落点=QUESTION))
        for command in ('自检', '日结检查'):
            code, output = self.run_gate(command)
            self.assertEqual(code, 1, output)
            self.assertIn('缺覆盖整条样例的独立合成依据', output)
            self.assertNotIn(NEW_SPAN, output)

    def test_retired_pure_verdict_shapes_use_actual_f20_on_synthetic_answers(self):
        actual_rules = gate.load_json(ROOT / '发送闸门/规则.json')

        def checks(body, kind, day, rules, registry, material, answer_text, *_args, **_kwargs):
            hits = gate.check_pure_verdict(body, answer_text, actual_rules) if kind == '纯判定' else []
            return hits, 0, {}

        positive = gate.synthetic_regression({'模板': 'F20-命中-v1', '序号': 9})
        negative = gate.synthetic_regression({'模板': 'F20-错引-v1', '序号': 9})
        self.use(positive, negative)
        with patch.object(gate, 'body_checks', side_effect=checks):
            self.report()
            for command in ('自检', '日结检查'):
                code, output = self.run_gate(command)
                self.assertEqual(code, 0, output)
            results = {sid: (got, ok) for sid, _, got, ok in gate.regression_results()}
            self.assertEqual(results[positive['id']], ('无问题', True))
            self.assertEqual(results[negative['id']], ('F20', True))

    def test_f22_regression_uses_verified_admission_and_course_day(self):
        actual_rules = gate.load_json(ROOT / '发送闸门/规则.json')
        self.put_json(gate.FIGURES, {'items': []})
        self.put_json('发送闸门/追加/审查项细化.json', {'items': [
            {'id': QUESTION, 'q': '合成审题', 'types': ['答疑']},
        ]})
        located = self.location(SESSION_SOURCE, PROGRESS_FIELD, ADDED, ADDED_SPAN, self.save_student_progress())

        def sample(serial, check, sentence=1, **scope):
            recipe = dict(构造='整段组合-v1', 类型='答疑', 序号=serial, 正文=[sentence], 检验=check)
            return dict(gate.generated_payload(recipe, {}), 合成依据=recipe, **scope)

        def requirement(rid, day, required, prior):
            return dict(id=rid, 天=day, 起始编号=2, 必含=[required], 类型=['答疑'], 登记端='GPT',
                        宿主登记号=rid, 前缀SHA256=gate.evidence.digest(prior))

        before = sample(701, {'通过': True})
        self.use(before)
        self.snapshot()
        reqs = [requirement('REQ-同日', 1, '横轴', [])]
        self.put_json('发送闸门/追加/课中新要求.json', {'items': reqs})
        failed_same_day = sample(702, {'机械': 'F22'})
        self.use(before, failed_same_day)
        self.snapshot()
        reqs.append(requirement('REQ-次日', 2, '次日要求', reqs))
        self.put_json('发送闸门/追加/课中新要求.json', {'items': reqs})
        day_two = sample(703, {'机械': 'F22'}, sentence=2, 日=2, 来源=located, 审查落点=QUESTION)
        day_one = sample(704, {'通过': True}, sentence=2, 日=1, 来源=self.original(NEW_SPAN), 审查落点=QUESTION)
        unlabeled = sample(705, {'机械': 'F22'}, sentence=2)
        wrongly_expected_to_pass = sample(706, {'通过': True}, sentence=2)
        self.use(before, failed_same_day, day_two, day_one, unlabeled, wrongly_expected_to_pass)

        def read_event(side, operation, payload):
            self.assertEqual((side, operation), ('GPT', 'read-requirement-event'))
            return dict(readOnly=True, eventId=payload['eventId'], boundPayloadSHA256=gate.evidence.digest(payload['event']))

        # 只隔离无关的渲染和经济学，断言走实际 F22 及核回要求前缀。
        with (patch.object(gate, 'native_ok', side_effect=read_event),
              patch.object(gate, 'rules', return_value=actual_rules),
              patch.object(gate, 'economics_local', return_value={'失败': []}),
              patch.object(gate, 'check_width', return_value=([], {})),
              patch.object(gate, 'body_checks', side_effect=REAL_BODY_CHECKS)):
            for saved in (False, True):
                if saved:
                    self.snapshot()
                results = {sid: (got, ok) for sid, _, got, ok in gate.regression_results()}
                self.assertEqual(results[before['id']], ('无问题', True))
                self.assertEqual(results[day_one['id']], ('无问题', True))
                for row in (failed_same_day, day_two, unlabeled):
                    self.assertEqual(results[row['id']], ('F22', True))
                failure = f'第{len(self.legacy) + 6}条'
                self.assertEqual(results[failure], ('F22', False))

    def test_cli_reconstruction_with_independent_incident_location(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(gate.main(['合成回归', 'F20-命中-v1', '26']), 0)
        generated = json.loads(output.getvalue())
        self.assertTrue(gate.regression_is_generated(generated))
        commit = self.save_student_progress()
        origin = self.location(SESSION_SOURCE, PROGRESS_FIELD, ADDED, ADDED_SPAN, commit)
        daily = dict(generated, 日=2, 来源=origin, 审查落点=QUESTION)
        self.use(daily)
        self.assertEqual(self.run_gate('自检')[0], 0)
        self.assertIn(daily['id'], '\n'.join(gate.daily_miss_lines(2)))
        self.assertNotIn(ADDED_SPAN, '\n'.join(gate.daily_miss_lines(2)))
        self.use(dict(generated, 日=1, 来源=self.original(NEW_SPAN), 审查落点=QUESTION))
        self.report()
        for command in ('自检', '日结检查'):
            code, result = self.run_gate(command)
            self.assertEqual(code, 0, result)
        self.use(dict(generated, 来源='作者自行说明'))
        self.assertIn('原件的提交、位置或指纹无法核回', self.run_gate('自检')[1])

    def test_sender_controls_neither_recipe_text_nor_auxiliary_fields(self):
        sample = gate.synthetic_regression({'模板': 'F20-命中-v1', '序号': 7})
        self.report()
        for changes in ({'草稿': DRAFTS['clean']}, {'id': '自填'}, {'期望': '错'},
                        {'合成依据': dict(sample['合成依据'], 序号=True)},
                        {'合成依据': dict(sample['合成依据'], 序号=10000)},
                        {'合成依据': dict(sample['合成依据'], 草稿=EXPLANATION)},
                        {'原题句': [EXPLANATION]}, {'同段冷读草稿': EXPLANATION}, {'七项指令': EXPLANATION},
                        {'未知字段': EXPLANATION}):
            with self.subTest(keys=tuple(changes)):
                self.use(dict(sample, **changes))
                for command in ('自检', '日结检查'):
                    code, result = self.run_gate(command)
                    self.assertEqual(code, 1, result)
                    self.assertIn('缺覆盖整条样例的独立合成依据', result)
        self.use(sample, sample)
        self.assertIn('新增回归编号重复', self.run_gate('自检')[1])

    def test_save_preflight_refuses_copy_before_receipt_or_other_save_work(self):
        self.use(self.new('whole'))
        for write in ([], ['--写回执']):
            output = io.StringIO()
            with redirect_stdout(output), patch.object(gate, 'append_requirements',
                                                       side_effect=AssertionError('不应进入后续保存')):
                self.assertEqual(gate.main(['对账', '--文件', SAMPLES, *write]), 1)
            self.assertIn('含已核实的学生原话或定位片段', output.getvalue())
            self.assertNotIn(FULL.strip(), output.getvalue())
            self.assertFalse((gate.ADD / '对账回执.json').exists())

    def test_no_day_full_body_is_blocked_before_measurement(self):
        self.use(self.new('whole'))
        self.assert_private_rejection()
        self.assertFalse(any(FULL.strip() in body for body in self.measured))
        self.use()
        self.assertEqual(self.run_gate('自检')[0], 0)

    def test_header_source_labels_and_borrowed_old_number_do_not_bypass(self):
        for fields in ({}, {'来源': '自填合成'}, {'日': 1, '来源': self.original(OLD_SPAN), '审查落点': QUESTION}):
            with self.subTest(fields=tuple(fields)):
                self.use(self.new('header', id='旧历史', **fields))
                self.assert_private_rejection()

    def test_optional_quotation_fields_and_malformed_header_are_private(self):
        for fields in ({'原题句': ['前缀' + OLD_SPAN]}, {'同段冷读草稿': DRAFTS['header']},
                       {'七项指令': {'说明': OLD_SPAN}}, {'草稿': '---\n' + OLD_SPAN + '\n---\n正文'}):
            with self.subTest(fields=tuple(fields)):
                self.use(self.new(**fields))
                self.assert_private_rejection()

    def test_rule_error_does_not_echo_sample_fields_or_exception_text(self):
        marker = '合成异常文字'
        self.use(self.new(id=marker, 期望=marker))
        with patch.object(gate, 'body_checks', side_effect=gate.GateError(marker)):
            code, output = self.run_gate('自检')
        self.assertEqual(code, 1)
        self.assertIn('样例的规则检查未完成', output)
        self.assertNotIn(marker, output)

    def test_duplicate_json_key_cannot_hide_the_original(self):
        latest = json.dumps(self.new(), ensure_ascii=False)
        repeated = json.dumps({'草稿': DRAFTS['whole']}, ensure_ascii=False)
        items = ','.join([*(json.dumps(row, ensure_ascii=False) for row in self.legacy), repeated[:-1] + ',' + latest[1:]])
        self.put(SAMPLES, '{"items":[' + items + ']}')
        code, output = self.run_gate('自检')
        self.assertEqual(code, 1)
        self.assertIn('回归样例或固定原流水基线无法核回', output)
        self.assertNotIn(FULL.strip(), output)

    def test_a_located_fragment_applies_without_day_or_label_in_another_sample(self):
        self.report()
        self.use(self.new('located'), self.new(日=1, 来源=self.original(NEW_SPAN), 审查落点=QUESTION))
        self.assert_private_rejection()
        self.assert_private_rejection('日结检查')

    def test_bad_fingerprints_missing_synthesis_and_unrelated_commit(self):
        self.report()
        for source in (dict(self.original(NEW_SPAN), 字段SHA256='0' * 64),
                       dict(self.original(NEW_SPAN), 片段SHA256='0' * 64),
                       dict(self.original(NEW_SPAN), 止=0),
                       dict(self.original(NEW_SPAN), 提交=self.snapshot(parent=False, update=False))):
            with self.subTest(keys=tuple(source)):
                self.use(self.new(日=1, 来源=source, 审查落点=QUESTION))
                for command in ('自检', '日结检查'):
                    code, output = self.run_gate(command)
                    self.assertEqual(code, 1)
                    self.assertIn('原件的提交、位置或指纹无法核回', output)
                    self.assertNotIn(NEW_SPAN, output)
        for proof in ('自填合成', dict(self.new()['合成出处'], 片段SHA256='0' * 64)):
            self.use(self.new(合成出处=proof))
            code, output = self.run_gate('自检')
            self.assertEqual(code, 1)
            self.assertIn('缺覆盖整条样例的独立合成依据', output)

    def test_saved_student_words_are_shared_across_both_entrypoints_and_fields(self):
        commit = self.save_student_progress()
        self.report()
        source = self.location(SESSION_SOURCE, PROGRESS_FIELD, ADDED, ADDED_SPAN, commit)
        for fields in ({'草稿': draft(ADDED)}, {'草稿': draft(EXPLANATION, f'学生原答文字：{ADDED}\n'), '日': 1},
                       {'原题句': [ADDED]}, {'同段冷读草稿': draft(ADDED)}, {'七项指令': {ADDED: '合成条目'}},
                       {'原题句': [ADDED_SPAN]}, {'草稿': draft(ADDED_SPAN), '日': 1}):
            with self.subTest(fields=tuple(fields)):
                # 引用和携带文字分居两条，第二条不可能替第一条补出合成出处。
                self.use(self.new(**fields), self.new(日=2, 来源=source, 审查落点=QUESTION))
                self.assert_private_rejection()
                self.assert_private_rejection('日结检查')
        self.use(self.new(日=2, 来源=source, 审查落点=QUESTION))
        self.assertIn('缺覆盖整条样例的独立合成依据', self.run_gate('自检')[1])
        self.use(self.new(日=1, 来源=source, 审查落点=QUESTION))
        self.assertIn('原件的提交、位置或指纹无法核回', self.run_gate('自检')[1])

    def test_arbitrary_role_file_does_not_grant_source_identity(self):
        name = '手机课堂记录/无绑定合成消息.json'
        self.put_json(name, {'role': 'student', 'text': ADDED, 'textSHA256': gate.sha_text(ADDED)})
        commit = self.snapshot()
        source = self.location(name, '/text', ADDED, ADDED_SPAN, commit)
        self.report()
        self.use(self.new(日=1, 来源=source, 审查落点=QUESTION), self.new(原题句=[ADDED_SPAN]))
        for command in ('自检', '日结检查'):
            code, output = self.run_gate(command)
            self.assertEqual(code, 1)
            self.assertIn('原件的提交、位置或指纹无法核回', output)
            self.assertNotIn('含已核实的学生原话或定位片段', output)
            self.assertNotIn(ADDED_SPAN, output)

    def test_unreconciled_or_wrong_student_identity_cannot_be_used(self):
        for options in ({'reconciled': False}, {'bound': False}, {'role': 'teacher'}):
            with self.subTest(options=options):
                previous = self.git('rev-parse', 'HEAD')
                self.save_student_progress(**options)
                code, output = self.run_gate('自检')
                self.assertEqual(code, 1)
                self.assertIn('学生原流水的保存、事件身份或文字无法核回', output)
                self.assertNotIn(ADDED, output)
                self.git('reset', '--hard', previous)

    def test_final_receipt_points_to_student_original_file(self):
        name = '手机课堂记录/D2-合成最终稿原文.txt'
        self.put(name, ADDED)
        payload, text_sha = gate.sha_text('合成题'), gate.sha_text(ADDED)
        question = dict(key='release:2:1', messageId='test-question', payloadSHA256=payload)
        binding = dict(studentMessageId='test-student-final', day=2, activityId='test-activity',
                       stage='test-write', attemptId='test-attempt', question=question)
        message = gate.student_message_bytes(dict(messageId=binding['studentMessageId'], text=ADDED))
        proof = dict(binding=binding, intent='final', intentReviewSHA256=gate.sha_text('合成意图'),
                     messageSHA256=gate.evidence.digest(message), textSHA256=text_sha, attachmentRefs=[])
        receipt = f'文字 {name} sha256={text_sha} 阶段=test-write 尝试=test-attempt'
        receipt_wire = gate.sha_text('收稿合成信封')
        session = {'day': 2, 'releases': [dict(类型='净题', 阶段='test-write', day=2, M=1, 投递SHA256=payload),
                   dict(类型='事务', 阶段='test-write', day=2, M=2, 投递SHA256=receipt_wire, 收稿=receipt, 收稿凭据=proof)],
                   '投递回执': [dict(messageId='test-question', payloadSHA256=payload),
                            dict(messageId='test-receipt', payloadSHA256=receipt_wire)]}
        commit = self.save_student_session(session)
        source = self.location(name, '', ADDED, ADDED_SPAN, commit)
        self.report()
        self.use(self.new(原题句=[ADDED_SPAN]), self.new(日=2, 来源=source, 审查落点=QUESTION))
        self.assert_private_rejection()
        self.assert_private_rejection('日结检查')

    def test_committed_insertion_or_replacement_cannot_become_retained_history(self):
        self.use(self.new('header', id='旧历史'))
        self.snapshot()
        self.assert_private_rejection()
        self.legacy[2] = self.new('header', id='旧历史')
        self.use()
        self.snapshot()
        code, output = self.run_gate('自检')
        self.assertEqual(code, 1)
        self.assertIn('固定基线回归样例只许按原顺序保留并继续追加', output)
        self.assertNotIn(OLD_SPAN, output)

    def composed(self, check, parts=None, n=37, **extra):
        recipe = dict(构造='整段组合-v1', 类型='讲解', 序号=n, 正文=parts or [2, 3], 检验=check)
        return dict(gate.generated_payload(recipe, {}), 合成依据=recipe, **extra)

    def test_known_words_at_first_admission_not_latest_day_or_commit_date(self):
        actual = gate.load_json(ROOT / '发送闸门/规则.json')
        def checks(body, kind, day, rules, registry, material, answer, *args, **kwargs):
            return (gate.check_pure_verdict(body, answer, actual) if kind == '纯判定' else [], 0, {})
        self.enterContext(patch.object(gate, 'body_checks', side_effect=checks))
        early = gate.synthetic_regression({'模板': 'F20-命中-v1', '序号': 4})
        negative = gate.synthetic_regression({'模板': 'F20-错引-v1', '序号': 4})
        self.use(early, negative)
        self.assertEqual(self.run_gate('自检')[0], 0)
        self.snapshot()
        old_bytes = (self.root / SAMPLES).read_bytes()
        with patch.dict(globals(), ADDED='甲盒'):
            commit = self.save_student_progress()
            self.assertEqual((self.root / SAMPLES).read_bytes(), old_bytes)
            self.assertEqual(self.run_gate('自检')[0], 0)
            late = gate.synthetic_regression({'模板': 'F20-命中-v1', '序号': 8})
            loc = self.location(SESSION_SOURCE, PROGRESS_FIELD, '甲盒', '甲', commit)
            self.use(early, negative, dict(late, 日=2, 来源=loc, 审查落点=QUESTION))
            rows = gate.checked_regression_samples()
            self.assertFalse(rows[-2][3])
            self.assertIn('学生原话', rows[-1][3])
            self.report()
            for cmd in ('自检', '日结检查'):
                self.assertIn('学生原话', self.run_gate(cmd)[1])
            self.use(early, negative, dict(late, 日=1, 来源=loc, 审查落点=QUESTION))
            self.assertIn('学生原话', self.run_gate('自检')[1])

    def test_subsequent_punctuation_does_not_disqualify_prior_generated_rows(self):
        early = self.composed({'必问': QUESTION})
        self.use(early)
        self.snapshot()
        with patch.dict(globals(), ADDED='独立的课堂短答。'):
            commit = self.save_student_progress()
            origin = self.location(SESSION_SOURCE, PROGRESS_FIELD, '独立的课堂短答。', '。', commit)
            late = self.composed({'待程序化': QUESTION}, 日=2, 来源=origin)
            self.use(early, late)
            rows = gate.checked_regression_samples()
            self.assertFalse(rows[-2][3])
            self.assertIn('学生原话', rows[-1][3])

    def test_reusable_verified_sources_and_full_field_binding(self):
        first = self.composed({'必问': QUESTION})
        recipe = dict(构造='整段组合-v1', 类型='重讲', 序号=17, 正文=[{'前项正文': first['id']}, 6], 检验={'机械': 'F29'})
        second = dict(gate.generated_payload(recipe, {first['id']: first}), 合成依据=recipe)
        self.use(first, second)
        self.assertFalse(any(row[3] for row in gate.checked_regression_samples()))
        with self.subTest('只可沿已验源链读回'):
            self.use(second, first)
            self.assertIn('独立合成依据', gate.checked_regression_samples()[-2][3])
        for field in ('草稿', '七项指令', '忘词自述', '审查落点', '同段冷读草稿'):
            self.use(first, dict(second, **{field: EXPLANATION}))
            self.assertTrue(gate.checked_regression_samples()[-1][3])
        self.use(dict(first, 草稿=EXPLANATION), second)
        self.assertTrue(gate.checked_regression_samples()[-1][3])

    def test_new_free_text_signed_by_authority_in_original_install_tree(self):
        # 夹具独立创建测试密钥和原件，负对照另外签含引文的原件。没有模拟正式平台身份。
        # 只隔离装入授权的系统入口；其余走实际 Git 对象、OpenSSH 及正文等值验证。
        with TemporaryDirectory(prefix='831-test-only-issuer-') as vault:
            key = Path(vault) / 'independent'
            outsider = Path(vault) / 'outsider'
            for path in (key, outsider):
                subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(path)], check=True)
            def entry(path):
                public = ' '.join(path.with_suffix('.pub').read_text().split()[:2])
                return dict(职责=gate.REGRESSION_SIGNATURE_DOMAIN, 公钥=public)
            self.put_json('发送闸门/规则.json', {'独立合成发行': {'fixture-origin': entry(key)}})
            install = self.snapshot()
            spec = {'规则': QUESTION, '序号': 7}
            payload = dict(id='独立机床清点-7', 期望='审查必问 ' + QUESTION, 审查落点=QUESTION,
                           草稿=draft('虚拟生产组在七张蓝卡上逐一记录各台机床的状态。'))
            self.enterContext(patch.object(gate, 'checked_installation', return_value=install))
            def issue(fields, signer, declared=install):
                proof = dict(独立发行='fixture-origin', 当时提交=declared, 生成输入=spec)
                message = dict(用途=gate.REGRESSION_SIGNATURE_DOMAIN, 仓库='aren3509-gif/831', 装入=install, **proof, 样例=fields)
                signature = subprocess.run(['ssh-keygen', '-Y', 'sign', '-n', gate.REGRESSION_SIGNATURE_DOMAIN,
                                            '-f', str(signer)], input=gate.evidence.encoded(message), capture_output=True, check=True)
                return dict(fields, 合成依据=dict(proof, 签名=gate.base64.b64encode(signature.stdout).decode()))
            row = issue(payload, key)
            self.use(dict(row, 日=1, 来源=self.original(NEW_SPAN)))
            self.report()
            valid = dict(BASE_RULES, 审查项=[], 协作同步SHA256=gate.sha_file(self.root / gate.SYNC))
            with patch.object(gate, 'rules', return_value=valid):
                for command in ('自检', '日结检查'):
                    code, result = self.run_gate(command)
                    self.assertEqual(code, 0, result)
            self.put_json('发送闸门/规则.json', {'独立合成发行': {'fixture-origin': entry(outsider)}})
            for bad in (issue(payload, outsider), dict(row, id='换了编号'), dict(row, 忘词自述='额外的文字'),
                        dict(row, 草稿=draft('另一个机床故事。')), dict(row, 合成依据=dict(row['合成依据'], 公钥=entry(key)['公钥'])),
                        issue(payload, key, self.snapshot(parent=False, update=False))):
                self.use(bad)
                self.assertIn('独立合成依据', gate.checked_regression_samples()[-1][3])
            copied = dict(payload, 草稿=draft(OLD_SPAN))
            self.use(issue(copied, key))
            self.assert_private_rejection()
            self.put_json('签发原件.json', row)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(gate.main(['合成回归', '--签发原件', str(self.root/'签发原件.json')]), 0)
            self.assertEqual(json.loads(output.getvalue()), row)

    def test_ordinary_append_checks_future_q_and_instruction_binding(self):
        actual_rules = gate.load_json(ROOT / '发送闸门/规则.json')
        fresh = 'Q-NEXT-3'
        refinements = gate.load_json(gate.ADD / '审查项细化.json')
        refinements['items'].append(dict(id=fresh, q='每一步是否写明计量单位？', types=['讲解']))
        self.put_json('发送闸门/追加/审查项细化.json', refinements)
        q = self.composed({'必问': fresh}, 日=1, 来源=self.original(NEW_SPAN))
        pending = self.composed({'待程序化': fresh}, 日=1, 来源=self.original(NEW_SPAN))
        self.use(q, pending)
        self.report()
        with patch.object(gate, 'rules', return_value=dict(actual_rules, 协作同步SHA256=gate.sha_file(self.root / gate.SYNC))):
            for cmd in ('自检', '日结检查'):
                code, msg = self.run_gate(cmd)
                self.assertEqual(code, 0, msg)
            results = {k: v for k, _, v, passed in gate.regression_results() if passed}
            self.assertEqual((results[q['id']], results[pending['id']]), ('在审查包', '在审查包'))
        session = {'day': 1, 'releases': [{'M': 1, '核对':'已清点机床'}]}
        text = '\n'.join(['编号：R-37','文件路径：发送闸门/规则.json 第1节','问题：P3 第1天第1条“已清点机床”',
                          '改法：写明计量单位','理由：便于逐项复核','验收：重新计算','优先级：可后改'])
        self.assertEqual(gate.daily_instruction_issues(text, session, {}), [])
        self.assertIn('七项指令', ''.join(gate.daily_instruction_issues(text.replace('R-37','R-38'), session, {})))
        closing = '发送闸门/会话/草稿/收口.md'
        self.put(closing, '---\n类型：收口\n---\n## 改进指令\n' + text)
        session.update(segments=[{}], state='日结中')
        session['releases'][0].update(类型='收口', 草稿=closing, 草稿SHA256=gate.sha_file(self.root/closing))
        report = gate.REPORT / '第01天.md'
        prefix = report.read_text()
        analysis = '\n'.join(['## ' + side + '\n好：暂无证据\n不足：暂无证据' for side in ('学生','讲课','系统')])
        with patch.object(gate, 'rules', return_value=dict(actual_rules, 协作同步SHA256=gate.sha_file(self.root/gate.SYNC))), \
                patch.object(gate, 'load_session', return_value=session), patch.object(gate, 'daily_analysis_issues', REAL_DAILY_ANALYSIS):
            report.write_text(prefix + analysis + '\n## 改进指令\n' + text)
            code, msg = self.run_gate('日结检查')
            self.assertEqual(code, 0, msg)
            report.write_text(prefix + analysis + '\n## 改进指令\n' + text.replace('R-37','R-38'))
            code, msg = self.run_gate('日结检查')
            self.assertEqual(code, 1, msg)
            self.assertIn('没有对应的七项指令', msg)


    def test_append_preserves_previous_version_and_requires_order(self):
        target = '发送闸门/追加/审查项细化.json'
        manifest = lambda: {path: gate.sha_file(self.root / path) for path in (SAMPLES, target)}
        with patch.object(gate, 'rule_manifest', side_effect=manifest), patch.object(gate, 'question_fingerprints', return_value={}), \
                patch.object(gate, 'native_ok', side_effect=lambda side, op, p: dict(
                    attestationId='fixture-version', boundPayloadSHA256=gate.evidence.digest(p))):
            first = gate.record_version()
            self.snapshot()
            old = (self.root / SAMPLES).read_bytes()
            payload = self.composed({'必问': QUESTION})
            self.use(payload)
            session = dict(side='GPT', day=1, releases=[{'规则版本':first}])
            rules = dict(BASE_RULES, 审查项=[], 协作同步SHA256=gate.sha_file(self.root / gate.SYNC))
            with patch.object(gate, 'rules', return_value=rules):
                approval = gate.certify_dayend_append(session, '收口')
                self.assertEqual(approval['previousVersion'], first)
                second = gate.record_version()
                self.assertEqual(second, approval['version'])
                versions = gate.load_json(gate.ADD/'规则版本链.json')['items']
                self.assertEqual(gate.version_bytes(gate.verify_rule_package(versions[0]), SAMPLES), old)
                self.assertEqual(gate.version_bytes(gate.verify_rule_package(versions[1]), SAMPLES), (self.root/SAMPLES).read_bytes())
                with self.assertRaisesRegex(gate.GateError, '消失或倒序'):
                    gate.certify_dayend_append(dict(session, releases=[{'规则版本':second},{'规则版本':first}]), '收口')

    def prepare_save(self):
        empty = dict(day=1, releases=[], segments=[], 过程记录=[])
        # 课堂状态、原装入远端和日志在此无真实宿主。规则预核、父提交、文件摘要及写回执用实物。
        for name, value in {'backtrace_problems': [], 'remote_session': (None, None, []), 'head_session': empty,
                'load_session': empty, 'runtime_vs_releases': [], 'answers_vs_checks': [],
                'replay_new_releases': [], 'timeline_refs': [], 'local_log': [], 'prior_saved_sessions': [],
                'checked_takeover_receipts': (set(), {}), 'question_fingerprints': {}}.items():
            self.enterContext(patch.object(gate, name, return_value=value))
        self.enterContext(patch.object(gate, 'changed_vs_head', side_effect=lambda paths=None:
            [SAMPLES] if paths is None or SAMPLES in paths else []))
        self.enterContext(patch.object(gate, 'rule_manifest', side_effect=lambda:
            {SAMPLES: gate.sha_file(self.root / SAMPLES)}))

    def test_save_preflight_and_receipt_admit_new_q_then_reject_changed_payload(self):
        fresh = self.composed({'必问': QUESTION}, 日=1, 来源=self.original(NEW_SPAN))
        self.use(fresh)
        self.prepare_save()
        for write in ([], ['--写回执']):
            out = io.StringIO()
            with redirect_stdout(out):
                code = gate.main(['对账', '--文件', SAMPLES, *write])
            self.assertEqual(code, 0, out.getvalue())
        path = gate.ADD / '对账回执.json'
        before = path.read_bytes()
        row = json.loads(before)['items'][-1]
        self.assertEqual(row['父提交'], self.git('rev-parse','HEAD'))
        self.assertEqual(row['文件'][SAMPLES], gate.sha_file(self.root / SAMPLES))
        self.use(dict(fresh, 草稿=draft(OLD_SPAN)))
        for write in ([], ['--写回执']):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(gate.main(['对账', '--文件', SAMPLES, *write]), 1)
            self.assertIn('学生原话', out.getvalue())
            self.assertEqual(path.read_bytes(), before)

    def test_fixed_day_key_with_later_short_answer_across_entrypoints(self):
        source = self.original(NEW_SPAN)
        early = self.composed({'必问': QUESTION}, n=37, 日=1, 来源=source)
        late = self.composed({'必问': QUESTION}, n=38, 日=1, 来源=source)
        self.use(early)
        self.snapshot()
        old_bytes = (self.root / SAMPLES).read_bytes()
        self.save_student_progress(text='日')
        self.assertEqual(gate.regression_student_texts('HEAD')[0], {'日'})
        self.assertEqual((self.root / SAMPLES).read_bytes(), old_bytes)
        code, result = self.run_gate('自检')
        self.assertEqual(code, 0, result)

        self.use(early, late)
        self.report()
        active_session = gate.load_session(1)
        self.prepare_save()
        entrypoints = [('自检',), ('日结检查',), ('对账', '--文件', SAMPLES),
                       ('对账', '--文件', SAMPLES, '--写回执')]

        def run_entry(args):
            if args[0] == '日结检查':
                with patch.object(gate, 'load_session', return_value=active_session):
                    return self.run_gate(*args)
            return self.run_gate(*args)

        for args in entrypoints:
            with self.subTest(args=args):
                code, result = run_entry(args)
                self.assertEqual(code, 0, result)
        receipt = gate.ADD / '对账回执.json'
        before = receipt.read_bytes()
        self.assertEqual(json.loads(before)['items'][-1]['文件'][SAMPLES], gate.sha_file(self.root / SAMPLES))

        attacks = (
            {'原题句': ['日']},
            {'来源': dict(source, 字段='日')},
            {'来源': dict(source, **{'复核日': 1})},
            {'合成依据': dict(late['合成依据'], **{'复核日': 1})},
            {'未知说明': {'日': 1}},
            {'复核日': 1},
        )
        for extra in attacks:
            self.use(early, dict(late, **extra))
            for args in entrypoints:
                with self.subTest(fields=tuple(extra), args=args):
                    code, result = run_entry(args)
                    self.assertEqual(code, 1)
                    self.assertIn('含已核实的学生原话或定位片段', result)
                    self.assertNotIn('复核日', result)
                    self.assertEqual(receipt.read_bytes(), before)

    def test_only_known_keys_in_their_fixed_locations_are_skipped(self):
        self.save_student_progress(text='字段')
        source = self.original(NEW_SPAN)
        late = self.composed({'必问': QUESTION}, 日=1, 来源=source)
        self.use(late)
        code, result = self.run_gate('自检')
        self.assertEqual(code, 0, result)
        self.use(dict(late, 原题句=[{'字段': 1}]))
        self.assert_private_rejection()

    def test_new_process_and_sample_in_one_save_use_observed_student_words(self):
        parent = self.git('rev-parse', 'HEAD')
        with patch.dict(globals(), ADDED='圈出'):
            self.save_student_progress()
        session = json.loads((self.root/SESSION_SOURCE).read_bytes())
        self.git('reset','--hard',parent)
        self.put_json(SESSION_SOURCE, session)
        process = session['过程记录'][0]
        with patch.object(gate, 'changed_vs_head', return_value=[SESSION_SOURCE]), patch.object(
                gate, 'read_progress_event', return_value=(process['request']['studentMessage'],
                    process['request']['intentReview'], process['观察UTC'])):
            row = self.composed({'必问': QUESTION}, parts=[1])
            self.use(row)
            self.assertIn('学生原话', gate.checked_regression_samples()[-1][3])


if __name__ == '__main__':
    unittest.main()
