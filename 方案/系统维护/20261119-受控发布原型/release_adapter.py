"""831 controlled teaching release *prototype*, not an authorized teaching entrypoint.

Security boundary:
- This module never imports/writes the 831 live R5 runtime or sends a message.
- `TrustedPort` must be implemented *outside* Codex's modifiable trust domain.
- An independent reviewer supplies an Ed25519-signed approval for exact content.
- The real R5 admission, source verification, sender, and runtime CAS are injected.
- All publication retries with unknown outcomes require reconciliation.

A passing unit test only verifies this adapter's state transitions, not any
mathematical/semantic correctness, production R5 integration, or Codex chat UI.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Protocol
import json
import re
import sqlite3
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

AK = tuple("ABCDEFGHIJK")
SOURCE_BINDING_MARKER = b'831-REVIEWED-SOURCE-BINDING-SHA256:'
SOURCE_BINDING_KEYS = ('activity_id', 'stage_id', 'material_id', 'audience',
                       'relative_path', 'json_pointer', 'reviewed_file_sha256')

def source_binding_digest(binding_fields: dict[str, str]) -> str:
    """Stable fingerprint of the reviewer-attested source field."""
    if (not isinstance(binding_fields, dict) or
        set(binding_fields) != set(SOURCE_BINDING_KEYS) or
        any(not isinstance(v, str) or not v for v in binding_fields.values())):
        raise ReleaseDenied('SOURCE_BINDING_SCHEMA_INVALID')
    body=json.dumps(binding_fields,ensure_ascii=False,sort_keys=True,
                    separators=(',',':')).encode('utf-8')
    return sha256(b'831-SOURCE-BINDING-V1\n'+body).hexdigest()

def verify_review_source_binding(review_evidence: bytes, expected_binding_digest: str) -> None:
    """Review evidence must itself attest the precise source field.

    This does NOT prove the field is properly mapped inside the original
    registry; that mapping still needs independent review.
    """
    if (not isinstance(expected_binding_digest,str) or
        re.fullmatch(r'[0-9a-f]{64}',expected_binding_digest) is None):
        raise ReleaseDenied('REVIEW_SOURCE_BINDING_UNVERIFIED')
    if not isinstance(review_evidence,bytes) or not review_evidence:
        raise ReleaseDenied('REVIEW_SOURCE_BINDING_UNVERIFIED')
    parts=review_evidence.split(b'\n',1)
    first=parts[0].rstrip(b'\r')
    if (len(parts)!=2 or not parts[1].strip() or
        first != SOURCE_BINDING_MARKER+expected_binding_digest.encode('ascii')):
        raise ReleaseDenied('REVIEW_SOURCE_BINDING_UNVERIFIED')



class ReleaseDenied(Exception):
    """Never include user draft, protected questions or answer bytes in this error."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ReleaseRequest:
    attempt_id: str
    activity_id: str
    stage_id: str
    material_id: str
    audience: str
    payload: bytes
    draft_author: str
    # MVP is text-only; adding media requires a separate, reviewed media contract.
    attachments: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrustedSnapshot:
    """Minted by the trusted port from the actual R5 and immutable source root.

    `material_sha256` is the independently calculated digest of the exact source
    field resolved at `approved_commit`. Other fields bind the R5 runtime state.
    """

    approved_commit: str
    runtime_sha256: str
    admission_sha256: str
    material_sha256: str
    phase_id: str


@dataclass(frozen=True)
class Approval:
    """External A-K review approval signed over every field except signature.

    The private signing key MUST NOT be available to Codex or stored in GitHub.
    Passing all A-K flags only means evidence was signed, not that a model's
    self-review is adequate. Reviewer identity and independence require an
    actual external review workflow.
    """

    approved_commit: str
    activity_id: str
    stage_id: str
    material_id: str
    audience: str
    payload_sha256: str
    reviewer: str
    review_evidence_ref: str
    checks: dict[str, bool]
    expires_unix: int
    signature_hex: str

    def signed_fields(self) -> dict:
        return {
            "approved_commit": self.approved_commit,
            "activity_id": self.activity_id,
            "stage_id": self.stage_id,
            "material_id": self.material_id,
            "audience": self.audience,
            "payload_sha256": self.payload_sha256,
            "reviewer": self.reviewer,
            "review_evidence_ref": self.review_evidence_ref,
            "checks": self.checks,
            "expires_unix": self.expires_unix,
        }


def approval_message(fields: dict) -> bytes:
    """Stable v1 signed encoding; call only on the strict approval field set."""
    return ("831-PUBLISH-AK-V1\n" + json.dumps(
        fields, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        allow_nan=False)).encode("utf-8")


@dataclass(frozen=True)
class DeliveryReceipt:
    message_id: str
    delivered_at_utc: str
    evidence_ref: str


class TrustedPort(Protocol):
    """Must enforce the *existing* live R5 rules and serial publication lock.

    Lock must be coordinated with other writers of the original R5 runtime and
    version activator, not merely a new independent mutex. Sender needs durable
    idempotency or a real downstream reconciliation API.
    """

    def locked(self) -> AbstractContextManager[None]: ...
    def preflight(self, request: ReleaseRequest) -> TrustedSnapshot: ...
    def source_bytes(self, request: ReleaseRequest, snapshot: TrustedSnapshot) -> bytes: ...
    def send_exact(self, request: ReleaseRequest, payload: bytes) -> DeliveryReceipt: ...
    def record_actual_delivery(self, request: ReleaseRequest,
                               receipt: DeliveryReceipt,
                               expected_runtime_sha256: str) -> None: ...


class Journal:
    """Durable attempt ledger. MUST reside outside model-writable directories."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), timeout=15, isolation_level=None)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
            attempt_id TEXT PRIMARY KEY,
            payload_hash TEXT NOT NULL,
            state TEXT NOT NULL,
            message_id TEXT,
            receipt_json TEXT
        )""")

    def close(self):
        self.db.close()

    def assert_unblocked(self):
        row = self.db.execute("SELECT attempt_id FROM deliveries WHERE state IN "
                              "('SENDING','SENT','NEEDS_RECONCILIATION') LIMIT 1").fetchone()
        if row:
            raise ReleaseDenied("UNRESOLVED_DELIVERY_BLOCKS_NEXT")

    def prepare(self, attempt_id: str, payload_hash: str):
        if not attempt_id or not payload_hash:
            raise ReleaseDenied("EMPTY_ATTEMPT_ID")
        try:
            self.db.execute("INSERT INTO deliveries(attempt_id,payload_hash,state) VALUES (?,?,?)",
                            (attempt_id, payload_hash, 'SENDING'))
        except sqlite3.IntegrityError as exc:
            raise ReleaseDenied("ATTEMPT_ALREADY_EXISTS") from exc

    def state(self, attempt_id: str) -> str | None:
        row = self.db.execute("SELECT state FROM deliveries WHERE attempt_id=?", (attempt_id,)).fetchone()
        return row[0] if row else None

    def mark_sent(self, attempt_id: str, receipt: DeliveryReceipt):
        cur = self.db.execute("UPDATE deliveries SET state='SENT', message_id=?,receipt_json=? "
                              "WHERE attempt_id=? AND state='SENDING'",
                              (receipt.message_id, json.dumps(receipt.__dict__, ensure_ascii=False), attempt_id))
        if cur.rowcount != 1:
            raise ReleaseDenied("JOURNAL_INVALID_TRANSITION")

    def mark_reconciliation(self, attempt_id: str):
        self.db.execute("UPDATE deliveries SET state='NEEDS_RECONCILIATION' "
                        "WHERE attempt_id=? AND state IN ('SENDING','SENT')", (attempt_id,))

    def mark_recorded(self, attempt_id: str):
        cur = self.db.execute("UPDATE deliveries SET state='RECORDED' "
                              "WHERE attempt_id=? AND state='SENT'", (attempt_id,))
        if cur.rowcount != 1:
            raise ReleaseDenied("JOURNAL_INVALID_TRANSITION")


def verify_signed_approval(request: ReleaseRequest, snapshot: TrustedSnapshot,
                           approval: Approval, reviewer_public_key: Ed25519PublicKey,
                           review_evidence: bytes, expected_binding_digest: str) -> None:
    """Verify an externally approved A-K review for *exact* bytes and material.

    This cryptographic check does NOT perform semantic A-K review or prove the
    signed review's quality. The trusted operator must independently verify
    reviewer identity, evidence provenance and public-key trust.
    """
    if not isinstance(approval, Approval):
        raise ReleaseDenied('INDEPENDENT_AK_APPROVAL_MISSING')
    if (not isinstance(approval.checks, dict) or set(approval.checks) != set(AK)
        or not all(approval.checks[k] is True for k in AK)):
        raise ReleaseDenied('AK_INCOMPLETE_OR_FAILED')
    if (not isinstance(approval.reviewer, str) or not approval.reviewer.strip()
        or not isinstance(request.draft_author, str)
        or approval.reviewer.strip().casefold() == request.draft_author.strip().casefold()
        or not isinstance(approval.review_evidence_ref, str)
        or re.fullmatch(r'sha256:[0-9a-f]{64}', approval.review_evidence_ref) is None):
        raise ReleaseDenied('INDEPENDENT_REVIEW_NOT_GROUNDED')
    if (not isinstance(review_evidence, bytes) or not review_evidence
        or len(review_evidence) > 5_000_000
        or approval.review_evidence_ref != 'sha256:' + sha256(review_evidence).hexdigest()):
        raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED')
    verify_review_source_binding(review_evidence, expected_binding_digest)
    if type(approval.expires_unix) is not int or approval.expires_unix <= int(time.time()):
        raise ReleaseDenied('APPROVAL_EXPIRED')
    expected = {
        'approved_commit': snapshot.approved_commit,
        'activity_id': request.activity_id,
        'stage_id': request.stage_id,
        'material_id': request.material_id,
        'audience': request.audience,
        'payload_sha256': sha256(request.payload).hexdigest(),
    }
    if any(getattr(approval, k) != v for k,v in expected.items()):
        raise ReleaseDenied('APPROVAL_SCOPE_OR_BYTES_MISMATCH')
    if not isinstance(reviewer_public_key, Ed25519PublicKey):
        raise ReleaseDenied('EXTERNAL_REVIEW_KEY_NOT_ED25519')
    try:
        if not isinstance(approval.signature_hex, str):
            raise ValueError('not a hex signature')
        signature = bytes.fromhex(approval.signature_hex)
        reviewer_public_key.verify(signature, approval_message(approval.signed_fields()))
    except (ValueError, InvalidSignature, TypeError, OverflowError) as exc:
        raise ReleaseDenied('INVALID_APPROVAL_SIGNATURE') from exc



class ControlledRelease:
    def __init__(self, port: TrustedPort, journal: Journal,
                 reviewer_public_key: Ed25519PublicKey, pinned_commit: str,
                 review_evidence: bytes, source_binding_sha256: str):
        self.source_binding_sha256 = source_binding_sha256
        self.review_evidence = review_evidence
        self.port = port
        self.journal = journal
        self.reviewer_public_key = reviewer_public_key
        self.pinned_commit = pinned_commit

    def _check_approval(self, request: ReleaseRequest, snapshot: TrustedSnapshot, approval: Approval):
        # Use ONE shared validator for both CLI prepublication and actual send.
        # Divergent implementations would permit signature/scope bypasses.
        verify_signed_approval(request, snapshot, approval, self.reviewer_public_key, self.review_evidence, self.source_binding_sha256)

    def publish(self, request: ReleaseRequest, approval: Approval) -> DeliveryReceipt:
        if request.audience != 'student':
            raise ReleaseDenied('INVALID_STUDENT_CHANNEL_AUDIENCE')
        if request.attachments:
            raise ReleaseDenied('UNSUPPORTED_MEDIA_NEEDS_SEPARATE_REVIEW')
        if not isinstance(request.payload, bytes) or not request.payload:
            raise ReleaseDenied('EMPTY_OR_NONBINARY_PAYLOAD')
        # Any leaked or unverifiable Markdown/HTML media are not supported by MVP.
        if b'![' in request.payload or b'<img' in request.payload.lower():
            raise ReleaseDenied('UNSUPPORTED_INLINE_MEDIA')
        with self.port.locked():
            self.journal.assert_unblocked()
            # Port is responsible for real R5 consult, a valid user authorization,
            # registered stage/material/audience, all freeze and clock constraints.
            snapshot = self.port.preflight(request)
            if snapshot.approved_commit != self.pinned_commit:
                raise ReleaseDenied('ACTIVE_COMMIT_NOT_PINNED')
            source = self.port.source_bytes(request, snapshot)
            if not isinstance(source, bytes) or sha256(source).hexdigest() != snapshot.material_sha256:
                raise ReleaseDenied('SOURCE_BYTES_NOT_VERIFIED')
            if source != request.payload:
                raise ReleaseDenied('DRAFT_DIFFERS_FROM_APPROVED_SOURCE')
            self._check_approval(request, snapshot, approval)
            # A second R5 and source-version snapshot must match under shared lock.
            if self.port.preflight(request) != snapshot:
                raise ReleaseDenied('R5_OR_RUNTIME_CHANGED_BEFORE_SEND')
            if self.port.source_bytes(request, snapshot) != source:
                raise ReleaseDenied('SOURCE_CHANGED_BEFORE_SEND')
            self.journal.prepare(request.attempt_id, sha256(source).hexdigest())
            try:
                receipt = self.port.send_exact(request, source)
                if not receipt.message_id or not receipt.delivered_at_utc or not receipt.evidence_ref:
                    raise ValueError('send outcome missing trustworthy receipt')
            except Exception as exc:
                self.journal.mark_reconciliation(request.attempt_id)
                raise ReleaseDenied('SEND_OUTCOME_UNKNOWN_RECONCILIATION_REQUIRED') from exc
            self.journal.mark_sent(request.attempt_id, receipt)
            try:
                # Post-send trusted registration, never a simulated pre-send write.
                self.port.record_actual_delivery(request, receipt, snapshot.runtime_sha256)
            except Exception as exc:
                self.journal.mark_reconciliation(request.attempt_id)
                raise ReleaseDenied('DELIVERED_NOT_RECORDED_RECONCILIATION_REQUIRED') from exc
            self.journal.mark_recorded(request.attempt_id)
            return receipt