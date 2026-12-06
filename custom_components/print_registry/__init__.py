"""Home Assistant integration for Moonraker print accounting."""
from datetime import datetime, timedelta, timezone
import asyncio
import logging
import json
import re
import time
from urllib.parse import quote
import voluptuous as vol
from pathlib import Path
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.frontend import add_extra_js_url

from homeassistant.components import websocket_api
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import engine, events, diagnosis, inventory, automation, resume
from zoneinfo import ZoneInfo
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class Registry(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name=entry.title, update_interval=timedelta(seconds=15))
        self.entry = entry
        self.cfg = entry.data
        self.path = hass.config.path('print_registry_' + entry.entry_id + '.sqlite3')
        self.session = async_get_clientsession(hass)
        self.last_full = 0
        self.last_history = 0
        self.history = {}
        self.spools = []
        self.last_spools = 0
        self.online = False
        self.spools_fresh = False
        self.next_retry = 0
        self.retry_delay = 15
        self.box = {"slot": None, "active_id": None, "error": ""}
        self.variables = {}
        self.plan_cache = {}
        self.plan_retry = {}
        self.box_lock = asyncio.Lock()
        self.listener = None
        self.last_slot_event = None
        self.last_active_job = None
        self.event_task = None
        self.event_lock = asyncio.Lock()
        self.diagnostic = {}
        self.diagnosis_tasks = set()
        self.diagnosis_lock = asyncio.Lock()
        self.allocation_lock = asyncio.Lock()
        self.resume_policy = dict(automation.DEFAULT)
        self.printing_since = None
        self.live_ready = False

    async def observe_events(self):
        live=(await self.get('moonraker','/printer/objects/query',{'print_stats':''}))['result']['status']['print_stats']
        jobs=(await self.get('moonraker','/server/history/list',{'limit':10,'order':'desc'}))['result']['jobs']
        filename=str(live.get('filename') or '')
        state=str(live.get('state') or '')
        match=next((j for j in jobs if j.get('filename')==filename and (j.get('status') in engine.ACTIVE or state in ('error','cancelled','complete'))),None)
        job=str(match['job_id']) if match else ''
        message=str(live.get('message') or '')[:4000]
        rows,pause=await self.hass.async_add_executor_job(events.observe,self.path,job,filename,state,message)
        previous=self.diagnostic
        continuous=self.printing_since if previous.get('online') and previous.get('job')==job and previous.get('state')=='printing' else None
        self.printing_since=(continuous or time.time()) if state=='printing' and job else None
        self.diagnostic={'state':state,'job':job,'filename':filename,'pause':pause,'message':message,'online':True}
        if job and await self.hass.async_add_executor_job(events.guard_observe,self.path,job,state,pause):
            await self.auto_log({'job':job,'filename':filename},'auto_blocked','Ponowna pauza lub brak wznowienia: blokada do konca wydruku')
        for row in rows:
            self.hass.bus.async_fire('print_registry_event',{'printer':self.entry.title,**row})
            if row['kind']=='resume':
                late=await self.hass.async_add_executor_job(events.late_confirmation,self.path,job,previous.get('pause'))
                if late: await self.auto_log(row,'resume_late','Wydruk wznowiony po uplywie czasu potwierdzenia; sposob wznowienia niepewny. Blokada pozostaje.')
            if row['kind'] in ('complete','cancelled') and job and self.live_ready:
                task=self.entry.async_create_background_task(self.hass,self.print_summary(row),'print_registry_summary')
                self.diagnosis_tasks.add(task)
                task.add_done_callback(self.diagnosis_tasks.discard)
            if row['kind']=='pause':
                task=self.entry.async_create_background_task(self.hass,self.delayed_diagnosis(row, self.resume_policy['enabled'] and self.live_ready and previous.get('online') and previous.get('state')=='printing' and previous.get('job')==job, continuous),'print_registry_pause_diagnosis')
                self.diagnosis_tasks.add(task)
                task.add_done_callback(self.diagnosis_tasks.discard)

        self.live_ready=True

    async def delayed_diagnosis(self,row,allow_auto=False,continuous=None):
        # Capture immediately, then again after the correlation window closes.
        try:
            await self.diagnose(row)
            await asyncio.sleep(max(0,row['ts']+diagnosis.AFTER_SECONDS+1-time.time()))
            await self.diagnose(row)
            if allow_auto and self.resume_policy['enabled']:
                await asyncio.sleep(max(0,row['ts']+self.resume_policy['delay']-time.time()))
                await self.auto_resume(row,continuous)
            elif self.diagnostic.get('pause')==row['id']:
                await self.auto_log(row,'auto_blocked','Brak aktywnej automatyzacji dla tej pauzy')
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _LOGGER.warning('Pause diagnosis failed: %s',type(exc).__name__)

    async def log_tail(self,name):
        headers={'X-Api-Key':self.cfg['api_key'],'Range':'bytes=-524288','Accept-Encoding':'identity'}
        for prefix in ('/server/files/logs/','/server/files/'):
            async with self.session.get(self.cfg['moonraker'].rstrip('/')+prefix+name,headers=headers,timeout=15) as response:
                if response.status in (404,403): continue
                response.raise_for_status()
                if response.status!=206 and (response.content_length is None or response.content_length>524288):
                    raise ValueError('Serwer nie obsluguje ograniczonego pobierania logu')
                data=bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data.extend(chunk)
                    if len(data)>524288: raise ValueError('Limit logu przekroczony')
                return data.decode('utf-8','replace')
        raise ValueError('Log niedostepny')

    async def diagnose(self,row):
        async with self.diagnosis_lock:
            await self._diagnose(row)

    async def _diagnose(self,row):
        old=await self.hass.async_add_executor_job(events.detail,self.path,row['id'])
        logs=dict(old.get('logs',{})); errors={}
        tz=ZoneInfo(self.hass.config.time_zone)
        for name in ('klippy.log','moonraker.log'):
            try:
                raw=await self.log_tail(name)
                fragment=await self.hass.async_add_executor_job(diagnosis.window,raw,row['ts'],tz)
                if fragment:
                    logs[name]='\n'.join(dict.fromkeys((logs.get(name,'')+'\n'+fragment).splitlines()))[-24000:]
            except Exception as exc: errors[name]=str(exc)[:300]
        message=row['message']
        snapshot=old.get('snapshot',{})
        if self.diagnostic.get('pause')==row['id'] and self.diagnostic.get('online'):
            try:
                snapshot=(await self.get('moonraker','/printer/objects/query',{'print_stats':'','print_stats_manager':'','box_extras':''}))['result']['status']
                message=str(snapshot.get('print_stats',{}).get('message') or message)[:4000]
            except Exception as exc: errors['snapshot']=type(exc).__name__
        kind,reason,source,confidence=diagnosis.classify(message,logs)
        payload={'kind':kind,'reason':reason,'source':source,'confidence':confidence,'logs':logs,'errors':errors,'snapshot':snapshot,'message':message,'updated':time.time(),'classifier_version':diagnosis.VERSION,'qidi_errors':diagnosis.qidi_evidence(message,logs),'secondary_errors':[line for line in logs.get('klippy.log','').splitlines() if 'Invalid stepper' in line]}
        if old.get('confidence')=='reported' and confidence!='reported':
            payload={**old,'errors':errors,'logs':logs,'snapshot':snapshot,'updated':time.time(),'classifier_version':diagnosis.VERSION,'qidi_errors':diagnosis.qidi_evidence(message,logs),'secondary_errors':payload['secondary_errors']}
        await self.hass.async_add_executor_job(events.save_diagnosis,self.path,row['id'],payload)
        if old.get('reason')!=reason:
            self.hass.bus.async_fire('print_registry_event',{'printer':self.entry.title,**row,'kind':'diagnosis','message':reason})

    async def watch_events(self):
        while True:
            try:
                async with self.event_lock:
                    await self.observe_events()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.diagnostic={**self.diagnostic,'online':False}
                self.printing_since=None
                self.live_ready=False
                _LOGGER.debug('Diagnostic polling unavailable: %s',type(exc).__name__)
            await asyncio.sleep(5)

    async def resume_event(self, pause):
        async with self.event_lock:
            await self.observe_events()
            d=self.diagnostic
            if not d.get('job') or d.get('state')!='paused' or d.get('pause')!=pause:
                raise ValueError('Pauza nie jest juz aktywna lub brak ID wydruku')
            report = await self.send_resume(d)
            await self.resume_report(d, report, 'manual')
            if report['verification']['outcome'] != 'printing':
                raise ValueError('Nie potwierdzono wznowienia; sprawdz Log zdarzen. Nie ponawiaj bez sprawdzenia drukarki.')
            await self.auto_log(d,'manual_confirmed','Potwierdzono reczne wznowienie')
            return report

    async def send_resume(self,d):
        # Caller holds event_lock; one POST and read-only reconciliation.
        transport = await resume.request(self.session, self.cfg['moonraker'].rstrip('/')+'/printer/print/resume', self.cfg['api_key'], timeout=self.resume_policy['request_timeout'])
        async def observe():
            await self.observe_events()
            return dict(self.diagnostic)
        verification = await resume.verify(observe, d, self.cfg['api_key'], timeout=self.resume_policy['verify_timeout'])
        return {'transport':transport, 'verification':verification}

    async def resume_report(self,row,report,mode):
        transport=report['transport']; verification=report['verification']
        summary=f"{mode}: API={transport['outcome']}, HTTP={transport.get('http_status','brak')}, czas={transport.get('elapsed_s','?')} s; stan={verification['outcome']}"
        await self.auto_log(row,'resume_api',summary+'\n'+json.dumps(report,ensure_ascii=False))

    async def auto_resume(self,row,continuous):
        async with self.event_lock:
            await self.observe_events()
            p=self.resume_policy
            if not p['enabled'] or self.diagnostic.get('pause')!=row['id']: return
            detail=await self.hass.async_add_executor_job(events.detail,self.path,row['id'])
            if not automation.eligible(p,detail,row,self.diagnostic):
                await self.auto_log(row,'auto_blocked','Automatyczne wznowienie zablokowane: '+(automation.block_reason(p,detail) or 'Stan lub czas pauzy nieaktualny'))
                return
            if not await self.hass.async_add_executor_job(events.claim,self.path,row,p['attempts'],p['reset'],continuous,p['recurrence'],p['request_timeout']+p['verify_timeout']+15):
                await self.auto_log(row,'auto_blocked','Limit prob lub pauza juz obsluzona'); return
            await self.auto_log(row,'auto_attempt','Automatyczna proba wznowienia'+(' (wyjatek komunikatu stepper, pod nadzorem)' if detail.get('secondary_errors') else ''))
            try:
                live=(await self.get('moonraker','/printer/objects/query',{'print_stats':'','webhooks':''}))['result']['status']
                stats=live['print_stats']
                if p!=self.resume_policy or stats.get('state')!='paused' or stats.get('filename')!=row['filename'] or live.get('webhooks',{}).get('state')!='ready' or (stats.get('message') and stats.get('message')!=detail.get('message')):
                    raise ValueError('Stan drukarki zmienil sie lub blad nadal aktywny')
                report=await self.send_resume(dict(self.diagnostic))
                await self.resume_report(row,report,'auto')
                if report['verification']['outcome'] != 'printing':
                    raise ValueError('Brak potwierdzenia stanu printing; API='+report['transport']['outcome']+'; stan='+report['verification']['outcome'])
                await self.auto_log(row,'auto_sent','Potwierdzono stan printing tego samego wydruku; API='+report['transport']['outcome'])
            except Exception as exc:
                await self.hass.async_add_executor_job(events.block,self.path,row['job'])
                await self.auto_log(row,'auto_blocked','Nie potwierdzono wznowienia. Sprawdz drukarke.'
                )
                await self.auto_log(row,'resume_api','Wyjatek wznowienia\n'+json.dumps(resume.exception_detail(exc,self.cfg['api_key']),ensure_ascii=False))

    async def print_summary(self,row):
        # Fetch final accounting after the coordinator refresh; missing values stay null.
        try: await self.async_request_refresh()
        except Exception: pass
        stats=await self.hass.async_add_executor_job(events.statistics,self.path)
        job=next((j for j in (self.data or []) if j['id']==row['job'] and j['status'] not in engine.ACTIVE),{}) if self.online else {}
        values={k:job.get(k) for k in ('total_duration','grams','energy_kwh','total_cost','material_cost','energy_cost','status')}
        self.hass.bus.async_fire('print_registry_event',{'printer':self.entry.title,**row,'kind':'print_summary','result':row['kind'],'statistics':stats.get(row['job']),'accounting':values})

    async def auto_log(self,row,kind,message):
        event=await self.hass.async_add_executor_job(events.journal,self.path,row,kind,message)
        self.hass.bus.async_fire('print_registry_event',{'printer':self.entry.title,**event})


    async def watch_box(self):
        """Best-effort event-triggered sync; normal coordinator polling is fallback."""
        import aiohttp
        while True:
            try:
                url = self.cfg['moonraker'].rstrip('/') + '/websocket'
                async with self.session.ws_connect(url, headers={'X-Api-Key':self.cfg['api_key']}, heartbeat=30) as ws:
                    await ws.send_json({'jsonrpc':'2.0','method':'printer.objects.subscribe','params':{'objects':{'box_extras':['loaded_slot','is_tool_change'],'save_variables':['slot_sync','is_tool_change'],'print_stats':['state']}},'id':1})
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        payload=msg.json()
                        if payload.get('id')==1 and 'error' in payload:
                            break
                        if payload.get('method')=='notify_status_update':
                            delta=(payload.get('params') or [{}])[0]
                            if any(k in delta for k in ('box_extras','save_variables','print_stats')):
                                await self.sync_box()
                        elif payload.get('method')=='notify_history_changed':
                            self.last_history=0
                            self.last_spools=0
                            await self.async_request_refresh()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                _LOGGER.debug('Box WebSocket unavailable: %s',type(exc).__name__)
            await asyncio.sleep(10)

    async def sync_box(self):
        async with self.box_lock:
            await self._sync_box()
            event=(self.box.get('slot'),self.box.get('active_id') if self.box.get('slot') is not None else None)
            if event != self.last_slot_event:
                await self.hass.async_add_executor_job(engine.record_slot,self.path,time.time(),*event)
                self.last_slot_event=event



    async def get(self, base, path, params=None):
        headers = {'X-Api-Key': self.cfg['api_key']} if base == 'moonraker' else {}
        async with self.session.get(self.cfg[base].rstrip('/') + path, params=params, headers=headers, timeout=15) as response:
            response.raise_for_status()
            return await response.json()

    async def _sync_box(self):
        self.box = {"slot": None, "active_id": None, "error": ""}
        self.variables = {}
        try:
            result = await self.get('moonraker', '/server/spoolman/spool_id')
            self.box['active_id'] = result['result'].get('spool_id')
        except Exception:
            self.box['error'] = 'Nie mozna odczytac aktywnej szpuli'
            return
        try:
            status = (await self.get('moonraker', '/printer/objects/query', {'save_variables':'','box_extras':'','print_stats':''}))['result']['status']
            self.variables = (status.get('save_variables') or {}).get('variables') or {}
            slot = engine.box_slot(status)
            self.box['slot'] = slot
            mapping = self.entry.options.get('box_mapping', {})
            target = mapping.get(str(slot)) if slot is not None else None
            if self.entry.options.get('box_auto') and slot is not None and (status.get('print_stats') or {}).get('state') in ('printing','paused'):
                if not target:
                    self.box['error'] = 'Brak przypisania aktywnego slotu'
                elif target != self.box['active_id']:
                    if not self.spools_fresh or not any(s.get('id') == target and not s.get('archived') for s in self.spools):
                        self.box['error'] = 'Szpula niezweryfikowana w Spoolmanie'
                        return
                    async with self.session.post(self.cfg['moonraker'].rstrip('/')+'/server/spoolman/spool_id', json={'spool_id':target}, headers={'X-Api-Key':self.cfg['api_key']}, timeout=10) as response:
                        response.raise_for_status()
                    self.box['active_id'] = (await self.get('moonraker','/server/spoolman/spool_id'))['result'].get('spool_id')
                    if self.box['active_id'] != target:
                        self.box['error'] = 'Nie potwierdzono zmiany szpuli'
            elif self.entry.options.get('box_auto') and slot is None:
                self.box['error'] = 'Brak potwierdzonego slotu; nie zmieniam szpuli'
        except Exception as exc:
            self.box['error'] = 'Odczyt/synchronizacja Box niedostepna: '+type(exc).__name__

    def number(self, entity):
        state = self.hass.states.get(entity)
        return engine.number(state.state) if state else None

    def read_history(self, start, end, energy_entity, price_entity, spool_entities):
        # Called in the Recorder executor, not the event loop. Missing Recorder history is OK.
        from homeassistant.components.recorder.history import get_significant_states
        start_dt = datetime.fromtimestamp(start, timezone.utc)
        end_dt = datetime.fromtimestamp(end, timezone.utc)
        data = get_significant_states(self.hass, start_dt, end_dt,
                                      entity_ids=[energy_entity], include_start_time_state=False,
                                      significant_changes_only=False, no_attributes=True)
        other = get_significant_states(self.hass, start_dt, end_dt,
                                       entity_ids=list(dict.fromkeys([price_entity, *spool_entities.values()])),
                                       include_start_time_state=True, significant_changes_only=True, no_attributes=True)
        data.update(other)
        return {key: [(s.last_updated.timestamp(), (1000000-engine.number(s.state) if engine.number(s.state) is not None else None) if re.fullmatch(r'sensor\.spoolman_spool_\d+',key) else engine.number(s.state)) for s in values]
                for key, values in data.items()}

    async def _async_update_data(self):
        try:
            now = time.time()
            if now-self.last_spools >= 60 or not self.spools:
                try:
                    spools = await self.get('spoolman','/api/v1/spool',{'allow_archived':'true'})
                    if not isinstance(spools, list):
                        raise ValueError('Unexpected Spoolman response')
                    self.spools = spools
                    self.spools_fresh = True
                    try:
                        report=(await self.get('moonraker','/server/spoolman/status'))['result']
                        if report.get('spoolman_connected') and report.get('pending_reports') == []:
                            await self.hass.async_add_executor_job(engine.record_inventory,self.path,time.time(),spools)
                    except Exception:
                        pass
                    await self.hass.async_add_executor_job(engine.cache_spools, self.path, spools)
                except Exception as exc:
                    self.spools_fresh = False
                    if not self.spools:
                        self.spools = await self.hass.async_add_executor_job(engine.read_spools, self.path)
                    _LOGGER.debug('Spoolman unavailable: %s',type(exc).__name__)
                self.last_spools = now
            if now < self.next_retry:
                return await self.hass.async_add_executor_job(engine.read_jobs, self.path)
            try:
                full = not self.last_full or now-self.last_full > 300
                jobs = []
                offset = 0
                seen = set()
                while True:
                    batch = (await self.get('moonraker', '/server/history/list',
                                           {'limit':100, 'start':offset, 'order':'desc'}))['result']['jobs']
                    fresh = [j for j in batch if str(j['job_id']) not in seen]
                    for j in fresh:
                        seen.add(str(j['job_id']))
                    jobs.extend(fresh)
                    if not full or len(batch)<100 or not fresh:
                        break
                    offset += len(batch)
                    if offset >= 100000:
                        raise ValueError('Moonraker history exceeds safety limit')
            except Exception as exc:
                if self.online or not self.next_retry:
                    _LOGGER.info('Moonraker unavailable; serving local registry: %s', type(exc).__name__)
                self.online = False
                self.box = {'slot': None, 'active_id': None, 'error': 'Moonraker offline'}
                self.next_retry = time.time() + self.retry_delay
                self.retry_delay = min(60, self.retry_delay * 2)
                self.last_full = 0
                return await self.hass.async_add_executor_job(engine.read_jobs, self.path)
            self.online = True
            self.next_retry = 0
            self.retry_delay = 15
            # History may expose stale counters until the job finishes. Overlay live
            # Klipper counters only when the filename and active state agree.
            if any(j.get('status') in engine.ACTIVE for j in jobs):
                try:
                    live = (await self.get('moonraker', '/printer/objects/query',
                                           {'print_stats': ''}))['result']['status']['print_stats']
                    for j in jobs:
                        if j.get('status') in engine.ACTIVE and live.get('state') in ('printing','paused') and live.get('filename') == j.get('filename'):
                            for key in ('filament_used','print_duration','total_duration'):
                                v = engine.number(live.get(key))
                                if v is not None:
                                    j[key] = max(v, engine.number(j.get(key)) or 0)
                            j['live_counters'] = True
                except Exception as exc:
                    _LOGGER.debug('Live print counters unavailable: %s',type(exc).__name__)
            current=next((str(j['job_id']) for j in jobs if j.get('status') in engine.ACTIVE),None)
            if self.last_active_job and current != self.last_active_job:
                self.last_history=0
                self.last_spools=0
            self.last_active_job=current
            if full:
                self.last_full = now
            await self.sync_box()
            # Download only the active job, once per job/mapping; never use current mapping for old jobs.
            for j in jobs:
                if j.get('status') not in engine.ACTIVE or not j.get('live_counters'):
                    continue
                if not str(j.get('filename','')).endswith('.3mf') or not self.variables:
                    continue
                jid=str(j['job_id'])
                mapping=self.entry.options.get('box_mapping',{})
                if not mapping: continue
                cachekey=(jid,str(sorted(mapping.items())))
                if cachekey not in self.plan_cache and now >= self.plan_retry.get(cachekey,0):
                    self.plan_retry={cachekey:now+120}
                    try:
                        url=self.cfg['moonraker'].rstrip('/')+'/server/files/gcodes/'+quote(j['filename'],safe='/')
                        async with self.session.get(url,headers={'X-Api-Key':self.cfg['api_key']},timeout=30) as resp:
                            resp.raise_for_status()
                            data=bytearray()
                            async for chunk in resp.content.iter_chunked(65536):
                                data.extend(chunk)
                                if len(data)>32*1024*1024: raise ValueError('3MF too large')
                        plan=await self.hass.async_add_executor_job(engine.parse_plan,bytes(data),live.get('plateindex','1'),self.variables,mapping)
                        self.plan_cache={cachekey:plan}
                    except Exception as exc:
                        _LOGGER.debug('3MF plan unavailable: %s',type(exc).__name__)
                if cachekey in self.plan_cache: j['material_plan']=self.plan_cache[cachekey]
            for j in jobs:
                if j.get('status') in engine.ACTIVE and j.get('live_counters'):
                    j['active_spool_id'] = self.box.get('active_id')
            spool_entities = {}
            for state in self.hass.states.async_all('sensor'):
                match = re.fullmatch(r'sensor\.spoolman_spool_(\d+)_used_weight', state.entity_id)
                if match and state.attributes.get('unit_of_measurement')=='g':
                    spool_entities[int(match.group(1))] = state.entity_id
            for state in self.hass.states.async_all('sensor'):
                match=re.fullmatch(r'sensor\.spoolman_spool_(\d+)',state.entity_id)
                if match and state.attributes.get('unit_of_measurement')=='g':
                    spool_entities.setdefault(int(match.group(1)),state.entity_id)
            # Reconstruct missing start/end readings from HA Recorder; keep a short-lived cache
            # so polling does not scan Recorder on every 15 s refresh.
            if not self.last_history or now-self.last_history >= 60:
                candidates = [j.get('start_time') for j in jobs if j.get('start_time') and j['start_time'] >= now-14*86400]
                candidates += [j['start_time'] for j in (self.data or [])
                               if j.get('start_time') and j['start_time'] >= now-14*86400
                               and (j.get('energy_kwh') is None or j.get('material_cost') is None)]
                if candidates:
                    start = min(candidates)-600
                    try:
                        from homeassistant.components.recorder import get_instance
                        recorder = get_instance(self.hass)
                        self.history = await recorder.async_add_executor_job(
                            self.read_history, start, now, self.cfg['energy_entity'], self.cfg['price_entity'], spool_entities)
                    except Exception as exc:
                        _LOGGER.debug('Recorder history unavailable: %s',type(exc).__name__)
                self.last_history = now
            # Read live state after I/O. Time is aligned to the actual HA observation.
            now = time.time()
            return await self.hass.async_add_executor_job(
                engine.save, self.path, jobs, self.spools,
                self.number(self.cfg['energy_entity']), self.number(self.cfg['price_entity']), now,
                self.history, self.cfg['energy_entity'], self.cfg['price_entity'], spool_entities)
        except Exception as exc:
            raise UpdateFailed(f'Print registry update failed: {exc}') from exc


CAPABILITIES=('box','history','inventory','resume')

def permissions(r,user):
    if user.is_admin: return list(CAPABILITIES)
    return [c for c in r.entry.options.get('registry_permissions',{}).get(user.id,[]) if c in CAPABILITIES]

@websocket_api.websocket_command({vol.Required('type'):'print_registry/permissions',vol.Required('printer'):str,vol.Optional('grants'):dict})
@websocket_api.async_response
async def ws_permissions(hass,connection,msg):
    if not connection.user.is_admin:
        connection.send_error(msg['id'],'unauthorized','Administrator required'); return
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if not r: connection.send_error(msg['id'],'not_found','Printer not found'); return
    users=await hass.auth.async_get_users()
    valid={u.id for u in users if u.is_active and not getattr(u,"system_generated",False)}
    if 'grants' in msg:
        grants=msg['grants']
        if any(k not in valid or not isinstance(v,list) or any(c not in CAPABILITIES for c in v) for k,v in grants.items()):
            connection.send_error(msg['id'],'invalid','Invalid user or permission'); return
        hass.config_entries.async_update_entry(r.entry,options={**r.entry.options,'registry_permissions':grants})
    connection.send_result(msg['id'],{'users':[{'id':u.id,'name':u.name} for u in users if u.id in valid and not u.is_admin],'grants':r.entry.options.get('registry_permissions',{})})

@websocket_api.websocket_command({'type':'print_registry/jobs'})
@websocket_api.async_response
async def ws_jobs(hass, connection, msg):
    result=[]
    for r in hass.data.get(DOMAIN,{}).values():
        sync=await hass.async_add_executor_job(engine.read_inventory_sync,r.path)
        stats=await hass.async_add_executor_job(events.statistics,r.path)
        result.append({'name':r.entry.title,'permissions':permissions(r,connection.user),'online':r.online,'jobs':[dict(j,inventory_sync=sync.get(j['id']),pause_stats=stats.get(j['id'])) for j in (r.data or [])],'box':r.box,'mapping':r.entry.options.get('box_mapping',{}),'auto':r.entry.options.get('box_auto',False),'spools':[engine.snapshot(s['id'],s) for s in r.spools if not s.get('archived')]})
    connection.send_result(msg['id'],result)


@websocket_api.websocket_command({vol.Required('type'):'print_registry/box',vol.Required('printer'):str,vol.Required('mapping'):dict,vol.Required('auto'):bool})
@websocket_api.async_response
async def ws_box(hass, connection, msg):
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if r and ('box' not in permissions(r,connection.user)):
        connection.send_error(msg['id'],'unauthorized','Permission required'); return
    if r is None:
        connection.send_error(msg['id'],'not_found','Printer not found'); return
    mapping=msg['mapping']; valid={s['id'] for s in r.spools if not s.get('archived')}
    if any(k not in ('0','1','2','3') or type(v) is not int or v not in valid for k,v in mapping.items()) or len(set(mapping.values()))!=len(mapping):
        connection.send_error(msg['id'],'invalid_mapping','Invalid or duplicate spool'); return
    hass.config_entries.async_update_entry(r.entry,options={**r.entry.options,'box_mapping':mapping,'box_auto':msg['auto']})
    await r.async_request_refresh()
    connection.send_result(msg['id'])


@websocket_api.websocket_command({vol.Required('type'):'print_registry/correct',vol.Required('printer'):str,vol.Required('job'):str,vol.Required('spool'):int})
@websocket_api.async_response
async def ws_correct(hass, connection, msg):
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if r and ('history' not in permissions(r,connection.user)):
        connection.send_error(msg['id'],'unauthorized','Permission required'); return
    if r is None or not any(j['id']==msg['job'] for j in (r.data or [])) or (msg['spool']!=0 and not any(s['id']==msg['spool'] for s in r.spools)):
        connection.send_error(msg['id'],'invalid','Unknown job or spool'); return
    if not r.online:
        connection.send_error(msg['id'],'offline','Printer offline; retry correction when online'); return
    await hass.async_add_executor_job(engine.set_correction,r.path,msg['job'],msg['spool'])
    await r.async_request_refresh()
    connection.send_result(msg['id'])


@websocket_api.websocket_command({vol.Required('type'):'print_registry/allocate',vol.Required('printer'):str,vol.Required('job'):str,vol.Required('grams'):dict,vol.Optional('booked'):dict})
@websocket_api.async_response
async def ws_allocate(hass, connection, msg):
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if r and ('history' not in permissions(r,connection.user) or ('booked' in msg and 'inventory' not in permissions(r,connection.user))):
        connection.send_error(msg['id'],'unauthorized','Permission required'); return
    job=next((j for j in (r.data or []) if j['id']==msg['job']),None) if r else None
    if not job or job['status'] in engine.ACTIVE or not r.online:
        connection.send_error(msg['id'],'invalid','Finished job and online printer required'); return
    valid={str(s['id']) for s in r.spools}
    values=msg['grams']
    if any(k not in valid or engine.number(v) is None for k,v in values.items()) or (values and not any(float(v)>0 for v in values.values())):
        connection.send_error(msg['id'],'invalid','Invalid spool or grams'); return
    async with r.allocation_lock:
        try:
            if 'booked' in msg:
                if not values:
                    raise ValueError('Usuniecie korekty nie zmienia magazynu. Podaj jawna gramature docelowa.')
                booked=msg['booked']
                if any(k not in valid or engine.number(v) is None for k,v in booked.items()):
                    raise ValueError('Nieprawidlowa gramatura rozliczona w Spoolmanie')
                await inventory.sync_inventory(r,msg['job'],booked,values)
            await hass.async_add_executor_job(engine.set_allocation,r.path,msg['job'],{k:float(v) for k,v in values.items()})
            r.last_spools=0
            await r.async_request_refresh()
        except Exception as exc:
            connection.send_error(msg['id'],'allocation_failed',str(exc)[:500]); return
    connection.send_result(msg['id'])




@websocket_api.websocket_command({'type':'print_registry/events'})
@websocket_api.async_response
async def ws_events(hass, connection, msg):
    result=[]
    for r in hass.data.get(DOMAIN,{}).values():
        rows=await hass.async_add_executor_job(events.read_summary,r.path)
        result.append({'printer':r.entry.title,'current':r.diagnostic,'permissions':permissions(r,connection.user),'events':rows})
    connection.send_result(msg['id'],result)


@websocket_api.websocket_command({vol.Required('type'):'print_registry/resume',vol.Required('printer'):str,vol.Required('pause'):str})
@websocket_api.async_response
async def ws_resume(hass, connection, msg):
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if r and ('resume' not in permissions(r,connection.user)):
        connection.send_error(msg['id'],'unauthorized','Permission required'); return
    if not r:
        connection.send_error(msg['id'],'not_found','Printer not found'); return
    try:
        await r.resume_event(msg['pause'])
    except Exception as exc:
        connection.send_error(msg['id'],'resume_failed','Nie potwierdzono wznowienia. Sprawdz Log zdarzen.'); return
    connection.send_result(msg['id'])


@websocket_api.websocket_command({vol.Required('type'):'print_registry/diagnosis',vol.Required('printer'):str,vol.Required('event'):str,vol.Optional('retry',default=False):bool})
@websocket_api.async_response
async def ws_diagnosis(hass,connection,msg):
    if not connection.user.is_admin:
        connection.send_error(msg['id'],'unauthorized','Administrator required'); return
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if not r:
        connection.send_error(msg['id'],'not_found','Printer not found'); return
    try:
        rows=await hass.async_add_executor_job(events.read,r.path)
        row=next((e for e in rows if e['id']==msg['event'] and e['kind']=='pause'),None)
        if not row: raise ValueError('Nie znaleziono pauzy')
        if msg['retry']: await r.diagnose(row)
        connection.send_result(msg['id'],await hass.async_add_executor_job(events.detail,r.path,row['id']))
    except Exception as exc: connection.send_error(msg['id'],'diagnosis_failed',str(exc))


@websocket_api.websocket_command({vol.Required('type'):'print_registry/automation',vol.Required('printer'):str,vol.Optional('settings'):dict,vol.Optional('unlock'):bool})
@websocket_api.async_response
async def ws_automation(hass,connection,msg):
    if not connection.user.is_admin:
        connection.send_error(msg['id'],'unauthorized','Administrator required'); return
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if not r: connection.send_error(msg['id'],'not_found','Printer not found'); return
    try:
        if 'settings' in msg:
            policy=automation.validate(msg['settings'])
            async with r.event_lock:
                await hass.async_add_executor_job(events.settings,r.path,policy)
                r.resume_policy=policy
        async with r.event_lock:
            job=r.diagnostic.get('job') or ''
            blocked=await hass.async_add_executor_job(events.guard_status,r.path,job,msg.get('unlock',False)) if job else False
        connection.send_result(msg['id'],{**r.resume_policy,'blocked':blocked,'job':job})
    except Exception as exc: connection.send_error(msg['id'],'invalid_settings',str(exc))


@websocket_api.websocket_command({vol.Required('type'):'print_registry/rediagnose',vol.Required('printer'):str})
@websocket_api.async_response
async def ws_rediagnose(hass,connection,msg):
    if not connection.user.is_admin:
        connection.send_error(msg['id'],'unauthorized','Administrator required'); return
    r=next((r for r in hass.data.get(DOMAIN,{}).values() if r.entry.title==msg['printer']),None)
    if not r: connection.send_error(msg['id'],'not_found','Printer not found'); return
    async with r.diagnosis_lock:
        count=await hass.async_add_executor_job(events.migrate,r.path,diagnosis.payload_from_saved,diagnosis.VERSION,True)
    connection.send_result(msg['id'],{'count':count})


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN,{})
    # Register once per HA process, independently of printer connectivity.
    frontend = Path(__file__).parent / "frontend"
    files = ["print-registry-card.js","print-registry-cost-card.js","print-registry-box-card.js","print-registry-events-card.js","print-registry-automation-card.js"]
    await hass.http.async_register_static_paths([
        StaticPathConfig(f"/print_registry/{name}", str(frontend / name), False)
        for name in files
    ])
    for name in files:
        add_extra_js_url(hass, f"/print_registry/{name}?v=0.2.10")
    websocket_api.async_register_command(hass,ws_permissions)
    websocket_api.async_register_command(hass,ws_automation)
    websocket_api.async_register_command(hass,ws_rediagnose)
    websocket_api.async_register_command(hass,ws_events)
    websocket_api.async_register_command(hass,ws_diagnosis)
    websocket_api.async_register_command(hass,ws_resume)
    websocket_api.async_register_command(hass,ws_jobs)
    websocket_api.async_register_command(hass,ws_box)
    websocket_api.async_register_command(hass,ws_correct)
    websocket_api.async_register_command(hass,ws_allocate)
    return True


async def async_setup_entry(hass, entry):
    registry=Registry(hass,entry)
    await registry.async_config_entry_first_refresh()
    saved=await hass.async_add_executor_job(events.settings,registry.path)
    if saved and "recurrence" not in saved:
        saved=automation.validate({**saved,"enabled":False})
        await hass.async_add_executor_job(events.settings,registry.path,saved)
    registry.resume_policy=automation.validate(saved)
    await hass.async_add_executor_job(events.migrate,registry.path,diagnosis.payload_from_saved,diagnosis.VERSION)
    hass.data[DOMAIN][entry.entry_id]=registry
    await hass.config_entries.async_forward_entry_setups(entry,['sensor'])
    registry.listener=entry.async_create_background_task(hass,registry.watch_box(),'print_registry_box_watch')
    registry.event_task=entry.async_create_background_task(hass,registry.watch_events(),'print_registry_event_watch')
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry,['sensor']):
        registry=hass.data[DOMAIN].pop(entry.entry_id,None)
        if registry and registry.listener:
            registry.listener.cancel()
        if registry and registry.event_task:
            registry.event_task.cancel()
            for task in list(registry.diagnosis_tasks): task.cancel()
        return True
    return False
