"""Server-rendered UI with local progressive enhancement."""
from html import escape

CSS = """
:root{color-scheme:light dark;--bg:#f4f6f8;--panel:#fff;--ink:#172634;--muted:#60717f;--line:#dce3e9;--accent:#245b79;--soft:#eaf1f5;--bar:#487e9a;--easy:#a1b6c4;--hard:#aa7540;font:15px/1.5 system-ui,sans-serif}
@media(prefers-color-scheme:dark){:root{--bg:#12191f;--panel:#1b252e;--ink:#e7edf3;--muted:#a9bac6;--line:#34434e;--accent:#91bfd5;--soft:#253746;--bar:#659bb9;--easy:#617e91;--hard:#c59360}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}main{max-width:920px;margin:auto;padding:28px 20px 36px}header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:16px}h1{font-size:clamp(23px,4vw,30px);letter-spacing:-.04em;margin:0}h2{font-size:18px;margin:0 0 8px}h3{font-size:16px;margin:0}p{margin:5px 0 14px}small,.muted{color:var(--muted)}nav{display:flex;gap:18px;border-bottom:1px solid var(--line);margin-bottom:20px;padding:0 0 12px;flex-wrap:wrap}a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:20px;margin:14px 0}label{display:block;margin:10px 0}input{display:block;width:100%;margin-top:5px;padding:10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink);font:inherit}input[type=checkbox]{display:inline;width:auto;margin-right:8px}button{background:#245b79;color:white;border:0;border-radius:6px;padding:11px 16px;font:600 14px system-ui;cursor:pointer;margin-top:8px}button.secondary{background:var(--soft);color:var(--ink)}button:hover{filter:brightness(.93)}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.actions{display:flex;gap:14px;align-items:center;flex-wrap:wrap}.actions form{margin:0}.status{border-left:3px solid var(--accent);background:var(--soft);padding:12px 16px;white-space:pre-wrap;overflow-wrap:anywhere;border-radius:4px;margin-bottom:16px}.pill{border:1px solid var(--line);border-radius:20px;padding:4px 10px;color:var(--muted);font-size:12px}[hidden]{display:none!important}.download-link{display:inline-block;background:#245b79;color:white;padding:11px 16px;border-radius:6px;font-weight:600}.download-link:hover{color:white}.comparison{border-top:1px solid var(--line);padding:10px 0}.comparison>div{min-width:0}.comparison small{display:block}.progress{position:sticky;top:0;z-index:10;background:var(--panel);padding:12px;border:1px solid var(--line);border-radius:8px}.progress progress{width:100%}summary{cursor:pointer;font-weight:600}details{margin-top:10px}table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:7px 4px;border-bottom:1px solid var(--line);text-align:left}th{color:var(--muted);font-weight:500}td:last-child,th:last-child{text-align:right}.workout{border-top:1px solid var(--line);padding:16px 0}.workout:first-of-type{border:0}.workhead{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.date{font-size:12px;color:var(--muted);font-weight:600}.total{font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:600}.plot{width:100%;height:auto;max-height:210px;display:block;margin-top:8px;overflow:visible}.chart-label{fill:var(--muted);font-size:10px}.gridline{stroke:var(--line);stroke-width:1}.interval{fill:var(--bar)}.warmup,.recovery,.cooldown{fill:var(--easy)}.free{fill:var(--easy);opacity:.5}.before{color:var(--muted);font-size:13px;margin:6px 0;overflow-wrap:anywhere}.op{font-size:11px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;color:var(--accent)}.confirm{padding:12px;background:var(--soft);border-radius:6px;margin-top:14px}.foot{margin-top:20px;font-size:12px;color:var(--muted)}@media(max-width:580px){main{padding:16px 12px}.grid{grid-template-columns:1fr;gap:0}section{padding:14px}.workhead{flex-wrap:wrap}.plot{max-height:none}}
"""
KIND={'warmup':'Einlaufen / Einrollen','interval':'Belastung','recovery':'Erholung','cooldown':'Auslaufen / Ausrollen'}
OPS={'add':'Neu','replace':'Ersetzen','move':'Verschieben','remove':'Entfernen'}

def duration(sec):
    m,s=divmod(sec,60)
    h,m=divmod(m,60)
    return (f'{h} h ' if h else '')+(f'{m} min' if not s else f'{m}:{s:02d} min')

def pace(sec):
    return f'{sec//60}:{sec%60:02d}'

def target(s):
    if s.get('watts') is not None:
        a,b=s['watts']; return ('W',a,b,f'{a}–{b} W')
    if s.get('heart_rate') is not None:
        a,b=s['heart_rate']; return ('bpm',a,b,f'{a}–{b} bpm')
    if s.get('hr_zone') is not None:
        z=s['hr_zone']; return ('HF-Zone',z,z,f'HF-Zone {z}')
    if s.get('pace') is not None:
        a,b=s['pace']; return ('Pace',3600/b,3600/a,f'{pace(a)}–{pace(b)} min/km')
    return (None,0,0,'Kein Ziel')

def chart(steps, comparison=None):
    total=sum(s['seconds'] for s in steps)
    targets=[target(s) for s in steps]
    units={t[0] for t in targets if t[0]}
    unit=next(iter(units)) if len(units)==1 else None
    scale=max((t[2] for t in targets),default=1) if unit else 1
    scale=max(scale,1)
    if unit=='HF-Zone': scale=5
    elif unit=='W' or unit=='bpm': scale=((int(scale)+49)//50)*50 or 50
    elif unit=='Pace': scale=((int(scale)+2)//2)*2 or 2
    if comparison:
        total,scale=comparison
    left,right,top,bottom=40,600,14,92
    out=['<svg class="plot" viewBox="0 0 620 120" role="img" aria-label="Trainingsprofil nach Zeit">']
    if unit:
        label='km/h (Pace)' if unit=='Pace' else unit
        out.append(f'<text x="2" y="10" class="chart-label">{escape(label)}</text>')
        for f in (0,.5,1):
            y=bottom-f*(bottom-top)
            value=scale*f
            tick=f'{value:g}'
            out.append(f'<line class="gridline" x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}"/><text x="{left-4}" y="{y+3:.1f}" text-anchor="end" class="chart-label">{tick}</text>')
    else:
        out.append(f'<line class="gridline" x1="{left}" x2="{right}" y1="{bottom}" y2="{bottom}"/>')
    elapsed=0
    for i,(s,t) in enumerate(zip(steps,targets)):
        x=left+(right-left)*elapsed/total
        width=(right-left)*s['seconds']/total
        elapsed+=s['seconds']
        if unit and t[0]:
            h=max(3,(t[1]+t[2])/2/scale*(bottom-top))
            hi=t[2]/scale*(bottom-top); lo=t[1]/scale*(bottom-top)
        elif not t[0]:
            h=10;hi=lo=0
        else:
            h=38 if s['kind']=='interval' else 20;hi=lo=0
        cls=s['kind'] if t[0] else 'free'
        out.append(f'<rect class="{cls}" x="{x:.2f}" y="{bottom-h:.2f}" width="{max(.2,width-.8):.2f}" height="{h:.2f}"><title>{escape(KIND[s["kind"]]+": "+duration(s["seconds"])+" · "+t[3])}</title></rect>')
        if unit and hi>lo:
            out.append(f'<rect class="{cls}" opacity=".28" x="{x:.2f}" y="{bottom-hi:.2f}" width="{max(.2,width-.8):.2f}" height="{hi-lo:.2f}"/>')
        if width>75:
            out.append(f'<text x="{x+width/2:.2f}" y="{max(10,bottom-h-4):.2f}" text-anchor="middle" class="chart-label">{escape(t[3])}</text>')
    for i in range(5):
        x=left+(right-left)*i/4
        m=round(total*i/4/60)
        out.append(f'<text x="{x:.1f}" y="108" text-anchor="middle" class="chart-label">{m}′</text>')
    return ''.join(out)+'</svg>'

def workout_card(w,op=None,before=None,comparison=None):
    sport={'cycling':'Radfahren','running':'Laufen'}.get(w.get('sport','cycling'),'Training')
    total=sum(s['seconds'] for s in w['steps'])
    rows=''.join(f'<tr><td>{i}. {escape(KIND[s["kind"]])}</td><td>{duration(s["seconds"])}</td><td>{escape(target(s)[3])}</td></tr>' for i,s in enumerate(w['steps'],1))
    date=w.get('date') or 'Bibliothek'
    head=f'<div class="date">{escape(date)} · {sport}</div>'
    if op: head=f'<div class="op">{OPS[op]}</div>'+head
    old=f'<p class="before">{escape(before)}</p>' if before else ''
    desc=f'<p class="muted">{escape(w["description"])}</p>' if w.get('description') else ''
    return f'<article class="workout">{head}{old}<div class="workhead"><h3>{escape(w["name"])}</h3><span class="total">{duration(total)}</span></div>{desc}{chart(w["steps"],comparison)}<details><summary>{len(w["steps"])} Trainingsschritte</summary><table><thead><tr><th>Abschnitt</th><th>Dauer</th><th>Ziel</th></tr></thead><tbody>{rows}</tbody></table></details></article>'

def change_card(c,label,old=None):
    if c['op'] in ('add','replace'):
        w=c['workout']
        before=label.split(' → ',1)[0] if c['op']=='replace' else None
        if c['op']=='replace':
            if old:
                old_units={target(s)[0] for s in old['steps'] if target(s)[0]}
                new_units={target(s)[0] for s in w['steps'] if target(s)[0]}
                comparison=None
                if len(old_units)==1 and old_units==new_units:
                    unit=next(iter(old_units))
                    maximum=max(target(s)[2] for s in old['steps']+w['steps'])
                    scale=5 if unit=='HF-Zone' else max(50,((int(maximum)+49)//50)*50) if unit in ('W','bpm') else max(2,((int(maximum)+2)//2)*2)
                    comparison=(max(sum(s['seconds'] for s in x['steps']) for x in (old,w)),scale)
                note='Gleiche Zeit- und Zielskala.' if comparison else 'Unterschiedliche oder freie Zieltypen; Profile separat skaliert.'
                return '<div class="comparison"><div><p class="muted">Bisher</p>'+workout_card(old,comparison=comparison)+'</div><div><p class="muted">Neu</p>'+workout_card(w,'replace',comparison=comparison)+'</div><small>'+note+'</small></div>'
            return '<p class="muted">Bisheriges Profil nicht verfügbar: '+escape(before or '')+'</p>'+workout_card(w,'replace')
        return workout_card(w,'add')
    if old:
        if c['op']=='move':
            return '<p class="op">Verschieben</p><p>'+escape(label)+'</p>'+workout_card(old)
        return '<p class="op">Entfernen</p>'+workout_card(old)
    return f'<article class="workout"><div class="op">{OPS[c["op"]]}</div><h3>{escape(label)}</h3></article>'
