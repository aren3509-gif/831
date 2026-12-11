"""Authenticated, single-ledger HTTP service for isolated 831 remote acceptance."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
RELEASE = HERE.parent / "831远程接续"
sys.path[:0] = [str(RELEASE / "运行快照"), str(RELEASE)]
from journal import Journal, JournalError, grader_lock
from learner_instruction import STANDARD
from remote_render import diagram
from sprint_runtime import FIRST_DAY, NAMESPACE, runtime_plan
from storage import machine_home
from teacher_render import render_page


ACTORS = {"work", "claude"}
ROLES = (*sorted(ACTORS), "learner", "operator")
WRITE_KINDS = {"begin_attempt", "draft", "freeze", "help", "checkpoint", "study_start", "study_stop"}
ID = re.compile(r"TEST-[A-Za-z0-9_-]{1,100}\Z")
FIXTURE_BLOCK = "S17-TEST-HOSTED"
MATERIAL_ID = "TEST-REMOTE-DISPLAY"
BODY = r"隔离试教页。两项相加为 \(3+4=7\)。"
IMAGE = diagram()
IMAGE_SPEC = {"path": "test-chart.png", "alt": "隔离图件", "sha256": hashlib.sha256(IMAGE).hexdigest()}
REQUEST_LIMIT = 12 * 1024 * 1024
ATTACHMENT_LIMIT = 8 * 1024 * 1024


class Fault(ValueError):
    def __init__(self, status, tag):
        super().__init__(tag)
        self.status = status
        self.tag = tag


def demand(condition, status, tag):
    if not condition:
        raise Fault(status, tag)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def checked_int(body, name):
    value = body.get(name)
    demand(type(value) is int and value >= 0, 400, "bad_" + name)
    return value


def event_id(body, name):
    value = body.get(name)
    demand(isinstance(value, str) and ID.fullmatch(value), 400, "bad_" + name)
    return value


def test_plan():
    plan = runtime_plan()
    plan["days"][0].update(
        blocks=[{"id": FIXTURE_BLOCK, "title": "隔离流程", "role": "repair",
                 "minutes": 20, "effectiveMinutes": 20, "prerequisites": {}}],
        minutes=20, effectiveMinutes=20, nonStudyMinutes=0,
    )
    return plan


def make_book(root, clock=None):
    root = root.resolve()
    demand(not root.is_relative_to(machine_home().resolve()), 403, "personal_live_storage_forbidden")
    plan = test_plan()
    path = root / "test-journal.sqlite3"
    start = time.monotonic()
    baseline = datetime.fromisoformat(FIRST_DAY + "T10:00:00+08:00")
    journal = Journal(path, plan, sandbox=True, clock=clock or (lambda: baseline + timedelta(seconds=time.monotonic() - start)))
    if not path.exists():
        for event, kind, values in [
            ("TEST-auth", "authorize", {"quote": "正式开课", "teacher_id": "TEST-only", "source_ref": "TEST-fixture"}),
            ("TEST-open", "open_day", {"date": FIRST_DAY, "purpose": "TEST", "product": "TEST", "checkpoint": FIXTURE_BLOCK}),
            ("TEST-begin", "begin_block", {"block_id": FIXTURE_BLOCK}),
        ]:
            journal.append(journal.state()["revision"], event, kind, values)
    elif clock is None:
        # Synthetic time is held across a service restart. This clock never writes to LIVE.
        baseline = datetime.fromisoformat(journal.events()[-1]["at"])
    journal.verify()
    return journal


class Classroom:
    def __init__(self, book, credentials):
        demand(book.mode == "TEST", 403, "production_not_admitted")
        demand(set(credentials) == set(ROLES)
               and all(isinstance(key, str) and key.isascii() and len(key) >= 32 for key in credentials.values())
               and len(set(credentials.values())) == len(ROLES),
               400, "four_distinct_credentials_required")
        self.book = book
        self.lock = self.book.path.with_name("test-authority.lock")
        self.auth = {role: key.encode("ascii") for role, key in credentials.items()}
        self.page, self.formulas = render_page(BODY, [(IMAGE_SPEC, IMAGE)])
        with grader_lock(self.lock), self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS test_grants (
                epoch INTEGER PRIMARY KEY, actor TEXT, consent_id TEXT UNIQUE NOT NULL, request_sha TEXT NOT NULL,
                journal_revision INTEGER NOT NULL, journal_head TEXT NOT NULL, reason TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS test_tickets (
                ticket_sha TEXT PRIMARY KEY, epoch INTEGER NOT NULL, revision INTEGER NOT NULL,
                expiry REAL NOT NULL, page_sha TEXT NOT NULL, fetched INTEGER NOT NULL DEFAULT 0,
                reading_ref TEXT UNIQUE)""")
            db.commit()

    def connection(self):
        db = sqlite3.connect(self.book.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def role(self, header):
        if not isinstance(header, str) or not header.startswith("Bearer "):
            raise Fault(401, "credential_required")
        token = header.removeprefix("Bearer ").encode("utf-8")
        for role, key in self.auth.items():
            if hmac.compare_digest(token, key):
                return role
        raise Fault(401, "invalid_credential")

    def grant(self):
        with self.connection() as db:
            row = db.execute("SELECT * FROM test_grants ORDER BY epoch DESC LIMIT 1").fetchone()
        return dict(row) if row else {"epoch": 0, "actor": None}

    def lease(self, grant):
        value = f"831-TEST-lease:{grant['epoch']}:{grant['actor']}:{grant['consent_id']}".encode()
        return hmac.new(self.auth["learner"], value, hashlib.sha256).hexdigest()

    def must_hold(self, role, body, revision=True):
        grant = self.grant()
        demand(role in ACTORS and grant["actor"] == role, 403, "actor_does_not_hold_authority")
        demand(checked_int(body, "epoch") == grant["epoch"], 409, "stale_authority_epoch")
        token = body.get("lease", "")
        demand(isinstance(token, str) and hmac.compare_digest(token.encode(), self.lease(grant).encode()),
               403, "invalid_lease")
        if revision:
            demand(checked_int(body, "revision") == self.book.state()["revision"], 409, "stale_journal_revision")
        return grant

    def status(self):
        with grader_lock(self.lock):
            state, grant = self.book.state(), self.grant()
            active = state.get("active_study")
            return {
                "mode": "TEST", "courseVersion": NAMESPACE, "teachingStandard": STANDARD,
                "journal": {"revision": state["revision"], "head": state["head_hash"]},
                "authority": {"actor": grant["actor"], "epoch": grant["epoch"]},
                "lesson": {"courseDay": state["day"], "block": state["block"], "next": state["handoff"]},
                "student": {"drafts": len(state["drafts"]), "frozen": len(state["freezes"]),
                            "pendingReview": sum(bool(a["freeze_ids"]) and not a["assessments"]
                                                 for a in state["attempts"].values()),
                            "help": len(state["helps"])},
                "clock": {"running": bool(active), "confirmedSeconds": state["effective_seconds"]},
                "delivery": {"scope": "synthetic", "teacherReviewAvailable": False},
            }

    def transfer(self, role, body):
        demand(role == "learner", 403, "learner_consent_required")
        target = body.get("target")
        reason = body.get("reason")
        consent = event_id(body, "consentId")
        demand((target in ACTORS and reason in ("normal", "outage")) or
               (target is None and reason == "release"), 400, "bad_transfer")
        demand(body.get("confirmation") == "TEST确认本次接管", 403, "unverified_consent")
        signature = sha(json.dumps(body, ensure_ascii=False, sort_keys=True).encode())
        with grader_lock(self.lock):
            old = self.grant()
            with self.connection() as db:
                previous = db.execute("SELECT * FROM test_grants WHERE consent_id=?", (consent,)).fetchone()
            if previous:
                demand(dict(previous) == old and previous["request_sha"] == signature, 409, "consent_already_used")
                return self.grant_receipt(old)
            state = self.book.state()
            demand(checked_int(body, "epoch") == old["epoch"] and checked_int(body, "revision") == state["revision"]
                   and target != old["actor"], 409, "stale_transfer")
            if span := state.get("active_study"):
                self.book.append(state["revision"], consent + "-stop", "study_stop",
                                 {"start_event": span["start_event"], "source_ref": consent, "disposition": "unverified"})
                state = self.book.state()
            with self.connection() as db:
                db.execute("INSERT INTO test_grants VALUES(?,?,?,?,?,?,?)",
                           (old["epoch"] + 1, target, consent, signature, state["revision"], state["head_hash"], reason))
                db.commit()
            return self.grant_receipt(self.grant())

    def grant_receipt(self, grant):
        return {"mode": "TEST", "epoch": grant["epoch"], "actor": grant["actor"],
                "lease": self.lease(grant) if grant["actor"] else None, "journalRevision": grant["journal_revision"]}

    def append(self, role, body):
        kind, payload = body.get("kind"), body.get("payload")
        demand(kind in WRITE_KINDS and isinstance(payload, dict), 403, "event_kind_not_admitted")
        ident = event_id(body, "eventId")
        with grader_lock(self.lock), TemporaryDirectory(prefix="831-test-original-") as directory:
            self.must_hold(role, body, revision=False)
            if "attachments" in payload:
                demand(kind == "draft", 400, "attachments_require_draft")
                payload = {**payload, "attachments": upload_files(payload["attachments"], Path(directory))}
            receipt = self.book.append(checked_int(body, "revision"), ident, kind, payload)
        return {**receipt, "mode": "TEST"}

    def resume(self, role, body):
        with grader_lock(self.lock):
            grant = self.must_hold(role, body, revision=False)
            state = self.book.state()
            return {"mode": "TEST", "epoch": grant["epoch"], "revision": state["revision"], "head": state["head_hash"],
                    "naturalDate": state.get("natural_date"), "courseDay": state["day"], "block": state["block"],
                    "checkpoint": state["handoff"], "clock": state.get("active_study"),
                    "confirmedSeconds": state["effective_seconds"], "attempts": state["attempts"],
                    "drafts": state["drafts"], "freezes": state["freezes"], "help": state["helps"]}

    def original(self, role, body):
        with grader_lock(self.lock):
            self.must_hold(role, body, revision=False)
            draft = self.book.state()["drafts"].get(event_id(body, "draftId"))
            demand(draft is not None and any(ref["sha256"] == body.get("sha256") for ref in draft["attachments"]),
                   404, "original_not_bound_to_draft")
            return self.book.attachment_bytes(body["sha256"])

    def issue(self, role, body):
        demand(body.get("materialId") == MATERIAL_ID, 404, "material_not_in_synthetic_fixture")
        with grader_lock(self.lock):
            active = self.must_hold(role, body)
            code = secrets.token_urlsafe(24)
            with self.connection() as db:
                db.execute("INSERT INTO test_tickets(ticket_sha,epoch,revision,expiry,page_sha) VALUES(?,?,?,?,?)",
                           (sha(code.encode()), active["epoch"], body["revision"], time.time() + 900, sha(self.page)))
                db.commit()
        return {"mode": "TEST", "url": "/read/" + code, "pageSha256": sha(self.page),
                "bodySha256": sha(BODY.encode()), "registeredFormulas": len(self.formulas),
                "figureSha256": IMAGE_SPEC["sha256"]}

    def ticket(self, db, code):
        demand(isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_-]{32}", code), 404, "ticket_not_found")
        row = db.execute("SELECT * FROM test_tickets WHERE ticket_sha=?", (sha(code.encode()),)).fetchone()
        demand(row is not None and row["expiry"] >= time.time() and row["epoch"] == self.grant()["epoch"]
               and row["page_sha"] == sha(self.page), 410, "ticket_expired_or_released")
        return row

    def read(self, code):
        with grader_lock(self.lock), self.connection() as db:
            row = self.ticket(db, code)
            db.execute("UPDATE test_tickets SET fetched=1 WHERE ticket_sha=?", (row["ticket_sha"],))
            db.commit()
        return self.page

    def acknowledge(self, role, body):
        demand(role == "learner", 403, "learner_receipt_required")
        ref = event_id(body, "readingRef")
        with grader_lock(self.lock), self.connection() as db:
            row = self.ticket(db, body.get("ticket"))
            demand(bool(row["fetched"]) and body.get("pageSha256") == row["page_sha"], 409, "sent_bytes_not_confirmed")
            demand(row["reading_ref"] in (None, ref), 409, "another_reading_reference_exists")
            db.execute("UPDATE test_tickets SET reading_ref=? WHERE ticket_sha=?", (ref, row["ticket_sha"]))
            db.commit()
        return {"mode": "TEST", "readingRef": ref, "matched": True, "masteryCredit": False}

    def export_backup(self, role):
        demand(role == "operator", 403, "backup_operator_required")
        with grader_lock(self.lock), TemporaryDirectory(prefix="831-test-backup-") as directory:
            file = Path(directory) / "snapshot.sqlite3"
            identity = self.book.backup(file)
            raw = file.read_bytes()
            authority = self.grant()
        return {"mode": "TEST", "revision": identity["revision"], "sha256": sha(raw),
                "epoch": authority["epoch"], "base64": base64.b64encode(raw).decode()}


def upload_files(items, directory):
    demand(isinstance(items, list) and 1 <= len(items) <= 2, 400, "invalid_attachment_count")
    outputs = []
    for number, item in enumerate(items):
        demand(isinstance(item, dict) and set(item) == {"name", "base64", "sha256"}, 400, "invalid_attachment")
        name = item["name"]
        demand(isinstance(name, str) and 0 < len(name) <= 160 and Path(name).name == name
               and PureWindowsPath(name).name == name and not re.search(r'[\x00-\x1f:<>"|?*]', name)
               and name not in (".", "..") and name[-1] not in (".", " "), 400, "invalid_attachment_name")
        subtype = Path(name).suffix.lower()
        demand(subtype in {".png", ".jpg", ".jpeg", ".pdf", ".txt"}, 400, "invalid_attachment_type")
        try:
            data = base64.b64decode(item["base64"], validate=True)
        except (TypeError, ValueError):
            raise Fault(400, "invalid_attachment_encoding") from None
        demand(0 < len(data) <= ATTACHMENT_LIMIT and sha(data) == item["sha256"], 422, "attachment_digest_mismatch")
        path = directory / str(number) / name
        path.parent.mkdir()
        path.write_bytes(data)
        outputs.append({"path": str(path)})
    return outputs


class HTTP(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, format, *args):
        pass

    def reply(self, status, value, kind="application/json; charset=utf-8"):
        data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        for header, text in {"Content-Type": kind, "Content-Length": str(len(data)), "Cache-Control": "no-store",
                             "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}.items():
            self.send_header(header, text)
        self.end_headers()
        self.wfile.write(data)

    def parse(self):
        demand(self.headers.get("Content-Type", "").split(";", 1)[0] == "application/json", 415, "expected_json")
        length = int(self.headers.get("Content-Length", "0"))
        demand(0 < length <= REQUEST_LIMIT, 413, "request_size")
        value = json.loads(self.rfile.read(length))
        demand(isinstance(value, dict), 400, "expected_object")
        return value

    def manage(self, method):
        service = self.server.classroom
        try:
            if method == "GET" and self.path == "/health":
                return self.reply(200, {"mode": "TEST", "formalAdmitted": False})
            if method == "GET" and self.path.startswith("/read/"):
                return self.reply(200, service.read(self.path.removeprefix("/read/")), "text/html; charset=utf-8")
            role = service.role(self.headers.get("Authorization"))
            if method == "GET":
                routes = {"/v1/status": service.status, "/v1/backup": lambda: service.export_backup(role)}
                demand(self.path in routes, 404, "unknown_route")
                return self.reply(200, routes[self.path]())
            body = self.parse()
            routes = {"/v1/authority": service.transfer, "/v1/events": service.append,
                      "/v1/issue": service.issue, "/v1/readings": service.acknowledge,
                      "/v1/resume": service.resume}
            if self.path == "/v1/originals":
                return self.reply(200, service.original(role, body), "application/octet-stream")
            if self.path == "/mcp":
                return self.mcp(service, role, body)
            if self.path == "/v1/review":
                with grader_lock(service.lock):
                    service.must_hold(role, body)
                raise Fault(503, "remote_independent_review_not_authorized")
            demand(self.path in routes, 404, "unknown_route")
            return self.reply(200, routes[self.path](role, body))
        except Fault as error:
            self.reply(error.status, {"error": error.tag, "mode": "TEST"})
        except sqlite3.IntegrityError:
            self.reply(409, {"error": "already_recorded", "mode": "TEST"})
        except JournalError:
            self.reply(409, {"error": "journal_admission_conflict", "mode": "TEST"})
        except sqlite3.OperationalError:
            self.reply(503, {"error": "temporary_storage_failure", "mode": "TEST"})
        except (ValueError, TypeError, KeyError):
            self.reply(400, {"error": "invalid_request", "mode": "TEST"})

    def mcp(self, service, role, body):
        demand(role in ACTORS, 403, "teacher_credential_required")
        demand(body.get("jsonrpc") == "2.0", 400, "bad_rpc")
        method, request_id = body.get("method"), body.get("id")
        if method == "notifications/initialized" and request_id is None:
            return self.reply(202, b"")
        demand(type(request_id) in (int, str), 400, "bad_rpc_id")
        if method == "initialize":
            version = body.get("params", {}).get("protocolVersion")
            value = {"protocolVersion": version if version in ("2025-03-26", "2025-06-18", "2025-11-25") else "2025-11-25",
                     "capabilities": {"tools": {}}, "serverInfo": {"name": "831-s17-test", "version": "1.0"}}
        elif method == "tools/list":
            value = {"tools": [{"name": "classroom_status", "description": "Read synthetic 831 status. TEST only.",
                                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}}]}
        elif method == "tools/call" and body.get("params", {}).get("name") == "classroom_status":
            status = service.status()
            value = {"content": [{"type": "text", "text": json.dumps(status, ensure_ascii=False)}],
                     "structuredContent": status}
        else:
            return self.reply(200, {"jsonrpc": "2.0", "id": request_id,
                                    "error": {"code": -32601, "message": "Method not available in TEST"}})
        return self.reply(200, {"jsonrpc": "2.0", "id": request_id, "result": value})

    def do_GET(self):
        self.manage("GET")

    def do_POST(self):
        self.manage("POST")


def server(book, credentials, listen=("127.0.0.1", 0)):
    app = ThreadingHTTPServer(listen, HTTP)
    app.classroom = Classroom(book, credentials)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test_directory", type=Path)
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--test-only", action="store_true", required=True)
    args = parser.parse_args()
    creds = {role: os.environ.get("S831_TEST_" + role.upper(), "") for role in ROLES}
    with server(make_book(args.test_directory), creds, (args.bind, args.port)) as host:
        print(json.dumps({"mode": "TEST", "port": host.server_port}), flush=True)
        host.serve_forever()
