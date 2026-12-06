from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

SENSORS = [('jobs','Print jobs',None),('success','Success rate','%'),
           ('cost','Known total cost','PLN'),('energy','Known energy','kWh'),
           ('material_cost','Known material cost','PLN'),('energy_cost','Known electricity cost','PLN'),
           ('current_cost','Current job known cost','PLN'),('last_cost','Last job known cost','PLN'),('online','Printer connection',None)]

async def async_setup_entry(hass,entry,async_add_entities):
    coordinator=hass.data[DOMAIN][entry.entry_id]
    async_add_entities([RegistrySensor(coordinator,k,n,u) for k,n,u in SENSORS])


def known_cost(job):
    values=[job.get(k) for k in ('material_cost','energy_cost') if job.get(k) is not None]
    return sum(values) if values else None


class RegistrySensor(CoordinatorEntity,SensorEntity):
    def __init__(self,coordinator,key,name,unit):
        super().__init__(coordinator)
        self.key=key
        self._attr_unique_id=coordinator.entry.entry_id+'_'+key
        self._attr_name=coordinator.entry.title+' Registry '+name
        self._attr_native_unit_of_measurement=unit

    @property
    def jobs(self):
        return [j for j in (self.coordinator.data or []) if j['status'] not in ('in_progress','printing','paused')]

    @property
    def native_value(self):
        jobs=self.jobs
        if self.key=='online': return 'online' if self.coordinator.online else 'offline'
        if self.key=='current_cost' and not self.coordinator.online: return None
        if self.key=='jobs': return len(jobs)
        if self.key=='success': return round(100*sum(j['status']=='completed' for j in jobs)/len(jobs),1) if jobs else None
        if self.key in ('current_cost','last_cost'):
            selected=next((j for j in (self.coordinator.data or []) if j['status'] in ('in_progress','printing','paused')),None) if self.key=='current_cost' else (jobs[0] if jobs else None)
            result=known_cost(selected) if selected else None
            return round(result,2) if result is not None else None
        if self.key=='cost':
            # Sum all known components even if some jobs are only partially priced.
            values=[known_cost(j) for j in jobs]
        else:
            key='energy_kwh' if self.key=='energy' else self.key
            values=[j.get(key) for j in jobs]
        values=[v for v in values if v is not None]
        return round(sum(values),2 if self.key!='energy' else 3) if values else None

    @property
    def extra_state_attributes(self):
        if self.key in ('cost','energy','material_cost','energy_cost'):
            jobs=self.jobs
            full=sum(j.get('total_cost') is not None for j in jobs)
            material=sum(j.get('material_cost') is not None for j in jobs)
            electricity=sum(j.get('energy_kwh') is not None for j in jobs)
            return {'jobs_total':len(jobs),'jobs_with_full_cost':full,'jobs_with_material_cost':material,
                    'jobs_with_energy':electricity,'partial_total':full<len(jobs), 'energy_is_estimated':True}
        return None
