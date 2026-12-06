import importlib.util
import tempfile
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('events',Path(__file__).resolve().parents[1]/'custom_components/print_registry/events.py')
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
class EventsTest(unittest.TestCase):
 def test_pause(self):
  with tempfile.TemporaryDirectory() as d:
   p=str(Path(d)/'db')
   rows,token=e.observe(p,'1','test','paused','');self.assertEqual(rows[0]['kind'],'pause')
   self.assertEqual(e.observe(p,'1','test','paused',''),([],token))
   self.assertEqual(e.observe(p,'1','test','printing','')[0][0]['kind'],'resume')
   self.assertNotEqual(e.observe(p,'1','test','paused','')[1],token)
   self.assertEqual(len(e.read(p)),3)
if __name__=='__main__':unittest.main()
