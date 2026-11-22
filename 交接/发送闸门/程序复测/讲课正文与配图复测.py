"""在仓外跑教学文字、配图和原题图的判别，顺带扫现有30日。"""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "全天演练"))
from 隔离 import RUNTIME, git, sha_file
from 闸门启动 import module


def take_companion(g, rules, reg, material, body, source):
    with TemporaryDirectory(prefix='831-companion-take-') as temp:
        root = Path(temp)
        git(root,'init','--quiet')
        seal = root / '发送闸门/备课/第01天/封存清单.json'
        seal.parent.mkdir(parents=True)
        draft = seal.parent / '仅供测试的配图.md'
        draft.write_text(f'---\n类型：讲解\n阶段：{material["stageId"]}\n来源：{source}\n写稿人：仓外测试\n---\n{body}')
        reviews = []
        for i in (1,2):
            report = seal.parent / f'隔离计数{i}.json'
            report.write_text(json.dumps(dict(审查端='GPT', 夹具序号=i), ensure_ascii=False))
            reviews.append(dict(file=str(report.relative_to(root)),sha256=sha_file(report)))
        economy = dict(payloadSHA256='测试经济学核验')
        item = dict(序号=1,类型='讲解',阶段=material['stageId'],来源=source,材料=material['materialId'],
                    草稿=str(draft.relative_to(root)),草稿SHA256=sha_file(draft),经济学核验=economy,审查=reviews,原签审查包={})
        seal.write_text(json.dumps(dict(items=[item]),ensure_ascii=False))
        git(root,'add','--all')
        git(root,'-c','user.name=831 local figure test','-c','user.email=test@example.invalid',
            'commit','--quiet','-m','配图取文数据仅供仓外测试')
        session = dict(day=1, side='GPT', state='open', releases=[])
        emitted = []

        def review_projection(*args,**kwargs):
            assert args[4:7] == (2,'GPT',True)
            return reviews,[]

        with patch.multiple(g, ROOT=root, current_session=lambda:session, rules=lambda:rules, registry=lambda:reg,
                            runtime=lambda:{}, receipt_now=lambda:{}, head_rules_differ=lambda:False,
                            verify_capability=lambda *_:None, remote_session=lambda *_,**__:None,
                            admitted_equal=lambda *_,**__:[], progress_check=lambda *_:[],
                            restart_review_allowed=lambda *_:False, answering_now=lambda *_:False,
                            body_checks=lambda *_,**__:(g.check_written_teaching(body,'讲解',reg,material,source),0,{}),
                            reviews_for=review_projection, supplementary_reviews_missing=lambda *_:[],
                            economics_evidence=lambda *_,**__:economy,
                            do_release=lambda *args:(emitted.append((args[3],args[7])) or 1,{})):
            with redirect_stdout(io.StringIO()) as denied:
                status = g.main(['取','--序号','1'])
            assert status == 1 and '单发配图前须已放行同目标' in denied.getvalue() and not emitted
            session['releases'].append(dict(类型='讲解',阶段=material['stageId'],
                来源=source.replace('2-2','1-1')))
            with redirect_stdout(io.StringIO()) as allowed:
                status = g.main(['取','--序号','1','--学生上条','已读完对应正文。'])
            assert status == 0 and emitted == [(body,reviews)], allowed.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    root = parser.parse_args().candidate.resolve()
    assert root.is_relative_to('/tmp') and not git(root, 'remote')
    before = sha_file(root / RUNTIME)
    g = module(root / '发送闸门.py', 'written_lesson')
    reg, rules = g.registry(), g.rules()
    plan = g.prepared_plan(1)
    example = next(x for x in plan.values() if x['kind'] == '讲解' and g.images(x['body']))
    material = g.material_by_id(reg, example['material_id'])
    image_path = g.images(example['body'])[0][1]
    image = f'![这段帮你在购买题中写出所有可以买的范围。从头讲起。]({image_path})'
    purpose = '## 比较两种买法\n\n这段帮你在购买题中写出可行买法。\n\n从头讲起。\n\n'
    example_body = purpose + '### 步骤\n\n看图。\n\n' + image + '\n\n预算是购买时最多可以用的钱。\n' \
        + '总支出不超过预算时，这种买法才可行。写成 \\(G \\leq I\\)。'
    table = [
        ('仅图', '讲解', image, '文字正文'),
        ('标题与替代文字', '重讲', '## 比较两种买法\n\n看图。\n\n'+image, '文字正文'),
        ('下划线式标题与图片', '重讲', '比较两种买法\n===============\n\n看图。\n\n'+image, '文字正文'),
        ('多个指图语句', '讲解', '## 比较两种买法\n\n请看下图，正文见图。\n\n'+image, '文字正文'),
        ('正文标签只有指图', '讲解', '## 比较两种买法\n\n正文：请看图。\n\n'+image, '文字正文'),
        ('段首承上只写进替代文字', '讲解', purpose.replace('从头讲起。','看图。\n\n'+image)
         + '### 步骤\n\n预算给出了支出的上限。', '缺承上句'),
        ('图代独立小结', '小结', '### 小结\n\n看图。\n\n'+image, '文字正文'),
        ('整稿有文字但小结无文字', '讲解', example_body+'\n\n### 小结\n\n看图。\n\n'+image, '小结须'),
        ('整稿有文字但段尾无文字', '讲解', example_body+'\n\n### 段尾\n\n看图。\n\n'+image, '段尾须'),
        ('文字配图和公式', '讲解', example_body, None),
        ('同一条里先小结再段尾', '小结', '### 小结\n\n预算把付得起的买法和付不起的买法分开。'
         '\n\n### 段尾\n\n请写出总支出恰好等于预算的买法。', None),
    ]
    g.premeasure(body for _, _, body, _ in table)
    checks = {}
    for name, kind, body, error in table:
        findings, _, _ = g.body_checks(body, kind, 1, rules, reg, material)
        blockers = [i['msg'] for i in findings if i['code'] == 'F16']
        assert (any(error in x for x in blockers) if error else not blockers), (name, findings)
        if name == '文字配图和公式':
            assert not {'F11','F12'} & {x['code'] for x in findings}, findings
        checks[name] = blockers

    # 让实际入口与布局检查处理同一稿。只隔离会话和授课环境，让正例到达审查边界。
    session = dict(day=1, side='GPT', state='open', releases=[])
    drafts = g.SESS / '草稿/第01天'
    drafts.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='课堂正文复测-', dir=drafts) as temp:
        with patch.multiple(g, current_session=lambda:session, verify_capability=lambda *_:None,
                            remote_session=lambda *_,**__:None, head_rules_differ=lambda:False,
                            progress_check=lambda *_:[], day_admitted_texts=lambda *_:[], answering_now=lambda *_:False):
            path = Path(temp) / '测试稿.md'
            for body, wanted in ((image,'F16'), (example_body,'需要 1 份')):
                path.write_text('---\n类型：重讲\n阶段：隔离阶段\n写稿人：仓外测试\n---\n'+body)
                with redirect_stdout(io.StringIO()) as out:
                    status = g.main(['核',str(path)])
                assert status == 1 and wanted in out.getvalue(), out.getvalue()

    stored = dict(materialId='TEST-COMPANION', stageId='TEST-TEACHING-STAGE', activityId='TEST-ACTIVITY',
                  contentType='teaching', figureReleaseInstructions=[dict(path=image_path, sha256=sha_file(root / image_path))])
    fixture = dict(materials=[stored])
    figure_block = '### 配图\n\n看图。\n\n'+image
    companion_source = '材料 TEST-COMPANION｜字段 1｜块 2-2'
    contents = [dict(text=purpose + figure_block, channel='primary', valueSHA256=g.sha_text(purpose+figure_block))]
    with patch.object(g,'material_fields', return_value=(contents,[])):
        assert g.registered_companion_figure(figure_block,'讲解',fixture,stored,companion_source)
        assert not g.check_written_teaching(figure_block,'讲解',fixture,stored,companion_source)
        assert not g.check_images(figure_block,g.figure_registry(fixture,stored),'讲解')
        assert g.check_written_teaching(figure_block,'讲解',fixture,stored,companion_source.replace('2-2','1-2'))
        take_companion(g,rules,fixture,stored,figure_block,companion_source)

    original = g.material_by_id(reg,'R5-GE-R2#WRITE::clean-necessary-task')
    natural = g.project_source('材料 '+original['materialId']+'｜全部主字段',reg,18)[0]
    assert not g.check_written_teaching(natural,'净题',reg,original,'')
    assert not g.check_images(natural,g.question_figures(original),'净题')

    counts = {}
    for day in range(1,31):
        counts[day] = 0
        for x in g.prepared_plan(day).values():
            if x['kind'] not in (*g.LECTURE_TYPES,'小结'):
                continue
            mat = g.material_by_id(reg,x['material_id']) if x['material_id'] else None
            assert not g.check_written_teaching(x['body'],x['kind'],reg,mat,x['source']), (day,x['source'])
            counts[day] += 1
    assert sha_file(root / RUNTIME) == before
    print(json.dumps(dict(范围='实际正文规则、仓外核入口、真实登记原图和30日只读投影。独立图块由明确登记夹具验证。',
        核心SHA256=sha_file(root / '发送闸门.py'), 运行账SHA256=before, 正文核验=checks,
        核入口='纯图F16，正常文字配图抵达独审要求', 取入口='前置正文未发拒绝，前置已放行及双审计数夹具通过',
        登记配图独立块通过=True, 原净题图保留=True,
        现有日数=len(counts), 现有讲课与小结总数=sum(counts.values()), 逐日数量=counts),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
