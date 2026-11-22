#!/usr/bin/env python3
"""Rehearse the 831 PNG tool front batch without adopting it."""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

BASELINE = '944a50075cacb8e8ffe7579d79c5c4744791c049'
HANDOFF = 'a2bba490c724023854ccebe1cdbfc41567263b9c'
R12 = '方案/系统维护/20261112-第12轮方法主干/工具/R12装入.py'
CONTINUITY = '方案/课堂执行/核验R12当前接续.py'
OLD_RUNNER = '方案/系统维护/20261114-第13轮提分/工具/一键改稿.py'
RUNNER = '方案/系统维护/20261121-发送闸门/隔离维护工具前批/学生显示附件/一键改稿.py'
RUNTIME = '方案/课堂执行/正式课堂运行证据R5.json'
RUNTIME_SHA = '045a23d59195208404f9e12fd1ed2932444f1ba111df67e3dfa9b34c15156529'
PROTECTED = (RUNTIME, '方案/课堂执行/课堂准入核验R5.py',
             '方案/课堂执行/R5当前升级准入.json', '831-base-manifest.json', R12, OLD_RUNNER)
IMAGE_SOURCES = (
    '资料/教学备课/R12学生显示/第一周其余原问核后完整框架.json',
    '资料/教学备课/R5完整复验/既有主课与补桥逐段投影.json',
)
PNG_INPUT = '学生显示PNGs.json'
PINNED_INPUTS = ('84b9d2f210fa4a200da6f1753c14b500ddc40a4ab5c2e5f03dfe975177427bad',
                 '6eb4dcb2ebcb0826363c4c906eb4ae8ea5fec36a9cfa64e6e8642746f0dd37d5',
                 '034b00256f9995ac631ef3a205632bb0e3d173d8c3931ca404028666c6914048')
ENV = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='file')
for setting in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR',
                'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES'):
    ENV.pop(setting, None)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def run(root, label, args):
    proc = subprocess.run(args, cwd=root, env=ENV, capture_output=True)
    require(proc.returncode == 0, f'{label}退出码 {proc.returncode}')
    return proc.stdout


def git(root, *args):
    return run(root, 'Git ' + args[0], ['git', '--no-optional-locks', *args])


def python(root, label, *args):
    return run(root, label, [sys.executable, '-I', '-B', *map(str, args)])


def blob(root, commit, path):
    return git(root, 'show', f'{commit}:{path}')


def module(file_path, name):
    spec = importlib.util.spec_from_file_location(name, file_path)
    imported = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imported)
    return imported


def fingerprint(root):
    return {path: sha((root / path).read_bytes()) for path in PROTECTED}


def parts(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(value)


def dimensions(raw):
    require(raw.startswith(b'\x89PNG\r\n\x1a\n'), 'PNG 文件头无效')
    pos, header, data = 8, None, []
    while pos < len(raw):
        count, kind = struct.unpack_from('>I4s', raw, pos)
        content = raw[pos + 8:pos + 8 + count]
        crc, = struct.unpack_from('>I', raw, pos + 8 + count)
        require(zlib.crc32(kind + content) == crc, 'PNG 数据块校验不符')
        pos += count + 12
        if kind == b'IHDR':
            header = struct.unpack('>IIBBBBB', content)
        elif kind == b'IDAT':
            data.append(content)
        elif kind == b'IEND':
            break
    require(header is not None and pos == len(raw) and kind == b'IEND', 'PNG 文件不完整')
    width, height, bits, color, compression, filter_type, interlace = header
    require(bits == 8 and color in (0, 2, 3, 4, 6) and not any((compression, filter_type, interlace)),
            'PNG 格式与交接原图不符')
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    line_length = width * channels + 1
    decompressed = zlib.decompress(b''.join(data))
    require(len(decompressed) == height * line_length
            and all(value <= 4 for value in decompressed[::line_length]), 'PNG 解压后的扫描行不符')
    return [width, height]


def prepare_images(candidate, revision, runner, lab):
    originals, transport = {}, {}
    stage = lab / '图像复验'
    for path in (runner.REGISTRY, runner.DISPLAY_CATALOG, *IMAGE_SOURCES):
        parts(stage, path, blob(candidate, revision, path))
    for target, (_, expected) in runner.DISPLAY_TARGETS.items():
        raw = blob(candidate, revision, target)
        require(sha(raw) == expected, '交接图件和入口绑定 SHA256 不符')
        originals[target] = raw
        transport[target] = {'sha256': expected, 'base64': base64.b64encode(raw).decode('ascii')}
        (stage / target).parent.mkdir(parents=True, exist_ok=True)
    png_input = json_bytes({'items': transport})
    parts(stage, PNG_INPUT, png_input)
    bundle = {'studentDisplayPNGs': {'file': PNG_INPUT}, 'publishPaths': list(originals),
              'preconditions': {target: None for target in originals}}
    readback = runner.stage_display_images(stage, bundle)
    summary = []
    for target, original in originals.items():
        current = (stage / target).read_bytes()
        require(current == original and readback[target] == sha(current), 'PNG 输出原字节读回不符')
        summary.append({'bytes': len(current), 'sha256': readback[target], '像素': dimensions(current)})
    return png_input, next(iter(originals.values())), summary


def rehearse(args, out, lab):
    baseline = args.基准库.resolve(strict=True)
    candidate = args.候选库.resolve(strict=True)
    base_rev = git(baseline, 'rev-parse', '--verify', args.基准修订 + '^{commit}').decode().strip()
    rev = git(candidate, 'rev-parse', '--verify', args.候选修订 + '^{commit}').decode().strip()
    root = lab / '检出'
    root.mkdir()
    git(root, 'init', '--quiet')
    git(root, 'fetch', '--no-tags', '--', str(baseline), base_rev)
    git(root, 'checkout', '--quiet', '--detach', 'FETCH_HEAD')
    require(not git(root, 'remote') and not (root / '.git/831-teaching-session').exists(),
            '临时检出意外有远端或授课凭据')
    protected_before = fingerprint(root)
    require(protected_before[RUNTIME] == RUNTIME_SHA, '正式运行账 SHA256 与交接基线不同')

    with contextlib.chdir(root):
        r12 = module(root / R12, 'r12_original')
        admission, before = r12.replay(r12.load_gate_module())
    require(admission['allowed'] is True and admission['readOnly'] is True
            and admission['studentFactsWritten'] == 0, '原基线未通过只读准入')
    require(len(before) == 3546 and all(not any(value.startswith('EXC:') for value in row) for row in before.values()),
            '原准入回放不是无异常的 3546 条')
    baseline_data = json_bytes({'baseCommit': base_rev, 'results': before})
    (lab / '改前回放.json').write_bytes(baseline_data)

    runner_raw = blob(candidate, rev, RUNNER)
    (lab / 'PNG工具.py').write_bytes(runner_raw)
    runner = module(lab / 'PNG工具.py', 'png_original')
    patch = json_bytes({'ops': [{'file': RUNNER, 'op': 'write', 'content': runner_raw.decode('utf-8')}]})
    png_input, raw, images = prepare_images(candidate, rev, runner, lab)
    recorded = (sha(runner_raw), sha(patch), sha(png_input))
    if rev == HANDOFF:
        require(recorded == PINNED_INPUTS, '可审输入与已复验 SHA256 不一致')

    old_probe = '程序兼容性试验.png'
    (lab / '旧入口探针.json').write_bytes(json_bytes({'ops': [
        {'file': old_probe, 'op': 'write', 'content': raw.decode('latin1')},
    ]}))
    python(root, '原入口 PNG 对照', R12, 'apply', lab / '旧入口探针.json')
    old_output = (root / old_probe).read_bytes()
    (root / old_probe).unlink()
    require(old_output != raw and old_output == raw.decode('latin1').encode(), '原入口差异未复现')

    (lab / '程序前批补丁.json').write_bytes(patch)
    applied = json.loads(python(root, '原入口程序前批 apply', R12, 'apply', lab / '程序前批补丁.json'))
    require(applied == {'applied': 1, 'files': [RUNNER], 'rewrites': 0}, '程序前批有额外补丁路径')
    rebound = json.loads(python(root, '原入口程序前批 rebind', R12, 'rebind'))
    require(not rebound['updates'], '纯程序前批发生意外引用变动')
    require(git(root, 'status', '--porcelain', '-z', '--untracked-files=all') == ('?? ' + RUNNER + '\0').encode()
            and sha((root / RUNNER).read_bytes()) == recorded[0], '程序前批包含其他路径或代码字节不符')
    with contextlib.chdir(root):
        pending = module(root / RUNNER, 'pending_png_tool')
    try:
        pending.require_installed_display_runner(root, {'publishPaths': []})
    except (ValueError, subprocess.CalledProcessError):
        pass
    else:
        raise RuntimeError('旧基线以外的程序入口不应有装入权')

    python(root, '原入口逐条比对', R12, 'verify', lab / '原核验.json', lab / '改前回放.json')
    checks = json.loads((lab / '原核验.json').read_bytes())['checks']
    replay = checks['全部材料准入回放']
    require(all(row['passed'] is True for row in checks.values())
            and replay['requests'] == 3546 and replay['differences'] == {}
            and not any(replay[name] for name in ('lostAllowed', 'exceptions', 'removedRequests')),
            '程序前批预演未通过严格原核验')
    continuity = json.loads(python(root, 'R12 接续核验', CONTINUITY))
    require(continuity['passed'] is True and all(assertion['passed'] is True for assertion in continuity['checks']),
            'R12 接续核验未通过')
    require(fingerprint(root) == protected_before, '运行账、原核验器或基线发生变化')
    if args.导出可审输入:
        (out / '程序前批补丁.json').write_bytes(patch)
        (out / PNG_INPUT).write_bytes(png_input)
        (out / '改前全量准入回放.json').write_bytes(baseline_data)
    return {
        '范围': '程序前批纯代码预演和原图字节组件复测，正式装入待授权与非作者审查',
        '基准提交': base_rev,
        '候选提交': rev,
        '程序前批新增程序数': 1,
        '引用重绑数': len(rebound['updates']),
        '本地准入回放数': replay['requests'],
        '逐条差异数': len(replay['differences']),
        '原核验通过项数': len(checks),
        '接续核验通过项数': len(continuity['checks']),
        '课账SHA256': protected_before[RUNTIME],
        '旧入口直接写图字节数': {'预期': len(raw), '实际': len(old_output)},
        '逐字节读回和解码图件': images,
        '未封签工具被拒': True,
        '未复制授课凭据': True,
        '远端写入数': 0,
        '输入SHA256': {**dict(zip(('程序', '程序前批补丁', 'PNG载荷'), recorded, strict=True)),
                       '原始改前回放': sha(baseline_data)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('基准库', '候选库', '输出'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--基准修订', default=BASELINE)
    parser.add_argument('--候选修订', default=HANDOFF)
    parser.add_argument('--导出可审输入', action='store_true', help='另存本地程序补丁、PNG 原字节载荷和实际全量原始回放')
    args = parser.parse_args()
    out = args.输出.resolve()
    for repo in (args.基准库.resolve(), args.候选库.resolve()):
        require(not out.is_relative_to(repo), '输出路径须在输入仓库外')
    with tempfile.TemporaryDirectory(prefix='831-protected-front-batch-') as temp:
        out.mkdir()
        summary = rehearse(args, out, Path(temp))
    payload = json_bytes(summary)
    (out / '脱敏实测摘要.json').write_bytes(payload)
    sys.stdout.buffer.write(payload)


if __name__ == '__main__':
    main()
