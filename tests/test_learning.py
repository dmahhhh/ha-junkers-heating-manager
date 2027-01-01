import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from learning import point, learn


def rows(n=19, temp=20.4, action='heating'):
    result = []
    for i in range(n):
        r = dict(sample_at=300*i, outside_c=5, target_c=35, light='night')
        r['observed'] = point(r, {'a':(temp,21,action)}, {'a'}, 49)
        result.append(r)
    return result


def run(r):
    return learn(r, r[-1]['sample_at'], {'a'})


class LearningTest(unittest.TestCase):
    def test_wait(self):
        r = run(rows(18))
        self.assertEqual(r['windows'],2)
        self.assertIsNone(r['recommendation'])

    def test_raise(self):
        r = rows()
        for x in r:
            x['sim_c'] = 1
        self.assertEqual(run(r)['recommendation'],36)
        for x in r:
            x['observed']['limit'] = 35
        self.assertEqual(run(r)['recommendation'],35)

    def test_recover(self):
        r = rows()
        for i,x in enumerate(r):
            x['observed']['rooms']['a'][0] = 19 + i*.04
        self.assertEqual(run(r)['delta'],0)

    def test_lower(self):
        r = rows(temp=21,action='idle')
        self.assertEqual(run(r)['recommendation'],34.5)
        r[-1]['observed']['rooms']['a'][0] = 20.5
        self.assertEqual(run(r)['delta'],0)

    def test_breaks(self):
        for k,v in [('outside_c',10),('target_c',39),('observed',None)]:
            r = rows()
            r[10][k] = v
            self.assertIsNone(run(r)['recommendation'])
        r = rows()
        r[3]['observed']['rooms']['a'][1] = 22
        self.assertIsNone(run(r)['recommendation'])

    def test_history(self):
        r = rows()
        self.assertEqual(run(r[:9]+r[10:])['windows'],2)
        self.assertEqual(run(r+r)['windows'],3)
        self.assertEqual(learn(r,300000,{'a'})['windows'],0)
        self.assertEqual(run([{'sample_at':1}])['points'],0)

    def test_sun_and_invalid(self):
        for s in ({'light':'west','target_c':35},{'reason':'water'}):
            self.assertIsNone(point(s,{'a':(20,21,'heating')},{'a'},50))
        self.assertIsNone(point({'target_c':35},{'a':None},{'a'},50))

    def test_disagree(self):
        r = rows(25)
        for x in r[13:]:
            x['observed']['rooms']['a'] = [21,21,False]
        self.assertEqual(run(r)['delta'],0)
