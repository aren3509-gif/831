"""831 fail-closed command-line prepublication verification (NEVER SENDS).

Run this only in an OS-protected, trusted publication environment. It reads
current real R5 (via a disposable copy), exact pinned Git source, and a signed
independent A-K review. No successful preflight constitutes a teaching message.
"""
from __future__ import annotations

import argparse
from dataclasses import fields
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from release_adapter import Approval, ReleaseDenied, ReleaseRequest, verify_signed_approval, source_binding_digest
from trusted_source import SourceBinding
from trusted_r5_preflight import InstalledR5Preflight


def strict_object(path: Path, expected_fields: set[str]) -> dict:
    try:
        obj = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (ValueError, OSError) as exc:
        raise ReleaseDenied('TRUSTED_INPUT_UNREADABLE') from exc
    if not isinstance(obj, dict) or set(obj) != expected_fields:
        raise ReleaseDenied('TRUSTED_INPUT_SCHEMA_INVALID')
    return obj


def verify_inputs(root: Path, approved_commit: str, request_file: Path,
                  binding_file: Path, approval_file: Path, reviewer_public_key_file: Path,
                  review_evidence_file: Path, expected_teaching_holder: str) -> dict:
    binding = SourceBinding.from_dict(strict_object(
        binding_file, set(SourceBinding.__dataclass_fields__)))
    r = strict_object(request_file, {'attempt_id','activity_id','stage_id','material_id',
                                     'audience','payload_utf8','draft_author'})
    if not isinstance(r['payload_utf8'], str):
        raise ReleaseDenied('REQUEST_PAYLOAD_INVALID')
    req = ReleaseRequest(r['attempt_id'],r['activity_id'],r['stage_id'],r['material_id'],
                         r['audience'],r['payload_utf8'].encode('utf-8'),r['draft_author'])
    if req.audience != 'student' or not req.payload:
        raise ReleaseDenied('UNSAFE_STUDENT_PAYLOAD')
    if b'![' in req.payload or b'<img' in req.payload.lower():
        raise ReleaseDenied('UNSUPPORTED_INLINE_MEDIA')
    approval_data = strict_object(approval_file, set(Approval.__dataclass_fields__))
    try:
        approval = Approval(**approval_data)
        pub = serialization.load_pem_public_key(Path(reviewer_public_key_file).read_bytes())
    except (ValueError, TypeError, OSError) as exc:
        raise ReleaseDenied('EXTERNAL_REVIEW_KEY_UNREADABLE') from exc
    if not isinstance(pub, Ed25519PublicKey):
        raise ReleaseDenied('EXTERNAL_REVIEW_KEY_NOT_ED25519')
    port = InstalledR5Preflight(root, approved_commit, binding, expected_teaching_holder)
    snapshot = port.preflight(req)
    try:
        evidence = Path(review_evidence_file).read_bytes()
    except OSError as exc:
        raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED') from exc
    verify_signed_approval(req, snapshot, approval, pub, evidence, source_binding_digest(binding.__dict__))
    if port.source_bytes(req, snapshot) != req.payload:
        raise ReleaseDenied('PREPUBLISH_SOURCE_CHANGED')
    # NO release channel/sender is invoked here. The result is deliberately not
    # named "allowed" to prevent confusion with a genuine delivered lesson.
    return {'prepublicationChecksPassed': True, 'authorizedToSendFromCodexChat': False,
            'messageSent': False, 'learningRecordUpdated': False,
            'approvedCommit': snapshot.approved_commit, 'stageId': req.stage_id,
            'materialId': req.material_id, 'candidateSHA256': snapshot.material_sha256,
            'requiresIndependentSenderAndActualDeliveryReceipt': True}


def main() -> int:
    p=argparse.ArgumentParser(description='831: R5 + pinned source + A–K signed prepublication check, no sending')
    p.add_argument('--repo-root',required=True,type=Path)
    p.add_argument('--approved-commit',required=True)
    p.add_argument('--expected-teaching-holder',required=True)
    p.add_argument('--request',required=True,type=Path)
    p.add_argument('--source-binding',required=True,type=Path)
    p.add_argument('--signed-review',required=True,type=Path)
    p.add_argument('--reviewer-public-key',required=True,type=Path)
    p.add_argument('--review-evidence-file',required=True,type=Path)
    a=p.parse_args()
    try:
        result=verify_inputs(a.repo_root,a.approved_commit,a.request,a.source_binding,
                             a.signed_review,a.reviewer_public_key,a.review_evidence_file,
                             a.expected_teaching_holder)
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
        return 0
    except ReleaseDenied as exc:
        print(json.dumps({'prepublicationChecksPassed':False, 'reasonCode':exc.code,
                          'messageSent':False,'learningRecordUpdated':False},ensure_ascii=False))
        return 2
    except Exception:
        # Fail closed; do not reveal unpublished teaching text, path or student data.
        print(json.dumps({'prepublicationChecksPassed':False,'reasonCode':'PREFLIGHT_INTERNAL_ERROR',
                          'messageSent':False,'learningRecordUpdated':False}))
        return 2


if __name__=='__main__':
    raise SystemExit(main())