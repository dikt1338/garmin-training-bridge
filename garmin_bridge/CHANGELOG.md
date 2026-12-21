# Changelog

## 0.4.1
- Sicherheitsrelease: Dienst läuft nach einmaliger Datenmigration ohne Root-Rechte.
- Einmalige Zuordnung zum Home-Assistant-Benutzer und verifizierten Garmin-Profil; bestehende Historie bleibt erhalten.
- CSRF-Rotation, einmalige MFA-Challenge, Anmeldelimit, HTTP-Timeout, Same-Origin-Framing, regelmäßige RAM-Cache-Bereinigung.
- Nicht benötigte Kontokennungen aus Exporten entfernen; Trainings- und Gerätezuordnungen bleiben kompatibel.
- Vollständig versions- und hashgepinntes Python-Lockfile, Basisimage-Digest; nicht benötigte Build-Werkzeuge aus dem Laufzeitimage entfernt.
- Security-CI mit Python-Quellcode-, Abhängigkeits-, Secret- und Container-Scans; gepinnte GitHub Actions und Dependabot.

## 0.4.0
- Mobile JSON-Downloads: nach Erstellung separater Download-Link (GET, Dateianhang mit Dateinamen), optional natives Teilen einer Datei auf unterstützten Mobilgeräten.
- Importzusammenfassung und lokale Importhistorie; sichtbare Fortschrittsanzeige während langer Vorgänge.
- Grafischer Vorher-Nachher-Vergleich für unterstützte Trainingsprofile; unbekannte alte Profile werden nicht geschätzt.
- Soll-Ist-Abgleich im JSON mit eindeutigen IDs oder gekennzeichneten möglichen Zuordnungen nach Sport/Datum; keine automatische Bewertung der Trainingsqualität.
- Optionaler Export ab dem letzten erfolgreichen Aktivitätsexport, inklusive des letzten Tages. Freie Zeitraumwahl bleibt.
- Aktuelle Rad-FTP und FTP-Historie über die dafür vorgesehenen Garmin-Endpunkte, soweit verfügbar.
- Enthält die zuvor vorbereiteten deutschen Erfolgsmeldungen und das App-Icon aus 0.3.3.

## 0.3.3
- Verständliche deutsche Rückmeldungen zu Trainingsimport und Kalenderänderungen mit Datum und Trainingsname statt technischer Statuscodes.
- Eigenes App-Icon für Home Assistant.

## 0.3.2
- Fehlende subjektive Bewertungen (RPE und Trainingsgefühl) aus Aktivitätszusammenfassungen ergänzen.
- Begrenzte Zusatzabfragen, Sitzungscache und Abbruch bei Rate-Limit; Fehler als Teilresultat.
- Versionsanzeige und Container-Metadaten an die App-Version angeglichen.
- Automatisierte Regressionstests und technische Dokumentation ergänzt.

## 0.3.1
- Subjektive Aktivitätsbewertungen und persönliche Notizen aus den vorhandenen Aktivitätslisten exportieren.

## 0.3.0
- Strukturierte Lauftrainings mit Herzfrequenz-, HF-Zonen- und Pace-Zielen.
- Sportartenübergreifender Export, erweiterte Kalenderdetails und einheitliche grafische Vorschau.

## 0.2.0
- Kalenderexport und bestätigte Kalenderänderungen (verschieben, entfernen, ersetzen, hinzufügen).
- Schutz nicht verwalteter Trainings und Vermeidung doppelter Importe.

## 0.1.0
- Erste veröffentlichte App für Home Assistant OS mit Garmin-Anmeldung, JSON-Export sowie Radtrainingsimport mit Vorschau und Bestätigung.
