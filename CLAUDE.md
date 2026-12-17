# Regeln für KI-Assistenten und Mitwirkende

## Oberste Regel: Keine Geheimnisse im Repository

In diesem Repository dürfen **niemals** echte Passwörter, API-Keys,
API-Tokens, Bearer-Tokens, private Schlüssel oder andere Zugangsdaten
stehen – weder im Code, noch in Tests, Doku, Logs (`docs/DEVLOG.md`),
Commit-Nachrichten, Beispielen oder Kommentaren.

Das gilt besonders für die FireOPS-API-Tokens des Besitzers (Format
`<zahl>|<40 Zeichen>`) und für alles aus seinem Home Assistant.

- Tokens gehören ausschließlich in den Einrichtungsdialog von Home Assistant
  (sie landen dann in `.storage/core.config_entries`, nicht im Code).
- In Tests nur offensichtlich falsche Platzhalter verwenden, z. B.
  `1|testtoken` oder `TOKEN_PLATZHALTER`. Nie einen echten Token
  „kurz zum Testen“ eintragen.
- Gibt der Besitzer im Chat einen echten Token, Key oder ein Passwort an:
  nicht in Dateien schreiben, nicht committen, nicht ins Log übernehmen.
  Bei Bedarf über Umgebungsvariablen außerhalb des Repositories arbeiten.
- Vor jedem Commit muss `pre-commit run --all-files` grün sein. Hooks nie
  mit `--no-verify` umgehen und Funde nie per Ausnahme wegdrücken, ohne
  dass der Besitzer zugestimmt hat.
- Wurde doch etwas eingecheckt: sofort melden. Das Geheimnis gilt als
  kompromittiert und muss beim Anbieter widerrufen werden (Löschen aus der
  Historie allein reicht nicht). Ablauf: `docs/SICHERHEIT.md`.

## Home-Assistant-Best-Practices

Vor jeder Änderung an der Integration `docs/HA-BEST-PRACTICES.md` lesen
und die dort verlinkten aktuellen Quellen prüfen (Quality Scale, Core-Skill,
Entwickler-Blog auf Breaking Changes). Neue Funktionen müssen den Regeln
entsprechen; bewusste Abweichungen dort begründen. Nach jeder Änderung den
Stand in `docs/HA-BEST-PRACTICES.md` und `docs/quality_scale.yaml`
aktualisieren. Für Automationen, Helfer und Dashboards (auch Beispiele in der
Doku) gilt zusätzlich der Skill „home-assistant-best-practices“ des
HA-MCP-Servers.

## Sonstiges

- Jede Änderung mit Begründung in `docs/DEVLOG.md` festhalten.
- Doku (`README.md`, `docs/`) bei jeder Funktionsänderung mitziehen.
- Tests: `pytest -q`, Stil: `ruff check` und `ruff format`.
