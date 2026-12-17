# Entwicklung und Tests

## Tests lokal ausführen

Voraussetzung: Python 3.13.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
```

`pytest-homeassistant-custom-component` installiert eine echte
Home-Assistant-Version. Die Tests starten also tatsächlich Home Assistant im
Speicher, richten die Integration ein und prüfen die Entitäten. Die
FireOPS-API wird dabei durch `aioclient_mock` ersetzt; es gehen keine echten
Anfragen raus.

## Was getestet wird

| Datei | Inhalt |
|---|---|
| `tests/test_config_flow.py` | Einrichtung erfolgreich, alle Fehlermeldungen (401, 403, gesperrt, 422, 429, 500), doppelter Token, erneute Anmeldung, Optionen |
| `tests/test_init.py` | Entitäten ohne/mit Einsatz, Auswahl des neuesten Einsatzes, Fallback der Bezeichnung, keine Anruferdaten in Attributen, Wiederholung bei Serverfehler, Reauth bei 401, Wechsel zwischen Einsatz / Rate Limit / kein Einsatz, Entladen |

## Code-Stil

```bash
ruff check custom_components tests
ruff format custom_components tests
```

## Automatische Prüfung auf GitHub

`.github/workflows/validate.yml` läuft bei jedem Push:

- **hassfest**: offizielle Prüfung von Home Assistant für `manifest.json`,
  Übersetzungen und Struktur
- **ruff**: Code-Stil
- **pytest**: alle Tests

## Neue Version veröffentlichen

1. Version in `custom_components/fireops/manifest.json` erhöhen
2. Eintrag in `CHANGELOG.md` und `docs/DEVLOG.md`
3. Commit, Tag `vX.Y.Z`, Push
