import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"custom_components"/"junkers_heating_manager"))
from trial import trial, summary


class TrialTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.profile = [-5,30,10,0]
        self.rooms = dict(a=(20,21,'heating'), b=(19.8,20,'idle'),
                          c=(20,20,'idle'), d=(5,6,'idle'), e=(18,19,'idle'))
        self.sample = dict(target_c=40,feed_c=39,curve=self.profile,light='night')

    def step(self, t, shift=1, enabled=True, maximum=50):
        current = trial(dict(self.sample,sample_at=t), self.rooms,
                        {'c':dict(idle=-.6,idle_windows=3)},
                        dict(state='ready', delta=shift,recommendation=40+shift),
                        self.rows,maximum,'e',enabled)
        self.rows.append({'trial':current})
        return current

    def test_limit(self):
        self.assertEqual([self.step(t,3)['offset'] for t in (0,300,600,900,1200)],
                         [.5,.5,.5,1,1])
        self.assertEqual(self.step(1500,maximum=40)['limited'],40)

    def test_group(self):
        self.assertEqual(self.step(0)['extra'],['b','c'])
        self.assertEqual(self.step(300)['grouped'],3)
        self.rooms['b'] = (19.8,20,'heating')
        self.assertEqual(self.step(600)['extra'],['c'])
        self.assertEqual(self.step(900)['extra'],[])
        r=summary(self.rows,900,self.profile)
        self.assertEqual((r['phases'],r['hits'],r['checked']),(1,1,2))
        self.assertEqual(self.step(1200)['extra'],[])
        self.step(1500)
        self.assertEqual(self.step(1800)['extra'],['c'])

    def test_pause(self):
        self.assertEqual(self.step(0,enabled=False)['status'],'observe')
        self.sample.pop('target_c')
        self.sample['reason']='water'
        self.assertNotIn('limited',self.step(300))
        self.assertEqual(summary(self.rows,300,self.profile)['samples'],0)

    def test_missing_and_comfort(self):
        self.assertEqual(self.step(0,-1)['offset'],0)
        self.rooms['a']=(21,21,'heating')
        self.sample['incomplete']=['x']
        self.assertEqual(self.step(300,-1)['offset'],0)
        self.assertEqual(self.rows[-1]['trial']['extra'],[])
        self.sample['incomplete']=[]
        self.assertEqual(self.step(600,-1)['offset'],-.5)

    def test_no_boost_above_goal(self):
        self.rooms['b']=(20.1,20,'idle')
        self.assertEqual(self.step(0)['extra'],['c'])
        self.sample['light']='west'
        self.assertEqual(self.step(300)['extra'],[])

    def test_gap(self):
        self.step(0)
        self.step(300)
        self.assertEqual(self.step(1200)['offset'],.5)
        self.assertEqual(summary(self.rows,1200,self.profile)['checked'],0)

    def test_profile_and_rolling_horizon(self):
        for t in (0,300,600,900):
            self.step(t)
        self.sample['curve']=[-2,31,10,0]
        self.assertEqual(self.step(1200)['offset'],.5)
        self.assertEqual(summary(self.rows,1200,self.sample['curve'])['samples'],1)
        self.assertEqual(summary(self.rows,48*3600+901,self.profile)['samples'],0)

    def test_training(self):
        r=trial(dict(self.sample,sample_at=0),self.rooms,{},dict(state='collecting'),[],50,'e')
        self.assertEqual(r['status'],'training')
        self.assertNotIn('limited',r)
        self.assertEqual(r['grouped'],2)

    def test_duplicate_slot(self):
        self.step(100)
        self.step(110)
        self.assertEqual(summary(self.rows,120,self.profile)['samples'],1)
