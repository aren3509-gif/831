"""CLI verifier tests with synthetic Git and fake R5 only, NOT real 831 R5."""
import json
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from time import time
from tempfile import TemporaryDirectory
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from test_trusted_preflight import SyntheticCheckout
from release_adapter import AK, Approval, ReleaseDenied, approval_message, source_binding_digest
from prepublish_verify import verify_inputs


class VerifyPrepublication(SyntheticCheckout):
    def setUp(self):
        super().setUp()
        self.admin = TemporaryDirectory(prefix='831-trusted-signature-fixture-')
        self.addCleanup(self.admin.cleanup)
        self.admin_path = Path(self.admin.name)
        self.key = Ed25519PrivateKey.generate()
        self.pubfile = self.admin_path/'reviewer.pem'
        self.pubfile.write_bytes(self.key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo))
        self.request_file = self.admin_path/'request.json'
        self.binding_file = self.admin_path/'binding.json'
        self.approval_file = self.admin_path/'review.json'
        self.evidence_file = self.admin_path/'actual-evidence.txt'
        self.evidence_file.write_bytes((b'831-REVIEWED-SOURCE-BINDING-SHA256:' +
             source_binding_digest(self.binding.__dict__).encode('ascii') +
             b'\nsynthetic-reviewed-evidence-file'))
        self.request_file.write_text(json.dumps(dict(
            attempt_id=self.req.attempt_id, activity_id=self.req.activity_id,
            stage_id=self.req.stage_id, material_id=self.req.material_id,
            audience=self.req.audience,payload_utf8=self.exact.decode('utf-8'),
            draft_author=self.req.draft_author),ensure_ascii=False), encoding='utf-8')
        self.binding_file.write_text(json.dumps(asdict(self.binding),ensure_ascii=False),encoding='utf-8')
        self.write_review()

    def write_review(self, **overrides):
        review = dict(approved_commit=self.commit,activity_id=self.req.activity_id,
                      stage_id=self.req.stage_id, material_id=self.req.material_id,
                      audience=self.req.audience,payload_sha256=sha256(self.exact).hexdigest(),
                      reviewer='independent-real-review-required',review_evidence_ref='sha256:' + sha256(self.evidence_file.read_bytes()).hexdigest(),
                      checks={c:True for c in AK},expires_unix=int(time())+3600)
        review.update(overrides)
        sig=self.key.sign(approval_message(review)).hex()
        review['signature_hex']=sig
        self.approval_file.write_text(json.dumps(review,ensure_ascii=False),encoding='utf-8')

    def verify(self):
        return verify_inputs(self.root,self.commit,self.request_file,self.binding_file,
                             self.approval_file,self.pubfile,self.evidence_file,'SyntheticTeacher')

    def test_synthetic_signed_positive_no_send(self):
        result=self.verify()
        self.assertTrue(result['prepublicationChecksPassed'])
        self.assertFalse(result['messageSent'])
        self.assertFalse(result['authorizedToSendFromCodexChat'])

    def test_missing_review_signature_denied(self):
        review=json.loads(self.approval_file.read_text());review['signature_hex']='00'*64
        self.approval_file.write_text(json.dumps(review),encoding='utf-8')
        self.denied('INVALID_APPROVAL_SIGNATURE',self.verify)

    def test_wrong_reviewer_key_denied(self):
        other=Ed25519PrivateKey.generate().public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo)
        self.pubfile.write_bytes(other)
        self.denied('INVALID_APPROVAL_SIGNATURE',self.verify)

    def test_ak_missing_denied(self):
        self.write_review(checks={c:True for c in AK if c!='K'})
        self.denied('AK_INCOMPLETE_OR_FAILED',self.verify)

    def test_ak_expired_denied(self):
        self.write_review(expires_unix=int(time())-60)
        self.denied('APPROVAL_EXPIRED',self.verify)

    def test_ak_reviewer_is_author_denied(self):
        self.write_review(reviewer=self.req.draft_author)
        self.denied('INDEPENDENT_REVIEW_NOT_GROUNDED',self.verify)

    def test_unsigned_binding_tampering_rejected_via_digest(self):
        obj=json.loads(self.binding_file.read_text())
        obj['reviewed_file_sha256']='f'*64
        self.binding_file.write_text(json.dumps(obj),encoding='utf-8')
        self.denied('APPROVED_SOURCE_HASH_MISMATCH',self.verify)

    def test_candidate_tamper_denied(self):
        obj=json.loads(self.request_file.read_text())
        obj['payload_utf8']+='!'
        self.request_file.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
        self.denied('ACTUAL_STUDENT_TEXT_MISMATCH',self.verify)

    def test_review_evidence_mutated_after_signature_denied(self):
        self.evidence_file.write_bytes(b'modified after reviewer signing')
        self.denied('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED', self.verify)

    def test_same_text_but_unreviewed_json_pointer_denied(self):
        obj=json.loads(self.binding_file.read_text())
        obj['json_pointer']='/rounds/0/teacherTextDuplicate'
        self.binding_file.write_text(json.dumps(obj),encoding='utf-8')
        self.denied('REVIEW_SOURCE_BINDING_UNVERIFIED',self.verify)

    def test_missing_review_evidence_denied(self):
        self.evidence_file.unlink()
        self.denied('INDEPENDENT_REVIEW_EVIDENCE_NOT_VERIFIED', self.verify)

    def test_malformed_binding_denied(self):
        self.binding_file.write_text('{}',encoding='utf-8')
        self.denied('TRUSTED_INPUT_SCHEMA_INVALID',self.verify)


if __name__=='__main__':
    unittest.main()


def load_tests(loader, standard_tests, pattern):
    # The fixture class is imported for reuse but should not be rediscovered;
    # its 16 tests run once from test_trusted_preflight.py.
    suite = unittest.TestSuite()
    for name in sorted(n for n in VerifyPrepublication.__dict__ if n.startswith('test_')):
        suite.addTest(VerifyPrepublication(name))
    return suite