"""Lave-vaisselle : lavages, tablettes, notifications et carte, à partir de Home Connect."""

from __future__ import annotations

import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_CARE, CONF_FINISHED, CONF_LOW_FIRST, CONF_LOW_SECOND, CONF_NOTIFY, CONF_PACK, CONF_PROBLEM, CONF_PROGRAM,
    CONF_REMINDER, CONF_REMINDER_TIME, DOMAIN, OPTIONS, PLATFORMS,
)
from .frontend import async_remove_card, async_setup_card
from .manager import MAX_STOCK, DishwasherManager

type DishwasherConfigEntry = ConfigEntry[DishwasherManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _count(low: int, high: int):
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


def _time(value: object) -> str:
    """« 21:30 », avec ou sans secondes."""
    if not (found := re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)(:[0-5]\d)?", str(value))):
        raise vol.Invalid("Heure attendue sous la forme 21:30")
    return f"{found[1]}:{found[2]}"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclare les actions."""

    def manager() -> DishwasherManager:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("L'intégration Lave-vaisselle n'est pas chargée")
        return entries[0].runtime_data

    async def configure(call: ServiceCall) -> None:
        manager().configure(dict(call.data))

    async def start(call: ServiceCall) -> None:
        await manager().async_start_program(call.data.get("program"))

    async def pause(call: ServiceCall) -> None:
        await manager().async_press("pause")

    async def resume(call: ServiceCall) -> None:
        await manager().async_press("resume")

    async def stop(call: ServiceCall) -> None:
        await manager().async_press("stop")

    async def set_tablets(call: ServiceCall) -> None:
        manager().set_stock(call.data["value"])

    async def add_pack(call: ServiceCall) -> None:
        manager().add_pack()

    async def enable_care(call: ServiceCall) -> None:
        manager().appliance.enable_care()

    async def set_option(call: ServiceCall) -> None:
        manager().choose_option(call.data["program"], call.data["option"], call.data["value"])

    async def emptied(call: ServiceCall) -> None:
        manager().emptied()

    async def test(call: ServiceCall) -> None:
        await manager().async_test()

    empty = vol.Schema({})
    hass.services.async_register(DOMAIN, "configure", configure, vol.Schema({
        vol.Optional(CONF_NOTIFY): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(CONF_FINISHED): cv.boolean,
        vol.Optional(CONF_REMINDER): cv.boolean,
        vol.Optional(CONF_REMINDER_TIME): _time,
        vol.Optional(CONF_PROBLEM): cv.boolean,
        vol.Optional(CONF_CARE): cv.boolean,
        vol.Optional(CONF_LOW_FIRST): _count(0, 200),
        vol.Optional(CONF_LOW_SECOND): _count(0, 200),
        vol.Optional(CONF_PACK): _count(1, 300),
        vol.Optional(CONF_PROGRAM): cv.string,
    }))
    hass.services.async_register(DOMAIN, "start", start, vol.Schema({vol.Optional("program"): cv.string}))
    hass.services.async_register(DOMAIN, "set_tablets", set_tablets, vol.Schema({vol.Required("value"): _count(0, MAX_STOCK)}))
    hass.services.async_register(DOMAIN, "set_option", set_option, vol.Schema({
        vol.Required("program"): cv.string, vol.Required("option"): vol.In(list(OPTIONS.values())), vol.Required("value"): cv.boolean,
    }))
    for name, handler in (("emptied", emptied), ("pause", pause), ("resume", resume), ("stop", stop), ("add_pack", add_pack),
                          ("enable_care", enable_care), ("test", test)):
        hass.services.async_register(DOMAIN, name, handler, empty)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DishwasherConfigEntry) -> bool:
    manager = DishwasherManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    await async_setup_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(manager.async_stop)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DishwasherConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.store.async_save(entry.runtime_data.data())
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: DishwasherConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    await async_remove_card(hass)
