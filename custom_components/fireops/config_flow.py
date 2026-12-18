"""Einrichtungsdialog (Config Flow) der FireOPS-Integration.

- **Einrichtung:** ein einziger API-Token. Pflicht ist `operation:read`;
  geprüft wird mit genau einer Abfrage von `GET /operations/active`.
  Optionale Permissions (`unit:read`, `event:export`, `absence:manage`)
  erkennt die Integration im Betrieb selbst und meldet Fehlendes als
  Reparatur-Hinweis. Fahrzeuge und ÖÖLFV werden hier bewusst NICHT geprüft:
  Sie erlauben nur 1 Anfrage pro Minute, die erste echte Abfrage direkt nach
  der Einrichtung würde sonst ans Limit stoßen.
- **Erneut authentifizieren:** startet, wenn der Token abgelehnt wird.
- **Neu konfigurieren:** Token austauschen.
- **Optionen:** Abfrage-Intervall je API (Operations, ÖÖLFV, User; Standard
  = so schnell wie die Rate Limits erlauben), Dauer der Abwesenheit beim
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
    CONF_EXPORT_INTERVAL,
    CONF_OPERATIONS_INTERVAL,
    CONF_USER_INTERVAL,
    DEFAULT_ABSENCE_DURATION,
    DEFAULT_EXPORT_INTERVAL,
    DEFAULT_OPERATIONS_INTERVAL,
    DEFAULT_USER_INTERVAL,
    DOMAIN,
    INTEGRATION_NAME,
    LOGGER,
    MAX_ABSENCE_DURATION,
    MAX_INTERVAL,
    MIN_ABSENCE_DURATION,
    MIN_EXPORT_INTERVAL,
    MIN_OPERATIONS_INTERVAL,
    MIN_USER_INTERVAL,
    TOKEN_URL,
)

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

# Intervall-Optionen: (Schlüssel, Standard, Minimum laut Rate Limit).
INTERVAL_OPTIONS: tuple[tuple[str, int, int], ...] = (
    (CONF_OPERATIONS_INTERVAL, DEFAULT_OPERATIONS_INTERVAL, MIN_OPERATIONS_INTERVAL),
    (CONF_EXPORT_INTERVAL, DEFAULT_EXPORT_INTERVAL, MIN_EXPORT_INTERVAL),
    (CONF_USER_INTERVAL, DEFAULT_USER_INTERVAL, MIN_USER_INTERVAL),
)

TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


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


class FireOpsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config Flow für FireOPS."""

    VERSION = 2
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Token eingeben und prüfen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            await self.async_set_unique_id(_token_unique_id(token))
            self._abort_if_unique_id_configured()
            if error := await _async_validate(self.hass, token):
                errors[CONF_API_TOKEN] = error
            else:
                return self.async_create_entry(
                    title=INTEGRATION_NAME, data={CONF_API_TOKEN: token}
                )

        return self.async_show_form(
            step_id="user",
            data_schema=TOKEN_SCHEMA,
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

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen einstellen."""
        options = self.config_entry.options
        if user_input is not None:
            data = {**options}
            for key, _default, minimum in INTERVAL_OPTIONS:
                data[key] = min(MAX_INTERVAL, max(minimum, int(user_input[key])))
            if CONF_ABSENCE_DURATION in user_input:
                data[CONF_ABSENCE_DURATION] = int(user_input[CONF_ABSENCE_DURATION])
            return self.async_create_entry(data=data)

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
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
