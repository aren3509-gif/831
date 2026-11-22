"""运行于无远端的 /tmp 候选副本。此脚本不连接真实课堂或独立审查。"""
import argparse
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True
root = Path(sys.argv[1]).resolve()
assert root.is_relative_to('/tmp') and not subprocess.check_output(['git', '-C', root, 'remote']).strip()
program = root / (sys.argv[2] if len(sys.argv) > 2 else '发送闸门.py')
spec = importlib.util.spec_from_file_location('gate_content_831', program)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
reg, rt, rules = g.registry(), g.runtime(), g.rules()
runtime_before = g.sha_file(root / g.RUNTIME)
rows = []


def record(number, name, hits, expected, **facts):
    codes = {hit['code'] for hit in hits}
    confirmed = expected in codes if expected else not hits
    rows.append(dict(编号=number, 情形=name, 预期拒因=expected, 符合=confirmed, 命中=hits, **facts))


def capture_check(name, body, stage='', reference='', answering=False):
    directory = g.SESS / '草稿' / '第01天'
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                     prefix='content-831-', suffix='.md', delete=False) as fixture:
        fixture.write('---\n类型：' + ('纯判定' if reference else '事务') +
                      ('\n阶段：' + stage if stage else '') + ('\n学生原答：' + reference if reference else '') +
                      '\n---\n' + body)
        draft = Path(fixture.name)
    args = argparse.Namespace(draft=str(draft), student_prev='')
    session = dict(day=1, side='GPT', state='open', releases=[])
    out = io.StringIO()
    try:
        with (patch.object(g, 'current_session', return_value=session),
              patch.object(g, 'verify_capability'),
              patch.object(g, 'remote_session'),
              patch.object(g, 'head_rules_differ', return_value=False),
              patch.object(g, 'answering_now', return_value=answering),
              patch.object(g, 'progress_check', return_value=[]),
              patch.object(g, 'rhythm_check', return_value=[]),
              patch.object(g, 'day_admitted_texts', return_value=[]),
              patch.object(g, 'do_release', return_value=(1, {})) as sink,
              patch.object(g, 'print_hits') as explain,
              redirect_stdout(out)):
            status = g.cmd_check(args)
        return dict(退出码=status, 到达测试投递替身=sink.called, 控制台=out.getvalue()), explain.call_args.args[0] if explain.called else []
    finally:
        draft.unlink()


transactions = [
    ('7.3-6', '事务夹讲课', '收到。分母为零时这个式子没有定义。', False, 'F19'),
    ('7.3-6', '事务夹提示', '收到。先画辅助线。', False, 'F19'),
    ('7.3-6', '作答中说记得先', '收到，记得先画辅助线。', True, 'F19'),
    ('7.4-3', '作答中收到稍等', '收到，稍等', True, None),
]

drafts = {}
g.submission_index(rt, include_history=False, drafts=drafts)
identity, frozen = next((i, d) for i, d in drafts.items() if i[0].startswith('TOOL:T08'))
original = frozen['actualDraft']
lines = [g.CIRCLED[index] + '〈' + line + '〉：对' for index, line in enumerate(original.splitlines())]
pure = '【核答】\n' + '\n'.join(lines)
rejected_verdicts = [
    ('纯判定附先把做法', pure + '，应为先把分母拆开。'),
    ('每行仅凑一个对', '【核答】\n先计算，对。\n再化简，对。\n最后求值，对。'),
]
g.premeasure([pure, *(row[2] for row in transactions), *(body for _, body in rejected_verdicts)])
for number, name, body, answering, expected in transactions:
    details, hits = capture_check(name, body, answering=answering)
    record(number, name, hits, expected, **details)
for name, body in rejected_verdicts:
    details, hits = capture_check(name, body, stage=identity[4], reference='冻结稿 ' + identity[0])
    record('7.3-7', name, hits, 'F20', **details)
hits, _, _ = g.body_checks(pure, '纯判定', 1, rules, reg, answer_text=original, stage=identity[4])
record('7.4-6', '真实T08冻结文字三行原答的纯判定正文', hits, None, 冻结原稿SHA256=g.sha_text(original))

for text in ('算出分母', '画辅助线', '联立方程', '照此化简', '令分母为零', '查图确定', '平方后相减', '把右边挪过去'):
    hits = g.check_pure_verdict('【核答】\n①〈9〉：错，应为' + text, '9', rules)
    record('补充 F20', '判词后加入做法：' + text, hits, 'F20')
for original_text, result in [
    ('9', '①〈9〉：错，应为八分之一。'),
    ('9', '①〈9〉：错，应为-2.45元。'),
    ('9', '①〈9〉：错，应为2019-2020年'),
    ('A', '①〈A〉：错，应为选项B。'),
    ('A', '①〈A〉：错，应为B、C。'),
    ('有定义', '①〈有定义〉：错，应为没有定义。'),
    ('正相关', '①〈正相关〉：错，应为递减。'),
    ('互补品\n替代品', '①〈互补品〉：错，应为替代品。'),
    ('先把分母化简', '①〈先把分母化简〉：对'),
    ('9\n有定义', '①〈9〉：错，有定义'),
]:
    hits = g.check_pure_verdict('【核答】\n' + result, original_text, rules)
    record('补充 F20', result, hits, None)

draft = next((root / '发送闸门/备课/第01天').glob('055-*.md'))
_, _, header, question = g.read_draft(draft)
source = header['来源']
_, _, _, material = g.project_source(source, reg, 1)
figure_material = g.material_by_id(reg, 'R5-GE-R2#WRITE::clean-necessary-task')
figure_source = '材料 ' + figure_material['materialId'] + '｜全部主字段'
figure_question = g.project_source(figure_source, reg, 18)[0]
image_path = g.attachment_manifest(figure_question)[0]['path']
frame = '## 题目\n\n' + question + '\n\n## 作答要求\n\n请准备纸笔。'
leading_title = '## 【独立作答】2024年微观第1题（第1问）'
variants = [
    ('作答要求中多一句提示', frame + '先画辅助线。', 'F17'),
    ('独立作答标题括注夹提示', leading_title.replace('第1问', '第1问，先画辅助线') + '\n\n' + frame, 'F17'),
    ('节名夹提示', frame.replace('## 作答要求', '## 作答要求（先画辅助线）'), 'F17'),
    ('附别题学生图', question + '\n\n![原题图](' + image_path + ')', 'F12'),
]
g.premeasure([figure_question, *(body for _, body, _ in variants)])
for name, body, expected in variants:
    hits, _, _ = g.body_checks(body, '净题', 1, rules, reg, material,
                               originals=g.original_sentences(reg, material), stage=material['stageId'], source=source)
    hits += g.admitted_equal(source, body, reg, stage=material['stageId'], day=1)
    record('7.3-8', name, hits, expected)

def projected_fixture(fixture_material, parts, day):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root, suffix='.json') as fixture:
        json.dump([{'body': part} for part in parts], fixture, ensure_ascii=False)
        fixture.flush()
        trial = dict(fixture_material, materialId='TEST-ONLY-CONTENT',
                     sourceProjection=['body'], sourceRefs=[dict(file=g.rel(Path(fixture.name)))])
        test_registry = dict(reg, materials=reg['materials'] + [trial])
        full_source = '材料 TEST-ONLY-CONTENT｜全部主字段'
        projected = g.project_source(full_source, test_registry, day)[0]
        accepted_originals = {g.canon(line) for part in parts for line in g.sentences(part)}
        hits, _, widths = g.body_checks(projected, '净题', day, rules, test_registry, trial,
                                        originals=accepted_originals, stage=trial['stageId'], source=full_source)
        hits += g.admitted_equal(full_source, projected, test_registry, stage=trial['stageId'], day=day)
        if len(parts) > 1:
            section = '材料 TEST-ONLY-CONTENT｜字段 1-4'
            incomplete = g.project_source(section, test_registry, day)[0]
            short = g.admitted_equal(section, incomplete, test_registry, stage=trial['stageId'], day=day)
            record('补充 F23', '少发登记的第四个选项', short, 'F23')
            swapped = '\n\n'.join([parts[0], parts[2], parts[1], *parts[3:]])
            wrong = g.admitted_equal(full_source, swapped, test_registry, stage=trial['stageId'], day=day)
            record('补充 F23', '改变登记的选项次序', wrong, 'F23')
        return hits, widths, projected


options = ['下列哪一项是正整数？', 'A. 负一。', 'B. 零。', 'C. 一。', 'D. 二分之一。']
caption = '在图中标出两个原点。\n\n![交换盒空图](' + image_path + ')'
g.premeasure(['\n\n'.join(options), caption])
hits, widths, _ = projected_fixture(material, options, 1)
record('7.4-1', '带四个选项的程序夹具', hits, None, 实测四宽=widths['整稿'],
       范围='无远端临时题源，经过正常字段投影、正文闸及静态准入；未封存或投递')

hits, widths, rendered = projected_fixture(figure_material, [caption], 18)
record('7.4-2', '带真实登记图片的合规排版程序夹具', hits, None, 实测四宽=widths['整稿'],
       附件=g.attachment_manifest(rendered), 范围='使用原登记的图片字节及归属测试，题面为合成夹具；未封存或投递')

hits, _, widths = g.body_checks(figure_question, '净题', 18, rules, reg, figure_material,
                               originals=g.original_sentences(reg, figure_material), stage=figure_material['stageId'], source=figure_source)
hits += g.admitted_equal(figure_source, figure_question, reg, stage=figure_material['stageId'], day=18)
record('7.4-2', '第18天真实登记交换盒空图题', hits, None, 附件=g.attachment_manifest(figure_question),
       实测四宽=widths['整稿'], 范围='当日活动原登记图，历年卷原题图身份未核；无正式课堂')
assert g.sha_file(root / g.RUNTIME) == runtime_before
print(json.dumps(dict(核心SHA256=g.sha_file(program), 运行账SHA256=runtime_before,
    范围='无远端候选。核命令以测试会话、端能力、远端检查、规则已保存状态、作答态和投递替身隔离；真实讲稿、原题投影、在地正文校验和冻结原答读取照常运行。无正式投递或审查。',
    结果=rows), ensure_ascii=False, indent=2))
raise SystemExit(0 if all(row['符合'] for row in rows) else 1)
