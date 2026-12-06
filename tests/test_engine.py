import importlib.util
import json
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('engine',Path(__file__).parents[1]/'custom_components/print_registry/engine.py')
engine=importlib.util.module_from_spec(spec);spec.loader.exec_module(engine)
T=1796150000.0
SPOOL={'id':1,'initial_weight':1000.0,'filament':{'name':'PLA cyjan','vendor':{'name':'DRUKSPOT'},'price':34.49,'material':'PLA','density':1.24,'diameter':1.75,'weight':1000.0,'color_hex':'2BE0F7'}}
SPOOL2={'id':3,'initial_weight':1000.0,'filament':{'name':'PETG bialy','price':45,'density':1.27,'diameter':1.75,'weight':1000,'material':'PETG','color_hex':'ECE4E4'}}


def job(jid='000024',status='completed',ids=(1,),length=15466.601129995532,start=T,end=T+600,planned=44.2,total=600):
    return {'job_id':jid,'filename':'gridfinity.gcode.3mf','status':status,'start_time':start,'end_time':end,'total_duration':total,'print_duration':total,'filament_used':length,'metadata':{'filament_weight_total':planned},'auxiliary_data':[{'provider':'spoolman','name':'spool_ids','value':list(ids)}]}


def history():
    return {'energy':[(T-20,5.0),(T+100,5.04),(T+200,5.08),(T+300,5.12),(T+400,5.16),(T+500,5.2),(T+600,5.24)],'price':[(T-600,1.264)]}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=str(Path(self.temp.name)/'registry.sqlite3')
    def tearDown(self): self.temp.cleanup()
    def save(self,jobs,spools=(SPOOL,),energy=5.24,price=1.264,now=T+620,hist=None,entities=None):
        return engine.save(self.path,jobs,list(spools),energy,price,now,hist or {},'energy','price',entities or {})
    def test_active_spool_refresh(self):
        a=job(status='in_progress',ids=(3,),end=None)
        self.save([a],spools=(SPOOL,SPOOL2))
        a['auxiliary_data'][0]['value']=[1]
        a['active_spool_id']=1
        r=self.save([a],spools=(SPOOL,SPOOL2),now=T+635)[0]
        self.assertEqual(r['active_spool']['id'],1)
        self.assertEqual([m['id'] for m in r['materials']],[1])
    def test_active_mismatch_preserves_candidates(self):
        a=job(status='in_progress',ids=(3,),end=None)
        a['active_spool_id']=1
        r=self.save([a],spools=(SPOOL,SPOOL2))[0]
        self.assertEqual([m['id'] for m in r['materials']],[3,1])
        self.assertIsNone(r['material_cost'])
    def test_manual_correction_persists(self):
        a=job(ids=(3,))
        self.save([a],spools=(SPOOL,SPOOL2))
        engine.set_correction(self.path,a['job_id'],1)
        r=self.save([a],spools=(SPOOL,SPOOL2))[0]
        self.assertEqual(r['corrected_spool'],1)
        self.assertAlmostEqual(r['material_cost'],1.591,places=2)
        engine.set_correction(self.path,a['job_id'],0)
        r=self.save([a],spools=(SPOOL,SPOOL2))[0]
        self.assertEqual(r['materials'][0]['id'],3)
    def test_box_slots(self):
        for i in range(4):
            self.assertEqual(engine.box_slot({'save_variables':{'variables':{'enable_box':1,'last_load_slot':f'slot{i}'}}}),i)
        self.assertIsNone(engine.box_slot({'save_variables':{'variables':{'enable_box':0,'last_load_slot':'slot0'}}}))
        self.assertIsNone(engine.box_slot({'save_variables':{'variables':{'enable_box':1,'last_load_slot':'slot-1'}}}))
    def test_user_sample_price_mass(self):
        r=self.save([job()],hist=history())[0]
        self.assertAlmostEqual(r['grams'],46.130,places=2)
        self.assertAlmostEqual(r['material_cost'],1.591,places=2)
        self.assertGreater(r['energy_kwh'],0)
        self.assertAlmostEqual(r['energy_cost'],r['energy_kwh']*1.264)
        self.assertAlmostEqual(r['total_cost'],r['material_cost']+r['energy_cost'])
    def test_legacy_final_zero_repaired_and_backup(self):
        old={'id':'000024','filename':'gridfinity.gcode.3mf','status':'completed','start_time':T,'end_time':T+600,'length_mm':0,'grams':0,'material_cost':0,'energy_kwh':None,'total_cost':None,'materials':[{'id':1,'price':0,'weight':1000,'name':'PLA cyjan'}]}
        with sqlite3.connect(self.path) as db:
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL, baseline REAL, tariff REAL, last_seen REAL, final INTEGER NOT NULL DEFAULT 0)')
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?)',('000024',json.dumps(old),None,None,T+601,1))
        r=self.save([job()],hist=history())[0]
        self.assertGreater(r['material_cost'],1.5);self.assertIsNotNone(r['total_cost'])
        with sqlite3.connect(self.path+'.v0.1.0.bak') as db: self.assertEqual(json.loads(db.execute('SELECT payload FROM jobs').fetchone()[0])['grams'],0)
    def test_missing_energy_not_zero_and_partial_cost(self):
        r=self.save([job()])[0]
        self.assertIsNone(r['energy_kwh']);self.assertIsNone(r['total_cost']);self.assertGreater(r['material_cost'],0)
    def test_spool_price_override_denominator(self):
        s={**SPOOL,'price':20,'initial_weight':250}
        r=self.save([job()],spools=[s])[0]
        self.assertAlmostEqual(r['material_cost'],r['grams']*.08)
    def test_zero_price_falls_back_to_filament(self):
        r=self.save([job()],spools=[{**SPOOL,'price':0}])[0]
        self.assertGreater(r['material_cost'],1.5)
    def test_zero_length_duration_not_faked(self):
        r=self.save([job(length=0,total=0)])[0]
        self.assertIsNone(r['grams']);self.assertIsNone(r['material_cost']);self.assertEqual(r['total_duration'],600)
    def test_multi_no_data_does_not_guess(self):
        r=self.save([job(ids=(1,3))],spools=[SPOOL,SPOOL2])[0]
        self.assertEqual(len(r['materials']),2);self.assertIsNone(r['grams']);self.assertIsNone(r['material_cost'])
    def test_multi_observed_usage_disambiguates(self):
        mm=10000;g=mm*engine.grams_per_mm(engine.snapshot(3,SPOOL2))
        h={'s1':[(T-10,100),(T+600,100)],'s3':[(T-10,10),(T+600,10+g)]}
        r=self.save([job(ids=(1,3),length=mm)],spools=[SPOOL,SPOOL2],hist=h,entities={1:'s1',3:'s3'})[0]
        self.assertEqual(r['materials'][0]['grams'],0);self.assertAlmostEqual(r['grams'],g);self.assertAlmostEqual(r['material_cost'],g*.045)
    def test_multi_reject_inconsistent(self):
        h={'s1':[(T-10,100),(T+600,101)],'s3':[(T-10,10),(T+600,11)]}
        r=self.save([job(ids=(1,3),length=10000)],spools=[SPOOL,SPOOL2],hist=h,entities={1:'s1',3:'s3'})[0]
        self.assertIsNone(r['grams']);self.assertIsNone(r['material_cost'])
    def test_history_purge_preserves_validated_final(self):
        first=self.save([job()],hist=history())[0]
        second=self.save([],spools=[],now=T+86400*20)[0]
        self.assertEqual(first['material_cost'],second['material_cost']);self.assertEqual(first['energy_kwh'],second['energy_kwh'])
    def test_counter_reset_and_gap(self):
        self.assertIsNone(engine.counter_delta([(T-10,5),(T+100,5.1),(T+200,0),(T+600,6)],T,T+600,reject_gaps=True))
        self.assertIsNone(engine.counter_delta([(T-10,5),(T+1200,6)],T,T+1200,reject_gaps=True))
    def test_tariff_missing_estimated(self):
        h=history();h['price']=[]
        r=self.save([job()],hist=h)[0]
        self.assertTrue(r['tariff_estimated']);self.assertEqual(r['tariff'],1.264)
    def test_live_start_and_end_persisted(self):
        self.save([],energy=5,now=T-5)
        active=job(status='in_progress',end=None,length=0,total=0)
        self.save([active],energy=5.01,now=T+10)
        self.save([active],energy=5.1,now=T+100)
        finished=self.save([job(end=T+200,total=200)],energy=5.2,now=T+205)[0]
        self.assertGreater(finished['energy_kwh'],0);self.assertGreater(finished['total_cost'],0)
    def test_spoolman_outage_then_repair(self):
        r=self.save([job()],spools=[])[0];self.assertIsNone(r['material_cost'])
        r=self.save([job()],spools=[SPOOL],now=T+640)[0];self.assertGreater(r['material_cost'],1.5)
    def test_stale_active_does_not_reopen(self):
        self.save([job()]);r=self.save([job(status='in_progress',end=None)],now=T+640)[0]
        self.assertEqual(r['status'],'completed')

if __name__=='__main__':unittest.main()


class OfflineStorageTests(unittest.TestCase):
    def test_offline_read_preserves_history_and_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'registry.sqlite3')
            rows=engine.save(path,[job(),job('000025',status='in_progress',end=None)], [SPOOL],5.24,1.264,T+620)
            self.assertEqual(engine.read_jobs(path),rows)
            self.assertEqual(engine.read_jobs(path),rows)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM samples').fetchone()[0],1)
    def test_spool_cache_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'registry.sqlite3')
            self.assertEqual(engine.read_spools(path),[])
            engine.cache_spools(path,[SPOOL,SPOOL2])
            self.assertEqual(engine.read_spools(path),[SPOOL,SPOOL2])
    def test_empty_offline_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(engine.read_jobs(str(Path(tmp)/'registry.sqlite3')),[])

class MultiColorTests(RegistryTests):
    def test_multi_missing_second_never_assigns_all(self):
        a=job(ids=(1,));a['metadata']['used_extruders']=[0,1]
        r=self.save([a])[0]
        self.assertTrue(r['multi_color']);self.assertIsNone(r['grams'])
    def test_plan_and_manual_allocation(self):
        a=job(ids=(1,),status='in_progress',end=None)
        a['material_plan']=[{'id':1,'planned_grams':12},{'id':3,'planned_grams':30}]
        r=self.save([a],spools=(SPOOL,SPOOL2))[0]
        self.assertEqual(len(r['materials']),2);self.assertIsNone(r['grams']);self.assertAlmostEqual(r['planned_material_cost'],12*.03449+30*.045)
        a=job(ids=(1,));engine.set_allocation(self.path,a['job_id'],{'1':12.28,'3':30})
        r=self.save([a],spools=(SPOOL,SPOOL2))[0]
        self.assertAlmostEqual(r['grams'],42.28);self.assertEqual(r['material_source'],'manual_allocation')
        r=self.save([a],spools=(SPOOL,SPOOL2))[0];self.assertAlmostEqual(r['grams'],42.28)
        engine.set_allocation(self.path,a['job_id'],{})
        r=self.save([a],spools=(SPOOL,SPOOL2))[0];self.assertIsNone(r['grams'])
    def test_slot_transition(self):
        self.assertIsNone(engine.box_slot({'save_variables':{'variables':{'enable_box':1,'last_load_slot':'slot2'}},'box_extras':{'loaded_slot':'slot3','is_tool_change':1}}))
        self.assertEqual(engine.box_slot({'save_variables':{'variables':{'enable_box':1,'last_load_slot':'slot2'}},'box_extras':{'loaded_slot':'slot3','is_tool_change':0}}),3)

class Release18Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.path=str(Path(self.temp.name)/'registry.sqlite3')
        self.s4={**SPOOL,'id':4,'filament':{**SPOOL['filament'],'price':35.5,'name':'PLA ciemnoszary'}}
        self.job=job(jid='00002F',ids=(4,1),length=44094.36807004027,planned=138.16)
        self.job['metadata']['used_extruders']=[0,1]
        self.plan=[{'id':1,'planned_mm':4119,'planned_grams':11.89},{'id':4,'planned_mm':43747,'planned_grams':126.27}]
    def tearDown(self): self.temp.cleanup()
    def save(self,j=None,now=T+620): return engine.save(self.path,[j or self.job],[SPOOL,self.s4],5.24,1.264,now)[0]
    def test_completed_fixture_without_plan_unknown(self):
        r=self.save(); self.assertEqual({m['id'] for m in r['materials']},{1,4}); self.assertIsNone(r['grams'])
    def test_completed_fixture_estimate(self):
        self.job['material_plan']=self.plan
        r=self.save(); self.assertEqual(r['material_source'],'plan_estimate'); self.assertAlmostEqual(r['grams'],131.5136365646); self.assertAlmostEqual(r['material_cost'],4.6573038194); self.assertTrue(r['price_estimated'])
    def test_active_plan_not_actual(self):
        j={**self.job,'status':'in_progress','end_time':None,'material_plan':self.plan}
        self.assertIsNone(self.save(j)['grams'])
    def test_cancelled_no_plan_estimate(self):
        self.assertIsNone(self.save({**self.job,'status':'cancelled','material_plan':self.plan})['grams'])
    def test_inventory_valid_and_persistent(self):
        a=[{**SPOOL,'used_weight':100},{**self.s4,'used_weight':200}]
        b=[{**SPOOL,'used_weight':111.32},{**self.s4,'used_weight':320.20}]
        engine.record_inventory(self.path,T-10,a); engine.record_inventory(self.path,T+610,b)
        r=self.save(); self.assertEqual(r['material_source'],'spool_snapshot'); self.assertAlmostEqual(r['grams'],131.52)
        with sqlite3.connect(self.path) as db: db.execute('DELETE FROM inventory_samples')
        self.assertEqual(self.save()['material_source'],'spool_snapshot')
    def test_midprint_only_no_baseline(self):
        engine.record_inventory(self.path,T+100,[{**SPOOL,'used_weight':100},{**self.s4,'used_weight':200}]); self.assertIsNone(self.save()['grams'])
    def test_invalid_slot_after_finish(self):
        for slot in ('slot16','slot-1'):
            self.assertIsNone(engine.box_slot({'save_variables':{'variables':{'enable_box':1}},'box_extras':{'loaded_slot':slot}}))
    def test_slot_journal(self):
        engine.record_slot(self.path,T,2,1); engine.record_slot(self.path,T+10,3,4)
        with sqlite3.connect(self.path) as db: self.assertEqual(db.execute('SELECT slot,spool FROM slot_events ORDER BY ts').fetchall(),[(2,1),(3,4)])
    def test_manual_overrides_estimate(self):
        self.job['material_plan']=self.plan
        engine.set_allocation(self.path,'00002F',{'1':11.32,'4':120.20})
        self.assertEqual(self.save()['material_source'],'manual_allocation')
    def test_final_history_replaces_incomplete_ids(self):
        j={**self.job,'status':'in_progress','end_time':None,'auxiliary_data':[{'provider':'spoolman','name':'spool_ids','value':[4]}]}
        self.assertEqual(len(self.save(j)['materials']),1)
        r=self.save(); self.assertEqual({m['id'] for m in r['materials']},{1,4}); self.assertIsNone(r['grams'])
