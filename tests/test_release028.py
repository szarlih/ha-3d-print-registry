import importlib.util
import tempfile
import unittest
from pathlib import Path

def load(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().parents[1]/'custom_components/print_registry'/f'{name}.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

e=load('events');a=load('automation')
class ReleaseTest(unittest.TestCase):
    def test_timeouts(self):
        self.assertEqual(a.validate({})['request_timeout'],60)
        self.assertEqual(a.validate({})['verify_timeout'],60)
        with self.assertRaises(ValueError): a.validate({'verify_timeout':181})
    def test_pending_guard(self):
        import time
        with tempfile.TemporaryDirectory() as d:
            p=str(Path(d)/'db'); row=dict(id='p',job='j',ts=time.time())
            self.assertTrue(e.claim(p,row,1,10,None,120,135))
            self.assertFalse(e.guard_observe(p,'j','paused','p',row['ts']+70))
            self.assertTrue(e.guard_observe(p,'j','paused','p',row['ts']+140))
            self.assertTrue(e.late_confirmation(p,'j','p'))
            self.assertFalse(e.late_confirmation(p,'j','p'))
            self.assertTrue(e.guard_status(p,'j'))
    def test_stats(self):
        with tempfile.TemporaryDirectory() as d:
            p=str(Path(d)/'db'); rows,_=e.observe(p,'j','f','paused','');row=rows[0]
            e.journal(p,row,'auto_attempt','');e.observe(p,'j','f','printing','');e.journal(p,row,'auto_sent','')
            e.observe(p,'j','f','complete','')
            s=e.statistics(p)['j'];self.assertEqual((s['pauses'],s['attempts'],s['automatic'],s['unattributed']),(1,1,1,0))
            self.assertTrue(s['partial'])
