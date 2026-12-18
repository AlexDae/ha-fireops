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
| `tests/test_models.py` | Reine Logik: welcher Einsatz aktuell/letzter ist (alle Fälle der Tabelle im README), Zuordnung über Nummer/EID, OÖLFV-Verschachtelung, Zeitzone, Randfälle |
| `tests/test_api.py` | Client: einmaliger Retry bei kurzem 429, Mindestabstand und Statistik (`RequestTracker`), Fehler der OÖLFV-Endpunkte, Antwortformen, kaputtes JSON, Zeitüberschreitung, Fehlerübersetzung, Schreibfehler |
| `tests/test_config_flow.py` | Einrichtung mit einem Token, alle Fehlermeldungen, Reauth und Neu konfigurieren, Optionen (Intervall je API, Standardwerte, Anheben unter das Limit) mit/ohne Abwesenheit, Migration von zwei Tokens und von `scan_interval`, kein Update-Listener |
| `tests/test_operations.py` | „Aktueller/Letzter Einsatz“ in allen Situationen, OÖLFV-Details, keine Daten-Attribute, deaktivierte und Diagnose-Sensoren, ohne `event:export`, langsame OÖLFV blockiert nicht, Aufräumen alter Versionen, 429 behält Werte (`Retry-After`, Höchstalter, nur `/last`), Entladen |
| `tests/test_units.py` | Fahrzeuge aus der OÖLFV mit Position, Einsatzzeiten, Ersatz über die Operations API, ganz ohne Permission, neue/verschwundene Fahrzeuge, Löschen |
| `tests/test_absence.py` | Schalter (24 h, eingestellte Dauer, Schutzregeln), „Abwesend bis“, Aktionen, 422-Meldung, Reauth beim Schreiben, ohne Permission |
| `tests/test_health.py` | Gerät „FireOPS“: Datenstände, Status/Fehler/Berechtigungen je API, deaktivierte Sensoren, Mindestabstand ohne Server-Anfrage, 429 bei Fahrzeugen und Abwesenheit hält die Werte, Diagnose ohne Token/Inhalte |
| `tests/test_create_operation.py` | **Einsatzanlage:** ohne Freigabe abgelehnt, falsche Kombination, Pflichtfelder ohne Standard, Trockenlauf, nur Admin, nichts bei Setup/Neuladen, Anlage mit richtigem Token und genau den angegebenen Feldern, Sperrfrist (identisch gesperrt, verschieden erlaubt), 422, 429 höchstens einmal, Timeout ohne Neusenden (bestätigt/unklar), 401/403 mit Reparatur-Hinweis ohne Reauth, Beenden mit/ohne id und Fehlerfälle, Einrichtung/Optionen des zweiten Tokens, Diagnose, Logbuch |
| `tests/test_no_endless_retry.py` | **Nachweis:** abgelehnter Token beim Start und im Betrieb – über einen simulierten Tag keine weiteren Anfragen; fehlende Permissions je genau ein Versuch |

**CI und Abhängigkeiten:** Die GitHub Actions sind auf Commit-SHAs gepinnt,
die Test-Abhängigkeiten in `requirements_test.txt` auf feste Versionen (je
Python-Version). Updates schlägt Dependabot monatlich als Pull Request vor
(`.github/dependabot.yml`). Neben ruff und pytest läuft `mypy
custom_components` (Einstellungen in `pyproject.toml`); lokal genauso:

```bash
mypy custom_components
```

**Schutznetz:** Das Fixture `no_unexpected_alarm` (`conftest.py`) lässt jeden
Test fehlschlagen, der ein `POST /operations…` sendet, ohne mit
`@pytest.mark.allow_create` markiert zu sein.

Die Tests laufen auf GitHub zweimal: mit Python 3.13 (Home Assistant 2026.2)
und mit Python 3.14 (aktuelles Home Assistant).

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
