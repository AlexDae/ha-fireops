"""Einrichtungsdialog (Config Flow) der FireOPS-Integration.

Einrichtung in zwei Schritten:
1. **Operations-API-Token** (Pflicht, Permission `operation:read`, für
   Fahrzeuge zusätzlich `unit:read`). Wird sofort gegen
   `GET /operations/active` geprüft.
2. **User-API-Token** (optional, Permission `absence:manage`). Wird gegen
   `GET /user/absence` geprüft. Leer lassen = ohne Abwesenheit.

Erneute Anmeldung (Reauth): startet, wenn ein Token im Betrieb abgelehnt
wird. Der Dialog prüft vorher, WELCHER Token betroffen ist, und fragt nur
diesen ab. Bis dahin finden keine automatischen Abfragen mit dem
abgelehnten Token statt.

Neu konfigurieren: beide Tokens ändern, User-API-Token hinzufügen oder
entfernen. Optionen: Abfrage-Intervall der Einsätze und Dauer beim
Einschalten des Schalters „Abwesenheit“.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_API_TOKEN, CONF_SCAN_INTERVAL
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
    CONF_REMOVE_USER_API_TOKEN,
    CONF_USER_API_TOKEN,
    DEFAULT_ABSENCE_DURATION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    INTEGRATION_NAME,
    LOGGER,
    MAX_ABSENCE_DURATION,
    MAX_SCAN_INTERVAL,
    MIN_ABSENCE_DURATION,
    MIN_SCAN_INTERVAL,
    TOKEN_URL,
)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

# Welche Prüfung zu welchem Token gehört.
KIND_OPERATIONS = "operations"
KIND_USER = "user"
TOKEN_KIND = {CONF_API_TOKEN: KIND_OPERATIONS, CONF_USER_API_TOKEN: KIND_USER}


def _token_unique_id(token: str) -> str:
    """Eindeutige ID aus dem Operations-Token, ohne den Token zu speichern."""
    return hashlib.sha256(token.encode()).hexdigest()[:16]


async def _async_validate(hass: HomeAssistant, token: str, kind: str) -> str | None:
    """Prüft einen Token mit genau einer Abfrage. `None` = gültig.

    Sonst ein Fehlerschlüssel für den Dialog. Es wird NIE automatisch
    wiederholt (außer einmal bei kurzem Rate Limit, siehe api.py).
    """
    client = FireOpsClient(async_get_clientsession(hass), token)
    try:
        if kind == KIND_OPERATIONS:
            await client.async_get_active_operations()
        else:
            await client.async_get_absence()
    except FireOpsPermissionError:
        return (
            "missing_permission"
            if kind == KIND_OPERATIONS
            else "missing_permission_absence"
        )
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


def _clean(user_input: Mapping[str, Any], key: str) -> str:
    """Token aus dem Formular, ohne Leerzeichen am Rand ('' = nicht angegeben)."""
    value = user_input.get(key)
    return value.strip() if isinstance(value, str) else ""


class FireOpsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config Flow für FireOPS."""

    VERSION = 1

    def __init__(self) -> None:
        """Zwischenspeicher für den mehrstufigen Ablauf."""
        self._operations_token = ""
        self._reauth_keys: list[str] = []

    # ------------------------------------------------------------------
    # Einrichtung
    # ------------------------------------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Schritt 1: Operations-API-Token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = _clean(user_input, CONF_API_TOKEN)
            await self.async_set_unique_id(_token_unique_id(token))
            self._abort_if_unique_id_configured()
            if error := await _async_validate(self.hass, token, KIND_OPERATIONS):
                errors[CONF_API_TOKEN] = error
            else:
                self._operations_token = token
                return await self.async_step_user_api()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_API_TOKEN): PASSWORD}),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_user_api(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Schritt 2: User-API-Token (optional)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = _clean(user_input, CONF_USER_API_TOKEN)
            data = {CONF_API_TOKEN: self._operations_token}
            if not token:
                return self.async_create_entry(title=INTEGRATION_NAME, data=data)
            if error := await _async_validate(self.hass, token, KIND_USER):
                errors[CONF_USER_API_TOKEN] = error
            else:
                data[CONF_USER_API_TOKEN] = token
                return self.async_create_entry(title=INTEGRATION_NAME, data=data)

        return self.async_show_form(
            step_id="user_api",
            data_schema=vol.Schema({vol.Optional(CONF_USER_API_TOKEN): PASSWORD}),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    # ------------------------------------------------------------------
    # Erneute Anmeldung
    # ------------------------------------------------------------------

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Herausfinden, welcher gespeicherte Token abgelehnt wird.

        Jeder gespeicherte Token wird genau einmal geprüft. Nur die mit
        Anmeldefehler werden abgefragt. Lässt sich nichts feststellen (z. B.
        Netzwerkfehler), werden beide angeboten.
        """
        self._reauth_keys = []
        for key in (CONF_API_TOKEN, CONF_USER_API_TOKEN):
            if token := entry_data.get(key):
                error = await _async_validate(self.hass, token, TOKEN_KIND[key])
                if error in (
                    "invalid_auth",
                    "missing_permission",
                    "missing_permission_absence",
                ):
                    self._reauth_keys.append(key)
        if not self._reauth_keys:
            self._reauth_keys = [
                key
                for key in (CONF_API_TOKEN, CONF_USER_API_TOKEN)
                if entry_data.get(key)
            ]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neue(n) Token abfragen und den Eintrag aktualisieren."""
        errors: dict[str, str] = {}
        if user_input is not None:
            updates: dict[str, str] = {}
            for key in self._reauth_keys:
                if not (token := _clean(user_input, key)):
                    continue
                if error := await _async_validate(self.hass, token, TOKEN_KIND[key]):
                    errors[key] = error
                else:
                    updates[key] = token
            if not errors and not updates:
                errors["base"] = "token_required"
            if not errors:
                entry = self._get_reauth_entry()
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=_token_unique_id(updates[CONF_API_TOKEN])
                    if CONF_API_TOKEN in updates
                    else entry.unique_id,
                    data_updates=updates,
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Optional(key): PASSWORD for key in self._reauth_keys}
            ),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    # ------------------------------------------------------------------
    # Neu konfigurieren
    # ------------------------------------------------------------------

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Tokens ändern. Leeres Feld = bisherigen Token behalten."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            updates: dict[str, Any] = dict(entry.data)
            for key in (CONF_API_TOKEN, CONF_USER_API_TOKEN):
                if not (token := _clean(user_input, key)):
                    continue
                if error := await _async_validate(self.hass, token, TOKEN_KIND[key]):
                    errors[key] = error
                else:
                    updates[key] = token
            if user_input.get(CONF_REMOVE_USER_API_TOKEN):
                updates.pop(CONF_USER_API_TOKEN, None)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=_token_unique_id(updates[CONF_API_TOKEN]),
                    data=updates,
                )

        schema: dict[Any, Any] = {
            vol.Optional(CONF_API_TOKEN): PASSWORD,
            vol.Optional(CONF_USER_API_TOKEN): PASSWORD,
        }
        if entry.data.get(CONF_USER_API_TOKEN):
            schema[vol.Optional(CONF_REMOVE_USER_API_TOKEN, default=False)] = (
                BooleanSelector()
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FireOpsOptionsFlow:
        """Optionen-Dialog bereitstellen."""
        return FireOpsOptionsFlow()


class FireOpsOptionsFlow(OptionsFlow):
    """Optionen: Abfrage-Intervall und Dauer beim Einschalten der Abwesenheit."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen einstellen."""
        options = self.config_entry.options
        has_absence = bool(self.config_entry.data.get(CONF_USER_API_TOKEN))

        if user_input is not None:
            data = {CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            if has_absence:
                data[CONF_ABSENCE_DURATION] = int(user_input[CONF_ABSENCE_DURATION])
            elif CONF_ABSENCE_DURATION in options:
                data[CONF_ABSENCE_DURATION] = options[CONF_ABSENCE_DURATION]
            return self.async_create_entry(data=data)

        schema: dict[Any, Any] = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            )
        }
        # Nur sinnvoll, wenn es den Schalter „Abwesenheit“ gibt.
        if has_absence:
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
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
