"""仓外日报和日结检查。使用真实只读运行账，注入隔离会话、待核结果与宿主停课事件。"""
import copy
import importlib.util
import io
import shutil
import json
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

candidate = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location('daily_gate', candidate / '发送闸门.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
runtime = gate.runtime()
before = gate.sha_file(candidate / gate.RUNTIME)
registry, receipt = gate.registry(), gate.receipt_now()
results = {}

def run(*args):
    output = io.StringIO()
    with redirect_stdout(output):
        status = gate.main(list(args))
    return status, output.getvalue()

with tempfile.TemporaryDirectory(prefix='831-daily-facts-') as tmp:
    root = Path(tmp)
    session = dict(day=1,state='日结中',releases=[dict(M=1,类型='收口',at='测试旧段',阶段=''),
                   dict(M=2,类型='收口',at='测试本段',阶段='')], segments=[{'开始前放行数':1}],
                   日结开始前放行数=1)
    for product in gate.daily_product_paths(1):
        path = root / product
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((candidate / product).read_bytes())
    chronological = '手机课堂记录/D1课堂时序.md'
    shutil.copyfile(candidate / chronological, root / chronological)
    originals = {name: (candidate / name).read_bytes() for name in gate.daily_product_paths(1)}
    report_dir = root / '发送闸门/日报'
    report = report_dir / '第01天.md'
    with patch.multiple(gate,ROOT=root,REPORT=report_dir,ADD=root/'发送闸门/追加',
                        current_session=lambda:session,load_session=lambda day:session,registry=lambda:registry,
                        runtime=lambda:runtime,receipt_now=lambda:receipt,pending_submissions=lambda *a:([],[]),
                        waiting_submissions=lambda *a:[],changed_vs_head=lambda *a:[],self_test=lambda:[],
                        verified_stop=lambda s:bool(s.get('中停凭据')),head_bytes=lambda name:originals.get(name)):
        paths = [*gate.daily_product_paths(1),'发送闸门/日报/第01天.md']
        def check(name, actual):
            assert actual, name
            results[name] = True
        teacher = '''### 一、学生
- 好的：暂无可核证据。
- 卡点：R02，手机课堂记录/D1课堂时序.md，15:34。

### 【教学】
- 亮点：T01，D1课堂时序.md，15:38。
- 不足：尚无可核验证据。

### 系统复盘
- 有效：暂无证据。
- 待改：暂无可核证据。

### 给GPT的改进指令（第1天）
无待改项。

### 教师补记
本次仅测试程序。'''
        closing_path = root / '发送闸门/会话/草稿/第01天/测试收口.md'
        closing_path.parent.mkdir(parents=True)
        def close_with(instructions):
            closing_path.write_text('---\n类型：收口\n---\n### 给GPT的改进指令\n' + instructions
                                    + '\n\n### 今晚复习卡\n按已学范围复习。\n', encoding='utf-8')
            return dict(M=2, 类型='收口', at='测试本段', 阶段='', 草稿=str(closing_path.relative_to(root)),
                        草稿SHA256=gate.sha_file(closing_path))
        session['releases'][-1] = close_with('无待改项。')
        check('通过正常日报入口生成',run('日报','--分析',teacher)[0] == 0)
        reference = report.read_text()
        check('四份实际日结文件逐一核指纹',all(gate.sha_file(root/p) in reference for p in paths[:-1]))
        check('完整报告可通过日结事实检查',gate.dayend_check(False,paths) == [])
        samples = gate.ADD / '回归样例.json'
        gate.save_json(samples, {'items':[{'id':'当日补登','日':1,'草稿':'课堂测试原句','来源':'仓外复测','期望':'拦 F16'}]})
        check('日报生成后追加的漏网样例不能漏报',any('日报漏网问题' in e for e in gate.dayend_check(False,paths)))
        run('日报')
        check('重生日报逐条列出当日漏网原件','- 当日补登｜拦 F16｜仓外复测' in report.read_text() and not gate.dayend_check(False,paths))
        gate.save_json(samples, {'items':[]})
        run('日报')
        for field in ('课程日','停点','未完成','待核作答','停点帮助记录','已发到','实际占用','日结产物'):
            report.write_text(reference.replace('- '+field+'：','- 漏记'+field+'：',1))
            check('拒绝误写'+field, bool(gate.dayend_check(False,paths)))
        check('重生事实保留教师分析',run('日报')[0] == 0 and report.read_text() == reference)
        file = root / paths[0]
        data = file.read_bytes()
        file.write_bytes(data + b'\n')
        check('文件名相同但日结文件内容变更',bool(gate.dayend_check(False,paths)))
        file.write_bytes(data)
        barrier = root / '学习记录/个人档案/学习卡点与教学响应.json'
        barrier.rename(barrier.with_suffix('.暂存'))
        run('日报')
        check('重新生成也不能放行缺失的卡点表',any('缺日结产物' in e for e in gate.dayend_check(False,paths)))
        barrier.with_suffix('.暂存').rename(barrier)
        run('日报')
        barrier.write_bytes(barrier.read_bytes() + b'\n')
        run('日报')
        with patch.object(gate,'changed_vs_head',lambda paths: paths if str(barrier.relative_to(root)) in paths else []):
            check('变动卡点表必须在保存清单',any('未列入保存' in e for e in gate.dayend_check(False,[paths[-1]])))
        session['releases'].pop()
        run('日报')
        check('上一续段的收口不能充当本次收口',any('还没有放行收口' in e for e in gate.dayend_check(False,paths)))
        session['releases'].append(close_with('无待改项。'))
        session.update(中停=True,中停凭据=dict(kind='用户停课',eventId='测试事件',original='先停课'))
        run('日报')
        check('中停报告与实际事件相符',not gate.dayend_check(True,paths))
        report.write_text(report.read_text().replace('先停课','改写停课'))
        check('篡改中停原话拒绝',bool(gate.dayend_check(True,paths)))
        run('日报','--分析',teacher)
        check('日报原文与本续段收口逐字相符',not gate.dayend_check(True,paths))
        session['releases'][-1] = close_with('暂时不用修改。')
        check('即使重新绑定收口指纹，也拒绝收口中改写指令',any('逐字使用' in e for e in gate.dayend_check(True,paths)))
        session['releases'][-1] = close_with('无待改项。')
        marker = '### 给GPT的改进指令（第1天）'
        bogus = '一个随意句。'
        run('日报','--分析',bogus)
        check('只有随意句不能代三方原证据或无证据的声明',
              any('原证据' in e for e in gate.dayend_check(True,paths)))
        run('日报','--分析',teacher.replace('15:34','02:59'))
        check('指向原历史时序但伪造分钟不能代原证据',
              any('学生的坏处' in e for e in gate.dayend_check(True,paths)))
        run('日报','--分析',teacher)
        for product in paths[:-1]:
            p = root / product
            raw = p.read_bytes()
            p.write_text('测试这不是任何真实日结产物')
            run('日报')
            check('重算指纹仍拒绝任意替换 '+product,
                  any('日结产物内容不符：'+product in e for e in gate.dayend_check(True,paths)))
            p.write_bytes(raw)
        baseline_card = root / paths[-2]
        old = json.loads(baseline_card.read_bytes())
        erased = dict(old, observedEvidence=[])
        baseline_card.write_text(json.dumps(erased,ensure_ascii=False))
        run('日报')
        check('仍是有效JSON但删除旧卡点观察会拒绝',
              any('保留已有观察' in e for e in gate.dayend_check(True,paths)))
        baseline_card.write_bytes(originals[paths[-2]])
        instruction = '''1. 编号：T01，D1-改1
2. 文件完整路径和位置：手机课堂记录/D1课堂时序.md 原课记录第2节
3. 现在的问题：手机课堂记录/D1课堂时序.md 15:34
4. 改成什么：按改稿记录补充段首的目标和交付内容。
5. 为什么改：处理 T01，保留讲解和原答证据。
6. 验收办法：用正常入口核实际发前检查并请非作者核原文。
7. 优先级：第2天开课前必改'''
        detailed = teacher.replace('无待改项。', instruction)
        run('日报','--分析',detailed)
        session['releases'][-1] = close_with(instruction)
        check('七项齐全且用真实原证据可以通过',not gate.dayend_check(True,paths))
        deferred = dict(id='D1-测试漏项', 日=1, 草稿='课堂测试原句', 来源='仓外复测',
                        期望='待程序化', 审查落点='Q-日结', 七项指令='T01，D1-改1')
        gate.save_json(samples, {'items':[deferred]})
        run('日报','--分析',teacher)
        session['releases'][-1] = close_with('无待改项。')
        check('有待程序化漏项不能用无待改项收口',any('没有对应的七项指令' in e for e in gate.dayend_check(True,paths)))
        run('日报','--分析',detailed)
        session['releases'][-1] = close_with(instruction)
        check('待程序化原件绑定日报中实际存在的指令编号',not gate.dayend_check(True,paths))
        deferred['七项指令'] = 'T01，另一个编号'
        gate.save_json(samples, {'items':[deferred]})
        check('另一项真实七项指令不能替代本项',any('没有对应的七项指令' in e for e in gate.dayend_check(True,paths)))
        deferred['七项指令'] = instruction
        gate.save_json(samples, {'items':[deferred]})
        check('待程序化原件可直接绑定完整指令',not gate.dayend_check(True,paths))
        gate.save_json(samples, {'items':[]})
        run('日报','--分析',detailed)
        _, sent = gate.parse_draft(closing_path.read_text())
        source_token = '手机课堂记录/D1课堂时序.md'
        masked = gate.daily_closing_prose(sent+'\n学习正文：2/3。'+source_token, instruction)
        check('发前只豁免逐字绑定指令中的路径，正文斜线继续检查',
              masked.count(source_token) == 1 and '2/3' in masked and source_token not in gate.daily_closing_prose(sent,instruction))
        run('日报','--分析',detailed.replace('7. 优先级：第2天开课前必改',''))
        check('七项指令少优先级拒绝',any('七项改进指令有缺项' in e for e in gate.dayend_check(True,paths)))
        check('正式运行账逐字节相同',gate.sha_file(candidate/gate.RUNTIME)==before)
print(json.dumps(dict(通过=len(results),用例=results),ensure_ascii=False,indent=2))
