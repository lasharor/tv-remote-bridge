"""Config and options flow."""

from __future__ import annotations

import ipaddress
import random
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_ENTITY,
    CONF_INPUTS,
    CONF_NAME,
    CONF_PIN,
    CONF_POWER_BUTTON,
    CONF_VERBOSE,
    CONF_WAKE_METHOD,
    CONF_WAKE_ON_ANY_BUTTON,
    CONF_WOL_BROADCAST,
    CONF_WOL_MAC,
    DOMAIN,
    POWER_ACTIONS,
    POWER_TOGGLE,
    WAKE_BOTH,
    WAKE_METHODS,
)


class FakeAppleTVConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a TV: pick its media_player, a name for the phone, and a pairing PIN."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not re.fullmatch(r"\d{4}", user_input[CONF_PIN]):
                errors[CONF_PIN] = "invalid_pin"
            else:
                await self.async_set_unique_id(user_input[CONF_ENTITY])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)

        defaults = user_input or {}
        schema = vol.Schema({
            vol.Required(CONF_ENTITY, default=defaults.get(CONF_ENTITY)): EntitySelector(
                EntitySelectorConfig(domain="media_player")),
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "TV Remote")): str,
            vol.Required(CONF_PIN, default=defaults.get(CONF_PIN, f"{random.randint(0, 9999):04d}")): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Point an existing fake TV at a different media_player without re-pairing."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry, unique_id=user_input[CONF_ENTITY], data_updates={CONF_ENTITY: user_input[CONF_ENTITY]})
        schema = vol.Schema({vol.Required(CONF_ENTITY): EntitySelector(
            EntitySelectorConfig(domain="media_player"))})
        return self.async_show_form(step_id="reconfigure", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FakeAppleTVOptionsFlow()


class FakeAppleTVOptionsFlow(OptionsFlow):
    """Per-TV settings: inputs for the TV button, and what power/wake does."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        opts = {**self.config_entry.options, **(user_input or {})}

        if user_input is not None:
            macs = [m for m in re.split(r"[,\s]+", user_input.get(CONF_WOL_MAC, "")) if m]
            broadcast = user_input.get(CONF_WOL_BROADCAST, "").strip()
            if any(not MAC_RE.fullmatch(m) for m in macs):
                errors[CONF_WOL_MAC] = "invalid_mac"
            elif broadcast and not _valid_ip(broadcast):
                errors[CONF_WOL_BROADCAST] = "invalid_broadcast"
            else:
                return self.async_create_entry(
                    data={**user_input, CONF_WOL_MAC: ", ".join(macs), CONF_WOL_BROADCAST: broadcast})

        state = self.hass.states.get(self.config_entry.data[CONF_ENTITY])
        sources = list(state.attributes.get("source_list") or []) if state else []
        current = list(opts.get(CONF_INPUTS, []))
        for item in current:  # keep earlier choices visible even if the TV is off
            if item not in sources:
                sources.append(item)

        fields: dict[Any, Any] = {}
        if sources:
            fields[vol.Optional(CONF_INPUTS, default=current)] = SelectSelector(
                SelectSelectorConfig(options=sources, multiple=True, sort=True, mode=SelectSelectorMode.DROPDOWN))
        fields[vol.Required(CONF_POWER_BUTTON, default=opts.get(CONF_POWER_BUTTON, POWER_TOGGLE))] = _choice(POWER_ACTIONS)
        fields[vol.Required(CONF_WAKE_METHOD, default=opts.get(CONF_WAKE_METHOD, WAKE_BOTH))] = _choice(WAKE_METHODS)
        fields[vol.Required(CONF_WAKE_ON_ANY_BUTTON, default=opts.get(CONF_WAKE_ON_ANY_BUTTON, True))] = bool
        fields[vol.Optional(CONF_WOL_MAC, default=opts.get(CONF_WOL_MAC, ""))] = str
        fields[vol.Optional(CONF_WOL_BROADCAST, default=opts.get(CONF_WOL_BROADCAST, ""))] = str
        fields[vol.Required(CONF_VERBOSE, default=opts.get(CONF_VERBOSE, False))] = bool

        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(fields), errors=errors,
            description_placeholders={
                "pin": self.config_entry.data[CONF_PIN],
                "inputs_note": "" if sources else "The TV's inputs are not known yet: turn it on and open this dialog again to choose them.\n\n",
            })


MAC_RE = re.compile(r"[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}")


def _valid_ip(value: str) -> bool:
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True


def _choice(options: dict[str, str]) -> SelectSelector:
    return SelectSelector(SelectSelectorConfig(
        options=[SelectOptionDict(value=k, label=v) for k, v in options.items()],
        mode=SelectSelectorMode.DROPDOWN))
