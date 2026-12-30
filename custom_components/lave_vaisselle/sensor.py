"""Étape du lave-vaisselle, qui porte aussi les données lues par la carte."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .const import STAGES
from .entity import DishwasherEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: DishwasherConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([StageSensor(entry.runtime_data, "stage", "sensor.lave_vaisselle_suivi")])


class StageSensor(DishwasherEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STAGES
    _unrecorded_attributes = frozenset({MATCH_ALL})

    @property
    def native_value(self) -> str:
        return self.manager.stage

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.manager.attributes()
