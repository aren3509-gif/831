"""Optional local student *display* (not Codex chat), with real acknowledgement.

The only lesson text shown is the already checked exact source field.  The HTTP
server is loopback-only and may NOT be exposed directly on a LAN or Internet.
This module never claims that an HTTP request proves human comprehension.
The only formal recorder available to this prototype is the ORIGINAL Day-1
continuation trusted transaction; other days are refused before display.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
from datetime import datetime, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, Lock, Thread
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from release_adapter import DeliveryReceipt, ReleaseDenied


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')


@dataclass
class Pending:
    body: bytes
    nonce: str
    message_id: str
    received: Event
    viewed_at: str | None = None
    acknowledged_at: str | None = None


class LocalStudentDisplay:
    """A single-message, explicitly acknowledged local learner display.

    Only a local browser with the one-time capability URL can view/acknowledge.
    The URL must not be logged or placed into GitHub or Codex conversations.
    """

    def __init__(self, host: str='127.0.0.1', port: int=0):
        if host != '127.0.0.1':
            raise ReleaseDenied('LOCAL_DISPLAY_MUST_BE_LOOPBACK_ONLY')
        self._lock = Lock()
        self._pending: Pending | None = None
        self.server = ThreadingHTTPServer((host,port),self._handler_class())
        self.server.daemon_threads = True
        self.thread = Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def _handler_class(self):
        parent=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                # Never log URLs (capabilities), materials or student inputs.
                pass

            def respond(self,status:int,content:str):
                b=content.encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('X-Frame-Options','DENY')
                self.send_header('Content-Security-Policy',
                                 "default-src 'none'; style-src 'unsafe-inline'; "
                                 "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
                self.send_header('Content-Length',str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                parsed=urlparse(self.path)
                token=parse_qs(parsed.query).get('token',[''])[0]
                with parent._lock:
                    item=parent._pending
                    if parsed.path!='/lesson' or not item or item.nonce != token or item.acknowledged_at:
                        self.respond(404,'没有可显示的教学内容。')
                        return
                    # Only exact approved bytes may reach this handler.
                    try:
                        content=item.body.decode('utf-8')
                    except UnicodeDecodeError:
                        self.respond(422,'材料编码不正确。')
                        return
                    item.viewed_at=item.viewed_at or utc_now()
                    # Escaped and placed in a <pre>; never render as HTML/Markdown.
                    safe=html.escape(content,quote=True)
                    safe_token=html.escape(token,quote=True)
                    self.respond(200,
                        '<!doctype html><html lang="zh"><meta charset="utf-8">'
                        '<title>831受控课堂正文</title><style>body{max-width:46rem;margin:2rem auto;'
                        'padding:1rem;font:1.1rem/1.8 system-ui}pre{white-space:pre-wrap;'
                        'overflow-wrap:anywhere;font:inherit}</style>'
                        '<h1>831 已核验教学正文</h1><pre>'+safe+'</pre>'
                        '<form method="post" action="/ack">'
                        '<input type="hidden" name="token" value="'+safe_token+'">'
                        '<button type="submit">我已在本设备看到此条消息</button></form></html>')

            def do_POST(self):
                if urlparse(self.path).path!='/ack':
                    self.respond(404,'无效路径。');return
                try:
                    length=int(self.headers.get('Content-Length','0'))
                except ValueError:
                    self.respond(400,'无效请求。');return
                if not 1<=length<=2048:
                    self.respond(400,'无效请求。');return
                fields=parse_qs(self.rfile.read(length).decode('ascii','strict'))
                token=fields.get('token',[''])[0]
                with parent._lock:
                    item=parent._pending
                    if not item or item.nonce != token or not item.viewed_at or item.acknowledged_at:
                        self.respond(403,'无效或过期的确认。');return
                    item.acknowledged_at=utc_now()
                    self.respond(200,'<meta charset="utf-8">收到确认。本条课程正文已展示。')
                    item.received.set()
        return Handler

    def present(self, content: bytes, *, timeout_seconds: int=180,
                on_url: Callable[[str],None] | None=None) -> tuple[DeliveryReceipt, str]:
        if not isinstance(content,bytes) or not content or len(content)>256_000:
            raise ReleaseDenied('LOCAL_DISPLAY_PAYLOAD_INVALID')
        try:content.decode('utf-8')
        except UnicodeDecodeError as exc:raise ReleaseDenied('LOCAL_DISPLAY_BAD_UTF8') from exc
        pending=Pending(content,token_urlsafe(32),'831-LOCAL:'+uuid4().hex,Event())
        with self._lock:
            if self._pending:
                raise ReleaseDenied('LOCAL_DISPLAY_BUSY')
            self._pending=pending
        address='http://127.0.0.1:'+str(self.server.server_address[1])+'/lesson?token='+pending.nonce
        try:
            if on_url is not None:
                on_url(address)
            if not pending.received.wait(timeout_seconds):
                # The user may have seen the page but not confirmed. Never claim
                # delivery or retry automatically; journal will reconcile.
                raise ReleaseDenied('LOCAL_STUDENT_ACK_NOT_RECEIVED')
            if not pending.viewed_at or not pending.acknowledged_at:
                raise ReleaseDenied('LOCAL_DELIVERY_EVIDENCE_INCOMPLETE')
            receipt=DeliveryReceipt(pending.message_id,pending.acknowledged_at,
                                    'local-loopback-ack:'+sha256((pending.message_id+pending.nonce).encode()).hexdigest())
            return receipt,address
        finally:
            with self._lock:
                self._pending=None

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)