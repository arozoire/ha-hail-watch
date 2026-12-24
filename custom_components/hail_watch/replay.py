"""The radar images shown by the card: the last two hours, and the last storm (no HA dependency)."""

from __future__ import annotations

import base64
import math
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any

from .engine import RANK, Alert, Frame, Threat
from .geotiff import Grid

REACH_KM = 125
KEEP_MIN = 120
KEEP_MAX = 72
CELL_KM = 20
DBZ_SCALE = 3


def picture(grid: Grid) -> str:
    """The reflectivity as a grey PNG in base64: a pixel per km, value = 3 x dBZ, home in the middle."""
    side = 2 * REACH_KM + 1
    rows = [bytearray(side + 1) for _ in range(side)]  # the first byte of a row is the PNG filter
    for (east, north), dbz in grid.items():
        if abs(east) <= REACH_KM and abs(north) <= REACH_KM:
            rows[REACH_KM - north][east + REACH_KM + 1] = min(255, round(dbz * DBZ_SCALE))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", side, side, 8, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
    return base64.b64encode(png).decode()


def cell(frame: Frame) -> tuple[int, int] | None:
    """The middle of the closest dangerous cell."""
    pixels = frame.hail or frame.storm
    if not pixels:
        return None
    near = min(pixels, key=lambda p: math.hypot(*p))
    group = [p for p in pixels if math.dist(p, near) <= CELL_KM]
    return round(sum(p[0] for p in group) / len(group)), round(sum(p[1] for p in group) / len(group))


@dataclass
class Replay:
    shots: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    last: dict[str, Any] | None = None

    def add(self, frame: Frame, image: str) -> None:
        """A new radar image; what it means comes right after, with `judge`."""
        self.shots.append(
            {
                "minute": frame.minute,
                "image": image,
                "cell": cell(frame),
                "velocity": [round(v) for v in frame.velocity] if frame.velocity else None,
                "home_dbz": round(frame.home_dbz),
                "home_hail": round(frame.home_hail * 100),
            }
        )

    def judge(self, alert: Alert, before: str, threat: Threat, now: float, told: bool) -> bool:
        """Take the new state in; True when a storm has just ended and `last` holds it."""
        active = RANK[alert.phase] > 0
        if active and not RANK[before]:
            self.steps = []
        if told or (alert.phase != before and alert.phase in ("storm_now", "hail_now", "passed")):
            step = {"at": round(now), "phase": alert.phase, "probability": threat.probability}
            self.steps.append(step)
        if self.shots:
            shot = self.shots[-1]
            shot.setdefault("at", round(now))
            shot["phase"], shot["eta"] = alert.phase, threat.eta
        oldest = now - KEEP_MIN
        if active and self.steps:
            oldest = min(oldest, self.steps[0]["at"] - 30)
        self.shots = [s for s in self.shots if s["minute"] >= oldest][-KEEP_MAX:]
        if alert.phase == before or alert.phase != "passed" or not self.shots:
            return False
        self.last = {"shots": [dict(s) for s in self.shots], "steps": list(self.steps)}
        return True
