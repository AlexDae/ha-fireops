# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/).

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
