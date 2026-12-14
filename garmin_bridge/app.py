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
from bridge import validate_plan, import_plan, export_data
from calendar_bridge import validate_changes, calendar_export, preflight, apply_changes

DATA = Path(os.environ.get('BRIDGE_DATA','/data'))
TOKENS = DATA / 'garmin_tokens'
LEDGER = DATA / 'imports.json'
MAX_BODY = 2 * 1024 * 1024
CSRF = secrets.token_urlsafe(32)
client = None
mfa_pending = None
preview = None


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
    return f'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Garmin Training Bridge</title><style>
:root{{color-scheme:light dark;font-family:system-ui,sans-serif}}body{{margin:0;background:Canvas;color:CanvasText}}main{{max-width:760px;margin:auto;padding:20px}}h1{{font-size:1.55rem;margin:0}}h2{{font-size:1.1rem;margin-top:0}}p{{line-height:1.5}}section{{border:1px solid #8885;border-radius:12px;padding:18px;margin:16px 0}}label{{display:block;margin:10px 0}}input{{display:block;box-sizing:border-box;width:100%;margin-top:5px;padding:10px;border:1px solid #888;border-radius:6px;background:Field;color:FieldText}}input[type=checkbox]{{display:inline;width:auto}}button{{background:#1476a8;color:white;border:0;border-radius:6px;font-weight:600;padding:11px 16px;cursor:pointer;margin-top:8px}}button.secondary{{background:#626b73}}a{{color:inherit}}small{{opacity:.75}}.status{{margin-top:14px;white-space:pre-wrap;overflow-wrap:anywhere;border-left:3px solid #1476a8;padding:12px}}table{{width:100%;border-collapse:collapse;font-size:.9rem}}td,th{{padding:8px 4px;border-bottom:1px solid #8885;text-align:left}}details{{margin-top:8px}}code{{overflow-wrap:anywhere}}</style></head><body><main><h1>Garmin Training Bridge</h1><p><small>Home Assistant · Version 0.2.0 · Lokaler Import / Export</small></p>
{f'<div class="status">{escape(message)}</div>' if message else ''}{detail}
<section><h2>1. Garmin-Konto</h2><p>{'Lokale Sitzung vorhanden (Verbindung beim nächsten Zugriff geprüft).' if connected else 'Nicht angemeldet.'}</p>{login}{form('check','<button class="secondary">Verbindung testen</button>') if connected else ''}</section>
<section><h2>2. Trainingsplan importieren</h2><p>JSON-Datei auswählen, prüfen und anschließend ausdrücklich nach Garmin übertragen. Ein Datum ist optional.</p>{form('preview','<label>Trainingsdatei<input type="file" name="file" accept=".json,application/json" required></label><button>Vorschau</button>',True)}<p><a href="example">Beispieldatei herunterladen</a></p></section>
<section><h2>3. Kalender ändern (nur Bridge-Workouts)</h2><p>Änderungsdatei (Schema 2) hochladen. Vorschau und Bestätigung erforderlich; nur zukünftige, eindeutig zugeordnete Termine.</p>{form('change_preview','<label>Änderungsdatei<input type="file" name="file" accept=".json,application/json" required></label><button>Änderungen prüfen</button>',True)}{form('calendar_export','<button class="secondary">Kalender separat exportieren (90 Tage)</button>')}</section>
<section><h2>4. Trainingsdaten exportieren</h2><p>Aktivitäten, Belastung, HRV, Leistungskurve, VO₂max, Leistungszonen und Erholungsmetriken als JSON. Enthält persönliche Gesundheitsdaten; vor dem Teilen prüfen.</p>{form('export',f'<label>Von<input type="date" name="start" value="{today-timedelta(days=55)}" required></label><label>Bis<input type="date" name="end" value="{today}" required></label><button>JSON herunterladen</button>')}</section>
<section><h2>Importprotokoll</h2><p>Bereits bestätigte Importe werden nicht erneut gesendet. Unklare Schreibvorgänge nach einem Fehler müssen in Garmin geprüft werden.</p><a href="ledger">Lokales Importprotokoll herunterladen</a></section><small>Inoffizielle Garmin-Schnittstelle. Keine automatische Übertragung an ChatGPT. Kein öffentlicher Port.</small></main></body></html>'''


def example():
    return {'schema_version':1,'workouts':[{'name':'TEST – 10 min locker','date':None,'description':'Nur Funktionstest, nicht als Trainingsvorgabe.', 'steps':[{'kind':'warmup','seconds':180,'watts':[100,130]},{'kind':'interval','seconds':300,'watts':[140,160]},{'kind':'cooldown','seconds':120,'watts':[90,120]}]}]}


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
                (TOKENS/'garmin_tokens.json').unlink(missing_ok=True)
                self.reply(page('Lokale Anmeldung entfernt. Garmin-seitige Tokens werden nicht widerrufen.'))
            elif action=='check':
                garmin().get_training_status(date.today().isoformat())
                self.reply(page('Garmin-Verbindung erfolgreich geprüft.'))
            elif action=='preview':
                preview=None
                items=validate_plan(json.loads(fields['file'].decode('utf-8-sig')))
                nonce=secrets.token_urlsafe(24)
                preview=(nonce,items,time.monotonic(),'import')
                rows=''
                for w in items:
                    duration=sum(s['seconds'] for s in w['steps'])
                    steptext='; '.join(f"{s['seconds']} s: {s['watts'][0]}–{s['watts'][1]} W" if s['watts'] is not None else f"{s['seconds']} s: frei" for s in w['steps'])
                    rows+=f"<tr><td>{escape(w['date'] or 'Bibliothek')}</td><td>{escape(w['name'])}<details><summary>Schritte</summary>{escape(steptext)}</details></td><td>{duration//60}:{duration%60:02d} min</td></tr>"
                detail='<section><h2>Importvorschau</h2><table><tr><th>Datum</th><th>Workout</th><th>Dauer</th></tr>'+rows+'</table>'+form('commit',f'<input type="hidden" name="nonce" value="{nonce}"><label><input type="checkbox" name="confirm" value="yes" required> Diese Trainings in Garmin anlegen und gegebenenfalls terminieren.</label><button>Verbindlich importieren</button>')+'</section>'
                self.reply(page(f'{len(items)} Workouts geprüft. Noch nichts übertragen.',detail))
            elif action=='commit':
                if preview is None or preview[3]!='import' or time.monotonic()-preview[2]>900 or fields.get('nonce')!=preview[0] or fields.get('confirm')!='yes':
                    raise ValueError('Vorschau abgelaufen oder nicht bestätigt.')
                g=garmin(); items=preview[1]; preview=None
                ledger=read_ledger()
                result=import_plan(g,items,ledger,lambda:save_ledger(ledger))
                self.reply(page('\n'.join(result)))
            elif action=='change_preview':
                preview=None
                changes=validate_changes(json.loads(fields['file'].decode('utf-8-sig')))
                labels=preflight(garmin(),changes,read_ledger())
                nonce=secrets.token_urlsafe(24)
                preview=(nonce,changes,time.monotonic(),'change')
                rows=''.join(f"<tr><td>{escape(c['op'])}</td><td>{escape(label)}</td></tr>" for c,label in zip(changes,labels))
                detail='<section><h2>Änderungsvorschau</h2><table><tr><th>Aktion</th><th>Termin / Workout</th></tr>'+rows+'</table>'+form('change_commit',f'<input type="hidden" name="nonce" value="{nonce}"><label><input type="checkbox" name="confirm" value="yes" required> Diese Kalenderänderungen verbindlich durchführen.</label><button>Änderungen übernehmen</button>')+'</section>'
                self.reply(page(f'{len(changes)} Änderungen geprüft. Noch nichts geschrieben.',detail))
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
                try:
                    data['planned_workouts']=calendar_export(g,read_ledger())
                except Exception as exc:
                    data['errors']['planned_workouts']=type(exc).__name__
                self.json_download(data,f"garmin-training-{data['start']}-{data['end']}.json")
            else: self.send_error(404)
        except (ValueError, KeyError, UnicodeError) as exc:
            if isinstance(exc, json.JSONDecodeError): msg='Ungültige JSON-Datei.'
            elif action_safe(self.path) in ('change_preview','change_commit','calendar_export') and type(exc) is ValueError: msg='Kalenderänderung abgelehnt: '+str(exc)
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
