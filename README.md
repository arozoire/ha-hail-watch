# Hail Watch

Hail and severe thunderstorm alerts for Home Assistant, from the Italian weather radar.

> **Work in progress.** An early draft, not released yet. It only works in and near Italy, inside the national radar area.

## What it does

- **3 hours ahead:** how likely a storm or hail is, from the ICON-D2 forecast and its 20 variants. The probabilities that trigger an alert are yours to set (40% hail, 60% storm).
- **1 hour and half an hour ahead:** follows the storm cells on the radar of the Italian Civil Protection, every 5 minutes, and works out when they reach your home.
- **Minutes ahead:** your weather station feels the front. Two or more signs must come together: a gust, sudden darkness, falling temperature, a pressure jump, heavy rain.
- **Says so if the storm does not arrive.**
- At night storms are silent; only likely hail makes a sound.
- Optional confirmations: lightning (Blitzortung) and an official warning entity.

The forecast covers central Europe, down to central Italy. Further south, alerts rely on the radar.

## Entities

| Entity | Meaning |
|---|---|
| Status | Clear, storm or hail within 3 hours, 1 hour, half an hour, overhead, all clear |
| Hail | On while the radar sees probable hail over the house |
| Last hail | When it last happened, with the highest probability |

The radar gives a probability, not a measurement: it cannot confirm that hail reached the ground.

## Data

Radar: [Radar-DPC](https://radar.protezionecivile.it), Dipartimento della Protezione Civile, CC BY-SA 4.0. Forecast: [Open-Meteo](https://open-meteo.com), CC BY 4.0.
