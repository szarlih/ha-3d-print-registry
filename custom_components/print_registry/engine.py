"""Pure storage and accounting logic; no Home Assistant dependencies."""
import bisect
import io
import zipfile
import xml.etree.ElementTree as ET
import json
import math
import os
import sqlite3
from contextlib import closing

ACTIVE = {'in_progress', 'printing', 'paused'}
MAX_BOUNDARY = 180.0


def number(value, positive=False):
    try:
        if isinstance(value, bool):
            return None
        value = float(value)
        if not math.isfinite(value) or value < 0 or (positive and value == 0):
            return None
        return value
    except (TypeError, ValueError):
        return None


def spool_ids(job):
    for item in job.get('auxiliary_data') or []:
        if item.get('provider') == 'spoolman' and item.get('name') == 'spool_ids':
            result = []
            for raw in item.get('value') or []:
                try:
                    sid = int(raw)
                    if sid > 0 and sid not in result:
                        result.append(sid)
                except (TypeError, ValueError):
                    pass
            return result
    return []


def snapshot(sid, spool, prior=None):
    f = spool.get('filament') or {}
    override = number(spool.get('price'), True)
    price = override if override is not None else number(f.get('price'), True)
    weight = (number(spool.get('initial_weight'), True) or number(f.get('weight'), True)) if override is not None else number(f.get('weight'), True)
    fresh = {'id': sid, 'name': f.get('name'), 'vendor': (f.get('vendor') or {}).get('name'),
             'material': f.get('material'), 'color': f.get('color_hex'),
             'density': number(f.get('density'), True), 'diameter': number(f.get('diameter'), True),
             'price': price, 'weight': weight, 'rate': price / weight if price is not None and weight else None}
    # Keep historical identity/prices once captured, but repair absent/zero legacy values.
    old = prior or {}
    if old.get('rate') is not None and number(old.get('rate'), True):
        for k in ('rate', 'price', 'weight'):
            fresh[k] = old.get(k)
    elif not fresh['rate'] and number(old.get('price'), True) and number(old.get('weight'), True):
        fresh.update(price=old['price'], weight=old['weight'], rate=old['price']/old['weight'])
    for k in ('name','vendor','material','color','density','diameter'):
        if old.get(k):
            fresh[k] = old[k]
    return fresh


def grams_per_mm(material):
    d, density = number(material.get('diameter'), True), number(material.get('density'), True)
    return math.pi * (d / 2)**2 * density / 1000 if d and density else None


def sample_at(points, timestamp, interpolate=True, max_age=MAX_BOUNDARY):
    """Use actual samples around a boundary; never use distant future-only samples."""
    if not points or timestamp is None:
        return None
    pos = bisect.bisect_right(points, timestamp, key=lambda p: p[0])
    if not pos:
        return None
    a_t, a_v = points[pos-1]
    if a_v is None or timestamp-a_t > max_age:
        return None
    if interpolate and pos < len(points):
        b_t, b_v = points[pos]
        if b_v is not None and b_v >= a_v and b_t-timestamp <= MAX_BOUNDARY and b_t > a_t:
            return a_v + (b_v-a_v) * (timestamp-a_t)/(b_t-a_t)
    return a_v


def counter_delta(points, start, end, *, interpolate=True, reject_gaps=False, max_age=MAX_BOUNDARY):
    if start is None or end is None or end < start:
        return None
    a, b = sample_at(points, start, interpolate, max_age), sample_at(points, end, interpolate, max_age)
    if a is None or b is None or b < a-1e-8:
        return None
    lo=bisect.bisect_right(points,start,key=lambda p:p[0])
    hi=bisect.bisect_right(points,end,key=lambda p:p[0])
    middle=points[lo:hi]
    prev, prev_t = a, start
    for t,v in middle:
        if v is None or v < prev-1e-7:
            return None
        if reject_gaps and t-prev_t > 600:
            return None
        prev, prev_t = v,t
    if reject_gaps and end-prev_t > 600:
        return None
    return max(0.0,b-a)


def latest_tariff(points, start):
    # Tariff changes are step functions, not interpolation. A prior value can be old.
    pos=bisect.bisect_right(points,start,key=lambda p:p[0])
    return number(points[pos-1][1], True) if pos else None


def load_db(path):
    db = sqlite3.connect(path, timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL, baseline REAL, tariff REAL, last_seen REAL, final INTEGER NOT NULL DEFAULT 0)')
    db.execute('CREATE TABLE IF NOT EXISTS samples (ts REAL PRIMARY KEY, energy REAL, tariff REAL)')
    return db


def backup(path):
    if os.path.isfile(path) and not os.path.exists(path+'.v0.1.0.bak'):
        with closing(sqlite3.connect(path)) as src:
            if not src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='samples'").fetchone():
                with closing(sqlite3.connect(path+'.v0.1.0.bak')) as dest:
                    src.backup(dest)


def merge_points(*groups):
    result = {}
    for group in groups:
        for t,v in group:
            result[float(t)] = number(v)
    return sorted(result.items())


def box_slot(status):
    variables = (status.get('save_variables') or {}).get('variables') or {}
    if str(variables.get('enable_box')) not in ('1', 'True', 'true'):
        return None
    box = status.get('box_extras') or {}
    if box.get('is_tool_change') or variables.get('is_tool_change'):
        return None
    slot = box.get('loaded_slot') if 'loaded_slot' in box else variables.get('last_load_slot')
    if slot is None:
        slot = (status.get('box_extras') or {}).get('last_load_slot')
    return {'slot0': 0, 'slot1': 1, 'slot2': 2, 'slot3': 3}.get(str(slot))


def parse_plan(data, plate, variables, mapping):
    """Plan only: do not infer actual consumption from slicer totals."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        info=archive.getinfo('Metadata/slice_info.config')
        if info.file_size > 2_000_000:
            raise ValueError('Slice metadata too large')
        root=ET.fromstring(archive.read(info))
    plates=[p for p in root.findall('plate') if any(m.get('key')=='index' and m.get('value')==str(plate) for m in p.findall('metadata'))]
    if len(plates)!=1:
        return []
    result=[]
    for f in plates[0].findall('filament'):
        tool=int(f.get('id'))-1
        slot=variables.get('value_t'+str(tool))
        sid=mapping.get(str(slot)[4:]) if str(slot).startswith('slot') else None
        g=number(f.get('used_g')); metres=number(f.get('used_m'))
        result.append({'tool':tool,'slot':slot,'id':sid,'planned_grams':g,'planned_mm':metres*1000 if metres is not None else None,'color':f.get('color'),'material':f.get('type')})
    return result


def set_allocation(path, jid, values):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS allocations (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        if values:
            db.execute('INSERT OR REPLACE INTO allocations VALUES (?,?)',(jid,json.dumps(values,allow_nan=False)))
        else:
            db.execute('DELETE FROM allocations WHERE id=?',(jid,))
        db.execute('CREATE TABLE IF NOT EXISTS corrections (id TEXT PRIMARY KEY, spool INTEGER NOT NULL)')
        db.execute('DELETE FROM corrections WHERE id=?',(jid,))


def set_correction(path, jid, sid):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS corrections (id TEXT PRIMARY KEY, spool INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS allocations (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('DELETE FROM allocations WHERE id=?',(jid,))
        if sid:
            db.execute('INSERT OR REPLACE INTO corrections VALUES (?,?)', (jid, sid))
        else:
            db.execute('DELETE FROM corrections WHERE id=?', (jid,))


def record_slot(path, ts, slot, spool_id):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS slot_events (ts REAL PRIMARY KEY, slot INTEGER, spool INTEGER)')
        db.execute('INSERT OR REPLACE INTO slot_events VALUES (?,?,?)',(ts,slot,spool_id))
        db.execute('DELETE FROM slot_events WHERE ts < ?', (ts-14*86400,))


def record_inventory(path, ts, spools):
    values={str(x['id']):number(x.get('used_weight')) for x in spools if x.get('id') is not None}
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS inventory_samples (ts REAL PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('INSERT OR REPLACE INTO inventory_samples VALUES (?,?)',(ts,json.dumps(values,allow_nan=False)))
        db.execute('DELETE FROM inventory_samples WHERE ts < ?', (ts-14*86400,))


def inventory_allocation(db, start, end, materials, length, *, active=False):
    if not start or not end or not length or len(materials)<2:
        return None
    db.execute('CREATE TABLE IF NOT EXISTS inventory_samples (ts REAL PRIMARY KEY, payload TEXT NOT NULL)')
    before=db.execute('SELECT ts,payload FROM inventory_samples WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1',(start-75,start)).fetchone()
    if active:
        after=db.execute('SELECT ts,payload FROM inventory_samples WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1',(max(start,end-120),end)).fetchone()
    else:
        after=db.execute('SELECT ts,payload FROM inventory_samples WHERE ts BETWEEN ? AND ? ORDER BY ts LIMIT 1',(end,end+120)).fetchone()
    if not before or not after: return None
    a,b=json.loads(before[1]),json.loads(after[1])
    result={}
    for m in materials:
        key=str(m['id']); x=number(a.get(key)); y=number(b.get(key)); unit=grams_per_mm(m)
        if x is None or y is None or y<x or not unit: return None
        result[key]=y-x
    observed=sum(result[str(m['id'])]/grams_per_mm(m) for m in materials)
    if observed<=0 or abs(observed-length)>max(300,length*.12): return None
    return result


def estimate_allocation(plan, materials, length):
    # Only for a completed job with a fully mapped, job-specific plan.
    if not length or not plan or any(x.get('id') is None or not number(x.get('planned_mm'),True) for x in plan): return None
    if {x['id'] for x in plan}!={m['id'] for m in materials}: return None
    total=sum(x['planned_mm'] for x in plan)
    result={}
    for m in materials:
        unit=grams_per_mm(m)
        if not unit: return None
        result[str(m['id'])]=length*sum(x['planned_mm'] for x in plan if x['id']==m['id'])/total*unit
    return result


def effective_plan(plan):
    # Explicit zero is not missing data. Conflicting positive length remains relevant.
    return [x for x in (plan or []) if not (number(x.get('planned_grams')) == 0 and not (number(x.get('planned_mm'), True)))]


def live_material_estimate(plan, materials, length, active_id, tools, live_counters):
    """Display-only estimate. A complete current plan may exclude stale spool IDs.

    Never write these allocations to inventory or treat them as measured usage.
    Multi-tool estimates assume the slicer's overall length proportions, which
    may differ substantially from the proportions at the current layer.
    """
    original = plan or []
    plan = effective_plan(original)
    zero_tools = {x.get('tool') for x in original if x not in plan} - {x.get('tool') for x in plan}
    if isinstance(tools, list):
        tools = [t for t in tools if t not in zero_tools]
    if not live_counters or length is None or not plan or not active_id:
        return None
    if any(not x.get('id') or not number(x.get('planned_grams'), True) for x in plan):
        return None
    if isinstance(tools, list) and tools:
        if {x.get('tool') for x in plan} != set(tools):
            return None
    else:
        # Without explicit tool metadata, require unique, identified tools.
        if any(type(x.get('tool')) is not int for x in plan) or len({x['tool'] for x in plan}) != len(plan):
            return None
    ids = {x['id'] for x in plan}
    if active_id not in ids:
        return None
    selected = [dict(m) for m in materials if m['id'] in ids]
    if {m['id'] for m in selected} != ids or any(not grams_per_mm(m) for m in selected):
        return None
    if len(selected) == 1:
        values = {str(selected[0]['id']): length * grams_per_mm(selected[0])}
    else:
        if any(not number(x.get('planned_mm'), True) for x in plan):
            return None
        values = estimate_allocation(plan, selected, length) if length else {str(m['id']): 0.0 for m in selected}
        if values is None:
            return None
    for m in selected:
        m['grams'] = values[str(m['id'])]
        m['cost'] = m['grams'] * m['rate'] if m.get('rate') is not None else None
        m['planned_grams'] = sum(x['planned_grams'] for x in plan if x['id'] == m['id'])
    return {'grams': sum(values.values()),
            'material_cost': sum(m['cost'] for m in selected) if all(m['cost'] is not None for m in selected) else None,
            'materials': selected, 'source': 'live_plan_estimate', 'multi_color': len(selected)>1}


def save(path, jobs, spools, energy, price, now, history=None, energy_entity='', price_entity='', spool_entities=None):
    history = history or {}
    spool_entities = spool_entities or {}
    lookup = {int(s['id']): s for s in spools if s.get('id') is not None}
    backup(path)
    with closing(load_db(path)) as db, db:
        db.execute('INSERT OR REPLACE INTO samples VALUES (?,?,?)', (now,energy,price))
        db.execute('DELETE FROM samples WHERE ts < ?', (now-14*86400,))
        samples = db.execute('SELECT ts,energy,tariff FROM samples ORDER BY ts').fetchall()
        ep = merge_points(history.get(energy_entity,[]), [(t,e) for t,e,p in samples])
        pp = merge_points(history.get(price_entity,[]), [(t,p) for t,e,p in samples])
        db.execute('CREATE TABLE IF NOT EXISTS corrections (id TEXT PRIMARY KEY, spool INTEGER NOT NULL)')
        corrections = dict(db.execute('SELECT id,spool FROM corrections'))
        db.execute('CREATE TABLE IF NOT EXISTS allocations (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        allocations = {i:json.loads(v) for i,v in db.execute('SELECT id,payload FROM allocations')}
        old_rows = {r[0]:r[1:] for r in db.execute('SELECT id,payload,baseline,tariff,last_seen,final FROM jobs')}
        # Also repair jobs retained locally but removed from Moonraker.
        incoming = {str(j['job_id']):j for j in jobs if j.get('job_id') is not None}
        for jid, old in old_rows.items():
            if jid not in incoming:
                prior = json.loads(old[0])
                if prior.get('status') in ACTIVE:
                    continue  # never infer completion from absence
                incoming[jid] = {'job_id':jid,'filename':prior['filename'],'status':prior['status'],
                    'start_time':prior.get('start_time'),'end_time':prior.get('end_time'),
                    'print_duration':prior.get('print_duration'),'total_duration':prior.get('total_duration'),
                    'filament_used':prior.get('length_mm'),'metadata':{'filament_weight_total':prior.get('planned_grams')},
                    'auxiliary_data':[{'provider':'spoolman','name':'spool_ids','value':[m['id'] for m in prior.get('materials',[])]}]}
        for jid,j in incoming.items():
            old = old_rows.get(jid)
            prior = json.loads(old[0]) if old else {}
            status = j.get('status') or prior.get('status') or 'unknown'
            if prior.get('status') not in ACTIVE and prior.get('status') and status in ACTIVE:
                continue  # stale page must not reopen a terminal job
            active = status in ACTIVE
            start = number(j.get('start_time'),True) or number(prior.get('start_time'),True)
            end = number(j.get('end_time'),True) or number(prior.get('end_time'),True)
            finish = now if active else end
            planned = number((j.get('metadata') or {}).get('filament_weight_total'),True) or number(prior.get('planned_grams'),True)
            length = number(j.get('filament_used'),True) or number(prior.get('length_mm'),True)
            duration = number(j.get('print_duration'),True) or number(prior.get('print_duration'),True)
            total_duration = number(j.get('total_duration'),True) or number(prior.get('total_duration'),True)
            if not active and start and end and end >= start:
                if not total_duration or total_duration < 1:
                    total_duration = end-start
            if active and start and now>=start and not total_duration:
                total_duration=now-start
            ids = spool_ids(j) or [m['id'] for m in prior.get('materials',[])]
            plan = j.get('material_plan') or prior.get('material_plan') or []
            tools = (j.get('metadata') or {}).get('used_extruders')
            multi = bool(prior.get('multi_color') or (isinstance(tools,list) and len(set(tools))>1) or len(plan)>1)
            if multi:
                ids=list(dict.fromkeys([*ids,*[m['id'] for m in prior.get('materials',[]) if not prior.get('corrected_spool') and not prior.get('manual_allocation')],*[x['id'] for x in plan if x.get('id')]]))
            manual = allocations.get(jid)
            active_id = j.get('active_spool_id') if active else None
            corrected = corrections.get(jid)
            if manual:
                ids=[int(k) for k in manual]
            elif corrected:
                ids = [corrected]
            elif active_id and active_id not in ids:
                # Preserve potential tool changes, rather than relabel consumed material.
                ids = list(dict.fromkeys([*ids, active_id]))
            if active and not manual and not corrected and j.get('material_plan'):
                ids=list(dict.fromkeys([*ids,*[x['id'] for x in j['material_plan'] if x.get('id')]]))
            old_materials = {int(m['id']):m for m in prior.get('materials',[]) if m.get('id') is not None}
            materials = [snapshot(sid,lookup.get(sid,{}),old_materials.get(sid)) for sid in ids]
            grams = material_cost = None
            material_source = None
            plan_cost = None
            if plan and all(x.get('id') in ids and number(x.get('planned_grams')) is not None for x in plan):
                for m in materials:
                    parts=[x for x in plan if x.get('id')==m['id']]
                    if parts: m['planned_grams']=sum(x['planned_grams'] for x in parts)
                if all(m.get('rate') is not None for m in materials if 'planned_grams' in m):
                    plan_cost=sum(m['planned_grams']*m['rate'] for m in materials if 'planned_grams' in m)
            # Per-spool Recorder deltas, if available, can disambiguate actual material in multi-spool jobs.
            if materials and start and finish and (not multi or len(materials)>1) and (len(materials)>1 or not length):
                deltas = []
                for m in materials:
                    points = history.get(spool_entities.get(m['id'],''),[])
                    delta = counter_delta(points,start,finish,interpolate=False,max_age=14*86400)
                    unit = grams_per_mm(m)
                    deltas.append((delta,unit))
                if all(d is not None and u for d,u in deltas):
                    observed = sum(d/u for d,u in deltas)
                    if observed>0 and ((length and abs(observed-length)<=max(300,length*.12)) or (not length and len(materials)==1 and not active and planned and abs(sum(d for d,u in deltas)-planned)<=max(2,planned*.25))):
                        material_source='spool_history'
                        grams=sum(d for d,u in deltas)
                        for m,(d,u) in zip(materials,deltas):
                            m['grams']=d
                            m['cost']=d*m['rate'] if m.get('rate') is not None else None
                        if all(m.get('cost') is not None for m in materials if m['grams']>0):
                            material_cost=sum(m.get('cost') or 0 for m in materials)
            if not manual and not corrected and grams is None and len(materials)>1:
                # Reject windows with other known print jobs near either boundary.
                competing=any(str(other.get('job_id'))!=jid and number(other.get('start_time'),True) is not None and start and finish and other['start_time']<=finish+120 and (other.get('end_time') or now)>=start-75 for other in incoming.values())
                values=None if competing else inventory_allocation(db,start,finish,materials,length,active=active)
                if values is not None:
                    material_source='spool_snapshot'
                    grams=sum(values.values())
                    for m in materials:
                        m['grams']=values[str(m['id'])]
                        m['cost']=m['grams']*m['rate'] if m.get('rate') is not None else None
                    material_cost=sum(m['cost'] for m in materials) if all(m['cost'] is not None for m in materials) else None
            if len(materials)==1 and length and (not multi or corrected):
                m=materials[0]; unit=grams_per_mm(m)
                if unit:
                    grams=length*unit
                    material_cost=grams*m['rate'] if m.get('rate') is not None else None
                    m.update(grams=grams,cost=material_cost)
                    material_source='moonraker_length'
            # Keep a previously validated allocation after Recorder purges history.
            if not corrected and not manual and not prior.get('manual_allocation') and not active and (not multi or prior.get('material_source') in ('spool_history','spool_snapshot')) and prior.get('status') not in ACTIVE and set(ids)==set(old_materials) and grams is None and prior.get('material_source') in ('spool_history','spool_snapshot','moonraker_length') and number(prior.get('grams'),True):
                grams=prior['grams']; material_cost=number(prior.get('material_cost'),True)
                material_source=prior['material_source']
                for m in materials:
                    p=old_materials.get(m['id'],{})
                    for k in ('grams','cost'):
                        if k in p: m[k]=p[k]
                    if m.get('grams') is not None and m.get('rate') is not None:
                        m['cost']=m['grams']*m['rate']
                if materials and all(m.get('cost') is not None for m in materials if (m.get('grams') or 0)>0) and all(m.get('grams') is not None for m in materials):
                    material_cost=sum(m.get('cost') or 0 for m in materials)
            if not active and status=='completed' and multi and not manual and not corrected and grams is None:
                values=estimate_allocation(plan,materials,length)
                if values is not None:
                    material_source='plan_estimate'
                    grams=sum(values.values())
                    for m in materials:
                        m['grams']=values[str(m['id'])]
                        m['cost']=m['grams']*m['rate'] if m.get('rate') is not None else None
                    material_cost=sum(m['cost'] for m in materials) if all(m['cost'] is not None for m in materials) else None
            if manual and not active:
                material_source='manual_allocation'
                for m in materials:
                    m['grams']=manual[str(m['id'])]
                    m['cost']=m['grams']*m['rate'] if m.get('rate') is not None else None
                grams=sum(m['grams'] for m in materials)
                material_cost=sum(m['cost'] for m in materials) if all(m['cost'] is not None for m in materials) else None
            live_estimate = None
            if active and not manual and not corrected and grams is None:
                live_length = number(j.get('filament_used'))
                live_estimate = live_material_estimate(j.get('material_plan'), materials, live_length, active_id, tools, j.get('live_counters'))
            # Reconstruct energy from HA history or persisted boundary samples, including older jobs.
            used_energy = counter_delta(ep,start,finish,reject_gaps=True)
            energy_source='counter_history' if used_energy is not None else None
            # A zero during a completed, substantive job is normally an unavailable measurement.
            if not active and used_energy == 0 and ((total_duration or 0)>60 or status=='completed'):
                used_energy=None; energy_source=None
            # Preserve validated v0.1.1 measurements; do not blindly preserve broken v0.1.0 zero entries.
            if not active and used_energy is None and prior.get('energy_source') and number(prior.get('energy_kwh'),True):
                used_energy=prior['energy_kwh']; energy_source=prior['energy_source']
            elif not active and used_energy is None and old and old[4] and old[1] is not None and number(prior.get('energy_kwh'),True):
                used_energy=prior['energy_kwh']; energy_source='legacy_estimate'
            # Old v0.1.0 baselines were captured during the first 30 s, useful only if no history and current job.
            if used_energy is None and active and old and old[1] is not None and energy is not None and energy>=old[1] and old[3] and now-old[3]<=60:
                used_energy=energy-old[1]; energy_source='legacy_live_baseline'
            tariff=number(prior.get('tariff'),True) or (latest_tariff(pp,start) if start else None)
            tariff_estimated=bool(prior.get('tariff_estimated'))
            if tariff is None and used_energy is not None and number(price,True):
                tariff=price; tariff_estimated=True
            ec=used_energy*tariff if used_energy is not None and tariff is not None else None
            total_cost=material_cost+ec if material_cost is not None and ec is not None else None
            record={'id':jid,'filename':j.get('filename') or prior.get('filename') or jid,'status':status,
                'start_time':start,'end_time':end,'print_duration':duration,'total_duration':total_duration,
                'length_mm':length,'planned_grams':planned,'materials':materials,'grams':grams,'material_cost':material_cost,
                'material_source':material_source,'energy_kwh':used_energy,'energy_source':energy_source,'energy_cost':ec,
                'tariff':tariff,'tariff_estimated':tariff_estimated,'total_cost':total_cost,
                'price_estimated':True if manual or material_source in ('plan_estimate','spool_snapshot') else (prior.get('price_estimated',not active) if prior.get('material_source') else not active),
                'exists':j.get('exists',prior.get('exists')),
                'live_counters':bool(j.get('live_counters')), 'live_estimate':live_estimate,
                'live_display_materials': [m for m in materials if number(m.get('grams')) != 0] if active and grams is not None and any(number(m.get('grams'), True) is not None for m in materials) else None,
                'expected_tools':len(set(tools)) if isinstance(tools,list) and tools else prior.get('expected_tools'),
                'active_spool':snapshot(active_id,lookup.get(active_id,{})) if active_id else None,
                'corrected_spool':corrected,'manual_allocation':manual,'material_plan':plan,'multi_color':multi,'planned_material_cost':plan_cost}
            # Never finalize unknown metrics permanently. Retry when new history becomes available.
            db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?)',(jid,json.dumps(record,allow_nan=False),old[1] if old else None,tariff,now,int(not active)))
        return sorted([json.loads(r[0]) for r in db.execute('SELECT payload FROM jobs')],key=lambda r:r.get('start_time') or 0,reverse=True)


def read_jobs(path):
    with closing(load_db(path)) as db, db:
        return sorted([json.loads(r[0]) for r in db.execute('SELECT payload FROM jobs')],
                      key=lambda r:r.get('start_time') or 0, reverse=True)


def cache_spools(path, spools):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS spool_cache (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('INSERT OR REPLACE INTO spool_cache VALUES (1,?)', (json.dumps(spools, allow_nan=False),))


def read_spools(path):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS spool_cache (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        row=db.execute('SELECT payload FROM spool_cache WHERE id=1').fetchone()
        return json.loads(row[0]) if row else []


def inventory_changes(booked,target):
    """Positive delta adds to used_weight; negative returns material."""
    return {k:d for k in sorted(set(booked)|set(target)) if abs(d:=target.get(k,0)-booked.get(k,0))>0.000001}


def inventory_sync_state(path,jid):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS inventory_sync (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        row=db.execute('SELECT payload FROM inventory_sync WHERE id=?',(jid,)).fetchone()
        return json.loads(row[0]) if row else None


def save_inventory_sync(path,jid,payload):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS inventory_sync (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        encoded=json.dumps(payload,allow_nan=False)
        db.execute('INSERT OR REPLACE INTO inventory_sync VALUES (?,?)',(jid,encoded))
        db.execute('CREATE TABLE IF NOT EXISTS inventory_sync_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL, payload TEXT NOT NULL)')
        db.execute('INSERT INTO inventory_sync_log(id,payload) VALUES (?,?)',(jid,encoded))


def read_inventory_sync(path):
    with closing(load_db(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS inventory_sync (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        return {jid:json.loads(payload) for jid,payload in db.execute('SELECT id,payload FROM inventory_sync')}
