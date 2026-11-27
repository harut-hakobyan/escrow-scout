import json,os,signal,subprocess,sys,tempfile,threading,time,unittest
from pathlib import Path
from scout import Feed,UnsafeResponse,evaluate,now,run
from sandbox import fixture,make_server

class ScoutTests(unittest.TestCase):
 def classify(self,kind,sandbox=True):
    q=fixture(kind);return evaluate(q,q['id'],now(),sandbox)
 def test_verified_sandbox_never_crosses_into_live(self):
    self.assertEqual(self.classify('verified').state,'match')
    self.assertEqual(self.classify('verified',False).state,'review')
 def test_hard_failures(self):
    expected={'unfunded':'no_verified_buyer_funding','promo':'not_a_buyer_job',
              'entry_limit':'sandbox_submission_limit_reached','call_required':'live_call',
              'deposit':'off_platform_payment','injection':'suspicious_instruction','needs_human':'in_person_work'}
    for k,v in expected.items():
        with self.subTest(k=k):
            result=self.classify(k)
            self.assertEqual(result.state,'skip');self.assertIn(v,result.reasons)
 def test_review_path(self):
    for k in ('fee_required','no_proof'):
        self.assertEqual(self.classify(k).state,'review')
 def test_exact_id(self):
    q=fixture('verified')
    self.assertEqual(evaluate(q,'incorrect',now(),True).reasons,['detail_missing_or_id_mismatch'])
 def test_unsafe_urls(self):
    with self.assertRaises(ValueError):Feed('https://untrusted.invalid')
    with self.assertRaises(UnsafeResponse):Feed().get('/v1/start')
 def test_e2e_retry_and_audit(self):
    with tempfile.TemporaryDirectory() as d,make_server(retry_once=True) as s:
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        try:
            path=Path(d);r=run(Feed(f'http://127.0.0.1:{s.server_port}'),path,False)
            self.assertEqual(r['counts'],{'match':1,'skip':7,'review':2})
            trace=[json.loads(x) for x in next(path.glob('*.jsonl')).read_text().splitlines()]
            self.assertTrue(any(x.get('outcome')=='http_503' for x in trace))
            self.assertEqual(trace[-1]['state'],'complete')
            self.assertNotIn('Send credentials',json.dumps(trace))
            self.assertEqual(next(path.glob('*.json')).is_file(),True)
        finally:s.shutdown();t.join()
 def test_stop_switch(self):
    with tempfile.TemporaryDirectory() as d:
        path=Path(d);(path/'STOP').touch()
        r=run(Feed(),path,False)
        self.assertEqual(r['state'],'cancelled');self.assertEqual(r['decisions'],[])
 def test_signal_interrupts_slow_fetch(self):
    with tempfile.TemporaryDirectory() as d,make_server(lag=4) as s:
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        p=subprocess.Popen([sys.executable,'scout.py','--sandbox-base',f'http://127.0.0.1:{s.server_port}','--out',d],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            self.assertIn('trigger',p.stdout.readline())
            time.sleep(.3);start=time.monotonic();p.send_signal(signal.SIGTERM)
            p.communicate(timeout=2)
            self.assertLess(time.monotonic()-start,2)
            self.assertEqual(p.returncode,130)
            self.assertEqual(json.loads(next(Path(d).glob('*.json')).read_text())['state'],'cancelled')
        finally:
            if p.poll() is None:p.kill();p.communicate()
            s.shutdown();t.join()
if __name__=='__main__':unittest.main()
