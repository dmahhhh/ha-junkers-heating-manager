"""Read local firmware GET endpoints independently of MQTT and analyze recorder data."""
from datetime import timedelta
import logging

from aiohttp import ClientError, ClientTimeout
from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .analysis import analyze_runs, alternatives, diagnostics, diff
from .boiler import celsius, TEMPERATURES
from .insights import number

FIELDS = {'runs':None, 'charges':None, 'link':None, 'bus':'°C', 'comfort':'K',
          'hysteresis':'K',
          'minus2':'°C', 'minus4':'°C', 'cycle':'°C', 'combined':'°C'}
_LOGGER = logging.getLogger(__name__)


class Monitor(DataUpdateCoordinator):
    def __init__(self, hass, entry, sources, model):
        super().__init__(hass, _LOGGER, name='Junkers analysis', config_entry=entry,
                         update_interval=timedelta(seconds=60), always_update=False)
        self.sources, self.model, self.entry = sources, model, entry
        self.last = None
        self.report = {}

    def _read(self, ids, end):
        start = end - timedelta(hours=72)
        rows = history.get_significant_states(
            self.hass, start, end, entity_ids=list(ids.values()),
            include_start_time_state=True, no_attributes=False, significant_changes_only=False)
        data = {}
        for k, entity_id in ids.items():
            events = data[k] = []
            for state in rows.get(entity_id, []):
                val, attrs = state.state, state.attributes
                unit = attrs.get('unit_of_measurement')
                if k in TEMPERATURES:
                    val = celsius(val, unit)
                elif k == 'gas':
                    val = number(val) if unit in ('m³','m3') else None
                elif k == 'zones':
                    val = number(val) if attrs.get('observed_count') == len(self.entry.data['zones']) else None
                elif k == 'priority':
                    val = number(val)
                events.append((state.last_updated.timestamp(), val))
        report = analyze_runs(data, end.timestamp(), self.entry.options.get('max_step', .1))
        # Last local 23:30–05:30 interval, truncated to now during the night.
        local = dt_util.as_local(end)
        night = local.replace(hour=23,minute=30,second=0,microsecond=0)
        if night > local:
            night -= timedelta(days=1)
        finish = min(end.timestamp(), (night+timedelta(hours=6)).timestamp())
        from .analysis import Trace
        readings = Trace(data.get('water', [])).span(night.timestamp(), finish)
        signals = Trace(data.get('hot_water', [])).span(night.timestamp(), finish)
        report['night_change'] = (diff(readings[-1], readings[0])
                                  if None not in readings and set(signals)=={'off'} else None)
        return report

    async def _device(self, host, now):
        session = async_get_clientsession(self.hass)
        async def read(path):
            async with session.get('http://'+host+'/api/'+path, allow_redirects=False,
                                   timeout=ClientTimeout(total=4)) as res:
                res.raise_for_status()
                return await res.json(content_type=None)
        try:
            return diagnostics(await read('runtime'), await read('config/general'),
                               dt_util.as_local(now).strftime('%H:%M'))
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
            return {'status':'unreachable'}

    async def _async_update_data(self):
        now = dt_util.utcnow()
        options = self.entry.options
        if not self.last or now-self.last >= timedelta(minutes=5):
            ids = {k:v for k,v in self.sources.items() if k in (
                'flame','feed','outside','operation','target','hot_water','water','water_target')}
            if options.get('meter'):
                ids['gas'] = options['meter']
            for k, suffix in [('zones','heating_zones'), ('priority','priority')]:
                uid = self.entry.entry_id+'_'+suffix
                entity = er.async_get(self.hass).async_get_entity_id('sensor', DOMAIN, uid)
                if entity:
                    ids[k] = entity
            self.report = await get_instance(self.hass).async_add_executor_job(
                self._read, ids, now-timedelta(seconds=12))
            self.last = now
        link = await self._device(options['controller'], now) if options.get('controller') else {}
        sample = (self.model.data or {}).get('sample', {})
        maximum = self.hass.states.get(self.sources['maximum']) if 'maximum' in self.sources else None
        curves = {}
        buffer = self.hass.states.get(self.sources['hot_water']) if 'hot_water' in self.sources else None
        if (maximum and buffer and buffer.state == 'off' and
                buffer.last_changed.timestamp()+180 <= sample.get('sample_at',0) and
                0 <= now.timestamp()-sample.get('sample_at',0) < 390):
            recent = [r for r in self.report['recent'] if now.timestamp()-r['start'] < 7200]
            curves = alternatives(sample, recent, celsius(maximum.state, maximum.attributes.get('unit_of_measurement')))
        context = {}
        if options.get('watch'):
            zone = self.hass.states.get(options['watch'])
            if zone and zone.state not in ('unknown','unavailable') and now-zone.last_reported < timedelta(minutes=30):
                unit = zone.attributes.get('temperature_unit') or self.model.rooms.unit
                actual = celsius(zone.attributes.get('current_temperature'), unit)
                target = celsius(zone.attributes.get('temperature'), unit)
                goal = options.get('goal',20.5)
                context.update(actual=actual, target=target, goal=goal, gap=diff(actual,goal))
        if options.get('weather'):
            state = self.hass.states.get(options['weather'])
            if state and state.state not in ('unknown','unavailable'):
                context.update({k:state.attributes.get(k) for k in (
                    'wind_speed','wind_speed_unit','wind_bearing')})
        return dict(runs=self.report['count'], charges=self.report['charges'],
                    hysteresis=self.report['hysteresis'],
                    link=link.get('status'), bus=link.get('water_bus'), comfort=context.get('gap'),
                    **curves, details={'runs':{k:self.report[k] for k in ('recent','groups','short')},
                    'charges':{k:self.report[k] for k in ('last_charge','night_change','water_delta',
                                                         'comparable','medians','charge_history')},
                    'link':link,'comfort':context})


class MonitorSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = entry.entry_id+'_monitor_'+key
        self._attr_translation_key = 'monitor_'+key
        self._attr_native_unit_of_measurement = FIELDS[key]
        if FIELDS[key]:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = 'mdi:chart-line' if key != 'link' else 'mdi:lan-connect'

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self.key)

    @property
    def extra_state_attributes(self):
        return (self.coordinator.data or {}).get('details',{}).get(self.key)
