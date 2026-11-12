"""把本次（相对 git HEAD）改动的文件逐个记入 R12装入记录.json（追加一段）。用法：python3 -I -B 本文件 段名 "说明" 补丁1.json [补丁2.json ...]"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path.cwd()
OUT = ROOT / '方案/系统维护/20261112-第12轮方法主干/R12装入记录.json'
name, note, *patches = sys.argv[1:]
head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
st = subprocess.run(['git', 'status', '--porcelain', '-z', '--untracked-files=all'], cwd=ROOT, capture_output=True, check=True).stdout.decode().split('\0')
files = {}
for item in st:
    if len(item) < 4:
        continue
    rel = item[3:]
    if rel.endswith('.runtime-lock-v2') or rel in (OUT.relative_to(ROOT).as_posix(), '方案/课堂执行/R5当前升级准入.json', '831-base-manifest.json', '手机删除记录.json'):
        continue
    p = ROOT / rel
    old = subprocess.run(['git', 'show', 'HEAD:' + rel], cwd=ROOT, capture_output=True)
    files[rel] = {'before': ({'bytes': len(old.stdout), 'sha256': hashlib.sha256(old.stdout).hexdigest()} if old.returncode == 0 else None),
                  'after': ({'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} if p.is_file() else None)}
doc = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {
    'format': '831-R12-install-record-v1', 'meaning': '第12轮逐段装入的实际文件字节前后对照；每段相对上一保存提交（git HEAD）。准入清单、手机基线清单和删除记录在每段最后整体重算，其最终字节以该段提交为准，不列入此表。', 'stages': []}
doc['stages'].append({'stage': name, 'note': note, 'baseCommit': head,
                      'at': datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
                      'patches': patches, 'files': files})
OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'stage': name, 'files': len(files)}, ensure_ascii=False))
