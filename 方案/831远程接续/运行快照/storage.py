"""This machine's private ledger routing and verified, append-only recovery points."""
import json
import os
import uuid
from pathlib import Path

from journal import Journal, JournalError


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def machine_home():
    return Path(os.environ.get("LOCALAPPDATA", Path.home()/".local"/"share"))/"831冲刺课堂"/"20261204"


def binding():
    p = machine_home()/"本机连接.json"
    return read(p) if p.is_file() else {}


class Storage:
    def __init__(self, home, backups, plan, source, *, sandbox=False):
        self.home, self.backups = Path(home), Path(backups)
        self.plan, self.source, self.test = plan, source, sandbox

    def journal(self, path):
        return Journal(path, self.plan, sandbox=self.test, source_root=self.source)

    def ledger(self):
        routes = sorted(self.home.glob("接续-????????.json"))
        if routes:
            name = read(routes[-1])["file"]
            if Path(name).name != name:
                raise JournalError("工作账本指针损坏")
            return self.journal(self.home/name)
        return self.journal(self.home/"冲刺记录.sqlite3")

    def versions(self):
        return sorted(self.backups.glob("r????????-*.sqlite3"), reverse=True)

    def last_known(self):
        saved=sorted(self.home.glob("已存-????????-*.ok"),reverse=True)
        if not saved:
            return None
        _,rev,head=saved[0].stem.split("-",2)
        return int(rev), head

    def check_head(self, state, ledger=None):
        last=self.last_known()
        if last and (state["revision"]<last[0] or (state["revision"]==last[0] and state["head_hash"]!=last[1])):
            raise JournalError("可读记录落后于已保存回执或内容有分歧，保全两处原件后核对。")
        if last and ledger and state["revision"]>last[0]>0:
            prior=next(iter(ledger.events(last[0]-1)),{})
            if prior.get("hash")!=last[1]:
                raise JournalError("较新账本没有继承最后一次已保存回执，停止接续。")

    def snapshot(self, ledger):
        if not ledger.path.exists():
            return None
        state = ledger.verify()
        if not state["revision"]:
            return None
        self.check_head(state,ledger)
        self.home.mkdir(parents=True,exist_ok=True)
        marker=self.home/f"已存-{state['revision']:08d}-{state['head_hash']}.ok"
        try:
            with marker.open("xb"):
                pass
        except FileExistsError:
            pass
        target = self.backups/f"r{state['revision']:08d}-{state['head_hash']}.sqlite3"
        if target.exists():
            if self.journal(target).verify() != state:
                raise JournalError("同名恢复点与当前账目不一致")
            return target
        self.backups.mkdir(parents=True,exist_ok=True)
        temp = self.backups/f"核验中-{uuid.uuid4().hex}.partial"
        copy = ledger.backup(temp)
        # The consistent SQLite snapshot may include a concurrent later append.
        target = self.backups/f"r{copy['revision']:08d}-{copy['head_hash']}.sqlite3"
        try:
            # Same-volume hard link publishes without replacing an existing snapshot.
            os.link(temp, target)
        except FileExistsError:
            actual = self.journal(target).verify()
            if (actual["revision"], actual["head_hash"]) != (copy["revision"], copy["head_hash"]):
                raise JournalError("并行备份读回冲突")
        temp.unlink()
        return target

    def recover(self, confirmed_head=None):
        """Restore only to a new ledger and select it without editing any earlier route."""
        versions = self.versions()
        if not versions:
            raise JournalError("没有已核验的本机备份")
        best = versions[0]
        rev = best.name.split("-",1)[0]
        if sum(x.name.startswith(rev+"-") for x in versions) != 1:
            raise JournalError("同一版本有两条记录链，须核对原始回执")
        backup = self.journal(best)
        origin = backup.verify()
        self.check_head(origin,backup)
        if best.name != f"r{origin['revision']:08d}-{origin['head_hash']}.sqlite3":
            raise JournalError("最新恢复点的名称与内容不符")
        current = self.ledger()
        if current.path.exists():
            try:
                existing = current.verify()
            except Exception as exc:
                if confirmed_head != origin["head_hash"]:
                    raise JournalError("工作库损坏；请先与最后一次课堂回执核对，传入 --confirmed-head 后可恢复到新文件。") from exc
                existing = None
            if existing and existing["revision"]>=origin["revision"]:
                prefix=next(iter(current.events(origin["revision"]-1)),{})
                if prefix.get("hash")!=origin["head_hash"]:
                    raise JournalError("正在使用的账本没有继承备份，已保留两者")
                return current
            if existing and existing["revision"]:
                prefix=next(iter(backup.events(existing["revision"]-1)),{})
                if prefix.get("hash")!=existing["head_hash"]:
                    raise JournalError("备份与工作库有分歧，已保留两者")
        self.home.mkdir(parents=True,exist_ok=True)
        name = f"恢复-{uuid.uuid4().hex}.sqlite3"
        restored = Journal.restore(best, self.home/name, self.plan, sandbox=self.test, source_root=self.source)
        if restored["head_hash"] != origin["head_hash"]:
            raise JournalError("恢复读回不符")
        # Two concurrent recoveries must agree on the same predecessor before activation.
        old = sorted(self.home.glob("接续-????????.json"))
        seq = (int(old[-1].stem.split("-")[1]) if old else 0) + 1
        route = self.home/f"接续-{seq:08d}.json"
        pending = self.home/("路由核验中-"+uuid.uuid4().hex)
        with pending.open("x",encoding="utf8") as f:
            json.dump({"file":name,"backup":best.name,"revision":origin["revision"],"head":origin["head_hash"]},f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(pending,route)
        except FileExistsError:
            if self.ledger().verify()["head_hash"] != origin["head_hash"]:
                raise JournalError("并行恢复选择冲突")
        finally:
            pending.unlink()
        return self.ledger()
