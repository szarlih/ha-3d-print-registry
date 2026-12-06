import importlib.util
import unittest
from pathlib import Path
from datetime import datetime, timezone
spec=importlib.util.spec_from_file_location('diagnosis',Path(__file__).resolve().parents[1]/'custom_components/print_registry/diagnosis.py')
d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
class DiagnosisTest(unittest.TestCase):
 def test_reported(self):
  self.assertEqual(d.classify('Filament runout',{})[0],'automatic')
 def test_log_only(self):
  self.assertEqual(d.classify('',{'klippy.log':'Filament runout'})[3],'candidate')
 def test_no_evidence(self):
  self.assertEqual(d.classify('paused',{})[0],'unknown')
 def test_window(self):
  ts=datetime(2026,12,4,8,0,tzinfo=timezone.utc).timestamp()
  self.assertEqual(d.window('2026-12-04 07:58:00 old\n2026-12-04 07:59:30 error\n2026-12-04 08:00:00 Stats 123\n2026-12-04 08:01:00 later',ts,timezone.utc),'2026-12-04 07:59:30 error')
 def test_qidi_wrapping_fixture(self):
  raw='2026-12-05 14:20:57 - Exiting SD card print (position 30798)\n2026-12-05 14:21:00 - SET_STEPPER_ENABLE: Invalid stepper "box_stepper slot1"\n2026-12-05 14:21:03 - Code:QDE_004_013; Message:Detected wrapping filament,please check the filament.'
  ts=datetime(2026,12,5,14,20,57,tzinfo=timezone.utc).timestamp()
  logs={'klippy.log':d.window(raw,ts,timezone.utc)}
  kind,reason,source,confidence=d.classify('',logs)
  self.assertEqual((kind,source,confidence),('automatic','klippy.log','reported'))
  self.assertIn('QDE_004_013',reason)
  self.assertIn('splatanie',reason)
 def test_unknown_qidi_code(self):
  self.assertIn('Custom message',d.classify('',{'klippy.log':'Code:QDE_999_001; Message:Custom message'})[1])
 def test_multiple_codes(self):
  self.assertEqual(d.classify('',{'klippy.log':'Code:QDE_001; Message:A\nCode:QDE_002; Message:B'})[3],'candidate')
 def test_after_window(self):
  ts=datetime(2026,12,4,8,0,tzinfo=timezone.utc).timestamp()
  self.assertEqual(d.window('2026-12-04 08:00:25 error\n2026-12-04 08:00:31 later',ts,timezone.utc),'2026-12-04 08:00:25 error')
