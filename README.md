# Hail Watch

Hail and severe thunderstorm alerts for Home Assistant, from the Italian weather radar.

> **Work in progress.** An early draft, not released yet. It only works in and near Italy, inside the national radar area.

## What it does

- Reads the radar of the Italian Civil Protection every 5 minutes (reflectivity and probability of hail).
- Follows the storm cells and works out if and when they reach your home.
- Warns your phones about 1 hour and half an hour ahead, and says so if the storm does not arrive.
- Crosses the radar with the Open-Meteo forecast, and optionally with lightning (Blitzortung), an official warning and your rain sensor.
- Stays silent at night: alerts still arrive, without a sound.

## Entities

| Entity | Meaning |
|---|---|
| Status | Clear, storm or hail within 1 hour, within half an hour, overhead, all clear |
| Hail | On while the radar sees probable hail over the house |
| Last hail | When it last happened, with the highest probability |

The radar gives a probability, not a measurement: it cannot confirm that hail reached the ground.

## Data

Radar: [Radar-DPC](https://radar.protezionecivile.it), Dipartimento della Protezione Civile, CC BY-SA 4.0. Forecast: [Open-Meteo](https://open-meteo.com), CC BY 4.0.
