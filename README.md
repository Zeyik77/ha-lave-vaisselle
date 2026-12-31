# Lave-vaisselle pour Home Assistant

Intégration avec carte incluse : elle suit les lavages d'un lave-vaisselle Home Connect (Siemens, Bosch, Neff, Gaggenau), compte les tablettes et prévient sur le téléphone. Elle lit les entités existantes, sans les renommer ni les modifier.

![Choix du programme, options et lavage en cours](images/apercu.png)

## Installation avec HACS

Il faut d'abord l'intégration officielle **Home Connect** de Home Assistant.

[![Ouvrir dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zeyik77&repository=ha-lave-vaisselle&category=integration)

1. Toucher le bouton, ou dans HACS : menu ⋮ → Dépôts personnalisés, coller `https://github.com/Zeyik77/ha-lave-vaisselle`, type **Intégration**.
2. Télécharger **Lave-vaisselle**, puis redémarrer Home Assistant.
3. Paramètres → Appareils et services → Ajouter une intégration → **Lave-vaisselle**. Le nombre de tablettes est repris d'un compteur existant (`counter.tablettes`, par exemple).
4. Sur un tableau de bord : Ajouter une carte → **Lave-vaisselle**. Recharger la page si elle n'apparaît pas.

```yaml
type: custom:lave-vaisselle-card
compact: false    # true : bannière seule
```

## Notifications

| | Au départ |
|---|---|
| Programme terminé | avec la durée et les tablettes restantes |
| Rappel du soir | à 21 h 30 s'il ne tourne pas, avec un bouton pour le démarrer |
| Tablettes | à 25, à 15, puis à 0 |
| Pause oubliée ou panne | après 15 min de pause, ou 1 min d'erreur |
| Sel, rinçage et entretien | quand l'appareil les réclame |

Tout se règle sur la carte, derrière la roue crantée. Toute personne qui a accès au tableau de bord peut donc changer les réglages et démarrer l'appareil.

## Fonctionnement

- **Tablettes** : une par lavage, à corriger ou compléter dans les réglages de la carte. Un prérinçage, un entretien de la machine ou un lavage arrêté dans les 5 premières minutes n'en retire pas.
- **Démarrage** : l'appareil est allumé si besoin, puis le programme est lancé. Le démarrage à distance doit être autorisé sur l'appareil.
- **Options** : celles de Home Connect (demi-charge, extra sec…), retenues pour chaque programme. L'appareil ne dit lesquelles un programme accepte qu'une fois ce programme choisi : avant cela, toutes sont proposées, et une option refusée est signalée sur le téléphone.
- **Coupure de Home Connect** : le lavage reste suivi. Sans nouvelles 30 min après la fin prévue, il est considéré comme terminé.
- **Sel et rinçage** : Home Connect laisse ces capteurs désactivés. Un bouton dans les réglages les active.

## Entités et actions

- `sensor.lave_vaisselle_suivi` : indisponible, arret, pret, differe, lavage, pause, probleme ou termine.
- `number.lave_vaisselle_tablettes`, `button.lave_vaisselle_demarrer` et `button.lave_vaisselle_tester`.
- Actions `lave_vaisselle.start`, `pause`, `resume`, `stop`, `set_option`, `emptied`, `set_tablets`, `add_pack`, `configure`, `enable_care` et `test`.
