# Garmin Training Bridge

App für Home Assistant OS. Ingress-Weboberfläche mit Garmin-Login inklusive MFA, Vorschau und Bestätigung von strukturierten Radworkouts, optionaler Kalenderterminierung, JSON-Export von Trainingsdaten. Kein Home-Assistant-API-Token, keine veröffentlichten Ports. Nur Ingress aus 172.30.32.2 wird akzeptiert.

## Bedienung

1. App installieren und starten, Weboberfläche öffnen.
2. Mit Garmin anmelden; ggf. Sicherheitscode eingeben. Das Passwort wird nicht dauerhaft gespeichert. Die Garmin-Bibliothek speichert lokale Sitzungstokens unter /data/garmin_tokens (vertraulich; auch in Backups).
3. Verbindung testen. Beispieldatei laden und wieder hochladen. Vorschau prüfen und bestätigen. Das Beispiel wird nur in der Trainingsbibliothek angelegt, nicht im Kalender.
4. Garmin Connect prüfen und Edge synchronisieren. Anschließend echte Trainingspläne importieren.
5. Exportzeitraum wählen und JSON herunterladen. Die Datei enthält persönliche Trainings-/Gesundheitsdaten; vor Weitergabe prüfen. Aktivitäten werden ohne GPS-Routen und Namen exportiert; ab 0.3.1 sind persönliche Aktivitätsnotizen enthalten, andere Garmin-Metriken werden weitgehend unverändert übernommen und können Kontokennungen enthalten. Teilergebnisse sind möglich (errors).

## Trainingsplanformat

schema_version: 1, workouts als Liste. Jeder Eintrag: name (max. 60 Zeichen), date (ISO YYYY-MM-DD oder null), description (optional), steps als Liste. Jeder Schritt: kind (warmup, interval, recovery, cooldown), seconds (positive ganze Sekunden), watts (zwei ganze absolute Wattwerte, oder null für freie Fahrt). Wiederholungen werden als einzelne Schritte ausgeschrieben. Maximal 60 Workouts, 100 Schritte je Workout und 12 Stunden je Workout. Keine automatische FTP-Anpassung. Gleiches Workout mit einem anderen Datum wird erneut terminiert; ursprüngliche Termine werden nicht gelöscht. Verschieben ist ab Version 0.2 auch mit einer Änderungsdatei möglich.

```json
{"schema_version":1,"workouts":[{"name":"TEST – 10 min locker","date":null,"steps":[{"kind":"warmup","seconds":180,"watts":[100,130]},{"kind":"interval","seconds":300,"watts":[140,160]},{"kind":"cooldown","seconds":120,"watts":[90,120]}]}]}
```

## Grenzen und Wiederholung

Inoffizielle Garmin-API (garminconnect[workout] 0.3.22). Garmin kann Anmeldung, Datenschnittstellen und Schreibfunktionen ändern. Kein direkter Zugriff aus ChatGPT. Kein Eingriff in Garmin Coach, keine automatischen Planänderungen. Verbindliche Importe erst nach Vorschau. Die lokale Importhistorie verhindert das erneute Anlegen desselben Inhalts bzw. Datums innerhalb dieses App-Datenbestands, aber erkennt keine manuell angelegten/geänderten/gelöschten Einträge. Sie ist kontobezogen gedacht: diese App nur mit einem Garmin-Konto verwenden. Bei unklaren Schreibfehlern erfolgt bewusst kein automatischer Retry; zuerst in Garmin prüfen. Falls ein Import endgültig nicht stattgefunden hat, kann der betroffene lokale Eintrag nach Sicherung manuell aus /data/imports.json entfernt werden (App vorher stoppen). Anmeldung, Import und Edge-Synchronisation wurden mit Version 0.1 praktisch bestätigt. Kalenderexport und Ersetzen eines Kalendereintrags wurden mit 0.2 am echten Garmin-Konto bestätigt. Die neuen Laufworkouts und erweiterten Fremdplan-Details in 0.3 benötigen noch einen Live-Test.


## Kalenderänderungen (0.2)

Export enthält planned_workouts: start, end, entries und errors für heute bis 90 Tage in die Zukunft. Auch separat exportierbar. schedule_id ist die ID des Kalendereintrags, workout_id die ID der Vorlage. Nur managed=true ist für Änderungen zugelassen: zukünftige, im lokalen Importprotokoll eindeutig zugeordnete Bridge-Workouts, keine Garmin-Coach- oder anderen Trainingspläne. Keine Änderung absolvierter Aktivitäten, keine Bibliothekslöschung. Export enthält für alle gelieferten Einträge nach Möglichkeit Sportart, Dauer und originale Garmin-Workoutschritte.

Schema 1 bleibt unverändert. Schema 2 und Schema 1 werden über dasselbe Importformular automatisch erkannt. Beispiele (IDs und Datum unbedingt durch echte Exportwerte ersetzen):

```json
{"schema_version":2,"changes":[{"op":"move","schedule_id":123,"workout_id":456,"date":"2026-12-21","new_date":"2026-12-22"},{"op":"remove","schedule_id":124,"workout_id":457,"date":"2026-12-23"},{"op":"replace","schedule_id":125,"workout_id":458,"date":"2026-12-24","workout":{"name":"TL Grundlage V4","date":"2026-12-24","steps":[{"kind":"interval","seconds":3600,"watts":[150,180]}]}},{"op":"add","workout":{"name":"TL Zusatz","date":"2026-12-25","steps":[{"kind":"interval","seconds":1800,"watts":[130,150]}]}}]}
```

Bei replace wird zuerst ein neues Workout mit neuem bzw. am Datum unbenutztem Inhalt eingeplant, live geprüft und erst dann der alte Termin entfernt. Alte Vorlage bleibt in der Bibliothek. Datum bleibt gleich; eine spätere Verschiebung benötigt einen neuen Export. Bei move bleibt die Vorlage unverändert. Bei remove bleibt die Vorlage erhalten. add funktioniert wie Schema 1, aber nur für zukünftige Termine. Maximal 60 Änderungen. Die aktuelle Zuordnung wird vor Bestätigung erneut geprüft; keine automatischen Retries bei unklaren Schreibvorgängen. Mehrere Änderungen sind keine atomare Transaktion; bei Fehler wird gestoppt, vorherige Schritte bleiben bestehen. Das Importprotokoll enthält unter __calendar_changes__ den Verlauf und gegebenenfalls pending. Bei pending: Garmin prüfen, Protokoll sichern und bei Bedarf nach manueller Klärung App stoppen und betroffenen Journal-Eintrag bzw. Importstatus korrigieren; kein blindes Wiederholen. Manuell geänderte alte Termine bleiben aus Sicherheitsgründen nicht verwaltbar, bis die lokale Zuordnung geklärt ist.


## Version 0.3

Ein gemeinsamer Import für Schema 1 und 2, automatische Erkennung, grafische Vorschau, kompakte Navigation. Bisherige Rad-JSONs und Importprotokolle bleiben kompatibel. Optionales Workoutfeld sport: cycling (Standard) oder running. Pro zeitbasiertem Schritt genau ein Ziel: watts [W,W], heart_rate [bpm,bpm], hr_zone 1–5 (Garmin-Sportzonen), pace [s/km,s/km] von schnell nach langsam, oder kein Ziel (Feld weglassen/null). Pace wird vor Garmin-Upload in m/s konvertiert. Andere Sportarten nur Export. Beispiel Lauf:

```json
{"schema_version":1,"workouts":[{"sport":"running","name":"GA1 45 min","date":null,"steps":[{"kind":"warmup","seconds":600},{"kind":"interval","seconds":1500,"hr_zone":2},{"kind":"cooldown","seconds":600}]}]}
```

Kalenderexport der kommenden 90 Tage umfasst auch nicht verwaltete Workouts und adaptive Pläne, soweit Garmin diese liefert. Fehlende Details werden als details_available=false bzw. errors gekennzeichnet. Keine Änderung fremder Pläne oder absolvierter Aktivitäten. Keine Garantie, dass Garmin noch nicht berechnete adaptive Workouts oder andere Kalenderelemente liefert. Bei Schema 2 bleiben alle Schutzmechanismen aus 0.2 bestehen. Laufworkouts aus der Bridge werden genauso verwaltet wie Radworkouts.

## Version 0.3.1 – subjektive Aktivitätsbewertungen

Der normale Aktivitätsexport enthält zusätzlich, sofern in der Garmin-Aktivitätsliste geliefert:

| Originalfeld | Bedeutung | Garmin-Originalformat |
| --- | --- | --- |
| directWorkoutRpe | Subjektive Belastung (RPE) | Zahl: 10–100 entspricht 1–10 (durch 10 teilen) |
| directWorkoutFeel | Subjektives Gefühl (Self Evaluation) | Zahl: 0 = sehr schwach, 25 = schwach, 50 = normal, 75 = stark, 100 = sehr stark |
| description | Eigene Aktivitätsnotizen | Freitext, unverändert |

Alle Werte werden unverändert übernommen, auch 0, null und leere Zeichenketten. Nicht gelieferte Felder bleiben abwesend; fehlende/null-Werte sind keine Bewertung. Keine Umrechnung oder Ergänzung geschätzter Werte. Unbekannte Originalwerte bleiben ebenfalls erhalten. Notizen können sensible oder identifizierende Angaben enthalten; Export vor Weitergabe prüfen. Keine Veröffentlichung persönlicher Daten im Repository.

Die gepinnte Bibliothek garminconnect 0.3.22 liefert über get_activities_by_date die unveränderten paginierten JSON-Aktivitätszeilen. Die Bridge erweitert ausschließlich die Feldliste; keine zusätzlichen Detailabfragen oder Retries, bestehendes Rate-Limit-Verhalten bleibt unverändert. Export-schema_version bleibt 1; Import-Schemata 1/2, Kalender, GUI und lokale Daten bleiben unverändert. Falls Garmin die Felder nicht in der Liste liefert, werden sie nicht separat abgefragt. Live-Verfügbarkeit auf dem eigenen Konto ist noch zu bestätigen; automatisierte Tests verwenden synthetische Daten.

Referenzen: [python-garminconnect 0.3.22](https://github.com/cyberjunky/python-garminconnect/blob/0.3.22/garminconnect/api/activities.py), [Garmin Personal API](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/), [garminconnect-js – Bewertungsformat](https://github.com/DynamicsNinja/garminconnect-js/blob/main/AGENTS.md).

## Version 0.3.2 – Bewertungsabfragen

Der Originalexport im Live-Test enthielt Notizen mit korrektem UTF-8, aber keine RPE-/Feeling-Werte. Fehlende oder null-Bewertungen werden deshalb nach dem regulären Export einschließlich Kalender über `get_activity(id).summaryDTO` ergänzt. Vorhandene numerische Listenwerte (auch 0) behalten Vorrang. Nur die beiden Bewertungsfelder werden übernommen; keine Detaildaten, GPS-Strecken oder weiteren personenbezogenen Felder werden exportiert oder zwischengespeichert.

Maximal 20 zusätzliche Zusammenfassungsabfragen je Export, neueste Aktivitäten zuerst. Ein Sitzungscache (maximal 1000 Aktivitäten, bei vollständigen Bewertungen 60 Minuten, sonst 5 Minuten) vermeidet erneute Abfragen. Abmeldung/Neustart leert den Cache. Fehler werden nicht gecacht. Bei Rate-Limit keine weiteren API-Aufrufe innerhalb dieses Exports; Teilresultate bleiben erhalten. Fehler und zurückgestellte Abfragen erscheinen unter errors.activity_ratings. Bei größeren Exporten ggf. kürzere Zeiträume exportieren. Die Bereitstellung der Felder durch Garmin muss noch am realen Konto bestätigt werden.

Quelle: [get_activity der gepinnten Bibliothek](https://github.com/cyberjunky/python-garminconnect/blob/0.3.22/garminconnect/api/activities.py), [Bewertungsfelder in summaryDTO](https://github.com/DynamicsNinja/garminconnect-js/blob/main/AGENTS.md). Export- und Import-Schemata bleiben unverändert.


## Version 0.4.0 – Export und Import
- Nach einem Export erscheint eine HTML-Ergebnisseite. Die JSON-Datei wird per separatem GET als `application/octet-stream` mit `Content-Disposition: attachment` und dem .json-Dateinamen ausgeliefert. Im Browser/Companion-App aktiv auf „JSON-Datei herunterladen“ tippen. Wenn das Gerät die Web Share API für Dateien unterstützt, steht zusätzlich „Datei teilen / in Dateien sichern“ bereit. Der tatsächliche native Download hängt vom WebView und seinen Berechtigungen ab; auf der realen Companion-App testen. Alle Dateien bleiben lokal hinter Ingress, Download-Token 15 Minuten gültig, maximal drei Dateien/64 MiB im RAM, gelöscht bei Abmeldung oder Neustart.
- Der optionale Kurzexport beginnt am **letzten erfolgreich abgerufenen Aktivitäts-Exportenddatum inklusive dieses Tages**, um nachträglich synchronisierte Aktivitäten nicht zu verlieren. Keine automatische Übertragung; freier Zeitraum bleibt; keine Fortschreibung bei fehlender Aktivitätsliste oder erkanntem Rate-Limit. Fehlende optionale Metriken bleiben als Teilresultat im JSON sichtbar. Abgleich per activityId; Zeitraum maximal 184 Tage. App-Status lokal in /data/app_state.json; Abmeldung löscht den Exportzeitpunkt.
- Export-Schema 1 bleibt kompatibel. Neue Felder: `ftp_current` und `ftp_history` enthalten die Originalantworten der dedizierten Rad-FTP-Endpunkte `get_cycling_ftp()` und `get_functional_threshold_power_range(start,end,sport="CYCLING",aggregation="daily")` der gepinnten Bibliothek 0.3.22. Fehlende Werte nicht aus anderen Kennzahlen schätzen.
- `plan_actual`: historische Kalendertage in 31-Tage-Blöcken, max. 6 Abfragen pro Export, zusätzlich bisherige lokale Bridge-Termine (Quelle `bridge_ledger_unverified` ohne live bestätigte Zuordnung). `calendar_coverage` listet erfolgreich gelesene Zeiträume. Pro Zeile geplante Dauer, mögliche Aktivitäts-ID, tatsächliche Dauer, Differenz und Datum. `garmin_id` = eindeutige explizite Garmin-ID; `date_sport_candidate` = lediglich mögliche 1:1-Zuordnung per Datum/Sport; `ambiguous` / `unmatched` = offen, nicht automatisch ausgefallen. Keine Bewertung der Intervalltreue, keine Änderung an Garmin. `unmatched_activity_ids` enthält weitere Aktivitäten. Garmin liefert historische Termine/IDs evtl. nicht vollständig.
- Vorher-Nachher: vor Bestätigung des Ersatzes wird das alte Profil lesend abgefragt (maximal 20 verschiedene Workouts). Nur flache zeitbasierte Profile mit unterstützten Zieltypen werden grafisch angezeigt; unbekannte Schritte/Ziele nicht erfunden. Gemeinsame Zeit-/Zielskala bei gleicher Zieleinheit.
- Zusammenfassung zählt hinzugefügt/ersetzt/verschoben/entfernt/Bibliothek/bereits vorhanden/unklar/nicht ausgeführt. Lokale Historie der letzten 100 Importvorgänge; bisheriges Sicherheitsprotokoll bleibt erhalten und ist weiter separat herunterladbar. Kein automatischer Wiederholungsversuch bei unklarem Garmin-Schreibvorgang. Keine Rückgängig-Funktion, Sensoren oder geplanten Exporte.

Quelle FTP: https://github.com/cyberjunky/python-garminconnect/blob/0.3.22/garminconnect/api/metrics.py

## Version 0.4.1 – Security Hardening

Vor dem Update ein geschütztes Home-Assistant-Backup anlegen. Beim ersten Öffnen der App die einmalige Zuordnung ausdrücklich mit dem bisherigen HA-Benutzer bestätigen; dieser bleibt allein zugriffsberechtigt. Fehlende Ingress-Benutzer-ID wird abgelehnt. Bei alten Installationen ohne bereits gespeicherte Garmin-Kontobindung muss das bisherige Garmin-Konto verwendet werden. Die erste verifizierte Garmin-Profil-ID wird gebunden; ein anderes Konto wird abgelehnt und dessen lokaler Token entfernt. Die Dateien imports.json und app_state.json bleiben erhalten. auth.json enthält die lokale Eigentümerzuordnung und einen Hash der Profil-ID. Keine automatische Kontomigration bei verlorenem Token; der Eigentümer muss bei der erstmaligen Zuordnung das bisherige Konto sicherstellen.

Der Container startet kurz als Root ausschließlich zur Rechte-Migration der bekannten App-Dateien und des Tokenordners; danach läuft der Webserver als UID/GID 10001 ohne Root. Andere Dateien unter /data werden nicht verändert. Symlinks und Hardlinks in den migrierten Dateien werden abgelehnt. Alte Backups nur geschützt aufbewahren. Login und MFA zusammen maximal fünf Versuche pro zehn Minuten; MFA nach einem fehlgeschlagenen Code neu beginnen. CSRF bei Login/MFA/Logout und Zuordnung erneuert. Socket-Timeout 15 Sekunden; ein langer Garmin-Aufruf kann die Einzelthread-App weiterhin blockieren. Ingress bleibt relativ adressiert; Same-Origin-Framing ist erlaubt. Download-Dateien und Vorschauen werden auch im Leerlauf entfernt. Der Mobil-Download bleibt unverändert. Kontokennungen wie userId, userProfilePk und Profilname werden aus den Exporten entfernt; Aktivitäts-, Workout-, Kalender- und Geräte-IDs bleiben für die Zuordnung erhalten. Notizen können weiterhin sensible Daten enthalten.

CI prüft den Datenbestand mit synthetischen Testdaten, Python-Quellcode, tatsächlich installierte Abhängigkeiten, Secrets im Arbeitsbaum und bekannte behebbare HIGH/CRITICAL-Container-CVEs. Nicht behebbare Container-CVEs müssen separat bewertet werden. Keine Live-Zugriffe auf Garmin oder Home Assistant in der CI.

Laufzeitabhängigkeiten sind vollständig mit Paketversionen und SHA-256-Wheel-Hashes in requirements.lock.txt festgeschrieben. Das Multi-Architektur-Basisimage ist per Manifest-Digest fixiert. Der Build akzeptiert nur gehashte Wheels; pip, setuptools/wheel (falls vorhanden) und ensurepip werden nach dem Installieren entfernt. Die CI inventarisiert die tatsächlich verbleibenden Pakete per importlib.metadata. Neue Abhängigkeiten oder Dependabot-Updates müssen requirements.txt und requirements.lock.txt konsistent halten und die CI bestehen. Docker-Basisimage-Updates müssen ebenfalls geprüft werden.
