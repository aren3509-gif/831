"""831 standalone browser classroom channel, CURRENTLY DAY 1 CONTINUATION ONLY.

DO NOT run inside Codex or against real teaching without independent review,
a legitimately opened class and a protected OS trust boundary. No workaround
for Codex native free-form replies is claimed or provided.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from controlled_loopback_display import LocalStudentDisplay
from release_adapter import Approval, ControlledRelease, Journal, ReleaseDenied, ReleaseRequest, source_binding_digest
from prepublish_verify import strict_object
from trusted_source import SourceBinding
from trusted_browser_port import Day1TrustedBrowserPort


def ensure_external_secret_path(repo_root: Path, item: Path) -> None:
    if item.resolve().is_relative_to(repo_root.resolve()):
        raise ReleaseDenied('TRUSTED_PUBLISHER_SECRETS_OR_JOURNAL_INSIDE_CODEX_REPO')


def ensure_publisher_code_separate(repo_root: Path, code_file: Path) -> None:
    """A publisher inside the mutable teaching checkout is not a trusted boundary."""
    if code_file.resolve().is_relative_to(repo_root.resolve()):
        raise ReleaseDenied('PUBLISHER_CODE_INSIDE_TEACHING_CHECKOUT')


def run(args: argparse.Namespace) -> dict:
    root = args.repo_root.resolve()
    ensure_publisher_code_separate(root, Path(__file__))
    for file_path in (args.source_binding,args.signed_review,args.reviewer_public_key,
                      args.review_evidence_file,args.journal):
        ensure_external_secret_path(root,Path(file_path))
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ReleaseDenied('LOCAL_STUDENT_TERMINAL_REQUIRED')
    request_data=strict_object(args.request, {'attempt_id','activity_id','stage_id',
                                            'material_id','audience','payload_utf8','draft_author'})
    if not isinstance(request_data['payload_utf8'],str):
        raise ReleaseDenied('REQUEST_PAYLOAD_INVALID')
    req=ReleaseRequest(request_data['attempt_id'],request_data['activity_id'],
                       request_data['stage_id'],request_data['material_id'],
                       request_data['audience'],request_data['payload_utf8'].encode('utf-8'),
                       request_data['draft_author'])
    binding=SourceBinding.from_dict(strict_object(args.source_binding,set(SourceBinding.__dataclass_fields__)))
    approval=Approval(**strict_object(args.signed_review,set(Approval.__dataclass_fields__)))
    try:pub=serialization.load_pem_public_key(args.reviewer_public_key.read_bytes())
    except (ValueError,TypeError,OSError) as exc:raise ReleaseDenied('REVIEW_PUBLIC_KEY_INVALID') from exc
    if not isinstance(pub,Ed25519PublicKey):
        raise ReleaseDenied('REVIEW_PUBLIC_KEY_NOT_ED25519')
    # Never print the content, private signing material or full browser bearer URL
    # into Codex. The URL is displayed only on this trusted local TTY.
    journal=Journal(args.journal)
    display=LocalStudentDisplay()
    try:
        port=Day1TrustedBrowserPort(
            root,args.approved_commit,binding,args.expected_teaching_holder,
            display,url_callback=lambda url: print('\n831 安全本地教学窗口：'+url+'\n请在本机浏览器打开并确认已看到正文。',flush=True),
            ack_timeout=args.ack_timeout)
        try:
            evidence = args.review_evidence_file.read_bytes()
        except OSError as exc:
            raise ReleaseDenied('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED') from exc
        publisher=ControlledRelease(port,journal,pub,args.approved_commit,evidence,source_binding_digest(binding.__dict__))
        receipt=publisher.publish(req,approval)
        return {'status':'RECORDED_IN_ORIGINAL_TRUSTED_R5','messageId':receipt.message_id,
                'deliveredAtUTC':receipt.delivered_at_utc,
                'actualMessageSent':True,'actualR5DeliveryRecorded':True}
    finally:
        display.close()
        journal.close()


def main() -> int:
    p=argparse.ArgumentParser(description='831 local controlled Day-1 lesson only')
    p.add_argument('--repo-root',required=True,type=Path)
    p.add_argument('--approved-commit',required=True)
    p.add_argument('--expected-teaching-holder',required=True)
    p.add_argument('--request',required=True,type=Path)
    p.add_argument('--source-binding',required=True,type=Path)
    p.add_argument('--signed-review',required=True,type=Path)
    p.add_argument('--reviewer-public-key',required=True,type=Path)
    p.add_argument('--review-evidence-file',required=True,type=Path)
    p.add_argument('--journal',required=True,type=Path)
    p.add_argument('--ack-timeout',type=int,default=180)
    a=p.parse_args()
    if not 5<=a.ack_timeout<=3600:
        p.error('ack-timeout must be in [5,3600]')
    try:
        status=run(a)
        print(json.dumps(status,ensure_ascii=False))
        return 0
    except ReleaseDenied as exc:
        print(json.dumps({'status':'BLOCKED','reasonCode':exc.code,
                          'actualR5DeliveryRecorded':False},ensure_ascii=False))
        return 2
    except Exception:
        print(json.dumps({'status':'BLOCKED','reasonCode':'PUBLISHER_INTERNAL_ERROR',
                          'actualR5DeliveryRecorded':False},ensure_ascii=False))
        return 2


if __name__=='__main__':
    raise SystemExit(main())