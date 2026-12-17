# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/).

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
