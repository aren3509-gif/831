"""在原登记计划核无预写小结的现场出口和禁止跳段。"""
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch


def verify(root):
    file = root / '发送闸门.py'
    spec = importlib.util.spec_from_file_location('onsite_summary_verification', file)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    runtime = root / gate.RUNTIME
    before = gate.sha_file(runtime)
    plan = gate.prepared_plan(1)
    rules = gate.rules()
    t08 = [item for item in plan.values() if item['kind'] == '讲解'
           and 'TOOL:T08.base:powers#CURRENT-COMPLETE#GOAL-1-TEACH' == item['stage']]
    a2 = next(item for item in plan.values() if item['kind'] == '讲解' and item['stage'] == 'R5-FIRST:A2#ROUND#EXPLAIN')
    assert len(t08)>1 and not any(item['kind']=='小结' and item['material_id']==t08[0]['material_id'] for item in plan.values())
    scopes, stored = {}, []
    for number, item in enumerate(t08, 1):
        body, stage, source = (item[key] for key in ('body', 'stage', 'source'))
        lesson = gate.planned_body_segment(1, stage, source, item['body_sha256'], plan)
        draft = '仓外测试/' + item['filename']
        raw = '---\n类型：讲解\n---\n' + body
        scopes[draft] = (root/draft, raw, {'类型':'讲解'}, body)
        stored.append(dict(M=number, day=1, 类型='讲解', 阶段=stage, 来源=source, 草稿=draft,
                           草稿SHA256=gate.sha_text(raw), 正文SHA256=item['body_sha256'], 课段=lesson))
    session = dict(day=1, releases=stored)
    stage = t08[0]['stage']
    t08_last = stored[-1]
    assert gate.summary_body_record(dict(session,releases=stored[:-1]), stage, '当场', plan) is None
    assert gate.summary_body_record(session, a2['stage'], '当场', plan) is None
    assert gate.summary_body_record(session, stage, '当场', plan) == t08_last

    args = (session, '讲解', a2['stage'], a2['source'], a2['body'], rules)
    _, blocked = gate.lesson_metadata(*args,plan=plan)
    assert any('小结与段尾' in problem['msg'] for problem in blocked)
    with patch.object(gate,'prepared_plan',return_value=plan), patch.object(gate,'current_session',return_value=session), \
            patch.object(gate,'read_draft',side_effect=scopes.__getitem__):
        draft_header = {'阶段':stage}
        review = gate.summary_review_scope(root/'仓外小结.md', draft_header, None)
        assert [line['SHA256'] for line in review['本段正文']]==[item['body_sha256'] for item in t08]
        synthetic = '先把本段用到的条件核清。\n\n接下来按原题的要求继续。'
        metadata, problems = gate.onsite_lesson_metadata(session,'小结',stage,synthetic,gate.sha_text(synthetic),rules)
        assert not problems and metadata['bodyRelease']==len(t08)
        assert gate.required_reviews('小结',0,False)==2
        closed = dict(session,releases=stored+[dict(M=len(stored)+1,课段=metadata)])
        _, dup = gate.onsite_lesson_metadata(closed,'小结',stage,synthetic,gate.sha_text(synthetic),rules)
        assert dup
        _, after = gate.lesson_metadata(closed,*args[1:],plan=plan)
        assert not any('小结与段尾' in problem['msg'] for problem in after)
        prepared = dict(plan)
        prepared['测试预写小结.md'] = dict(kind='小结',stage=stage,material_id=t08[0]['material_id'])
        assert gate.summary_body_record(session,stage,'当场',prepared) is None
        draft = gate.SESS / '草稿/第01天/现场小结测试.md'
        scopes[str(draft)] = (draft, synthetic, {'类型':'小结','阶段':stage}, synthetic)
        session.update(state='open', side='GPT')

        def reviewed(*params):
            assert params[4]==2 and params[6] is False
            return [{'principal':'测试甲'},{'principal':'测试乙'}], []

        def deliver(_, typ, actual_stage, body, path, body_sha, source, reviews, rules, extra, **params):
            assert typ=='小结' and actual_stage==stage and body==synthetic and source=='当场' and len(reviews)==2
            assert extra['课段']==metadata and params['summary_event']=='测试继续事件'
            return len(stored)+1, {}

        fake = dict(verify_capability=lambda *_:None, remote_session=lambda *a,**k:None,head_rules_differ=lambda:False,
                    runtime=lambda:{}, receipt_now=lambda:{}, answering_now=lambda *_:False,
                    day_admitted_texts=lambda *a,**k:[], head_json=lambda *a,**k:{},
                    body_checks=lambda body,kind,*a,**k:(gate.summary_structure_problems(kind,body,{}),0,None),
                    reviews_for=reviewed,economics_evidence=lambda *a:{},do_release=deliver)
        with patch.multiple(gate,**fake), patch.object(gate,'progress_check', side_effect=AssertionError('已核正文的现场小结不应跳去检未来阶段')):
            out=StringIO()
            with redirect_stdout(out):
                result=gate.cmd_check(SimpleNamespace(draft=str(draft),student_prev='',summary_event='测试继续事件'))
            assert result==0 and out.getvalue().count('✅')==1 and f'第1天·第{len(t08)+1}条' in out.getvalue()
    assert gate.sha_file(runtime)==before
    return dict(程序SHA256=gate.sha_file(file), 运行账SHA256=before,
                范围='使用实际首日材料逐字投影。放行历史、实际收件与现场小结稿为仓外夹具。',
                T08=dict(正文登记分块=len(t08), 最后实际文字=t08_last['来源'],
                          投影SHA256=[item['body_sha256'] for item in t08],现场小结双审=True,
                          缺正文或错误阶段被拒=True,有预写小结不可走现场=True,同一正文重复小结被拒=True,
                          现场正常核单号=len(t08)+1),
                T08直接进入A2=dict(拒绝=blocked,闭合后段尾校验通过=True))


if __name__ == '__main__':
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), ensure_ascii=False,indent=2))
