import importlib.util
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location('resume',Path(__file__).resolve().parents[1]/'custom_components/print_registry/resume.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class Response:
 def __init__(self,status,body): self.status=status;self.body=body
 async def __aenter__(self): return self
 async def __aexit__(self,*args): pass
 async def text(self): return self.body

class Session:
 def __init__(self,result): self.result=result;self.calls=0
 def post(self,*args,**kwargs):
  self.calls+=1
  assert kwargs['allow_redirects'] is False
  if isinstance(self.result,Exception): raise self.result
  return self.result

class ResumeTest(unittest.IsolatedAsyncioTestCase):
 async def test_timeout_blank(self):
  s=Session(TimeoutError());out=await r.request(s,'http://test/resume','secret')
  self.assertEqual(out['outcome'],'timeout');self.assertEqual(out['exception'][0]['type'],'builtins.TimeoutError');self.assertEqual(out['exception'][0]['repr'],'TimeoutError()');self.assertEqual(s.calls,1)
 async def test_ack(self):
  s=Session(Response(200,'{"result":"ok"}'));out=await r.request(s,'http://test/resume','secret')
  self.assertEqual(out['outcome'],'acknowledged');self.assertEqual(out['http_status'],200);self.assertEqual(s.calls,1)
 async def test_http_reject_redact(self):
  s=Session(Response(403,'secret denied'));out=await r.request(s,'http://test/resume','secret')
  self.assertEqual(out['outcome'],'rejected');self.assertNotIn('secret',out['body']);self.assertEqual(s.calls,1)
 async def test_json_reject(self):
  out=await r.request(Session(Response(200,'{"error":{"message":"failure"}}')),'http://test/resume','secret');self.assertEqual(out['outcome'],'rejected')
 async def test_bad_json(self):
  out=await r.request(Session(Response(200,'not-json')),'http://test/resume','secret');self.assertEqual(out['outcome'],'uncertain');self.assertTrue(out['exception'])
 async def test_timeout_then_printing(self):
  s=Session(TimeoutError());transport=await r.request(s,'http://test/resume','secret');self.assertEqual(transport['outcome'],'timeout')
  original={'online':True,'job':'42','filename':'test','pause':'a','state':'paused'}
  samples=iter([original,{**original,'state':'printing','pause':None}])
  async def observe(): return next(samples)
  out=await r.verify(observe,original,timeout=.2,interval=.001);self.assertEqual(out['outcome'],'printing');self.assertEqual(s.calls,1)
 async def test_still_paused(self):
  original={'online':True,'job':'42','filename':'test','pause':'a','state':'paused'}
  async def observe(): return original
  out=await r.verify(observe,original,timeout=.02,interval=.005);self.assertEqual(out['outcome'],'unconfirmed')
 async def test_other_job(self):
  original={'online':True,'job':'42','filename':'test','pause':'a','state':'paused'}
  async def observe(): return {**original,'job':'43','state':'printing'}
  self.assertEqual((await r.verify(observe,original,timeout=.1))['outcome'],'job_changed')
 async def test_new_pause(self):
  original={'online':True,'job':'42','filename':'test','pause':'a','state':'paused'}
  async def observe(): return {**original,'pause':'b'}
  self.assertEqual((await r.verify(observe,original,timeout=.1))['outcome'],'state_changed')
