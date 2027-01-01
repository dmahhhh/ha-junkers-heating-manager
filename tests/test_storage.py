import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from analysis import analyze_runs, filter_storage
from boiler import discover, measure
from cycles import summarize_day
from insights import analyze


class StorageTest(unittest.TestCase):
    def setUp(self):
        # Measured 460 s charge; burner starts five seconds after the signal.
        self.d = dict(hot_water=[(0,'off'),(300,'on'),(760,'off')],
                      water_request=[(0,'off')], operation=[(0,'on')],
                      water=[(0,50.5),(750,55),(960,56.5)], water_target=[(0,55)],
                      flame=[(0,'off'),(305,'on'),(760,'off')],
                      feed=[(0,36),(650,81)],target=[(0,36)],
                      gas=[(290,10),(759,10.08)])

    def test_discovery(self):
        names = ['heating_feed_current','heating_feed_setpoint','general_gas_burner',
                 'water_now','water_buffer']
        devices = [SimpleNamespace(platform='mqtt', disabled_by=None, device_id='dev',
                   unique_id='dev_'+key, entity_id=('sensor.' if i<2 else 'binary_sensor.')+key)
                   for i,key in enumerate(names)]
        self.assertEqual(discover(devices)['hot_water'],'binary_sensor.water_buffer')
        self.assertNotIn('hot_water',discover(devices[:-1]))
        self.assertEqual(measure({'hot_water':('on',None)})[0],'water')

    def test_observed_charge(self):
        r = analyze_runs(self.d,1100,.1)
        self.assertEqual((r['charges'],r['count'],r['hysteresis']),(1,0,4.5))
        self.assertEqual(r['last_charge']['seconds'],460)
        self.assertEqual(r['medians']['final'],55)
        self.assertEqual(r['medians']['below_target'],4.5)

    def test_separate_threshold(self):
        self.d['water'][1]=(750,54)
        r=analyze_runs(self.d,1100,.1)
        self.assertEqual((r['hysteresis'],r['medians']['below_target']),(3.5,4.5))

    def test_no_false_charge(self):
        for k,value in [('hot_water','unknown'),('water',None),('water_target',52)]:
            d={**self.d,k:self.d[k]+[(550,value)]}
            self.assertIsNone(analyze_runs(d,1100,.1)['hysteresis'])
        self.d['water_target'].append((900,50))
        self.assertIsNone(analyze_runs(self.d,1100,.1)['hysteresis'])

    def test_daily(self):
        events=[(t,k,v) for k,rows in self.d.items() if k in
                ('operation','flame','hot_water','gas') for t,v in rows]
        r=summarize_day([e for e in events if e[1]!='gas'],0,1100)
        self.assertEqual((r['heat'],r['water']),(0,7.58))
        self.assertEqual(analyze(events,-86400,0,1100)['gas_water'],.08)

    def test_old_simulation(self):
        rows=[dict(sample_at=t,observed=True) for t in (200,400,800,1000)]
        result=filter_storage(rows,self.d['hot_water'])
        self.assertEqual([bool(x.get('observed')) for x in result],[True,False,False,True])
