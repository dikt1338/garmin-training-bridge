# Garmin Training Bridge – Home Assistant App Repository

Kleine lokale Brücke zwischen einem ChatGPT-Trainingsplan und Garmin Connect. Geeignet für HAOS amd64 und aarch64. Installation aus Quellcode, kein vorgebautes Image erforderlich.

## Installation

1. Home Assistant: Einstellungen → Apps (früher Add-ons) → App installieren → Menü ⋮ → Repositories.
2. URL https://github.com/dikt1338/garmin-training-bridge hinzufügen.
3. Garmin Training Bridge auswählen, installieren, starten, Weboberfläche öffnen. Optional in Seitenleiste anzeigen.
4. Siehe [App-Anleitung](garmin_bridge/README.md). Zuerst ein Testworkout ohne Datum importieren.

Alternativ lokal: Nur den Ordner garmin_bridge in die lokale App-Freigabe /addons/ kopieren, App-Store neu laden, unter lokalen Apps installieren.

## Tests

cd garmin_bridge && python -m unittest -v test_bridge.py (Standardbibliothek; kein Garmin-Konto). Live-Garmin und Supervisor müssen separat getestet werden.

Grundlagen: https://developers.home-assistant.io/docs/apps/presentation/ und https://github.com/cyberjunky/python-garminconnect
