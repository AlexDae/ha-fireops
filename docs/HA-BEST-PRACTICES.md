# Home-Assistant-Best-Practices

Nachschlagewerk für die Weiterentwicklung. **Vor jeder Änderung an der
Integration** wird hier nachgesehen und bei Bedarf die aktuelle Quelle
geprüft (siehe `CLAUDE.md`). Stand der Recherche: 17.12.2026,
Home Assistant 2026.12.

## Quellen

| Quelle | Wofür |
|---|---|
| [Integration Quality Scale – Übersicht](https://developers.home-assistant.io/docs/core/integration-quality-scale/) | Stufen Bronze/Silber/Gold/Platin, `quality_scale.yaml` |
| [Integration Quality Scale – Regeln](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules) | Alle Regeln je Stufe, jede mit eigener Detailseite |
| [Checkliste](https://developers.home-assistant.io/docs/core/integration-quality-scale/checklist) | Abhaken beim Review |
| [Skill „ha-integration-knowledge“ aus home-assistant/core](https://skills.sh/home-assistant/core/ha-integration-knowledge) | Regeln, die das Core-Team KI-Assistenten mitgibt |
| [Brand-Bilder in Custom Integrations](https://developers.home-assistant.io/docs/core/integration/brand_images) | `brand/`-Ordner (ab 2026.3) |
| [Entwickler-Blog](https://developers.home-assistant.io/blog) | Breaking Changes für Integrationen – vor jeder Version prüfen |
| Skill „home-assistant-best-practices“ des HA-MCP-Servers | Automationen, Helfer, Dashboards (für Beispiele in der Doku und für Änderungen am eigenen HA) |

Custom Integrations werden vom HA-Projekt nicht geprüft, sollen sich aber an
der Quality Scale orientieren. Das ist unser Maßstab.

## Allgemeine Regeln aus dem Core-Skill

- **Kein Abfrage-Intervall in Config Flow oder Optionen.** Wer seltener oder
  öfter abfragen will, schaltet das Polling in den Systemoptionen des
  Eintrags ab und ruft `homeassistant.update_entity` per Automation auf.
- **Kein frei wählbarer Eintragsname** im Config Flow (umbenennen geht in der UI).
- Bekannte Fehler im Config Flow auf Standardschlüssel abbilden
  (`invalid_auth`, `cannot_connect`) **ohne** Log-Eintrag; nur unerwartete
  mit `LOGGER.exception()` und `unknown`.
- Übersetzte und unübersetzte Texte nicht in einer Meldung mischen.
- Options Flow: geerbte Eigenschaft `config_entry` nutzen, nie selbst setzen;
  für typisiertes `runtime_data` `config_entry: <Domain>ConfigEntry` deklarieren.
- Wenn ein Schema einen Schlüssel garantiert: `data["key"]` statt `.get()`.
- Integration schlank halten; API-/Protokoll-Code gehört eigentlich in eine
  eigene PyPI-Bibliothek.

## Regeln der Quality Scale und Stand dieser Integration (Version 0.3.0)

✅ erfüllt · ⚠️ teilweise · ❌ offen · ➖ trifft nicht zu

### Bronze

| Regel | Bedeutung | Stand |
|---|---|---|
| `action-setup` | Aktionen in `async_setup` registrieren | ✅ |
| `appropriate-polling` | sinnvolles Abfrage-Intervall | ✅ 30 s / 65 s / 5 min passend zu den Rate Limits |
| `brands` | Branding vorhanden | ✅ `brand/` |
| `common-modules` | Gemeinsames in eigenen Modulen | ✅ `coordinator.py`, `entity.py` |
| `config-flow` | Einrichtung über die UI, mit `data_description` | ✅ |
| `config-flow-test-coverage` | Config Flow vollständig getestet | ⚠️ 96 %, 6 Zeilen ohne Test |
| `dependency-transparency` | Abhängigkeiten nachvollziehbar | ✅ keine |
| `docs-actions` | Aktionen dokumentiert | ✅ |
| `docs-triggers`, `docs-conditions` | eigene Trigger/Bedingungen dokumentiert | ➖ keine vorhanden |
| `docs-high-level-description` | Überblick über Produkt/Dienst | ✅ |
| `docs-installation-instructions` | Schritt-für-Schritt-Installation | ✅ |
| `docs-removal-instructions` | Entfernen beschrieben | ✅ seit dieser Recherche |
| `entity-event-setup` | Ereignisse im richtigen Lebenszyklus abonnieren | ✅ `CoordinatorEntity` |
| `entity-unique-id` | eindeutige IDs | ✅ |
| `has-entity-name` | `has_entity_name = True` | ✅ |
| `runtime-data` | `ConfigEntry.runtime_data` | ✅ |
| `test-before-configure` | Verbindung im Config Flow testen | ✅ |
| `test-before-setup` | beim Start prüfen | ✅ `async_config_entry_first_refresh` |
| `unique-config-entry` | nicht doppelt einrichtbar | ⚠️ pro Token; derselbe Account mit zweitem Token ginge doppelt |

### Silber

| Regel | Bedeutung | Stand |
|---|---|---|
| `action-exceptions` | Aktionen werfen bei Fehlern Ausnahmen | ✅ |
| `config-entry-unloading` | Entladen möglich | ✅ |
| `docs-configuration-parameters` | Optionen dokumentiert | ✅ |
| `docs-installation-parameters` | Einrichtungsfelder dokumentiert | ✅ |
| `entity-unavailable` | „nicht verfügbar“ bei Fehlern | ✅ |
| `integration-owner` | Codeowner | ✅ `@AlexDae` |
| `log-when-unavailable` | einmal loggen beim Ausfall, einmal bei Wiederkehr | ✅ macht der `DataUpdateCoordinator` |
| `parallel-updates` | `PARALLEL_UPDATES` je Plattform | ✅ |
| `reauthentication-flow` | Reauth über die UI | ✅ |
| `test-coverage` | > 95 % in **jedem** Modul | ⚠️ gesamt 95 %; `api.py` 89 %, `coordinator.py` 89 %, `entity.py` 93 %, `services.py` 94 % |

### Gold

| Regel | Bedeutung | Stand |
|---|---|---|
| `devices` | Geräte anlegen | ✅ |
| `diagnostics` | Diagnosedaten herunterladbar (mit Schwärzung) | ❌ |
| `discovery`, `discovery-update-info` | automatische Erkennung | ➖ Cloud-Dienst |
| `docs-data-update` | Aktualisierung beschrieben | ✅ Intervall-Tabelle |
| `docs-examples` | Automations-Beispiele | ✅ |
| `docs-known-limitations` | bekannte Grenzen | ⚠️ verstreut, kein eigener Abschnitt |
| `docs-supported-devices` | unterstützte Geräte | ✅ Einheiten aus der Units API |
| `docs-supported-functions` | Funktionen/Entitäten | ✅ |
| `docs-troubleshooting` | Fehlersuche | ⚠️ nur Logging |
| `docs-use-cases` | Anwendungsfälle | ⚠️ nur indirekt |
| `dynamic-devices` | Geräte nach der Einrichtung ergänzen | ✅ neue Einheiten |
| `entity-category` | passende `EntityCategory` | ❌ z. B. „Letzte Statusänderung“ → Diagnose |
| `entity-device-class` | Device Classes nutzen | ✅ Zeitstempel, Belegung |
| `entity-disabled-by-default` | selten genutzte Entitäten standardmäßig aus | ❌ Kandidaten: Platz-2-Details, letzte Statusänderung |
| `entity-translations` | übersetzte Namen | ✅ |
| `exception-translations` | übersetzte Fehlermeldungen | ⚠️ Aktionen ja; Meldungen von `UpdateFailed`/`ConfigEntryAuthFailed` noch fest deutsch |
| `icon-translations` | Symbole über `icons.json` | ✅ |
| `reconfiguration-flow` | Neu konfigurieren | ✅ |
| `repair-issues` | Reparatur-Hinweis, wenn der Benutzer handeln muss | ❌ fehlendes `unit:read` steht nur im Log |
| `stale-devices` | verschwundene Geräte entfernen | ❌ Einheiten bleiben „nicht verfügbar“; auch manuelles Löschen (`async_remove_config_entry_device`) fehlt |

### Platin

| Regel | Bedeutung | Stand |
|---|---|---|
| `async-dependency` | asynchrone Bibliothek | ✅ eigener `aiohttp`-Client |
| `inject-websession` | Websession wird übergeben | ✅ |
| `strict-typing` | striktes Typing (mypy) | ⚠️ Typen vorhanden, mypy läuft nicht in der CI |

### Abweichung von den allgemeinen Regeln

| Regel | Stand |
|---|---|
| Kein Abfrage-Intervall in den Optionen | ❌ Option „Abfrage-Intervall“ vorhanden (seit 0.1.0) |
| API-Code in eigener PyPI-Bibliothek | ➖ bewusst nicht – private Integration, keine Veröffentlichung geplant |

## Offene Punkte – Vorschlag zur Reihenfolge

1. **Diagnose** (`diagnostics.py`, Tokens und persönliche Daten geschwärzt) –
   hilft sofort bei der Fehlersuche.
2. **Reparatur-Hinweis** statt Log-Warnung bei fehlendem `unit:read`.
3. **Verschwundene Einheiten**: manuelles Löschen erlauben, ggf. nach
   längerer Abwesenheit automatisch entfernen.
4. **Entity Category / standardmäßig deaktiviert** für Nebenwerte.
5. **Übersetzte Fehlermeldungen** für Coordinator-Fehler.
6. **Option „Abfrage-Intervall“ entfernen** (Core-Regel). Achtung: ändert
   das Verhalten für Benutzer, daher nur nach Rücksprache.
7. **Testabdeckung** je Modul über 95 %, Config Flow auf 100 %.
8. **mypy** in die CI.
9. README: eigene Abschnitte „Bekannte Grenzen“, „Fehlersuche“ (ausführlich),
   „Anwendungsfälle“.

Der maschinenlesbare Stand je Regel steht in `docs/quality_scale.yaml`.
