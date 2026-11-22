"""临时仓外 Git 和 SQLite 验收用的基础函数。"""

import hashlib, importlib.util, json, os, struct, subprocess, zlib

from pathlib import Path

from 仓外占用时钟 import candidate_clock

for key in list(os.environ):
    if key.startswith('GIT_'):
        del os.environ[key]
os.environ.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null', GIT_ALLOW_PROTOCOL='file')

FILES = ('发送闸门.py', '发送闸门/放行证据.py', '发送闸门/历史纠正.py',
         '发送闸门/经济学核验.py', '方案/课堂执行/第1天原稿补核答可信接线.py')

def read_native_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def git(root, *args):
    cp = subprocess.run(['git', *args], cwd=root, capture_output=True, check=True)
    return cp.stdout.decode().strip()

def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path

def png(width, height, rgb):
    def chunk(kind, data):
        payload = kind + data
        return struct.pack('>I', len(data)) + payload + struct.pack('>I', zlib.crc32(payload))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    pixels = (b'\x00' + bytes(rgb) * width) * height
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')

def fixture(candidate, root, reg, attachments=False):
    sender, bare = root / 'sender', root / 'origin.git'
    git(root, 'init', '--bare', str(bare))
    git(root, 'init', '--initial-branch=main', str(sender))
    git(sender, 'config', 'user.name', '831 Local Admission Review')
    git(sender, 'config', 'user.email', 'admission-review@example.invalid')
    layout = tuple(str(path.relative_to(candidate)) for glob in ('发送闸门/完整正文排版.py', '发送闸门/katex.json')
                   for path in candidate.glob(glob))
    for item in (*FILES, *layout, '发送闸门/规则.json'):
        put(sender, item, (candidate / item).read_bytes())
    g = read_native_module(sender / '发送闸门.py', 'gate_review')
    sha = g.sha_bytes
    runtime = candidate_clock(candidate, 1, 1, currentStageId='TEST-ADMISSION')
    put(sender, g.RUNTIME, dumps(runtime))
    put(sender, g.REGISTRY, dumps(reg))
    put(sender, g.FIGURES, dumps({}))
    token = 'local-fixture-only'
    put(sender, '授课权.json', dumps(dict(holder='GPT', sessionHash=sha(token.encode()))))
    draft = '发送闸门/备课/第01天/001-开场.md'
    put(sender, draft, (candidate / draft).read_bytes())
    source = g.OPENING.format(1)
    put(sender, source, (candidate / source).read_bytes())
    if attachments:
        put(sender, 'images/a.png', png(64, 36, (43, 103, 151)))
    approved = {key:g.sha_file(sender / key) for key in (g.REGISTRY,g.FIGURES,source)}
    put(sender, g.ADMISSION_FILE, dumps(dict(fullAdmission=True, approvedSourceHashes=approved)))
    for key in ('当前版本.json','方案/30天任务配置.json','系统状态.json'):
        put(sender,key,(candidate/key).read_bytes())
    git(sender, 'add', '.')
    git(sender, 'commit', '-m', 'Local admission fixture')
    git(sender, 'remote', 'add', 'origin', str(bare))
    put(sender, '.git/831-teaching-session', token.encode())
    return g, sender, source, draft
