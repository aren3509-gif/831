"""仅在临时工作区复测。无平台宿主、无签字、无授课权、无正式运行账写入。"""
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(sys.argv[1]).resolve()
GATE = '发送闸门.py'
CLASS = '方案/课堂执行/课堂准入核验R5.py'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
CONFIG = '方案/30天任务配置.json'
REGISTRY = '方案/课堂执行/已审课堂活动登记R5.json'
ADMISSION = '方案/课堂执行/R5当前升级准入.json'
R11_CLOSE = '方案/课堂执行/R11日结只读回执.py'
R12_INSTALL = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
RECOVERY = '方案/课堂执行/补救槽运行R5-分轮增量.py'
INSTALL = '方案/系统维护/20261121-发送闸门/隔离维护工具前批/学生显示附件/一键改稿.py'
RULE = '方案/2024宏观第一题_增补执行.md'
CONFIRMATIONS = '发送闸门/追加/对照确认.json'
SECTION = '隔离复测新增维护规则'
RULE_TEXT = '隔离副本形成校验报告时，随报告登记本次复测脚本的内容哈希。'
RULE_PROOF = '非消息层：临时复测报告的后台维护记录。'
FINGERPRINTS = (GATE, CLASS, RUNTIME, CONFIG, REGISTRY, ADMISSION, R11_CLOSE, RECOVERY, R12_INSTALL, INSTALL, RULE, CONFIRMATIONS)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_module(root, path, name):
    spec = importlib.util.spec_from_file_location(name, root / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def json_read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def run(root, *args):
    return subprocess.run(args, cwd=root, capture_output=True, text=True, check=False)


def cli(root, *args):
    result = run(root, sys.executable, '-B', GATE, *args)
    assert not result.stderr, result.stderr
    return result.returncode, result.stdout.splitlines()


def status(root, *args):
    result = run(root, 'git', *args)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def extend_data(root):
    """一个只供拒绝路径观察的新日，配置及登记互相一致但没有外部批准。"""
    cfg_path, reg_path = root / CONFIG, root / REGISTRY
    config, registry = json_read(cfg_path), json_read(reg_path)
    day = max(row['day'] for row in config['days']) + 1
    costs = dict(fixedMinutes=0, openingMinutes=1, necessaryRestMinutes=15, repairReserveMinutes=0,
                 otherFlexMinutes=284, capacityMinutes=300)
    config['days'].append(dict(day=day, activities=[], **costs))
    for k in costs.keys() - {'capacityMinutes'}:
        config['R5CurrentBudget'][k] += costs[k]
    config['R5CurrentBudget']['totalMinutes'] += costs['capacityMinutes']
    cfg_path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
    config_sha = digest(cfg_path)
    registry['sourceConfigSHA256'] = config_sha
    for row in registry['dayBudgetLedger']:
        row['sourceConfigSHA256'] = config_sha
    registry['dayBudgetLedger'].append(dict(day=day, sourceConfigSHA256=config_sha,
                                           timeBasis='occupied-wall-clock-v1', **costs))
    for row in registry['dayBudgetSlots']:
        row['sourceConfigSHA256'] = config_sha
    events = [
        dict(eventId='测试:第31天:开场', kind='opening', minutes=1, occupiedMinuteRange=[0, 1]),
        dict(eventId='测试:第31天:休息', kind='necessary-rest', minutes=15, occupiedMinuteRange=[1, 16]),
        dict(eventId='测试:第31天:机动', kind='other-flex', minutes=284, occupiedMinuteRange=[16, 300]),
    ]
    registry['occupiedDayPlans'].append(dict(day=day, events=events))
    reg_path.write_text(json.dumps(registry, ensure_ascii=False), encoding='utf-8')
    return day


def rule_probe(root, gate):
    def mappings():
        return {row['id']: kind for kind, row in gate.mapping_problems()}

    pre_mapping = mappings()
    fingerprint0 = gate.rules_version()
    self_0, self_out_0 = cli(root, '自检')
    rec_0, rec_out_0 = cli(root, '对账', '--文件', CONFIRMATIONS)
    old = (root / RULE).read_bytes()
    (root / RULE).write_bytes(old + ('\n\n## ' + SECTION + '\n\n' + RULE_TEXT + '\n').encode())
    items = gate.current_items(refresh=True)
    matches = [row for row in items if row['file'] == RULE and row['text'] == RULE_TEXT]
    assert len(matches) == 1, [r['text'] for r in items if SECTION in r['section']]
    rule_id = matches[0]['id']
    new_section = 'SEC:' + RULE + '｜' + matches[0]['section']
    sections = [i for i in mappings() if i.startswith('SEC:' + RULE + '｜')]
    fingerprint1 = gate.rules_version()
    self_1, self_out_1 = cli(root, '自检')
    rec_1, rec_out_1 = cli(root, '对账', '--文件', CONFIRMATIONS)
    assert rule_id not in pre_mapping and new_section not in pre_mapping
    assert self_1 == rec_1 == 1
    assert all(any(i in line for line in self_out_1) for i in (rule_id, new_section)), self_out_1
    assert all(any(i in line for line in rec_out_1) for i in (rule_id, new_section)), rec_out_1
    blocked = [line.strip() for line in self_out_1 if rule_id in line or new_section in line]
    # 此次分离测试条目和节的要求，先确认节仍要拦条目。
    s_rc, s_out = cli(root, '确认对照', new_section, '--确认人', '隔离复测执行者')
    assert s_rc == 0 and rule_id in mappings() and new_section not in mappings(), s_out
    for section in sections:
        if section == new_section:
            continue
        rc, out = cli(root, '确认对照', section, '--确认人', '隔离复测执行者')
        assert rc == 0, out
    r_rc, r_out = cli(root, '确认对照', rule_id, '--检查', '流程', '--理由', RULE_PROOF,
                      '--确认人', '隔离复测执行者')
    assert r_rc == 0, r_out
    self_2, self_out_2 = cli(root, '自检')
    rec_2, rec_out_2 = cli(root, '对账', '--文件', CONFIRMATIONS)
    assert all(not any(i in line for line in self_out_2 + rec_out_2) for i in (rule_id, new_section))
    assert mappings() == pre_mapping
    assert (self_2, rec_2) == (self_0, rec_0)
    fingerprint2 = gate.rules_version()
    assert len({fingerprint0, fingerprint1, fingerprint2}) == 3
    return {
        '源文件': RULE,
        '条目': rule_id,
        '节': new_section,
        '受整文件字节变动影响的节数': len(sections),
        '版本': [fingerprint0, fingerprint1, fingerprint2],
        '基线': {'自检': self_0, '自检输出': self_out_0[:8], '对账': rec_0, '对账输出': rec_out_0[:8]},
        '待确认': {'自检': self_1, '自检输出': blocked, '对账': rec_1,
                   '对账输出': [line.strip() for line in rec_out_1 if rule_id in line or new_section in line]},
        '先确认节时条目仍未确认': True,
        '已确认': {'自检': self_2, '自检输出': self_out_2[:8], '对账': rec_2, '对账输出': rec_out_2[:8],
                   '未确认列表回到基线': True},
    }


with tempfile.TemporaryDirectory(prefix='831-24-final-run-') as workspace:
    temp = Path(workspace)
    root = temp / '检出'
    shutil.copytree(SOURCE, root, ignore=shutil.ignore_patterns('.git', '__pycache__'))
    assert not (root / '.git').exists()
    original = {f: digest(root / f) for f in FINGERPRINTS}
    status(root, 'init', '-q')
    status(root, 'add', '-A')
    status(root, '-c', 'user.name=隔离复测执行者', '-c', 'user.email=local-test@invalid',
           'commit', '-qm', '仅供隔离复测的未安装基线')
    bare = temp / '空白本地放行日志.git'
    subprocess.run(['git', 'init', '--bare', '-q', str(bare)], check=True)
    status(root, 'remote', 'add', 'origin', str(bare))
    gate = load_module(root, GATE, 'gate_24_final')
    classroom = load_module(root, CLASS, 'class_24_final')
    installer = load_module(root, INSTALL, 'install_24_final')
    source_before = classroom.inspect_current()
    rules_test = rule_probe(root, gate)
    requested_patch = temp / '请求改冻结课表.json'
    requested_patch.write_text(json.dumps({'ops': [
        dict(file=CONFIG, op='append', pointer='/days', value=dict(day=31))
    ]}, ensure_ascii=False), encoding='utf8')
    maint_result = run(root, sys.executable, '-B', R12_INSTALL, 'apply', str(requested_patch))
    maint_message = (maint_result.stdout + maint_result.stderr).strip()
    assert maint_result.returncode == 1 and '补丁不得改学习记录、运行账、冻结课表或构造源' in maint_message, maint_message
    assert digest(root / CONFIG) == original[CONFIG]
    day = extend_data(root)
    admission_view = classroom.inspect_current()
    assert not admission_view['allowed'], admission_view
    extra = [reason for reason in admission_view['reasons'] if reason not in source_before['reasons']]
    assert admission_view['studentFactsWritten'] == 0 and admission_view['readOnly']
    assert any('不能新增天数' in s for s in extra)
    assert any('真实顺序未完整覆盖30日' in s for s in extra)
    assert any('费用日账未完整覆盖30日' in s for s in extra)
    assert not classroom.recovery.day_number(day)
    assert installer.forbidden(CONFIG, set()) and installer.forbidden(CLASS, set())
    try:
        # 原入口在准入检查即拒绝。没有提供或模拟真实开课口令、计时或平台身份。
        classroom.commit_trusted_recovery('clock-next-day', original[RUNTIME], next_day=day)
    except ValueError as exc:
        outcome = str(exc)
        assert '当前真实课堂尚未准入' in outcome and '不能新增天数' in outcome, outcome
    else:
        raise AssertionError('实际可信入口不应接受未批准的新增日')
    assert digest(root / RUNTIME) == original[RUNTIME]
    assert digest(root / GATE) == original[GATE] and digest(root / ADMISSION) == original[ADMISSION]
    assert digest(SOURCE / RUNTIME) == original[RUNTIME]
    viewed_rt = json_read(root / RUNTIME)
    print(json.dumps({
        '来源': str(SOURCE),
        '原字节SHA256': original,
        '新增条目及节': rules_test,
        '顺延原入口': {
            '现行实际课程日': viewed_rt['day'],
            '现行准入': source_before,
            '待测配置日号': day,
            '未获支持的新增日准入': {'allowed': admission_view['allowed'], '新增拒绝原因': extra,
                              'readOnly': admission_view['readOnly'], 'studentFactsWritten': admission_view['studentFactsWritten']},
            '原换日入口': "课堂准入核验R5.commit_trusted_recovery('clock-next-day', next_day=31)",
            '原换日入口实际结果': outcome,
            '时钟有效日号判断': classroom.recovery.day_number(day),
            'R12装入原入口拒绝课程表补丁': {'退出码': maint_result.returncode, '输出': maint_message},
            '一键改稿原禁止发布路径': [CONFIG, CLASS],
            '运行账SHA256未变': original[RUNTIME],
            '未调用真实或伪造宿主': True,
            '无真实远端': True,
        },
    }, ensure_ascii=False, indent=2))
