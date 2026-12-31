"""Tests dans un vrai cœur Home Assistant, avec un lave-vaisselle Home Connect simulé."""
import asyncio
from datetime import datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol
import yaml
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

import custom_components.lave_vaisselle.manager as mod
from custom_components.lave_vaisselle.const import ACTION_START, CARD_FILE, DEFAULTS, KEYS, VERSION

D = "lave_vaisselle"
S = "sensor.lave_vaisselle_suivi"
N = "number.lave_vaisselle_tablettes"
PHONE = "notify.mobile_app_iphone_thomas"
ID = "014040394660001619"
P = "dishcare_dishwasher_program_"
ECO, FAST, RINSE = f"{P}eco_50", f"{P}quick_45", f"{P}pre_rinse"
T0 = datetime(2026, 12, 30, 12, 0, tzinfo=ZoneInfo("Europe/Paris"))
E = {
    "operation": "sensor.lave_vaisselle_etat", "door": "sensor.lave_vaisselle_porte",
    "remote_start": "binary_sensor.lave_vaisselle_demarrage_a_distance", "finish": "sensor.lave_vaisselle_fin",
    "progress": "sensor.lave_vaisselle_progression", "active": "select.lave_vaisselle_programme_actif",
    "selected": "select.lave_vaisselle_programme_selectionne", "power": "switch.lave_vaisselle_alimentation",
    "pause": "button.lave_vaisselle_pause", "resume": "button.lave_vaisselle_reprendre", "stop": "button.lave_vaisselle_arret",
}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


class Machine:
    """Se comporte comme l'appareil vu par Home Connect."""

    def __init__(self, hass, freezer):
        self.hass, self.freezer, self.sent, self.calls = hass, freezer, [], []
        self.refuse = None
        self.dead = False
        self.default = ECO
        self.offers, self.options = {ECO: ("half_load", "extra_dry"), FAST: ("extra_dry",)}, {}

    def set(self, name, value, **attributes):
        old = self.hass.states.get(E[name])
        self.hass.states.async_set(E[name], value, attributes or (old.attributes if old else {}))

    def show(self, program):
        """Seules les options du programme choisi sont disponibles."""
        self.set("selected", program)
        for name, entity_id in self.options.items():
            self.hass.states.async_set(entity_id, "off" if name in self.offers.get(program, ()) else "unavailable")

    async def go(self, **values):
        for name, value in values.items():
            self.set(name, value)
        await self.hass.async_block_till_done()

    async def run(self, program=ECO, minutes=180):
        end = dt_util.utcnow() + timedelta(minutes=minutes)
        await self.go(active=program, finish=end.isoformat(), power="on", operation="run")

    async def finish(self):
        await self.go(operation="finished")
        await self.go(operation="inactive", power="off", active="unknown", finish="unavailable", selected="unknown")

    async def lose(self):
        await self.go(**{k: "unavailable" for k in E})

    async def wait(self, minutes):
        for _ in range(int(minutes * 2)):
            self.freezer.tick(30)
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    async def until(self, hour, minute, days=0):
        self.freezer.move_to((T0 + timedelta(days=days)).replace(hour=hour, minute=minute))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()

    async def tap(self):
        self.hass.bus.async_fire("mobile_app_notification_action", {"action": ACTION_START})
        await self.hass.async_block_till_done()

    @property
    def titles(self):
        return [n["title"] for n in self.sent if "title" in n]

    @property
    def stage(self):
        return self.hass.states.get(S).state

    @property
    def stock(self):
        return int(float(self.hass.states.get(N).state))


@pytest.fixture
async def m(hass, freezer, monkeypatch):
    await hass.config.async_set_time_zone("Europe/Paris")
    hass.config.language = "fr"
    freezer.move_to(T0)
    machine = Machine(hass, freezer)
    hc = MockConfigEntry(domain="home_connect")
    hc.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=hc.entry_id, identifiers={("home_connect", ID)}, name="Lave-vaisselle")
    registry = er.async_get(hass)

    def add(entity_id, key, platform="home_connect", **more):
        domain, name = entity_id.split(".")
        return registry.async_get_or_create(domain, platform, f"{ID}-{key}", suggested_object_id=name,
                                            config_entry=hc, device_id=device.id, **more)

    for name, entity_id in E.items():
        add(entity_id, KEYS[name])
    machine.salt = add("sensor.lave_vaisselle_sel", "Dishcare.Dishwasher.Event.SaltLack",
                       disabled_by=er.RegistryEntryDisabler.INTEGRATION).entity_id
    for key, name in (("HalfLoad", "half_load"), ("ExtraDry", "extra_dry")):
        machine.options[name] = add(f"switch.lave_vaisselle_{name}", f"Dishcare.Dishwasher.Option.{key}").entity_id
        hass.states.async_set(machine.options[name], "unavailable")
    machine.device, machine.hc = device.id, hc
    machine.set("active", "unknown", options=[ECO, FAST, RINSE])
    machine.set("selected", ECO, options=[ECO, FAST, RINSE])
    await machine.go(operation="inactive", door="closed", remote_start="on", power="off", pause="unknown", resume="unknown", stop="unknown")

    async def notify(call):
        machine.sent.append(dict(call.data))

    async def turn_on(call):
        machine.calls.append("on")
        machine.set("power", "on")
        machine.set("operation", "ready")
        machine.show(machine.default)

    async def select(call):
        if call.data["entity_id"] == E["selected"]:
            machine.calls.append(("selected", call.data["option"]))
            machine.show(call.data["option"])
            return
        machine.calls.append(call.data["option"])
        if machine.refuse:
            raise HomeAssistantError(machine.refuse)
        if not machine.dead:
            machine.set("active", call.data["option"])
            machine.set("finish", (dt_util.utcnow() + timedelta(minutes=100)).isoformat())
            machine.set("operation", "run")

    async def start_with(call):
        data = dict(call.data)
        assert data.pop("device_id") == machine.device and data.pop("affects_to") == "active_program"
        program = data.pop("program")
        machine.calls.append((program, {k.removeprefix("dishcare_dishwasher_option_"): v for k, v in data.items()}))
        machine.set("active", program)
        machine.set("operation", "run")

    hass.services.async_register("home_connect", "set_program_and_options", start_with)

    def pressed(event):  # le vrai service existe dès que l'intégration a créé ses propres boutons
        if event.data["domain"] == "button":
            machine.calls.append(event.data["service_data"]["entity_id"])

    hass.bus.async_listen("call_service", pressed)
    hass.services.async_register("notify", "mobile_app_iphone_thomas", notify)
    hass.services.async_register("switch", "turn_on", turn_on)
    hass.services.async_register("select", "select_option", select)
    real = asyncio.sleep
    monkeypatch.setattr(mod.asyncio, "sleep", lambda s: real(0))
    return machine


async def setup(m, stock=40, **options):
    e = MockConfigEntry(domain=D, title="Lave-vaisselle", data={"device": m.device, "stock": stock}, options={"notify": [PHONE], **options})
    e.add_to_hass(m.hass)
    assert await m.hass.config_entries.async_setup(e.entry_id)
    await m.hass.async_block_till_done()
    m.entry = e
    return e


async def call(m, name, **data):
    await m.hass.services.async_call(D, name, data, blocking=True)
    await m.hass.async_block_till_done()


async def test_full_wash(m):
    await setup(m)
    assert m.stage == "arret" and m.stock == 40
    await m.run()
    assert m.stage == "lavage" and m.stock == 39
    await m.wait(180)
    await m.finish()
    assert m.titles == ["⚡️ Lave-vaisselle terminé"]
    assert m.sent[-1]["message"] == "Éco 50 °C, 3:00. Il reste 39 tablettes."
    assert m.stage == "termine"
    await m.go(door="open")
    assert m.stage == "arret"
    history = m.hass.states.get(S).attributes["history"]
    assert len(history) == 1 and history[0]["finished"] and history[0]["program"] == ECO


async def test_one_tablet_despite_pause_and_loss(m):
    """L'automatisation d'origine retirait une tablette à chaque passage à « run »."""
    await setup(m)
    await m.run()
    await m.wait(20)
    await m.go(operation="pause", door="open")
    await m.wait(2)
    await m.go(operation="run", door="closed")
    await m.lose()
    await m.wait(5)
    assert m.stage == "lavage"
    await m.run(minutes=150)
    assert m.stock == 39 and m.titles == []


async def test_restart_during_wash(m):
    e = await setup(m)
    await m.run()
    await m.wait(10)
    assert await m.hass.config_entries.async_unload(e.entry_id)
    await m.lose()
    assert await m.hass.config_entries.async_setup(e.entry_id)
    await m.wait(1)
    assert m.stage == "lavage"
    await m.run(minutes=165)
    assert m.stock == 39


async def test_finished_while_ha_was_off(m, freezer):
    e = await setup(m)
    await m.run()
    assert await m.hass.config_entries.async_unload(e.entry_id)
    freezer.tick(timedelta(hours=26))
    assert await m.hass.config_entries.async_setup(e.entry_id)
    await m.hass.async_block_till_done()
    await m.run()
    assert m.stock == 38 and m.titles == []
    assert m.hass.states.get(S).attributes["history"][0]["end"].startswith("2026-12-30T14:00")


async def test_installed_during_wash(m):
    """La tablette de ce lavage a déjà été retirée du compteur."""
    await m.run()
    await setup(m, stock=39)
    await m.wait(10)
    assert m.stage == "lavage" and m.stock == 39
    await m.finish()
    await m.run()
    assert m.stock == 38


async def test_no_end_event(m):
    """L'appareil s'éteint sans annoncer la fin, ou disparaît."""
    await setup(m)
    await m.run(minutes=60)
    await m.wait(58)
    await m.go(operation="inactive", power="off")
    assert m.titles == ["⚡️ Lave-vaisselle terminé"]
    await m.run(minutes=60)
    await m.wait(50)
    await m.lose()
    await m.wait(39)
    assert len(m.titles) == 1
    await m.wait(2)
    assert len(m.titles) == 2 and m.sent[-1]["message"].startswith("Éco 50 °C, 1:00.")


async def test_stopped(m):
    await setup(m)
    await m.run()
    await m.wait(2)
    await m.go(operation="aborting")
    await m.go(operation="ready")
    assert m.stock == 40 and m.titles == [] and m.stage == "pret"
    await m.run()
    await m.wait(20)
    await m.go(operation="ready")
    assert m.stock == 39 and m.titles == []
    assert [h["finished"] for h in m.hass.states.get(S).attributes["history"]] == [False, False]


async def test_rinse_uses_no_tablet(m):
    await setup(m, stock=26)
    await m.go(selected=ECO, active="unknown", operation="run")
    assert m.stock == 25
    await m.go(active=RINSE)
    await m.wait(10)
    assert m.stock == 26 and m.titles == []


async def test_low_tablets(m):
    await setup(m, stock=26)
    await m.run()
    assert m.titles == []
    await m.wait(6)
    assert m.titles == ["🚨 Tablettes lave-vaisselle"] and m.sent[-1]["message"] == "Il reste 25 tablettes."
    await m.finish()
    await m.run()
    await m.wait(6)
    assert m.titles.count("🚨 Tablettes lave-vaisselle") == 1
    await m.finish()
    await call(m, "set_tablets", value=1)
    assert m.titles.count("🚨 Tablettes lave-vaisselle") == 1
    await m.run()
    await m.wait(6)
    assert m.sent[-1]["message"] == "Plus de tablettes."
    await m.finish()
    await m.run()
    assert m.stock == 0
    await call(m, "add_pack")
    assert m.stock == 60
    await m.wait(1)
    assert m.stock == 60


async def test_evening_reminder_and_start(m):
    await setup(m)
    await m.go(selected=FAST)
    await m.go(selected="unknown")
    await m.until(21, 29)
    assert m.titles == []
    await m.until(21, 30)
    assert m.titles == ["💦 Lave-vaisselle"]
    assert m.sent[0]["message"] == "Voulez-vous démarrer le lave-vaisselle ? Programme : Express 45 °C."
    assert m.sent[0]["data"]["actions"] == [{"action": ACTION_START, "title": "Démarrer le lave-vaisselle"}]
    await m.wait(5)
    assert len(m.titles) == 1
    await m.tap()
    # Allumé d'abord, puis le programme choisi avant l'extinction, pas celui remis par défaut.
    assert m.calls == ["on", FAST]
    assert m.titles[1:] == ["💦 Lave-vaisselle démarré"] and m.sent[-1]["message"] == "Express 45 °C, fin vers 23:15."
    await m.until(21, 30, days=1)
    assert m.stage == "lavage" and "💦 Lave-vaisselle" not in m.titles[1:]


async def test_reminder_not_repeated_after_restart(m):
    e = await setup(m)
    await m.until(21, 30)
    await m.hass.config_entries.async_reload(e.entry_id)
    await m.wait(3)
    assert len(m.titles) == 1
    await m.until(23, 0, days=1)  # Home Assistant éteint à l'heure du rappel : trop tard
    assert len(m.titles) == 1
    await call(m, "configure", reminder=False)
    await m.until(21, 30, days=2)
    assert len(m.titles) == 1


async def test_reminder_time(m):
    await setup(m)
    await m.until(20, 0)
    await call(m, "configure", reminder_time="19:45:00")
    await m.wait(1)
    assert m.titles == []
    await call(m, "configure", reminder_time="20:15")
    await m.wait(16)
    assert len(m.titles) == 1


async def test_reminder_when_offline(m):
    await setup(m)
    await m.lose()
    await m.until(21, 30)
    assert "ne répond pas" in m.sent[0]["message"] and m.sent[0]["data"]["actions"] == []


@pytest.mark.parametrize(("state", "message"), [
    ({"door": "open"}, "La porte est ouverte."), ({"remote_start": "off"}, "Active le démarrage à distance sur l'appareil."),
    ({}, "Refus de Home Connect")])
async def test_refused_start(m, state, message):
    await setup(m)
    await m.go(**state)
    m.refuse = "Refus de Home Connect"
    await m.tap()
    assert m.titles == ["⚠️ Lave-vaisselle non démarré"] and m.sent[-1]["message"] == message
    with pytest.raises(HomeAssistantError, match=message):
        await call(m, "start")


async def test_start_without_effect(m):
    await setup(m)
    m.dead = True
    await m.tap()
    await m.wait(4)
    assert m.titles == ["⚠️ Lave-vaisselle non démarré"]


async def test_start_choices(m):
    await setup(m)
    await call(m, "configure", program=RINSE)
    await call(m, "start", program=FAST)
    assert m.calls == ["on", FAST]
    with pytest.raises(ServiceValidationError, match="déjà en cours"):
        await call(m, "start")
    await call(m, "pause")
    await call(m, "stop")
    assert m.calls[2:] == [E["pause"], E["stop"]]
    await m.finish()
    await call(m, "start")
    assert m.calls[-1] == RINSE
    await m.finish()
    with pytest.raises(ServiceValidationError, match="programme"):
        await call(m, "start", program="n_existe_pas")
    await m.lose()
    with pytest.raises(ServiceValidationError, match="ne répond pas"):
        await call(m, "start")


def options(m, program):
    return {o: on for o, _, on in m.hass.states.get(S).attributes["options"][program]}


async def test_wash_options(m):
    await setup(m)
    assert options(m, ECO) == {"half_load": False, "extra_dry": False}
    await call(m, "set_option", program=ECO, option="half_load", value=True)
    assert options(m, ECO)["half_load"] and not options(m, FAST)["half_load"]
    await m.until(21, 30)
    assert m.sent[-1]["message"].endswith("Programme : Éco 50 °C, demi-charge.")
    await m.tap()
    assert m.calls == ["on", (ECO, {"half_load": True})]
    assert m.stage == "lavage"


async def test_option_not_offered(m):
    """Option choisie appareil éteint, refusée par le programme : lancer sans elle et le dire."""
    await setup(m)
    await call(m, "configure", program=FAST)
    for option in ("half_load", "extra_dry"):
        await call(m, "set_option", program=FAST, option=option, value=True)
    await call(m, "start")
    assert m.calls == ["on", ("selected", FAST), (FAST, {"extra_dry": True})]
    assert "Lancé sans demi-charge" in m.sent[-1]["message"]
    assert options(m, FAST) == {"extra_dry": True}


async def test_options_learnt_when_on(m):
    await setup(m)
    m.show(ECO)
    await m.go(operation="ready", power="on")
    await call(m, "configure", program=FAST)
    assert m.calls == [("selected", FAST)]
    await m.wait(1)
    assert options(m, FAST) == {"extra_dry": False}
    m.hass.states.async_set(m.options["extra_dry"], "on")  # réglée sur l'appareil
    await m.hass.async_block_till_done()
    assert options(m, FAST) == {"extra_dry": True}
    await call(m, "set_option", program=FAST, option="extra_dry", value=False)
    await call(m, "start")
    assert m.calls[-1] == (FAST, {"extra_dry": False})
    with pytest.raises(vol.Invalid):
        await call(m, "set_option", program=FAST, option="autre", value=True)


async def test_auto_names(m):
    m.set("active", "unknown", options=[ECO, f"{P}auto_2"])
    await setup(m)
    assert m.hass.states.get(S).attributes["programs"][f"{P}auto_2"] == "Auto 45-65 °C"


async def test_emptied(m):
    await setup(m)
    await m.run()
    await m.go(door="open")  # s'ouvre seule pour sécher
    await m.finish()
    assert m.stage == "termine"
    await call(m, "emptied")
    assert m.stage == "arret" and m.sent[-1]["message"] == "clear_notification"


async def test_pause_and_problem(m):
    await setup(m)
    await m.run()
    await m.go(operation="pause", door="open")
    await m.wait(14)
    assert m.titles == []
    await m.wait(2)
    assert m.titles == ["⏸️ Lave-vaisselle en pause"] and m.sent[-1]["message"] == "Depuis 15 min. La porte est ouverte."
    await m.go(operation="run")
    assert m.sent[-1]["message"] == "clear_notification"
    await m.go(operation="error")
    await m.wait(2)
    assert m.titles[1:] == ["⚠️ Lave-vaisselle arrêté"]


async def test_care(m):
    await setup(m)
    assert m.hass.states.get(S).attributes["care_disabled"] == 1
    await call(m, "enable_care")
    assert er.async_get(m.hass).async_get(m.salt).disabled_by is None
    m.hass.states.async_set(m.salt, "off")
    await m.hass.async_block_till_done()
    m.hass.states.async_set(m.salt, "present")
    await m.hass.async_block_till_done()
    m.hass.states.async_set(m.salt, "unavailable")
    await m.hass.async_block_till_done()
    m.hass.states.async_set(m.salt, "present")
    await m.hass.async_block_till_done()
    assert m.titles == ["🧂 Lave-vaisselle"] and m.sent[0]["message"] == "Plus de sel régénérant."
    assert m.hass.states.get(S).attributes["care"] == ["Plus de sel régénérant"]


async def test_renamed_entity(m):
    await setup(m)
    er.async_get(m.hass).async_update_entity(E["operation"], new_entity_id="sensor.autre_nom")
    m.hass.states.async_set("sensor.autre_nom", "run")
    await m.hass.async_block_till_done()
    assert m.stage == "lavage"


async def test_power_from_other_integration(m):
    registry = er.async_get(m.hass)
    registry.async_remove(E["power"])
    old = "switch.siemens_014040394660001619_bsh_common_setting_powerstate"
    registry.async_get_or_create("switch", "home_connect_alt", old.removeprefix("switch."), suggested_object_id=old.removeprefix("switch."))
    await setup(m)
    assert m.hass.states.get(S).attributes["entities"]["power"] == old


async def test_configure(m):
    await setup(m)
    await call(m, "configure", low_first=45, pack=30)
    await m.wait(1)
    assert m.titles == []
    for bad in ({"reminder_time": "25:00"}, {"pack": 0}, {"autre": 1}):
        with pytest.raises(vol.Invalid):
            await call(m, "configure", **bad)
    await m.hass.services.async_call("number", "set_value", {"entity_id": N, "value": 12}, blocking=True)
    assert m.stock == 12
    await call(m, "test")
    assert "test" in m.sent[-1]["message"]
    await call(m, "configure", notify=[])
    with pytest.raises(ServiceValidationError):
        await call(m, "test")


async def test_days_left(m, freezer):
    e = await setup(m, stock=30)
    man = e.runtime_data
    now = dt_util.utcnow()
    man.since = (now - timedelta(days=20)).isoformat()
    man.history = [{"at": (now - timedelta(days=d)).isoformat(), "end": now.isoformat(), "program": ECO, "finished": True, "tablet": True} for d in range(1, 11)]
    assert man.days_left() == 60


async def test_config_flow(m):
    m.hass.states.async_set("counter.tablettes", "33")
    flow = await m.hass.config_entries.flow.async_init(D, context={"source": "user"})
    defaults = {str(k): k.default() for k in flow["data_schema"].schema}
    assert defaults == {"device": m.device, "stock": 33, "notify": [PHONE]}
    done = await m.hass.config_entries.flow.async_configure(flow["flow_id"], defaults)
    assert done["type"] == "create_entry"
    await m.hass.async_block_till_done()
    assert m.stock == 33


async def test_no_dishwasher(hass):
    flow = await hass.config_entries.flow.async_init(D, context={"source": "user"})
    assert flow["reason"] == "no_dishwasher"


def test_files():
    base = Path(__file__).parents[1] / "custom_components" / D
    assert json.loads((base / "manifest.json").read_text())["version"] == VERSION
    assert f'VERSION = "{VERSION}"' in (base / "frontend" / CARD_FILE).read_text()
    assert f"## {VERSION}\n" in (base.parents[1] / "CHANGELOG.md").read_text()
    services = yaml.safe_load((base / "services.yaml").read_text())
    for lang in ("fr", "en"):
        texts = json.loads((base / "translations" / f"{lang}.json").read_text())["services"]
        assert {k: set((v or {}).get("fields", {})) for k, v in services.items()} == {k: set(v.get("fields", {})) for k, v in texts.items()}
    assert set(DEFAULTS) == set(services["configure"]["fields"])
