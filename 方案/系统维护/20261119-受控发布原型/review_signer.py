"""Sign an *already completed independent* 831 A-K review outside Codex.

This NEVER performs an A-K review, chooses PASS values, creates a signing key,
or grants teaching permission. Run only by a genuinely independent reviewer
with a private key secured OUTSIDE GitHub and Codex-accessible files.
"""
from __future__ import annotations

from hashlib import sha256
import argparse
import json
from pathlib import Path
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from release_adapter import (AK, ReleaseDenied, approval_message,
                             source_binding_digest, verify_review_source_binding)
from trusted_source import SourceBinding

REQUIRED = {'approved_commit','activity_id','stage_id','material_id','audience',
            'payload_sha256','reviewer','checks','expires_unix'}


def resolve_evidence_ref(path: Path) -> str:
    data = path.read_bytes()
    if not data or len(data) > 5_000_000:
        raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_MISSING')
    return 'sha256:' + sha256(data).hexdigest()


def sign_existing_review(review_data: dict, evidence_path: Path, private_key_path: Path,
                         output_path: Path, trusted_repo: Path, source_binding_path: Path) -> dict:
    if set(review_data) != REQUIRED:
        raise ReleaseDenied('INDEPENDENT_REVIEW_FIELDS_INVALID')
    if (not isinstance(review_data['checks'], dict) or set(review_data['checks']) != set(AK)
        or any(review_data['checks'][letter] is not True for letter in AK)):
        raise ReleaseDenied('REVIEW_HAS_UNRESOLVED_AK_ITEMS')
    if not review_data.get('reviewer') or not isinstance(review_data.get('expires_unix'), int):
        raise ReleaseDenied('REVIEW_IDENTITY_OR_EXPIRY_MISSING')
    repo = Path(trusted_repo).resolve()
    # The reviewer/signer operates outside the Codex writable trust domain.
    for item in (private_key_path, output_path):
        if Path(item).resolve().is_relative_to(repo):
            raise ReleaseDenied('SIGNING_KEY_OR_OUTPUT_INSIDE_CODEX_CHECKOUT')
    try:
        key = serialization.load_pem_private_key(Path(private_key_path).read_bytes(),password=None)
    except (ValueError, TypeError, OSError) as exc:
        raise ReleaseDenied('SIGNING_KEY_UNAVAILABLE') from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise ReleaseDenied('SIGNING_KEY_NOT_ED25519')
    try:
        binding=SourceBinding.from_dict(json.loads(Path(source_binding_path).read_text(encoding='utf-8-sig')))
    except (ValueError,OSError,TypeError) as exc:
        raise ReleaseDenied('SOURCE_BINDING_SCHEMA_INVALID') from exc
    if (binding.activity_id,binding.stage_id,binding.material_id,binding.audience)!=(review_data['activity_id'],review_data['stage_id'],review_data['material_id'],review_data['audience']):
        raise ReleaseDenied('REVIEW_SOURCE_BINDING_MATERIAL_MISMATCH')
    try:
        evidence=Path(evidence_path).read_bytes()
    except OSError as exc:
        raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_MISSING') from exc
    if not evidence or len(evidence)>5_000_000:
        raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_MISSING')
    verify_review_source_binding(evidence,source_binding_digest(binding.__dict__))
    fields=dict(review_data,review_evidence_ref='sha256:'+sha256(evidence).hexdigest())
    signed = dict(fields, signature_hex=key.sign(approval_message(fields)).hex())
    out = Path(output_path)
    if out.exists():
        raise ReleaseDenied('SIGNED_REVIEW_EXISTS_NEVER_OVERWRITE')
    out.write_text(json.dumps(signed, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'signed': True,'materialId':fields['material_id'],
            'evidenceFingerprint':fields['review_evidence_ref'],
            'signedFile':str(out),'messageSent':False,'learningRecordUpdated':False}


def main() -> int:
    p=argparse.ArgumentParser(description='831 independent external reviewer signature (does not review or send)')
    p.add_argument('--review-decisions',required=True,type=Path)
    p.add_argument('--evidence-file',required=True,type=Path)
    p.add_argument('--private-key',required=True,type=Path)
    p.add_argument('--signed-output',required=True,type=Path)
    p.add_argument('--repo-root',required=True,type=Path)
    p.add_argument('--source-binding',required=True,type=Path)
    a=p.parse_args()
    try:
        review=json.loads(a.review_decisions.read_text(encoding='utf-8-sig'))
        status=sign_existing_review(review,a.evidence_file,a.private_key,
                                     a.signed_output,a.repo_root,a.source_binding)
        print(json.dumps(status,ensure_ascii=False))
        return 0
    except ReleaseDenied as exc:
        print(json.dumps({'signed':False,'reasonCode':exc.code},ensure_ascii=False))
        return 2
    except Exception:
        print(json.dumps({'signed':False,'reasonCode':'REVIEW_SIGNING_FAILED'},ensure_ascii=False))
        return 2


if __name__=='__main__':
    raise SystemExit(main())