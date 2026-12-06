import importlib.util, unittest, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'custom_components/print_registry'
def load(name):
 s=importlib.util.spec_from_file_location(name,root/(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
a=load('automation');e=load('events');d=load('diagnosis')
class AutomationTest(unittest.TestCase):
 def test_policy(self):
  p=a.validate({'enabled':True})
  row=dict(id='p',job='j',ts=100)
  cur=dict(online=True,state='paused',job='j',pause='p')
  detail=dict(kind='automatic',confidence='reported',qidi_errors=[dict(code='QDE_004_013')])
  self.assertTrue(a.eligible(p,detail,row,cur,140))
  self.assertFalse(a.eligible(p,detail,row,cur,400))
  self.assertFalse(a.eligible(p,{**detail,'secondary_errors':['motor']},row,cur,140))
  self.assertFalse(a.eligible(p,{**detail,'qidi_errors':[]},row,cur,140))
  self.assertFalse(a.eligible(p,{**detail,'qidi_errors':[dict(code='QDE_999_001')]},row,cur,140))
  self.assertFalse(a.eligible(p,{**detail,'qidi_errors':[dict(code='QDE_004_013'),dict(code='QDE_999_001')]},row,cur,140))
  self.assertFalse(a.eligible(p,detail,row,{**cur,'pause':'other'},140))
 def test_config(self):
  self.assertFalse(a.validate({})['enabled'])
  self.assertTrue(a.validate({'enabled':True})['enabled'])
  with self.assertRaises(ValueError): a.validate({'codes':['QDE_*']})
 def test_migration(self):
  with tempfile.TemporaryDirectory() as t:
   path=str(Path(t)/'db');rows,token=e.observe(path,'j','f','paused','')
   e.save_diagnosis(path,token,dict(confidence='unknown',logs={'klippy.log':'Code:QDE_004_013; Message:Detected wrapping filament'}))
   self.assertEqual(e.migrate(path,d.payload_from_saved,d.VERSION),1)
   self.assertEqual(e.detail(path,token)['confidence'],'reported')
   self.assertEqual(e.migrate(path,d.payload_from_saved,d.VERSION),0)
   self.assertEqual(len(e.read(path)),1)
 def test_claim(self):
  with tempfile.TemporaryDirectory() as t:
   path=str(Path(t)/'db');row=dict(id='a',job='j',ts=100)
   self.assertTrue(e.claim(path,row,1,10,None));self.assertFalse(e.claim(path,row,3,10,None));self.assertFalse(e.claim(path,{**row,'id':'b'},1,10,None))

 def test_recurrence(self):
  with tempfile.TemporaryDirectory() as t:
   path=str(Path(t)/'db');row=dict(id='a',job='j',ts=100)
   self.assertTrue(e.claim(path,row,3,10,None,120))
   self.assertFalse(e.guard_observe(path,'j','printing',None,200))
   self.assertTrue(e.guard_observe(path,'j','paused','b',245))
   self.assertTrue(e.guard_status(path,'j'))
   self.assertFalse(e.claim(path,{**row,'id':'b'},3,10,None))
   self.assertFalse(e.guard_status(path,'other'))
 def test_stepper_exception(self):
  raw='\n'.join(['2026-12-05 18:54:40 - Exiting SD card print (position 752704)','2026-12-05 18:54:42 - extruder has been manually disabled','2026-12-05 18:54:43 - SET_STEPPER_ENABLE: Invalid stepper "box_stepper slot2"','2026-12-05 18:54:46 - Code:QDE_004_013; Message:Detected wrapping filament,please check the filament.'])
  detail={**d.payload_from_saved('',{'klippy.log':raw}),'logs':{'klippy.log':raw}}
  p=a.validate({'enabled':True,'pause_stepper_exception':True})
  row=dict(id='p',job='j',ts=100);cur=dict(online=True,state='paused',job='j',pause='p')
  self.assertTrue(a.eligible(p,detail,row,cur,140))
  self.assertFalse(a.eligible(a.validate({'enabled':True}),detail,row,cur,140))
  for changed in [raw.replace('slot2','slot9'),raw.replace('18:54:46','18:55:46'),raw.replace('Exiting SD card print','Other'),raw+'\n2026-12-05 18:54:47 - thermal runaway',raw+'\n2026-12-05 18:54:47 - Code:QDE_999_001; Message:Other']:
   self.assertFalse(a.eligible(p,{**d.payload_from_saved('',{'klippy.log':changed}),'logs':{'klippy.log':changed}},row,cur,140))
  self.assertFalse(a.eligible(p,{**detail,'errors':{'snapshot':'unavailable'}},row,cur,140))
