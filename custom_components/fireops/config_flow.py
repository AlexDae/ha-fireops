"""Einrichtungsdialog (Config Flow) der FireOPS-Integration.

- **Einrichtung:** ein einziger API-Token. Pflicht ist `operation:read`;
  geprüft wird mit genau einer Abfrage von `GET /operations/active`.
  Optionale Permissions (`unit:read`, `event:export`, `absence:manage`)
  erkennt die Integration im Betrieb selbst und meldet Fehlendes als
  Reparatur-Hinweis. Fahrzeuge und OÖLFV werden hier bewusst NICHT geprüft:
  Sie erlauben nur 1 Anfrage pro Minute, die erste echte Abfrage direkt nach
  der Einrichtung würde sonst ans Limit stoßen.
- **Token für die Abwesenheit (optional):** eigener Token für die User API,
  weil die Abwesenheit dem Benutzer des Tokens gehört. Geprüft mit
  `GET /user/absence` (403 = `absence:manage` fehlt). In den Optionen
  setzen, tauschen oder entfernen.
- **Einsatzanlage (optional):** Häkchen „Einsatzanlage erlauben“ (Standard
  aus). Gesetzt -> zweiter Schritt mit eigenem Token (`operation:create`).
  Dieser Token wird NUR mit `GET /operations/active` geprüft (401 = falsch,
  403 = gültig ohne Leserecht = erwartet) – nie mit einer Anlage. In den
  Optionen ein-/ausschaltbar; Ausschalten löscht den Token.
- **Erneut authentifizieren:** startet, wenn der Token abgelehnt wird.
- **Neu konfigurieren:** Token austauschen.
- **Optionen:** Abfrage-Intervall je Bereich (Einsätze, Einsatzdetails,
  Fahrzeuge, Abwesenheit; Standard = Rate Limit plus Reserve), Dauer der Abwesenheit beim
  Einschalten. Speichern lädt den Eintrag neu (`OptionsFlowWithReload`).
  Bewusste Abweichung von der HA-Regel „appropriate-polling“ (Intervall ist
  keine Option): ausdrücklicher Wunsch des Besitzers, siehe
  docs/HA-BEST-PRACTICES.md.

Hinweis: Seit HA 2026.12 ist ein eigener Update-Listener zusammen mit den
Reload-Methoden des Config Flows (`async_update_reload_and_abort`) verboten.
Diese Integration nutzt deshalb keinen Update-Listener.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsConnectionError,
    FireOpsNoFiredepartmentError,
    FireOpsPermissionError,
    FireOpsRateLimitError,
)
from .const import (
    CONF_ABSENCE_DURATION,
    CONF_ALLOW_CREATE,
    CONF_CREATE_TOKEN,
    CONF_USE_USER_TOKEN,
    CONF_USER_TOKEN,
    DEFAULT_ABSENCE_DURATION,
    DOMAIN,
    INTEGRATION_NAME,
    INTERVALS,
    LOGGER,
    MAX_ABSENCE_DURATION,
    MAX_INTERVAL,
    MIN_ABSENCE_DURATION,
    TOKEN_URL,
)

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

# Intervall-Optionen: (Schlüssel, Standard, Minimum laut Rate Limit).
INTERVAL_OPTIONS: tuple[tuple[str, int, int], ...] = tuple(
    (key, default, minimum) for key, (default, minimum) in INTERVALS.items()
)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

TOKEN_SCHEMA = vol.Schema({vol.Required(CONF_API_TOKEN): PASSWORD})
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_TOKEN): PASSWORD,
        vol.Optional(CONF_USER_TOKEN): PASSWORD,
        vol.Required(CONF_ALLOW_CREATE, default=False): BooleanSelector(),
    }
)
CREATE_TOKEN_SCHEMA = vol.Schema({vol.Required(CONF_CREATE_TOKEN): PASSWORD})


def _token_unique_id(token: str) -> str:
    """Eindeutige ID aus dem Token, ohne den Token selbst zu speichern."""
    return hashlib.sha256(token.encode()).hexdigest()[:16]


async def _async_validate(hass: HomeAssistant, token: str) -> str | None:
    """Prüft den Token mit genau einer Abfrage. `None` = gültig.

    Bekannte Fehler werden ohne Log-Eintrag als Fehlerschlüssel geliefert,
    nur unerwartete werden geloggt (Home-Assistant-Regel).
    """
    client = FireOpsClient(async_get_clientsession(hass), token)
    try:
        await client.async_get_active_operations()
    except FireOpsPermissionError:
        return "missing_permission"
    except FireOpsAuthError:
        return "invalid_auth"
    except FireOpsAccountBlockedError:
        return "account_blocked"
    except FireOpsNoFiredepartmentError:
        return "no_firedepartment"
    except FireOpsRateLimitError:
        return "rate_limited"
    except FireOpsConnectionError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001 - unbekannte Fehler im Dialog anzeigen
        LOGGER.exception("Unerwarteter Fehler bei der Token-Prüfung")
        return "unknown"
    return None


async def _async_validate_user_token(hass: HomeAssistant, token: str) -> str | None:
    """Token für die Abwesenheit prüfen: eine Abfrage `GET /user/absence`."""
    client = FireOpsClient(async_get_clientsession(hass), token)
    try:
        await client.async_get_absence()
    except FireOpsPermissionError:
        return "missing_absence_manage"
    except FireOpsAuthError:
        return "invalid_auth"
    except FireOpsAccountBlockedError:
        return "account_blocked"
    except FireOpsRateLimitError:
        return "rate_limited"
    except FireOpsConnectionError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001 - unbekannte Fehler im Dialog anzeigen
        LOGGER.exception("Unerwarteter Fehler bei der Prüfung des Abwesenheits-Tokens")
        return "unknown"
    return None


async def _async_validate_create_token(hass: HomeAssistant, token: str) -> str | None:
    """Token der Einsatzanlage prüfen – OHNE etwas anzulegen.

    Einzige Anfrage: `GET /operations/active`. Ein Token nur mit
    `operation:create` bekommt dort 403 (gültig, aber ohne Leserecht) – das
    ist erwartet. 401 heißt: Token falsch. Ob `operation:create` wirklich
    vorhanden ist, zeigt erst die erste echte Anlage.
    """
    client = FireOpsClient(async_get_clientsession(hass), token)
    try:
        await client.async_get_active_operations()
    except (FireOpsPermissionError, FireOpsNoFiredepartmentError):
        return None
    except FireOpsAuthError:
        return "invalid_auth"
    except FireOpsAccountBlockedError:
        return "account_blocked"
    except FireOpsRateLimitError:
        return "rate_limited"
    except FireOpsConnectionError:
        return "cannot_connect"
    except Exception:  # noqa: BLE001 - unbekannte Fehler im Dialog anzeigen
        LOGGER.exception("Unerwarteter Fehler bei der Prüfung des Anlage-Tokens")
        return "unknown"
    return None


class FireOpsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config Flow für FireOPS."""

    VERSION = 2
    MINOR_VERSION = 2

    _data: dict[str, Any]

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Token eingeben und prüfen; optional Einsatzanlage erlauben."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            await self.async_set_unique_id(_token_unique_id(token))
            self._abort_if_unique_id_configured()
            user_token = (user_input.get(CONF_USER_TOKEN) or "").strip()
            if error := await _async_validate(self.hass, token):
                errors[CONF_API_TOKEN] = error
            elif user_token and (
                error := await _async_validate_user_token(self.hass, user_token)
            ):
                errors[CONF_USER_TOKEN] = error
            else:
                self._data = {CONF_API_TOKEN: token}
                if user_token:
                    self._data[CONF_USER_TOKEN] = user_token
                if user_input.get(CONF_ALLOW_CREATE):
                    return await self.async_step_create_token()
                return self.async_create_entry(
                    title=INTEGRATION_NAME,
                    data=self._data,
                    options={CONF_ALLOW_CREATE: False},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, user_input or {}
            ),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_create_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Eigener Token für die Einsatzanlage (nur `operation:create`)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            create_token = user_input[CONF_CREATE_TOKEN].strip()
            if error := await _async_validate_create_token(self.hass, create_token):
                errors[CONF_CREATE_TOKEN] = error
            else:
                return self.async_create_entry(
                    title=INTEGRATION_NAME,
                    data={**self._data, CONF_CREATE_TOKEN: create_token},
                    options={CONF_ALLOW_CREATE: True},
                )
        return self.async_show_form(
            step_id="create_token",
            data_schema=CREATE_TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Startet, wenn FireOPS den Token ablehnt."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neuen Token abfragen."""
        return await self._async_replace_token(
            "reauth_confirm", self._get_reauth_entry(), user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Token austauschen, z. B. nach Ändern der Permissions."""
        return await self._async_replace_token(
            "reconfigure", self._get_reconfigure_entry(), user_input
        )

    async def _async_replace_token(
        self,
        step_id: str,
        entry: ConfigEntry,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        """Gemeinsamer Ablauf für Reauth und Neu konfigurieren."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            if error := await _async_validate(self.hass, token):
                errors[CONF_API_TOKEN] = error
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=_token_unique_id(token),
                    data_updates={CONF_API_TOKEN: token},
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FireOpsOptionsFlow:
        """Optionen-Dialog bereitstellen."""
        return FireOpsOptionsFlow()


class FireOpsOptionsFlow(OptionsFlowWithReload):
    """Optionen; Speichern lädt den Eintrag automatisch neu."""

    config_entry: FireOpsConfigEntry

    def __init__(self) -> None:
        """Zwischenspeicher für den zweiten Schritt."""
        self._options: dict[str, Any] = {}

    def _create_enabled(self) -> bool:
        """Ist die Einsatzanlage derzeit erlaubt (Häkchen + Token)?"""
        return bool(
            self.config_entry.options.get(CONF_ALLOW_CREATE)
            and self.config_entry.data.get(CONF_CREATE_TOKEN)
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen einstellen."""
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**options}
            for key, _default, minimum in INTERVAL_OPTIONS:
                data[key] = min(MAX_INTERVAL, max(minimum, int(user_input[key])))
            if CONF_ABSENCE_DURATION in user_input:
                data[CONF_ABSENCE_DURATION] = int(user_input[CONF_ABSENCE_DURATION])
            # Eigener Token für die Abwesenheit (User API).
            use_user = bool(user_input.get(CONF_USE_USER_TOKEN))
            new_user_token = (user_input.get(CONF_USER_TOKEN) or "").strip()
            if not use_user:
                self._set_token(CONF_USER_TOKEN, None)
            elif new_user_token:
                if error := await _async_validate_user_token(self.hass, new_user_token):
                    errors[CONF_USER_TOKEN] = error
                else:
                    self._set_token(CONF_USER_TOKEN, new_user_token)
            elif not self.config_entry.data.get(CONF_USER_TOKEN):
                errors[CONF_USER_TOKEN] = "user_token_required"
            allow = bool(user_input.get(CONF_ALLOW_CREATE))
            data[CONF_ALLOW_CREATE] = allow
            new_token = (user_input.get(CONF_CREATE_TOKEN) or "").strip()

            if not errors:
                if not allow:
                    # Ausschalten löscht den Token der Einsatzanlage sofort.
                    self._set_token(CONF_CREATE_TOKEN, None)
                    return self.async_create_entry(data=data)
                if new_token:
                    if error := await _async_validate_create_token(
                        self.hass, new_token
                    ):
                        errors[CONF_CREATE_TOKEN] = error
                    else:
                        self._set_token(CONF_CREATE_TOKEN, new_token)
                        return self.async_create_entry(data=data)
                elif self.config_entry.data.get(CONF_CREATE_TOKEN):
                    return self.async_create_entry(data=data)
                else:
                    # Neu eingeschaltet: Token im nächsten Schritt abfragen.
                    self._options = data
                    return await self.async_step_create_token()

        schema: dict[Any, Any] = {
            vol.Required(key, default=options.get(key, default)): NumberSelector(
                NumberSelectorConfig(
                    min=minimum,
                    max=MAX_INTERVAL,
                    step=1,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            )
            for key, default, minimum in INTERVAL_OPTIONS
        }
        # Nur sinnvoll, wenn es den Schalter „Abwesenheit“ gibt.
        if (
            self.config_entry.state is ConfigEntryState.LOADED
            and self.config_entry.runtime_data.absence is not None
        ):
            schema[
                vol.Required(
                    CONF_ABSENCE_DURATION,
                    default=options.get(
                        CONF_ABSENCE_DURATION, DEFAULT_ABSENCE_DURATION
                    ),
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=MIN_ABSENCE_DURATION,
                    max=MAX_ABSENCE_DURATION,
                    step=1,
                    unit_of_measurement="h",
                    mode=NumberSelectorMode.BOX,
                )
            )
        has_user_token = bool(self.config_entry.data.get(CONF_USER_TOKEN))
        schema[vol.Required(CONF_USE_USER_TOKEN, default=has_user_token)] = (
            BooleanSelector()
        )
        schema[vol.Optional(CONF_USER_TOKEN)] = PASSWORD
        schema[vol.Required(CONF_ALLOW_CREATE, default=self._create_enabled())] = (
            BooleanSelector()
        )
        if self._create_enabled():
            # Optional: Token der Einsatzanlage austauschen.
            schema[vol.Optional(CONF_CREATE_TOKEN)] = PASSWORD
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_create_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Token der Einsatzanlage beim Einschalten in den Optionen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_CREATE_TOKEN].strip()
            if error := await _async_validate_create_token(self.hass, token):
                errors[CONF_CREATE_TOKEN] = error
            else:
                self._set_token(CONF_CREATE_TOKEN, token)
                return self.async_create_entry(data=self._options)
        return self.async_show_form(
            step_id="create_token",
            data_schema=CREATE_TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    def _set_token(self, key: str, token: str | None) -> None:
        """Zusatz-Token in `entry.data` setzen bzw. löschen."""
        data = dict(self.config_entry.data)
        if token:
            data[key] = token
        else:
            data.pop(key, None)
        if data != dict(self.config_entry.data):
            self.hass.config_entries.async_update_entry(self.config_entry, data=data)
