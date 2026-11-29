"""无参数逐件核验。指定两个目的目录时，补齐相同版本的候选与仓外证据。"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--施工检出', type=Path)
parser.add_argument('--仓外证据', type=Path)
args = parser.parse_args()
if bool(args.施工检出) != bool(args.仓外证据):
    parser.error('恢复须同时指定施工检出和仓外证据，单独核对无需参数')
manifest = json.loads((here/'工件清单.json').read_bytes())
archive = here/'施工现场.zip'
if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest['压缩包SHA256']:
    raise SystemExit('压缩包与清单不符')
destinations = {}
if args.施工检出:
    if not (args.施工检出/'.git').exists():
        raise SystemExit('施工检出需指向指定的 Git 检出')
    repo, scratch = args.施工检出.resolve(), args.仓外证据.resolve()
    if scratch.is_relative_to(repo) or repo.is_relative_to(scratch):
        raise SystemExit('仓外证据和施工检出须为互不包含的目录')
    destinations = {'施工检出': repo, '仓外证据': scratch}
with ZipFile(archive) as z:
    names = z.namelist()
    expected = manifest['逐件SHA256']
    if len(names) != len(set(names)) or set(names) != set(expected):
        raise SystemExit('压缩包目录与清单不符')
    pending = []
    for name in sorted(names):
        parts = PurePosixPath(name).parts
        if len(parts) < 2 or parts[0] not in ('施工检出','仓外证据') or '..' in parts:
            raise SystemExit('包内路径不合法：'+name)
        if parts[0]=='施工检出' and parts[1:4]!=('交接','Claude施工','返工'):
            raise SystemExit('施工恢复路径越界：'+name)
        if hashlib.sha256(z.read(name)).hexdigest() != expected[name]:
            raise SystemExit('工件散列不同：'+name)
        if not destinations:
            continue
        base = destinations[parts[0]]
        path = base.joinpath(*parts[1:])
        if path.is_symlink() or path.resolve() != path or not path.resolve().is_relative_to(base):
            raise SystemExit('目标路径含符号链接：'+str(path))
        if path.exists():
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected[name]:
                raise SystemExit('已有文件与交接版不同，请保留现场并换干净目的地：'+str(path))
        else:
            pending.append((name,path))
    for name,path in pending:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as dest:
            dest.write(z.read(name))
print(f'逐件核对 {len(names)} 个文件，新增恢复 {len(pending)} 个文件。')
