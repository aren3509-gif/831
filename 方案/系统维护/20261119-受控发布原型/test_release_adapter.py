"""20 contract cases using SIMULATED ports, plus supplemental security tests.

These tests DO NOT run the actual 831 R5, contact GitHub, send messages,
or append real learning records. Running them never authorizes a lesson.
"""

import unittest
from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from release_adapter import (
    AK, Approval, ControlledRelease, DeliveryReceipt, Journal,
    ReleaseDenied, ReleaseRequest, TrustedSnapshot, approval_message,
)

REVIEW_EVIDENCE = (b'831-REVIEWED-SOURCE-BINDING-SHA256:' + b'a'*64 +\
                   b'\n831 synthetic independently reviewed evidence for tests only')
BASE = 'a' * 40
FUTURE = 'b' * 40
TEXT = '教材已审正文：预算约束要从已知条件开始讲。'.encode('utf-8')


class SimulatedPort:
    """Not a substitute for the repository's real trusted R5 wiring."""

    def __init__(self):
        self.commit = BASE
        self.source = TEXT
        self.runtime_hash = 'c' * 64
        self.admission_hash = 'd' * 64
        self.phase_id = 'R5-FIRST:A1#TEACH'
        self.authorized = True
        self.formal_started = True
        self.release_allowed = True
        self.r5_errors = []
        self.preflight_count = 0
        self.change_on_second_preflight = False
        self.protected_unfrozen = False
        self.insufficient_budget = False
        self.frozen_history_mutation = False
        self.reviewed_upgrade = False
        self.safe_switch_boundary = False
        self.fail_send = False
        self.fail_record = False
        self.send_count = 0
        self.recorded = []
        self.frozen_history = ('submitted draft frozen', '335.5017 minutes', '63 snapshots')

    def locked(self):
        return nullcontext()

    def preflight(self, request):
        self.preflight_count += 1
        if not self.authorized or not self.formal_started:
            raise ReleaseDenied('R5_NO_USER_START_AUTHORIZATION')
        if not self.release_allowed:
            raise ReleaseDenied('R5_CLASSROOM_NOT_OPEN')
        if self.r5_errors:
            raise ReleaseDenied('R5_REJECTED')
        if request.activity_id != 'TOOL:T02.base:budget' or request.stage_id != self.phase_id or request.material_id != 'M-TEACH-A1':
            raise ReleaseDenied('R5_STAGE_MATERIAL_MISMATCH')
        if self.protected_unfrozen:
            raise ReleaseDenied('R5_PROTECTED_PAPER_NOT_FROZEN')
        if self.insufficient_budget:
            raise ReleaseDenied('R5_BUDGET_NOT_AVAILABLE')
        if self.frozen_history_mutation:
            raise ReleaseDenied('R5_PROTECTED_HISTORY_MUTATION')
        if self.change_on_second_preflight and self.preflight_count == 2:
            self.runtime_hash = 'e' * 64
        return TrustedSnapshot(
            approved_commit=self.commit,
            runtime_sha256=self.runtime_hash,
            admission_sha256=self.admission_hash,
            material_sha256=sha256(self.source).hexdigest(),
            phase_id=self.phase_id,
        )

    def source_bytes(self, request, snapshot):
        return self.source

    def send_exact(self, request, payload):
        self.send_count += 1
        if self.fail_send:
            raise TimeoutError('simulated ambiguous send outcome')
        assert payload == self.source
        return DeliveryReceipt('mock-msg-' + str(self.send_count),
                               '2026-11-19T02:01:00Z',
                               'simulation-only; no real delivery')

    def record_actual_delivery(self, request, receipt, expected_runtime_sha256):
        if self.fail_record:
            raise RuntimeError('simulated CAS or record failure')
        assert self.runtime_hash == expected_runtime_sha256
        self.recorded.append((request.attempt_id, receipt.message_id))

    def activate_future(self):
        if not (self.reviewed_upgrade and self.safe_switch_boundary):
            raise ReleaseDenied('UPGRADE_REVIEW_OR_BOUNDARY_MISSING')
        self.commit = FUTURE
        self.admission_hash = 'f' * 64


class ControlledReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.journal = Journal(Path(self.tmp.name)/'external-trusted-ledger.sqlite3')
        self.port = SimulatedPort()
        self.private_key = Ed25519PrivateKey.generate() # test fixture only; never stored in Git
        self.gate = ControlledRelease(self.port, self.journal,
                                      self.private_key.public_key(), BASE, REVIEW_EVIDENCE, 'a'*64)
        self.req = ReleaseRequest('attempt-one', 'TOOL:T02.base:budget',
                                  'R5-FIRST:A1#TEACH', 'M-TEACH-A1',
                                  'student', TEXT, 'codex-drafter')

    def tearDown(self):
        self.journal.close()
        self.tmp.cleanup()

    def approval(self, request=None, **changes):
        req = request or self.req
        args = dict(approved_commit=self.port.commit,
                    activity_id=req.activity_id, stage_id=req.stage_id,
                    material_id=req.material_id, audience=req.audience,
                    payload_sha256=sha256(req.payload).hexdigest(),
                    reviewer='independent-verified-reviewer',
                    review_evidence_ref='sha256:' + sha256(REVIEW_EVIDENCE).hexdigest(),
                    checks={letter: True for letter in AK},
                    expires_unix=int(time()) + 3600,
                    signature_hex='')
        args.update(changes)
        unsigned = Approval(**args)
        signature = self.private_key.sign(approval_message(unsigned.signed_fields()))
        return replace(unsigned, signature_hex=signature.hex())

    def rejected(self, code, req=None, approval=None):
        req = req or self.req
        with self.assertRaises(ReleaseDenied) as caught:
            self.gate.publish(req, approval if approval is not None else self.approval(req))
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.port.send_count, 0)
        self.assertEqual(self.port.recorded, [])

    def test_N01_no_real_authorization(self):
        self.port.authorized = False
        self.rejected('R5_NO_USER_START_AUTHORIZATION')

    def test_N02_static_admission_cannot_open_classroom(self):
        self.port.release_allowed = False
        self.rejected('R5_CLASSROOM_NOT_OPEN')

    def test_N03_mismatched_stage_material(self):
        self.rejected('R5_STAGE_MATERIAL_MISMATCH', replace(self.req, material_id='unregistered'))

    def test_N04_protected_answer_before_freeze(self):
        self.port.protected_unfrozen = True
        self.rejected('R5_PROTECTED_PAPER_NOT_FROZEN')

    def test_N05_changed_one_byte_invalidates_review_and_source(self):
        self.rejected('DRAFT_DIFFERS_FROM_APPROVED_SOURCE',
                      replace(self.req, payload=TEXT + b'.'))

    def test_N06_self_approval_untrusted_signature(self):
        self.rejected('INVALID_APPROVAL_SIGNATURE',
                      approval=replace(self.approval(), signature_hex='00' * 64))

    def test_N07_source_commit_differs_from_pinned_version(self):
        self.port.commit = FUTURE
        self.rejected('ACTIVE_COMMIT_NOT_PINNED')

    def test_N08_runtime_changed_between_admission_and_send(self):
        self.port.change_on_second_preflight = True
        self.rejected('R5_OR_RUNTIME_CHANGED_BEFORE_SEND')

    def test_N09_no_independent_AK_approval(self):
        self.rejected('INDEPENDENT_AK_APPROVAL_MISSING', approval=False)

    def test_N10_unreviewed_inline_image(self):
        r = replace(self.req, payload=b'![image](unknown.png)')
        self.rejected('UNSUPPORTED_INLINE_MEDIA', r)

    def test_N11_insufficient_real_time_budget(self):
        self.port.insufficient_budget = True
        self.rejected('R5_BUDGET_NOT_AVAILABLE')

    def test_N12_teacher_only_material_to_student(self):
        self.port.r5_errors = ['teacher private material']
        self.rejected('R5_REJECTED')

    def test_N13_protected_history_mutation_attempt(self):
        self.port.frozen_history_mutation = True
        old = self.port.frozen_history
        self.rejected('R5_PROTECTED_HISTORY_MUTATION')
        self.assertEqual(self.port.frozen_history, old)

    def test_N14_repeated_attempt_id_never_sends_twice(self):
        review = self.approval()
        self.gate.publish(self.req, review)
        self.assertEqual(self.journal.state('attempt-one'), 'RECORDED')
        with self.assertRaises(ReleaseDenied) as caught:
            self.gate.publish(self.req, review)
        self.assertEqual(caught.exception.code, 'ATTEMPT_ALREADY_EXISTS')
        self.assertEqual(self.port.send_count, 1)
        self.assertEqual(len(self.port.recorded), 1)

    def test_N15_successful_send_but_record_fails(self):
        self.port.fail_record = True
        with self.assertRaises(ReleaseDenied) as caught:
            self.gate.publish(self.req, self.approval())
        self.assertEqual(caught.exception.code, 'DELIVERED_NOT_RECORDED_RECONCILIATION_REQUIRED')
        self.assertEqual(self.journal.state('attempt-one'), 'NEEDS_RECONCILIATION')
        with self.assertRaises(ReleaseDenied) as next_attempt:
            self.gate.publish(replace(self.req, attempt_id='new-attempt'), self.approval())
        self.assertEqual(next_attempt.exception.code, 'UNRESOLVED_DELIVERY_BLOCKS_NEXT')
        self.assertEqual(self.port.send_count, 1)

    def test_N16_future_day_edits_cannot_move_pin(self):
        simulated_maintenance_commit = FUTURE
        self.assertNotEqual(simulated_maintenance_commit, self.gate.pinned_commit)
        self.assertEqual(self.port.commit, BASE)
        receipt = self.gate.publish(self.req, self.approval())
        self.assertTrue(receipt.message_id)
        self.assertEqual(self.port.commit, BASE)

    def test_N17_unreviewed_future_version_activation_rejected(self):
        with self.assertRaises(ReleaseDenied) as caught:
            self.port.activate_future()
        self.assertEqual(caught.exception.code, 'UPGRADE_REVIEW_OR_BOUNDARY_MISSING')
        self.assertEqual(self.port.commit, BASE)

    def test_P01_only_exact_approved_content_and_real_receipt(self):
        review = self.approval()
        rec = self.gate.publish(self.req, review)
        self.assertTrue(rec.message_id.startswith('mock-msg-'))
        self.assertEqual(self.journal.state('attempt-one'), 'RECORDED')
        self.assertEqual(self.port.send_count, 1)
        self.assertEqual(self.port.recorded, [('attempt-one', rec.message_id)])

    def test_P02_restart_review_adds_only_delivery_record_simulated(self):
        history_before = self.port.frozen_history
        self.gate.publish(self.req, self.approval())
        self.assertEqual(self.port.frozen_history, history_before)
        self.assertEqual(len(self.port.recorded), 1)
        # Real R5 clock-day1-restart-delivery and historical-data invariants
        # must be verified separately in a protected isolated checkout.

    def test_P03_reviewed_future_upgrade_only_at_boundary_simulated(self):
        self.port.reviewed_upgrade = True
        with self.assertRaises(ReleaseDenied):
            self.port.activate_future()
        self.port.safe_switch_boundary = True
        self.port.activate_future()
        self.assertEqual(self.port.commit, FUTURE)
        self.assertEqual(self.gate.pinned_commit, BASE)
        self.rejected('ACTIVE_COMMIT_NOT_PINNED')

    def test_S01_expired_approval(self):
        self.rejected('APPROVAL_EXPIRED', approval=self.approval(expires_unix=int(time())-1))

    def test_S02_AK_not_fully_approved(self):
        flags={letter: True for letter in AK}
        flags['F']=False
        self.rejected('AK_INCOMPLETE_OR_FAILED', approval=self.approval(checks=flags))

    def test_S03_reviewer_cannot_equal_drafter(self):
        self.rejected('INDEPENDENT_REVIEW_NOT_GROUNDED',
                      approval=self.approval(reviewer='codex-drafter'))

    def test_S10_reviewer_casefold_identity_must_be_independent(self):
        self.rejected('INDEPENDENT_REVIEW_NOT_GROUNDED',
                      approval=self.approval(reviewer='  CODEX-DRAFTER  '))

    def test_S12_evidence_file_changed_after_signed_review_denied(self):
        self.gate.review_evidence = b'altered review evidence'
        self.rejected('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED')

    def test_S14_review_without_signed_source_pointer_denied(self):
        self.gate.review_evidence=b'831 A-K review without exact source binding'
        signed=self.approval(review_evidence_ref='sha256:' + sha256(self.gate.review_evidence).hexdigest())
        self.rejected('REVIEW_SOURCE_BINDING_UNVERIFIED',approval=signed)

    def test_S15_review_with_different_source_pointer_denied(self):
        self.gate.source_binding_sha256='b'*64
        self.rejected('REVIEW_SOURCE_BINDING_UNVERIFIED')

    def test_S16_header_without_review_body_denied(self):
        self.gate.review_evidence=b'831-REVIEWED-SOURCE-BINDING-SHA256:'+b'a'*64
        signed=self.approval(review_evidence_ref='sha256:'+sha256(self.gate.review_evidence).hexdigest())
        self.rejected('REVIEW_SOURCE_BINDING_UNVERIFIED',approval=signed)

    def test_S13_empty_review_evidence_denied(self):
        self.gate.review_evidence = b''
        self.rejected('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED')

    def test_S11_evidence_must_have_signed_sha256_reference(self):
        self.rejected('INDEPENDENT_REVIEW_NOT_GROUNDED',
                      approval=self.approval(review_evidence_ref='claim-only-pass'))

    def test_S04_send_exception_results_in_no_auto_retry(self):
        self.port.fail_send = True
        with self.assertRaises(ReleaseDenied) as caught:
            self.gate.publish(self.req, self.approval())
        self.assertEqual(caught.exception.code, 'SEND_OUTCOME_UNKNOWN_RECONCILIATION_REQUIRED')
        self.assertEqual(self.journal.state('attempt-one'), 'NEEDS_RECONCILIATION')

    def test_S05_attachment_blocked_preflight(self):
        self.rejected('UNSUPPORTED_MEDIA_NEEDS_SEPARATE_REVIEW',
                      replace(self.req, attachments=('unreviewed.png',)))

    def test_S06_approval_cross_stage_reuse_blocked(self):
        self.rejected('APPROVAL_SCOPE_OR_BYTES_MISMATCH',
                      approval=self.approval(stage_id='another-stage'))

    def test_S07_source_corruption_blocked(self):
        original_preflight=self.port.preflight
        self.port.source_bytes=lambda req,snap:b'corrupted'
        self.rejected('SOURCE_BYTES_NOT_VERIFIED')

    def test_S08_journal_persists_no_retry_across_process(self):
        self.gate.publish(self.req, self.approval())
        self.journal.close()
        self.journal=Journal(Path(self.tmp.name)/'external-trusted-ledger.sqlite3')
        self.gate.journal=self.journal
        with self.assertRaises(ReleaseDenied) as caught:
            self.gate.publish(self.req, self.approval())
        self.assertEqual(caught.exception.code, 'ATTEMPT_ALREADY_EXISTS')
        self.assertEqual(self.port.send_count, 1)


    def test_S09_journal_rejects_missing_or_replayed_sent_transition(self):
        receipt = DeliveryReceipt('mock-trans', '2026-11-19T02:00:00Z', 'test-only')
        with self.assertRaises(ReleaseDenied) as caught:
            self.journal.mark_sent('not-an-attempt', receipt)
        self.assertEqual(caught.exception.code, 'JOURNAL_INVALID_TRANSITION')
        self.journal.prepare('attempt-two', sha256(TEXT).hexdigest())
        self.journal.mark_sent('attempt-two', receipt)
        with self.assertRaises(ReleaseDenied) as caught:
            self.journal.mark_sent('attempt-two', receipt)
        self.assertEqual(caught.exception.code, 'JOURNAL_INVALID_TRANSITION')



if __name__=='__main__':
    unittest.main(verbosity=2)