import importlib.util
import sys
import types
import tempfile
import unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'custom_components/print_registry'
pkg=types.ModuleType('inventory_test_pkg');pkg.__path__=[str(root)];sys.modules[pkg.__name__]=pkg
from inventory_test_pkg import inventory, engine

class Response:
 def __init__(self,r,sid,data): self.r=r;self.sid=sid;self.data=data
 async def __aenter__(self):
  if self.sid==self.r.fail: raise TimeoutError('simulated timeout')
  self.r.weights[self.sid]=self.data['used_weight'];self.r.writes+=1;return self
 async def __aexit__(self,*args): pass
 def raise_for_status(self): pass
class FakeRegistry:
 def __init__(self,path):
  self.path=path;self.hass=self;self.session=self;self.cfg={'spoolman':'http://fake'};self.weights={'1':100,'4':200};self.writes=0;self.fail=None;self.state='complete';self.pending=[]
 async def async_add_executor_job(self,fn,*args): return fn(*args)
 async def get(self,base,path,params=None):
  if path=='/printer/objects/query': return {'result':{'status':{'print_stats':{'state':self.state}}}}
  if path=='/server/spoolman/status': return {'result':{'spoolman_connected':True,'pending_reports':self.pending}}
  return {'used_weight':self.weights[path.split('/')[-1]]}
 def patch(self,url,json,timeout): return Response(self,url.split('/')[-1],json)
class InventoryTests(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.r=FakeRegistry(str(Path(self.tmp.name)/'test.db'))
 def tearDown(self): self.tmp.cleanup()
 async def test_transfer_repeat_and_next(self):
  await inventory.sync_inventory(self.r,'job',{'1':30},{'4':30})
  self.assertEqual(self.r.weights,{'1':70,'4':230})
  await inventory.sync_inventory(self.r,'job',{'1':30},{'4':30})
  self.assertEqual(self.r.writes,2)
  await inventory.sync_inventory(self.r,'job',{'4':30},{'4':20})
  self.assertEqual(self.r.weights['4'],220)
 async def test_partial_failure_blocks_repeat(self):
  self.r.fail='4'
  with self.assertRaises(TimeoutError): await inventory.sync_inventory(self.r,'job',{'1':30},{'4':30})
  self.assertEqual(engine.inventory_sync_state(self.r.path,'job')['applied'],['1'])
  with self.assertRaises(ValueError): await inventory.sync_inventory(self.r,'job',{'1':30},{'4':30})
  self.assertEqual(self.r.writes,1)
 async def test_active_or_pending(self):
  self.r.state='printing'
  with self.assertRaises(ValueError): await inventory.sync_inventory(self.r,'job',{}, {'1':30})
  self.r.state='complete';self.r.pending=[{}]
  with self.assertRaises(ValueError): await inventory.sync_inventory(self.r,'job',{}, {'1':30})
  self.assertEqual(self.r.writes,0)
 async def test_wrong_baseline(self):
  await inventory.sync_inventory(self.r,'job',{'1':30},{'1':45})
  with self.assertRaises(ValueError): await inventory.sync_inventory(self.r,'job',{'1':30},{'1':50})
  self.assertEqual(self.r.weights['1'],115)
 async def test_zero_delta(self):
  await inventory.sync_inventory(self.r,'job',{'1':30},{'1':30})
  self.assertEqual(self.r.writes,0)
  self.assertEqual(engine.inventory_sync_state(self.r.path,'job')['target'],{'1':30})
