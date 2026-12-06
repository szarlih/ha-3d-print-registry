import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .const import DOMAIN

class RegistryFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                session = async_get_clientsession(self.hass)
                async with session.get(user_input['moonraker'].rstrip('/') + '/server/history/list', params={'limit':1}, headers={'X-Api-Key':user_input['api_key']}, timeout=10) as response:
                    response.raise_for_status()
                    assert 'jobs' in (await response.json())['result']
                async with session.get(user_input['spoolman'].rstrip('/') + '/api/v1/spool', timeout=10) as response:
                    response.raise_for_status()
                    await response.json()
            except Exception:
                errors['base'] = 'cannot_connect'
            else:
                await self.async_set_unique_id(user_input['moonraker'].rstrip('/'))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input['name'], data=user_input)
        defaults = user_input or {}
        fields = {'name':'QIDI Q2','moonraker':'http://128.128.64.40:7125','api_key':'','spoolman':'http://128.128.64.5:7912','energy_entity':'sensor.salon_qidiq2_qidi_q2','price_entity':'input_number.energia_cena_za_kwh'}
        return self.async_show_form(step_id='user', data_schema=vol.Schema({vol.Required(k,default=defaults.get(k,v)):str for k,v in fields.items()}), errors=errors)
