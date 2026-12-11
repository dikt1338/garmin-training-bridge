"""Pure validation, Garmin adapter and export. No credentials in exports."""
import hashlib
import json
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
            if set(s) - {'seconds','watts','kind'}:
                raise ValueError('Unbekannte Schrittfelder: nur seconds, watts, kind erlaubt.')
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
            normalized.append({'seconds': seconds, 'watts': watts, 'kind': kind})
        if sum(s['seconds'] for s in normalized) > 43200:
            raise ValueError('Workout maximal 12 Stunden.')
        result.append({'name':name.strip(), 'date':day, 'description':desc, 'steps':normalized})
    return result


def workout_key(w):
    content = {k:v for k,v in w.items() if k != 'date'}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_workout(w):
    from garminconnect.workout import (CyclingWorkout, WorkoutSegment, CustomPowerTarget,
        create_interval_step, create_targeted_interval_step)
    steps = []
    # Use the library's verified time-based helpers. Set step type for Garmin UI.
    types = {'warmup': (1,'warmup'), 'interval':(3,'interval'),
             'recovery':(4,'recovery'), 'cooldown':(2,'cooldown')}
    for i, s in enumerate(w['steps'], 1):
        if s['watts'] is None:
            step = create_interval_step(duration_seconds=s['seconds'], step_order=i)
        else:
            step = create_targeted_interval_step(duration_seconds=s['seconds'], step_order=i,
                target=CustomPowerTarget(lower_limit=s['watts'][0], upper_limit=s['watts'][1]))
        if s['kind'] != 'interval':
            sid, key = types[s['kind']]
            step.stepType = {'stepTypeId':sid,'stepTypeKey':key,'displayOrder':sid}
        steps.append(step)
    return CyclingWorkout(workoutName=w['name'], description=w['description'],
        estimatedDurationInSecs=sum(s['seconds'] for s in w['steps']),
        workoutSegments=[WorkoutSegment(segmentOrder=1,
            sportType={'sportTypeId':2,'sportTypeKey':'cycling'},workoutSteps=steps)])


def import_plan(client, items, ledger, save, builder=build_workout):
    """Record before/after writes; never retry uncertain remote writes automatically."""
    results = []
    for w in items:
        key = workout_key(w)
        label = f"{w['name']} ({w['date'] or 'Bibliothek'})"
        entry = ledger.get(key)
        if entry is None:
            try:
                payload = builder(w)
            except Exception as exc:
                results.append(f'{label}: Vorbereitung fehlgeschlagen ({type(exc).__name__}).')
                break
            entry = {'name':w['name'],'state':'pending','dates':{}}
            ledger[key] = entry
            save()
            try:
                response = client.upload_cycling_workout(payload)
                entry['id'] = int(response['workoutId'])
                entry['state'] = 'created'
                save()
            except Exception as exc:
                results.append(f'{label}: Upload unklar ({type(exc).__name__}). Garmin prüfen; kein automatischer Wiederholungsversuch.')
                break
        if entry['state'] != 'created':
            results.append(f'{label}: früherer Upload unklar; in Garmin prüfen.')
            break
        day = w['date']
        if day is None:
            results.append(f"{label}: Bibliothek, ID {entry['id']}.")
            continue
        state = entry['dates'].get(day)
        if state == 'scheduled':
            results.append(f'{label}: bereits eingeplant, übersprungen.')
            continue
        if state == 'pending':
            results.append(f'{label}: frühere Terminierung unklar; Garmin prüfen.')
            break
        entry['dates'][day] = 'pending'
        save()
        try:
            client.schedule_workout(entry['id'], day)
            entry['dates'][day] = 'scheduled'
            save()
            results.append(f'{label}: eingeplant.')
        except Exception as exc:
            results.append(f'{label}: Terminierung unklar ({type(exc).__name__}); Garmin prüfen.')
            break
    return results


# Restrict activity exports to training metrics, not GPS/routes or activity names.
ACTIVITY_FIELDS = ('activityId','startTimeLocal','activityType','duration','movingDuration',
    'distance','elevationGain','averageHR','maxHR','averagePower','maxPower','normPower',
    'averageBikingCadenceInRevPerMinute','averageSpeed','maxSpeed','calories',
    'aerobicTrainingEffect','anaerobicTrainingEffect','activityTrainingLoad',
    'trainingStressScore','intensityFactor','vO2MaxValue','avgPower','normalizedPower')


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
