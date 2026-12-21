import os
import json
import hmac
import secrets
import time
from datetime import date, timedelta
from pathlib import Path
from html import escape
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
from bridge import validate_plan, import_plan, export_data, enrich_activity_ratings
from calendar_bridge import validate_changes, calendar_export, preflight, apply_changes
from ui import CSS, workout_card, change_card

DATA = Path(os.environ.get('BRIDGE_DATA','/data'))
TOKENS = DATA / 'garmin_tokens'
LEDGER = DATA / 'imports.json'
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
    login = form('logout','<button class="secondary">Lokal abmelden</button>') if connected else form('login','<label>E-Mail<input type="email" name="email" required autocomplete="username"></label><label>Passwort<input type="password" name="password" required autocomplete="current-password"></label><button>Anmelden</button>')
    if mfa_pending:
        login += form('mfa','<label>Garmin-Sicherheitscode<input name="code" required inputmode="numeric" autocomplete="one-time-code"></label><button>Bestätigen</button>')
    status='Sitzung vorhanden' if connected else 'Nicht angemeldet'
    account=form('check','<button class="secondary">Verbindung testen</button>') if connected else ''
    return f'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Garmin Training Bridge</title><style>{CSS}</style></head><body><main>
<header><div><h1>Garmin Training Bridge</h1><small>Home Assistant · 0.3.3</small></div><span class="pill">{status}</span></header>
<nav aria-label="Navigation"><a href="#import">Import</a><a href="#export">Export</a><a href="#konto">Konto &amp; Protokoll</a></nav>
{f'<div class="status" role="status">{escape(message)}</div>' if message else ''}{detail}
<section id="import"><h2>Training importieren</h2><p class="muted">Neue Trainings und Kalenderänderungen. Die Datei wird automatisch erkannt und vor dem Schreiben angezeigt.</p>{form('preview','<label>JSON-Datei<input type="file" name="file" accept=".json,application/json" required></label><button>Vorschau öffnen</button>',True)}<div class="actions"><a href="example">Beispiel Rad</a><a href="example-run">Beispiel Lauf</a></div></section>
<section id="export"><h2>Trainingsdaten exportieren</h2><p class="muted">Absolvierte Aktivitäten aller Sportarten, Belastung, Erholung und geplante Trainings der nächsten 90 Tage.</p>{form('export',f'<div class="grid"><label>Von<input type="date" name="start" value="{today-timedelta(days=55)}" required></label><label>Bis<input type="date" name="end" value="{today}" required></label></div><button>Trainingsdaten herunterladen</button>')}{form('calendar_export','<button class="secondary">Nur Kalender herunterladen</button>')}<small>Die Dateien können persönliche Gesundheits- und Kontodaten enthalten.</small></section>
<section id="konto"><h2>Konto &amp; Protokoll</h2><p class="muted">{status}. Verbindung wird bei Zugriff geprüft.</p><div class="actions">{account}{login}</div><details><summary>Importprotokoll &amp; Sicherheit</summary><p>Unklare Schreibvorgänge zuerst in Garmin prüfen. Keine automatische Wiederholung.</p><a href="ledger">Importprotokoll herunterladen</a></details></section>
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
    return {k:v[-1] for k,v in parse_qs(raw.decode('utf-8'),max_num_fields=20).items()}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def authorized(self):
        if self.client_address[0] != '172.30.32.2' and not (os.environ.get('BRIDGE_TEST_LOCAL') == '1' and self.client_address[0]=='127.0.0.1'):
            self.send_error(403)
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
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'")
        if filename: self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def json_download(self, obj, filename):
        self.reply(json.dumps(obj,ensure_ascii=False,indent=2,default=str),typ='application/json',filename=filename)

    def do_GET(self):
        if not self.authorized(): return
        path=urlsplit(self.path).path.rstrip('/')
        if path == '': self.reply(page())
        elif path == '/example': self.json_download(example(),'test-workout.json')
        elif path == '/example-run': self.json_download(example_run(),'test-run.json')
        elif path == '/ledger': self.json_download(read_ledger(),'import-log.json')
        else: self.send_error(404)

    def do_POST(self):
        global client, mfa_pending, preview
        if not self.authorized(): return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0 < n <= MAX_BODY:
                self.reply(page('Datei fehlt oder größer als 2 MB.'),413); return
            self.connection.settimeout(30)
            fields=parse_form(self.headers.get('Content-Type',''),self.rfile.read(n))
            csrf=fields.get('csrf','')
            if not isinstance(csrf,str) or not hmac.compare_digest(csrf,CSRF):
                self.reply(page('Sicherheitsprüfung fehlgeschlagen. Seite neu laden.'),403); return
            action=urlsplit(self.path).path.strip('/')
            if action=='login':
                if (TOKENS/'garmin_tokens.json').exists() or client is not None:
                    raise ValueError('Vorhandene Sitzung zuerst lokal abmelden.')
                from garminconnect import Garmin
                mfa_pending=None
                g=Garmin(fields['email'],fields['password'],return_on_mfa=True)
                result=g.login(str(TOKENS))
                if isinstance(result,tuple) and result[0]=='needs_mfa':
                    mfa_pending=(g,result[1],time.monotonic())
                    self.reply(page('Garmin verlangt einen Sicherheitscode.'))
                else:
                    client=g
                    self.reply(page('Anmeldung erfolgreich.'))
            elif action=='mfa':
                if mfa_pending is None or time.monotonic()-mfa_pending[2]>600:
                    mfa_pending=None; raise ValueError('Sicherheitscode-Sitzung abgelaufen. Erneut anmelden.')
                g,state,_=mfa_pending
                g.resume_login(state,fields['code'])
                client=g; mfa_pending=None
                self.reply(page('Anmeldung erfolgreich.'))
            elif action=='logout':
                client=None; mfa_pending=None; preview=None
                rating_cache.clear()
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
                    cards=''.join(change_card(c,label) for c,label in zip(items,labels))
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
                result=import_plan(g,items,ledger,lambda:save_ledger(ledger))
                self.reply(page('\n'.join(result)))
            elif action=='change_commit':
                if preview is None or preview[3]!='change' or time.monotonic()-preview[2]>900 or fields.get('nonce')!=preview[0] or fields.get('confirm')!='yes':
                    raise ValueError('Vorschau abgelaufen oder nicht bestätigt.')
                changes=preview[1]; preview=None
                ledger=read_ledger()
                result=apply_changes(garmin(),changes,ledger,lambda:save_ledger(ledger))
                self.reply(page('\n'.join(result)))
            elif action=='calendar_export':
                data={'schema_version':1,'planned_workouts':calendar_export(garmin(),read_ledger())}
                self.json_download(data,f"garmin-calendar-{date.today().isoformat()}.json")
            elif action=='export':
                g=garmin()
                data=export_data(g,fields['start'],fields['end'])
                if 'remaining' not in data['errors']:
                    try:
                        data['planned_workouts']=calendar_export(g,read_ledger())
                    except Exception as exc:
                        data['errors']['planned_workouts']=type(exc).__name__
                    enrich_activity_ratings(g,data,rating_cache)
                self.json_download(data,f"garmin-training-{data['start']}-{data['end']}.json")
            else: self.send_error(404)
        except (ValueError, KeyError, UnicodeError) as exc:
            if isinstance(exc, json.JSONDecodeError): msg='Ungültige JSON-Datei.'
            elif action_safe(self.path) in ('preview','change_preview','change_commit','calendar_export') and type(exc) is ValueError: msg='Kalenderänderung abgelehnt: '+str(exc)
            elif action_safe(self.path) in ('preview','export','commit') and isinstance(exc,ValueError) and type(exc) is ValueError: msg='Eingabe oder Verbindung ungültig. Datum, Dateiformat und Anmeldung prüfen.'
            else: msg='Eingabe oder Anmeldung fehlgeschlagen. Bitte prüfen.'
            self.reply(page(msg),400)
        except Exception as exc:
            self.reply(page('Vorgang fehlgeschlagen: '+type(exc).__name__+'. Garmin-Verbindung bzw. Importprotokoll prüfen.'),502)


def action_safe(path):
    return urlsplit(path).path.strip('/')


if __name__=='__main__':
    init_data()
    print('Garmin Training Bridge: Ingress-Port 8099; kein veröffentlichter Host-Port.',flush=True)
    HTTPServer(('0.0.0.0',8099),Handler).serve_forever()
