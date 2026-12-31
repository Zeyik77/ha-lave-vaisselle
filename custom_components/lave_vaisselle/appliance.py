"""Lecture et commande du lave-vaisselle, à travers les entités de Home Connect."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import CARE, DISHWASHER, KEYS, OPTIONS

HOME_CONNECT = "home_connect"
# Home Connect nomme ces programmes « Auto 1 » à « Auto 3 », l'appareil indique leur température.
AUTO = {
    "dishcare_dishwasher_program_auto_1": "Auto 35-45 °C",
    "dishcare_dishwasher_program_auto_2": "Auto 45-65 °C",
    "dishcare_dishwasher_program_auto_3": "Auto 65-75 °C",
}
_UNKNOWN = ("unavailable", "unknown", "")


def _flat(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "_", text.lower())


def find_dishwashers(hass: HomeAssistant) -> dict[str, str]:
    """Lave-vaisselle connus de Home Connect : appareil et nom."""
    devices = dr.async_get(hass)
    found = {}
    for entry in er.async_get(hass).entities.values():
        if entry.platform == HOME_CONNECT and DISHWASHER in entry.unique_id and (device := devices.async_get(entry.device_id or "")):
            found[device.id] = device.name_by_user or device.name or "Lave-vaisselle"
    return found


class Appliance:
    def __init__(self, hass: HomeAssistant, device_id: str) -> None:
        self.hass, self.device_id = hass, device_id
        self.entities: dict[str, str] = {}
        self.care: dict[str, str] = {}
        self.options: dict[str, str] = {}  # options de lavage de l'appareil, tous programmes confondus
        self.option_names: dict[str, str] = {}
        self.disabled: list[str] = []  # capteurs d'entretien désactivés dans Home Connect
        self.names: dict[str, str] = {}

    def resolve(self) -> None:
        """Retrouve les entités, quel que soit leur nom."""
        registry = er.async_get(self.hass)
        self.entities, self.care, self.options, self.disabled = {}, {}, {}, []
        found = {}
        entries = er.async_entries_for_device(registry, self.device_id, include_disabled_entities=True)
        for entry in entries:
            if entry.platform != HOME_CONNECT:
                continue
            for name, key in KEYS.items():
                if entry.unique_id.endswith(f"-{key}") and not entry.disabled_by:
                    self.entities[name] = entry.entity_id
            for key, name in OPTIONS.items():
                if entry.unique_id.endswith(f"-{key}") and not entry.disabled_by:
                    found[name] = entry.entity_id
            for key in CARE:
                if entry.unique_id.endswith(f"-{key}"):
                    if entry.disabled_by:
                        self.disabled.append(entry.entity_id)
                    else:
                        self.care[key] = entry.entity_id
        self.options = {name: found[name] for name in OPTIONS.values() if name in found}
        if "power" not in self.entities:
            # Interrupteur désactivé ou absent : celui d'une autre intégration, pour le même appareil, convient.
            device = dr.async_get(self.hass).async_get(self.device_id)
            serials = [_flat(i[1]) for i in device.identifiers if i[0] == HOME_CONNECT] if device else []
            for entry in registry.entities.values():
                flat = _flat(entry.unique_id)
                if (entry.domain == "switch" and not entry.disabled_by and flat.endswith(_flat(KEYS["power"]))
                        and any(s in flat for s in serials)):
                    self.entities["power"] = entry.entity_id
                    break

    def enable_care(self) -> int:
        registry = er.async_get(self.hass)
        for entity_id in self.disabled:
            registry.async_update_entity(entity_id, disabled_by=None)
        return len(self.disabled)

    async def async_load_names(self) -> None:
        texts = await async_get_translations(self.hass, self.hass.config.language, "entity", {HOME_CONNECT})
        prefix = f"component.{HOME_CONNECT}.entity.select.selected_program.state."
        self.names = {k.removeprefix(prefix): v for k, v in texts.items() if k.startswith(prefix)} | AUTO
        self.option_names = {
            name: texts.get(f"component.{HOME_CONNECT}.entity.switch.{name}.name", name.replace("_", " ").capitalize())
            for name in OPTIONS.values()
        }

    # --- lecture ------------------------------------------------------------------------------------------------

    def _state(self, name: str) -> State | None:
        return self.hass.states.get(self.entities[name]) if name in self.entities else None

    def value(self, name: str) -> str | None:
        state = self._state(name)
        return None if state is None or state.state in _UNKNOWN else state.state

    @property
    def operation(self) -> str | None:
        return self.value("operation")

    @property
    def end(self) -> datetime | None:
        """Fin prévue, à la minute : elle bouge de quelques secondes à chaque nouvelle."""
        end = dt_util.parse_datetime(self.value("finish") or "")
        return end.replace(second=0, microsecond=0) if end else None

    @property
    def progress(self) -> float | None:
        try:
            return float(self.value("progress") or "")
        except ValueError:
            return None

    @property
    def programs(self) -> list[str]:
        for name in ("active", "selected"):
            if name not in self.entities:
                continue
            state = self._state(name)
            options = state.attributes.get("options") if state else None
            if not options and (entry := er.async_get(self.hass).async_get(self.entities[name])):
                options = (entry.capabilities or {}).get("options")
            if options:
                return list(options)
        return []

    def program_name(self, program: str | None) -> str:
        if not program:
            return ""
        return self.names.get(program) or program.removeprefix("dishcare_dishwasher_program_").replace("_", " ").capitalize()

    def offered(self) -> dict[str, bool]:
        """Options du programme choisi sur l'appareil ; Home Connect rend les autres indisponibles."""
        states = {name: self.hass.states.get(entity_id) for name, entity_id in self.options.items()}
        return {name: state.state == "on" for name, state in states.items() if state and state.state != "unavailable"}

    def cares(self) -> dict[str, tuple[str, str]]:
        """Entretien signalé par l'appareil : le plus urgent de chaque sorte."""
        found: dict[str, tuple[str, str]] = {}
        for key, (kind, text) in CARE.items():
            state = self.hass.states.get(self.care[key]) if key in self.care else None
            if state and state.state in ("present", "confirmed") and kind not in found:
                found[kind] = (state.state, text)
        return found

    def care_known(self) -> bool:
        return any((s := self.hass.states.get(e)) and s.state not in _UNKNOWN for e in self.care.values())

    # --- commande -----------------------------------------------------------------------------------------------

    async def async_call(self, name: str, service: str, **data: Any) -> None:
        entity_id = self.entities[name]
        await self.hass.services.async_call(
            entity_id.split(".")[0], service, {"entity_id": entity_id, **data}, blocking=True
        )

    async def async_start(self, program: str, options: dict[str, bool]) -> None:
        if not options:
            await self.async_call("active", "select_option", option=program)
            return
        await self.hass.services.async_call(HOME_CONNECT, "set_program_and_options", {
            "device_id": self.device_id, "affects_to": "active_program", "program": program,
            **{f"dishcare_dishwasher_option_{name}": value for name, value in options.items()},
        }, blocking=True)
