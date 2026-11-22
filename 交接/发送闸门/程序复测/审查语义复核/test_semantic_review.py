"""Offline command-argument, integration, binding, and cache tests; no native attestation."""
from concurrent.futures import ThreadPoolExecutor
import copy
import importlib.util
from pathlib import Path
import json
import shutil
import sys
import tempfile
from unittest.mock import patch

from semantic_review import IsolatedProvider, SemanticError, SemanticVerifier

HERE = Path(__file__).resolve().parent
CANDIDATE = Path(sys.argv[1]).resolve()
passed = {}


def check(name, value):
    assert value, name
    passed[name] = True


def load_gate(root):
    for item in (
        '发送闸门/历史纠正.py', '发送闸门/经济学核验.py',
        '方案/课堂执行/第1天原稿补核答可信接线.py',
        *(str(path.relative_to(CANDIDATE)) for path in CANDIDATE.glob('发送闸门/完整正文排版.py')),
    ):
        target = root / item
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CANDIDATE / item, target)
    for name in ['发送闸门.py','发送闸门/放行证据.py']:
        shutil.copyfile(CANDIDATE / name, root / name)
    spec = importlib.util.spec_from_file_location('semantic_gate_test', root / '发送闸门.py')
    gate = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gate
    spec.loader.exec_module(gate)
    return gate


with tempfile.TemporaryDirectory(prefix='831-semantic-replay-') as tmp:
    root = Path(tmp)
    private = root / 'trusted'
    private.mkdir(mode=0o700)
    gate = load_gate(root)
    evidence = gate.evidence
    db = private / 'semantic.sqlite'
    stage = private / 'gold.json'
    starts = private / 'starts'
    runner = private / 'fake-codex'
    # Fixed externally adjudicated fixture responses. The fake runner makes no
    # assertion about whether a real model would produce the same judgments.
    runner.write_text('''#!{python}
import json, pathlib, sys
from uuid import uuid4
argv=sys.argv[1:]
assert argv[:3]==['-a','never','exec'] and argv[-1]=='-'
assert '--output-schema' in argv and '--ephemeral' in argv
request=sys.stdin.buffer.read().splitlines()[-1]
profile=json.loads(pathlib.Path({stage!r}).read_text())
assert set(profile['checks'][0])=={{'id','status','reason'}}
assert len(json.loads(request)['units'])==2
(pathlib.Path({starts!r})).open('a').write('one run\\n')
out=pathlib.Path(argv[argv.index('--output-last-message')+1])
out.write_text(json.dumps(profile))
print(json.dumps(dict(type='thread.started',thread_id=str(uuid4()))))
print(json.dumps(dict(type='turn.completed')))
'''.format(python=sys.executable, stage=str(stage), starts=str(starts)))
    runner.chmod(0o700)
    provider = IsolatedProvider('GPT', '独立语义服务身份', (
        sys.executable, '-B', str(HERE / 'semantic_review.py'), '--codex', str(runner),
        '--model', '试验模型', '--effort', 'medium', '--principal', '独立语义服务身份',
        '--workspace', str(private),
    ), deployment='本地命令执行试具')
    service = SemanticVerifier({'GPT': provider}, db)
    pool = [
        dict(id='B' + str(n), 片段='这段测试内容漏掉一项。', 坏=True, 锚点长度=4,
             锚点指纹=gate.sha_text('漏掉一项'), 针对条文='S01')
        for n in range(20)
    ] + [dict(id='G' + str(n), 片段='这份测试条件齐全。', 坏=False) for n in range(4)]
    gate.save_json(gate.ADD / '考核池.json', {'items': pool})
    cap = '付款封顶为十枚代币'
    feasible = '超过即无法成交。'
    shared = cap + '，' + feasible
    irrelevant = '接下来核对交卷后的展示顺序。'
    questions = [{'id': '额度', '问题': '购买上限具体是多少？', '锚节': '全文', '可不适用': False},
                 {'id': '可行', '问题': '超过预算的人能否完成购买？', '锚节': '全文', '可不适用': False}]
    body = shared + irrelevant
    draft_sha = gate.sha_text('试验稿' + body)
    pick, count = gate.canary_pick(draft_sha, 1)
    selected = [next(row for row in pool if row['id'] == label) for label in pick]
    packet = dict(写稿人='测试作者', 草稿SHA256=draft_sha, 考核池长度=count, 考核池前缀SHA256=evidence.digest(pool),
                  正文=body, 逐项=questions, 逐处=[], 既有课堂观察={'同次口答': '测试中口头补答正确'}, 公共条文目录={'S01': {'名称': '补足条件'}},
                  考核=[dict(id=case['id'], 片段=case['片段']) for case in selected])
    old_report = dict(写稿人='测试作者', 审查者='测试审查者', 独立方式='独立会话', 审查端='GPT',
                      草稿SHA256=draft_sha, 考核池长度=count, 考核池前缀SHA256=evidence.digest(pool),
                      模型='测试模型', 强度='测试强度', 宿主审查号='原审查签发号',
                      结论='通过', 审查序号=1, 逐处={}, 逐项={
                          '额度': dict(判='过', 引用=cap), '可行': dict(判='过', 引用=feasible),
                      }, 考核={c['id']: (
                          dict(判='不过', 错处原文='漏掉一项', 违反条文=['S01'],
                               逐条说明={'S01': '漏掉一项导致条件不完整'})
                          if c['坏'] else dict(判='过')
                      ) for c in selected})
    path = root / '旧版答卷.json'
    attestation = dict(independent=True, blind=True, freshRun=True, challengeVerified=True,
                       runId='原运行号', reviewerPrincipal='原审查身份', authorPrincipals=['作者身份'],
                       delegatorPrincipal='原委托身份', challengeId='原挑战',
                       model='测试模型', effort='测试强度')
    allowed_hashes = set()
    requests = []

    def verify_original(side, request):
        if side != 'GPT' or request['reviewId'] != '原审查签发号' or request['packetSHA256'] != evidence.digest(packet) or request['reportSHA256'] not in allowed_hashes:
            raise evidence.EvidenceError('无法核回原审查')
        return attestation

    def host(side, operation, data):
        requests.append((side, operation, data))
        if operation == 'verify-review':
            return verify_original(side, data)
        assert operation == 'verify-review-semantics'
        return service.verify(side, data, verify_original)

    def signed(report):
        gate.save_json(path, report)
        allowed_hashes.add(evidence.digest(report))

    def response(first, second):
        stage.write_text(json.dumps({'checks': [
            dict(id='问题:额度', status=first, reason='十枚代币构成具体上限，措辞不限于预算。'),
            dict(id='问题:可行', status=second, reason=('超过无法成交直接回答可行性。'
                 if second == 'supported' else '交卷展示顺序无法证明是否可以买。')),
        ]}, ensure_ascii=False))

    with patch.object(evidence, 'host_request', host):
        signed(old_report)
        response('supported', 'supported')
        original_bytes = path.read_bytes()
        row, errors = gate.verify_review_file(path, old_report, packet, 'GPT')
        check('不同合法摘录可用同一完整原句的事实支持两个问题', bool(row) and not errors)
        check('兼容旧封存行字段与审单原字节', set(row) == {
            'file','sha256','principal','runId','challengeId','审查序号'} and path.read_bytes() == original_bytes)
        saved_request = requests[-1][2]
        check('冻结时的补答随原签包送入实际逐项请求并绑定裁决摘要',
              saved_request['case']['packetContext'] == {'既有课堂观察': packet['既有课堂观察']}
              and evidence.digest(saved_request['case']) == saved_request['caseSHA256'])
        identical = copy.deepcopy(old_report)
        identical['逐项']['额度']['引用'] = shared
        identical['逐项']['可行']['引用'] = shared
        signed(identical)
        result, refused = gate.verify_review_file(path, identical, packet, 'GPT')
        check('沿用旧规则拦截同一引文原样复用', result is None and '同一引用用于多项' in refused[0]['msg'])
        signed(old_report)
        check('同一签包和审单重复核回仅启动一次新运行',
              gate.verify_review_file(path, old_report, packet, 'GPT') == (row, [])
              and starts.read_text().count('one run') == 1)
        stale = copy.deepcopy(old_report)
        stale['逐项']['可行']['引用'] = irrelevant
        gate.save_json(path, stale)
        try:
            gate.verify_review_file(path, stale, packet, 'GPT')
        except evidence.EvidenceError:
            check('未签发的审单改字在原核签被拒', starts.read_text().count('one run') == 1)
        else:
            raise AssertionError('未签发审单错误通过')
        signed(stale)
        response('supported', 'unsupported')
        rejected, errors = gate.verify_review_file(path, stale, packet, 'GPT')
        check('完整的真实原句语义错配仍拒绝封存', rejected is None and '交卷展示顺序' in errors[0]['msg'])
        check('新审单摘要单独裁决并缓存', starts.read_text().count('one run') == 2)
        check('错配拒绝结果可核回且不会触发重复运行',
              gate.verify_review_file(path, stale, packet, 'GPT') == (None, errors)
              and starts.read_text().count('one run') == 2)

    provider_reply = service.verify('GPT', saved_request, verify_original)
    trusted_reply = dict(provider_reply, semanticOrigin='original-platform',
                         semanticRunId=attestation['runId'], semanticPrincipal=attestation['reviewerPrincipal'])
    no_backend = SemanticVerifier({}, db)
    pulled = no_backend.verify('GPT', saved_request, verify_original,
                               lambda side, ident: trusted_reply if ident == trusted_reply['identity'] else None)
    check('优先复用签发端读回的原独审逐项裁决，缺 CLI 时仍可核验旧原件',
          pulled == trusted_reply and starts.read_text().count('one run') == 2)
    wrong_prior = dict(trusted_reply, semanticOrigin='independent-platform')
    try:
        no_backend.verify('GPT', saved_request, verify_original, lambda side, ident: wrong_prior)
    except SemanticError:
        check('原审查运行不能冒充已核回的独立语义运行', True)
    else:
        raise AssertionError('原运行号错误通过')

    def observed_host(side, operation, data):
        if operation == 'verify-review':
            return verify_original(side, data)
        return no_backend.verify(side, data, verify_original, lambda _side, _identity: trusted_reply)

    with patch.object(evidence, 'host_request', observed_host):
        signed(old_report)
        check('闸门可接受原端实得同次独审语义裁决并保留旧封存行',
              gate.verify_review_file(path, old_report, packet, 'GPT') == (row, []))

    def mismatched_host(side, operation, data):
        proof = host(side, operation, data)
        if operation == 'verify-review-semantics':
            proof['identity']['reportSHA256'] = '错误答卷摘要'
        return proof

    with patch.object(evidence, 'host_request', mismatched_host):
        signed(old_report)
        rejected, errors = gate.verify_review_file(path, old_report, packet, 'GPT')
        check('真实句原证据与其他答卷的语义回执不能互用', rejected is None and errors[0]['code'] == 'F26')

    def legacy_host(side, operation, data):
        if operation == 'verify-review':
            return verify_original(side, data)
        assert operation == 'verify-review-semantics'
        raise evidence.EvidenceError('旧原端未提供逐项语义操作')

    with patch.object(evidence, 'host_request', legacy_host):
        rejected, errors = gate.verify_review_file(path, old_report, packet, 'GPT')
        check('无任何启用开关时也默认拒绝旧宿主仅有原签的情况',
              rejected is None and errors[0]['code'] == 'F26'
              and '未能从原审查端GPT核回逐项语义复核' in errors[0]['msg'])

    def malformed_host(side, operation, data):
        proof = host(side, operation, data)
        if operation == 'verify-review-semantics':
            proof['semanticPrincipal'] = ['格式不符']
        return proof

    with patch.object(evidence, 'host_request', malformed_host):
        rejected, errors = gate.verify_review_file(path, old_report, packet, 'GPT')
        check('不合格式的可信端语义回执按F26拒绝', rejected is None and errors[0]['code'] == 'F26')

    def fake_side_original(side, request):
        assert side == 'Claude'
        return attestation

    try:
        service.verify('Claude', saved_request, fake_side_original)
    except SemanticError:
        check('没有原端复核服务时不会降级到另一端', True)
    else:
        raise AssertionError('跨端降级错误通过')
    altered = copy.deepcopy(saved_request)
    altered['case']['body'] += '改'
    try:
        service.verify('GPT', altered, verify_original)
    except SemanticError:
        check('篡改语义上下文不能沿用摘要', True)
    else:
        raise AssertionError('语义上下文错配错误通过')
    signed(stale)
    parallel_request = copy.deepcopy(saved_request)
    parallel_request['review']['reportSHA256'] = evidence.digest(stale)
    parallel_request['case']['units'][1]['answer']['引用'] = irrelevant
    parallel_request['case']['body'] += '并发边界试验'
    parallel_request['caseSHA256'] = evidence.digest(parallel_request['case'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _: service.verify('GPT', parallel_request, verify_original), range(2)))
    check('同一份证据并发首次复核只启动一次', replies[0] == replies[1] and starts.read_text().count('one run') == 3)
    provider.principal = '原审查身份'
    try:
        service.verify('GPT', saved_request, verify_original)
    except SemanticError:
        check('原独审人不能充当独立语义审查人，即使有缓存', True)
    else:
        raise AssertionError('原审查人兼任错误通过')

print(json.dumps(dict(通过=len(passed), 断言=passed, 范围='真实程序和本地命令执行边界；固定裁决试具，没有线上模型、原生证明或真实课堂'),
                 ensure_ascii=False, indent=2))
