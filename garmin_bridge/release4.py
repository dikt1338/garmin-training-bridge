"""Read-only comparison, local export checkpoint and batch statistics."""
from datetime import date, timedelta
from html import escape
import json
import math
from calendar_bridge import read_calendar, JOURNAL, positive
from bridge import parse_date, validate_plan

def read_state(path):
    if not path.exists():
        return {}
    state=json.loads(path.read_text())
    if not isinstance(state,dict): raise ValueError('Ungültiger lokaler App-Status.')
    return state

def save_state(path,state):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(state,ensure_ascii=False,indent=2))
    temp.chmod(0o600)
    temp.replace(path)

def checkpoint(state,out):
    # The activity list must be complete and no rate limit may have stopped the export.
    # Optional missing metrics do not block the cursor; the UI still labels partial exports.
    if not isinstance(out.get('activities'),list) or 'remaining' in out.get('errors',{}):
        return False
    if not available_for_calls(out):
        return False
    end=out['end']
    parse_date(end)
    if end >= state.get('last_export_end',''):
        state['last_export_end']=end
        return True
    return False

def incremental_range(state,today=None):
    today=today or date.today()
    start=parse_date(state.get('last_export_end'))
    if not 0 <= (today-start).days <= 183:
        raise ValueError('Letzter Export liegt außerhalb des zulässigen Zeitraums.')
    return start.isoformat(),today.isoformat()

def sport(value):
    if isinstance(value,dict): value=value.get('typeKey') or value.get('sportTypeKey')
    if not isinstance(value,str): return None
    if 'cycling' in value or value in ('biking','road_biking','mountain_biking','gravel_cycling','cyclocross','virtual_ride','e_bike_fitness'): return 'cycling'
    if 'running' in value and 'training' not in value: return 'running'
    if 'swimming' in value: return 'swimming'
    if value in ('walking','hiking','strength_training','yoga'): return value
    return value

def numeric(value):
    return value if type(value) in (int,float) and math.isfinite(value) and value>=0 else None

def compare(planned, activities):
    """Match only unique explicit IDs or unique same-day/sport candidates; never infer adherence."""
    actual=[a for a in activities if isinstance(a,dict) and positive(a.get('activityId'))]
    rows=list(planned)
    matches={}
    used=set()
    def assign_candidates(candidates, method):
        # Resolve one-to-one only; do not make order-dependent ambiguous assignments.
        counts={}
        for values in candidates.values():
            for j in values: counts[j]=counts.get(j,0)+1
        for i,values in candidates.items():
            if len(values)==1 and counts[values[0]]==1:
                matches[i]=(values[0],method); used.add(values[0])
    def day(a): return str(a.get('startTimeLocal') or '')[:10]
    def ids_match(p,a):
        sid=positive(a.get('workoutScheduleId') or a.get('scheduledWorkoutId'))
        wid=positive(a.get('workoutId'))
        if sport(p.get('sport')) and sport(a.get('activityType')) and sport(p.get('sport'))!=sport(a.get('activityType')): return False
        if sid and p.get('schedule_id'): return sid==p['schedule_id']
        return bool(wid and wid==p.get('workout_id') and day(a)==p['date'])
    explicit={i:[j for j,a in enumerate(actual) if ids_match(p,a)] for i,p in enumerate(rows)}
    assign_candidates(explicit,'garmin_id')
    possible={}
    for i,p in enumerate(rows):
        if i in matches or explicit[i] or not sport(p.get('sport')): continue
        possible[i]=[j for j,a in enumerate(actual) if j not in used
                     and not any(explicit[k] and j in explicit[k] for k in explicit)
                     and not any(positive(a.get(k)) for k in ('workoutScheduleId','scheduledWorkoutId','workoutId'))
                     and day(a)==p['date'] and sport(a.get('activityType'))==sport(p.get('sport'))]
    assign_candidates(possible,'date_sport_candidate')
    result=[]
    for i,p in enumerate(rows):
        row={k:p.get(k) for k in ('date','workout_id','schedule_id','name','sport','duration_seconds','source')}
        if i in matches:
            j,method=matches[i]; a=actual[j]
            planned_sec=numeric(p.get('duration_seconds')); actual_sec=numeric(a.get('duration'))
            row.update(match=method,activity_id=a['activityId'],actual_date=day(a),actual_duration_seconds=actual_sec,
                       duration_delta_seconds=round(actual_sec-planned_sec,1) if planned_sec is not None and actual_sec is not None else None)
        else:
            row.update(match='ambiguous' if explicit[i] or possible.get(i) else 'unmatched',activity_id=None)
        result.append(row)
    return {'entries':result,'unmatched_activity_ids':[a['activityId'] for j,a in enumerate(actual) if j not in used],
            'note':'date_sport_candidate ist nur eine mögliche Zuordnung; unmatched bedeutet nicht ausgefallen. Dauervergleich ist keine Bewertung der Intervalltreue.'}

def history_plan(client,ledger,start,end):
    """Read historical calendar in bounded 31-day chunks; bridge ledger is supplementary."""
    a,b=parse_date(start),parse_date(end)
    rows=[]; errors={}; covered=[]
    while a<=b:
        last=min(a+timedelta(days=30),b)
        try:
            batch=read_calendar(client,a.isoformat(),last.isoformat())
            for p in batch: p['source']='garmin_calendar'
            rows.extend(batch); covered.append([a.isoformat(),last.isoformat()])
        except Exception as exc:
            errors[a.isoformat()]=type(exc).__name__
            if 'TooManyRequests' in type(exc).__name__:
                errors['remaining']='Rate limit; Kalenderhistorie unvollständig.'
                break
        a=last+timedelta(days=1)
    # Retain exact locally imported plan metadata for dates not returned by Garmin;
    # the ledger alone cannot prove the plan still existed at execution.
    occupied={(p['workout_id'],p['date']) for p in rows}
    for key,e in ledger.items():
        if key==JOURNAL or not isinstance(e,dict) or e.get('state')!='created': continue
        for day,status in e.get('dates',{}).items():
            if status!='scheduled' or not start<=day<=end or (e.get('id'),day) in occupied: continue
            w=e.get('plan') or {}
            rows.append({'date':day,'workout_id':e.get('id'),'schedule_id':None,'name':e.get('name'),
                         'sport':w.get('sport','cycling') if w else None,
                         'duration_seconds':sum(s['seconds'] for s in w['steps']) if w.get('steps') else None,
                         'source':'bridge_ledger_unverified'})
    rows.sort(key=lambda p:(p['date'],p.get('workout_id') or 0))
    return rows,errors,covered

def ftp_export(client,out):
    # The pinned 0.3.22 API has dedicated current and historic FTP endpoints.
    # Preserve their original JSON, including dates and nulls; do not infer FTP.
    calls=[('ftp_current','get_cycling_ftp',(),{}),
           ('ftp_history','get_functional_threshold_power_range',(out['start'],out['end']),{'sport':'CYCLING','aggregation':'daily'})]
    for field,method,args,kwargs in calls:
        if not available_for_calls(out): break
        try:
            data=getattr(client,method)(*args,**kwargs)
            if not isinstance(data,(dict,list)): raise TypeError('Unexpected FTP format')
            out[field]=data
        except Exception as exc:
            out['errors'][field]=type(exc).__name__
            if 'TooManyRequests' in type(exc).__name__: out['errors']['remaining']='Rate limit; keine weiteren Zusatzabfragen.'

def available_for_calls(out):
    errors=out['errors']; calendar_errors=out.get('planned_workouts',{}).get('errors',{})
    return 'remaining' not in errors and 'remaining' not in calendar_errors and 'TooManyRequests' not in str(errors.get('planned_workouts',''))

def summary_html(report,total):
    labels={'add':'hinzugefügt','replace':'ersetzt','move':'verschoben','remove':'entfernt','library':'in Bibliothek gespeichert','skip':'bereits vorhanden','failed':'unklar / fehlgeschlagen'}
    parts=[f'{report[k]} {label}' for k,label in labels.items() if report.get(k)]
    remaining=total-sum(report.values())
    if remaining>0: parts.append(f'{remaining} nicht ausgeführt')
    return ' · '.join(parts)

def history_html(state,ledger):
    rows=[]
    for batch in reversed(state.get('history',[])):
        rows.append(f'<tr><td>{escape(batch["at"])}</td><td>{escape(batch["summary"])}<details><summary>Details</summary><div class="status">{escape(chr(10).join(batch["messages"]))}</div></details></td></tr>')
    if not rows: rows.append('<tr><td colspan="2">Noch keine Importvorgänge seit Version 0.4.0.</td></tr>')
    prior=[]
    for key,e in ledger.items():
        if key==JOURNAL or not isinstance(e,dict): continue
        if e.get('state') not in ('created','pending'): continue
        days=', '.join(f'{d} ({digit})' for d,s in sorted(e.get('dates',{}).items()) if (digit:={'scheduled':'eingeplant','pending':'unklar'}.get(s)))
        prior.append(f'<li>{escape(str(e.get("name","Training")))} – {escape("Bibliothek" if e["state"]=="created" else "Upload unklar")}{": "+escape(days) if days else ""}</li>')
    for record in ledger.get(JOURNAL,{}).values():
        c=record.get('change',{})
        op={'add':'Hinzufügen','replace':'Ersetzen','move':'Verschieben','remove':'Entfernen'}.get(c.get('op'),'Kalenderänderung')
        day=c.get('date') or c.get('workout',{}).get('date') or ''
        status='abgeschlossen' if record.get('state')=='done' else 'unklar'
        prior.append(f'<li>{escape(op)} – {escape(day)} – {status}</li>')
    legacy='<details><summary>Vorhandene Importprotokolle</summary><ul>'+''.join(prior or ['<li>Keine Einträge.</li>'])+'</ul></details>'
    return '<table><thead><tr><th>Zeitpunkt</th><th>Ergebnis</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table>'+legacy

def previous_profile(raw, day):
    """Recognize only flat, timed workouts with the supported target types."""
    try:
        segments=raw['workoutSegments']
        if len(segments)!=1: return None
        sport_value=raw.get('sportType') or segments[0]['sportType']
        sport_name=sport(sport_value)
        if sport_name not in ('cycling','running'): return None
        steps=[]
        for s in segments[0]['workoutSteps']:
            if s['endCondition']['conditionTypeKey']!='time': return None
            if s.get('workoutSteps'): return None
            seconds=s['endConditionValue']
            if numeric(seconds) is None or int(seconds)!=seconds: return None
            kind=s['stepType']['stepTypeKey']
            target=s['targetType']['workoutTargetTypeKey']
            step={'seconds':int(seconds),'kind':kind}
            a,b=s.get('targetValueOne'),s.get('targetValueTwo')
            if target in ('power.zone','heart.rate.zone','pace.zone'):
                if target=='heart.rate.zone' and s.get('zoneNumber') is not None:
                    step['hr_zone']=s['zoneNumber']
                else:
                    if numeric(a) is None or numeric(b) is None: return None
                    if target=='pace.zone':
                        if not min(a,b)>0: return None
                        step['pace']=[round(1000/max(a,b)),round(1000/min(a,b))]
                    else:
                        if int(a)!=a or int(b)!=b: return None
                        step['watts' if target=='power.zone' else 'heart_rate']=sorted([int(a),int(b)])
            elif target not in ('no.target','open'): return None
            steps.append(step)
        return validate_plan({'schema_version':1,'workouts':[{'name':raw['workoutName'],'date':day,'sport':sport_name,'steps':steps}]})[0]
    except (ValueError,TypeError,KeyError,IndexError,AttributeError): return None

def previous_profiles(client,changes):
    cache={}; limited=False
    for c in changes:
        if c['op']=='add': yield None; continue
        wid=c['workout_id']
        if wid not in cache and not limited and len(cache)<20:
            try: cache[wid]=client.get_workout_by_id(wid)
            except Exception as exc:
                cache[wid]=None
                limited='TooManyRequests' in type(exc).__name__
        raw=cache.get(wid)
        yield previous_profile(raw,c['date']) if isinstance(raw,dict) else None
