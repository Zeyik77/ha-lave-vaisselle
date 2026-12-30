"""Démarrage et essai de la notification."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DishwasherConfigEntry
from .entity import DishwasherEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: DishwasherConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    m = entry.runtime_data
    async_add_entities([
        StartButton(m, "start", "button.lave_vaisselle_demarrer"), TestButton(m, "test", "button.lave_vaisselle_tester")
    ])


class StartButton(DishwasherEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self.manager.async_start_program()


class TestButton(DishwasherEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self.manager.async_test()
