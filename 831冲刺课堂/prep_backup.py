"""不可覆盖的教师资产镜像。恢复必须进入独立新目录，保留原证据。"""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from storage import binding,machine_home


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def mirror(source, dest):
    source,dest=Path(source).resolve(),Path(dest).resolve()
    if dest==source or dest.is_relative_to(source) or source.is_relative_to(dest):
        raise ValueError("源与镜像目录须独立")
    count=0
    for file in source.rglob("*"):
        if (not file.is_file() or file.is_symlink() or file.name.startswith("tmp")
                or file.name=="closed" or "locks" in file.relative_to(source).parts):
            continue
        if not file.resolve().is_relative_to(source):
            raise ValueError("手稿来源越出绑定目录")
        target=dest/file.relative_to(source)
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.resolve().is_relative_to(dest):
            raise ValueError("镜像目标越出绑定目录")
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as temp:
                pending=Path(temp.name)
                with file.open("rb") as raw:
                    shutil.copyfileobj(raw,temp)
                temp.flush()
                os.fsync(temp.fileno())
            try:
                try:
                    os.link(pending,target)
                except FileExistsError:
                    pass
            finally:
                pending.unlink(missing_ok=True)
        if sha(file)!=sha(target):
            raise ValueError("教师证据出现同名异文，已保留两处文件："+file.name)
        count+=1
    return count


def backup():
    dest=Path(binding()["backupRoot"])/"教师资产"
    return {name:mirror(machine_home()/name,dest/name) for name in ("教师审查","有效学习480/待发正文")}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--restore-new",type=Path)
    args=p.parse_args()
    if args.restore_new is None:
        print(json.dumps(backup(),ensure_ascii=False))
    else:
        source=Path(binding()["backupRoot"])/"教师资产"
        if not source.is_dir():
            raise ValueError("未找到教师资产镜像")
        args.restore_new.mkdir(parents=True,exist_ok=False)
        print(mirror(source,args.restore_new))
