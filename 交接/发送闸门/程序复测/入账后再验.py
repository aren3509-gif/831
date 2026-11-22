"""仅 /tmp、本地 Git。准入开场与投递前文件变动的程序复测。"""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

from 仓外占用时钟 import candidate_clock, test_clock_receipt

sys.dont_write_bytecode = True
for key in list(os.environ):
    if key.startswith('GIT_'):
        del os.environ[key]
os.environ.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_ALLOW_PROTOCOL='file')
candidate = Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location('helpers', Path(__file__).with_name('受控投递.py'))
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)


def fixture(root, reg, attachments=False):
    sender, bare = root / 'sender', root / 'origin.git'
    helpers.git(root, 'init', '--bare', str(bare))
    helpers.git(root, 'init', '--initial-branch=main', str(sender))
    helpers.git(sender, 'config', 'user.name', '831 Local Admission Review')
    helpers.git(sender, 'config', 'user.email', 'admission-review@example.invalid')
    for item in (*helpers.FILES, '发送闸门/规则.json'):
        helpers.put(sender, item, (candidate / item).read_bytes())
    g = helpers.read_native_module(sender / '发送闸门.py', 'gate_review')
    sha = g.sha_bytes
    runtime = candidate_clock(candidate, 1, 1, currentStageId='TEST-ADMISSION')
    helpers.put(sender, g.RUNTIME, helpers.dumps(runtime))
    helpers.put(sender, g.REGISTRY, helpers.dumps(reg))
    helpers.put(sender, g.ADMISSION_FILE, helpers.dumps(dict(approvedSourceHashes={g.REGISTRY:g.sha_file(sender/g.REGISTRY)})))
    helpers.put(sender, g.FIGURES, helpers.dumps({}))
    token = 'local-fixture-only'
    helpers.put(sender, '授课权.json', helpers.dumps(dict(holder='GPT', sessionHash=sha(token.encode()))))
    draft = '发送闸门/备课/第01天/001-开场.md'
    helpers.put(sender, draft, (candidate / draft).read_bytes())
    source = g.OPENING.format(1)
    helpers.put(sender, source, (candidate / source).read_bytes())
    if attachments:
        helpers.put(sender, 'images/a.png', helpers.png(64, 36, (43, 103, 151)))
    helpers.git(sender, 'add', '.')
    helpers.git(sender, 'commit', '-m', 'Local admission fixture')
    helpers.git(sender, 'remote', 'add', 'origin', str(bare))
    helpers.put(sender, '.git/831-teaching-session', token.encode())
    return g, sender, source, draft


def race(kind, when):
    with tempfile.TemporaryDirectory(prefix='831-admission-race-') as name:
        g, sender, _, _ = fixture(Path(name), dict(activities=[], materials=[]), attachments=True)
        e = g.evidence
        ledger = e.Ledger(sender)
        body = '带测试图。\n\n![本地图](images/a.png)'
        attachments = g.attachment_manifest(body)
        files = (g.RUNTIME, g.REGISTRY, g.ADMISSION_FILE, g.FIGURES, 'images/a.png')
        binding = dict(files={n:g.sha_file(sender / n) for n in files}, bodySHA256=g.sha_text(body),
                       attachments=attachments, rulesVersion='TEST')
        initial = dict(day=1, side='GPT', state='open', segments=[{'test': 1}], releases=[])
        g.save_session(initial)
        phases = []
        orig = getattr(e.Ledger, 'append')
        changed = dict(runtime=g.RUNTIME, attachment='images/a.png')[kind]
        test_draft = 'tmp-testing.md'
        helpers.put(sender, test_draft, body.encode())

        def mutate():
            target = sender / changed
            if kind == 'runtime':
                new = g.runtime()
                new['currentStageId'] = 'TEST-ADVANCED-OTHER-STAGE'
                target.write_bytes(helpers.dumps(new))
            else:
                target.write_bytes(helpers.png(64, 36, (210, 80, 29)))
            phases.append('local fixture writes '+changed)

        def adapter(side, operation, payload, field='verified'):
            phases.append(operation)
            if operation == 'reserve-release':
                if when == 'reserve':
                    mutate()
                return dict(reservationId='LOCAL-FIXTURE', payloadSHA256=e.digest(payload['wire']),
                            noUnapprovedEvents=True, studentContextVerified=True, previousImagesVerified=True,
                            currentStageVerified=True, clockVerified=True, requirementsVerified=True, **test_clock_receipt(payload))
            if operation == 'deliver-release':
                assert when == 'append'
                assert g.sha_file(sender / changed) != binding['files'][changed]
                return dict(delivered=True, payloadSHA256=e.digest(payload['wire']), messageId='LOCAL-FIXTURE',
                            noUnapprovedEvents=True, displayedAttachments=attachments, **test_clock_receipt(payload, delivery=True))
            raise AssertionError(operation)

        def instrumented_append(this, event, expected):
            phases.append('enter real local Git append')
            if when == 'append':
                runtime_lock=real.class_gate().recovery
                try: handle=runtime_lock.acquire_process_runtime_lock(sender/g.RUNTIME)
                except (BlockingIOError,OSError): phases.append('canonical runtime lock held')
                else:
                    runtime_lock.release_process_runtime_lock(handle)
                    raise AssertionError('未持原运行锁')
                mutate()
            return orig(this, event, expected)

        real = helpers.read_native_module(candidate / '发送闸门.py', 'gate_lock_provider')
        with patch.multiple(g, class_gate=real.class_gate, native_ok=adapter, verify_capability=lambda side: None, backtrace_problems=lambda: [],
                            receipt_now=lambda: {}, record_version=lambda: 'TEST', rules_version=lambda: 'TEST'):
            with patch.object(e.Ledger, 'append', instrumented_append):
                g.verify_release_projection(binding, body, attachments)
                try:
                    g.do_release(initial, '讲解', 'TEST-ADMISSION', body, test_draft, g.sha_text(body),
                                 '材料 TEST｜字段 1-1', [], {}, {'准入取文': binding})
                except g.GateError as exc:
                    reason = str(exc)
                else:
                    raise AssertionError('未拦')
            with contextlib.suppress(g.GateError):
                g.verify_release_projection(binding, body, attachments)
                raise AssertionError('修改后的摘要尚未被发现')
        head, rows = ledger.read()
        assert len(rows) == (1 if when == 'append' else 0)
        assert 'deliver-release' not in phases
        if when=='append': assert '已入日志' in reason and (ledger.git_dir/'831-gate-pending.json').is_file()
        return dict(changed=changed, phases=phases, rejection=reason, localRemoteHead=head, remoteEvents=len(rows))


if __name__ == '__main__':
    print(json.dumps(dict(scope='仅隔离Git，无原生送达，保留已入账事实，变更后未调用测试替身的 deliver-release',
                          candidateSHA256=helpers.sha((candidate / '发送闸门.py').read_bytes()),
                          positivesPreserveState=[race('runtime','reserve'), race('attachment','reserve')],
                          changesBlockedBeforeDelivery=[race('runtime','append'),race('attachment','append')]),
                     ensure_ascii=False, indent=2))
