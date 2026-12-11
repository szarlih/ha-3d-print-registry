import unittest
from test_engine import engine, job, SPOOL, SPOOL2, T
from tempfile import TemporaryDirectory
from pathlib import Path

class LiveEstimateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.path=str(Path(self.tmp.name)/'db')
        self.addCleanup(self.tmp.cleanup)
        self.j=job(status='in_progress',ids=(1,3),length=5000,end=None)
        self.j.update(active_spool_id=3,live_counters=True,material_plan=[{'id':3,'tool':0,'planned_grams':30.4,'planned_mm':10000}])
        self.j['metadata']['used_extruders']=[0]
    def save(self):
        return engine.save(self.path,[self.j],[SPOOL,SPOOL2],5.24,1.264,T+620)[0]
    def test_single_plan_excludes_stale_id(self):
        r=self.save(); e=r['live_estimate']; self.assertIsNone(r['grams']); self.assertEqual([m['id'] for m in e['materials']],[3]); self.assertAlmostEqual(e['grams'],5000*engine.grams_per_mm(e['materials'][0])); self.assertAlmostEqual(e['material_cost'],e['grams']*.045)
    def test_multi_plan(self):
        self.j['metadata']['used_extruders']=[0,1];self.j['material_plan'].append({'id':1,'tool':1,'planned_grams':12,'planned_mm':4000})
        e=self.save()['live_estimate'];self.assertTrue(e['multi_color']);self.assertAlmostEqual(sum(m['grams']/engine.grams_per_mm(m) for m in e['materials']),5000)
    def test_incomplete_plan(self):
        self.j['metadata']['used_extruders']=[0,1]; self.assertIsNone(self.save()['live_estimate'])
    def test_active_mismatch(self):
        self.j['active_spool_id']=1; self.assertIsNone(self.save()['live_estimate'])
    def test_no_live_data(self):
        self.j['live_counters']=False; self.assertIsNone(self.save()['live_estimate'])
    def test_terminal_not_promoted(self):
        self.save(); self.j.update(status='cancelled',end_time=T+600); r=self.save();self.assertIsNone(r['live_estimate']);self.assertIsNone(r['grams'])
    def test_explicit_zero_plan(self):
        self.j['material_plan'].append({'id':1,'tool':1,'planned_grams':0,'planned_mm':0})
        self.j['metadata']['used_extruders']=[0,1]
        e=self.save()['live_estimate'];self.assertEqual([m['id'] for m in e['materials']],[3]);self.assertFalse(e['multi_color'])
    def test_unknown_not_zero(self):
        self.j['material_plan'].append({'id':1,'tool':1,'planned_grams':None,'planned_mm':None})
        self.j['metadata']['used_extruders']=[0,1]
        self.assertIsNone(self.save()['live_estimate'])
    def test_conflicting_zero_not_excluded(self):
        self.j['material_plan'].append({'id':1,'tool':1,'planned_grams':0,'planned_mm':500})
        self.j['metadata']['used_extruders']=[0,1]
        self.assertIsNone(self.save()['live_estimate'])
    def test_measured_zero_display_only(self):
        unit=engine.grams_per_mm(engine.snapshot(3,SPOOL2))
        hist={'a':[(T-1,100),(T+620,100)],'b':[(T-1,200),(T+620,200+5000*unit)]}
        r=engine.save(self.path,[self.j],[SPOOL,SPOOL2],5.24,1.264,T+620,hist,spool_entities={1:'a',3:'b'})[0]
        self.assertEqual(r['material_source'],'spool_history')
        self.assertEqual([m['id'] for m in r['live_display_materials']],[3])
        self.assertEqual(r['materials'][0]['grams'],0)
    def test_live_inventory_two_spools(self):
        self.j['metadata']['used_extruders']=[0,1]
        self.j['material_plan'].append({'id':1,'tool':1,'planned_grams':12,'planned_mm':4000})
        from contextlib import closing
        with closing(engine.load_db(self.path)) as db:
            engine.record_inventory(self.path,T-1,[{'id':1,'used_weight':100},{'id':3,'used_weight':200}])
            a=2000*engine.grams_per_mm(engine.snapshot(1,SPOOL))
            b=3000*engine.grams_per_mm(engine.snapshot(3,SPOOL2))
            engine.record_inventory(self.path,T+610,[{'id':1,'used_weight':100+a},{'id':3,'used_weight':200+b}])
        r=self.save()
        self.assertEqual(r['material_source'],'spool_snapshot')
        self.assertAlmostEqual(r['grams'],a+b)
        self.assertEqual(len(r['materials']),2)
        self.assertIsNone(r['live_estimate'])
