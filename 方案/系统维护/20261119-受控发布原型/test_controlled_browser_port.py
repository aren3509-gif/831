"""Synthetic browser+R5+CAS tests. Does NOT execute 831's real R5."""
import json
import threading
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from urllib.parse import urlparse,parse_qs,urlencode
from urllib.request import urlopen,Request

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from controlled_loopback_display import LocalStudentDisplay
from release_adapter import AK, Approval, ControlledRelease, Journal, ReleaseDenied, approval_message, source_binding_digest
from test_trusted_preflight import SyntheticCheckout, run
from trusted_browser_port import Day1TrustedBrowserPort
from run_controlled_lesson import ensure_publisher_code_separate
from trusted_r5_preflight import R5_SCRIPT,RUNTIME

FAKE_INSTALLED_R5='''from pathlib import Path
import argparse,json,hashlib
ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'方案/课堂执行/正式课堂运行证据R5.json'
class FakeRecovery:
    @staticmethod
    def acquire_process_runtime_lock(path):
        return open(path,'rb')
    @staticmethod
    def release_process_runtime_lock(handle):
        handle.close()
recovery=FakeRecovery()
def commit_trusted_recovery(operation,expected_sha256,clock_observation):
    assert operation == 'clock-day1-restart-delivery'
    old=RUN.read_bytes()
    assert hashlib.sha256(old).hexdigest() == expected_sha256
    state=json.loads(old)
    review=clock_observation['review']
    request=review['request']
    stage=request['stageId']
    state.setdefault('completedStages',{})[stage]={'actualEvidence':dict(
        wiring='day1-continuation-trusted-delivery-v1',
        deliveredMessageRef=review['deliveredMessageRef'],
        stageId=stage,
        materialIds=review['materialIds'],
        evidence=review['actualDeliveryEvidence'])}
    RUN.write_text(json.dumps(state),encoding='utf-8')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--request');args=p.parse_args()
    r=json.load(open(args.request,encoding='utf-8'))
    allowed=(r.get('materialId')=='m' and r.get('action')=='release')
    print(json.dumps({'allowed':allowed,'reasons':[] if allowed else ['mock no material'],
       'readOnly':True,'studentFactsWritten':0}))
'''


class ControlledBrowserSynthetic(SyntheticCheckout):
    def setUp(self):
        super().setUp()
        self.write(R5_SCRIPT,FAKE_INSTALLED_R5.encode())
        rt=json.loads((self.root/RUNTIME).read_text())
        rt['occupiedClock']['continuationSession']=1
        self.write(RUNTIME,json.dumps(rt).encode())
        run('git','add','.',cwd=self.root)
        run('git','commit','-qm','mock original runtime recorder',cwd=self.root)
        self.commit=run('git','rev-parse','HEAD',cwd=self.root)
        self.tmp2=TemporaryDirectory();self.addCleanup(self.tmp2.cleanup)
        self.journal=Journal(Path(self.tmp2.name)/'publisher-journal.sqlite3')
        self.addCleanup(self.journal.close)
        self.display=LocalStudentDisplay()
        self.addCleanup(self.display.close)
        self.key=Ed25519PrivateKey.generate()
        self.url=None
        self.url_ready=threading.Event()
        def on_url(url):
            self.url=url
            self.url_ready.set()
        self.port=Day1TrustedBrowserPort(self.root,self.commit,self.binding,'SyntheticTeacher',
                                         self.display,on_url,ack_timeout=7)
        self.review_evidence=(b'831-REVIEWED-SOURCE-BINDING-SHA256:' +
                              source_binding_digest(self.binding.__dict__).encode('ascii') +
                              b'\nsynthetic-reviewed-evidence-file')
        self.approval_fields=dict(approved_commit=self.commit,activity_id=self.req.activity_id,
                                  stage_id=self.req.stage_id,material_id=self.req.material_id,
                                  audience='student',payload_sha256=sha256(self.req.payload).hexdigest(),
                                  reviewer='not-real-reviewer-synthetic-only',
                                  review_evidence_ref='sha256:' + sha256(self.review_evidence).hexdigest(),
                                  checks={k:True for k in AK},expires_unix=int(time())+300)
        signature=self.key.sign(approval_message(self.approval_fields)).hex()
        self.approval=Approval(**dict(self.approval_fields,signature_hex=signature))
        self.publisher=ControlledRelease(self.port,self.journal,self.key.public_key(),self.commit,
                                         self.review_evidence,source_binding_digest(self.binding.__dict__))

    def test_end_to_end_browser_ack_then_synthetic_r5_record(self):
        result={}
        def student():
            try:
                if not self.url_ready.wait(7):
                    raise RuntimeError('synthetic student URL not received')
                page=urlopen(self.url,timeout=3).read().decode()
                self.assertIn(self.req.payload.decode(),page)
                token=parse_qs(urlparse(self.url).query)['token'][0]
                ack=Request('http://127.0.0.1:'+str(self.display.server.server_address[1])+'/ack',
                            data=urlencode({'token':token}).encode(),method='POST')
                self.assertEqual(urlopen(ack,timeout=3).status,200)
            except BaseException as exc:result['student_error']=exc
        thread=threading.Thread(target=student,daemon=True);thread.start()
        receipt=self.publisher.publish(self.req,self.approval)
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertNotIn('student_error',result,str(result.get('student_error')))
        self.assertEqual(self.journal.state(self.req.attempt_id),'RECORDED')
        ledger=json.loads((self.root/RUNTIME).read_text())
        actual=ledger['completedStages'][self.req.stage_id]['actualEvidence']
        self.assertEqual(actual['deliveredMessageRef'],receipt.message_id)
        self.assertEqual(actual['evidence']['actualRenderedTextSHA256'],sha256(self.exact).hexdigest())

    def test_day1_continuation_not_open_blocks_before_display(self):
        rt=json.loads((self.root/RUNTIME).read_text())
        rt['occupiedClock']['continuationSession']=None
        self.write(RUNTIME,json.dumps(rt).encode())
        with self.assertRaises(ReleaseDenied) as caught:
            self.publisher.publish(self.req,self.approval)
        self.assertEqual(caught.exception.code,'DAY1_RESTART_CONTINUATION_NOT_OPEN')
        self.assertIsNone(self.url)
        self.assertIsNone(self.journal.state(self.req.attempt_id))

    def test_publisher_program_must_live_outside_teaching_checkout(self):
        with self.assertRaises(ReleaseDenied) as caught:
            ensure_publisher_code_separate(self.root, self.root/'publisher.py')
        self.assertEqual(caught.exception.code, 'PUBLISHER_CODE_INSIDE_TEACHING_CHECKOUT')
        ensure_publisher_code_separate(self.root, Path(__file__))

    def test_day2_must_have_future_trusted_recorder(self):
        rt=json.loads((self.root/RUNTIME).read_text())
        rt['day']=2
        self.write(RUNTIME,json.dumps(rt).encode())
        with self.assertRaises(ReleaseDenied) as caught:
            self.publisher.publish(self.req,self.approval)
        self.assertEqual(caught.exception.code,'DAY1_RESTART_CONTINUATION_NOT_OPEN')
        self.assertIsNone(self.url)


def load_tests(loader,standard_tests,pattern):
    suite=unittest.TestSuite()
    for name in sorted(n for n in ControlledBrowserSynthetic.__dict__ if n.startswith('test_')):
        suite.addTest(ControlledBrowserSynthetic(name))
    return suite


if __name__=='__main__':unittest.main()