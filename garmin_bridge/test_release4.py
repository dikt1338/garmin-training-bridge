import os
import json
import re
import threading
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch
from http.client import HTTPConnection
from urllib.parse import urlencode
from http.server import HTTPServer
import app
from bridge import import_plan, validate_plan
from release4 import compare, checkpoint, incremental_range, history_plan, ftp_export, previous_profile
from ui import change_card

DAY='2026-12-19'
def plan(wid=12,day=DAY,sport='cycling'):
    return {'date':day,'workout_id':wid,'schedule_id':wid+100,'name':'GA1','sport':sport,'duration_seconds':3600,'source':'garmin_calendar'}
def act(aid=1,day=DAY,**kwargs):
    return {'activityId':aid,'startTimeLocal':day+' 09:00:00','activityType':{'typeKey':'road_biking'},'duration':3500,**kwargs}

class Release4(unittest.TestCase):
    def test_compare_unique_candidate(self):
        r=compare([plan()],[act()])
        self.assertEqual(r['entries'][0]['match'],'date_sport_candidate')
        self.assertEqual(r['entries'][0]['duration_delta_seconds'],-100)
        self.assertEqual(r['unmatched_activity_ids'],[])
    def test_compare_ambiguity_and_explicit(self):
        p=[plan(12),plan(13)]
        r=compare(p,[act()])
        self.assertEqual([x['match'] for x in r['entries']],['ambiguous','ambiguous'])
        r=compare(p,[act(workoutId=12),act(2)])
        self.assertEqual([x['match'] for x in r['entries']],['garmin_id','date_sport_candidate'])
        self.assertEqual(r['entries'][1]['activity_id'],2)
    def test_no_wrong_id_or_sport(self):
        for a in [act(workoutId=99),act(activityType={'typeKey':'running'})]:
            self.assertEqual(compare([plan()],[a])['entries'][0]['match'],'unmatched')
    def test_linked_shift_and_no_duplicate(self):
        p=plan()
        r=compare([p],[act(day='2026-12-20',workoutScheduleId=112)])
        self.assertEqual(r['entries'][0]['match'],'garmin_id')
        r=compare([p],[act(workoutId=12),act(2,workoutId=12)])
        self.assertEqual(r['entries'][0]['match'],'ambiguous')
    def test_checkpoint_overlap_failure(self):
        state={}
        self.assertTrue(checkpoint(state,{'end':DAY,'activities':[],'errors':{}}))
        self.assertEqual(incremental_range(state,date(2026,12,21)),(DAY,'2026-12-21'))
        self.assertFalse(checkpoint(state,{'end':'2026-12-21','activities':[],'errors':{'remaining':'limit'}}))
        self.assertFalse(checkpoint(state,{'end':'2026-12-12','activities':[],'errors':{}}))
        self.assertEqual(state['last_export_end'],DAY)
        self.assertFalse(checkpoint(state,{'end':'2026-12-21','errors':{'activities':'failed'}}))
    def test_ftp_exact_cycling_endpoints(self):
        g=Mock();g.get_cycling_ftp.return_value={'functionalThresholdPower':280}
        g.get_functional_threshold_power_range.return_value=[{'date':DAY,'value':280}]
        out={'start':DAY,'end':DAY,'errors':{}}
        ftp_export(g,out)
        g.get_functional_threshold_power_range.assert_called_once_with(DAY,DAY,sport='CYCLING',aggregation='daily')
        self.assertEqual(out['ftp_history'],[{'date':DAY,'value':280}])
    def test_ftp_rate_limit(self):
        class GarminConnectTooManyRequestsError(Exception): pass
        g=Mock();g.get_cycling_ftp.side_effect=GarminConnectTooManyRequestsError
        out={'start':DAY,'end':DAY,'errors':{}}
        ftp_export(g,out)
        self.assertIn('remaining',out['errors'])
        g.get_functional_threshold_power_range.assert_not_called()
    def test_calendar_history(self):
        g=Mock();g.get_scheduled_workouts_by_period.return_value=[]
        ledger={'a':{'state':'created','id':12,'name':'GA','dates':{DAY:'scheduled'},'plan':{'steps':[{'seconds':600}]}}}
        rows,errors,coverage=history_plan(g,ledger,'2026-11-01',DAY)
        self.assertEqual(len(coverage),2);self.assertEqual(errors,{})
        self.assertEqual(rows[0]['source'],'bridge_ledger_unverified');self.assertEqual(rows[0]['duration_seconds'],600)
    def test_preview_live_profile(self):
        raw={'workoutName':'Alt','sportType':{'sportTypeKey':'cycling'},'workoutSegments':[{'workoutSteps':[{'endCondition':{'conditionTypeKey':'time'},'endConditionValue':600,'stepType':{'stepTypeKey':'interval'},'targetType':{'workoutTargetTypeKey':'power.zone'},'targetValueOne':150,'targetValueTwo':200}]}]}
        old=previous_profile(raw,DAY)
        self.assertEqual(old['steps'][0]['watts'],[150,200])
        new=dict(old,name='Neu',steps=[{'kind':'interval','seconds':1200,'watts':[200,250]}])
        html=change_card({'op':'replace','workout':new},'Alt → Neu',old)
        self.assertEqual(html.count('<svg'),2);self.assertIn('Gleiche Zeit- und Zielskala',html)
        raw['workoutSegments'][0]['workoutSteps'][0]['endCondition']['conditionTypeKey']='distance'
        self.assertIsNone(previous_profile(raw,DAY))
    def test_summary(self):
        w=validate_plan(app.example())[0]
        g=Mock();g.upload_cycling_workout.return_value={'workoutId':42}
        report={};ledger={}
        import_plan(g,[w,w],ledger,lambda:None,builder=lambda w:w,report=report)
        self.assertEqual(report,{'library':1,'skip':1})
        self.assertIn('plan',next(iter(ledger.values())))

class DownloadHTTP(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)
        self.env=patch.object(app.Handler,'trusted_proxy','127.0.0.1')
        self.env.start()
        self.state=patch.multiple(app,STATE=path/'state.json',LEDGER=path/'imports.json',TOKENS=path/'tokens',AUTH=path/'auth.json',client=Mock(profile_id=42))
        self.state.start()
        app.AUTH.write_text(json.dumps({'owner':'test-owner'}))
        app.downloads.clear()
        self.server=HTTPServer(('127.0.0.1',0),app.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        app.downloads.clear();self.state.stop();self.env.stop();self.temp.cleanup()
    def request(self,method,path,fields=None,user='test-owner'):
        c=HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        body=urlencode(fields) if fields else None
        headers={'Content-Type':'application/x-www-form-urlencoded'} if fields else {}
        if user is not None: headers['X-Remote-User-Id']=user
        c.request(method,path,body,headers)
        r=c.getresponse(); result=(r.status,dict(r.getheaders()),r.read());c.close();return result
    def test_mobile_export_get_attachment(self):
        with patch.object(app,'calendar_export',return_value={'entries':[],'errors':{}}):
            code,headers,body=self.request('POST','/calendar_export',{'csrf':app.CSRF})
        self.assertEqual(code,200);self.assertIn('text/html',headers['Content-Type'])
        self.assertNotIn('Content-Disposition',headers)
        self.assertIn(b'download="garmin-calendar-',body)
        self.assertIn(b'id="share-file"',body)
        path='/'+re.search(rb'href="(download/[^"]+)"',body).group(1).decode()
        code,headers,body=self.request('GET',path)
        self.assertEqual(code,200);self.assertEqual(headers['Content-Type'],'application/octet-stream')
        self.assertIn('attachment; filename="garmin-calendar-',headers['Content-Disposition'])
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertEqual(json.loads(body),{'schema_version':1,'planned_workouts':{'entries':[],'errors':{}}})
        self.assertEqual(self.request('GET',path)[2],body)
        token=path.split('/')[2];filename,data,_=app.downloads[token];app.downloads[token]=(filename,data,0)
        self.assertEqual(self.request('GET',path)[0],404)
    def test_examples_and_script(self):
        code,headers,body=self.request('GET','/example')
        self.assertEqual(headers['Content-Type'],'application/octet-stream')
        self.assertEqual(json.loads(body),app.example())
        self.assertIn(b'navigator.share',self.request('GET','/bridge.js')[2])
    def test_full_export_and_optional_incremental(self):
        today=date.today().isoformat()
        result={'schema_version':1,'start':DAY,'end':today,'activities':[],'errors':{}}
        with patch.object(app,'export_data',return_value=result.copy()) as exp, patch.object(app,'calendar_export',return_value={'entries':[],'errors':{}}), patch.object(app,'enrich_activity_ratings'), patch.object(app,'ftp_export'), patch.object(app,'history_plan',return_value=([],{},[])):
            self.assertEqual(self.request('POST','/export',{'csrf':app.CSRF,'start':DAY,'end':today})[0],200)
            self.assertEqual(json.loads(app.STATE.read_text())['last_export_end'],today)
            self.assertEqual(self.request('POST','/export',{'csrf':app.CSRF,'mode':'incremental'})[0],200)
            exp.assert_called_with(app.client,today,today)
    def test_wrong_csrf(self):
        self.assertEqual(self.request('POST','/calendar_export',{'csrf':'wrong'})[0],403)
        self.assertEqual(app.downloads,{})

    def test_owner_isolation_and_clickjacking(self):
        self.assertEqual(self.request('GET','/',user=None)[0],403)
        self.assertEqual(self.request('GET','/ledger',user='other-owner')[0],403)
        code,headers,_=self.request('GET','/')
        self.assertEqual(code,200)
        self.assertIn("frame-ancestors 'self'",headers['Content-Security-Policy'])
        self.assertEqual(headers['X-Frame-Options'],'SAMEORIGIN')

    def test_migration_claim_requires_confirmation(self):
        app.AUTH.unlink()
        self.assertEqual(self.request('GET','/ledger')[0],403)
        self.assertIn(b'Bridge zuordnen',self.request('GET','/')[2])
        self.assertEqual(self.request('POST','/claim',{'csrf':app.CSRF})[0],403)
        old=app.CSRF
        self.assertEqual(self.request('POST','/claim',{'csrf':old,'confirm':'yes'})[0],200)
        self.assertEqual(json.loads(app.AUTH.read_text())['owner'],'test-owner')
        self.assertNotEqual(app.CSRF,old)
        self.assertEqual(self.request('POST','/calendar_export',{'csrf':old})[0],403)

    def test_export_privacy_and_owner_download(self):
        with patch.object(app,'calendar_export',return_value={'entries':[{'workout_id':42,'userId':99,'userProfilePk':88}],'errors':{}}):
            code,_,body=self.request('POST','/calendar_export',{'csrf':app.CSRF})
        self.assertEqual(code,200)
        path='/'+re.search(rb'href="(download/[^"]+)"',body).group(1).decode()
        self.assertEqual(self.request('GET',path,user='other-owner')[0],403)
        result=json.loads(self.request('GET',path)[2])
        self.assertEqual(result['planned_workouts']['entries'],[{'workout_id':42}])

    def test_existing_account_migration_is_atomic(self):
        app.AUTH.unlink()
        app.TOKENS.mkdir()
        (app.TOKENS/'garmin_tokens.json').write_text('synthetic')
        previous=Mock(profile_id=123)
        import sys
        import types
        with patch.dict(sys.modules,{'garminconnect':types.SimpleNamespace(Garmin=Mock(return_value=previous))}):
            self.assertEqual(self.request('POST','/claim',{'csrf':app.CSRF,'confirm':'yes'})[0],200)
        previous.login.assert_called_once_with(str(app.TOKENS))
        self.assertIn('account',json.loads(app.AUTH.read_text()))
        self.assertIs(app.client,previous)

    def test_login_limit_and_mfa_cleanup(self):
        from security import RateLimit
        with patch.object(app,'login_limit',RateLimit(maximum=1)), patch.object(app,'client',None):
            app.login_limit.allow()
            self.assertEqual(self.request('POST','/login',{'csrf':app.CSRF,'email':'synthetic@example.invalid','password':'synthetic'})[0],429)
