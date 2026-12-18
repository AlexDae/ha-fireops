# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/).

## [0.7.0] – 2026-12-18

### Neu

- **Eigener Token für die Abwesenheit (User API)**, optional bei der Einrichtung und in den Optionen. Die Abwesenheit gehört dem Benutzer des Tokens – so geht es auch, wenn der Haupt-Token einem anderen Konto gehört. Geprüft mit `GET /user/absence`; in der Diagnose geschwärzt
- Diagnose-Datei: Anzahl der Fahrzeuge mit Position und die Form der gelieferten Koordinaten

### Behoben

- Fahrzeug-Positionen (`device_tracker`) blieben „unbekannt“, wenn FireOPS Koordinaten als Text liefert. Koordinaten werden jetzt als Zahl oder Text gelesen (auch mit Komma); 0 und ungültige Werte gelten als „keine Position“. Gilt auch für den Einsatzort
- CI: Geheimnis-Prüfung schlug bei Pull Requests fehl (fehlende Berechtigung `pull-requests: read`)
- Schreibweise: **OÖLFV** (Oberösterreichischer Landes-Feuerwehrverband) statt „ÖÖLFV“ überall. Die Entitäts-IDs ändern sich dadurch nicht

## [0.6.1] – 2026-12-18

### Neu

- Verschwundene Fahrzeuge werden nach **7 Tagen** ohne Lieferung automatisch entfernt (zählt über Neustarts; nie bei leerer Liste). Kommt ein Fahrzeug wieder, wird es neu angelegt – auch nach manuellem Löschen
- README: Schnellstart, Inhaltsübersicht, Abschnitte „Update“ und „Anwendungsfälle“

### Geändert

- Einsatzanlage: Nach einer Zeitüberschreitung gilt ein gefundener Einsatz nur dann als „angelegt“, wenn auch Alarmtext und Alarmstufe übereinstimmen (kein fremder Einsatz gleicher Art mehr als Bestätigung)
- CI: GitHub Actions auf Commit-SHAs gepinnt, Test-Abhängigkeiten fest, Dependabot, mypy-Prüfung

## [0.6.0] – 2026-12-18

### Neu

- **Einsatzanlage (optional, standardmäßig aus):** Aktionen `fireops.create_operation` und `fireops.close_operation` – Felder wie in der FireOPS-API, im UI-Modus als Formular, Rückgabe von id und Einsatznummer
  - Freigabe per Häkchen „Einsatzanlage erlauben“ bei der Einrichtung oder in den Optionen, mit **eigenem Token** (nur `operation:create`); der Token wird nur lesend geprüft, Ausschalten löscht ihn
  - Schutz: keine Entität, nur Admin-Aktionen, Pflichtfelder ohne Standardwert, Prüfung Art/Unterart, eine Anlage gleichzeitig, Sperrfrist 60 s für identische Anlagen, kein Neusenden nach Zeitüberschreitung (stattdessen Prüfung der aktiven Einsätze), höchstens ein zweiter Versuch nach 429, Trockenlauf `simulate`
  - Logbuch-Einträge und Ereignisse `fireops_operation_created` / `fireops_operation_closed`, Reparatur-Hinweise bei abgelehntem Token, Diagnose-Entitäten „Einsatzanlage erlaubt“ und „Berechtigung operation:create“

### Geändert

- Alle Einsatz- und Fahrzeugwerte sind standardmäßig aktiv (außer SYBOS-ID); früher automatisch deaktivierte werden beim Update eingeschaltet
- Standard für die Abwesenheit: 10 s (Minimum weiterhin 2 s)
- Eine Mitschrift (Abstände, Statistik) für alle FireOPS-Einträge statt je Token: auch Neuanlegen mit neuem Token löst kein 429 mehr aus

## [0.5.2] – 2026-12-18

### Behoben

- „Berechtigung unit:read“ blieb `unbekannt`, wenn die Fahrzeuge aus der OÖLFV-API kommen. Die Berechtigung wird jetzt einmal nebenbei geprüft (eine Anfrage an `/operations/units`, bei Fehlschlag neuer Versuch nach 10 Minuten)

## [0.5.1] – 2026-12-18

### Behoben

- Weiterhin „Too many requests“: Die Abstände lagen exakt auf dem Rate Limit; durch die Planung auf ganze Sekunden und schwankende Laufzeiten kamen Anfragen minimal zu früh an. Jetzt etwa 10 % Reserve (Einsätze und Einsatzdetails 6 s, Fahrzeuge 62 s, Abwesenheit 2 s) und 1 s Reserve nach `Retry-After`; `Retry-After: 0` führt nicht mehr zu 60 s Pause
- Die User API erlaubt laut Header nur 60 (nicht 100) Anfragen pro Minute – Abwesenheit daher mindestens 2 s
- Löschen und Neuanlegen des Eintrags mit demselben Token löste ein 429 bei den Fahrzeugen aus; die Mitschrift gilt jetzt je Token

### Neu

- Eigene Option **Abfrage-Intervall Fahrzeuge**
- Gerät „FireOPS“: Fahrzeuge als eigener Bereich (Status, Fehler, Rate-Limit-Treffer … getrennt von den OÖLFV-Einsätzen)
- Einrichtungsdialog mit **Schritt-für-Schritt-Anleitung** für den Token (welche Berechtigungen anhaken), Hinweis auf das Limit pro Account
- Debug-Log je Anfrage mit Status, Dauer und Rate-Limit-Headern

### Geändert

- Gespeicherte Intervalle unter dem neuen Minimum werden angehoben

## [0.5.0] – 2026-12-18

### Neu

- **Abfrage-Intervall je API** in den Optionen: Operations API, OÖLFV-API, User API. Standard jeweils so schnell, wie die Rate Limits erlauben (5 s / 5 s / 1 s); kürzere Werte sind nicht möglich. Fahrzeuge folgen ihrer Quell-API, höchstens 1× pro Minute
- **Gerät „FireOPS“** (Diagnose): Datenstand der Einsätze, OÖLFV-Einsätze, Fahrzeuge und Abwesenheit als Zeitstempel; je API Status, Fehler, Rate-Limit-Treffer, letzter Fehler, dazu (standardmäßig deaktiviert) Anfragen, Antwortzeit, letzte Anfrage, verbleibende Anfragen, aktuelles Intervall; Binärsensoren für die Berechtigungen des Tokens
- **Diagnose-Download** ohne Token und ohne Einsatzinhalte

### Geändert

- **HTTP 429 („Too many requests“)**: Die Entitäten behalten ihre letzten Werte (höchstens 5 Minuten alt), statt „nicht verfügbar“ zu werden; die nächste Abfrage folgt nach `Retry-After`
- Die Integration hält je Endpunkt selbst den Mindestabstand laut Rate Limit ein, auch über ein Neuladen hinweg
- Die Option „Abfrage-Intervall“ (Einsätze) heißt jetzt „Abfrage-Intervall Operations API“; ein eingestellter Wert wird übernommen. Ohne eigene Einstellung gilt neu 5 s statt 30 s
- Fahrzeuge: 60 s statt 65 s; Abwesenheit: 1 s statt 5 min (beides einstellbar über die Quell-API)

## [0.4.1] – 2026-12-18

### Behoben

- Fehler „Too many requests … fireops_units“ im Log nach dem Einschalten von Entitäten oder anderem Neuladen. Home Assistant lädt den Eintrag dabei neu, und die Fahrzeug-Abfrage (nur 1 pro Minute erlaubt) wurde sofort wiederholt. Jetzt werden bei einem Neuladen innerhalb einer Minute die letzten Fahrzeugdaten übernommen und erst nach Ablauf der Minute neu gefragt
- 429 ohne `Retry-After` zeigte „in ? Sekunden“; jetzt eine eigene Meldung

## [0.4.0] – 2026-12-18

### Behoben

- **Reauth und „Neu konfigurieren“ scheiterten ab Home Assistant 2026.12**, weil die Integration einen eigenen Update-Listener zusammen mit den Reload-Methoden des Config Flows nutzte. Optionen laden jetzt über `OptionsFlowWithReload` neu

### Neu

- **OÖLFV-Export-API**: Adresse, PLZ, Funkgruppe, alarmierte Einheiten, Maßnahmen, Sirenenprogramm, Priorität, Einsatzstelle; Fahrzeugpositionen und Einsatzzeiten je Fahrzeug. Langsame API mit 60 s Zeitüberschreitung, blockiert die Einrichtung nicht
- Geräte **„Aktueller Einsatz“** (nur laufend) und **„Letzter Einsatz“** (der davor, offen oder beendet, über `/operations/last`) mit je eigenen Sensoren, dazu Einsatzende und Dauer
- **Einsatzort auf der Karte** (`geo_location`, Zustand = Entfernung in km)
- Fahrzeuge: Status als Klartext, aktueller Einsatz, alarmiert/übernommen/ausgerückt/am Einsatzort/einsatzbereit um, Funkgruppe, Typ, Kennung, SYBOS-ID
- **Reparatur-Hinweise** bei fehlenden Permissions
- Verschwundene Fahrzeuge lassen sich löschen
- Selten gebrauchte Sensoren standardmäßig deaktiviert, Kennungen unter „Diagnose“
- Alle Fehlermeldungen übersetzt

### Geändert

- **Ein einziger Token** statt zwei; optionale Permissions werden automatisch erkannt. Bestehende Einträge werden migriert
- **Keine Attribute mehr** – jeder Wert ist ein eigener Sensor
- Schalter „Abwesenheit“: Standarddauer **24 h** statt 8 h
- **Neue Entitäts-IDs** für Einsätze (`…aktueller_einsatz_…`, `…letzter_einsatz_…`); Entitäten und Geräte älterer Versionen werden automatisch entfernt. Automationen müssen angepasst werden

## [0.3.0] – 2026-12-17

### Geändert

- Abwesenheit: **Schalter** `switch.abwesenheit` statt Binärsensor und Button. Zeigt den Status; ein = ab sofort abwesend für die eingestellte Dauer, aus = beenden. Einschalten kürzt keine laufende Abwesenheit, Ausschalten löscht keine nur geplante
- Binärsensor „Abwesenheit“ und Button „Abwesenheit beenden“ entfallen und werden beim Start automatisch aus der Entitätsliste entfernt. Automationen, die sie nutzen, auf `switch.abwesenheit` umstellen

### Neu

- Option **Dauer beim Einschalten der Abwesenheit** (1–720 Stunden, Standard 8), nur mit User-API-Token
- „Abwesend bis“ und die Aktionen bleiben unverändert

## [0.2.0] – 2026-12-17

### Neu

- **Gerät „Aktiver Einsatz“** mit zwei festen Plätzen für gleichzeitige Einsätze: je Platz Einsatzart (mit allen Details als Attribute), Ort, Alarmstufe und Alarmierungszeit; dazu „Anzahl“ mit allen Einsätzen im Attribut `operations`
- **Ein Gerät je Fahrzeug/Einheit** aus `GET /operations/units`: Status, letzte Statusänderung, Position (device_tracker), bei Florianstationen „besetzt“. Neue Einheiten erscheinen automatisch
- **User API / Abwesenheit** mit eigenem, optionalem Token (`absence:manage`): Status, Zeiten, „Abwesend bis“ zum Setzen, Button „Abwesenheit beenden“, Aktionen `fireops.set_absence` und `fireops.end_absence`
- Einrichtung in zwei Schritten (Operations-Token, dann optional User-API-Token)
- „Neu konfigurieren“: Tokens tauschen, User-API-Token nachtragen oder entfernen
- Reauth erkennt, welcher Token abgelehnt wurde, und fragt nur diesen ab

### Geändert

- **Kein endloses Wiederholen bei „Unauthenticated“:** Nach einer Ablehnung stoppt die automatische Abfrage mit diesem Token vollständig, bis ein neuer eingetragen ist
- Bei HTTP 429 wird die nächste Abfrage erst nach `Retry-After` gestellt
- Fehlt nur `unit:read`, werden Fahrzeuge einmalig übersprungen statt ständig abgefragt
- Gerät „FireOPS“ aus 0.1.x wird entfernt; die Entitäten hängen jetzt an „Aktiver Einsatz“. Ihre Entitäts-IDs bleiben bei bestehenden Installationen gleich, neue Installationen bekommen kürzere IDs (`binary_sensor.aktiver_einsatz` …)
- Mindestversion Home Assistant 2026.2

## [0.1.1] – 2026-12-17

### Geändert

- Anzeigename der Integration: **FireOPS (unofficial)**. Gerät und Entitäts-IDs bleiben unverändert
- README: Hinweis, dass es sich um eine inoffizielle Integration handelt

### Neu

- Integrations-Symbol (`brand/icon.png`, `brand/icon@2x.png`) aus dem FireOPS-Logo, sichtbar ab Home Assistant 2026.3

## [0.1.0] – 2026-12-17

### Neu

- Einrichtung über die Oberfläche, fragt nur nach dem API-Token und prüft ihn sofort
- Abfrage von `GET /operations/active` im einstellbaren Intervall (Standard 30 s)
- Entitäten „Einsatz aktiv“, „Aktueller Einsatz“ (mit Details als Attribute) und „Aktive Einsätze“
- Erneute Anmeldung, wenn der Token ungültig wird oder die Permission fehlt
- Behandlung des Rate Limits (einmaliger Retry nach `Retry-After`)
- Übersetzungen Deutsch und Englisch
- Tests gegen Home Assistant, GitHub-Workflow mit hassfest, ruff und pytest
