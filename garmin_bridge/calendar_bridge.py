"""Future calendar changes for workouts imported by this bridge only."""
import hashlib
import json
from datetime import date, timedelta
from bridge import parse_date, validate_plan, workout_key, import_plan, build_workout

HORIZON = 90
JOURNAL = '__calendar_changes__'


def positive(value):
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal() and int(value) > 0:
        return int(value)
    return None


def sport_key(w,row=None):
    row=row or {}
    s=w.get('sportType') or row.get('sportType') or w.get('sportTypeKey') or row.get('sportTypeKey')
    if isinstance(s,dict): return s.get('sportTypeKey')
    if isinstance(s,str): return s
    segments=w.get('workoutSegments') or []
    if segments and isinstance(segments[0],dict):
        t=segments[0].get('sportType') or {}
        if isinstance(t,dict): return t.get('sportTypeKey')
    return None


def normalize(row):
    if not isinstance(row, dict):
        raise ValueError('Unbekannter Garmin-Kalendereintrag.')
    w = row.get('workout') or {}
    if not isinstance(w, dict):
        raise ValueError('Unbekannte Garmin-Workoutstruktur.')
    sid = positive(row.get('workoutScheduleId') or row.get('scheduledWorkoutId') or row.get('scheduleId'))
    wid = positive(w.get('workoutId') or row.get('workoutId'))
    day = row.get('calendarDate') or row.get('date')
    parse_date(day)
    protected = any(row.get(k) or w.get(k) for k in
                    ('trainingPlanId','fbtAdaptivePlanId','adaptiveTrainingPlanId','tpType','trainingPlanType'))
    return {'schedule_id':sid,'workout_id':wid,'date':day,
            'name':w.get('workoutName') or row.get('workoutName') or row.get('title') or 'Workout',
            'protected':bool(protected),'sport':sport_key(w,row),
            'duration_seconds':w.get('estimatedDurationInSecs') or row.get('estimatedDurationInSecs'),
            'steps':w.get('workoutSegments')}


def read_calendar(client, start, end):
    rows = client.get_scheduled_workouts_by_period(start, end)
    if not isinstance(rows, list):
        raise ValueError('Unbekanntes Garmin-Kalenderformat.')
    result = []
    for row in rows:
        item = normalize(row)
        if start <= item['date'] <= end:
            result.append(item)
    return sorted(result, key=lambda x:(x['date'],x['schedule_id'] or 0))


def owner_entry(ledger, wid, day):
    if wid is None:
        return None
    entries = [(key,e) for key,e in ledger.items() if key != JOURNAL and
               isinstance(e,dict) and e.get('state')=='created' and
               positive(e.get('id'))==wid and e.get('dates',{}).get(day)=='scheduled']
    return entries[0] if len(entries)==1 else None


def calendar_export(client, ledger, today=None, days=HORIZON):
    today = today or date.today()
    start, end = today.isoformat(), (today+timedelta(days=days)).isoformat()
    rows = read_calendar(client,start,end)
    errors = {}
    details = {}
    limited=False
    for item in rows:
        item['managed'] = bool(item['schedule_id'] and not item['protected'] and
            item['date'] > start and owner_entry(ledger,item['workout_id'],item['date']) and
            sum(x['workout_id']==item['workout_id'] and x['date']==item['date'] for x in rows)==1)
        wid=item['workout_id']
        if wid and (not item['steps'] or not item['sport'] or not item['duration_seconds']):
            if wid not in details and not limited:
                try:
                    w=client.get_workout_by_id(wid)
                    if not isinstance(w,dict): raise ValueError('Unbekanntes Workoutformat.')
                    details[wid]=w
                except Exception as exc:
                    errors[str(wid)]=type(exc).__name__
                    details[wid]={}
                    limited='TooManyRequests' in type(exc).__name__
            w=details.get(wid,{})
            item['sport']=item['sport'] or sport_key(w)
            item['duration_seconds']=item['duration_seconds'] or w.get('estimatedDurationInSecs')
            item['steps']=item['steps'] or w.get('workoutSegments')
        if not item['steps']:
            item['steps']=None
            item['details_available']=False
        else:
            item['details_available']=True
    if limited: errors['remaining']='Rate limit; nicht alle Workoutdetails verfügbar.'
    return {'start':start,'end':end,'entries':rows,'errors':errors}


def validate_changes(data, today=None):
    today = today or date.today()
    if not isinstance(data,dict) or type(data.get('schema_version')) is not int or data['schema_version']!=2:
        raise ValueError('schema_version: 2 erforderlich.')
    rows=data.get('changes')
    if not isinstance(rows,list) or not 1<=len(rows)<=60:
        raise ValueError('1 bis 60 Änderungen erforderlich.')
    def future(day):
        if not today < parse_date(day) <= today+timedelta(days=HORIZON):
            raise ValueError('Nur zukünftige Termine innerhalb von 90 Tagen.')
        return day
    result,seen=[],set()
    for row in rows:
        if not isinstance(row,dict) or row.get('op') not in ('add','remove','move','replace'):
            raise ValueError('Unbekannte Änderungsart.')
        op=row['op']
        allowed={'op'} | ({'schedule_id','workout_id','date'} if op!='add' else set())
        allowed |= {'new_date'} if op=='move' else {'workout'} if op in ('add','replace') else set()
        if set(row)!=allowed:
            raise ValueError('Fehlende oder unbekannte Änderungsfelder.')
        out={'op':op}
        if op!='add':
            for key in ('schedule_id','workout_id'):
                if type(row[key]) is not int or positive(row[key]) is None:
                    raise ValueError('Kalender- und Workout-ID müssen positive ganze Zahlen sein.')
                out[key]=row[key]
            if out['schedule_id'] in seen:
                raise ValueError('Ein Kalendereintrag darf nur einmal geändert werden.')
            seen.add(out['schedule_id'])
            out['date']=future(row['date'])
        if op=='move':
            out['new_date']=future(row['new_date'])
            if out['new_date']==out['date']:
                raise ValueError('Neues Datum entspricht bisherigem Datum.')
        if op in ('add','replace'):
            w=validate_plan({'schema_version':1,'workouts':[row['workout']]})[0]
            future(w['date'])
            if op=='replace' and w['date']!=out['date']:
                raise ValueError('Ersatz muss am bisherigen Datum liegen; separat verschieben.')
            out['workout']=w
        result.append(out)
    return result


def same(item, change):
    return all(item[k]==change[k] for k in ('schedule_id','workout_id','date'))


def preflight(client, changes, ledger, today=None):
    today=today or date.today()
    if any(v.get('state')=='pending' for v in ledger.get(JOURNAL,{}).values()):
        raise ValueError('Unklarer früherer Schreibvorgang. Garmin und Importprotokoll prüfen.')
    rows=read_calendar(client,(today+timedelta(days=1)).isoformat(),(today+timedelta(days=HORIZON)).isoformat())
    labels=[]
    new_keys=set()
    for c in changes:
        op=c['op']
        if op!='add':
            found=[x for x in rows if same(x,c)]
            if len(found)!=1 or found[0]['protected'] or not owner_entry(ledger,c['workout_id'],c['date']):
                raise ValueError('Termin verändert, nicht vorhanden oder nicht von der Bridge verwaltet.')
            if sum(x['workout_id']==c['workout_id'] and x['date']==c['date'] for x in rows)!=1:
                raise ValueError('Mehrdeutige Kalenderzuordnung.')
            detail=normalize(client.get_scheduled_workout_by_id(c['schedule_id']))
            if not same(detail,c) or detail['protected']:
                raise ValueError('Garmin-Einzelprüfung widerspricht Kalender.')
            label=f"{c['date']} · {found[0]['name']} · ID {c['schedule_id']}"
        if op=='move':
            if any(x['workout_id']==c['workout_id'] and x['date']==c['new_date'] for x in rows):
                raise ValueError('Workout ist am neuen Datum bereits vorhanden.')
            label+=f" → {c['new_date']}"
        if op in ('add','replace'):
            w=c['workout']
            key=workout_key(w)
            pair=(key,w['date'])
            if pair in new_keys:
                raise ValueError('Doppeltes neues Workout am selben Datum.')
            new_keys.add(pair)
            old=ledger.get(key)
            if old and (old.get('state')!='created' or old.get('dates',{}).get(w['date']) or
                        any(x['workout_id']==old.get('id') and x['date']==w['date'] for x in rows)):
                raise ValueError('Workoutinhalt am Datum bereits vorhanden oder Import unklar. Eindeutigen neuen Namen verwenden.')
            new=f"{w['date']} · {w['name']} · {sum(s['seconds'] for s in w['steps'])//60} min"
            label=(label+' → '+new) if op=='replace' else new
        labels.append(label)
    return labels


def change_message(c, previous_name):
    """Human-readable success; internal operation names stay in the journal."""
    op=c['op']
    day=date.fromisoformat(c['workout']['date'] if op=='add' else c['date']).strftime('%d.%m.%Y')
    if op=='add':
        return f"{day}: „{c['workout']['name']}“ zum Trainingskalender hinzugefügt."
    if op=='replace':
        return f"{day}: „{previous_name}“ durch „{c['workout']['name']}“ ersetzt."
    if op=='move':
        new_day=date.fromisoformat(c['new_date']).strftime('%d.%m.%Y')
        return f"„{previous_name}“ vom {day} auf den {new_day} verschoben."
    return f"{day}: „{previous_name}“ aus dem Trainingskalender entfernt."


def apply_changes(client, changes, ledger, save, today=None, builder=build_workout, report=None):
    """Stop at first uncertain remote write; no automatic retry or rollback."""
    today=today or date.today()
    # Revalidate dates and the live calendar immediately before any write.
    changes=validate_changes({'schema_version':2,'changes':changes},today)
    preflight(client,changes,ledger,today)
    journal=ledger.setdefault(JOURNAL,{})
    result=[]
    for c in changes:
        op=c['op']
        previous_name=None
        key=hashlib.sha256(json.dumps(c,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        record={'state':'pending','change':c}
        journal[key]=record
        save()
        try:
            if op in ('add','replace'):
                w=c['workout']
                import_plan(client,[w],ledger,save,builder=builder)
                e=ledger.get(workout_key(w),{})
                if e.get('dates',{}).get(w['date'])!='scheduled':
                    raise RuntimeError('Neues Workout nicht sicher eingeplant.')
                record['new_workout_id']=e['id']
                save()
                matches=[x for x in read_calendar(client,w['date'],w['date']) if
                         x['workout_id']==e['id'] and x['date']==w['date'] and x['schedule_id'] and not x['protected']]
                if len(matches)!=1:
                    raise RuntimeError('Neuer Termin nicht eindeutig bestätigt.')
                record['new_schedule_id']=matches[0]['schedule_id']
                save()
            if op!='add':
                # Validate again after creating replacement, before touching the old entry.
                d=normalize(client.get_scheduled_workout_by_id(c['schedule_id']))
                owned=owner_entry(ledger,c['workout_id'],c['date'])
                if not same(d,c) or d['protected'] or not owned:
                    raise RuntimeError('Alter Termin inzwischen verändert.')
                _,e=owned
                previous_name=d['name']
                if op=='move':
                    client.reschedule_workout(c['schedule_id'],c['new_date'])
                    moved=normalize(client.get_scheduled_workout_by_id(c['schedule_id']))
                    if moved['date']!=c['new_date'] or moved['workout_id']!=c['workout_id'] or moved['schedule_id']!=c['schedule_id']:
                        raise RuntimeError('Verschiebung nicht bestätigt.')
                    e['dates'][c['new_date']]='scheduled'
                else:
                    client.unschedule_workout(c['schedule_id'])
                    if any(x['schedule_id']==c['schedule_id'] for x in read_calendar(client,c['date'],c['date'])):
                        raise RuntimeError('Alter Termin weiterhin vorhanden.')
                e['dates'].pop(c['date'],None)
            record['state']='done'
            save()
            result.append(change_message(c,previous_name))
            if report is not None: report[op]=report.get(op,0)+1
        except Exception as exc:
            record['error']=type(exc).__name__
            save()
            action={'add':'Hinzufügen','replace':'Ersetzen','move':'Verschieben','remove':'Entfernen'}[op]
            if report is not None: report['failed']=report.get('failed',0)+1
            result.append(f"{action}: unklar ({type(exc).__name__}). Abbruch; Garmin und Importprotokoll prüfen. Keine automatische Wiederholung.")
            break
    return result
