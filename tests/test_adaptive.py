import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"custom_components"/"junkers_heating_manager"))
from adaptive import curve, label_history, consensus, match_local, forecasts, wind_groups
from learning import learn
from insights import analyze
from test_learning import rows, run


class AdaptiveTests(unittest.TestCase):
    def test_profile(self):
        parameters = [-10,31,10,0]+['off']*5
        data = [[(0,x)] for x in parameters]
        data[0].append((2000,-2))
        labeled = label_history(rows(), data)
        self.assertEqual(labeled[0]['curve'],[-10,31,10,0])
        self.assertEqual(run(labeled)['excluded'],7)
        self.assertIsNone(run(labeled)['recommendation'])
        self.assertIsNone(curve(parameters[:-1]+['on']))
        self.assertIsNone(curve([None]+parameters[1:]))

    def test_small_limit_jitter(self):
        r=rows()
        for x in r[::2]:
            x['observed']['limit'] = 49.5
        self.assertEqual(run(r)['windows'],3)
        r[3]['observed']['limit']=51
        self.assertIsNone(run(r)['delta'])

    def test_slow(self):
        r=rows()
        for i,x in enumerate(r):
            x['observed']['rooms']['a'][0] = 19 + i*.03
        self.assertEqual(run(r)['delta'],.5)
        self.assertEqual(run(r)['drivers']['a'],3)

    def test_missing(self):
        r=rows(temp=21,action='idle')
        for x in r:
            x['incomplete']=['b']
        self.assertEqual(run(r)['delta'],0)

    def test_local(self):
        self.assertEqual(match_local({'a':'d'},{'d':{'X'}},{'X':['id']}),{'a':['id']})
        self.assertFalse(match_local({'a':'d'},{'d':{'X'}},{'X':['id','alt']}))
        self.assertEqual(consensus([(19,21,'heating'),(19.2,21,'heating')])[0],19.1)
        self.assertIsNone(consensus([(19,21,'idle'),None]))
        self.assertIsNone(consensus([(19,21,'idle'),(19,22,'idle')]))

    def test_weather(self):
        data=[dict(sample_at=i*300,light='night',wind='west',west_rooms={'a':[20-i*.1,19]})
              for i in range(7)]
        self.assertEqual(wind_groups(data,['a'])['a']['west']['rate'],-1.2)
        data[2]['wind']='other'
        self.assertEqual(wind_groups(data,['a'])['a']['west']['n'],0)

    def test_forecast(self):
        t={'a':dict(warming=.3,warming_windows=3,peak_goal=22)}
        r=forecasts({'a':(20.8,22,'heating')},t,'a',20.5)
        self.assertEqual((r['a']['minutes'],r['a']['night']),(240,21.5))
        t['a']['warming_windows']=1
        self.assertIsNone(forecasts({'a':(20,22,'heating')},t,'a',20.5)['a']['night'])

    def test_meter_shadow(self):
        result=analyze([(0,'flame','on'),(1,'gas',10),(30,'gas',10.06),
                        (1200,'gas',10.20),(1240,'gas',10.54)],-86400,0,1800)
        self.assertEqual(result['gas_today'],.06)
        self.assertEqual(result['details']['anomalies']['simulated_m3'],.2)
        self.assertEqual(result['details']['anomalies']['rejected_m3'],.34)
