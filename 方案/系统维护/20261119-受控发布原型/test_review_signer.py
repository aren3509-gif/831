"""Synthetic key tests only: not an independent review of actual 831 lessons."""
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from release_adapter import AK, ReleaseDenied, approval_message
from review_signer import sign_existing_review


class SignerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.repo=self.root/'fake-repo';self.repo.mkdir()
        self.independent=self.root/'reviewer-private';self.independent.mkdir()
        self.key=Ed25519PrivateKey.generate()
        self.keypath=self.independent/'key.pem'
        self.keypath.write_bytes(self.key.private_bytes(
            serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        self.evidence=self.independent/'review.md'
        self.evidence.write_text('Synthetic A–K review evidence; not actual 831 mathematics.',encoding='utf-8')
        self.output=self.independent/'approval.json'
        self.fields=dict(approved_commit='a'*40,activity_id='a',stage_id='s',material_id='m',
                         audience='student',payload_sha256=sha256(b'fake').hexdigest(),
                         reviewer='independent-fixture',checks={x:True for x in AK},
                         expires_unix=int(time())+3600)

    def sign(self):
        return sign_existing_review(self.fields,self.evidence,self.keypath,self.output,self.repo)

    def denied(self,code):
        with self.assertRaises(ReleaseDenied) as exc:self.sign()
        self.assertEqual(exc.exception.code,code)

    def test_sign_existing_review(self):
        self.assertTrue(self.sign()['signed'])
        signed=json.loads(self.output.read_text())
        signature=bytes.fromhex(signed.pop('signature_hex'))
        self.key.public_key().verify(signature,approval_message(signed))
        self.assertEqual(signed['review_evidence_ref'],'sha256:'+sha256(self.evidence.read_bytes()).hexdigest())

    def test_not_all_checks_passed(self):
        self.fields['checks']['K']=False
        self.denied('REVIEW_HAS_UNRESOLVED_AK_ITEMS')

    def test_empty_evidence(self):
        self.evidence.write_bytes(b'')
        self.denied('INDEPENDENT_REVIEW_EVIDENCE_MISSING')

    def test_private_key_inside_repo_denied(self):
        self.keypath=self.repo/'private.pem';self.keypath.write_bytes(b'synthetic')
        self.denied('SIGNING_KEY_OR_OUTPUT_INSIDE_CODEX_CHECKOUT')

    def test_output_inside_repo_denied(self):
        self.output=self.repo/'approval.json'
        self.denied('SIGNING_KEY_OR_OUTPUT_INSIDE_CODEX_CHECKOUT')

    def test_existing_signature_never_overwritten(self):
        self.output.write_text('prior')
        self.denied('SIGNED_REVIEW_EXISTS_NEVER_OVERWRITE')


if __name__=='__main__':unittest.main()