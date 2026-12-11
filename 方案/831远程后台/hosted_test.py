"""Exercise the 831 shared TEST ledger over HTTP and recover it on the host."""

import base64
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from service import BODY, FIRST_DAY, FIXTURE_BLOCK, IMAGE, IMAGE_SPEC, MATERIAL_ID
from service import NAMESPACE, ROLES, STANDARD, Journal, make_book, server, sha, test_plan
from teacher_render import browser_proof


@contextmanager
def running(book, credentials):
    with server(book, credentials) as host:
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        try:
            yield Client(host.server_port, credentials), host.classroom
        finally:
            host.shutdown()
            thread.join()


@contextmanager
def restarted(directory, credentials):
    output = directory / "restart.log"
    env = {**os.environ, **{"S831_TEST_" + role.upper(): key for role, key in credentials.items()}}
    with output.open("wb") as log:
        process = subprocess.Popen([sys.executable, "-B", "-X", "utf8",
                                    str(Path(__file__).with_name("service.py")), str(directory),
                                    "--test-only", "--port", "0"], stdout=log, stderr=log, env=env)
        try:
            deadline = time.monotonic() + 15
            while process.poll() is None and time.monotonic() < deadline:
                content = output.read_text(encoding="utf-8")
                if content.startswith("{") and "\n" in content:
                    ready = json.loads(content.splitlines()[0])
                    assert ready["mode"] == "TEST"
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError(output.read_text(encoding="utf-8"))
            yield Client(ready["port"], credentials)
        finally:
            process.terminate()
            process.wait(timeout=5)


class Client:
    def __init__(self, port, credentials):
        self.origin = f"http://127.0.0.1:{port}"
        self.credentials = credentials
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, role=None, data=None, code=200, *, raw=False):
        headers = {"Accept": "application/json, text/event-stream"}
        if role:
            headers["Authorization"] = "Bearer " + self.credentials[role]
        payload = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(data, ensure_ascii=False).encode()
        request = urllib.request.Request(self.origin + path, headers=headers, data=payload)
        try:
            with self.opener.open(request, timeout=20) as response:
                status, body = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, body = error.code, error.read()
        if code is None:
            return status
        assert status == code, (path, status, code, body[:200])
        return body if raw else json.loads(body) if body else None

    def status(self):
        return self.call("/v1/status", "work")

    def consent(self, target, ident, reason="normal"):
        state = self.status()
        return {"target": target, "reason": reason, "consentId": ident,
                "confirmation": "TEST确认本次接管", "revision": state["journal"]["revision"],
                "epoch": state["authority"]["epoch"]}

    def proof(self, lease):
        return {key: lease[key] for key in ("epoch", "lease")}

    def event(self, lease, ident, kind, payload, *, code=200, revision=None):
        if revision is None:
            revision = self.status()["journal"]["revision"]
        return self.call("/v1/events", lease["actor"], {**self.proof(lease), "revision": revision,
                         "eventId": ident, "kind": kind, "payload": payload}, code)


def test_remote(directory):
    now = datetime.fromisoformat(FIRST_DAY + "T10:00:00+08:00")
    book = make_book(directory / "origin", lambda: now)
    credentials = {role: secrets.token_hex(32) for role in ROLES}
    source = "TEST-HTTP-source"
    attempt = {"attempt_id": "TEST-attempt", "source_ref": source}
    proof = {}
    with running(book, credentials) as (client, application):
        assert client.call("/health") == {"mode": "TEST", "formalAdmitted": False}
        assert client.call("/v1/status", code=401)["error"] == "credential_required"
        state = client.call("/v1/status", "claude")
        assert (state["mode"], state["courseVersion"], state["teachingStandard"]) == ("TEST", NAMESPACE, STANDARD)
        assert state["journal"]["revision"] == 3 and state["lesson"]["block"] == FIXTURE_BLOCK
        rpc = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        assert client.call("/mcp", "claude", rpc)["result"]["protocolVersion"] == "2025-06-18"
        assert client.call("/mcp", "claude", {"jsonrpc": "2.0", "method": "notifications/initialized"}, 202) is None
        listing = client.call("/mcp", "claude", {**rpc, "method": "tools/list"})
        assert listing["result"]["tools"][0]["name"] == "classroom_status"
        call = {**rpc, "method": "tools/call", "params": {"name": "classroom_status", "arguments": {}}}
        assert client.call("/mcp", "claude", call)["result"]["structuredContent"] == state
        client.call("/mcp", "operator", call, 403)
        proof["httpStatusAndReadOnlyMcp"] = True

        consent = client.consent("work", "TEST-first-consent")
        client.call("/v1/authority", "work", consent, 403)
        client.call("/v1/authority", "learner", {**consent, "confirmation": "TEST 不同意"}, 403)
        work = client.call("/v1/authority", "learner", consent)
        assert work == client.call("/v1/authority", "learner", consent)
        client.call("/v1/authority", "learner", {**consent, "reason": "outage"}, 409)

        client.event(work, "TEST-attempt", "begin_attempt",
                     {**attempt, "target_id": "TEST-target", "output_ids": ["TEST-result"], "work_mode": "guided"})
        interrupted = client.event(work, "TEST-start", "study_start",
                                   {"block_id": FIXTURE_BLOCK, "study_mode": "guided", "source_ref": source})
        now += timedelta(seconds=30)
        client.event(work, "TEST-help", "help", {**attempt, "level": "hint", "text": "TEST 说明", "before_submission": True})
        attachment = {"name": "原稿.png", "base64": base64.b64encode(IMAGE).decode(), "sha256": sha(IMAGE)}
        draft = {**attempt, "text": "TEST 原始作答", "attachments": [attachment]}
        client.event(work, "TEST-path", "draft", {**draft, "attachments": [{"path": "opening.txt"}]}, code=400)
        client.event(work, "TEST-bad-hash", "draft", {**draft, "attachments": [{**attachment, "sha256": "0" * 64}]}, code=422)
        revision = client.status()["journal"]["revision"]
        assert revision == 6
        original = client.event(work, "TEST-draft", "draft", draft, revision=revision)
        retry = client.event(work, "TEST-draft", "draft", draft, revision=revision)
        assert retry["duplicate"] and retry["hash"] == original["hash"]
        client.event(work, "TEST-draft", "draft", {**draft, "text": "TEST 任意覆盖"}, code=409, revision=revision)
        blob = {**client.proof(work), "draftId": "TEST-draft", "sha256": sha(IMAGE)}
        assert client.call("/v1/originals", "work", blob, raw=True) == IMAGE
        client.call("/v1/originals", "claude", blob, 403)
        client.event(work, "TEST-freeze", "freeze", {**attempt, "draft_id": original["event_id"]})
        assert client.status()["student"] == {"drafts": 1, "frozen": 1, "pendingReview": 1, "help": 1}
        proof["originalFreezeExactBytesAndIdempotency"] = True

        bound = {**client.proof(work), "revision": client.status()["journal"]["revision"]}
        client.call("/v1/review", "work", bound, 503)
        client.event(work, "TEST-forged-review", "lesson_grade", attempt, code=403)
        assert client.status()["student"]["pendingReview"] == 1
        proof["independentReviewUnavailableFailsClosed"] = True

        client.call("/v1/issue", "work", {**bound, "materialId": "UNREGISTERED"}, 404)
        ticket = client.call("/v1/issue", "work", {**bound, "materialId": MATERIAL_ID})
        read = {"ticket": ticket["url"].split("/")[-1], "pageSha256": ticket["pageSha256"], "readingRef": "TEST-reading"}
        client.call("/v1/readings", "learner", read, 409)
        page = client.call(ticket["url"], raw=True)
        assert sha(page) == ticket["pageSha256"] and sha(BODY.encode()) == ticket["bodySha256"]
        assert sha(IMAGE) == ticket["figureSha256"] and ticket["registeredFormulas"] == 1
        downloaded = directory / "downloaded.html"
        downloaded.write_bytes(page)
        display, _ = browser_proof(downloaded, BODY, application.formulas, [IMAGE_SPEC])
        widths = [view["width"] for view in display["views"]]
        client.call("/v1/readings", "work", read, 403)
        client.call("/v1/readings", "learner", {**read, "pageSha256": "0" * 64}, 409)
        receipt = client.call("/v1/readings", "learner", read)
        assert receipt["matched"] and not receipt["masteryCredit"] and len(widths) == 5
        proof["httpPageRoundTrip"] = {"browser": display["browser"], "widths": widths, "pageSha256": sha(page)}

        # The old teacher never confirms the interruption. Its elapsed time earns no credit.
        claude = client.call("/v1/authority", "learner", client.consent("claude", "TEST-outage-work", "outage"))
        old_clock = book.state()["days"][FIRST_DAY]
        assert not client.status()["clock"]["running"] and client.status()["clock"]["confirmedSeconds"] == 0
        assert any(event["kind"] == "study_stop" and event["payload"]["start_event"] == interrupted["event_id"]
                   and event["payload"]["disposition"] == "unverified" for event in book.events())
        client.call(ticket["url"], code=410)
        client.event(work, "TEST-old-writer", "checkpoint", {"next": FIXTURE_BLOCK, "source_ref": source}, code=403)
        resumption = client.call("/v1/resume", "claude", client.proof(claude))
        assert resumption["drafts"]["TEST-draft"]["text"] == draft["text"]
        assert resumption["block"] == FIXTURE_BLOCK and "TEST-freeze" in resumption["freezes"]
        assert old_clock["active_study"] is None
        assert client.call("/v1/originals", "claude", {**blob, **client.proof(claude)}, raw=True) == IMAGE
        start = client.event(claude, "TEST-restart-clock", "study_start",
                             {"block_id": FIXTURE_BLOCK, "study_mode": "guided", "source_ref": source})
        now += timedelta(seconds=60)
        client.event(claude, "TEST-confirmed", "study_stop",
                     {"start_event": start["event_id"], "disposition": "confirmed", "source_ref": source})
        assert client.status()["clock"]["confirmedSeconds"] == 60
        proof["confirmedClockSecondsAfterOutage"] = 60

        work_return = client.call("/v1/authority", "learner", client.consent("work", "TEST-outage-claude", "outage"))
        client.event(work, "TEST-stale-epoch", "checkpoint", {"next": FIXTURE_BLOCK, "source_ref": source}, code=409)
        client.event({**work, "epoch": work_return["epoch"]}, "TEST-stale-lease", "checkpoint",
                     {"next": FIXTURE_BLOCK, "source_ref": source}, code=403)
        released = client.call("/v1/authority", "learner", client.consent(None, "TEST-normal-release", "release"))
        assert released["actor"] is None
        grace = client.call("/v1/authority", "learner", client.consent("claude", "TEST-normal-claude"))
        current = client.call("/v1/authority", "learner", client.consent("work", "TEST-normal-work"))
        assert work["epoch"] < claude["epoch"] < work_return["epoch"] < grace["epoch"] < current["epoch"]
        proof["bothTakeoverDirectionsAndOldWriterRejected"] = current["epoch"]

        revision = client.status()["journal"]["revision"]
        data = {**client.proof(current), "revision": revision, "kind": "checkpoint",
                "payload": {"next": FIXTURE_BLOCK, "source_ref": source}}

        def checkpoint(index):
            return client.call("/v1/events", "work", {**data, "eventId": f"TEST-race-{index}"}, code=None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(checkpoint, (1, 2))) == [200, 409]
        assert client.status()["journal"]["revision"] == revision + 1
        proof["concurrentCompareAndSwap"] = [200, 409]
        client.call("/v1/backup", "claude", code=403)
        backup = client.call("/v1/backup", "operator")
        saved = client.status()
        assert backup["revision"] == saved["journal"]["revision"] and backup["epoch"] == current["epoch"]

    # Restore the downloaded export into a different service with no access to the origin database.
    snapshot = directory / "downloaded-backup.sqlite3"
    raw_snapshot = base64.b64decode(backup["base64"], validate=True)
    assert sha(raw_snapshot) == backup["sha256"]
    snapshot.write_bytes(raw_snapshot)
    new_path = directory / "recovered" / "test-journal.sqlite3"
    restored = Journal.restore(snapshot, new_path, test_plan(), sandbox=True)
    assert restored["revision"] == saved["journal"]["revision"]
    with restarted(new_path.parent, credentials) as client:
        assert client.status() == saved
        resumed = client.call("/v1/resume", "work", client.proof(current))
        assert resumed["drafts"]["TEST-draft"]["text"] == draft["text"] and resumed["clock"] is None
        assert client.call("/v1/originals", "work", {**blob, **client.proof(current)}, raw=True) == IMAGE
        client.call("/v1/resume", "work", client.proof(work), 409)
        client.call("/v1/readings", "learner", read, 410)
        proof["backupRecovery"] = {"revision": restored["revision"], "newProcess": True, "sameHead": True,
                                   "sameEpoch": True, "sameOriginal": True, "confirmedSeconds": 60}
    return proof


if __name__ == "__main__":
    with TemporaryDirectory(prefix="831-hosted-http-") as folder:
        result = test_remote(Path(folder))
    evidence = {"mode": "TEST", "serverAndClientHost": "github-hosted" if os.getenv("GITHUB_ACTIONS") == "true" else "local",
                "commit": os.getenv("GITHUB_SHA"), "runId": os.getenv("GITHUB_RUN_ID"), "results": result}
    print(json.dumps(evidence, ensure_ascii=False))
