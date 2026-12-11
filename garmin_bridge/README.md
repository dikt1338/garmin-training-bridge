# Garmin Training Bridge

App für Home Assistant OS. Ingress-Weboberfläche mit Garmin-Login inklusive MFA, Vorschau und Bestätigung von strukturierten Radworkouts, optionaler Kalenderterminierung, JSON-Export von Trainingsdaten. Kein Home-Assistant-API-Token, keine veröffentlichten Ports. Nur Ingress aus 172.30.32.2 wird akzeptiert.

## Bedienung

1. App installieren und starten, Weboberfläche öffnen.
2. Mit Garmin anmelden; ggf. Sicherheitscode eingeben. Das Passwort wird nicht dauerhaft gespeichert. Die Garmin-Bibliothek speichert lokale Sitzungstokens unter /data/garmin_tokens (vertraulich; auch in Backups).
3. Verbindung testen. Beispieldatei laden und wieder hochladen. Vorschau prüfen und bestätigen. Das Beispiel wird nur in der Trainingsbibliothek angelegt, nicht im Kalender.
4. Garmin Connect prüfen und Edge synchronisieren. Anschließend echte Trainingspläne importieren.
5. Exportzeitraum wählen und JSON herunterladen. Die Datei enthält persönliche Trainings-/Gesundheitsdaten; vor Weitergabe prüfen. Aktivitäten werden ohne GPS-Routen und Namen exportiert, andere Garmin-Metriken werden weitgehend unverändert übernommen und können Kontokennungen enthalten. Teilergebnisse sind möglich (errors).

## Trainingsplanformat

schema_version: 1, workouts als Liste. Jeder Eintrag: name (max. 60 Zeichen), date (ISO YYYY-MM-DD oder null), description (optional), steps als Liste. Jeder Schritt: kind (warmup, interval, recovery, cooldown), seconds (positive ganze Sekunden), watts (zwei ganze absolute Wattwerte, oder null für freie Fahrt). Wiederholungen werden als einzelne Schritte ausgeschrieben. Maximal 60 Workouts, 100 Schritte je Workout und 12 Stunden je Workout. Keine automatische FTP-Anpassung. Gleiches Workout mit einem anderen Datum wird erneut terminiert; ursprüngliche Termine werden nicht gelöscht. Verschieben erfolgt in Garmin Connect.

```json
{"schema_version":1,"workouts":[{"name":"TEST – 10 min locker","date":null,"steps":[{"kind":"warmup","seconds":180,"watts":[100,130]},{"kind":"interval","seconds":300,"watts":[140,160]},{"kind":"cooldown","seconds":120,"watts":[90,120]}]}]}
```

## Grenzen und Wiederholung

Inoffizielle Garmin-API (garminconnect[workout] 0.3.22). Garmin kann Anmeldung, Datenschnittstellen und Schreibfunktionen ändern. Kein direkter Zugriff aus ChatGPT. Kein Eingriff in Garmin Coach, keine automatischen Planänderungen. Verbindliche Importe erst nach Vorschau. Die lokale Importhistorie verhindert das erneute Anlegen desselben Inhalts bzw. Datums innerhalb dieses App-Datenbestands, aber erkennt keine manuell angelegten/geänderten/gelöschten Einträge. Sie ist kontobezogen gedacht: diese App nur mit einem Garmin-Konto verwenden. Bei unklaren Schreibfehlern erfolgt bewusst kein automatischer Retry; zuerst in Garmin prüfen. Falls ein Import endgültig nicht stattgefunden hat, kann der betroffene lokale Eintrag nach Sicherung manuell aus /data/imports.json entfernt werden (App vorher stoppen). Echte Anmeldung und Live-Upload sind noch nicht getestet.
