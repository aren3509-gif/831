"""831 protected localhost student channel, Day-1 continuation ONLY.

This file is not an invitation to publish from Codex. Deploy as a separate
OS-protected teacher process with a legitimate R5 classroom session, pinned
source checkout, independently signed A-K review, and external journal.
No other lesson day or send path is supported. No simulation runs on live data.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import json
import sys
from pathlib import Path
from typing import Callable

from controlled_loopback_display import LocalStudentDisplay
from release_adapter import DeliveryReceipt, ReleaseDenied, ReleaseRequest, TrustedSnapshot
from trusted_r5_preflight import InstalledR5Preflight, R5_SCRIPT, RUNTIME, TEACHING_AUTHORITY
from trusted_source import SourceBinding, safe_path, digest


class Day1TrustedBrowserPort:
    """Real R5 check + OS-shared runtime lock + strict browser ACK + original CAS.

    During browser display the ORIGINAL R5 runtime-lock-v2 is held. Before the
    existing trusted transaction we release it to avoid nested lock deadlock.
    That short gap is protected by expected_runtime_sha256/CAS: on conflict the
    publisher records NEEDS_RECONCILIATION, never pretends a completed lesson.
    """

    def __init__(self,root:Path,commit:str,binding:SourceBinding,holder:str,
                 display:LocalStudentDisplay,url_callback:Callable[[str],None],
                 ack_timeout:int=180):
        self.root=Path(root).resolve()
        self.readonly=InstalledR5Preflight(self.root,commit,binding,holder)
        self.display=display
        self.url_callback=url_callback
        self.ack_timeout=ack_timeout
        self._r5=None
        self._handle=None
        self._last_receipt:DeliveryReceipt | None=None

    @contextmanager
    def locked(self):
        if self._handle is not None:
            raise ReleaseDenied('PUBLISHER_LOCK_REENTRANT')
        self.readonly._assert_pinned_checkout()
        r5_path=safe_path(self.root,R5_SCRIPT)
        # Only this reviewed, pinned trusted process may import code that can
        # write the original R5 runtime. Never do this from a Codex workspace.
        spec=importlib.util.spec_from_file_location('r5_trusted_browser_sender',r5_path)
        if spec is None or spec.loader is None:
            raise ReleaseDenied('R5_MODULE_IMPORT_UNAVAILABLE')
        mod=importlib.util.module_from_spec(spec)
        old_no_pyc = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(mod)
        except Exception as exc:
            raise ReleaseDenied('TRUSTED_R5_INSTALL_CHAIN_LOAD_FAILED') from exc
        finally:
            sys.dont_write_bytecode = old_no_pyc
        recovery=getattr(mod,'recovery',None)
        if recovery is None or not callable(getattr(recovery,'acquire_process_runtime_lock',None)):
            raise ReleaseDenied('REAL_R5_RUNTIME_LOCK_UNAVAILABLE')
        try:
            self._handle=recovery.acquire_process_runtime_lock(safe_path(self.root,RUNTIME))
        except Exception as exc:
            raise ReleaseDenied('REAL_R5_LOCK_UNAVAILABLE') from exc
        self._r5=mod
        try:
            yield
        finally:
            if self._handle is not None:
                recovery.release_process_runtime_lock(self._handle)
                self._handle=None
            self._r5=None
            self._last_receipt=None

    def preflight(self, request:ReleaseRequest)->TrustedSnapshot:
        if self._handle is None:
            raise ReleaseDenied('PUBLISHER_SHARED_RUNTIME_LOCK_REQUIRED')
        snap=self.readonly.preflight(request)
        runtime=json.loads(safe_path(self.root,RUNTIME).read_text(encoding='utf-8-sig'))
        clock=runtime.get('occupiedClock') or {}
        if (runtime.get('day')!=1 or not clock.get('continuationSession')
            or clock.get('closed') or clock.get('paused')):
            raise ReleaseDenied('DAY1_RESTART_CONTINUATION_NOT_OPEN')
        return snap

    def source_bytes(self,request:ReleaseRequest,snapshot:TrustedSnapshot)->bytes:
        if self._handle is None:
            raise ReleaseDenied('PUBLISHER_SHARED_RUNTIME_LOCK_REQUIRED')
        return self.readonly.source_bytes(request,snapshot)

    def send_exact(self,request:ReleaseRequest,payload:bytes)->DeliveryReceipt:
        if self._handle is None:
            raise ReleaseDenied('PUBLISHER_SHARED_RUNTIME_LOCK_REQUIRED')
        if payload != request.payload:
            raise ReleaseDenied('SENT_BYTES_DIFFERS_FROM_APPROVED')
        receipt,_=self.display.present(payload,timeout_seconds=self.ack_timeout,
                                       on_url=self.url_callback)
        self._last_receipt=receipt
        return receipt

    def record_actual_delivery(self,request:ReleaseRequest,receipt:DeliveryReceipt,
                               expected_runtime_sha256:str)->None:
        if self._handle is None or self._r5 is None or receipt != self._last_receipt:
            raise ReleaseDenied('TRUSTED_SENDING_CONTEXT_MISSING')
        # The receiver's exact displayed text and its explicit on-device ACK,
        # not a model-generated "sent=true", form the actual source evidence.
        evidence=dict(transport='831-local-controlled-browser-v1',
                      actualRenderedTextSHA256=sha256(request.payload).hexdigest(),
                      actualMessageId=receipt.message_id,
                      actualLearnerAcknowledgementAtUTC=receipt.delivered_at_utc,
                      sourceEvidenceRef=receipt.evidence_ref)
        review=dict(request=dict(action='release',audience=request.audience,
                                 activityId=request.activity_id,
                                 stageId=request.stage_id,
                                 materialId=request.material_id),
                    materialIds=[request.material_id],
                    deliveredMessageRef=receipt.message_id,
                    actualDeliveryEvidence=evidence)
        # Original transaction reacquires ORIGINAL lock, uses real runtime CAS
        # and checks the installed R5 wrapper chain again before appending.
        self._r5.recovery.release_process_runtime_lock(self._handle)
        self._handle=None
        try:
            self._r5.commit_trusted_recovery(
                'clock-day1-restart-delivery',expected_runtime_sha256,
                clock_observation=dict(observed_at_utc=receipt.delivered_at_utc,review=review))
        except Exception as exc:
            raise ReleaseDenied('R5_POST_DELIVERY_CAS_OR_POLICY_REJECTED') from exc
        # Never trust the transaction's return value alone; read actual ledger.
        live=json.loads(safe_path(self.root,RUNTIME).read_text(encoding='utf-8-sig'))
        reviews=live.get('day1RestartReviewDeliveries',[])
        stages=live.get('completedStages',{})
        candidates=[r for r in reviews if r.get('stageId')==request.stage_id]
        item=stages.get(request.stage_id,{}).get('actualEvidence',{})
        if item.get('wiring')=='day1-continuation-trusted-delivery-v1':
            candidates.append(item)
        if not any(c.get('deliveredMessageRef')==receipt.message_id and
                   request.material_id in c.get('materialIds',[]) and
                   c.get('evidence',{}).get('actualMessageId')==receipt.message_id
                   for c in candidates):
            raise ReleaseDenied('REAL_DELIVERY_NOT_VERIFIED_IN_R5_LEDGER')