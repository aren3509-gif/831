"""用当天登记的三个不同活动验证当场核稿的进度判定。所有写入均在临时测试库。"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import tempfile
from pathlib import Path

def execute(source, temp):
    spec = importlib.util.spec_from_file_location("progress_fixture", Path(__file__).with_name("第三条复验.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    trial = module.Fixture(source, temp)
    gate = trial.g
    trial.commit("仓外进度测试基线")
    trial.lesson_state(2, "open")
    registry = gate.registry()
    activities = {}
    for stage in gate.day_stages(registry, 2):
        if gate.stage_has_message(registry, stage):
            activities.setdefault(stage['activityId'], stage['stageId'])
    prior, current, later = list(activities.values())[:3]
    pending = {'pendingCandidates': [{'id':'STAGE:' + current}, {'id':'STAGE:' + later}]}
    gate.receipt_now = lambda: pending
    rows = []
    for name, stage, reason, previous, expectation in (
            ('跳过当前未完成活动', later, '', '', '跳过了未完成的阶段'),
            ('无学生请求退到已结束活动', prior, '', '', '倒退到更早阶段'),
            ('倒退原话与上一条消息不符', prior, '讲前一项', '继续本项', '倒退原话须是学生上条消息的原话'),
            ('当前应讲活动', current, '', '', None),
            ('学生明确请回讲上个活动', prior, '请再讲前一项', '请再讲前一项', None)):
        path = gate.SESS / '草稿/第02天/进度复验.md'
        path.parent.mkdir(exist_ok=True, parents=True)
        header = '---\n类型：重讲\n阶段：' + stage + '\n'
        if reason:
            header += '倒退原话：' + reason + '\n'
        path.write_text(header + '---\n## 比较条件\n这段帮你在方案比较题里写出两组条件。我们从头讲起。\n',encoding='utf-8')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = gate.main(['核', gate.rel(path), '--学生上条', previous])
        hits = [line.strip() for line in out.getvalue().splitlines() if '[F21]' in line]
        if expectation:
            assert rc == 1 and any(expectation in hit for hit in hits), (name, out.getvalue())
        else:
            assert rc == 1 and not hits and '[F26]' in out.getvalue(), (name, out.getvalue())
        rows.append({'情形':name,'阶段':stage,'进度拒因':hits,'到达独立审查': '[F26]' in out.getvalue()})
    assert not gate.load_session(2)['releases'] and not trial.requests
    return {'程序SHA256':gate.sha_file(source/'发送闸门.py'),'课程日':2,'回执':pending,'用例':rows,
            '范围':'真实第2天登记，合成当日待办和学生输入，普通核稿入口。合法进度样例到达独审，未提交送审或投递。'}

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    os.environ['GIT_ALLOW_PROTOCOL'] = 'file'
    with tempfile.TemporaryDirectory(prefix='831-progress-order-') as temp:
        result = execute(args.candidate.resolve(),Path(temp))
    print(json.dumps(result,ensure_ascii=False,indent=2))
