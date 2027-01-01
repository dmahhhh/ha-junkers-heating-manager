import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from analysis import analyze_runs, alternatives, diagnostics


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self.data = dict(flame=[(0,'off'),(100,'on'),(220,'off')],
            hot_water=[(0,'off')], operation=[(0,'on')], zones=[(0,3)],
            feed=[(0,31),(200,42),(230,44)], target=[(0,35)])

    def test_run(self):
        r = analyze_runs(self.data, 400, .1)
        self.assertEqual(r['groups']['3']['slope'],5.5)
        self.assertEqual(r['recent'][0]['after_peak'],44)
        self.assertIsNone(r['recent'][0]['gas'])
        self.assertEqual(r['short'],1)

    def test_breaks(self):
        for k in ('flame','feed','operation','hot_water'):
            changed = self.data[k]+[(150,None)]
            self.assertEqual(analyze_runs({**self.data,k:changed},400,.1)['count'],0)

    def test_partial(self):
        self.data['flame'] = [(0,'on'),(50,'off'),(100,'on')]
        self.assertEqual(analyze_runs(self.data, 400,.1)['count'],0)

    def test_gas(self):
        self.data['gas'] = [(96,1),(218,1.04)]
        self.assertEqual(analyze_runs(self.data,400,.1)['recent'][0]['gas'],.04)
        self.data['gas'].append((160,1.2))
        self.assertIsNone(analyze_runs(self.data,400,.1)['recent'][0]['gas'])

    def test_water(self):
        self.data.update(hot_water=[(0,'off'),(130,'on'),(300,'off')],water=[(0,41),(290,54)])
        r = analyze_runs(self.data,400,.1)
        self.assertEqual((r['charges'],r['count'],r['last_charge']['final']),(1,0,54))

    def test_curves(self):
        s=dict(sim_c=36,delta_k=1,target_c=35)
        r=alternatives(s,[dict(seconds=110,over=5)]*3,45)
        self.assertEqual((r['cycle'],r['combined'],r['minus4']),(34,36,31))
        self.assertEqual(alternatives({},[],45),{})

    def test_fallback(self):
        cfg={'failsafe-start':'05:30','failsafe-stop':'23:30','failsafe-enabled':True,
             'normal-basepoint':-10,'normal-endpoint':31,'failsafe-timeout':300,
             'failsafe-minimum-feed':10,'failsafe-unknown-time-heat':True,'watervalues':True}
        runtime=dict(System=dict(FailSafe=True,Mqtt=False,CanErrors=0),
            Command=dict(FeedBaseSetpoint=-10,FeedCutOff=31,HotWaterSetpoint=55),
            HotWater=dict(Setpoint=40,Maximum=55))
        r=diagnostics(runtime,cfg,'02:00')
        self.assertEqual((r['status'],r['offline_heat'],r['water_bus']),('failsafe',False,40))
        cfg['failsafe-start']='23:30'
        self.assertTrue(diagnostics(runtime,cfg,'02:00')['offline_heat'])
