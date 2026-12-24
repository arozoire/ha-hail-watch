<img src="custom_components/hail_watch/brand/icon.png" alt="" width="96">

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

## Dashboard card

![The card during the storm of 28 August 2026, in light and dark theme](docs/images/card.png)

Edit a dashboard, choose *Add card*, open the *By card* tab and look for **Hail Watch**. The integration adds the card to the dashboard resources by itself; if they are written in YAML, it loads it with the page.

- The radar around home, the path of the closest storm and its arrival time, with a time bar to go back.
- With no storm around it shrinks to a few lines, or hides if you prefer.
- *Replay the last storm* shows what happened while you were asleep.
- *Show the example storm* displays a real one, to see the card in winter too.

The map is drawn from outlines inside the integration, so the card asks nothing to other servers.

```yaml
type: custom:hail-watch-card
range: 80 # km shown on each side of home, 20 to 120
only_when_active: false # hide the card when there is no storm
demo: false # show the example storm
```

## Install

1. In HACS, open the menu *Custom repositories*, add `https://github.com/arozoire/ha-hail-watch` as an *Integration* and download **Hail Watch**.
2. Restart Home Assistant.
3. *Settings > Devices & services > Add integration > Hail Watch*. Choose the phones to notify; thresholds and home weather station are in its options.

## Entities

| Entity | Meaning |
|---|---|
| Status | Clear, storm or hail within 3 hours, 1 hour, half an hour, overhead, all clear |
| Hail | On while the radar sees probable hail over the house |
| Last hail | When it last happened, with the highest probability |

The radar gives a probability, not a measurement: it cannot confirm that hail reached the ground.

## Data

Radar: [Radar-DPC](https://radar.protezionecivile.it), Dipartimento della Protezione Civile, CC BY-SA 4.0. Forecast: [Open-Meteo](https://open-meteo.com), CC BY 4.0. Map: Natural Earth (public domain), Italian provinces from ISTAT through [openpolis](https://github.com/openpolis/geojson-italy) (CC BY), towns from [GeoNames](https://www.geonames.org) (CC BY 4.0).

The example storm in `data/demo.json` is made from Radar-DPC images and keeps their licence, CC BY-SA 4.0.
