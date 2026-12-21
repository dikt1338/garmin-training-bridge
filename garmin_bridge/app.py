import os
import json
import hmac
import secrets
import time
from datetime import date, timedelta, datetime
from pathlib import Path
from html import escape
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
from security import (AccountBindingError, read_binding, bind_account, claim_owner, RateLimit, minimize_export)
from bridge import validate_plan, import_plan, export_data, enrich_activity_ratings
from calendar_bridge import validate_changes, calendar_export, preflight, apply_changes
from ui import CSS, workout_card, change_card
from release4 import (read_state, save_state, checkpoint, incremental_range, compare, history_plan,
                      ftp_export, available_for_calls, summary_html, history_html, previous_profiles)

DATA = Path(os.environ.get('BRIDGE_DATA','/data'))
TOKENS = DATA / 'garmin_tokens'
LEDGER = DATA / 'imports.json'
STATE = DATA / 'app_state.json'
AUTH = DATA / 'auth.json'
login_limit = RateLimit()
DOWNLOAD_TTL=900
DOWNLOAD_LIMIT=64*1024*1024
downloads={}
MAX_BODY = 2 * 1024 * 1024
CSRF = secrets.token_urlsafe(32)
client = None
mfa_pending = None
preview = None
rating_cache = {}


def init_data():
    os.umask(0o077)
    DATA.mkdir(parents=True,exist_ok=True)
    TOKENS.mkdir(mode=0o700,exist_ok=True)
    TOKENS.chmod(0o700)
    os.environ['GARMINTOKENS'] = str(TOKENS)


def garmin():
    global client
    if client is None:
        from garminconnect import Garmin
        if not (TOKENS/'garmin_tokens.json').exists():
            raise ValueError('Bitte zuerst bei Garmin anmelden.')
        g = Garmin()
        g.login(str(TOKENS))
        bind_account(AUTH, g, TOKENS)
        client = g
    return client


def read_ledger():
    if not LEDGER.exists():
        return {}
    return json.loads(LEDGER.read_text())


def save_ledger(ledger):
    temp = LEDGER.with_suffix('.tmp')
    temp.write_text(json.dumps(ledger, ensure_ascii=False,indent=2))
    temp.chmod(0o600)
    temp.replace(LEDGER)


def hidden():
    return f'<input type="hidden" name="csrf" value="{CSRF}">'


def form(action, inner, multipart=False):
    return f'<form method="post" action="{action}"'+(' enctype="multipart/form-data"' if multipart else '')+'>'+hidden()+inner+'</form>'


def page(message='', detail=''):
    connected = client is not None or (TOKENS/'garmin_tokens.json').exists()
    today = date.today()
    try: state=read_state(STATE)
    except (OSError,ValueError): state={}
    last=state.get('last_export_end')
    incremental=form('export',f'<input type="hidden" name="mode" value="incremental"><button class="secondary">Seit letztem Export ({escape(str(last))}) exportieren</button>') if last else '<small>Nach dem ersten Export steht ein optionaler Kurzexport zur Verfügung.</small>'
    login = form('logout','<button class="secondary">Lokal abmelden</button>') if connected else form('login','<label>E-Mail<input type="email" name="email" required autocomplete="username"></label><label>Passwort<input type="password" name="password" required autocomplete="current-password"></label><button>Anmelden</button>')
    if mfa_pending:
        login += form('mfa','<label>Garmin-Sicherheitscode<input name="code" required inputmode="numeric" autocomplete="one-time-code"></label><button>Bestätigen</button>')
    status='Sitzung vorhanden' if connected else 'Nicht angemeldet'
    account=form('check','<button class="secondary">Verbindung testen</button>') if connected else ''
    return f'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Garmin Training Bridge</title><style>{CSS}</style><script src="bridge.js" defer></script></head><body><main>
<header><div><h1>Garmin Training Bridge</h1><small>Home Assistant · 0.4.1</small></div><span class="pill">{status}</span></header>
<nav aria-label="Navigation"><a href="#import">Import</a><a href="#export">Export</a><a href="#konto">Konto &amp; Protokoll</a></nav>
<div class="progress" id="progress" role="status" hidden><span></span><progress aria-label="Vorgang läuft"></progress></div>
{f'<div class="status" role="status">{escape(message)}</div>' if message else ''}{detail}
<section id="import"><h2>Training importieren</h2><p class="muted">Neue Trainings und Kalenderänderungen. Die Datei wird automatisch erkannt und vor dem Schreiben angezeigt.</p>{form('preview','<label>JSON-Datei<input type="file" name="file" accept=".json,application/json" required></label><button>Vorschau öffnen</button>',True)}<div class="actions"><a href="example" download="test-workout.json">Beispiel Rad</a><a href="example-run" download="test-run.json">Beispiel Lauf</a></div></section>
<section id="export"><h2>Trainingsdaten exportieren</h2><p class="muted">Absolvierte Aktivitäten aller Sportarten, Belastung, Erholung und geplante Trainings der nächsten 90 Tage.</p>{form('export',f'<div class="grid"><label>Von<input type="date" name="start" value="{today-timedelta(days=55)}" required></label><label>Bis<input type="date" name="end" value="{today}" required></label></div><button>Trainingsdaten exportieren</button>')}{incremental}{form('calendar_export','<button class="secondary">Nur Kalender exportieren</button>')}<small>Die Dateien können persönliche Gesundheits- und Kontodaten enthalten.</small></section>
<section id="konto"><h2>Konto &amp; Protokoll</h2><p class="muted">{status}. Verbindung wird bei Zugriff geprüft.</p><div class="actions">{account}{login}</div><details><summary>Importprotokoll &amp; Sicherheit</summary><p>Unklare Schreibvorgänge zuerst in Garmin prüfen. Keine automatische Wiederholung.</p><a href="ledger" download="import-log.json">Importprotokoll herunterladen</a> · <a href="history">Importhistorie ansehen</a></details></section>
<div class="foot">Inoffizielle Garmin-Schnittstelle · Nur lokal über Home Assistant · Keine automatische Übertragung an ChatGPT</div></main></body></html>'''



def example():
    return {'schema_version':1,'workouts':[{'name':'TEST – 10 min locker','date':None,'description':'Nur Funktionstest, nicht als Trainingsvorgabe.', 'steps':[{'kind':'warmup','seconds':180,'watts':[100,130]},{'kind':'interval','seconds':300,'watts':[140,160]},{'kind':'cooldown','seconds':120,'watts':[90,120]}]}]}


def example_run():
    return {'schema_version':1,'workouts':[{'name':'TEST – Lauf 45 min GA1','sport':'running','date':None,'description':'Beispiel ohne Kalendertermin.','steps':[{'kind':'warmup','seconds':600},{'kind':'interval','seconds':1500,'hr_zone':2},{'kind':'cooldown','seconds':600}]}]}


def parse_form(content_type, raw):
    if content_type.startswith('multipart/form-data'):
        msg = BytesParser(policy=policy.default).parsebytes(b'Content-Type: '+content_type.encode('ascii')+b'\r\nMIME-Version: 1.0\r\n\r\n'+raw)
        if not msg.is_multipart():
            raise ValueError('Ungültiger Datei-Upload.')
        fields = {}
        for part in msg.iter_parts():
            name = part.get_param('name',header='content-disposition')
            if name in fields:
                raise ValueError('Doppeltes Formularfeld.')
            payload = part.get_payload(decode=True) or b''
            fields[name] = payload if name == 'file' else payload.decode('utf-8')
        return fields
    if not content_type.startswith('application/x-www-form-urlencoded'):
        raise ValueError('Unbekanntes Formularformat.')
    fields = parse_qs(raw.decode('utf-8'), max_num_fields=20)
    if any(len(v)!=1 for v in fields.values()):
        raise ValueError('Doppeltes Formularfeld.')
    return {k:v[0] for k,v in fields.items()}


def rotate_csrf():
    global CSRF, preview
    CSRF = secrets.token_urlsafe(32)
    preview = None


def cleanup():
    global mfa_pending, preview
    prune_downloads()
    now = time.monotonic()
    if mfa_pending and now - mfa_pending[2] >= 600:
        mfa_pending = None
    if preview and now - preview[2] >= 900:
        preview = None


class BridgeServer(HTTPServer):
    def service_actions(self):
        cleanup()


class Handler(BaseHTTPRequestHandler):
    trusted_proxy = '172.30.32.2'

    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self, fmt, *args):
        pass

    def authorized(self):
        if self.client_address[0] != self.trusted_proxy:
            self.send_error(403)
            return False
        users = self.headers.get_all('X-Remote-User-Id') or []
        if len(users) != 1 or not users[0] or len(users[0]) > 128:
            self.reply('Home-Assistant-Benutzer nicht verifiziert.', 403, 'text/plain; charset=utf-8')
            return False
        self.user_id = users[0]
        cleanup()
        try:
            binding = read_binding(AUTH)
        except (OSError, ValueError):
            self.reply('Lokale Zugriffskonfiguration nicht lesbar.', 503, 'text/plain; charset=utf-8')
            return False
        owner = binding.get('owner')
        if owner and not hmac.compare_digest(owner.encode(), self.user_id.encode()):
            self.reply('Diese Bridge ist einem anderen Home-Assistant-Benutzer zugeordnet.', 403, 'text/plain; charset=utf-8')
            return False
        if not owner:
            path = action_safe(self.path)
            if self.command == 'GET' and path == '':
                self.reply('<!doctype html><html lang="de"><meta charset="utf-8"><h1>Garmin Training Bridge 0.4.1</h1><p>Einmalige Sicherheitsmigration. Bestätige nur mit dem bisherigen Home-Assistant- und Garmin-Konto. Die Importhistorie bleibt erhalten und wird an das Garmin-Konto gebunden.</p>'+form('claim','<label><input type="checkbox" name="confirm" value="yes" required> Ich bin der bisherige bzw. vorgesehene Eigentümer der Bridge.</label><button>Bridge zuordnen</button>')+'</html>')
                return False
            if self.command != 'POST' or path != 'claim':
                self.reply('Zuerst die Bridge zuordnen.', 403, 'text/plain; charset=utf-8')
                return False
        return True

    def reply(self, body, status=200, typ='text/html; charset=utf-8', filename=None):
        if isinstance(body,str): body=body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','SAMEORIGIN')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'")
        if filename: self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def json_download(self, obj, filename):
        self.reply(json.dumps(obj,ensure_ascii=False,indent=2,default=str),typ='application/octet-stream',filename=filename)

    def export_ready(self, obj, filename, notice=''):
        body=json.dumps(minimize_export(obj),ensure_ascii=False,indent=2,default=str).encode('utf-8')
        if len(body)>DOWNLOAD_LIMIT:
            raise ValueError('Export zu groß. Bitte kürzeren Zeitraum auswählen.')
        prune_downloads()
        while downloads and (len(downloads)>=3 or sum(len(x[1]) for x in downloads.values())+len(body)>DOWNLOAD_LIMIT):
            del downloads[next(iter(downloads))]
        token=secrets.token_urlsafe(24)
        downloads[token]=(filename,body,time.monotonic()+DOWNLOAD_TTL)
        detail=f'<section><h2>Export bereit</h2><p>{escape(filename)} · {len(body)/1024:.0f} KB</p><p>{escape(notice)}</p><div class="actions"><a class="download-link" data-file-download href="download/{token}/{filename}" download="{filename}">JSON-Datei herunterladen</a><button type="button" class="secondary" id="share-file" hidden>Datei teilen / in Dateien sichern</button></div><p class="muted" id="share-hint">Auf dem iPhone kannst du die heruntergeladene Datei über das Teilen-Menü in „Dateien“ sichern. Der Link bleibt 15 Minuten gültig.</p></section>'
        self.reply(page('',detail))

    def do_GET(self):
        if not self.authorized(): return
        path=urlsplit(self.path).path.rstrip('/')
        if path == '': self.reply(page())
        elif path == '/bridge.js':
            self.reply(Path(__file__).with_name('bridge.js').read_bytes(),typ='text/javascript; charset=utf-8')
        elif path.startswith('/download/'):
            prune_downloads()
            parts=path.split('/')
            item=downloads.get(parts[2]) if len(parts)==4 else None
            if not item or parts[3]!=item[0]:
                self.reply('<!doctype html><html lang="de"><meta charset="utf-8"><p>Download nicht mehr verfügbar. Bitte zur Bridge zurückkehren und erneut exportieren.</p><a href="../../">Zur Bridge</a></html>',404)
            else:
                self.reply(item[1],typ='application/octet-stream',filename=item[0])
        elif path == '/history':
            self.reply(page('', '<section><h2>Importhistorie</h2>'+history_html(read_state(STATE),read_ledger())+'</section>'))
        elif path == '/example': self.json_download(example(),'test-workout.json')
        elif path == '/example-run': self.json_download(example_run(),'test-run.json')
        elif path == '/ledger': self.json_download(read_ledger(),'import-log.json')
        else: self.send_error(404)

    def do_POST(self):
        global client, mfa_pending, preview
        if not self.authorized(): return
        try:
            lengths=self.headers.get_all('Content-Length') or []
            if len(lengths)!=1 or self.headers.get('Transfer-Encoding'):
                self.reply('Ungültige Anfrage.',400,'text/plain; charset=utf-8')
                return
            n=int(lengths[0])
            if not 0 < n <= MAX_BODY:
                self.reply(page('Datei fehlt oder größer als 2 MB.'),413); return
            raw=self.rfile.read(n)
            if len(raw)!=n:
                self.reply('Unvollständige Anfrage.',400,'text/plain; charset=utf-8')
                return
            fields=parse_form(self.headers.get('Content-Type',''),raw)
            csrf=fields.get('csrf','')
            if not isinstance(csrf,str) or not hmac.compare_digest(csrf,CSRF):
                self.reply(page('Sicherheitsprüfung fehlgeschlagen. Seite neu laden.'),403); return
            action=urlsplit(self.path).path.strip('/')
            if action=='claim':
                if read_binding(AUTH).get('owner') or fields.get('confirm') != 'yes':
                    self.reply('Zuordnung nicht möglich.', 403, 'text/plain; charset=utf-8')
                    return
                # If an existing token is present, bind the verified original account
                # atomically with the HA owner; do not allow logout/rebind in between.
                existing = None
                if (TOKENS/'garmin_tokens.json').exists():
                    from garminconnect import Garmin
                    existing = Garmin()
                    existing.login(str(TOKENS))
                claim_owner(AUTH, self.user_id, existing)
                if existing is not None:
                    client = existing
                rotate_csrf()
                self.reply(page('Bridge zugeordnet. Bestehende Daten bleiben erhalten.'))
            elif action=='login':
                if not login_limit.allow():
                    self.reply(page('Zu viele Anmeldeversuche. Bitte später erneut versuchen.'),429)
                    return
                if (TOKENS/'garmin_tokens.json').exists() or client is not None:
                    raise ValueError('Vorhandene Sitzung zuerst lokal abmelden.')
                from garminconnect import Garmin
                mfa_pending=None
                rotate_csrf()
                g=Garmin(fields['email'],fields['password'],return_on_mfa=True)
                result=g.login(str(TOKENS))
                if isinstance(result,tuple) and result[0]=='needs_mfa':
                    mfa_pending=(g,result[1],time.monotonic())
                    self.reply(page('Garmin verlangt einen Sicherheitscode.'))
                else:
                    bind_account(AUTH, g, TOKENS)
                    client=g
                    login_limit.clear()
                    rotate_csrf()
                    self.reply(page('Anmeldung erfolgreich.'))
            elif action=='mfa':
                if not login_limit.allow():
                    self.reply(page('Zu viele Anmeldeversuche. Bitte später erneut versuchen.'),429)
                    return
                if mfa_pending is None or time.monotonic()-mfa_pending[2]>600:
                    mfa_pending=None; raise ValueError('Sicherheitscode-Sitzung abgelaufen. Erneut anmelden.')
                g,state,_=mfa_pending
                # MFA challenge is single-use; failed attempts require fresh login.
                mfa_pending=None
                rotate_csrf()
                g.resume_login(state,fields['code'])
                bind_account(AUTH, g, TOKENS)
                client=g
                login_limit.clear()
                self.reply(page('Anmeldung erfolgreich.'))
            elif action=='logout':
                client=None; mfa_pending=None; preview=None
                rotate_csrf()
                rating_cache.clear()
                downloads.clear()
                # Never reuse a previous account's export cursor. Keep existing import safety ledger.
                try:
                    state=read_state(STATE)
                    state.pop('last_export_end',None)
                    save_state(STATE,state)
                except (OSError,ValueError):
                    STATE.unlink(missing_ok=True)
                (TOKENS/'garmin_tokens.json').unlink(missing_ok=True)
                self.reply(page('Lokale Anmeldung entfernt. Garmin-seitige Tokens werden nicht widerrufen.'))
            elif action=='check':
                garmin().get_training_status(date.today().isoformat())
                self.reply(page('Garmin-Verbindung erfolgreich geprüft.'))
            elif action in ('preview','change_preview'):
                preview=None
                data=json.loads(fields['file'].decode('utf-8-sig'))
                nonce=secrets.token_urlsafe(24)
                if isinstance(data,dict) and data.get('schema_version')==2:
                    items=validate_changes(data)
                    labels=preflight(garmin(),items,read_ledger())
                    preview=(nonce,items,time.monotonic(),'change')
                    cards=''.join(change_card(c,label,old) for c,label,old in zip(items,labels,previous_profiles(garmin(),items)))
                    endpoint='change_commit'
                    title='Kalenderänderungen'
                else:
                    items=validate_plan(data)
                    preview=(nonce,items,time.monotonic(),'import')
                    cards=''.join(workout_card(w) for w in items)
                    endpoint='commit'
                    title='Neue Trainings'
                confirm=form(endpoint,f'<div class="confirm"><input type="hidden" name="nonce" value="{nonce}"><label><input type="checkbox" name="confirm" value="yes" required> Angezeigte Änderungen verbindlich nach Garmin übertragen.</label><button>Übernehmen</button></div>')
                detail=f'<section aria-label="Vorschau"><h2>{title} · {len(items)}</h2><p class="muted">Vorschau – noch nichts übertragen.</p>{cards}{confirm}</section>'
                self.reply(page('',detail))
            elif action=='commit':
                if preview is None or preview[3]!='import' or time.monotonic()-preview[2]>900 or fields.get('nonce')!=preview[0] or fields.get('confirm')!='yes':
                    raise ValueError('Vorschau abgelaufen oder nicht bestätigt.')
                g=garmin(); items=preview[1]; preview=None
                ledger=read_ledger()
                report={}
                result=import_plan(g,items,ledger,lambda:save_ledger(ledger),report=report)
                self.reply(page(record_batch(report,len(items),result)))
            elif action=='change_commit':
                if preview is None or preview[3]!='change' or time.monotonic()-preview[2]>900 or fields.get('nonce')!=preview[0] or fields.get('confirm')!='yes':
                    raise ValueError('Vorschau abgelaufen oder nicht bestätigt.')
                changes=preview[1]; preview=None
                ledger=read_ledger()
                report={}
                result=apply_changes(garmin(),changes,ledger,lambda:save_ledger(ledger),report=report)
                self.reply(page(record_batch(report,len(changes),result)))
            elif action=='calendar_export':
                data={'schema_version':1,'planned_workouts':calendar_export(garmin(),read_ledger())}
                self.export_ready(data,f"garmin-calendar-{date.today().isoformat()}.json")
            elif action=='export':
                g=garmin()
                state=read_state(STATE)
                start,end=incremental_range(state) if fields.get('mode')=='incremental' else (fields['start'],fields['end'])
                data=export_data(g,start,end)
                if 'remaining' not in data['errors']:
                    try:
                        data['planned_workouts']=calendar_export(g,read_ledger())
                    except Exception as exc:
                        data['errors']['planned_workouts']=type(exc).__name__
                    enrich_activity_ratings(g,data,rating_cache)
                if available_for_calls(data):
                    ftp_export(g,data)
                if available_for_calls(data) and isinstance(data.get('activities'),list):
                    try:
                        planned,errors,covered=history_plan(g,read_ledger(),start,end)
                        data['plan_actual']=compare(planned,data['activities'])
                        data['plan_actual']['calendar_coverage']=covered
                        if errors: data['errors']['plan_actual']=errors
                        if 'remaining' in errors: data['errors']['remaining']='Rate limit; Kalenderhistorie unvollständig.'
                    except Exception as exc:
                        data['errors']['plan_actual']=type(exc).__name__
                notice='Export enthält Teilresultate; fehlende Daten stehen im JSON unter errors.' if data['errors'] or data.get('planned_workouts',{}).get('errors') else 'Trainingsdaten wurden abgerufen.'
                if 'plan_actual' in data:
                    matches=[r['match'] for r in data['plan_actual']['entries']]
                    notice+=f' Soll-Ist: {matches.count("garmin_id")} mit Garmin-ID, {matches.count("date_sport_candidate")} mögliche Zuordnungen, {matches.count("unmatched")+matches.count("ambiguous")} offen.'
                # Prepare bytes before persisting a cursor, so an oversized file never advances it.
                if len(json.dumps(data,ensure_ascii=False,indent=2,default=str).encode('utf-8'))<=DOWNLOAD_LIMIT and checkpoint(state,data):
                    try: save_state(STATE,state)
                    except OSError: notice+=' Exportzeitpunkt konnte nicht gespeichert werden.'
                self.export_ready(data,f"garmin-training-{data['start']}-{data['end']}.json",notice)
            else: self.send_error(404)
        except AccountBindingError as exc:
            self.reply(page(str(exc)),403)
        except (ValueError, KeyError, UnicodeError) as exc:
            if isinstance(exc, json.JSONDecodeError): msg='Ungültige JSON-Datei.'
            elif action_safe(self.path)=='export' and locals().get('fields',{}).get('mode')=='incremental' and type(exc) is ValueError: msg='Kurzexport nicht möglich. Bitte Zeitraum manuell wählen.'
            elif action_safe(self.path) in ('preview','change_preview','change_commit','calendar_export') and type(exc) is ValueError: msg='Kalenderänderung abgelehnt: '+str(exc)
            elif action_safe(self.path) in ('preview','export','commit') and isinstance(exc,ValueError) and type(exc) is ValueError: msg='Eingabe oder Verbindung ungültig. Datum, Dateiformat und Anmeldung prüfen.'
            else: msg='Eingabe oder Anmeldung fehlgeschlagen. Bitte prüfen.'
            self.reply(page(msg),400)
        except Exception as exc:
            self.reply(page('Vorgang fehlgeschlagen: '+type(exc).__name__+'. Garmin-Verbindung bzw. Importprotokoll prüfen.'),502)


def prune_downloads():
    now=time.monotonic()
    for token,item in list(downloads.items()):
        if item[2]<=now: del downloads[token]

def record_batch(report,total,result):
    summary=summary_html(report,total)
    try:
        state=read_state(STATE)
        history=state.setdefault('history',[])
        history.append({'at':datetime.now().astimezone().isoformat(timespec='minutes'),'summary':summary,'messages':result})
        state['history']=history[-100:]
        save_state(STATE,state)
    except (ValueError,OSError):
        summary+=' – Importhistorie konnte nicht gespeichert werden. Importprotokoll prüfen.'
    return summary+'\n'+'\n'.join(result)

def action_safe(path):
    return urlsplit(path).path.strip('/')


if __name__=='__main__':
    init_data()
    print('Garmin Training Bridge: Ingress-Port 8099; kein veröffentlichter Host-Port.',flush=True)
    BridgeServer(('0.0.0.0',8099),Handler).serve_forever()  # nosec B104 - ingress-only, checked peer IP
