"""Explicit, differential inventory reconciliation; never replays uncertain writes."""
import time
from . import engine

async def sync_inventory(r,jid,booked,values):
    # No automatic inference from estimated historical material or Moonraker spool IDs.
    booked={k:float(v) for k,v in booked.items() if float(v)>0}
    target={k:float(v) for k,v in values.items() if float(v)>0}
    previous=await r.hass.async_add_executor_job(engine.inventory_sync_state,r.path,jid)
    if previous and previous['state']=='pending':
        raise ValueError('Poprzednia synchronizacja niepotwierdzona. Sprawdz magazyn i dziennik SQLite; nie ponawiaj automatycznie.')
    if previous and previous['target']==target and booked in (previous['booked'],previous['target']):
        return
    if previous and previous['target']!=booked:
        raise ValueError('Podana baza nie zgadza sie z ostatnim potwierdzonym rozliczeniem: '+str(previous['target']))
    changes=engine.inventory_changes(booked,target)
    if not changes:
        await r.hass.async_add_executor_job(engine.save_inventory_sync,r.path,jid,{'state':'confirmed','booked':booked,'target':target,'plan':{},'applied':[],'ts':time.time()})
        return
    async def check_idle():
        live=(await r.get('moonraker','/printer/objects/query',{'print_stats':''}))['result']['status']['print_stats']
        report=(await r.get('moonraker','/server/spoolman/status'))['result']
        if live.get('state') not in ('standby','complete','cancelled','error') or not report.get('spoolman_connected') or report.get('pending_reports')!=[]:
            raise ValueError('Zakoncz druk i poczekaj na rozliczenie Moonrakera przed korekta magazynu')
    await check_idle()
    plan={}
    for sid,delta in changes.items():
        spool=await r.get('spoolman','/api/v1/spool/'+sid)
        current=engine.number(spool.get('used_weight'))
        if current is None or current+delta < -0.000001:
            raise ValueError('Nieprawidlowa waga po korekcie szpuli #'+sid)
        plan[sid]={'before':current,'after':max(0,current+delta)}
    journal={'state':'pending','booked':booked,'target':target,'plan':plan,'applied':[],'ts':time.time()}
    await r.hass.async_add_executor_job(engine.save_inventory_sync,r.path,jid,journal)
    for sid,weights in plan.items():
        await check_idle()
        fresh=await r.get('spoolman','/api/v1/spool/'+sid)
        current=engine.number(fresh.get('used_weight'))
        if current is None or abs(current-weights['before'])>0.001:
            raise ValueError('Stan szpuli zmienil sie w trakcie korekty. Sprawdz magazyn przed ponowieniem.')
        async with r.session.patch(r.cfg['spoolman'].rstrip('/')+'/api/v1/spool/'+sid,json={'used_weight':weights['after']},timeout=15) as response:
            response.raise_for_status()
        fresh=await r.get('spoolman','/api/v1/spool/'+sid)
        actual=engine.number(fresh.get('used_weight'))
        if actual is None or abs(actual-weights['after'])>0.01:
            raise ValueError('Niepotwierdzona zmiana wagi szpuli #'+sid)
        journal['applied'].append(sid)
        await r.hass.async_add_executor_job(engine.save_inventory_sync,r.path,jid,journal)
    journal['state']='confirmed'
    await r.hass.async_add_executor_job(engine.save_inventory_sync,r.path,jid,journal)

