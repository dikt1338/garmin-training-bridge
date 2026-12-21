import unittest
from datetime import date
from unittest.mock import Mock
from calendar_bridge import calendar_export, validate_changes, preflight, apply_changes, JOURNAL
from bridge import validate_plan, workout_key

TODAY=date(2026,12,14)
DAY='2026-12-21'
NEW='2026-12-22'
WORKOUT={'name':'New','date':DAY,'steps':[{'kind':'interval','seconds':600,'watts':[150,170]}]}

def row(sid=11,wid=42,day=DAY,**kw):
    return {'workoutScheduleId':sid,'calendarDate':day,'workout':{'workoutId':wid,'workoutName':'Old'},**kw}

class Fake:
    def __init__(self):
        self.rows=[row()]
        self.writes=[]
    def get_scheduled_workouts_by_period(self,start,end):
        return [r for r in self.rows if start<=r['calendarDate']<=end]
    def get_scheduled_workout_by_id(self,sid):
        return next(r for r in self.rows if r['workoutScheduleId']==sid)
    def get_workout_by_id(self,wid):
        return {'estimatedDurationInSecs':600,'workoutSegments':[]}
    def reschedule_workout(self,sid,day):
        self.writes.append(('move',sid))
        self.get_scheduled_workout_by_id(sid)['calendarDate']=day
    def unschedule_workout(self,sid):
        self.writes.append(('remove',sid))
        self.rows=[r for r in self.rows if r['workoutScheduleId']!=sid]
    def upload_cycling_workout(self,payload):
        self.writes.append(('upload',43))
        return {'workoutId':43}
    def schedule_workout(self,wid,day):
        self.writes.append(('schedule',wid))
        self.rows.append(row(12,wid,day))

class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.g=Fake()
        self.l={'old':{'id':42,'state':'created','dates':{DAY:'scheduled'}}}
    def change(self,op,**kw):
        return validate_changes({'schema_version':2,'changes':[{'op':op,'schedule_id':11,'workout_id':42,'date':DAY,**kw}]},TODAY)
    def apply(self,c):
        return apply_changes(self.g,c,self.l,lambda:None,TODAY,builder=lambda w:w)
    def test_export_managed(self):
        self.g.rows.append(row(99,999,DAY,trainingPlanId=1))
        x=calendar_export(self.g,self.l,TODAY)['entries']
        self.assertTrue(x[0]['managed'])
        self.assertFalse(x[1]['managed'])
    def test_remove(self):
        self.assertEqual(self.apply(self.change('remove')), ['21.12.2026: „Old“ aus dem Trainingskalender entfernt.'])
        self.assertEqual(self.g.writes,[('remove',11)])
        self.assertEqual(self.l['old']['dates'],{})
    def test_move(self):
        self.assertEqual(self.apply(self.change('move',new_date=NEW)), ['„Old“ vom 21.12.2026 auf den 22.12.2026 verschoben.'])
        self.assertEqual(self.l['old']['dates'],{NEW:'scheduled'})
        self.assertEqual(self.g.writes,[('move',11)])
    def test_replace(self):
        self.assertEqual(self.apply(self.change('replace',workout=WORKOUT)), ['21.12.2026: „Old“ durch „New“ ersetzt.'])
        self.assertEqual(self.g.writes,[('upload',43),('schedule',43),('remove',11)])
        self.assertEqual(self.l['old']['dates'],{})
        self.assertEqual(self.g.rows[0]['workout']['workoutId'],43)
    def test_add(self):
        c=validate_changes({'schema_version':2,'changes':[{'op':'add','workout':WORKOUT}]},TODAY)
        self.assertEqual(self.apply(c), ['21.12.2026: „New“ zum Trainingskalender hinzugefügt.'])
        self.assertEqual(self.g.writes,[('upload',43),('schedule',43)])
    def test_protected(self):
        self.g.rows[0]['trainingPlanId']=1
        with self.assertRaises(ValueError):self.apply(self.change('remove'))
        self.assertFalse(self.g.writes)
    def test_stale(self):
        self.g.rows[0]['calendarDate']=NEW
        with self.assertRaises(ValueError):self.apply(self.change('remove'))
        self.assertFalse(self.g.writes)
    def test_past(self):
        with self.assertRaises(ValueError):
            validate_changes({'schema_version':2,'changes':[{'op':'add','workout':dict(WORKOUT,date=TODAY.isoformat())}]},TODAY)
    def test_duplicate(self):
        self.g.rows.append(row(12))
        with self.assertRaises(ValueError):self.apply(self.change('remove'))
        self.assertFalse(self.g.writes)
    def test_uncertain_replace_preserves_old(self):
        self.g.schedule_workout=Mock(side_effect=TimeoutError)
        c=self.change('replace',workout=WORKOUT)
        messages=self.apply(c)
        self.assertTrue(messages[0].startswith('Ersetzen: unklar'))
        self.assertEqual(self.g.writes,[('upload',43)])
        self.assertEqual(self.g.rows[0]['workoutScheduleId'],11)
        self.assertEqual(next(iter(self.l[JOURNAL].values()))['state'],'pending')
        with self.assertRaises(ValueError):self.apply(c)

if __name__=='__main__':unittest.main()
