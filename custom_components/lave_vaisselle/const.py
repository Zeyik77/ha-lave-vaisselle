"""Constantes de l'intégration Lave-vaisselle."""

from datetime import timedelta
from typing import Any

from homeassistant.const import Platform

DOMAIN = "lave_vaisselle"
VERSION = "1.1.1"
PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SENSOR]

CARD_FILE = "lave-vaisselle-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"

CONF_DEVICE = "device"  # appareil Home Connect, choisi à l'installation
CONF_STOCK = "stock"  # tablettes restantes à l'installation
# Réglages, tous modifiables sur la carte
CONF_NOTIFY = "notify"
CONF_FINISHED = "finished"
CONF_REMINDER = "reminder"
CONF_REMINDER_TIME = "reminder_time"
CONF_PROBLEM = "problem"
CONF_CARE = "care"  # sel, liquide de rinçage, entretien
CONF_LOW_FIRST = "low_first"  # tablettes, 0 pour ne pas prévenir
CONF_LOW_SECOND = "low_second"
CONF_PACK = "pack"  # tablettes par paquet
CONF_PROGRAM = "program"  # vide : celui choisi sur l'appareil

DEFAULTS: dict[str, Any] = {
    CONF_NOTIFY: [], CONF_FINISHED: True, CONF_REMINDER: True, CONF_REMINDER_TIME: "21:30", CONF_PROBLEM: True,
    CONF_CARE: True, CONF_LOW_FIRST: 25, CONF_LOW_SECOND: 15, CONF_PACK: 60, CONF_PROGRAM: "",
}

# Entités Home Connect, reconnues par la clé contenue dans leur identifiant unique : les renommer ne change rien.
KEYS = {
    "operation": "BSH.Common.Status.OperationState",
    "door": "BSH.Common.Status.DoorState",
    "remote_start": "BSH.Common.Status.RemoteControlStartAllowed",
    "finish": "BSH.Common.Option.RemainingProgramTime",
    "progress": "BSH.Common.Option.ProgramProgress",
    "active": "BSH.Common.Root.ActiveProgram",
    "selected": "BSH.Common.Root.SelectedProgram",
    "power": "BSH.Common.Setting.PowerState",
    "pause": "BSH.Common.Command.PauseProgram",
    "resume": "BSH.Common.Command.ResumeProgram",
    "stop": "StopProgram",
}
_EVENT = "Dishcare.Dishwasher.Event."
DISHWASHER = f"-{_EVENT}"
CARE = {
    f"{_EVENT}SaltLack": ("sel", "Plus de sel régénérant"),
    f"{_EVENT}ProgramBlockedSaltLack": ("sel", "Plus de sel régénérant"),
    f"{_EVENT}SaltNearlyEmpty": ("sel", "Sel régénérant bientôt vide"),
    f"{_EVENT}RinseAidLack": ("rincage", "Plus de liquide de rinçage"),
    f"{_EVENT}RinseAidNearlyEmpty": ("rincage", "Liquide de rinçage bientôt vide"),
    f"{_EVENT}MachineCareReminder": ("entretien", "Nettoyage de la machine à faire"),
    f"{_EVENT}MachineCareAndFilterCleaningReminder": ("entretien", "Nettoyage de la machine et du filtre à faire"),
    f"{_EVENT}MachineCareAndLowMaintenanceFilterCleaningReminder": ("entretien", "Nettoyage de la machine et du filtre à faire"),
}

# Options de lavage : clé Home Connect, nom de l'option dans son action de démarrage et de sa traduction.
OPTIONS = {
    f"Dishcare.Dishwasher.Option.{key}": name
    for key, name in (
        ("HalfLoad", "half_load"), ("VarioSpeedPlus", "vario_speed_plus"), ("IntensivZone", "intensiv_zone"),
        ("ExtraDry", "extra_dry"), ("HygienePlus", "hygiene_plus"), ("BrillianceDry", "brilliance_dry"),
        ("ZeoliteDry", "zeolite_dry"), ("EcoDry", "eco_dry"), ("SilenceOnDemand", "silence_on_demand"),
    )
}
WITHOUT_OPTIONS = ("dishcare_dishwasher_program_machine_care",)

STAGES = ["indisponible", "arret", "pret", "differe", "lavage", "pause", "probleme", "termine"]
BUSY = ("lavage", "pause", "probleme", "differe")
RUNNING = ("run", "pause", "actionrequired")
NO_TABLET = ("dishcare_dishwasher_program_pre_rinse", "dishcare_dishwasher_program_machine_care")

DAYS = 30
TICK = timedelta(seconds=30)
STOPPED_EARLY = timedelta(minutes=5)  # arrêté aussi vite : la tablette n'a pas servi
NEARLY_DONE = timedelta(minutes=5)  # l'appareil s'éteint parfois sans annoncer la fin
LOST_AFTER_END = timedelta(minutes=30)  # sans nouvelles aussi longtemps après la fin prévue : terminé
FORGOTTEN = timedelta(hours=1)  # fin dépassée d'autant pendant une coupure : c'est un autre lavage
CLEAN_FOR = timedelta(hours=12)
LATE = timedelta(hours=3)  # fin découverte plus tard : ne plus prévenir
REMINDER_GRACE = timedelta(minutes=30)
PAUSE_ALERT = timedelta(minutes=15)
PROBLEM_ALERT = timedelta(minutes=1)
START_WAIT = 30  # secondes pour que l'appareil s'allume
OPTIONS_WAIT = 10  # secondes pour qu'il annonce les options d'un programme
STEADY = timedelta(seconds=10)  # Home Connect lit les options un peu après le changement de programme
START_CHECK = timedelta(minutes=3)  # délai pour voir le lavage commencer
ACTION_START = "LAVE_VAISSELLE_DEMARRER"
