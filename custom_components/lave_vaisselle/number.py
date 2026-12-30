"""Tablettes restantes."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .entity import DishwasherEntity
from .manager import MAX_STOCK


async def async_setup_entry(
    hass: HomeAssistant, entry: DishwasherConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([Tablets(entry.runtime_data, "tablets", "number.lave_vaisselle_tablettes")])


class Tablets(DishwasherEntity, NumberEntity):
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_STOCK
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> int:
        return self.manager.stock

    async def async_set_native_value(self, value: float) -> None:
        self.manager.set_stock(int(value))
