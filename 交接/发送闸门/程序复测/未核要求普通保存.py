"""A no-remote regression probe for the ordinary save guard."""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

source = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location('gate831_independent', source / '发送闸门.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
rules = gate.rules()


def entry(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        status = gate.main(list(args))
    return status, output.getvalue()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


with tempfile.TemporaryDirectory(prefix='831-普通保存隔离-') as temp:
    root = Path(temp)
    git = lambda *args: subprocess.run(['git', *args], cwd=root, check=True, capture_output=True).stdout
    git('init', '--quiet')
    git('config', 'user.name', '独立规则夹具')
    git('config', 'user.email', 'independent@example.invalid')
    assert not git('remote')
    gate.ROOT = root
    gate.G = root / '发送闸门'
    gate.ADD = gate.G / '追加'
    gate.SESS = gate.G / '会话'
    gate.PREP = gate.G / '备课'
    (root / gate.SYNC).write_text('独立夹具协作字节')
    write_json(root / gate.RUNTIME, {'day': 1})
    write_json(root / gate.FIGURES, {'items': []})
    rules['协作同步SHA256'] = gate.sha_file(root / gate.SYNC)
    gate.rules = lambda: rules
    gate.current_items = lambda *args, **kwargs: []
    gate.confirmations = lambda: {}
    gate.mapping_problems = lambda: []
    gate.backtrace_problems = lambda: []
    gate.remote_session = lambda _sess, **kwargs:(None,None,[])
    gate.registry = lambda: {'activities': []}
    gate.check_width = lambda *args: ([], [])
    gate.economics_local = lambda *args: {'失败': []}
    gate.save_session({'day': 1, 'side': 'GPT', 'state': 'open', 'segments': [{}], 'releases': []})
    observed = []
    signed = {}

    def host(_side, operation, payload, field='verified'):
        observed.append(operation)
        if operation == 'verify-user-requirement' and payload['words'] == '以后事务不要说稍等':
            return {'userMessageId': '演练中存在的唯一原话', 'original': payload['words'],
                    'observedAt': '2026-11-22T10:00:00+08:00',
                    'boundScopeSHA256': gate.evidence.digest(payload['scope'])}
        if operation == 'register-requirement-event' and payload['宿主原话号'] == '演练中存在的唯一原话':
            tag = '仓外唯一真实登记'
            signed[tag] = gate.evidence.digest(payload)
            return {'eventId': tag, 'boundPayloadSHA256': signed[tag]}
        if operation == 'read-requirement-event':
            digest = gate.evidence.digest(payload['event'])
            tag = payload['eventId']
            if digest == signed.get(tag):
                return {'readOnly': True, 'eventId': tag, 'boundPayloadSHA256': digest}
        raise gate.GateError('隔离证据库找不到这份原话')

    gate.native_ok = host
    rc, output = entry('新要求', '以后事务不要说稍等', '--类型', '事务', '--禁用', '稍等')
    assert rc == 0, output
    original, = gate.append_requirements()
    file_path = gate.ADD / '课中新要求.json'
    planned = gate.rel(file_path)
    original_open, original_output = entry('对账', '--文件', planned)
    assert original_open == 0, original_output
    git('add', '.')
    git('commit', '-qm', '已核真实测试要求基线')
    forged = dict(original, id=original['id'][:-3] + '002', 原话='未向学生端取得的要求',
                  禁用=[], 必含=['稍等'], 取代=original['id'], 宿主原话号='演练证据库无此消息',
                  前缀SHA256=gate.evidence.digest([original]),
                  冲突处置={original['id']: '以新要求为准：仅隔离负例'})
    before_codes = {row['code'] for row in gate.body_checks('稍等。', '事务', 1, rules, {}, None)[0]}
    write_json(file_path, {'items': [original, forged]})
    try:
        gate.body_checks('稍等。', '事务', 1, rules, {}, None)
    except gate.GateError as exc:
        guard = str(exc)
    else:
        guard = None
    rc, output = entry('对账', '--文件', planned)
    assert rc == 1 and '隔离证据库找不到这份原话' in output and guard == '隔离证据库找不到这份原话', (rc, output, guard)
    print(json.dumps({'新要求正规入口通过': original_open == 0, '原要求F22实际拦截': 'F22' in before_codes,
                      '语义检查拒绝只追加的无原话行': guard,
                      '伪造行前缀匹配且复用原事件号的普通对账返回': rc, '对账输出': output.strip(),
                      '宿主请求种类': observed, '远端': 0}, ensure_ascii=False, indent=2))
