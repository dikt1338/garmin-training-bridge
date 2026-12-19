import unittest
import re
from pathlib import Path
from unittest.mock import Mock
from datetime import date
from app import example, example_run, page
from bridge import validate_plan, build_workout, import_plan, workout_key
from calendar_bridge import calendar_export, validate_changes
from ui import workout_card, target

class MultiSport(unittest.TestCase):
    def test_run_payload(self):
        w=validate_plan(example_run())[0]
        self.assertEqual(w['sport'],'running')
        p=build_workout(w).to_dict()
        self.assertEqual(p['sportType']['sportTypeKey'],'running')
        s=p['workoutSegments'][0]['workoutSteps'][1]
        self.assertEqual(s['targetType']['workoutTargetTypeKey'],'heart.rate.zone')
        self.assertEqual(s['zoneNumber'],2)
    def test_legacy_key(self):
        p=example()
        a=validate_plan(p)[0]
        p['workouts'][0]['sport']='cycling'
        b=validate_plan(p)[0]
        self.assertEqual(a,b)
        self.assertEqual(workout_key(a),workout_key(b))
        self.assertEqual(build_workout(a).to_dict()['sportType']['sportTypeKey'],'cycling')
    def test_pace(self):
        p=example_run()
        s=p['workouts'][0]['steps'][1]
        del s['hr_zone']
        s['pace']=[300,360]
        w=validate_plan(p)[0]
        s=build_workout(w).to_dict()['workoutSegments'][0]['workoutSteps'][1]
        self.assertAlmostEqual(s['targetValueOne'],1000/360)
        self.assertAlmostEqual(s['targetValueTwo'],1000/300)
        self.assertEqual(s['targetType']['workoutTargetTypeKey'],'pace.zone')
    def test_bpm(self):
        p=example_run()
        s=p['workouts'][0]['steps'][1]
        del s['hr_zone']
        s['heart_rate']=[130,145]
        w=validate_plan(p)[0]
        s=build_workout(w).to_dict()['workoutSegments'][0]['workoutSteps'][1]
        self.assertEqual(s['targetValueOne'],130)
        self.assertEqual(s['targetValueTwo'],145)
    def test_conflict(self):
        p=example_run()
        p['workouts'][0]['steps'][1]['watts']=[100,120]
        with self.assertRaises(ValueError):validate_plan(p)
    def test_run_import(self):
        g=Mock();g.upload_running_workout.return_value={'workoutId':55}
        w=validate_plan(example_run())[0];w['date']='2026-12-16'
        l={}
        import_plan(g,[w],l,lambda:None)
        g.upload_running_workout.assert_called_once()
        g.upload_cycling_workout.assert_not_called()
        g.schedule_workout.assert_called_once_with(55,'2026-12-16')
    def test_foreign_export(self):
        g=Mock()
        g.get_scheduled_workouts_by_period.return_value=[{'workoutScheduleId':15,'calendarDate':'2026-12-16','trainingPlanId':2,'workout':{'workoutId':99,'workoutName':'Coach'}}]
        g.get_workout_by_id.return_value={'sportType':{'sportTypeKey':'running'},'estimatedDurationInSecs':2700,'workoutSegments':[{'workoutSteps':[{'stepOrder':1}]}]}
        r=calendar_export(g,{},date(2026,12,14))['entries'][0]
        self.assertFalse(r['managed'])
        self.assertTrue(r['protected'])
        self.assertTrue(r['details_available'])
        self.assertEqual(r['sport'],'running')
        self.assertEqual(r['duration_seconds'],2700)
    def test_run_change_revalidation(self):
        w=example_run()['workouts'][0];w['date']='2026-12-16'
        d={'schema_version':2,'changes':[{'op':'add','workout':w}]}
        n=validate_changes(d,date(2026,12,14))
        self.assertEqual(n,validate_changes({'schema_version':2,'changes':n},date(2026,12,14)))
    def test_preview(self):
        w=validate_plan(example_run())[0];w['name']='<script>'
        html=workout_card(w)
        self.assertIn('HF-Zone 2',html)
        self.assertIn('45 min',html)
        self.assertIn('<svg',html)
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)
        app_dir=Path(__file__).parent
        version=re.search(r"(?m)^version: '([^']+)'$", (app_dir/'config.yaml').read_text()).group(1)
        self.assertIn('Home Assistant · '+version,page())
        self.assertIn('io.hass.version=\"'+version+'\"', (app_dir/'Dockerfile').read_text())

if __name__=='__main__':unittest.main()
