import unittest
from unittest.mock import Mock
from bridge import validate_plan, import_plan, workout_key, export_data
from app import example, parse_form

class Tests(unittest.TestCase):
    def test_validate(self):
        w=validate_plan(example())[0]
        self.assertEqual(sum(s['seconds'] for s in w['steps']),600)
        self.assertIsNone(w['date'])
    def test_invalid(self):
        p=example();p['workouts'][0]['steps'][0]['watts']=[200,100]
        with self.assertRaises(ValueError):validate_plan(p)
    def test_dedup(self):
        w=validate_plan(example())[0];w['date']='2026-12-19'
        g=Mock();g.upload_cycling_workout.return_value={'workoutId':42}
        l={};save=Mock()
        for _ in range(2):import_plan(g,[w],l,save,builder=lambda x:x)
        self.assertEqual(g.upload_cycling_workout.call_count,1)
        self.assertEqual(g.schedule_workout.call_count,1)
        self.assertEqual(l[workout_key(w)]['dates'][w['date']],'scheduled')
    def test_uncertain_upload(self):
        w=validate_plan(example())[0];g=Mock();g.upload_cycling_workout.side_effect=TimeoutError
        l={}
        for _ in range(2):import_plan(g,[w],l,lambda:None,builder=lambda x:x)
        self.assertEqual(g.upload_cycling_workout.call_count,1)
    def test_uncertain_schedule(self):
        w=validate_plan(example())[0];w['date']='2026-12-19';g=Mock()
        g.upload_cycling_workout.return_value={'workoutId':42};g.schedule_workout.side_effect=TimeoutError
        l={}
        for _ in range(2):import_plan(g,[w],l,lambda:None,builder=lambda x:x)
        self.assertEqual(g.schedule_workout.call_count,1)
    def test_export(self):
        g=Mock();g.get_activities_by_date.return_value=[{'duration':100,'startLatitude':42,'activityName':'Private'}]
        g.get_hrv_data_range.side_effect=RuntimeError
        out=export_data(g,'2026-01-01','2026-01-02')
        self.assertEqual(out['activities'],[{'duration':100}]);self.assertIn('hrv',out['errors'])
    def test_form(self):
        self.assertEqual(parse_form('application/x-www-form-urlencoded',b'csrf=x&start=2026-01-01')['csrf'],'x')

if __name__=='__main__':unittest.main()
