"""831 冲刺课堂教师端。本地 SQLite 事件账、原件、冻结与恢复。

state / events / attachment_bytes 对不存在的库不写盘。测试库身份和排程
摘要写入首部，恢复须使用同一模式和计划。北京时钟由程序读取。
"""
from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import os
from contextlib import closing, contextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import uuid
import study_clock


BJ = timezone(timedelta(hours=8))
FORMAT = "831-sprint-journal/1"
YEARS = (2019, 2023)
RECORD_ONLY = {
    "draft", "help", "exposure", "checkpoint", "close_day", "close_block",
    "mock_draft", "mock_timed_freeze", "mock_final_freeze", "study_stop",
}


class JournalError(ValueError):
    """前置或记录核验失败，未登记该动作。"""


def require(ok, message):
    if not ok:
        raise JournalError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def field(obj, name):
    value = obj.get(name)
    require(isinstance(value, str) and value.strip(), f"缺少原文或标识 {name}")
    return value


def strings(items):
    return isinstance(items, list) and all(isinstance(i, str) and i.strip() for i in items)


def unique(items):
    return strings(items) and len(items) == len(set(items))


def second(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def plus(stamp, seconds):
    return (datetime.fromisoformat(stamp) + timedelta(seconds=seconds)).isoformat()


def date_at(stamp):
    return datetime.fromisoformat(stamp).astimezone(BJ).date().isoformat()


def questions(year):
    return [f"index-{year}-{subject}-{i}" for subject in ("micro", "macro") for i in range(1, 6)]


def blank(mode):
    return {
        "namespace": "831-sprint-20261204", "mode": mode, "revision": 0, "head_hash": None,
        "authorized": False, "authorization": None, "phase": "locked", "day": None,
        "block": None, "handoff": None, "days": {}, "attempts": {}, "drafts": {},
        "freezes": {}, "assessments": {}, "helps": [], "exposures": [], "deliveries": [], "mocks": {},
        "legacy_reviews": {}, "current_evidence": {}, "exam_feedback": [],
        "legacy_history": "旧模式课堂、试课和真实学习事实须在仓库原路径读回。",
    }


def actual_study_dates(state):
    if state.get("course_day_one"):
        return set(study_clock.confirmed_by_date(state,BJ))
    evidence = (state.get("deliveries",[]),state.get("drafts",{}).values(),state.get("assessments",{}).values(),
                state.get("legacy_reviews",{}).values(),state.get("exam_feedback",[]),state.get("mocks",{}).values())
    return ({item["day"] for group in evidence for item in group if item.get("day")} |
            {dt for dt,day in state.get("days",{}).items() if day.get("effective_seconds",0)>0})


def occupied(day, stamp):
    total = day["stopped_seconds"]
    if day["engaged_since"] is not None:
        total += max(0.0, second(day["engaged_since"], stamp))
    return total


def ID_fields(e):
    natural = date_at(e["at"])
    fields={"event_id":e["event_id"],"revision":e["revision"],"at":e["at"],"day":e.get("_course_day") or natural}
    if "_course_day" in e:
        fields["natural_date"]=natural
    return fields


SCHEMA = (
    "CREATE TABLE meta (only_row INTEGER PRIMARY KEY CHECK(only_row=1), "
    "format TEXT NOT NULL, mode TEXT NOT NULL, plan TEXT NOT NULL, ledger TEXT NOT NULL)",
    "CREATE TABLE events (revision INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, "
    "kind TEXT NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL, request_hash TEXT NOT NULL, "
    "prev TEXT NOT NULL, hash TEXT UNIQUE NOT NULL)",
    "CREATE TABLE originals (sha TEXT PRIMARY KEY, bytes BLOB NOT NULL)",
)


def _readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15, isolation_level=None)


@contextmanager
def grader_lock(path):
    """进程退出即释放。同一卷只允许一个阅卷进程，课堂写稿另用 SQLite 短事务。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as io:
        if io.seek(0, 2) == 0:
            io.write(b"\0")
            io.flush()
        io.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(io.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(io.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as ex:
            raise JournalError("该年独评正在运行，稍后读回即可") from ex
        yield


def _envelope(previous, rev, event_id, kind, stamp, payload, request_hash):
    value = {
        "revision": rev, "event_id": event_id, "kind": kind, "at": stamp,
        "payload": payload, "request_hash": request_hash, "prev": previous,
    }
    value["hash"] = digest(value)
    return value


class Journal:
    def __init__(self, path, plan, *, sandbox=False, clock=None, source_root=None):
        if not isinstance(plan, dict):
            plan = json.loads(Path(plan).read_text(encoding="utf-8-sig"))
        require(sandbox or clock is None, "真实库使用本机时钟")
        self.path = Path(path)
        self.mode = "TEST" if sandbox else "LIVE"
        self.clock = clock or (lambda: datetime.now(BJ))
        self.source_root = Path(source_root).resolve() if source_root else None
        self.plan=plan
        from sprint_runtime import is_sprint, NAMESPACE, runtime_plan
        self.sprint=is_sprint(plan)
        if self.sprint and not sandbox:
            from storage import binding, machine_home
            roots=(machine_home()/NAMESPACE,Path(binding()["backupRoot"])/NAMESPACE)
            require(plan==runtime_plan() and any(self.path.resolve().is_relative_to(r.resolve()) for r in roots),
                    "新版生产账本须使用确认课表与独立存储身份")
        self.effective_clock=plan.get("clockPolicy",{}).get("basis")=="confirmed-student-work"
        self.daily_seconds=(480 if self.effective_clock else 300)*60
        self.days = {day["date"]: day for day in plan["days"]}
        self.source_blocks = {}
        require(len(self.days) == len(plan["days"]) and self.days, "排程日期重复或为空")
        for key, day in self.days.items():
            blocks = day["blocks"]
            for block in blocks:
                self.source_blocks.setdefault(block["id"], []).append((key,block))
            require(date.fromisoformat(key).isoformat() == key and unique([b["id"] for b in blocks]), "日表或活动编号有误")
            require(all(isinstance(b["minutes"], (int, float)) and not isinstance(b["minutes"], bool)
                        and math.isfinite(b["minutes"]) and b["minutes"] >= 0 for b in blocks), "活动分钟无效")
            if self.effective_clock:
                require(all(isinstance(b.get("effectiveMinutes"),(int,float)) and 0<=b["effectiveMinutes"]<=b["minutes"]
                            and (b["role"] not in study_clock.IDLE_ROLES or b["effectiveMinutes"]==0) for b in blocks),
                        "活动有效分钟或休息等待身份无效")
                planned=sum(study_clock.portion(b) for b in blocks)
                if self.sprint:
                    require(0<=planned<=480 and planned==day["effectiveMinutes"], "新日表不得超过480分钟")
                else:
                    require(abs(planned-480)<0.000001 and day["effectiveMinutes"]==480,
                            "旧日表须支付恰好480分钟的有效学习")
            else:
                require(sum(b["minutes"] for b in blocks) <= 300.000001, "旧版日计划超过总占用300分钟")
        revision=plan.get("curriculumRevision")
        self.course_day_one=revision["courseDayOne"] if revision else None
        self.plan_hash = revision["baselineJournalSHA256"] if revision and not self.sprint else digest(plan)
        self.curriculum_sha = digest(plan) if revision else None
        if revision and not sandbox and not self.sprint:
            require(self.plan_hash=="a266b1c7ce43c29f1f670a1cda33529e76596a300437ad91ae8b14f2c7ca2a40",
                    "修订课表不属于现行只增账本")
        self._known_outputs = None
        self._catalog = None

    def _empty(self):
        state=blank(self.mode)
        if self.effective_clock:
            state.update(namespace="831-sprint-effective-480", plan_version=self.plan["version"],
                         effective_seconds=0.0, pending_study_seconds=0.0, effective_target_seconds=self.daily_seconds)
        if self.sprint:
            state["namespace"]=self.plan["namespace"]
        if self.course_day_one:
            state.update(course_day_one=self.course_day_one,preparation_dates=list(self.days),
                         curriculum_sha256=self.curriculum_sha)
        return state

    def _used(self,day,stamp):
        if self.effective_clock:
            return day["effective_seconds"] + study_clock.pending(day,stamp)
        return occupied(day,stamp)

    def _course_date_available(self, course_day, stamp):
        natural=date_at(stamp)
        return course_day==natural or ((self.sprint or self.course_day_one=="2026-12-04") and
                                       course_day in self.days and natural in self.days and natural>course_day)

    def _special_course(self,course_day):
        return self.course_day_one=="2026-12-04" and course_day in {"2026-12-04","2026-12-05"}

    def _unlimited_natural_date(self,stamp):
        # User's 2026-12-05 instruction: this date alone is task-based.
        return self.course_day_one=="2026-12-04" and date_at(stamp)=="2026-12-05"

    def _carryover(self,course_day,stamp):
        return bool((self.sprint or self.course_day_one=="2026-12-04") and course_day in self.days
                    and date_at(stamp) in self.days and course_day<date_at(stamp))

    def _course_limit(self,course_day,stamp):
        return float("inf") if self._special_course(course_day) or self._carryover(course_day,stamp) else self.daily_seconds

    def _natural_remaining(self,state,stamp):
        if self._unlimited_natural_date(stamp):
            return None
        return max(0.0,self.daily_seconds-self._natural_used(state,stamp))

    def _natural_used(self,state,stamp):
        natural=date_at(stamp)
        if self.sprint:
            confirmed=study_clock.confirmed_by_date(state,BJ).get(natural,0.0)
            for day in state["days"].values():
                if (active:=day.get("active_study")):
                    parts=study_clock.split_dates(datetime.fromisoformat(active["began"]),
                                                  study_clock.effective_end(active,stamp),BJ)
                    confirmed+=parts.get(natural,0.0)
            return confirmed
        day=state["days"].get(natural,{})
        # Today's formal allowance pays only for today's course, not a prior
        # course resumed today. The calendar total is reported separately.
        total=study_clock.confirmed_by_date({"days":{natural:day}},BJ).get(natural,0.0)
        active=day.get("active_study")
        if active:
            parts=study_clock.split_dates(datetime.fromisoformat(active["began"]),study_clock.effective_end(active,stamp),BJ)
            total+=parts.get(natural,0.0)
        return total

    def _cost(self,block):
        return study_clock.portion(block) if self.effective_clock else block["minutes"]

    def _now(self):
        value = self.clock()
        require(isinstance(value, datetime) and value.utcoffset() is not None, "缺少带时区时钟")
        return value.astimezone(BJ).isoformat(timespec="microseconds")

    def _header(self, db, *, create=False):
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if create and not tables:
            for ddl in SCHEMA:
                db.execute(ddl)
            for table in ("meta", "events", "originals"):
                for op in ("UPDATE", "DELETE"):
                    db.execute(f"CREATE TRIGGER keep_{table}_{op} BEFORE {op} ON {table} "
                               "BEGIN SELECT RAISE(ABORT,'append-only'); END")
            db.execute("INSERT INTO meta VALUES(1,?,?,?,?)", (FORMAT, self.mode, self.plan_hash, uuid.uuid4().hex))
        row = db.execute("SELECT format,mode,plan,ledger FROM meta WHERE only_row=1").fetchone()
        require(row and tuple(row[:3]) == (FORMAT, self.mode, self.plan_hash),
                "账本格式、真实/测试身份或计划摘要不符；请找回对应计划与库")
        return digest(tuple(row))

    @contextmanager
    def _reader(self):
        with closing(_readonly(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    def _load(self, db):
        previous = self._header(db)
        state = self._empty()
        last_stamp = None
        for row in db.execute("SELECT * FROM events ORDER BY revision"):
            require(row["revision"] == state["revision"] + 1, "事件序号不连续")
            payload = json.loads(row["payload"])
            e = _envelope(previous, row["revision"], row["event_id"], row["kind"], row["at"], payload, row["request_hash"])
            require(row["prev"] == previous and row["hash"] == e["hash"], "账本摘要不符，停止写入")
            require(last_stamp is None or second(last_stamp, row["at"]) >= 0, "账本时钟倒退")
            self._apply(state, e)
            previous, last_stamp = row["hash"], row["at"]
        return state, previous, last_stamp

    def state(self):
        if not self.path.exists():
            return self._calendar_state(self._empty(),self._now())
        with self._reader() as db:
            state, _, last = self._load(db)
        state["current_evidence"] = self._current_evidence(state)
        for m in state["mocks"].values():
            if m.get("timed"):
                current = self._qualified_paper(state, m)
                m["current_qualification_refs"] = current.get("qualification_refs", [])
                signed = m["grades"][-1] if m["grades"] else {}
                m["current_independent_training_total"] = (signed.get("independent_unassisted_training_total")
                    if all(row["help"] == row["exposure"] == "none" for row in current["rows"]) else None)
                m["current_eligibility"] = {r["question_id"]: {"help":r["help"],"exposure":r["exposure"]}
                                            for r in current["rows"]}
        if state["day"]:
            day = state["days"][state["day"]]
            state["current_schedule"] = [{k:b[k] for k in ("id","title","role","minutes","effectiveMinutes","focusMode","reservationRemainder") if k in b}
                                         for b in self._dayblocks(state).values()]
            stamp = self._now()
            seconds = occupied(day, stamp)
            state["occupied_seconds"] = seconds
            used=self._used(day,stamp)
            state["remaining_seconds"] = max(0.0, self.daily_seconds - used)
            state["overrun_seconds"] = max(0.0, used - self.daily_seconds)
            if self.effective_clock:
                state["effective_seconds"]=day["effective_seconds"]
                state["pending_study_seconds"]=study_clock.pending(day,stamp)
                state["effective_remaining_confirmed_seconds"]=max(0.0,self.daily_seconds-day["effective_seconds"])
                state["active_study"]=day["active_study"]
            state["clock_review_needed"] = bool((last and second(last, stamp) < 0) or
                (state["phase"] == "open" and not self._course_date_available(state["day"],stamp)))
        return self._calendar_state(state,self._now())

    def _calendar_state(self,state,stamp):
        if self.course_day_one:
            state["natural_date"]=date_at(stamp)
            state["effective_seconds_by_natural_date"]=study_clock.confirmed_by_date(state,BJ)
            formal={}; carry={}
            for course_day,day in state["days"].items():
                for natural,seconds in study_clock.confirmed_by_date({"days":{course_day:day}},BJ).items():
                    bucket=formal if natural==course_day else carry
                    bucket[natural]=bucket.get(natural,0.0)+seconds
            state["formal_seconds_by_natural_date"]=formal
            state["carryover_seconds_by_natural_date"]=carry
            state["effective_seconds_by_course_day"]={d:v.get("effective_seconds",0.0) for d,v in state["days"].items()}
            state["carrying_prior_course"]=self._carryover(state["day"],stamp)
            state["daily_opening"]=self.daily_opening(state,stamp)
            remaining=self._natural_remaining(state,stamp)
            state["natural_remaining_seconds"]=remaining
            state["natural_plan_limit_seconds"]=None if self._unlimited_natural_date(stamp) else self.daily_seconds
            state["task_based_course_days"]=[] if self.sprint else ["2026-12-04","2026-12-05"]
            if self._special_course(state["day"]) or (state["carrying_prior_course"] and not self.sprint):
                state["effective_target_seconds"]=None
                state["effective_remaining_confirmed_seconds"]=None
            if "remaining_seconds" in state:
                # No fixed study budget on the exceptional date. This finite
                # number is its remaining wall-clock span, never a quota.
                if self.sprint:
                    state["remaining_seconds"]=remaining
                    state["effective_remaining_confirmed_seconds"]=max(
                        0.0,self.daily_seconds-state["effective_seconds_by_natural_date"].get(state["natural_date"],0.0))
                elif remaining is None or state["carrying_prior_course"]:
                    now=datetime.fromisoformat(stamp).astimezone(BJ)
                    midnight=datetime.combine(now.date()+timedelta(days=1),datetime.min.time(),BJ)
                    state["remaining_seconds"]=max(0.0,(midnight-now).total_seconds())
                else:
                    state["remaining_seconds"]=(remaining if self._special_course(state["day"])
                                                else min(state["remaining_seconds"],remaining))
        return state

    def daily_opening(self, state, stamp):
        natural=date_at(stamp)
        unfinished=[]
        owners={}
        completed={bid for day in state["days"].values() for bid,b in day["blocks"].items()
                   if b["status"]=="complete"} if self.sprint else set()
        for course_day in sorted(d for d in self.days if d<natural):
            saved=state["days"].get(course_day,{})
            schedule=self._dayblocks({**state,"day":course_day}) if saved else {b["id"]:b for b in self.days[course_day]["blocks"]}
            remaining=[]
            for block in schedule.values():
                ident=block["id"]
                if self.sprint and (ident in completed or not block.get("activity")):
                    continue
                if self._cost(block)<=0 or block["role"] in {"mock","continuation"}:
                    continue
                if saved.get("blocks",{}).get(ident,{}).get("status")!="complete":
                    remaining.append({"id":ident,"title":block["title"]})
                    if block.get("activity"):
                        owners[block["activity"]]=block["title"]
            if remaining:
                unfinished.append({"course_date":course_day,"blocks":remaining})
        dependencies=[{"today":b["title"],"missing":owners[dep]} for b in self.days.get(natural,{}).get("blocks",[])
                      for dep in b.get("prerequisites",{}) if dep in owners]
        choice=state.get("opening_choices",{}).get(natural)
        needed=bool(natural in self.days and unfinished and not choice)
        target=(unfinished[0]["course_date"] if unfinished and choice and choice["choice"]=="carryover" else natural)
        return {"ask":needed,"choice":choice,"course_date":target,"unfinished":unfinished,
                "dependencies":dependencies,"recommend_carryover":bool(dependencies),
                "question":"先补完之前的内容，还是直接开始今天的课？" if needed else None}

    def _require_admission(self,kind,payload):
        from admission import require_live
        if kind=="opening_choice" and isinstance(payload,dict):
            stamp=self._now()
            opening=self.daily_opening(self.state(),stamp)
            target=opening["unfinished"][0]["course_date"] if payload.get("choice")=="carryover" and opening["unfinished"] else date_at(stamp)
            return require_live(target, switching=True, book=self)
        data=payload if isinstance(payload,dict) else {}
        return require_live(data.get("date") if kind=="open_day" else None, book=self,
                            block=data.get("block_id"))

    def events(self, after=0):
        if not self.path.exists():
            return []
        with self._reader() as db:
            self._load(db)
            result = []
            for row in db.execute("SELECT * FROM events WHERE revision>? ORDER BY revision", (after,)):
                event = dict(row)
                event["payload"] = json.loads(event["payload"])
                result.append(event)
            return result

    def attachment_bytes(self, sha):
        with self._reader() as db:
            self._header(db)
            row = db.execute("SELECT bytes FROM originals WHERE sha=?", (sha,)).fetchone()
            require(row is not None and hashlib.sha256(row[0]).hexdigest() == sha, "原稿附件缺失或损坏")
            return row[0]

    def extract_attachment(self, sha, new_path):
        data = self.attachment_bytes(sha)
        with open(new_path, "xb") as out:
            out.write(data)
        return str(Path(new_path).resolve())

    def _materials(self, payload):
        payload = dict(payload)
        blobs = {}
        if "attachments" in payload:
            require(isinstance(payload["attachments"], list), "附件应为列表")
            refs = []
            for item in payload["attachments"]:
                require(isinstance(item, dict) and set(item) == {"path"}, "附件输入使用 path 指向真实原件")
                path = Path(field(item, "path"))
                data = path.read_bytes()
                require(data, "附件为空")
                sha = hashlib.sha256(data).hexdigest()
                blobs[sha] = data
                refs.append({"name": path.name, "sha256": sha, "size": len(data),
                             "media_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream"})
            payload["attachments"] = refs
        return json.loads(canonical(payload)), blobs

    def append(self, expected_revision, event_id, kind, payload):
        if self.mode == "LIVE":
            self._require_admission(kind,payload)
        require(kind not in {"mock_grade_dispatch", "mock_grade_failure"}, "阅卷运行回执由程序登记")
        if kind == "mock_grade":
            require(isinstance(payload, dict) and {"year", "grader_id"} <= set(payload)
                    and set(payload) <= {"year", "grader_id", "retry_reason"},
                    "独评由账本派发；成绩和签回不得手填")
            return self.grade_independent(expected_revision, event_id, payload["year"], payload["grader_id"],
                                          retry_reason=payload.get("retry_reason"))
        if kind == "lesson_grade":
            require(isinstance(payload,dict) and set(payload)=={"attempt_id"}, "普通独评分由程序派发，不能代填回执或结论")
            return self.grade_lesson(expected_revision,event_id,payload)
        return self._append(expected_revision, event_id, kind, payload)

    def _append(self, expected_revision, event_id, kind, payload, *, independent_receipt=None):
        day_signature=None
        if self.mode == "LIVE":
            day_signature=self._require_admission(kind,payload)
        require(type(expected_revision) is int and expected_revision >= 0, "须提交上次读回的版本号")
        require(isinstance(event_id, str) and event_id.strip() and len(event_id) <= 256, "缺少稳定事件编号")
        require(kind in FIELDS and isinstance(payload, dict), "无效的教师记录类型")
        require(set(payload) <= FIELDS[kind], f"{kind} 有未定义字段 {sorted(set(payload) - FIELDS[kind])}")
        payload, blobs = self._materials(payload)
        req_hash = digest([kind, payload])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            self._header(db, create=True)
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            state, prev, last = self._load(db)
            existing = db.execute("SELECT * FROM events WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                require(existing["request_hash"] == req_hash, "同一事件编号已绑定另一份原稿或动作")
                return self._receipt(existing, True)
            require(expected_revision == state["revision"], "其他会话已写入；先按最新断点读回，不能覆盖")
            stamp = self._now()
            require(last is None or second(last, stamp) >= 0, "本机时钟早于最后事件，请核对时间")
            if kind == "authorize" and self.course_day_one:
                payload["curriculum_sha256"]=self.curriculum_sha
                if self.mode=="LIVE":
                    from storage import binding
                    from work_readback import readback
                    quote=field(payload,"quote")
                    payload["consent_readback"]=readback(quote,hashlib.sha256(quote.encode()).hexdigest(),
                        day_signature["admittedAt"],binding()["threadId"],Path(__file__).resolve().parents[2],
                        user_message=field(payload,"source_ref"))
            if kind=="opening_choice" and self.mode=="LIVE":
                from storage import binding
                from work_readback import readback
                quote=field(payload,"quote")
                midnight=date_at(stamp)+"T00:00:00+08:00"
                payload["choice_readback"]=readback(quote,hashlib.sha256(quote.encode()).hexdigest(),
                    midnight,binding()["threadId"],Path(__file__).resolve().parents[2],user_message=field(payload,"source_ref"))
            if kind == "begin_attempt":
                self._bind_attempt(state, payload)
            if kind == "begin_block":
                payload["contract"] = self._block_contract(state, payload)
            if self.sprint and self.mode=="LIVE" and kind in {"delivery","followup_delivery"}:
                from classroom import authorize_material, stores
                from lesson_control import check_prompt
                require("work_readback" not in payload,"正式发送回执由程序读取")
                state["remaining_seconds"]=self._natural_remaining(state,stamp)
                state["current_evidence"]=self._current_evidence(state)
                state["daily_opening"]=self.daily_opening(state,stamp)
                _, material=authorize_material(state,self._source_catalog(),payload["block_id"],
                                               payload["stage_id"],payload["material_id"])
                if material["contentType"]=="netQuestion":
                    check_prompt(self,state,payload["stage_id"])
                if material["contentType"]=="teaching":
                    from verified_delivery import confirm
                    store=stores()
                    require(self.path.resolve()==store.ledger().path.resolve(),"发送须写回当前新版账本")
                    payload["work_readback"]=confirm(store,state,payload)
            if self.sprint and kind=="delivery" and payload.get("scope")=="student_prompt":
                from budget_assessment import COURSE_BLOCK, WRITE, PROMPT, VERSION
                if (payload.get("block_id"),payload.get("stage_id"),payload.get("material_id"))==(COURSE_BLOCK,WRITE,PROMPT):
                    payload["assessment_version"]=VERSION
            if kind == "legacy_review":
                payload = self._legacy_binding(state, payload)
            if kind == "coach_step":
                require("student_readback" not in payload, "学生消息回执由程序读取")
                if "student_text" in payload and self.mode=="LIVE":
                    from work_readback import readback
                    from storage import binding
                    began=state["days"][state["day"]]["blocks"][state["block"]]["began"]
                    text=field(payload,"student_text")
                    payload["student_readback"]=readback(text,hashlib.sha256(text.encode()).hexdigest(),
                        began,binding()["threadId"],Path(__file__).resolve().parents[2],
                        user_message=field(payload,"source_ref"))
            if kind == "begin_attempt" and self.mode=="LIVE" and self.effective_clock and payload.get("work_mode")=="independent":
                require(payload.get("cycle_id"), "本次独写须走教师诊断和理解检查")
            if kind == "lesson_grade":
                from ordinary_review import packet
                request,_=packet(self,state,field(payload,"attempt_id"))
                require(isinstance(independent_receipt,dict) and independent_receipt.get("packet")==request["request_id"],
                        "本活动、原稿或评阅材料在等待时发生变化")
                payload["review"]=independent_receipt
            if kind == "mock_grade":
                from grading import validate_receipt
                m = state["mocks"][str(payload["year"])]
                require(isinstance(independent_receipt, dict) and
                        independent_receipt.get("grader_id") == payload["grader_id"], "缺少实际独立回执")
                dispatched_at = m["grade_dispatches"][-1]["revision"]
                timed = self._qualified_paper(state, m, through_revision=dispatched_at)
                payload["receipt"] = validate_receipt(self.source_root, timed, m["continuation"], independent_receipt)
            e = _envelope(prev, state["revision"] + 1, event_id, kind, stamp, payload, req_hash)
            self._apply(state, e)
            for sha, data in blobs.items():
                db.execute("INSERT OR IGNORE INTO originals(sha,bytes) VALUES(?,?)", (sha, data))
                stored = db.execute("SELECT bytes FROM originals WHERE sha=?", (sha,)).fetchone()
                require(hashlib.sha256(stored[0]).hexdigest() == sha, "同名原件损坏")
            db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
                       (e["revision"], event_id, kind, stamp, canonical(payload), req_hash, prev, e["hash"]))
            db.commit()
            return self._receipt(e, False)

    def grade_lesson(self, expected_revision, event_id, payload):
        """Keep model replies bound to a specific freeze. The ledger alone issues a finding."""
        from ordinary_review import dispatch, packet
        from reader_receipt import write_once
        if self.mode == "LIVE":
            self._require_admission("lesson_grade",payload)

        require(type(expected_revision) is int and expected_revision>=0, "缺读回版本")
        require(isinstance(event_id,str) and 0<len(event_id)<=256, "缺稳定事件号")
        folder=self.path.parent/"普通独评待提交"/digest([str(self.path.name),event_id])
        with grader_lock(folder/"dispatch.lock"):
            state=self.state()
            history=self.events()
            if any(e["event_id"]==event_id for e in history):
                return self._append(expected_revision,event_id,"lesson_grade",payload)
            require(state["revision"]==expected_revision, "先读回最新断点再派评")
            a=self._attempt(state,payload,for_check=True)
            require(state["phase"]=="open" and state["block"] and not self._protected(state),
                    "普通独评须在本次普通核答活动")
            require(a.get("cycle_id") and not a["assessments"],"同一冻结稿已有核答，修正另开尝试")
            request,images=packet(self,state,payload["attempt_id"])
            path=folder/(request["request_id"]+".json")
            if not path.is_file():
                prior=next((e for e in reversed(history) if e["kind"]=="lesson_grade"
                            and e["payload"]["attempt_id"]==payload["attempt_id"]),None)
                reusable=()
                if prior and state["lesson_reviews"][prior["event_id"]]["status"]=="pending":
                    old=prior["payload"]["review"]
                    if old["packet"]==request["request_id"]:
                        reusable=old["witnesses"]
                result=dispatch(self,request,images,reuse=reusable) if reusable else dispatch(self,request,images)
                review={"packet":request["request_id"],"witnesses":result}
                write_once(path,review)
            review=json.loads(path.read_bytes())
            return self._append(expected_revision,event_id,"lesson_grade",payload,independent_receipt=review)

    def grade_independent(self, expected_revision, event_id, year, grader_id, *, retry_reason=None):
        """只发送本卷限时原件。评阅等待期间其他会话仍可保存原稿和断点。"""
        if self.mode == "LIVE":
            self._require_admission("mock_grade",{"year":year})
        require(type(expected_revision) is int and expected_revision >= 0 and isinstance(event_id, str)
                and bool(event_id.strip()) and len(event_id) <= 256, "版本或事件编号无效")
        require(isinstance(grader_id, str) and grader_id.strip(), "缺少独立评阅身份")
        p = {"year": year, "grader_id": grader_id}
        require(self.source_root is not None, "独立评分需要已核对的来源树")
        self._year(p)
        require(self.path.is_file(), "没有可供判分的真实冻结稿")
        spool = self.path.with_suffix(self.path.suffix + ".independent")
        with grader_lock(spool / f"{year}.lock"):
            return self._dispatch_grade(expected_revision, event_id, p, spool, retry_reason)

    def _dispatch_grade(self, expected_revision, event_id, p, spool, retry_reason):
        year, grader_id = p["year"], p["grader_id"]
        with self._reader() as db:
            state, _, _ = self._load(db)
            existing = db.execute("SELECT * FROM events WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                require(existing["request_hash"] == digest(["mock_grade", p]), "评分任务编号已被使用")
                return self._receipt(existing, True)
        require(state["revision"] == expected_revision, "先读回最新状态，再派独立阅卷")
        mock = state["mocks"].get(str(year))
        require(mock and mock.get("timed") and mock.get("continuation"), "须先分别冻结限时稿及续稿")
        require(not mock["grades"], "本卷已有独立评分；新编号不能重复派评")
        from grading import make_packet, run_independent
        jobs = mock["grade_dispatches"]
        saved = spool / f"{year}-{digest(event_id)}.json"
        max_revision = jobs[-1]["revision"] if jobs and saved.is_file() else None
        timed = self._qualified_paper(state, mock, through_revision=max_revision)
        packet = make_packet(self.source_root, year, timed, mock["continuation"],
                             teacher_id=mock["teacher_id"], grader_id=grader_id)
        if jobs:
            job = jobs[-1]
            require(job["request_id"] == event_id and job["grader_id"] == grader_id,
                    "已有独评派发；请沿原事件及阅卷人接续")
        if saved.is_file():
            receipt = json.loads(saved.read_text(encoding="utf-8"))
        else:
            if jobs:
                require(isinstance(retry_reason, str) and retry_reason.strip(),
                        "上次独评未签回；核原任务状态并给出 retry_reason 才能再次派评")
            launch_key = "dispatch-" + digest([year, event_id, len(jobs) + 1])
            start = {**p, "request_id": event_id, "packet_hash": packet["packet_hash"], "retry_reason": retry_reason}
            self._append(expected_revision, launch_key, "mock_grade_dispatch", start)
            try:
                receipt = run_independent(self.source_root, packet, read_attachment=self.attachment_bytes)
                temp = spool / (uuid.uuid4().hex + ".received")
                with temp.open("x", encoding="utf-8") as out:
                    out.write(canonical(receipt))
                    out.flush()
                    os.fsync(out.fileno())
                # 此卷由跨进程锁独占；已有签回路径永不覆盖。
                os.link(temp, saved)
                temp.unlink()
            except Exception as ex:
                self._commit_after_wait("failure-" + launch_key, "mock_grade_failure",
                                        {**p, "request_id": event_id, "issue": str(ex) or type(ex).__name__})
                raise
        return self._commit_after_wait(event_id, "mock_grade", p, receipt=receipt)

    def _commit_after_wait(self, event_id, kind, payload, *, receipt=None):
        # 封稿无法覆盖。期间若有新的课堂记录，核新的版本及同份签回再追加。
        for _ in range(4):
            latest = self.state()["revision"]
            try:
                return self._append(latest, event_id, kind, payload, independent_receipt=receipt)
            except JournalError as ex:
                if "其他会话已写入" not in str(ex):
                    raise
        raise JournalError("连续并发写入，独评尚未登记；请在写入间隙重试")

    def _bind_attempt(self, s, p):
        """保留来源身份。自由命名的定位练习可以存原稿，不能自动授完整独立。"""
        if self.mode == "TEST" and self.source_root is None:
            p["bound_outputs"] = "TEST"
            return
        require(s["block"], "请先开启当前课程活动")
        if self.sprint:
            from budget_assessment import COURSE_BLOCK, TARGET, stamp_attempt
            if s["block"]==COURSE_BLOCK and p.get("target_id")==TARGET:
                stamp_attempt(p,s)
        if self.source_root and self._known_outputs is None:
            cat = self._source_catalog()
            self._known_outputs = {key:row["outputKeys"] for key,row in cat.tasks.items()}
            self._known_outputs.update({key:row["outputKeys"] for key,row in cat.scopes.items()})
        keys = (self._known_outputs or {}).get(p.get("target_id"))
        contract = self._contract(s)
        if contract:
            submitted = p.get("output_ids")
            require(unique(submitted) and submitted,"作答须列完整输出")
            candidates = [st for st in contract["stages"] if "write" in st["kind"] and
                          (p.get("target_id") in st["targets"] or p.get("target_id") == st["id"]) and
                          set(submitted) == (set(st["outputs"]) & set(keys) if keys else set(st["outputs"]))]
            explicit = p.get("write_stage_id")
            if explicit:
                candidates = [st for st in candidates if st["id"] == explicit]
            if keys is not None or explicit or candidates:
                require(len(candidates) == 1, "作答须精确绑定本块对应的写阶段、目标和输出；重名轮须给 write_stage_id")
                p["write_stage_id"] = candidates[0]["id"]
        if keys is None:
            p["bound_outputs"] = "teacher_observation"
            return
        if p.get("write_stage_id") and contract:
            p["bound_outputs"] = "reviewed_registry"
            return
        require(unique(p.get("output_ids")) and set(keys) == set(p["output_ids"]), "登记的输出与该任务来源范围不符")
        p["bound_outputs"] = "reviewed_registry"

    def _source_catalog(self):
        require(self.source_root, "需要已核对的只读课堂底本")
        if self._catalog is None:
            from course import Catalog
            from sprint_runtime import SprintCatalog
            self._catalog = (SprintCatalog if self.sprint else Catalog)(self.source_root, self.plan)
        return self._catalog

    def _block_contract(self, s, p):
        b = self._dayblocks(s).get(p.get("block_id"), {}) if s["day"] else {}
        if "activity" not in b:
            return {}
        catalog = self._source_catalog()
        require(catalog.blocks.get(b["id"]) == b, "该活动与当前只读日表定位不一致")
        stages = catalog.stages(b["id"])
        return {"activity":b["activity"], "stages":[{
            "id":t["stageId"], "kind":t["kind"], "outputs":t["outputKeys"], "targets":t["taskIds"] + t["scopeIds"],
            "materials":{m["materialId"]: {"type":m["contentType"], "sources":m["freezeSources"],
                                            "historical":m["historicalDrafts"]} for m in t["materials"]},
        } for t in stages]}

    @staticmethod
    def _contract(s):
        return s["days"][s["day"]]["blocks"][s["block"]].get("contract", {})

    def _material(self, s, p):
        contract = self._contract(s)
        for stage in contract.get("stages", []):
            if stage["id"] == p["stage_id"] and p["material_id"] in stage["materials"]:
                return stage, stage["materials"][p["material_id"]]
        return None, None

    def _legacy_binding(self, s, p):
        require(not self.sprint, "旧稿只作诊断，不能代替新版实际作答或核答")
        require(s["block"] and p.get("block_id") == s["block"], "旧稿仅能在本块对应的已审核答阶段复核")
        stage, material = self._material(s, p)
        require(stage and material and material["type"] == "answer", "当前材料没有可复核的旧稿")
        info = next((i for i in material["historical"] if i["freezeId"] == p.get("freeze_id")), None)
        require(info, "该旧冻结不属于本阶段/本材料")
        # 重新读当前只读来源，避免使用前一会话或缓存的核答结论。
        cat = self._source_catalog()
        run_rel = "方案/课堂执行/正式课堂运行证据R5.json"
        cfg_bytes = (self.source_root/run_rel).read_bytes()
        require(hashlib.sha256(cfg_bytes).hexdigest() == cat.plan["sources"][run_rel], "旧账签名发生变化")
        run = json.loads(cfg_bytes.decode("utf-8-sig"))
        old = run["frozenDrafts"][p["freeze_id"]]
        original = self.source_root.joinpath(info["sourceFile"]).resolve(strict=True)
        require(original.is_relative_to(self.source_root), "旧原稿超出底本范围")
        raw = original.read_bytes()
        require(old["frozen"] and old["submittedAsFinal"] and old["draftContentSHA256"] == info["draftContentSHA256"]
                and old["draftVersionId"] == info["draftVersionId"] and
                hashlib.sha256(raw).hexdigest() == info["sourceSHA256"], "旧冻结稿与原件签名不符")
        expected = set(stage["outputs"])
        mode = p.get("mode", "review_original")
        if mode == "reuse_checked":
            require("outputs" not in p, "复习旧核答须直接引用原结论")
            fb = run.get("historicalFeedbackBindings", {}).get(info["taskId"], {})
            require(fb.get("feedbackPerformed") is True and fb.get("freezeMilestoneId") == p["freeze_id"]
                    and fb.get("checkStageId") == p["stage_id"] and fb.get("draftVersionId") == info["draftVersionId"]
                    and fb.get("draftContentSHA256") == info["draftContentSHA256"]
                    and fb.get("frozenRecordSHA256") == digest(old)
                    and fb.get("existingCheckSHA256") == digest(run["completedStages"].get(p["stage_id"]))
                    and {r["outputKey"] for r in fb["outputReviews"]} == expected,
                    "本旧稿没有与全部输出、核答及其冻结对象绑定的可信旧评")
            p = {**p, "outputs":fb["outputReviews"], "old_review_sha256":digest(fb)}
        else:
            require(mode == "review_original", "旧稿复核模式无效")
            rows = p.get("outputs")
            require(isinstance(rows, list) and all(isinstance(r,dict) for r in rows) and
                    unique([r.get("id") for r in rows]) and {r["id"] for r in rows} == expected,
                    "旧稿须逐一复核该冻结目标所有输出")
            contents = {"text":raw.decode("utf-8-sig") if original.suffix.lower() == ".txt" else "",
                        "attachments":[{"sha256":info["sourceSHA256"]}] if original.suffix.lower() != ".txt" else []}
            for row in rows:
                require(set(row) <= {"id","result","reason","evidence"} and
                        row.get("result") in {"correct","partial","incorrect","missing","unclear"}, "旧稿输出格式不符")
                field(row,"reason")
                if row["result"] not in {"missing","unclear"}:
                    require(self._actual_evidence(row.get("evidence"), contents), "请精确定位到旧稿原字或照片部位")
        return {**p, "mode":mode, "binding":info, "scope":"historical_draft_teacher_review",
                "new_student_attempt":False, "new_mastery_credit":False}

    @staticmethod
    def _receipt(event, duplicate):
        return {key: event[key] for key in ("revision", "event_id", "kind", "hash")} | {"duplicate": duplicate}

    def _apply(self, s, e):
        kind, p, stamp = e["kind"], e["payload"], e["at"]
        if self.course_day_one:
            e["_course_day"]=p.get("date") if kind=="open_day" else s["day"]
        if kind != "authorize":
            require(s["authorized"], "须先保存学生本次对冲刺模式的明确开课授权")
        late_observation = kind in {"help", "exposure"} and ((str(p.get("year")) in s["mocks"]
            and s["mocks"][str(p["year"])].get("timed")) or (p.get("before_submission") is True and
            p.get("attempt_id") in s["attempts"] and s["attempts"][p["attempt_id"]]["freeze_ids"]))
        if not late_observation and kind not in {"authorize", "open_day", "opening_choice", "mock_grade", "mock_grade_dispatch", "mock_grade_failure","study_reconcile"}:
            require(s["day"] and s["phase"] in ("open", "paused"), "先核真实日期及当日开场")
            if s["phase"] == "paused":
                require(kind in {"resume", "close_day", "checkpoint", "draft", "mock_draft", "help", "exposure"},
                        "学生离开中；只接收原文、断点或真实返课")
            clock_control=self.course_day_one and kind in {"pause","resume"}
            if kind not in RECORD_ONLY and not clock_control:
                require(self._course_date_available(s["day"],stamp), "跨日断点待核，先保存未完与日结")
                if self._carryover(s["day"],stamp):
                    opening=self.daily_opening(s,stamp)
                    require(not opening["ask"] and opening["course_date"]==s["day"], "按学生当天的补学选择接续")
                require(self._used(s["days"][s["day"]], stamp) < self._course_limit(s["day"],stamp),
                        "已达本版日学习容量，先保存原稿、计时依据和未完事项")
                if self.course_day_one and (self.sprint or not self._carryover(s["day"],stamp)):
                    require(self._unlimited_natural_date(stamp) or self._natural_used(s,stamp)<self.daily_seconds,"已使用本自然日正式课程的计划容量，保留原课程断点")
                running=s["days"][s["day"]]["blocks"].get(s["block"],{})
                if running.get("reschedule_event") and not self._carryover(s["day"],stamp):
                    elapsed=self._used(s["days"][s["day"]],stamp)-running["occupied_at_start"]
                    require(elapsed < running["reserved_minutes"]*60, "本次置换槽位已用尽，保存原稿和未完断点")
        handler = getattr(self, "_on_" + kind)
        handler(s, p, e)
        s["revision"], s["head_hash"] = e["revision"], e["hash"]

    def _on_authorize(self, s, p, e):
        require(not s["authorized"], "本冲刺账本已有开课授权")
        require(date_at(e["at"]) in self.days, "正式开课授权须为备考日当次原话")
        quote = field(p, "quote").strip().strip("。！!").strip()
        require(quote in {"正式开课", "831冲刺正式开课", "正式开始831冲刺课堂", "正式开始831冲刺课",
                          "正式开始831冲刺", "正式开始17天831冲刺"}, "开课原话不明确")
        field(p, "teacher_id")
        field(p, "source_ref")
        if self.course_day_one:
            require(p.get("curriculum_sha256")==self.curriculum_sha,"开课授权与本版课程修订不符")
            if self.mode=="LIVE":
                require(p.get("consent_readback",{}).get("message")==p["source_ref"],"缺少学生本次授权原话回执")
        s.update(authorized=True, authorization={**ID_fields(e), **p}, phase="ready")

    def _on_open_day(self, s, p, e):
        day = field(p, "date")
        require(s["phase"] in {"ready", "closed"} and day in self.days and self._course_date_available(day,e["at"]),
                "只能按北京时间开实际当天的计划")
        if self.course_day_one:
            opening=self.daily_opening(s,e["at"])
            require(not opening["ask"], "有早前未完课程，先询问并保存学生当天的补学选择")
            require(day==opening["course_date"], "先按学生选择的课程日开场")
            if day in s["days"]:
                require(self._carryover(day,e["at"]) or bool(s["days"][day].get("saved_position")), "该课程日已开场")
                self._activate_day(s,day,e["at"])
                return
        require(day not in s["days"] and (self.course_day_one or not s["day"] or day > s["day"]), "同日重复开场或日期倒退")
        for key in ("purpose", "product", "checkpoint"):
            field(p, key)
        s.update(day=day, phase="open", block=None, handoff=p["checkpoint"])
        s["days"][day] = {
            "opening": {**ID_fields(e), **p}, "opened_at": e["at"], "engaged_since": e["at"],
            "stopped_seconds": 0.0, "blocks": {}, "closed": None, "pauses": [], "reschedules": [],
        }
        if self.effective_clock:
            study_clock.initialize(s["days"][day])

    def _activate_day(self,s,day,stamp):
        saved=s["days"].get(day)
        if saved is None:
            s.update(day=None,phase="ready",block=None,handoff=None)
            return
        pos=saved.pop("saved_position",{})
        closed=saved.get("closed")
        if closed:
            saved.setdefault("prior_closures",[]).append(closed)
        saved.update(closed=None,engaged_since=stamp)
        s.update(day=day,phase="open",block=pos.get("block"),handoff=pos.get("handoff"))

    def _on_opening_choice(self,s,p,e):
        require(self.sprint or self.course_day_one=="2026-12-04", "只有冲刺课堂使用当日补学选择")
        opening=self.daily_opening(s,e["at"])
        require(opening["ask"], "今天没有待询问的补学选择")
        choice=field(p,"choice")
        require(choice in {"carryover","today"}, "学生须选择先补学或先上今天的课")
        field(p,"quote")
        field(p,"source_ref")
        if self.mode=="LIVE":
            require(p.get("choice_readback",{}).get("message")==p["source_ref"], "补学选择缺少学生原话回执")
        require(not self._protected(s), "正在作答的保护卷保持独立，中断按保护卷流程保存")
        current=s["days"].get(s["day"])
        if current and s["phase"] in {"open","paused"}:
            require(not current["active_study"], "选择课程前先核实并结束上一段计时")
            current["saved_position"]={"block":s["block"],"handoff":s["handoff"]}
            current.update(stopped_seconds=occupied(current,e["at"]),engaged_since=None)
        natural=date_at(e["at"])
        s.setdefault("opening_choices",{})[natural]={**ID_fields(e),**p}
        target=opening["unfinished"][0]["course_date"] if choice=="carryover" else natural
        self._activate_day(s,target,e["at"])

    def _on_study_start(self,s,p,e):
        require(self.effective_clock and s["block"],"学习时段仅属于新版已开始的具体活动")
        remaining=self._natural_remaining(s,e["at"]) if self.sprint else None
        study_clock.begin(s,self._dayblocks(s)[s["block"]],p,e,require,
                          course_day_clock=self.course_day_one=="2026-12-04")
        if self.sprint:
            require(remaining>0,"实际自然日已达到有效学习上限")
            span=s["days"][s["day"]]["active_study"]
            span["until"]=min(span["until"],plus(e["at"],remaining))

    def _on_study_stop(self,s,p,e):
        require(self.effective_clock,"旧版没有有效学习时段")
        study_clock.finish(s["days"][s["day"]],p,e,require)

    def _on_study_reconcile(self,s,p,e):
        require(self.effective_clock and p.get("date") in s["days"],"只能补核已发生的新版课堂日期")
        study_clock.reconcile(s["days"][p["date"]],p,e,require)

    def _dayblocks(self, s):
        day = s["days"][s["day"]]
        original = self.days[s["day"]]["blocks"]
        changes = day.get("reschedules",[])
        if not changes:
            return {b["id"]: b for b in original}
        latest = {m["block_id"]:m for m in changes}
        occupied_slots = {slot for m in changes for slot in m["slot_ids"]}
        insert = {m["first_slot"]:m for m in latest.values()}
        surplus={m["first_slot"]:m for m in changes if self.effective_clock and m["slot_minutes"]>m["target_minutes"]}
        result = {}
        for b in original:
            if b["id"] in insert:
                moved = self.source_blocks[insert[b["id"]]["block_id"]][0][1]
                result[moved["id"]] = moved
            if b["id"] in surplus:
                adjust=surplus[b["id"]]
                mins=adjust["slot_minutes"]-adjust["target_minutes"]
                block_id=("S17-FLEX-" if self.sprint else "V2-FLEX-")+str(adjust["revision"])
                result[block_id]={"id":block_id,"title":"用置换后的剩余学习时间复核实际原稿",
                                  "minutes":mins,"effectiveMinutes":mins,"role":"repair",
                                  "focusMode":"repair","reservationRemainder":True}
            if b["id"] not in occupied_slots and b["id"] not in latest:
                result[b["id"]] = b
        return result

    def _segment_days(self,s):
        day = s["days"][s["day"]]
        if any(x["block_id"] == s["block"] for x in day.get("reschedules",[])):
            return {d for d,h in s["days"].items() if s["block"] in h["blocks"]}
        return {s["day"]}

    def _reschedule_prerequisites(self,s,info,stamp):
        old_ids={b.get("activity"):b["id"] for d in self.days.values() for b in d["blocks"] if b.get("activity")}
        for dep,gap in info.get("prerequisites",{}).items():
            done=next(((d,h["blocks"][old_ids[dep]]) for d,h in s["days"].items()
                       if h["blocks"].get(old_ids.get(dep),{}).get("status")=="complete"),None)
            require(done, "改排保留原先修，尚未完成："+dep)
            if gap:
                old_day, block=done
                day=date_at(stamp) if self.course_day_one else s["day"]
                old_day=date_at(block["ended"]) if self.course_day_one and block.get("ended") else old_day
                actual=sum(old_day < d <= day for d in actual_study_dates(s) | {day})
                require((date.fromisoformat(day)-date.fromisoformat(old_day)).days >= gap and actual >= gap,
                        "改排不能提前复验的实际间隔："+dep)

    def _on_reschedule(self,s,p,e):
        target=field(p,"block_id")
        field(p,"reason")
        field(p,"source_ref")
        require(s["block"] is None and not self._protected(s), "收好当前活动后再安排，整卷期间不能调整")
        homes=self.source_blocks.get(target,[])
        require(len(homes)==1, "改排需要唯一的原活动编号")
        source_day,source=homes[0]
        require(self.sprint or not self.course_day_one or source_day!=self.course_day_one or s["day"]==self.course_day_one,
                "第1课程日未完活动须保留原课程身份")
        day=s["days"][s["day"]]
        previous=day["blocks"].get(target,{})
        require(source.get("activity") and (source_day < s["day"] or
                (source_day == s["day"] and previous.get("status")=="partial")),
                "此入口只接较早的普通原活动或本日明确未完的续段")
        require(not any(d["blocks"].get(target,{}).get("status")=="complete" for d in s["days"].values()),
                "已完整收尾的原活动不能重复领取时间")
        self._reschedule_prerequisites(s,source,e["at"])
        changes=day["reschedules"]
        prior=[m for m in changes if m["block_id"]==target]
        if prior:
            require(previous.get("status")=="partial" and previous.get("reschedule_event")==prior[-1]["event_id"],
                    "本日已有该活动的未使用预约")
        slots=p.get("slot_ids")
        require(unique(slots) and slots and target not in slots, "须列本日唯一且未占用的补救/可置换槽位")
        static={b["id"]:b for b in self.days[s["day"]]["blocks"]}
        reserved={sid for x in changes for sid in x["slot_ids"] + [x["block_id"]]}
        require(all(sid in static and sid not in day["blocks"] and sid not in reserved and
                    (static[sid]["role"] in {"repair","buffer"} or (self.effective_clock and static[sid].get("focusMode")) or
                     (static[sid].get("activity") and static[sid]["role"] in {"teaching","practice","review","retest"}))
                    for sid in slots), "所指槽位不是本日未使用的普通/补救活动，或已预约")
        order=list(static)
        positions=[order.index(sid) for sid in slots]
        require(not any(static[sid]["role"] in {"break","opening","closing","mock","continuation","examReview","blindGrading"}
                        for sid in order[min(positions):max(positions)+1]),
                "完整活动不得跨越短休、开收、整卷或逐题讲评拼凑位置")
        cost=self._cost(source)
        provided=sum(self._cost(static[sid]) for sid in slots)
        require(provided >= cost and self._used(day,e["at"])+cost*60<=self.daily_seconds,
                "须用本日足额未用位置支付原活动的完整设计时间，超额保未完")
        kept=[b for bid,b in self._dayblocks(s).items() if bid not in slots and bid!=target
              and bid not in day["blocks"] and b["role"]!="opening"]
        require(self._used(day,e["at"])/60+cost+sum(self._cost(x) for x in kept)<=self.daily_seconds/60+0.000001,
                "总占用不足以保住当日其他未开始活动和必要短休")
        first=next(b for b in static if b in slots)
        changes.append({**ID_fields(e),**p,"first_slot":first,"original_date":source_day,
                        "target_minutes":cost,"slot_minutes":provided})

    def _on_begin_block(self, s, p, e):
        block = field(p, "block_id")
        day = s["days"][s["day"]]
        changed=[m for m in day.get("reschedules",[]) if m["block_id"]==block]
        old=day["blocks"].get(block,{})
        carryover=self._carryover(s["day"],e["at"])
        reopening=old.get("status")=="partial" and (carryover or changed and old.get("reschedule_event")!=changed[-1]["event_id"])
        require(s["block"] is None and block in self._dayblocks(s) and (not old or reopening),
                "活动不在当日日表、已有活动或重复开始")
        info = self._dayblocks(s)[block]
        if self.sprint:
            require(not any(d["blocks"].get(block,{}).get("status")=="complete" for d in s["days"].values()),
                    "新版活动已经完整收尾，不重复登记")
            self._reschedule_prerequisites(s,info,e["at"])
        if carryover:
            opening=self.daily_opening(s,e["at"])
            require(opening["unfinished"] and opening["unfinished"][0]["blocks"][0]["id"]==block,
                    "补学按原课程顺序，从最早的未完活动接续")
        if changed:
            require(carryover or self._used(day,e["at"]) + self._cost(info)*60 <= self.daily_seconds, "实际剩余学习容量已不足该次预约")
            self._reschedule_prerequisites(s,info,e["at"])
        preceding = []
        for part in self._dayblocks(s).values():
            if part["id"] == block:
                break
            if part["role"] not in {"opening", "buffer"} and part["id"] not in day["blocks"]:
                preceding.append(part["id"])
        if preceding:
            field(p, "reorder_reason")
        if info["role"] in {"examReview","blindGrading"}:
            m = s["mocks"].get(str(info.get("year")), {})
            require(m.get("phase") == "sealed", "对应年份两份卷稿须先分别封存")
        day["blocks"][block] = {"status": "open", "role": info["role"], "began": e["at"],
            "earlier_unstarted": preceding, "reorder_reason": p.get("reorder_reason"), "contract":p.get("contract",{}),
            "reschedule_event":changed[-1]["event_id"] if changed else None,
            "reserved_minutes":changed[-1]["target_minutes" if self.effective_clock else "slot_minutes"] if changed else None,
            "occupied_at_start":self._used(day,e["at"])}
        if old:
            previous={k:v for k,v in old.items() if k not in {"contract","earlier_segments"}}
            day["blocks"][block]["earlier_segments"]=[*old.get("earlier_segments",[]),previous]
        s["block"] = block

    def _on_legacy_review(self, s, p, e):
        require(s["block"] == p["block_id"] and not self._protected(s), "当前活动不接收该旧稿复核")
        field(p,"reviewer")
        field(p,"source_ref")
        s["legacy_reviews"][e["event_id"]] = {**ID_fields(e), **p}

    def _check_sources(self, s):
        return [source for st in self._contract(s).get("stages", []) for m in st["materials"].values()
                if m["type"] == "answer" for source in m["sources"]]

    @staticmethod
    def _matches_source(a, src):
        return (src["blockId"] == a["block_id"] and a.get("write_stage_id") == src["writeStageId"]
                and bool(a["freeze_ids"]) and bool(a["output_ids"])
                and set(a["output_ids"]) <= set(src["outputKeys"]))

    def _checked_material(self, s, p, material):
        result, reviews, freezes = set(), set(), set()
        for src in material["sources"]:
            # 旧稿复习/补评与新稿核答都是本阶段证据，身份分别保存。
            legacy = [r for r in s["legacy_reviews"].values() if r["block_id"] == s["block"]
                      and r["stage_id"] == p["stage_id"] and r["material_id"] == p["material_id"]
                      and r["freeze_id"] == src["freezeId"]]
            if legacy:
                reviews.add(legacy[-1]["event_id"])
                freezes.add(legacy[-1]["freeze_id"])
                continue
            found = set()
            for aid,a in s["attempts"].items():
                if not self._matches_source(a,src) or not a["assessments"]:
                    continue
                ar = s["assessments"][a["assessments"][-1]]
                if ar["review_block"] != s["block"] or ar["day"] not in self._segment_days(s):
                    continue
                found.update(a["output_ids"])
                result.add(ar["event_id"])
                freezes.add(ar["freeze_id"])
            require(src["outputKeys"] and found >= set(src["outputKeys"]), "当前材料要求的具体原稿和全输出核答尚未齐备")
        require(result or reviews, "此反馈材料没有可绑定的实际核答")
        if p.get("attempt_id"):
            require(any(s["assessments"][x]["attempt_id"] == p["attempt_id"] for x in result), "反馈尝试不属于此材料")
        if p.get("legacy_review_id"):
            require(p["legacy_review_id"] in reviews,"旧核答凭据不能跨阶段或跨原稿")
        return {"assessment_ids":sorted(result), "legacy_review_ids":sorted(reviews),"freeze_ids":sorted(freezes)}

    def _on_delivery(self, s, p, e):
        block = field(p, "block_id")
        require(s["block"] == block and (not self._protected(s)) and
                self._dayblocks(s)[block]["role"] not in {"mock", "continuation", "break","examReview","blindGrading"},
                "发送记录须对应当前活动，封卷时只可通过整卷发放/收稿动作")
        for key in ("stage_id", "material_id", "source_ref"):
            field(p, key)
        scope = p.get("scope")
        require(scope in {"teacher_explanation", "student_prompt", "checked_feedback"}, "发送角色无效")
        record = {**ID_fields(e), **p}
        stage, material = self._material(s,p)
        if self._contract(s).get("stages"):
            require(stage and material, "发送材料须位于当前登记阶段")
            expected = {"teaching":"teacher_explanation","netQuestion":"student_prompt",
                        "neutralTimerAdministration":"student_prompt","answer":"checked_feedback"}.get(material["type"])
            require(expected == scope, "发送身份须与该材料在原登记中的角色一致")
        if scope == "checked_feedback":
            if material and material["sources"]:
                record.update(self._checked_material(s,p,material))
            else:
                eligible = {aid for aid, a in s["attempts"].items() if a["work_day"] == s["day"] and
                            a["work_block"] == block and a["assessments"]}
                aid = p.get("attempt_id")
                if aid is None and len(eligible) == 1:
                    aid = eligible.pop()
                else:
                    require(aid in eligible, "发送逐问反馈须绑定当前活动已核答的具体尝试")
                assessment = s["assessments"][s["attempts"][aid]["assessments"][-1]]
                record.update(attempt_id=aid, assessment_id=assessment["event_id"], freeze_id=assessment["freeze_id"])
        elif "attempt_id" in p:
            self._attempt(s, p)
        s["deliveries"].append(record)

    def _on_followup_delivery(self,s,p,e):
        require(s["block"]==field(p,"block_id") and not self._protected(s), "保护卷或非当前活动不能发追问讲解")
        for key in ("stage_id","material_id","question_message","source_ref","send_ticket"):
            field(p,key)
        proof=p.get("work_readback",{})
        require(proof.get("message")==p["source_ref"] and proof.get("freeze") and proof.get("ticket")==p["send_ticket"],
                "追问缺少已审版本和实际消息回执")
        s.setdefault("followup_deliveries",[]).append({**ID_fields(e),**p})

    @staticmethod
    def _signed_grade(s, year):
        m = s["mocks"].get(str(year), {})
        require(m.get("phase") == "sealed" and m.get("timed") and m.get("continuation") and
                m.get("grades") and m.get("grade_dispatches"),
                "须先分别封存本卷两份稿，收到其独立签回")
        grade = m["grades"][-1]
        require(grade.get("year") == year and grade.get("attempt_id") == m["attempt_id"] and
                grade.get("timed_hash") == m["timed"]["event_hash"] and
                grade.get("continuation_hash") == m["continuation"]["event_hash"] and
                grade.get("grader_run_id") and m["grade_dispatches"][-1].get("return_event") == grade["event_id"],
                "签回不能跨卷、跨尝试或跨封稿使用")
        return m,grade

    def _on_exam_feedback(self,s,p,e):
        block = field(p,"block_id")
        year = self._year(p)
        qid = field(p,"question_id")
        field(p,"source_ref")
        field(p,"note")
        require(s["block"] == block, "先进入本题计划讲评块")
        info = self._dayblocks(s)[block]
        require(info["role"] == "examReview" and info.get("year") == year and qid in questions(year) and
                info.get("reviewActivity") == "CHECK:" + qid, "讲评记录须对应实际块中该年该题")
        m,grade = self._signed_grade(s,year)
        def row(rows):
            found = [r for r in rows if r["question_id"] == qid]
            require(len(found)==1, "限时稿、续稿与评分必须一一绑定此题")
            return found[0]
        timed = row(m["timed"]["rows"])
        continued = row(m["continuation"]["rows"])
        signed = row(grade["rows"])
        qualified = self._qualified_paper(s,m)
        current = row(qualified["rows"])
        applies = {o["event_id"] for o in s["helps"]+s["exposures"] if o.get("year") == year
                   and o.get("question_id") in {"all",qid}}
        s["exam_feedback"].append({**ID_fields(e), **p, "attempt_id":m["attempt_id"],
            "review_activity":info["reviewActivity"],
            "timed_hash":m["timed"]["event_hash"], "continuation_hash":m["continuation"]["event_hash"],
            "timed_row_sha256":digest(timed), "continuation_row_sha256":digest(continued),
            "timed_draft_id":timed["draft_id"], "continuation_draft_id":continued["draft_id"],
            "grade_event":grade["event_id"], "grader_run_id":grade["grader_run_id"], "grader_id":grade["grader_id"],
            "packet_hash":grade["packet_hash"], "signed_question_sha256":digest(signed),
            "help":current["help"], "exposure":current["exposure"],
            "eligible_unassisted":current["help"] == current["exposure"] == "none",
            "qualification_refs":[ref for ref in qualified.get("qualification_refs",[]) if ref in applies]})

    def _complete_registered(self,s,stages):
        """原活动逐阶段核已发生的发送、冻稿与反馈。原件复习只替代同一旧稿的再写。"""
        active_days=self._segment_days(s)
        deliveries=[d for d in s["deliveries"] if d["block_id"]==s["block"] and d["day"] in active_days]
        used_old={rid for d in deliveries for rid in d.get("legacy_review_ids",[])}
        old_writes={s["legacy_reviews"][rid]["binding"]["writeStageId"] for rid in used_old}
        for stage in stages:
            sid=stage["id"]
            writing="write" in stage["kind"] and stage["outputs"]
            old=bool(writing and sid in old_writes)
            if writing and not old:
                covered={key for a in s["attempts"].values() if a["block_id"]==s["block"] and
                         a["day"] in active_days and a.get("write_stage_id")==sid and a["freeze_ids"]
                         for key in a["output_ids"]}
                require(covered >= set(stage["outputs"]), "本阶段尚缺全部输出对应的冻结原稿："+sid)
            for mid,mat in stage["materials"].items():
                sent=[d for d in deliveries if d["stage_id"]==sid and d["material_id"]==mid]
                if mat["type"]=="netQuestion" and old:
                    continue
                if mat["type"]=="answer":
                    binding=self._checked_material(s,{"stage_id":sid,"material_id":mid},mat)
                    require(any(d["scope"]=="checked_feedback" and
                                all(d.get(k)==v for k,v in binding.items()) for d in sent),
                            "本核答阶段尚未实际发送对应的逐问反馈："+sid)
                else:
                    scope={"teaching":"teacher_explanation","netQuestion":"student_prompt",
                           "neutralTimerAdministration":"student_prompt"}.get(mat["type"])
                    require(scope and any(d["scope"]==scope for d in sent),"本阶段尚无对应的实际发送："+sid)

    def _on_close_block(self, s, p, e):
        field(p, "note")
        field(p, "next")
        status = p.get("status")
        require(s["block"] and status in {"complete", "partial"}, "没有正在进行的活动或收尾状态无效")
        day = s["days"][s["day"]]
        block = day["blocks"][s["block"]]
        if status == "complete":
            plan_block = self._dayblocks(s)[s["block"]]
            if self.effective_clock and plan_block.get("focusMode"):
                marks=[m for m in s["assessments"].values() if m["day"]==s["day"] and m["review_block"]==s["block"]]
                require(marks,"强化块还没有本块实际冻结并逐项核过的产物，请保留未完")
                mode=plan_block["focusMode"]
                year=next((y for y in YEARS if str(y) in mode),None)
                if year:
                    m=s["mocks"].get(str(year),{})
                    signed={r["question_id"] for r in m["grades"][-1]["rows"]} if m.get("grades") else set()
                    reported={r["question_id"] for r in s["exam_feedback"] if r["year"]==year}
                    reviewed=signed & reported
                    cited=[a for a in marks if s["attempts"][a["attempt_id"]]["target_id"].split(":scope-")[0] in reviewed]
                    if cited:
                        block["focus_exam_source"]={"year":year,"grade_event":m["grades"][-1]["event_id"]}
                    else:
                        block["focus_fallback_reason"]=field(p,"fallback_reason")
                block["focus_assessment_ids"]=[m["event_id"] for m in marks]
            if block["role"] == "blindGrading":
                _,grade = self._signed_grade(s,plan_block["year"])
                block["grade_event"] = grade["event_id"]
            if block["role"] == "examReview":
                refs = [f["event_id"] for f in s["exam_feedback"] if f["day"] == s["day"] and
                        f["block_id"] == s["block"] and f["year"] == plan_block["year"] and
                        plan_block["reviewActivity"] == "CHECK:" + f["question_id"]]
                require(refs, "该年该题尚无实际讲评发送记录，请先保未完")
                block["exam_feedback_ids"] = refs
            attempts = [a for a in s["attempts"].values() if a["work_day"] == s["day"] and a["work_block"] == s["block"]]
            stages = self._contract(s).get("stages",[])
            if stages:
                self._complete_registered(s,stages)
            else:
                require(all(a["assessments"] for a in attempts), "原稿尚未冻结核答，请登记未完")
                if block["role"] == "practice":
                    require(attempts, "作答活动尚无实物核答，先保留未完")
                if block["role"] == "teaching":
                    require(attempts or any(x["day"] == s["day"] and x["block_id"] == s["block"]
                            and x["scope"] == "teacher_explanation" for x in s["deliveries"]),
                            "教学活动尚无实际讲解记录，先保留未完")
            if block["role"] in {"mock", "continuation"}:
                year = str(self.days[s["day"]].get("year"))
                phase = "timed" if block["role"] == "mock" else "continuation"
                require(s["mocks"].get(year, {}).get(phase), "对应卷稿尚未冻结")
        if self.effective_clock:
            study_clock.interrupt(day,e)
        block.update(status=status, ended=e["at"], note=p["note"], next=p["next"])
        s.update(block=None, handoff=p["next"])

    def _on_close_day(self, s, p, e):
        for key in ("summary", "next"):
            field(p, key)
        require(strings(p.get("unfinished")), "日结须列未完动作，可为空列表")
        day = s["days"][s["day"]]
        if self._carryover(s["day"],e["at"]):
            outstanding=next((row["blocks"] for row in self.daily_opening(s,e["at"])["unfinished"]
                              if row["course_date"]==s["day"]),[])
            require(not outstanding,"本课程日还有必要活动，保留原断点："+", ".join(b["id"] for b in outstanding))
        elif self._special_course(s["day"]):
            incomplete=[b["id"] for b in self._dayblocks(s).values() if b.get("activity") and self._cost(b)>0
                        and day["blocks"].get(b["id"],{}).get("status")!="complete"]
            label="第1课程日" if s["day"]==self.course_day_one else "第2课程日"
            require(not incomplete,label+"还有必要活动；保存断点并暂停，保留原课程日："+", ".join(incomplete))
        if s["block"]:
            require(p["unfinished"], "正在进行的活动必须列入未完")
            day["blocks"][s["block"]].update(status="partial", ended=e["at"], next=p["next"])
        for mock in s["mocks"].values():
            if mock["day"] == s["day"] and mock["phase"] != "sealed":
                require(p["unfinished"], "保护卷未封存阶段须列入未完")
                mock["phase"] = "interrupted"
        if self.effective_clock:
            study_clock.interrupt(day,e)
        seconds = occupied(day, e["at"])
        day.update(closed={**ID_fields(e), **p}, stopped_seconds=seconds, engaged_since=None)
        day["unstarted_block_ids"] = [b for b in self._dayblocks(s) if b not in day["blocks"]]
        s.update(phase="closed", block=None, handoff=p["next"])

    def _on_pause(self, s, p, e):
        require(p.get("reason") == "unrelated_leave", "仅学生明确离开处理无关事务时停计时")
        field(p, "quote")
        field(p, "source_ref")
        require(not any(m["day"] == s["day"] and m["phase"] in {"timed", "rest", "continuation"}
                        for m in s["mocks"].values()), "保护卷时钟含作答和必要休息，照实记中断")
        day = s["days"][s["day"]]
        if self.effective_clock:
            study_clock.interrupt(day,e)
        day["stopped_seconds"] = occupied(day, e["at"])
        day["engaged_since"] = None
        day["pauses"].append({**ID_fields(e), **p})
        s["phase"] = "paused"

    def _on_resume(self, s, p, e):
        require(s["phase"] == "paused", "当前未暂停")
        field(p, "quote")
        field(p, "source_ref")
        day = s["days"][s["day"]]
        day["pauses"][-1]["return"] = {**ID_fields(e), **p}
        day["engaged_since"] = e["at"]
        s["phase"] = "open"

    def _on_checkpoint(self, s, p, e):
        field(p, "source_ref")
        s["handoff"] = field(p, "next")

    def _on_coach_step(self,s,p,e):
        from lesson_control import register_step
        require(not self._protected(s), "保护卷期间不能执行普通教学")
        register_step(s,e,self._current_evidence(s))

    def _attempt(self, s, p, *, current=True, for_check=False):
        aid = field(p, "attempt_id")
        require(aid in s["attempts"], "须先绑定本轮真实任务和尝试")
        a = s["attempts"][aid]
        if current:
            current_block = s["day"] == a["work_day"] and s["block"] == a["work_block"]
            linked = for_check and s["block"] and any(self._matches_source(a, src) for src in self._check_sources(s))
            require(current_block or linked, "该尝试不属于当前活动或其精确核答来源")
        return a

    def _on_begin_attempt(self, s, p, e):
        aid = field(p, "attempt_id")
        target = field(p, "target_id")
        field(p, "source_ref")
        require(s["block"] and aid not in s["attempts"] and not any(aid == m["attempt_id"] for m in s["mocks"].values()),
                "须在当日已开始的活动中新建唯一尝试")
        role = self._dayblocks(s)[s["block"]]["role"]
        require(role not in {"mock", "continuation", "break", "opening", "closing"}, "该活动不发普通任务")
        require(not self._protected(s), "保护卷封存前禁止另行发题或核答")
        for year in YEARS:
            if target.startswith(f"index-{year}-"):
                require(s["mocks"].get(str(year), {}).get("phase") == "sealed", "保护卷目标尚未完成两次封存")
        require(unique(p.get("output_ids")) and p["output_ids"], "须列出来源支持的所有预期输出")
        work_mode = p.get("work_mode", "unknown")
        require(work_mode in {"independent", "guided", "unknown"}, "须区分独写、跟写和待核身份")
        novelty = p.get("novelty", "unknown")
        require(novelty in {"unknown", "seen", "reviewed_unseen"}, "题面曝光身份无效")
        if self.sprint and p.get("assessment_version"):
            from budget_assessment import COURSE_BLOCK, INCIDENT, TARGET, VERSION
            expected="reviewed_unseen" if p.get("intent")=="initial" else "seen"
            require((s["block"],target,p["assessment_version"],novelty)==(COURSE_BLOCK,TARGET,VERSION,expected)
                    and p.get("history_ref")==INCIDENT+":"+VERSION,"首课未见核验的版本或接触证据不符")
        if novelty == "reviewed_unseen":
            field(p, "history_ref")
        correction = p.get("corrects_assessment")
        if correction is not None:
            previous_mark = s["assessments"].get(correction)
            require(previous_mark is not None and
                    s["attempts"][previous_mark["attempt_id"]]["target_id"] == target,
                    "修正稿须引用同一目标的既有核答")
            field(p, "correction_action")
            require(novelty != "reviewed_unseen", "已核任务的修正不能作陌生题")
        else:
            require("correction_action" not in p, "修正过程缺少原判编号")
        cycle=p.get("cycle_id")
        if cycle is not None:
            from lesson_control import start_attempt
            stage=next((st for st in self._contract(s).get("stages",[]) if st["id"]==p.get("write_stage_id")),None)
            start_attempt(self,s,p,stage,self._current_evidence(s),natural_date=date_at(e["at"]))
        else:
            require(not {"intent","prompt_event","baseline_id","changed_condition"}.intersection(p),
                    "没有教学轮次的作答不能带受控身份")
        s["attempts"][aid] = {
            **ID_fields(e), "target_id": target, "output_ids": p["output_ids"], "source_ref": p["source_ref"],
            "novelty": novelty, "history_ref": p.get("history_ref"), "block_id": s["block"],
            "work_mode": work_mode, "bound_outputs": p["bound_outputs"],
            "write_stage_id":p.get("write_stage_id"),
            "corrects_assessment":correction, "correction_action":p.get("correction_action"),
            "day": s["day"], "work_day": s["day"], "work_block": s["block"], "carries": [],
            "draft_ids": [], "freeze_ids": [], "assessments": [], "help": [], "exposure": [],
        }
        if cycle is not None:
            s["attempts"][aid].update({k:p[k] for k in ("cycle_id","intent","prompt_event","baseline_id","changed_condition") if k in p})
            s["lessons"][cycle]["attempts"].append(aid)
        if p.get("assessment_version"):
            s["attempts"][aid]["assessment_version"]=p["assessment_version"]
        if self.effective_clock:
            # A reviewed changed-condition prompt can reuse its mother's output IDs.
            # Only the registered independent variant stage can supply this distinct identity.
            variant=next((st["id"] for st in self._contract(s).get("stages",[])
                          if st["kind"]=="complete-condition-variant-write" and st["id"]==p.get("write_stage_id")),None)
            s["attempts"][aid]["variant_stage"]=variant

    @staticmethod
    def _current_evidence(s):
        result = {}
        current = {a["assessments"][-1] for a in s["attempts"].values() if a["assessments"]}
        for key,mark in s["assessments"].items():
            if key not in current:
                continue
            aid = mark["attempt_id"]
            a = s["attempts"][aid]
            later = [o for o in a["help"] + a["exposure"] if o["revision"] > mark["revision"]
                     and o.get("before_submission") is True and o["level"] in {"hint","solution","unknown","seen"}]
            claim = mark["claim"]
            if any(o["level"] != "seen" for o in later):
                claim = "observed"
            elif claim == "transfer" and later:
                claim = "independent"
            if claim in {"transfer","retained"}:
                base = s["assessments"][mark["baseline_id"]]
                inherited = result.get(base["attempt_id"],{})
                if inherited.get("assessment_id") != mark["baseline_id"] or inherited.get("claim") == "observed":
                    claim = "independent"
            result[aid] = {"claim":claim,"recorded_claim":mark["claim"],"assessment_id":key,
                           "target_id":a["target_id"],"source_refs":[o["event_id"] for o in later]}
        return result

    def _on_carry_attempt(self, s, p, e):
        a = self._attempt(s, p, current=False)
        require(s["block"] and (s["day"], s["block"]) != (a["work_day"], a["work_block"]),
                "先开启本日接续活动，再引用旧尝试")
        require(not self._protected(s) and self._dayblocks(s)[s["block"]]["role"] not in
                {"mock", "continuation", "break", "opening", "closing"}, "当前阶段不能接续普通作答")
        if self._contract(s):
            same_resumed=(s["block"]==a["block_id"] and a["day"] in self._segment_days(s) and
                          any(st["id"]==a.get("write_stage_id") for st in self._contract(s)["stages"]))
            require(same_resumed or any(self._matches_source(a,src) for src in self._check_sources(s)),
                    "登记内的其他活动不能借用该尝试；只可进入其精确核答阶段")
        field(p, "reason")
        field(p, "source_ref")
        a["carries"].append({**ID_fields(e), **p, "from_day": a["work_day"], "from_block": a["work_block"]})
        a.update(work_day=s["day"], work_block=s["block"])

    def _on_draft(self, s, p, e):
        a = self._attempt(s, p)
        text, attachments = self._raw(p)
        field(p, "source_ref")
        require(not a["freeze_ids"], "本次稿已冻结；改稿请新建尝试并保留旧稿")
        s["drafts"][e["event_id"]] = {
            **ID_fields(e), "attempt_id": p["attempt_id"], "text": text, "attachments": attachments,
            "source_ref": p["source_ref"], "content_sha256": digest([text, attachments]),
            "receive_phase": s["phase"],
        }
        a["draft_ids"].append(e["event_id"])

    @staticmethod
    def _raw(p):
        text = p.get("text", "")
        artifacts = p.get("attachments", [])
        require(isinstance(text, str) and (text.strip() or artifacts), "请保留实际文字或附件")
        return text, artifacts

    @staticmethod
    def _protected(s):
        return any(m["day"] == s["day"] and m["phase"] in {"timed", "rest", "continuation"}
                   for m in s["mocks"].values())

    def _observation(self, s, p, e, name):
        level = field(p, "level")
        allowed = {"request", "clarification", "hint", "solution", "unknown"} if name == "help" else {
            "seen", "hint", "solution", "unknown", "clarification"}
        require(level in allowed, "帮助/接触的性质未识别")
        for key in ("text", "source_ref"):
            field(p, key)
        require("before_submission" not in p or type(p["before_submission"]) is bool,
                "补记帮助须明确针对交卷前还是交卷后")
        obs = {**ID_fields(e), **p}
        if "year" in p:
            require("attempt_id" not in p, "卷面观察与普通尝试只能绑定其一")
            year = self._year(p)
            qid = p.get("question_id", "all")
            require(qid == "all" or qid in questions(year), "卷面题号与年份不符")
            obs["question_id"] = qid
            if "before_submission" not in p:
                m = s["mocks"].get(str(year))
                if m and m["timed"] and level in {"seen", "hint", "solution", "unknown"}:
                    # 后补的消息没有说明何时发生：当前资格待核，保持原封稿及签回原样。
                    obs["timing_unknown"] = True
        else:
            late = p.get("before_submission") is True and self._attempt(s,p,current=False)["freeze_ids"]
            self._attempt(s, p, current=not late, for_check=True)[name].append(obs)
        s["helps" if name == "help" else "exposures"].append(obs)

    def _on_help(self, s, p, e):
        self._observation(s, p, e, "help")

    def _on_exposure(self, s, p, e):
        self._observation(s, p, e, "exposure")

    def _on_freeze(self, s, p, e):
        a = self._attempt(s, p)
        did = field(p, "draft_id")
        field(p, "source_ref")
        require(not a["freeze_ids"] and a["draft_ids"] and a["draft_ids"][-1] == did,
                "最终交卷须绑定该尝试当前原稿，保留所有半稿")
        d = s["drafts"][did]
        s["freezes"][e["event_id"]] = {
            **ID_fields(e), "attempt_id": p["attempt_id"], "draft_id": did, "event_hash": e["hash"],
            "content_sha256": d["content_sha256"], "source_ref": p["source_ref"],
        }
        a["freeze_ids"].append(e["event_id"])

    @staticmethod
    def _actual_evidence(quote, raw):
        if isinstance(quote, str) and quote.strip():
            if quote in raw["text"]:
                return True
            for item in raw["attachments"]:
                prefix = "attachment:" + item["sha256"] + "#"
                if quote.startswith(prefix) and quote[len(prefix):].strip():
                    return True
        return False

    def _on_assess(self, s, p, e):
        require(not self._protected(s), "整卷两个稿件须先分别封存")
        a = self._attempt(s, p, for_check=True)
        require(not a.get("cycle_id") or e["kind"]=="lesson_grade", "受控任务须使用实际普通独评签回")
        fid = field(p, "freeze_id")
        field(p, "reviewer")
        field(p, "source_ref")
        require(fid in a["freeze_ids"], "核答绑定的冻结稿不属于本尝试")
        previous = a["assessments"][-1] if a["assessments"] else None
        require(p.get("supersedes") == previous, "修订判断须引用原判编号；原判永存")
        frozen = s["freezes"][fid]
        contract = self._contract(s)
        if a.get("bound_outputs") == "reviewed_registry" and contract and a.get("write_stage_id"):
            require(any(self._matches_source(a,src) for src in self._check_sources(s)),
                    "本块尚不是该真实写阶段的核答；原稿保留")
        raw = s["drafts"][frozen["draft_id"]]
        rows = p.get("outputs")
        require(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), "须逐输出核答")
        ids = [r.get("id") for r in rows]
        require(unique(ids) and set(ids) == set(a["output_ids"]), "核答须与冻结任务的全部输出一一对应")
        for row in rows:
            result = row.get("result")
            require(result in {"correct", "incorrect", "missing", "unclear"}, "逐输出判断无效")
            require(set(row) <= {"id", "result", "evidence", "reason", "error_type"}, "逐输出有未知字段")
            field(row, "reason")
            if result in {"correct", "incorrect"}:
                require(self._actual_evidence(row.get("evidence"), raw), "正确/错误须能定位到原稿原文或原件位置")
            if row.get("error_type") is not None:
                require(result == "incorrect" and isinstance(row["error_type"], str) and row["error_type"].strip(),
                        "未答或待核不能登记学生错因")
        if self.effective_clock:
            mistakes=[row for row in rows if row["result"]=="incorrect"]
            if mistakes:
                first=field(p,"first_error_output")
                require(first in {row["id"] for row in mistakes}, "首处错误须指向实际核错的输出")
                for row in mistakes:
                    field(row,"error_type")
            else:
                require("first_error_output" not in p, "未核出错误时不能登记首错")
        claim = p.get("claim")
        require(claim in {"observed", "independent", "retained", "transfer"}, "只登记本次证据对应的身份")
        if claim != "observed":
            require(a["work_mode"] == "independent" and a["bound_outputs"] in {"TEST", "reviewed_registry"},
                    "跟写、身份未核或只定位部分输出的稿只保本次观察")
            require(all(r["result"] == "correct" for r in rows), "独立完整证据须全部输出核清")
            # 分界取实际交卷冻结；交卷后的讲评不撤掉此前独立身份。
            require(not any(o["level"] in {"hint", "solution", "unknown"} and
                            (o["revision"] <= frozen["revision"] or o.get("before_submission") is True)
                            for o in a["help"] + a["exposure"]),
                    "受助或帮助不明的稿保留逐输出观察")
        if claim in {"retained", "transfer"}:
            bid = field(p, "baseline_id")
            require(bid in s["assessments"], "缺少本账真实核答的独立完整基线")
            base = s["assessments"][bid]
            ba = s["attempts"][base["attempt_id"]]
            require(ba["assessments"][-1] == bid and base["claim"] != "observed" and ba is not a and
                    not any(o["revision"] > base["revision"] and o.get("before_submission") is True
                            and o["level"] in {"hint", "solution", "unknown"} for o in ba["help"] + ba["exposure"]),
                    "基线须为另一尝试的当前有效独立核答")
            require(second(base["at"], a["at"]) >= 0, "基线核答晚于本次作答起点")
            if claim == "retained":
                require(a["target_id"] == ba["target_id"] and a.get("variant_stage")==ba.get("variant_stage")
                        and set(a["output_ids"]) == set(ba["output_ids"]),
                        "保持只对同一目标的完整输出")
                first = base.get("natural_date",base["day"])
                next_date = a.get("natural_date",a["day"])
                interval = (date.fromisoformat(next_date)-date.fromisoformat(first)).days
                actual_days = actual_study_dates(s)
                used = [d for d in actual_days if first < d <= next_date]
                require(interval >= 2 and len(used) >= 2, "自然日和实际学习日的两个间隔都须达到2")
            else:
                field(p, "changed_condition")
                variant=a.get("variant_stage")
                new_problem=(a["target_id"]!=ba["target_id"]) if not variant else (
                    a["target_id"]==ba["target_id"] and not ba.get("variant_stage"))
                require(new_problem and a["novelty"] == "reviewed_unseen" and
                        not any(x is not a and x["target_id"]==a["target_id"] and x.get("variant_stage")==variant
                                for x in s["attempts"].values()),
                        "迁移须核本次新题接触史及实际变化条件")
                require(not any(o["level"] == "seen" for o in a["exposure"]), "已见任务不能记未见迁移")
        s["assessments"][e["event_id"]] = {**ID_fields(e), **p, "draft_sha256": raw["content_sha256"],
                                           "review_block":s["block"]}
        a["assessments"].append(e["event_id"])

    def _on_lesson_grade(self,s,p,e):
        from ordinary_review import checked,packet
        a=self._attempt(s,p,for_check=True)
        require(a.get("cycle_id") and not a["assessments"] and not self._protected(s), "普通独评不属于尚待核答的受控任务")
        request,_=packet(self,s,p["attempt_id"])
        review=p["review"]
        require(review["packet"]==request["request_id"], "原题、冻结稿或核答材料绑定出现分歧")
        raw=s["drafts"][s["freezes"][request["freeze"]]["draft_id"]]
        try:
            status,rows=checked(request,review["witnesses"],s["authorization"]["teacher_id"],
                originals=lambda text:self._actual_evidence(text,raw))
        except (ValueError,KeyError,TypeError,AttributeError) as error:
            status,rows="unverified",None
            issue=str(error)
        else:
            issue=None
        s.setdefault("lesson_reviews",{})[e["event_id"]]={**ID_fields(e),"attempt_id":p["attempt_id"],
            "freeze_id":request["freeze"],"status":status,"issue":issue,"packet":request["request_id"]}
        if status!="agree":
            return
        observed=any(x["result"]!="correct" for x in rows) or a["work_mode"]!="independent" or any(
            o["level"] in {"hint","solution","unknown"} and (o["revision"]<=s["freezes"][request["freeze"]]["revision"]
            or o.get("before_submission") is True) for o in a["help"]+a["exposure"])
        assessment={"attempt_id":p["attempt_id"],"freeze_id":request["freeze"],
                    "reviewer":" / ".join(w["session"] for w in review["witnesses"]),
                    "source_ref":request["request_id"],"outputs":rows,
                    "claim":"observed" if observed else {"retention":"retained","transfer":"transfer"}.get(a["intent"],"independent")}
        if assessment["claim"] in {"retained","transfer"}:
            baseline=a["baseline_id"]
            base=s["assessments"][baseline]
            if self._current_evidence(s).get(base["attempt_id"],{}).get("claim") in {"independent","retained","transfer"} and not (
                a["intent"]=="transfer" and any(o["level"]=="seen" for o in a["exposure"])):
                assessment["baseline_id"]=baseline
                if a["intent"]=="transfer":
                    assessment["changed_condition"]=a["changed_condition"]
            else:
                assessment["claim"]="independent"
        wrong=next((x for x in rows if x["result"]=="incorrect"),None)
        if wrong:
            assessment["first_error_output"]=wrong["id"]
        self._on_assess(s,assessment,e)

    @staticmethod
    def _year(p):
        year = p.get("year")
        require(type(year) is int and year in YEARS, "独立卷仅含2019和2023")
        return year

    def _mock(self, s, p):
        year = self._year(p)
        m = s["mocks"].get(str(year))
        require(m is not None and m["day"] == s["day"], "须绑定当日已正式发放的该年卷")
        return m

    def _on_mock_start(self, s, p, e):
        year = self._year(p)
        key = str(year)
        aid = field(p, "attempt_id")
        for k in ("source_ref", "teacher_id", "history_ref"):
            field(p, k)
        require(p.get("prior_exposure") in {"none", "present", "unknown"}, "须记录已核或未知的以往卷面曝光")
        require(p.get("help_status", "unknown") in {"none", "present", "unknown"}, "须记录已知帮助边界")
        plan = self.days[s["day"]]
        require(plan.get("year") == year and s["block"] and self._dayblocks(s)[s["block"]]["role"] == "mock"
                and key not in s["mocks"] and aid not in s["attempts"]
                and not any(m["attempt_id"] == aid for m in s["mocks"].values()),
                "整卷须在对应年份的限时活动首次实际发卷时启动")
        needed = (180 + 10 + (44 if year == 2019 else 9)) * 60
        effective_needed=needed-(600 if self.effective_clock else 0)
        require(self._used(s["days"][s["day"]], e["at"]) + effective_needed <= self.daily_seconds and
                date_at(plus(e["at"], needed)) == s["day"], "当日余时不足以支付两次作答和必要短休")
        s["mocks"][key] = {
            "year": year, "attempt_id": aid, "day": s["day"], "phase": "timed", "teacher_id": p["teacher_id"],
            "prior_exposure": p["prior_exposure"], "history_ref": p["history_ref"],
            "help_status": p.get("help_status", "unknown"), "start": e["at"], "timed_due": plus(e["at"], 10800),
            "versions": [], "timed": None, "continuation": None, "grades": [], "grade_dispatches": [],
        }

    def _on_mock_draft(self, s, p, e):
        m = self._mock(s, p)
        qid = field(p, "question_id")
        field(p, "source_ref")
        require(qid in questions(m["year"]) and m["phase"] in {"timed", "rest", "continuation"},
                "实际卷年、题号或收卷阶段不符")
        text, artifacts = self._raw(p)
        phase = m["phase"]
        if phase == "timed" and second(e["at"], m["timed_due"]) < 0:
            phase = "late_timed"
        if phase == "continuation" and second(e["at"], m["continuation_due"]) < 0:
            phase = "late_continuation"
        m["versions"].append({
            **ID_fields(e), "question_id": qid, "text": text, "artifacts": artifacts,
            "source_ref": p["source_ref"], "content_sha256": digest([text, artifacts]), "phase": phase,
        })

    @staticmethod
    def _flag(baseline, records, qid, year, due):
        levels = {r["level"] for r in records if r.get("year") == year and r["question_id"] in {"all", qid}
                  and second(r["at"], due) >= 0}
        if baseline == "present" or levels.intersection({"hint", "solution", "seen"}):
            return "present"
        if baseline == "unknown" or "unknown" in levels:
            return "unknown"
        return "none"

    def _paper(self, s, m, e, kind):
        due = m["timed_due"] if kind == "timed" else m["continuation_due"]
        rows = []
        for qid in questions(m["year"]):
            versions = [x for x in m["versions"] if x["question_id"] == qid and x["phase"] == kind]
            last = versions[-1] if versions else {}
            rows.append({
                "question_id": qid, "text": last.get("text", ""), "artifacts": last.get("artifacts", []),
                "draft_id": last.get("event_id"), "received_at": last.get("at"), "source_ref": last.get("source_ref"),
                "help": self._flag(m["help_status"], s["helps"], qid, m["year"], due),
                "exposure": self._flag(m["prior_exposure"], s["exposures"], qid, m["year"], due),
            })
        return {"year": m["year"], "kind": kind, "event_hash": e["hash"], "attempt_id": m["attempt_id"],"revision":e["revision"],
                "teacher_id": m["teacher_id"], "frozen_at": e["at"], "cutoff_at": due, "rows": rows}

    def _qualified_paper(self, s, m, *, through_revision=None):
        """保持限时稿的原封字节；派卷按该次派发以前真实补报的帮助/曝光资格。"""
        paper = deepcopy(m["timed"])
        due = paper["cutoff_at"]
        marks = []
        for kind, entries in (("help", s["helps"]), ("exposure", s["exposures"])):
            for obs in entries:
                if obs.get("year") != m["year"] or (second(due, obs["at"]) <= 0 and obs["revision"] <= paper["revision"]):
                    continue
                if through_revision is not None and obs["revision"] > through_revision:
                    continue
                if obs.get("before_submission") is not True and not obs.get("timing_unknown"):
                    continue
                if obs["level"] not in {"hint", "solution", "seen", "unknown"}:
                    continue
                marks.append((obs,kind))
        for obs, kind in sorted(marks,key=lambda pair:pair[0]["revision"]):
            for row in paper["rows"]:
                if obs["question_id"] in {"all",row["question_id"]} and row[kind] != "present":
                    row[kind] = "unknown" if obs["level"] == "unknown" or obs.get("timing_unknown") else "present"
            paper.setdefault("qualification_refs", []).append(obs["event_id"])
        return paper

    def _on_mock_timed_freeze(self, s, p, e):
        m = self._mock(s, p)
        field(p, "source_ref")
        require(m["phase"] == "timed" and second(m["timed_due"], e["at"]) >= 0,
                "在180分钟截止后按收稿时钟冻结，迟交版本单列")
        m["timed"] = self._paper(s, m, e, "timed")
        m.update(phase="rest", rest_until=plus(e["at"], 600))

    def _on_mock_continue(self, s, p, e):
        m = self._mock(s, p)
        field(p, "source_ref")
        require(m["phase"] == "rest" and second(m["rest_until"], e["at"]) >= 0 and s["block"]
                and self._dayblocks(s)[s["block"]]["role"] == "continuation", "限时稿冻结并实际休息10分钟后进入续作活动")
        window = 44 if m["year"] == 2019 else 9
        m.update(phase="continuation", continuation_start=e["at"], continuation_due=plus(e["at"], window * 60))

    def _on_mock_final_freeze(self, s, p, e):
        m = self._mock(s, p)
        field(p, "source_ref")
        require(m["phase"] == "continuation" and second(m["continuation_due"], e["at"]) >= 0,
                "请依2019卷44分钟、2023卷9分钟的独立续作窗口冻结")
        m["continuation"] = self._paper(s, m, e, "continuation")
        m["phase"] = "sealed"

    def _on_mock_grade_dispatch(self, s, p, e):
        m = s["mocks"].get(str(self._year(p)), {})
        require(m.get("phase") == "sealed" and not m["grades"], "先核本卷封稿和已存在的阅卷记录")
        m["grade_dispatches"].append({**ID_fields(e), **p, "status": "pending"})

    def _on_mock_grade_failure(self, s, p, e):
        dispatch = s["mocks"][str(self._year(p))]["grade_dispatches"][-1]
        require(dispatch["request_id"] == p["request_id"] and dispatch["status"] == "pending", "阅卷故障的派发身份不符")
        dispatch.update(status="unsigned", issue=p["issue"], issue_event=e["event_id"])

    def _on_mock_grade(self, s, p, e):
        year = self._year(p)
        m = s["mocks"].get(str(year))
        require(m and m["phase"] == "sealed", "整卷限时及续稿均须封存")
        grader = field(p, "grader_id")
        r = p["receipt"]
        require(grader != m["teacher_id"] and r.get("grader_id") == grader and r.get("year") == year
                and r.get("attempt_id") == m["attempt_id"] and r.get("timed_hash") == m["timed"]["event_hash"]
                and r.get("continuation_hash") == m["continuation"]["event_hash"] and r.get("packet_hash"),
                "独立评分回执未绑定本年封稿")
        require(not m["grades"] and m["grade_dispatches"], "本卷已有独评或缺少真实派发")
        dispatch = m["grade_dispatches"][-1]
        require(dispatch["request_id"] == e["event_id"] and dispatch["grader_id"] == grader and
                dispatch["packet_hash"] == r["packet_hash"], "签回与实际派发不一致")
        require(not any(g["grader_run_id"] == r["grader_run_id"] for mock in s["mocks"].values()
                        for g in mock["grades"]), "同一阅卷会话不可跨卷重复签回")
        dispatch.update(status="signed", return_event=e["event_id"])
        m["grades"].append({**ID_fields(e), **r})

    def verify(self):
        """独立读回全部事件链以及原件的 SHA-256，核查每个附件引用。"""
        require(self.path.is_file(), "账本尚未建立")
        with self._reader() as db:
            require(tuple(db.execute("PRAGMA integrity_check").fetchone()) == ("ok",), "数据库完整性核验失败")
            state, _, _ = self._load(db)
            actual = {}
            for row in db.execute("SELECT sha, bytes FROM originals"):
                require(hashlib.sha256(row[1]).hexdigest() == row[0], "原件摘要不符")
                actual[row[0]] = len(row[1])
            for row in db.execute("SELECT payload FROM events WHERE kind IN ('draft','mock_draft')"):
                for ref in json.loads(row[0]).get("attachments", []):
                    require(actual.get(ref["sha256"]) == ref["size"], "原稿引用缺失")
            return {"mode": self.mode, "plan_sha256": self.plan_hash, "revision": state["revision"],
                    "head_hash": state["head_hash"], "originals": len(actual)}

    def backup(self, new_path):
        """备份到新路径；同时有现行写入时，SQLite 取得一致快照。"""
        require(self.path.is_file(), "账本尚未建立")
        dest = Path(new_path).resolve()
        require(dest != self.path.resolve(), "副本须使用新路径")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb"):
            pass
        try:
            with self._reader() as source, closing(sqlite3.connect(dest)) as replica:
                self._load(source)
                source.backup(replica)
            candidate = object.__new__(Journal)
            candidate.__dict__ = {**self.__dict__, "path": dest}
            report = candidate.verify()
            return {**report, "path": str(dest)}
        except Exception:
            # 留下失败的副本供诊断；它不会变为当前工作库。
            raise

    @classmethod
    def restore(cls, backup_path, new_path, plan, *, sandbox=False, source_root=None):
        origin = cls(backup_path, plan, sandbox=sandbox, source_root=source_root)
        origin.verify()
        return origin.backup(new_path)


FIELDS = {
    "coach_step":{"cycle_id","step","target_id","knowledge","starting_point","student_text",
                  "source_ref","note","delivery_id","ready"},
    "lesson_grade":{"attempt_id"},
    "followup_delivery":{"block_id","stage_id","material_id","question_message","source_ref","send_ticket","work_readback"},
    "study_start": {"block_id","study_mode","source_ref"},
    "study_stop": {"start_event","end_at","disposition","source_ref"},
    "study_reconcile": {"date","start_event","began","ended","source_ref"},
    "authorize": {"quote", "source_ref", "teacher_id"},
    "open_day": {"date", "purpose", "product", "checkpoint"},
    "opening_choice": {"choice", "quote", "source_ref"},
    "begin_block": {"block_id", "reorder_reason"},
    "reschedule": {"block_id","slot_ids","reason","source_ref"},
    "delivery": {"block_id", "stage_id", "material_id", "scope", "source_ref", "attempt_id","legacy_review_id","send_ticket","work_readback"},
    "legacy_review": {"block_id","stage_id","material_id","freeze_id","reviewer","source_ref","outputs","mode"},
    "exam_feedback": {"block_id","year","question_id","source_ref","note"},
    "close_block": {"status", "note", "next","fallback_reason"},
    "close_day": {"summary", "unfinished", "next"},
    "pause": {"reason", "quote", "source_ref"},
    "resume": {"quote", "source_ref"},
    "checkpoint": {"next", "source_ref"},
    "begin_attempt": {"attempt_id", "target_id", "output_ids", "source_ref", "novelty", "history_ref", "work_mode","write_stage_id","corrects_assessment","correction_action",
                      "cycle_id","intent","prompt_event","baseline_id","changed_condition"},
    "carry_attempt": {"attempt_id", "source_ref", "reason"},
    "draft": {"attempt_id", "text", "source_ref", "attachments"},
    "help": {"attempt_id", "year", "question_id", "level", "text", "source_ref", "before_submission"},
    "exposure": {"attempt_id", "year", "question_id", "level", "text", "source_ref", "before_submission"},
    "freeze": {"attempt_id", "draft_id", "source_ref"},
    "assess": {"attempt_id", "freeze_id", "reviewer", "source_ref", "outputs", "claim", "supersedes",
               "baseline_id", "changed_condition","first_error_output"},
    "mock_start": {"year", "attempt_id", "teacher_id", "source_ref", "history_ref", "prior_exposure", "help_status"},
    "mock_draft": {"year", "question_id", "text", "source_ref", "attachments"},
    "mock_timed_freeze": {"year", "source_ref"},
    "mock_continue": {"year", "source_ref"},
    "mock_final_freeze": {"year", "source_ref"},
    "mock_grade": {"year", "grader_id","retry_reason"},
    "mock_grade_dispatch": {"year", "grader_id", "request_id", "packet_hash", "retry_reason"},
    "mock_grade_failure": {"year", "grader_id", "request_id", "issue"},
}
