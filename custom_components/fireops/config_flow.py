"""Einrichtungsdialog (Config Flow) der FireOPS-Integration.

- Einrichtung: fragt nur nach dem API-Token und prüft ihn sofort gegen
  `GET /operations/active`.
- Erneute Anmeldung (Reauth): startet automatisch, wenn der Token ungültig
  wird oder die Permission fehlt.
- Optionen: Abfrage-Intervall in Sekunden.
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
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    INTEGRATION_NAME,
    LOGGER,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    TOKEN_URL,
)

TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


def _token_unique_id(token: str) -> str:
    """Eindeutige ID aus dem Token ableiten, ohne den Token selbst zu speichern.

    Verhindert, dass derselbe Token zweimal eingerichtet wird.
    """
    return hashlib.sha256(token.encode()).hexdigest()[:16]


async def _async_validate_token(hass: HomeAssistant, token: str) -> str | None:
    """Prüft den Token. Liefert `None` bei Erfolg, sonst einen Fehlerschlüssel."""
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

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Erster und einziger Schritt: API-Token eingeben."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            await self.async_set_unique_id(_token_unique_id(token))
            self._abort_if_unique_id_configured()

            if (error := await _async_validate_token(self.hass, token)) is None:
                return self.async_create_entry(
                    title=INTEGRATION_NAME, data={CONF_API_TOKEN: token}
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Wird von HA gestartet, wenn der Coordinator ConfigEntryAuthFailed wirft."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neuen Token abfragen und den bestehenden Eintrag aktualisieren."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_API_TOKEN].strip()
            if (error := await _async_validate_token(self.hass, token)) is None:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    unique_id=_token_unique_id(token),
                    data_updates={CONF_API_TOKEN: token},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FireOpsOptionsFlow:
        """Optionen-Dialog bereitstellen."""
        return FireOpsOptionsFlow()


class FireOpsOptionsFlow(OptionsFlow):
    """Optionen: Abfrage-Intervall."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Intervall einstellen."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL, default=current): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
