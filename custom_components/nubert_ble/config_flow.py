"""Model discovery and configuration for the Nubert BLE integration."""
from __future__ import annotations

from typing import Any

import probatio

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import DOMAIN
from .model_config import advertised_name
from .models import CONF_MODEL, MODEL_AUTO, MODEL_CHOICES, resolve_model


def _model_schema(default: str = MODEL_AUTO) -> probatio.Schema:
    return probatio.Schema({probatio.Required(CONF_MODEL, default=default): SelectSelector(
        SelectSelectorConfig(options=list(MODEL_CHOICES), translation_key="model", mode=SelectSelectorMode.DROPDOWN)
    )})


class NubertConfigFlow(ConfigFlow, domain=DOMAIN):
    """Select a model using the advertised name or an explicit user choice."""

    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> NubertOptionsFlow:
        return NubertOptionsFlow()

    def __init__(self) -> None:
        self._discovered_address: str | None = None
        self._discovered_name: str | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovered_address = discovery_info.address
        self._discovered_name = discovery_info.name or discovery_info.address
        self.context["title_placeholders"] = {"name": self._discovered_name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            selection = user_input.get(CONF_MODEL, MODEL_AUTO)
            errors = self._model_errors(selection, self._discovered_name)
            if not errors:
                return self.async_create_entry(
                    title=self._discovered_name or self._discovered_address,
                    data={CONF_ADDRESS: self._discovered_address, CONF_MODEL: selection},
                )
        return self.async_show_form(
            step_id="bluetooth_confirm",
            data_schema=_model_schema(),
            errors=errors,
            description_placeholders={"name": self._discovered_name or ""},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            name = advertised_name(self.hass, address)
            selection = user_input.get(CONF_MODEL, MODEL_AUTO)
            errors = self._model_errors(selection, name)
            if not errors:
                return self.async_create_entry(
                    title=name or address, data={CONF_ADDRESS: address, CONF_MODEL: selection}
                )

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema({
                probatio.Required(CONF_ADDRESS): str, **_model_schema().schema,
            }),
            errors=errors,
        )

    @staticmethod
    def _model_errors(selection: str, name: str | None) -> dict[str, str]:
        if selection not in MODEL_CHOICES:
            return {CONF_MODEL: "invalid_model"}
        if resolve_model(selection, name) is None:
            return {CONF_MODEL: "unknown_model"}
        return {}


class NubertOptionsFlow(OptionsFlowWithReload):
    """Allow overriding an ambiguous or migrated model without replacing the entry."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            selection = user_input[CONF_MODEL]
            if selection not in MODEL_CHOICES:
                errors[CONF_MODEL] = "invalid_model"
            else:
                # Automatic can be saved offline; setup retries until the name is known.
                return self.async_create_entry(
                    title="", data={**self.config_entry.options, CONF_MODEL: selection}
                )
        default = self.config_entry.options.get(
            CONF_MODEL, self.config_entry.data.get(CONF_MODEL, MODEL_AUTO)
        )
        return self.async_show_form(step_id="init", data_schema=_model_schema(default), errors=errors)
