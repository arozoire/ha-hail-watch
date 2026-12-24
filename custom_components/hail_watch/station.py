"""The storm felt by the home weather station: several readings changing together (no HA dependency)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median

KEEP_MIN = 60
TOGETHER_MIN = 15  # signs this close to each other count as one event
BEFORE_MIN = 20  # how far back the calm before the storm is looked for
GUST_KMH = 35.0
GUST_JUMP_KMH = 20.0
DARK_SHARE = 0.35
BRIGHT = {"illuminance": 10000.0, "irradiance": 80.0}
COOLING_C = 3.0
PRESSURE_HPA = 1.0
HEAVY_RAIN_MM_H = 10.0


@dataclass
class Station:
    """Readings of the last hour per sensor, and the last time each sign was seen."""

    readings: dict[str, deque[tuple[float, float]]] = field(default_factory=dict)
    seen: dict[str, float] = field(default_factory=dict)

    def add(self, sensor: str, kind: str, minute: float, value: float) -> None:
        """Take a reading in: km/h, lx or W/m², °C, hPa, mm/h."""
        past = self.readings.setdefault(sensor, deque())
        while past and minute - past[0][0] > KEEP_MIN:
            past.popleft()
        if sign := _sign(kind, minute, value, past):
            self.seen[sign] = minute
        past.append((minute, value))

    def signs(self, now: float) -> list[str]:
        """The signs seen in the last quarter of an hour."""
        return sorted(s for s, at in self.seen.items() if 0 <= now - at <= TOGETHER_MIN)


def _sign(kind: str, minute: float, value: float, past: deque[tuple[float, float]]) -> str | None:
    if kind == "rain":
        return "rain" if value >= HEAVY_RAIN_MM_H else None
    if kind == "wind" and value < GUST_KMH:
        return None
    # A sensor that only reports changes: the reading that was valid when the window opened counts too.
    recent = [v for t, v in past if minute - t <= BEFORE_MIN] or [v for _, v in past][-1:]
    if not recent:
        return None
    if kind == "wind":
        return "wind" if value - median(recent) >= GUST_JUMP_KMH else None
    if kind in BRIGHT:
        usual = median(recent)
        return "dark" if usual >= BRIGHT[kind] and value <= DARK_SHARE * usual else None
    if kind == "temperature":
        return "cooling" if max(recent) - value >= COOLING_C else None
    if kind == "pressure":
        return "pressure" if max(abs(value - v) for v in recent) >= PRESSURE_HPA else None
    return None
