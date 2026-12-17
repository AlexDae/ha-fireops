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
| `tests/test_config_flow.py` | Einrichtung mit/ohne User-API-Token, alle Fehlermeldungen je Token, Rate Limit, doppelter Token, Reauth fragt nur den abgelehnten Token ab, Neu konfigurieren (User-Token hinzufügen/entfernen), Optionen (Intervall; Dauer nur mit User-Token) |
| `tests/test_operations.py` | Gerät „Aktiver Einsatz“: kein/ein/drei Einsätze, Platz-Reihenfolge, Ort ohne Adresse, Bezeichnungs-Fallback, altes Gerät entfernt, Serverfehler beim Start, `Retry-After` wird eingehalten, Entladen |
| `tests/test_units.py` | Ein Gerät je Einheit, Status/Zeit/Position, Florianstation, neue Einheiten, verschwundene Einheiten, unbekannter Code, fehlendes `unit:read` stoppt die Abfrage, 429 beim Start blockiert nichts |
| `tests/test_absence.py` | Zustände, „Abwesend bis“ setzen (POST-Inhalt), Aktion mit Beginn/Ende, 422-Meldung der API, Schalter ein (Standard- und eingestellte Dauer) und aus, Schalter kürzt keine laufende und löscht keine geplante Abwesenheit, alte Entitäten werden entfernt, Aktion ohne User-Token, 401 beim Schreiben startet Reauth ohne Wiederholung |
| `tests/test_no_endless_retry.py` | **Nachweis:** abgelehnter Token beim Start, im Betrieb und nur beim User-Token – über einen simulierten Tag keine weiteren automatischen Anfragen |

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
