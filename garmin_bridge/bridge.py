"""Pure validation, Garmin adapter and export. No credentials in exports."""
import hashlib
import json
import time
from datetime import date


def parse_date(s):
    if not isinstance(s, str) or date.fromisoformat(s).isoformat() != s:
        raise ValueError('Datum muss YYYY-MM-DD sein.')
    return date.fromisoformat(s)


def integer(v, lo, hi, label):
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError(f'{label}: ganze Zahl zwischen {lo} und {hi} erforderlich.')
    return v


def validate_plan(data):
    if not isinstance(data, dict) or type(data.get('schema_version')) is not int or data['schema_version'] != 1:
        raise ValueError('schema_version: 1 erforderlich.')
    items = data.get('workouts')
    if not isinstance(items, list) or not 1 <= len(items) <= 60:
        raise ValueError('1 bis 60 Workouts erforderlich.')
    result = []
    for i, w in enumerate(items, 1):
        if not isinstance(w, dict):
            raise ValueError(f'Workout {i} ist kein Objekt.')
        name = w.get('name')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError(f'Workout {i}: Name (1–60 Zeichen) erforderlich.')
        sport = w.get('sport','cycling')
        if sport not in ('cycling','running'):
            raise ValueError('Sportart: cycling oder running erforderlich.')
        day = w.get('date')
        if day is not None:
            parse_date(day)
        desc = w.get('description', '')
        if not isinstance(desc, str) or len(desc) > 500:
            raise ValueError(f'Workout {i}: Beschreibung maximal 500 Zeichen.')
        steps = w.get('steps')
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ValueError(f'Workout {i}: 1–100 Schritte erforderlich.')
        normalized = []
        for s in steps:
            if not isinstance(s, dict):
                raise ValueError('Schritt muss ein Objekt sein.')
            if set(s) - {'seconds','watts','kind','heart_rate','hr_zone','pace'}:
                raise ValueError('Unbekannte Schrittfelder.')
            seconds = integer(s.get('seconds'), 1, 43200, 'Dauer in Sekunden')
            kind = s.get('kind', 'interval')
            if kind not in ('warmup','interval','recovery','cooldown'):
                raise ValueError('Unbekannte Schrittart.')
            watts = s.get('watts')
            if watts is not None:
                if not isinstance(watts, list) or len(watts) != 2:
                    raise ValueError('watts muss [Minimum, Maximum] oder null sein.')
                low, high = (integer(x, 0, 2000, 'Watt') for x in watts)
                if low > high:
                    raise ValueError('Wattbereich ist vertauscht.')
            targets = [k for k in ('watts','heart_rate','hr_zone','pace') if s.get(k) is not None]
            if len(targets)>1:
                raise ValueError('Pro Schritt nur ein Zieltyp.')
            step={'seconds':seconds,'watts':watts,'kind':kind}
            for field,lo,hi in (('heart_rate',30,250),('pace',120,1800)):
                value=s.get(field)
                if value is not None:
                    if not isinstance(value,list) or len(value)!=2:
                        raise ValueError(field+': [Minimum, Maximum] erforderlich.')
                    a,b=(integer(x,lo,hi,field) for x in value)
                    if a>b:
                        raise ValueError(field+': Bereich vertauscht.')
                    step[field]=[a,b]
            if s.get('hr_zone') is not None:
                step['hr_zone']=integer(s['hr_zone'],1,5,'HF-Zone')
            normalized.append(step)
        if sum(s['seconds'] for s in normalized) > 43200:
            raise ValueError('Workout maximal 12 Stunden.')
        item={'name':name.strip(), 'date':day, 'description':desc, 'steps':normalized}
        if sport!='cycling': item['sport']=sport
        result.append(item)
    return result


def workout_key(w):
    content = {k:v for k,v in w.items() if k != 'date'}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_workout(w):
    from garminconnect.workout import (CyclingWorkout, RunningWorkout, WorkoutSegment, CustomPowerTarget,
        CustomHeartRateTarget, HeartRateZoneTarget, PaceTarget, create_targeted_interval_step)
    steps = []
    # Use the library's verified time-based helpers. Set step type for Garmin UI.
    types = {'warmup': (1,'warmup'), 'interval':(3,'interval'),
             'recovery':(4,'recovery'), 'cooldown':(2,'cooldown')}
    for i, s in enumerate(w['steps'], 1):
        target=None
        if s.get('watts') is not None:
            target=CustomPowerTarget(lower_limit=s['watts'][0],upper_limit=s['watts'][1])
        elif s.get('heart_rate') is not None:
            target=CustomHeartRateTarget(lower_limit=s['heart_rate'][0],upper_limit=s['heart_rate'][1])
        elif s.get('hr_zone') is not None:
            target=HeartRateZoneTarget(zone_number=s['hr_zone'])
        elif s.get('pace') is not None:
            fast,slow=s['pace']
            target=PaceTarget(lower_limit=1000/slow,upper_limit=1000/fast)
        step=create_targeted_interval_step(duration_seconds=s['seconds'],step_order=i,target=target)
        if s['kind'] != 'interval':
            sid, key = types[s['kind']]
            step.stepType = {'stepTypeId':sid,'stepTypeKey':key,'displayOrder':sid}
        steps.append(step)
    sport=w.get('sport','cycling')
    model=RunningWorkout if sport=='running' else CyclingWorkout
    return model(workoutName=w['name'], description=w['description'],
        estimatedDurationInSecs=sum(s['seconds'] for s in w['steps']),
        workoutSegments=[WorkoutSegment(segmentOrder=1,
            sportType={'sportTypeId':1 if sport=='running' else 2,'sportTypeKey':sport},workoutSteps=steps)])


def import_plan(client, items, ledger, save, builder=build_workout, report=None):
    """Record before/after writes; never retry uncertain remote writes automatically."""
    results = []
    def record(kind,message):
        results.append(message)
        if report is not None: report[kind]=report.get(kind,0)+1
    for w in items:
        key = workout_key(w)
        day_label = date.fromisoformat(w['date']).strftime('%d.%m.%Y') if w['date'] else None
        label = f"{day_label}: „{w['name']}“" if day_label else f"„{w['name']}“"
        entry = ledger.get(key)
        already_exists = entry is not None
        if entry is None:
            try:
                payload = builder(w)
            except Exception as exc:
                record('failed',f'{label}: Vorbereitung fehlgeschlagen ({type(exc).__name__}).')
                break
            entry = {'name':w['name'],'state':'pending','dates':{},'plan':{k:v for k,v in w.items() if k!='date'}}
            ledger[key] = entry
            save()
            try:
                response = (client.upload_running_workout(payload) if w.get('sport')=='running'
                            else client.upload_cycling_workout(payload))
                entry['id'] = int(response['workoutId'])
                entry['state'] = 'created'
                save()
            except Exception as exc:
                record('failed',f'{label}: Upload unklar ({type(exc).__name__}). Garmin prüfen; kein automatischer Wiederholungsversuch.')
                break
        if entry['state'] != 'created':
            record('failed',f'{label}: früherer Upload unklar; in Garmin prüfen.')
            break
        if 'plan' not in entry:
            entry['plan']={k:v for k,v in w.items() if k!='date'}
            save()
        day = w['date']
        if day is None:
            record("skip" if already_exists else "library", f"{label} ist bereits in der Trainingsbibliothek vorhanden." if already_exists else f"{label} wurde in der Trainingsbibliothek gespeichert.")
            continue
        state = entry['dates'].get(day)
        if state == 'scheduled':
            record('skip',f'{label} ist bereits im Trainingskalender vorhanden. Keine Änderung.')
            continue
        if state == 'pending':
            record('failed',f'{label}: frühere Terminierung unklar; Garmin prüfen.')
            break
        entry['dates'][day] = 'pending'
        save()
        try:
            client.schedule_workout(entry['id'], day)
            entry['dates'][day] = 'scheduled'
            save()
            record('add',f'{label} zum Trainingskalender hinzugefügt.')
        except Exception as exc:
            record('failed',f'{label}: Terminierung unklar ({type(exc).__name__}); Garmin prüfen.')
            break
    return results


# Restrict activity exports to training metrics and personal activity notes, not GPS/routes or activity names.
ACTIVITY_FIELDS = ('activityId','workoutId','workoutScheduleId','scheduledWorkoutId','startTimeLocal','activityType','duration','movingDuration',
    'distance','elevationGain','averageHR','maxHR','averagePower','maxPower','normPower',
    'averageBikingCadenceInRevPerMinute','averageRunningCadenceInStepsPerMinute','maxRunningCadenceInStepsPerMinute','averageStrideLength','averageSpeed','maxSpeed','calories',
    'aerobicTrainingEffect','anaerobicTrainingEffect','activityTrainingLoad',
    'trainingStressScore','intensityFactor','vO2MaxValue','avgPower','normalizedPower',
    'directWorkoutRpe','directWorkoutFeel','description')


def export_data(client, start, end):
    a,b = parse_date(start),parse_date(end)
    if not 0 <= (b-a).days <= 183 or b > date.today():
        raise ValueError('Zeitraum: maximal 184 Tage, Ende nicht in der Zukunft.')
    out = {'schema_version':1,'start':start,'end':end,'units_note':'Garmin API Originaleinheiten; Distanz m, Dauer s, Leistung W.', 'errors':{}}
    calls = {'activities':('get_activities_by_date',(start,end)),
        'training_status':('get_training_status',(end,)),
        'training_load_history':('get_weekly_training_status',(start,end)),
        'training_load_focus':('get_training_four_week_load_balance',(end,)),
        'hrv':('get_hrv_data_range',(start,end)),
        'vo2max':('get_max_metrics_range',(start,end)),
        'power_curve':('get_power_curve',(start,end)),
        'power_zones':('get_power_zones',()),
        'body_battery':('get_daily_body_battery_stats',(start,end)),
        'resting_hr':('get_daily_heart_rate_stats',(start,end)),
        'weight':('get_daily_last_weight',(start,end))}
    for label,(method,args) in calls.items():
        try:
            value = getattr(client,method)(*args)
            if label == 'activities':
                if not isinstance(value,list):
                    raise TypeError('Unexpected activity list')
                value = [{k:v for k,v in row.items() if k in ACTIVITY_FIELDS} for row in value]
            out[label] = value
        except Exception as exc:
            out['errors'][label] = type(exc).__name__
            if 'TooManyRequests' in type(exc).__name__:
                out['errors']['remaining'] = 'Rate limit; Export vorzeitig beendet.'
                break
    return out


# Only ratings are cached, in memory, for the current Garmin login.
RATING_FIELDS = ('directWorkoutRpe', 'directWorkoutFeel')
RATING_REQUEST_LIMIT = 20
RATING_CACHE_LIMIT = 1000


def enrich_activity_ratings(client, out, cache, clock=time.monotonic):
    """Fill missing ratings from activity summaries after all normal export calls."""
    errors = out['errors']
    calendar_errors = out.get('planned_workouts', {}).get('errors', {})
    if ('remaining' in errors or 'remaining' in calendar_errors
            or 'TooManyRequests' in str(errors.get('planned_workouts', ''))):
        return
    requested = deferred = failed = 0
    limited = False
    # Prefer newest activities; preserve the order of the actual export.
    rows = sorted(out.get('activities', []),
                  key=lambda row: row.get('startTimeLocal') or '', reverse=True)
    for row in rows:
        missing = [k for k in RATING_FIELDS if row.get(k) is None]
        aid = row.get('activityId')
        if not missing or type(aid) is not int or aid <= 0:
            continue
        now = clock()
        entry = cache.get(aid)
        if entry and entry[0] > now:
            values = entry[1]
        elif limited or requested >= RATING_REQUEST_LIMIT:
            deferred += 1
            continue
        else:
            requested += 1
            try:
                detail = client.get_activity(aid)
                summary = detail['summaryDTO']
                if not isinstance(summary, dict):
                    raise TypeError('Unexpected activity summary')
                values = {k: summary[k] for k in RATING_FIELDS
                          if k in summary and (summary[k] is None or
                                                type(summary[k]) in (int, float))}
                # Refresh missing ratings sooner so post-activity edits are picked up.
                ttl = 3600 if all(values.get(k) is not None for k in RATING_FIELDS) else 300
                cache.pop(aid, None)
                if len(cache) >= RATING_CACHE_LIMIT:
                    cache.pop(next(iter(cache)))
                cache[aid] = (clock() + ttl, values)
            except Exception as exc:
                failed += 1
                limited = 'TooManyRequests' in type(exc).__name__
                if limited:
                    errors['remaining'] = 'Rate limit; keine weiteren Bewertungsabfragen.'
                continue
        for key in missing:
            if key in values:
                row[key] = values[key]
    if failed or deferred:
        errors['activity_ratings'] = (
            f'Bewertungsabfragen: {failed} fehlgeschlagen, {deferred} zurückgestellt.'
        )
