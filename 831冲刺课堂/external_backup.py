"""Create a separately verified recovery bundle on a genuinely different physical disk.

This teacher command refuses a same-disk target. Private classroom data stay
local. Each snapshot is a new directory with an immutable file manifest.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import tempfile

from classroom import HERE,locked_source_root,projected_source_root,stores
from journal import BJ
from gate2_live_audit import check_chain
from storage import machine_home
from teacher_pipeline import canon,digest,save


def physical_volumes():
    cmd=("Get-Partition | Where-Object DriveLetter | "
         "Select-Object DiskNumber,DriveLetter | ConvertTo-Json -Compress")
    rows=json.loads(subprocess.check_output(["powershell.exe","-NoProfile","-Command",cmd],encoding="utf8"))
    if isinstance(rows,dict):rows=[rows]
    return {r["DriveLetter"].upper():r["DiskNumber"] for r in rows}


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def verify_recovery_copy(store,snapshot,restored):
    source=store.journal(snapshot)
    expected=source.verify()
    copied=source.backup(restored)
    target=store.journal(restored)
    # backup() includes a destination path; only the verified content fields
    # can be compared to verify(), whose result intentionally has no path.
    assert {k:v for k,v in copied.items() if k!="path"}==target.verify()==expected
    def audit(book):
        with book._reader() as db:
            present=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gate2_deliveries'").fetchone()
            return check_chain(book,db) if present else []
    original_audit=audit(source)
    assert audit(target)==original_audit
    return {**expected,"technicalAuditRevision":len(original_audit),
            "technicalAuditHead":original_audit[-1]["digest"] if original_audit else None}


def bundle(target,*,same_disk_recovery_test=False):
    target=Path(target).resolve()
    home=machine_home().resolve()
    store=stores()
    book=store.ledger()
    disks=physical_volumes()
    devices={disks.get(p.drive[0].upper()) for p in (home,HERE.resolve(),Path(store.backups).resolve())}
    disk=disks.get(target.drive[0].upper()) if target.drive else None
    if disk is None or None in devices:
        raise ValueError("无法识别源或目标物理磁盘")
    separate=disk not in devices
    if not separate and not same_disk_recovery_test:
        raise ValueError("备份目标与课堂文件在同一物理磁盘")
    state=book.state()
    if state["phase"]=="open" or state.get("pending_study_seconds"):
        raise ValueError("先保存当前实际断点并暂停，再做完整备份")
    destination=target/("831备份-"+datetime.now(BJ).strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
    destination.mkdir(parents=True,exist_ok=False)
    items={}
    def put(name,source):
        name=Path(name)
        p=destination/name
        if not p.resolve().is_relative_to(destination):raise ValueError("备份路径越界")
        p.parent.mkdir(parents=True,exist_ok=True)
        original_sha=sha_file(source)
        shutil.copyfile(source,p)
        if sha_file(p)!=original_sha or sha_file(source)!=original_sha:
            raise ValueError("备份期间内容改变，保留待核包："+name.as_posix())
        items[name.as_posix()]={"sha256":original_sha,"bytes":p.stat().st_size}
    def tree(source,prefix,*,skip=None):
        source=source.resolve()
        if not source.is_dir():return
        for p in source.rglob("*"):
            rel=p.relative_to(source)
            if not p.is_file() or p.is_symlink() or "locks" in rel.parts or p.name.startswith("tmp") or p.name=="closed":
                continue
            if skip and skip(p):continue
            if not p.resolve().is_relative_to(source):raise ValueError("备份源越界")
            put(Path(prefix)/rel,p)
    # Capture consistent SQLite including the originals and technical receipts.
    snapshot=destination/"当前学习账.sqlite3"
    if book.path.is_file():
        book.backup(snapshot)
        view=store.journal(snapshot).verify()
        assert view["revision"]==state["revision"] and view["head_hash"]==state["head_hash"]
        items[snapshot.name]={"sha256":sha_file(snapshot),"bytes":snapshot.stat().st_size}
    else:
        view=None
    plan=json.loads((HERE/"plan-480.json").read_bytes())
    tree(HERE,"课堂程序",skip=lambda p:"__pycache__" in p.parts)
    tree(home/"教师审查","私有记录/教师审查")
    tree(store.home,"私有记录/有效学习480",skip=lambda p:p.suffix in {".sqlite3",".wal",".shm",".partial"} or p.name.endswith(("-wal","-shm")))
    active=projected_source_root(locked_source_root(),plan)
    tree(active,"当前课程实物")
    tree(locked_source_root(),"只读底本")
    # Keep privately located teacher specs, audit inputs and independent
    # answers, so restores can revalidate the evidence without redrafting.
    for child in home.iterdir():
        if child.is_dir() and child.name not in {"教师审查","课程底本版本","有效学习480","恢复点"}:
            tree(child,Path("私有记录")/child.name)
        elif child.is_file() and child.name=="本机连接.json":
            put("私有记录/本机连接.json",child)
    for name,entry in items.items():
        assert sha_file(destination/name)==entry["sha256"]
    # A fresh isolated restore verifies ledger integrity and the actual
    # currency/version compatibility. It does not route or replace the live DB.
    with tempfile.TemporaryDirectory(prefix="831-external-restore-") as td:
        restored=Path(td)/"restored.sqlite3"
        if snapshot.is_file():
            # The existing journal source selector verifies the same signed
            # plan; the bundle's registry/body assets were independently hashed.
            recovered=verify_recovery_copy(store,snapshot,restored)
            assert all(recovered[k]==v for k,v in view.items())
        else:recovered=None
    manifest={"createdAt":datetime.now(BJ).isoformat(),"separatePhysicalDisk":separate,"sourceDiskNumbers":sorted(devices),
              "targetDiskNumber":disk,"planSHA":sha_file(HERE/"plan-480.json"),"fileCount":len(items),
              "files":items,"restoredLedger":recovered,"realLearningEventCount":state["revision"],
              "actualEffectiveSeconds":sum(d.get("effective_seconds",0) for d in state["days"].values()),
              "recoveryType":"isolated copy using existing Journal verification; all bundled bytes verified",
              "externalPhysicalDeviceConnected":separate}
    raw=canon(manifest)
    save(destination/"完整性清单.json",raw)
    proof={"path":str(destination),"manifestSHA":digest(raw),"files":len(items),"separatePhysicalDisk":separate,
           "verifiedLedger":recovered,"sourceDisks":sorted(devices),"targetDisk":disk}
    return proof


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target",type=Path)
    parser.add_argument("--same-disk-recovery-test",action="store_true")
    args=parser.parse_args()
    print(json.dumps(bundle(args.target,same_disk_recovery_test=args.same_disk_recovery_test),ensure_ascii=False))
