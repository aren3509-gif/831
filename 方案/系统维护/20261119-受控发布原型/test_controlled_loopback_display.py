"""Local-only HTTP delivery tests, no real 831 learner or original runtime."""
import threading
import time
import unittest
from urllib.request import urlopen, Request
from urllib.parse import urlencode,urlparse,parse_qs
from urllib.error import HTTPError

from controlled_loopback_display import LocalStudentDisplay
from release_adapter import ReleaseDenied


class StudentLoopbackTests(unittest.TestCase):
    def setUp(self):
        self.display=LocalStudentDisplay()
        self.addCleanup(self.display.close)

    def test_loopback_only(self):
        with self.assertRaises(ReleaseDenied) as c:
            LocalStudentDisplay(host='0.0.0.0')
        self.assertEqual(c.exception.code,'LOCAL_DISPLAY_MUST_BE_LOOPBACK_ONLY')

    def test_no_message_without_token(self):
        with self.assertRaises(HTTPError) as c:
            urlopen(f'http://127.0.0.1:{self.display.server.server_address[1]}/lesson',timeout=3)
        self.assertEqual(c.exception.code,404)

    def test_injected_html_is_not_executed_and_ack_is_actual(self):
        content='<script>alert(1)</script>中文正文'
        box={}; ev=threading.Event()
        def on_url(url):box['url']=url;ev.set()
        def present():
            try:box['result']=self.display.present(content.encode(),timeout_seconds=5,on_url=on_url)
            except BaseException as exc:box['exception']=exc
        t=threading.Thread(target=present,daemon=True);t.start()
        self.assertTrue(ev.wait(3))
        wrong=box['url'].replace('token=','token=BAD')
        with self.assertRaises(HTTPError):urlopen(wrong,timeout=3)
        page=urlopen(box['url'],timeout=3).read().decode()
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;中文正文',page)
        self.assertNotIn('<script>',page)
        token=parse_qs(urlparse(box['url']).query)['token'][0]
        ack=Request(f'http://127.0.0.1:{self.display.server.server_address[1]}/ack',
                    data=urlencode({'token':token}).encode(),method='POST')
        self.assertEqual(urlopen(ack,timeout=3).status,200)
        t.join(4)
        self.assertFalse(t.is_alive())
        self.assertNotIn('exception',box)
        receipt,_=box['result']
        self.assertTrue(receipt.message_id.startswith('831-LOCAL:'))
        self.assertTrue(receipt.delivered_at_utc.endswith('Z'))
        # After ACK the previous token is invalidated.
        with self.assertRaises(HTTPError):urlopen(box['url'],timeout=3)

    def test_ack_without_view_is_rejected(self):
        box={};ev=threading.Event()
        def on_url(url):box['url']=url;ev.set()
        t=threading.Thread(target=lambda:box.setdefault('exit',self._present_timeout(on_url)),daemon=True)
        t.start();self.assertTrue(ev.wait(2))
        token=parse_qs(urlparse(box['url']).query)['token'][0]
        ack=Request(f'http://127.0.0.1:{self.display.server.server_address[1]}/ack',
                    data=urlencode({'token':token}).encode(),method='POST')
        with self.assertRaises(HTTPError) as c:urlopen(ack,timeout=3)
        self.assertEqual(c.exception.code,403)
        t.join(4)
        self.assertEqual(box['exit'],'LOCAL_STUDENT_ACK_NOT_RECEIVED')

    def _present_timeout(self,on_url):
        try:self.display.present(b'fixture',timeout_seconds=1,on_url=on_url)
        except ReleaseDenied as e:return e.code
        return 'WRONG_SUCCESS'

    def test_missing_or_bad_utf8_denied(self):
        with self.assertRaises(ReleaseDenied) as e:self.display.present(b'',timeout_seconds=1)
        self.assertEqual(e.exception.code,'LOCAL_DISPLAY_PAYLOAD_INVALID')
        with self.assertRaises(ReleaseDenied) as e:self.display.present(b'\xff',timeout_seconds=1)
        self.assertEqual(e.exception.code,'LOCAL_DISPLAY_BAD_UTF8')


if __name__=='__main__':unittest.main()