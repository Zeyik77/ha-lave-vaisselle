"""Suivi des lavages, des tablettes et des notifications."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .appliance import HOME_CONNECT, Appliance
from .const import (
    ACTION_START, BUSY, CLEAN_FOR, CONF_CARE, CONF_DEVICE, CONF_FINISHED, CONF_LOW_FIRST, CONF_LOW_SECOND, CONF_NOTIFY,
    CONF_PACK, CONF_PROBLEM, CONF_PROGRAM, CONF_REMINDER, CONF_REMINDER_TIME, CONF_STOCK, DAYS, DEFAULTS, DOMAIN,
    FORGOTTEN, LATE, LOST_AFTER_END, NEARLY_DONE, NO_TABLET, OPTIONS_WAIT, PAUSE_ALERT, PROBLEM_ALERT,
    REMINDER_GRACE, RUNNING, START_CHECK, START_WAIT, STEADY, STOPPED_EARLY, TICK, WITHOUT_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)
MAX_STOCK = 999


def _date(iso: str) -> datetime:
    return dt_util.parse_datetime(iso, raise_on_error=True)


def clock(when: datetime) -> str:
    local = dt_util.as_local(when)
    return f"{local.hour} h {local.minute:02d}"


def lasting(delta: timedelta) -> str:
    minutes = max(1, round(delta.total_seconds() / 60))
    hours, rest = divmod(minutes, 60)
    return f"{hours} h{f' {rest:02d}' if rest else ''}" if hours else f"{minutes} min"


def left(stock: int) -> str:
    return "Plus de tablettes" if stock <= 0 else f"Il reste {stock} tablette{'s' if stock > 1 else ''}"


class DishwasherManager:
    """Source unique de vérité, partagée par les entités, les actions et la carte. Dates en UTC, au format ISO."""

    _SAVED = ("stock", "cycle", "done", "history", "since", "last_program", "warned_low", "warned_care", "reminded",
              "choices", "supports")

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass, self.entry = hass, entry
        self.store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.appliance = Appliance(hass, entry.data[CONF_DEVICE])
        self.stock: int = entry.data.get(CONF_STOCK, 0)
        self.cycle: dict[str, Any] | None = None  # lavage en cours
        self.done: dict[str, Any] | None = None  # lavage fini, vaisselle pas encore sortie
        self.history: list[dict[str, Any]] = []
        self.since = dt_util.utcnow().isoformat()
        self.last_program = ""
        self.warned_low: int | None = None  # seuil de tablettes déjà annoncé
        self.warned_care: list[str] = []
        self.reminded = ""  # dernier jour du rappel du soir
        self.choices: dict[str, dict[str, bool]] = {}  # options voulues, programme par programme
        self.supports: dict[str, list[str]] = {}  # options proposées par l'appareil, apprises au fil des programmes
        self._selected: tuple[str | None, datetime] = (None, dt_util.utcnow())
        self._first = True  # toute première utilisation
        self._issue: dict[str, Any] | None = None
        self._asked: datetime | None = None  # démarrage demandé, pas encore constaté
        self._starting = False
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._states: CALLBACK_TYPE | None = None
        self._saved: Any = None

    # --- cycle de vie -------------------------------------------------------------------------------------------

    async def async_load(self) -> None:
        if data := await self.store.async_load():
            self._first = False
            for key in self._SAVED:
                if key in data:
                    setattr(self, key, data[key])
            if self.cycle:
                self.cycle["lost"] = self.cycle["lost"] or dt_util.utcnow().isoformat()
        else:
            self.warned_low = self._low()  # déjà bas à l'installation : ne pas l'annoncer
        await self.appliance.async_load_names()
        self.appliance.resolve()

    @callback
    def async_start(self) -> None:
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    @callback
    def _on_started(self, _: HomeAssistant) -> None:
        self._unsubs += [
            async_track_time_interval(self.hass, self._on_change, TICK),
            self.hass.bus.async_listen("mobile_app_notification_action", self._on_action),
            self.hass.bus.async_listen(EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry),
        ]
        self._watch()

    @callback
    def _on_registry(self, event: Event) -> None:
        # Entité renommée, activée ou ajoutée.
        from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

        entity_id = event.data["entity_id"]
        entry = er.async_get(self.hass).async_get(entity_id)
        known = (*self.appliance.entities.values(), *self.appliance.care.values(), *self.appliance.disabled)
        if entity_id in known or event.data.get("old_entity_id") in known or (entry and entry.platform == HOME_CONNECT):
            self._watch()

    @callback
    def _watch(self) -> None:
        if self._states:
            self._states()
        self.appliance.resolve()
        ids = [*self.appliance.entities.values(), *self.appliance.care.values(), *self.appliance.options.values()]
        self._states = async_track_state_change_event(self.hass, ids, self._on_change) if ids else None
        self._on_change()

    @callback
    def async_stop(self) -> None:
        if self._states:
            self._states()
            self._states = None
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def data(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in self._SAVED}

    @callback
    def _on_change(self, _: Any = None) -> None:
        now = dt_util.utcnow()
        self._learn(now)
        self._check_cycle(now)
        self._check_done(now)
        self._check_low(now)
        self._check_issue(now)
        self._check_care()
        self._check_asked(now)
        self._check_reminder()
        self._publish()

    @callback
    def _publish(self) -> None:
        if (data := repr(self.data())) != self._saved:
            self._saved = data
            self.store.async_delay_save(self.data, 5)
        for listener in list(self._listeners):
            listener()

    # --- réglages et état ---------------------------------------------------------------------------------------

    def option(self, key: str) -> Any:
        return self.entry.options.get(key, DEFAULTS[key])

    @callback
    def configure(self, changes: dict[str, Any]) -> None:
        self.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, **changes})
        if CONF_REMINDER_TIME in changes:
            self.reminded = ""
            if dt_util.now() >= self._reminder_at():
                self.reminded = dt_util.now().date().isoformat()  # heure déjà passée : à partir de demain
        if CONF_LOW_FIRST in changes or CONF_LOW_SECOND in changes:
            self.warned_low = self._low()
        if (program := changes.get(CONF_PROGRAM)) and program in self.appliance.programs:
            self.hass.async_create_task(self._async_show(program))
        self._on_change()

    async def _async_show(self, program: str) -> None:
        """Affiche aussi le programme sur l'appareil, s'il est allumé : ses options sont alors connues."""
        a = self.appliance
        if a.operation == "ready" and not self._starting and a.value("selected") not in (None, program):
            try:
                await a.async_call("selected", "select_option", option=program)
            except HomeAssistantError:
                _LOGGER.debug("Programme non affiché sur l'appareil", exc_info=True)

    # --- options de lavage --------------------------------------------------------------------------------------

    def _learn(self, now: datetime) -> None:
        a = self.appliance
        selected = a.value("selected") if a.operation == "ready" else None
        if selected != self._selected[0]:
            self._selected = (selected, now)
        elif selected and now - self._selected[1] >= STEADY and (offered := a.offered()):
            self.supports[selected] = list(offered)

    def options_for(self, program: str) -> dict[str, bool]:
        """Options possibles et leur état ; toutes celles de l'appareil tant que le programme n'est pas connu."""
        a = self.appliance
        if program in WITHOUT_OPTIONS:
            return {}
        live = a.offered() if a.value("selected") == program else {}
        known = self.supports.get(program, a.options)
        return {o: self.choices.get(program, {}).get(o, live.get(o, False)) for o in a.options if o in known}

    @callback
    def choose_option(self, program: str, option: str, value: bool) -> None:
        if option not in self.appliance.options:
            raise ServiceValidationError("Option inconnue de cet appareil")
        self.choices = {**self.choices, program: {**self.choices.get(program, {}), option: value}}
        self._on_change()

    @callback
    def emptied(self) -> None:
        self.done = None
        self._clear("termine")
        self._on_change()

    def describe(self, program: str) -> str:
        """« Éco 50 °C, demi-charge »."""
        names = [self.appliance.option_names[o].lower() for o, on in self.options_for(program).items() if on]
        return ", ".join(filter(None, [self.appliance.program_name(program), *names]))

    @property
    def stage(self) -> str:
        operation = self.appliance.operation
        if operation == "error" or operation == "actionrequired":
            return "probleme"
        if operation == "pause":
            return "pause"
        if self.cycle:
            return "lavage"  # y compris pendant une coupure de Home Connect
        if operation == "delayedstart":
            return "differe"
        if self.done:
            return "termine"
        if operation is None:
            return "indisponible"
        off = self.appliance.value("power") == "off" or (self.appliance.value("power") is None and operation == "inactive")
        return "arret" if off else "pret"

    @property
    def program(self) -> str:
        """Programme qu'un démarrage lancerait."""
        return self.option(CONF_PROGRAM) or self.appliance.value("selected") or self.last_program

    def attributes(self) -> dict[str, Any]:
        a = self.appliance
        oldest = (dt_util.utcnow() - timedelta(days=DAYS)).isoformat()
        end = a.end if self.stage == "differe" else None
        return {
            "integration": DOMAIN,
            "cycle": {**self.cycle, "progress": a.progress} if self.cycle else None,
            "done": self.done, "delayed_end": end.isoformat() if end else None,
            "stock": self.stock, "history": [h for h in reversed(self.history) if h["at"] >= oldest],
            "days_left": self.days_left(),
            "program": self.program, "programs": {p: a.program_name(p) for p in dict.fromkeys([*a.programs, self.program]) if p},
            "care": [text for _, text in a.cares().values()], "care_disabled": len(a.disabled),
            "options": {p: [[o, a.option_names[o], on] for o, on in self.options_for(p).items()]
                        for p in dict.fromkeys([*a.programs, self.program]) if p},
            "door": a.value("door"), "remote_start": a.value("remote_start"),
            "entities": a.entities, "settings": {k: self.option(k) for k in DEFAULTS},
        }

    # --- lavages ------------------------------------------------------------------------------------------------

    def _check_cycle(self, now: datetime) -> None:
        a, operation = self.appliance, self.appliance.operation
        if (selected := a.value("selected")) and selected != self.last_program:
            self.last_program = selected
        cycle = self.cycle
        if operation is None:
            if cycle:
                cycle["lost"] = cycle["lost"] or now.isoformat()
                if cycle["end"] and now >= _date(cycle["end"]) + LOST_AFTER_END:
                    self._close(now, finished=True, end=_date(cycle["end"]))
            return
        if operation in RUNNING:
            if cycle and cycle["lost"] and cycle["end"] and now >= _date(cycle["end"]) + FORGOTTEN:
                self._close(now, finished=True, end=_date(cycle["end"]))
            if not self.cycle:
                self._open(now)
            self._follow()
        elif cycle and operation not in ("aborting", "error"):
            end = _date(cycle["end"]) if cycle["end"] else None
            finished = operation == "finished" or (
                now >= end - NEARLY_DONE if end else now - _date(cycle["at"]) >= timedelta(minutes=30))
            self._close(now, finished, end if cycle["lost"] and end and end < now else now)
        self._first = False

    def _open(self, now: datetime) -> None:
        # counted : 1 tablette retirée, 0 pas encore, None ne pas compter (lavage commencé avant l'installation).
        self.cycle = {"at": now.isoformat(), "program": None, "end": None, "counted": None if self._first else 0, "lost": None}
        self.done = None
        self._clear("rappel")
        self._clear("termine")

    def _follow(self) -> None:
        cycle, a = self.cycle, self.appliance
        cycle["lost"] = None
        cycle["program"] = a.value("active") or cycle["program"] or a.value("selected")
        if end := a.end:
            cycle["end"] = end.isoformat()
        if cycle["counted"] is not None:
            self._count(cycle["program"] not in NO_TABLET)

    def _count(self, used: bool) -> None:
        cycle = self.cycle
        if used and not cycle["counted"]:
            if self.stock <= 0:
                cycle["counted"] = None  # le compte était faux : ne pas retirer après un réapprovisionnement
                return
            self.stock -= 1
            cycle["counted"] = 1
        elif not used and cycle["counted"]:
            self.stock += 1
            cycle["counted"] = 0

    def _close(self, now: datetime, finished: bool, end: datetime) -> None:
        cycle = self.cycle
        if not finished and cycle["counted"] and end - _date(cycle["at"]) < STOPPED_EARLY:
            self._count(False)
        self.cycle = None
        oldest = (now - timedelta(days=DAYS)).isoformat()
        self.history = [h for h in self.history if h["at"] >= oldest]
        self.history.append({"at": cycle["at"], "end": end.isoformat(), "program": cycle["program"], "finished": finished,
                             "tablet": bool(cycle["counted"])})
        if not finished:
            return
        self.done = {"at": end.isoformat(), "program": cycle["program"], "shut": self.appliance.value("door") != "open"}
        if self.option(CONF_FINISHED) and now - end < LATE:
            length = lasting(end - _date(cycle["at"]))
            name = self.appliance.program_name(cycle["program"])
            self._notify("⚡️ Lave-vaisselle terminé", f"{f'{name}, {length}' if name else length}. {left(self.stock)}.", "termine")

    def _check_done(self, now: datetime) -> None:
        if not self.done:
            return
        door = self.appliance.value("door")
        if door in ("closed", "locked"):
            self.done["shut"] = True  # certains modèles entrouvrent la porte pour sécher
        if (door == "open" and self.done["shut"]) or now - _date(self.done["at"]) >= CLEAN_FOR:
            self.done = None

    # --- tablettes ----------------------------------------------------------------------------------------------

    def _low(self) -> int | None:
        return min((t for t in (self.option(CONF_LOW_FIRST), self.option(CONF_LOW_SECOND), 0) if self.stock <= t), default=None)

    def _check_low(self, now: datetime) -> None:
        # Un lavage tout juste lancé peut encore être arrêté, ou se révéler un prérinçage.
        if self.cycle and now - _date(self.cycle["at"]) < STOPPED_EARLY:
            return
        low = self._low()
        if low is not None and (self.warned_low is None or low < self.warned_low):
            days = self.days_left()
            self._notify("🚨 Tablettes lave-vaisselle", f"{left(self.stock)}{f', environ {days} jours' if days else ''}.", "tablettes")
        self.warned_low = low

    def days_left(self) -> int | None:
        """Jours de réserve au rythme des dernières semaines, une fois ce rythme connu."""
        now = dt_util.utcnow()
        days = min(DAYS, (now - _date(self.since)).days)
        used = sum(h["tablet"] and _date(h["at"]) >= now - timedelta(days=DAYS) for h in self.history)
        return round(self.stock * days / used) if days >= 14 and used >= 5 and self.stock else None

    @callback
    def set_stock(self, value: int) -> None:
        self.stock = max(0, min(MAX_STOCK, int(value)))
        self.warned_low = self._low()  # compté à la main : inutile de l'annoncer
        if self.warned_low is None:
            self._clear("tablettes")
        self._on_change()

    # --- autres alertes -----------------------------------------------------------------------------------------

    def _check_issue(self, now: datetime) -> None:
        kind = self.stage if self.stage in ("pause", "probleme") else None
        if kind != (self._issue or {}).get("kind"):
            if self._issue and self._issue["sent"]:
                self._clear("probleme")
            self._issue = {"kind": kind, "at": now, "sent": False} if kind else None
        if not self._issue or self._issue["sent"] or not self.option(CONF_PROBLEM):
            return
        if now - self._issue["at"] < (PAUSE_ALERT if kind == "pause" else PROBLEM_ALERT):
            return
        self._issue["sent"] = True
        if kind == "pause":
            door = " La porte est ouverte." if self.appliance.value("door") == "open" else ""
            self._notify("⏸️ Lave-vaisselle en pause", f"Depuis {lasting(now - self._issue['at'])}.{door}", "probleme")
        else:
            error = self.appliance.operation == "error"
            self._notify("⚠️ Lave-vaisselle arrêté", "Il signale une erreur." if error else "Il attend une action de ta part.", "probleme")

    def _check_care(self) -> None:
        if not self.appliance.care_known():
            return  # Home Connect muet : ne rien en déduire
        cares = self.appliance.cares()
        for kind, (state, text) in cares.items():
            if kind not in self.warned_care and state == "present" and self.option(CONF_CARE):
                self._notify("🧂 Lave-vaisselle", f"{text}.", kind)
        for kind in self.warned_care:
            if kind not in cares:
                self._clear(kind)
        self.warned_care = sorted(cares)

    def _reminder_at(self) -> datetime:
        hour, minute = map(int, self.option(CONF_REMINDER_TIME).split(":")[:2])
        return dt_util.now().replace(hour=hour, minute=minute, second=0, microsecond=0)

    def _check_reminder(self) -> None:
        now, at = dt_util.now(), self._reminder_at()
        today = now.date().isoformat()
        if self.reminded == today or not at <= now < at + REMINDER_GRACE:
            return
        self.reminded = today
        if not self.option(CONF_REMINDER) or self.stage in BUSY:
            return
        if self.appliance.operation is None:
            self._notify("💦 Lave-vaisselle", "À démarrer sur l'appareil : Home Connect ne répond pas.", "rappel")
            return
        parts = ["Voulez-vous démarrer le lave-vaisselle ?"]
        if self.done:
            parts.insert(0, f"Dernier lavage terminé à {clock(_date(self.done['at']))}, pas encore vidé.")
        if name := self.describe(self.program):
            parts.append(f"Programme : {name}.")
        self._notify("💦 Lave-vaisselle", " ".join(parts), "rappel", start=True)

    # --- commandes ----------------------------------------------------------------------------------------------

    def _reason(self, err: Exception) -> str:
        if self.appliance.value("door") == "open":
            return "La porte est ouverte."
        if self.appliance.value("remote_start") == "off":
            return "Active le démarrage à distance sur l'appareil."
        return str(err) or "Home Connect a refusé le démarrage."

    async def async_start_program(self, program: str | None = None) -> None:
        a = self.appliance
        if self._starting:
            raise ServiceValidationError("Démarrage déjà en cours")
        if self.stage in BUSY:
            raise ServiceValidationError("Un programme est déjà en cours")
        if a.operation is None or "active" not in a.entities:
            raise ServiceValidationError("Le lave-vaisselle ne répond pas à Home Connect")
        # Avant l'allumage, qui remet le programme et les options par défaut.
        wanted = program or self.program
        options = self._to_send(wanted)
        refused: list[str] = []
        self._starting = True
        try:
            if a.value("power") == "off":
                await a.async_call("power", "turn_on")
                for _ in range(START_WAIT):
                    if a.value("power") == "on" and a.operation not in (None, "inactive"):
                        break
                    await asyncio.sleep(1)
            wanted = wanted or a.value("selected")
            if not wanted or wanted not in a.programs:
                raise ServiceValidationError("Choisis d'abord un programme sur la carte")
            if options and wanted not in self.supports:
                await self._async_discover(wanted)
            if wanted in self.supports:
                refused = [a.option_names[o] for o, on in options.items() if on and o not in self.supports[wanted]]
                options = {o: on for o, on in options.items() if o in self.supports[wanted]}
            await a.async_start(wanted, options)
        except ServiceValidationError:
            raise
        except HomeAssistantError as err:
            raise HomeAssistantError(self._reason(err)) from err
        finally:
            self._starting = False
        if refused:
            name = a.program_name(wanted)
            self._notify("💦 Lave-vaisselle", f"Lancé sans {', '.join(refused).lower()} : {name} ne le propose pas.", "options")
        self._on_change()

    def _to_send(self, program: str) -> dict[str, bool]:
        """Uniquement les options activées ou changées à la main : l'appareil garde ses valeurs pour les autres."""
        chosen = self.choices.get(program, {})
        return {o: on for o, on in self.options_for(program).items() if on or o in chosen}

    async def _async_discover(self, program: str) -> None:
        """Choisit le programme sur l'appareil pour savoir quelles options il accepte."""
        a = self.appliance
        if "selected" not in a.entities:
            return
        if a.value("selected") != program:
            await a.async_call("selected", "select_option", option=program)
            await asyncio.sleep(3)  # les options affichées sont encore celles du programme précédent
        for _ in range(OPTIONS_WAIT):
            if a.value("selected") == program and (offered := a.offered()):
                self.supports[program] = list(offered)
                return
            await asyncio.sleep(1)

    async def async_press(self, name: str) -> None:
        if name not in self.appliance.entities:
            raise ServiceValidationError("Commande absente de Home Connect pour cet appareil")
        await self.appliance.async_call(name, "press")

    @callback
    def _on_action(self, event: Event) -> None:
        if event.data.get("action") == ACTION_START:
            self.hass.async_create_task(self._async_start_from_phone())

    async def _async_start_from_phone(self) -> None:
        """Le téléphone n'affiche pas les erreurs : la réponse arrive par notification."""
        try:
            await self.async_start_program()
        except HomeAssistantError as err:
            self._notify("⚠️ Lave-vaisselle non démarré", str(err), "rappel")
            return
        self._asked = dt_util.utcnow()
        self._on_change()

    def _check_asked(self, now: datetime) -> None:
        if not self._asked:
            return
        if self.cycle:
            if not self.cycle["end"] and now - self._asked < START_CHECK:
                return
            name = self.appliance.program_name(self.cycle["program"]) or "Programme lancé"
            end = f", fin vers {clock(_date(self.cycle['end']))}" if self.cycle["end"] else ""
            self._notify("💦 Lave-vaisselle démarré", f"{name}{end}.", "rappel")
        elif now - self._asked >= START_CHECK:
            self._notify("⚠️ Lave-vaisselle non démarré", self._reason(Exception("Le programme n'a pas commencé.")), "rappel")
        else:
            return
        self._asked = None

    # --- notifications ------------------------------------------------------------------------------------------

    def _payload(self, title: str, message: str, tag: str, start: bool = False) -> dict[str, Any]:
        return {"title": title, "message": message, "data": {
            "tag": f"{DOMAIN}_{tag}", "ttl": 0, "priority": "high", "notification_icon": "mdi:dishwasher",
            "push": {"interruption-level": "active"},
            "actions": [{"action": ACTION_START, "title": "Démarrer le lave-vaisselle"}] if start else [],
        }}

    @callback
    def _notify(self, title: str, message: str, tag: str, start: bool = False) -> None:
        self._send(self._payload(title, message, tag, start))

    @callback
    def _clear(self, tag: str) -> None:
        self._send({"message": "clear_notification", "data": {"tag": f"{DOMAIN}_{tag}"}}, phones_only=True)

    def _send(self, payload: dict[str, Any], phones_only: bool = False) -> None:
        for target in self.option(CONF_NOTIFY):
            service = target.removeprefix("notify.")
            if phones_only and not service.startswith("mobile_app_"):
                continue
            if self.hass.services.has_service("notify", service):
                self.hass.async_create_task(self._async_send(service, payload))
            else:
                _LOGGER.warning("Service notify.%s introuvable, notification non envoyée", service)

    async def _async_send(self, service: str, payload: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call("notify", service, payload, blocking=True)
        except Exception:  # noqa: BLE001 - un téléphone injoignable ne doit pas bloquer les autres
            _LOGGER.exception("Échec de la notification via notify.%s", service)

    async def async_test(self) -> None:
        targets = [t.removeprefix("notify.") for t in self.option(CONF_NOTIFY)]
        if not targets:
            raise ServiceValidationError("Aucun téléphone choisi dans les réglages")
        if missing := [t for t in targets if not self.hass.services.has_service("notify", t)]:
            raise ServiceValidationError(f"Téléphone introuvable : {', '.join(missing)}")
        payload = self._payload("⚡️ Lave-vaisselle terminé", f"{left(self.stock)}. Ceci est un test.", "test")
        for target in targets:
            await self.hass.services.async_call("notify", target, payload, blocking=True)

    @callback
    def add_pack(self) -> None:
        self.set_stock(self.stock + self.option(CONF_PACK))
