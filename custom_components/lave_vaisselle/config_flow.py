"""Installation : appareil, tablettes et téléphones. Tout le reste se règle sur la carte."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector as sel

from .appliance import find_dishwashers
from .const import CONF_DEVICE, CONF_NOTIFY, CONF_STOCK, DOMAIN


def _counted(hass: HomeAssistant) -> int:
    """Reprend un compteur de tablettes existant."""
    for state in hass.states.async_all(("counter", "input_number")):
        if re.search(r"tablette|pastille|capsule", state.entity_id):
            try:
                return max(0, int(float(state.state)))
            except ValueError:
                continue
    return 0


class DishwasherConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        devices = find_dishwashers(self.hass)
        if not devices:
            return self.async_abort(reason="no_dishwasher")
        if user_input is not None:
            return self.async_create_entry(
                title="Lave-vaisselle",
                data={CONF_DEVICE: user_input[CONF_DEVICE], CONF_STOCK: int(user_input[CONF_STOCK])},
                options={CONF_NOTIFY: user_input.get(CONF_NOTIFY, [])},
            )
        phones = sorted(
            f"notify.{s}" for s in self.hass.services.async_services_for_domain("notify") if s.startswith("mobile_app_")
        )
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_DEVICE, default=next(iter(devices))): sel.SelectSelector(sel.SelectSelectorConfig(
                options=[sel.SelectOptionDict(value=k, label=v) for k, v in devices.items()], mode=sel.SelectSelectorMode.DROPDOWN,
            )),
            vol.Required(CONF_STOCK, default=_counted(self.hass)): sel.NumberSelector(
                sel.NumberSelectorConfig(min=0, max=999, mode=sel.NumberSelectorMode.BOX)
            ),
            vol.Optional(CONF_NOTIFY, default=phones if len(phones) == 1 else []): sel.SelectSelector(
                sel.SelectSelectorConfig(options=phones, multiple=True, custom_value=True)
            ),
        }))
