# Home-Assistant-Best-Practices

Nachschlagewerk für die Weiterentwicklung. **Vor jeder Änderung an der
Integration** wird hier nachgesehen und bei Bedarf die aktuelle Quelle
geprüft (siehe `CLAUDE.md`). Stand der Recherche: 18.12.2026,
Home Assistant 2026.12.

## Quellen

| Quelle | Wofür |
|---|---|
| [Integration Quality Scale – Übersicht](https://developers.home-assistant.io/docs/core/integration-quality-scale/) | Stufen Bronze/Silber/Gold/Platin, `quality_scale.yaml` |
| [Integration Quality Scale – Regeln](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules) | Alle Regeln je Stufe, jede mit eigener Detailseite |
| [Checkliste](https://developers.home-assistant.io/docs/core/integration-quality-scale/checklist) | Abhaken beim Review |
| [Skill „ha-integration-knowledge“ aus home-assistant/core](https://skills.sh/home-assistant/core/ha-integration-knowledge) | Regeln, die das Core-Team KI-Assistenten mitgibt |
| [Brand-Bilder in Custom Integrations](https://developers.home-assistant.io/docs/core/integration/brand_images) | `brand/`-Ordner (ab 2026.3) |
| [Entwickler-Blog – Archiv](https://developers.home-assistant.io/blog/archive) | Breaking Changes für Integrationen – vor jeder Version prüfen |
| Skill „home-assistant-best-practices“ des HA-MCP-Servers | Automationen, Helfer, Dashboards (für Beispiele in der Doku und für Änderungen am eigenen HA) |

Custom Integrations werden vom HA-Projekt nicht geprüft, sollen sich aber an
der Quality Scale orientieren. Das ist unser Maßstab.

## Allgemeine Regeln aus dem Core-Skill

- **Kein Abfrage-Intervall in Config Flow oder Optionen.** Wer seltener oder
  öfter abfragen will, schaltet das Polling in den Systemoptionen des
  Eintrags ab und ruft `homeassistant.update_entity` per Automation auf.
  Regelseite `appropriate-polling` (geprüft 18.12.2026): „The interval is a
  choice you make as the developer … It is not a field in the config flow.“
  Pylint warnt im Core (`home-assistant-config-flow-polling-field`).
- **`entity-unavailable`** (geprüft 18.12.2026): Kann die Integration keine
  Daten holen, werden die Entitäten „nicht verfügbar“. „An entity that keeps
  showing its last value after the device went offline is lying.“ Eigene
  `available`-Prüfungen müssen `super().available` einschließen.
- **`diagnostics`** (geprüft 18.12.2026): `async_get_config_entry_diagnostics`;
  Token, Passwörter und **Koordinaten** müssen geschwärzt sein
  (`async_redact_data`), weil die Dateien in öffentlichen Issues landen.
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

## Breaking Changes aus dem Entwickler-Blog (2026)

| Datum | Änderung | Bedeutung hier |
|---|---|---|
| [07.05.2026](https://developers.home-assistant.io/blog/2026/05/07/config-entry-listener-together-with-reloading-methods) | Eigener Update-Listener **plus** Reload-Methoden im Config Flow (`async_update_reload_and_abort`) ab 2026.6 veraltet, **ab 2026.12 Fehler** | Betraf 0.1–0.3 (Reauth/Neu konfigurieren wären auf 2026.12 gescheitert). Seit 0.4.0 kein Listener mehr, Optionen über `OptionsFlowWithReload` |
| [17.09.2026](https://developers.home-assistant.io/blog/2026/09/17/Use-config-entry-exc-in-migration) | `async_migrate_entry`: bei vorübergehenden Fehlern `ConfigEntryNotReady` werfen, bei Benutzer-Aktion Reparatur-Hinweis | Unsere Migration kann nicht fehlschlagen (reine Datenumstellung) |
| 15.09.2026 | `DeviceEntry.config_entries` endgültig abgeschafft (ein Gerät = ein Eintrag) | nicht genutzt; alte Geräte werden mit `async_remove_device` gelöscht |
| HA 2026.10 | `device_registry.async_get_device` veraltet (Kennungen nicht mehr eintragsübergreifend eindeutig), **fällt mit 2027.8 weg**; Nachfolger `async_get_device_by_identifier` u. a. | Gefunden durch den CI-Test mit aktuellem HA. Wir suchen Geräte jetzt über `async_entries_for_config_entry` – funktioniert in 2026.2 und neuer |
| 20.04.2026 | Altes `device_tracker`-Plattform-API abgeschafft | wir nutzen `TrackerEntity` mit Config Entry |
| 28.09.2026 | Gemeinsame Abbruch-Gründe im Config Flow zentral übersetzt | eigene Texte schaden nicht |
| [30.09.2026](https://developers.home-assistant.io/blog/2026/09/30/probatio-validation-engine) | Ab HA 2026.9 validiert **Probatio** statt voluptuous (gleiche API, strengere Prüfung, andere Fehlertexte). `import voluptuous` wird zur Laufzeit auf Probatio umgeleitet; Custom Integrations brauchen keine Änderung, eine Abschaltung ist nicht angekündigt | Wir bleiben bei `import voluptuous` (Mindestversion 2026.2 hat kein Probatio). Tests laufen grün gegen 2026.10. mypy prüft nur gegen 2026.2, weil die Typen von Probatio nicht zu voluptuous-Schemas passen (in der CI 0.6.1 gefunden) |

## Regeln der Quality Scale und Stand dieser Integration (Version 0.6.1)

✅ erfüllt · ⚠️ teilweise · ❌ offen · ➖ trifft nicht zu

### Bronze

| Regel | Bedeutung | Stand |
|---|---|---|
| `action-setup` | Aktionen in `async_setup` registrieren | ✅ inkl. Einsatzanlage als Admin-Aktionen (`async_register_admin_service`, Rückgabe `SupportsResponse.OPTIONAL`) |
| `appropriate-polling` | sinnvolles Abfrage-Intervall | ⚠️ Standard = Rate Limit + ~10 % Reserve (6 s / 6 s / 62 s; Abwesenheit 10 s, Minimum 2 s), auf Wunsch des Besitzers je Bereich einstellbar (siehe Abweichungen) |
| `brands` | Branding vorhanden | ✅ `brand/` |
| `common-modules` | Gemeinsames in eigenen Modulen | ✅ `coordinator.py`, `entity.py` |
| `config-flow` | Einrichtung über die UI, mit `data_description` | ✅ |
| `config-flow-test-coverage` | Config Flow vollständig getestet | ✅ 100 % |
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
| `entity-unavailable` | „nicht verfügbar“ bei Fehlern | ⚠️ bei Verbindungs-/Server-/Anmeldefehlern sofort; bei HTTP 429 erst nach 5 Minuten (siehe Abweichungen) |
| `integration-owner` | Codeowner | ✅ `@AlexDae` |
| `log-when-unavailable` | einmal loggen beim Ausfall, einmal bei Wiederkehr | ✅ macht der `DataUpdateCoordinator` |
| `parallel-updates` | `PARALLEL_UPDATES` je Plattform | ✅ |
| `reauthentication-flow` | Reauth über die UI | ✅ |
| `test-coverage` | > 95 % in **jedem** Modul | ✅ gesamt 99 %, jedes Modul ≥ 97 % |

### Gold

| Regel | Bedeutung | Stand |
|---|---|---|
| `devices` | Geräte anlegen | ✅ |
| `diagnostics` | Diagnosedaten herunterladbar (mit Schwärzung) | ✅ seit 0.5.0: Token geschwärzt, gar keine Einsatzinhalte (nur Zahlen, Zeitpunkte, Statistik) |
| `discovery`, `discovery-update-info` | automatische Erkennung | ➖ Cloud-Dienst |
| `docs-data-update` | Aktualisierung beschrieben | ✅ Intervall-Tabelle |
| `docs-examples` | Automations-Beispiele | ✅ |
| `docs-known-limitations` | bekannte Grenzen | ✅ eigener Abschnitt im README |
| `docs-supported-devices` | unterstützte Geräte | ✅ Einheiten aus der Units API |
| `docs-supported-functions` | Funktionen/Entitäten | ✅ |
| `docs-troubleshooting` | Fehlersuche | ✅ Tabelle + Logging |
| `docs-use-cases` | Anwendungsfälle | ✅ eigener Abschnitt im README (0.6.1) |
| `dynamic-devices` | Geräte nach der Einrichtung ergänzen | ✅ neue Einheiten |
| `entity-category` | passende `EntityCategory` | ✅ Kennungen, Fahrzeugtyp, Einsatzstelle, ganzes Gerät „FireOPS“ unter Diagnose |
| `entity-device-class` | Device Classes nutzen | ✅ Zeitstempel, Belegung |
| `entity-disabled-by-default` | selten genutzte Entitäten standardmäßig aus | ⚠️ seit 0.6.0 alle Einsatz- und Fahrzeugwerte aktiv (Wunsch des Besitzers, siehe Abweichungen); aus bleiben SYBOS-ID und am Gerät „FireOPS“ alles, was sich bei jeder Abfrage ändert |
| `entity-translations` | übersetzte Namen | ✅ |
| `exception-translations` | übersetzte Fehlermeldungen | ✅ auch `UpdateFailed`/`ConfigEntryAuthFailed` |
| `icon-translations` | Symbole über `icons.json` | ✅ |
| `reconfiguration-flow` | Neu konfigurieren | ✅ |
| `repair-issues` | Reparatur-Hinweis, wenn der Benutzer handeln muss | ✅ fehlende `event:export`, `unit:read`, `absence:manage` |
| `stale-devices` | verschwundene Geräte entfernen | ✅ seit 0.6.1 automatisch nach 7 Tagen ohne Lieferung (gespeichert, zählt über Neustarts; nie bei leerer Liste); vorher manuell löschbar |

### Platin

| Regel | Bedeutung | Stand |
|---|---|---|
| `async-dependency` | asynchrone Bibliothek | ✅ eigener `aiohttp`-Client |
| `inject-websession` | Websession wird übergeben | ✅ |
| `strict-typing` | striktes Typing (mypy) | ⚠️ mypy läuft seit 0.6.1 in der CI (`check_untyped_defs`), aber noch nicht im `--strict`-Modus |

### Abweichung von den allgemeinen Regeln

| Regel | Stand |
|---|---|
| Kein Abfrage-Intervall in den Optionen | ❌ bewusst: vier Optionen (Einsätze, Einsatzdetails, Fahrzeuge, Abwesenheit), ausdrücklicher Wunsch des Besitzers (0.5.0/0.5.1). Begrenzung: Minimum = Rate Limit, Maximum 600 s, Werte darunter werden angehoben; der Client hält zusätzlich je Endpunkt den Mindestabstand ein. Standard = Rate Limit + Reserve |
| `entity-unavailable` bei HTTP 429 | ⚠️ bewusst: Bei einem Rate Limit ist der Dienst nicht „offline“ – er bittet nur um eine Pause. Die Entitäten zeigen dann die letzten Werte weiter, **höchstens 5 Minuten** (bzw. 3 Intervalle) alt, und der Sensor „Datenstand …“ am Gerät „FireOPS“ zeigt ehrlich, wie alt sie sind. Danach „nicht verfügbar“. Wunsch des Besitzers (0.5.0) |
| `entity-disabled-by-default` | ⚠️ bewusst: Alle Einsatz- und Fahrzeugwerte sind standardmäßig aktiv (Wunsch des Besitzers, 0.6.0). Früher von der Integration deaktivierte werden beim Update eingeschaltet; vom Benutzer deaktivierte bleiben aus |
| Einsatzanlage ohne Entität | ➖ bewusst nur Aktionen: Buttons/Schalter wären über Sprachassistenten, Dashboards und Bereichs-Aktionen auslösbar. Aktionen sind Admin-only, haben keine Standardwerte für Pflichtfelder, einen Trockenlauf und werden nie automatisch wiederholt (außer nach 429). Regeln geprüft am 18.12.2026: `dev_101_services` (Aktionen in `async_setup`, `async_register_admin_service` für sicherheitsrelevante Aktionen, `SupportsResponse`, `ServiceValidationError` vs. `HomeAssistantError`), `action-exceptions` (nicht vor dem Werfen loggen) |
| API-Code in eigener PyPI-Bibliothek | ➖ bewusst nicht – private Integration, keine Veröffentlichung geplant |

## Offene Punkte – Vorschlag zur Reihenfolge

1. **mypy `--strict`** (Platin-Regel `strict-typing`).

Erledigt in 0.6.1: verschwundene Fahrzeuge automatisch entfernen, mypy in
der CI, Anwendungsfälle im README, GitHub Actions auf Commit-SHAs gepinnt.
Erledigt in 0.5.0: Diagnose. Entschieden in 0.5.0: Die Intervall-Optionen
bleiben (jetzt je API) – Wunsch des Besitzers, als Abweichung dokumentiert.

Der maschinenlesbare Stand je Regel steht in `docs/quality_scale.yaml`.
