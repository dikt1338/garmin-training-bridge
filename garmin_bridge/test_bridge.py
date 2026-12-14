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
    def test_subjective_export_preserves_original_values_and_missing_fields(self):
        g=Mock()
        rows=[
            {'activityId':1,'duration':3600,'activityType':{'typeKey':'cycling'},
             'directWorkoutRpe':80,'directWorkoutFeel':0,'description':'Müde – Beine schwer\nZweite Zeile',
             'activityName':'Private','startLatitude':42,'comments':['Private']},
            {'activityId':2,'activityType':{'typeKey':'running'},
             'directWorkoutRpe':None,'directWorkoutFeel':None,'description':''},
            {'activityId':3,'duration':100,'activityType':{'typeKey':'walking'}},
            {'activityId':4,'directWorkoutRpe':10,'directWorkoutFeel':100,'description':None},
            {'activityId':5,'directWorkoutRpe':100,'directWorkoutFeel':25},
            {'activityId':6,'directWorkoutFeel':50},
            {'activityId':7,'directWorkoutFeel':75},
        ]
        g.get_activities_by_date.return_value=rows
        out=export_data(g,'2026-01-01','2026-01-02')
        self.assertEqual(out['schema_version'],1)
        self.assertEqual(out['errors'],{})
        self.assertEqual(out['activities'],[
            {k:v for k,v in row.items() if k not in ('activityName','startLatitude','comments')}
            for row in rows])
        self.assertEqual(rows[0]['activityName'],'Private')
        self.assertEqual([call[0] for call in g.method_calls],[
            'get_activities_by_date','get_training_status','get_weekly_training_status',
            'get_training_four_week_load_balance','get_hrv_data_range','get_max_metrics_range',
            'get_power_curve','get_power_zones','get_daily_body_battery_stats',
            'get_daily_heart_rate_stats','get_daily_last_weight'])
        g.get_activities_by_date.assert_called_once_with('2026-01-01','2026-01-02')

    def test_activity_rate_limit_stops_export(self):
        class GarminConnectTooManyRequestsError(Exception):
            pass
        g=Mock()
        g.get_activities_by_date.side_effect=GarminConnectTooManyRequestsError
        out=export_data(g,'2026-01-01','2026-01-02')
        self.assertEqual(out['errors']['activities'],'GarminConnectTooManyRequestsError')
        self.assertIn('remaining',out['errors'])
        self.assertNotIn('activities',out)
        self.assertEqual(len(g.method_calls),1)

    def test_form(self):
        self.assertEqual(parse_form('application/x-www-form-urlencoded',b'csrf=x&start=2026-01-01')['csrf'],'x')

if __name__=='__main__':unittest.main()
