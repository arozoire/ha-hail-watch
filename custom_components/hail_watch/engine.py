"""Where the storms go and how close they are (no HA dependency). Times are minutes since the epoch.

The whole reflectivity map is aligned with the previous ones, rather than following single cells: cells
split, merge and fade, the map as a whole keeps moving.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .geotiff import HALF, Grid

HAIL_DBZ = 55.0
MIN_PIXELS = 3
STAGE_60_MIN = 70
STAGE_30_MIN = 35
HAIL_WITH_STORM_MIN = 15
CONE_BASE_KM = 4.0
CONE_SLOPE = 0.22
CONE_MAX_KM = 15.0
HOME_KM = 3.0
HAIL_HOME_KM = 1.5
FORECAST_SOON = 0.3
WATCH_AGAIN_MIN = 120
CLEAR_AFTER_MIN = 15
END_STATE_MIN = 15
RADAR_STALE_MIN = 30
LIGHTNING_FRESH_MIN = 15
HISTORY_MIN = 25
MOTION_KEEP_MIN = 60

SIZE = 2 * HALF + 1
STRIDE = SIZE + 40
TRACK_LEVELS = ((30.0, 1), (40.0, 3))
COMPASS = ("n", "ne", "e", "se", "s", "sw", "w", "nw")
PHASES = (
    "clear",
    "storm_180",
    "hail_180",
    "storm_60",
    "hail_60",
    "storm_30",
    "hail_30",
    "storm_now",
    "hail_now",
    "cancelled",
    "passed",
)
RANK = {"clear": 0, "cancelled": 0, "passed": 0} | {p: i for i, p in enumerate(PHASES) if 0 < i < 9}

Point = tuple[int, int]
Masks = tuple[int, ...]


@dataclass
class Frame:
    """One radar image, reduced to what the forecast needs."""

    minute: float
    masks: Masks
    storm: list[Point] = field(default_factory=list)
    hail: list[Point] = field(default_factory=list)
    nearest: Point | None = None
    strong_near: int = 0
    max_dbz: float = 0
    home_dbz: float = 0
    home_hail: float = 0  # probability 0-1 on the house
    max_hail: float = 0
    hail_product: bool | None = None  # None = not needed, False = needed and missing
    velocity: tuple[float, float] | None = None


@dataclass
class Tracker:
    """What must survive from one radar image to the next."""

    history: list[tuple[float, Masks]] = field(default_factory=list)
    motion: tuple[float, tuple[float, float]] | None = None
    frame: Frame | None = None


@dataclass
class Inputs:
    """The other sources, already read."""

    storm_soon: float | None = None  # forecast probability 0-1 in the next 90 minutes, None = unknown
    hail_soon: float = 0
    storm_later: float = 0  # the same in the next 3 hours
    hail_later: float = 0
    peak: int | None = None  # minutes to the most likely hour
    warning: bool = False  # official thunderstorm warning for today
    lightning_km: float | None = None
    lightning_age: float | None = None
    lightning_count: float | None = None
    signs: list[str] = field(default_factory=list)  # what the home station feels, see station.py


@dataclass
class Threat:
    phase: str = "clear"
    eta: int | None = None
    sources: list[str] = field(default_factory=list)
    place: Point | None = None
    probability: int | None = None  # of the forecast, in %, when it is what counts
    felt: bool = False  # the home station feels it coming
    blind: bool = False


@dataclass
class Alert:
    """The state shown to the user: rises at once, falls only after a quiet while."""

    phase: str = "clear"
    since: float = 0
    last_threat: float = 0
    ended: float = 0

    def advance(self, threat: Threat, now: float) -> bool:
        """Take the new threat in; True when the phase changed."""
        seen = set(threat.sources) - {"forecast", "warning"}
        if not seen and RANK[threat.phase]:
            # Just over, or already gone by: the forecast alone neither starts it again nor keeps it on.
            just_over = self.ended and now - self.ended < WATCH_AGAIN_MIN
            if just_over or self.phase.endswith("_now"):
                threat = Threat(blind=threat.blind)
        if RANK[threat.phase]:
            self.last_threat = now
        new = self.phase
        quiet = CLEAR_AFTER_MIN * (3 if threat.blind else 1)
        if RANK[threat.phase] > RANK[self.phase]:
            new = threat.phase
        elif not RANK[self.phase]:
            if self.phase != "clear" and now - self.since >= END_STATE_MIN:
                new = "clear"
        elif threat.phase == "clear" and now - self.last_threat >= quiet:
            self.ended = now
            new = "passed" if self.phase.endswith("_now") else "cancelled"
        if new == self.phase:
            return False
        self.phase, self.since = new, now
        return True


def to_masks(grid: Grid) -> Masks:
    """The echoes over each tracking level, as one big integer per level (a bit per km²)."""
    masks = []
    for threshold, _ in TRACK_LEVELS:
        mask = bytearray(SIZE * STRIDE // 8 + 1)
        for (east, north), value in grid.items():
            if value >= threshold:
                bit = (north + HALF) * STRIDE + east + HALF
                mask[bit >> 3] |= 1 << (bit & 7)
        masks.append(int.from_bytes(mask, "little"))
    return tuple(masks)


def motion(frames: list[tuple[float, Masks]]) -> tuple[float, float] | None:
    """The speed (east, north) in km/h that best lays the older images over the last one."""
    last, latest = frames[-1]
    older = [(last - t, masks) for t, masks in frames[:-1] if 4 <= last - t <= 21]
    best = sum(
        weight * min(now.bit_count(), old.bit_count())
        for _, masks in older
        for (_, weight), now, old in zip(TRACK_LEVELS, latest, masks, strict=True)
    )
    if best < 10:
        return None
    scores = {}
    for ve in range(-100, 101, 5):
        for vn in range(-100, 101, 5):
            if ve * ve + vn * vn > 10000:
                continue
            score = 0
            for lag, masks in older:
                shift = round(vn * lag / 60) * STRIDE + round(ve * lag / 60)
                for (_, weight), now, old in zip(TRACK_LEVELS, latest, masks, strict=True):
                    moved = old << shift if shift >= 0 else old >> -shift
                    score += weight * (now & moved).bit_count()
            scores[ve, vn] = score
    top = max(scores.values())
    if top < 0.35 * best:
        return None
    good = [(v, s) for v, s in scores.items() if s >= 0.97 * top]
    total = sum(s for _, s in good)
    return sum(v[0] * s for v, s in good) / total, sum(v[1] * s for v, s in good) / total


def needs_hail(vmi: Grid) -> bool:
    """Whether there is any echo strong enough to be worth downloading the hail product."""
    return any(v >= 40 for v in vmi.values())


def track(
    tracker: Tracker, minute: float, vmi: Grid, poh: Grid | None, storm_dbz: float, hail_probability: float
) -> Frame:
    """Take a new image in: speed of the storms, dangerous pixels, values on the house."""
    masks = to_masks(vmi)
    history = [h for h in tracker.history if 0 < minute - h[0] <= HISTORY_MIN]
    velocity = motion([*history, (minute, masks)])
    kept = tracker.motion if tracker.motion and minute - tracker.motion[0] <= MOTION_KEEP_MIN else None
    if velocity and kept:
        velocity = (0.6 * velocity[0] + 0.4 * kept[1][0], 0.6 * velocity[1] + 0.4 * kept[1][1])
    if velocity:
        tracker.motion = (minute, velocity)
    elif kept:
        velocity = kept[1]
    storm = [p for p, v in vmi.items() if v >= storm_dbz]
    hail = {p for p, v in vmi.items() if v >= HAIL_DBZ}
    poh = poh or {}
    hail |= {p for p, v in poh.items() if v >= hail_probability}
    near = {p: v for p, v in vmi.items() if math.hypot(*p) <= 60}
    frame = Frame(
        minute=minute,
        masks=masks,
        storm=storm,
        hail=sorted(hail),
        nearest=min(storm, key=lambda p: math.hypot(*p), default=None),
        strong_near=sum(1 for v in near.values() if v >= 40),
        max_dbz=max(near.values(), default=0),
        home_dbz=max((v for p, v in near.items() if math.hypot(*p) <= HOME_KM), default=0),
        home_hail=max((v for p, v in poh.items() if math.hypot(*p) <= HAIL_HOME_KM), default=0),
        max_hail=max((v for p, v in poh.items() if math.hypot(*p) <= 60), default=0),
        velocity=velocity,
    )
    tracker.history = [*history, (minute, masks)]
    tracker.frame = frame
    return frame


def arrival(
    pixels: list[Point], velocity: tuple[float, float] | None, age: float, horizon: int = STAGE_60_MIN
) -> tuple[int | None, Point | None]:
    """(minutes until those pixels reach the house, the closest of them), or (None, None)."""
    if len(pixels) < MIN_PIXELS:
        return None, None
    if velocity is None:
        ordered = sorted(pixels, key=lambda p: math.hypot(*p))
        near = math.hypot(*ordered[MIN_PIXELS - 1])
        if near > 50:
            return None, None
        return 0 if near <= CONE_BASE_KM else 30 if near <= 25 else 60, ordered[0]
    speed = math.hypot(*velocity)
    for lead in range(0, int(horizon + age) + 1, 5):
        east, north = -velocity[0] * lead / 60, -velocity[1] * lead / 60
        radius = min(CONE_MAX_KM, CONE_BASE_KM + CONE_SLOPE * speed * lead / 60)
        hits = [p for p in pixels if (p[0] - east) ** 2 + (p[1] - north) ** 2 <= radius**2]
        if len(hits) >= MIN_PIXELS:
            return max(0, round(lead - age)), min(hits, key=lambda p: math.hypot(*p))
    return None, None


def assess(
    frame: Frame | None,
    inputs: Inputs,
    storm_dbz: float,
    now: float,
    watch: tuple[float, float] = (0.6, 0.4),
) -> Threat:
    """Cross the sources into one threat; watch = forecast probabilities (storm, hail) worth telling."""
    if frame and now - frame.minute > RADAR_STALE_MIN:
        frame = None
    out = Threat()
    storm = hail = None
    here = False
    if frame:
        age = now - frame.minute
        storm, storm_at = arrival(frame.storm, frame.velocity, age)
        hail, hail_at = arrival(frame.hail, frame.velocity, age, STAGE_60_MIN + HAIL_WITH_STORM_MIN)
        here = frame.home_dbz >= storm_dbz
        out.place = storm_at or hail_at or frame.nearest
        if storm is not None:
            out.sources.append("radar")
        if hail is not None:
            out.sources.append("hail_radar")
    strong = frame is None or frame.strong_near >= MIN_PIXELS
    km = inputs.lightning_km
    fresh = km is not None and (inputs.lightning_age or 0) <= LIGHTNING_FRESH_MIN
    if fresh and (
        (km <= 15 and (inputs.lightning_count or 0) >= 3) or (km <= 40 and (strong or inputs.warning))
    ):
        guess = 20 if km <= 25 else 50
        storm = guess if storm is None else min(storm, guess)
        out.sources.append("lightning")
    if (inputs.storm_soon or 0) >= FORECAST_SOON and (strong or (fresh and km <= 100)):
        out.sources.append("forecast")
        if storm is None:
            storm = 60
        if inputs.hail_soon >= FORECAST_SOON and hail is None:
            hail = max(storm, 45)
    if inputs.warning:
        out.sources.append("warning")
    # One reading that changes is a cloud or a breeze: two together, with a storm around, are its front.
    if len(inputs.signs) >= 2 and out.sources and strong:
        here = out.felt = True
        out.sources.append("station")
        if hail is not None and hail <= STAGE_30_MIN:
            hail = 0
    if hail is not None:
        if storm is not None and storm <= hail <= storm + HAIL_WITH_STORM_MIN:
            hail = storm
        elif hail > STAGE_60_MIN:
            hail = None
        elif storm is None or hail < storm:
            storm = hail
    if here:
        out.phase, out.eta = "hail_now" if hail is not None and hail <= 10 else "storm_now", 0
    elif hail is not None and hail <= STAGE_30_MIN:
        out.phase, out.eta = "hail_30", hail
    elif storm is not None and storm <= STAGE_30_MIN:
        out.phase, out.eta = "storm_30", storm
    elif hail is not None:
        out.phase, out.eta = "hail_60", hail
    elif storm is not None:
        out.phase, out.eta = "storm_60", storm
    elif inputs.hail_later >= watch[1] or inputs.storm_later >= watch[0]:
        hail_ahead = inputs.hail_later >= watch[1]
        out.phase, out.eta = "hail_180" if hail_ahead else "storm_180", inputs.peak
        out.probability = round(100 * (inputs.hail_later if hail_ahead else inputs.storm_later))
        out.sources.append("forecast")
        out.place = None
    out.blind = frame is None and not fresh and inputs.storm_soon is None
    return out


def worth_telling(old: str, new: str, felt: bool = False) -> bool:
    """Whether a change of phase deserves a notification."""
    if new in ("clear", "passed"):
        return False
    if felt and new.endswith("_now"):
        return True
    if new == "storm_now":
        return old not in ("storm_30", "hail_30")
    return not (new == "hail_now" and old == "hail_30")


def direction(point: tuple[float, float]) -> str:
    return COMPASS[round(math.degrees(math.atan2(*point)) / 45) % 8]


def as_dict(alert: Alert) -> dict[str, Any]:
    return {
        "phase": alert.phase,
        "since": alert.since,
        "last_threat": alert.last_threat,
        "ended": alert.ended,
    }
