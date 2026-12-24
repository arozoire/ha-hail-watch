"""The map under the radar, drawn from bundled outlines: no tiles, no other server (no HA dependency)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .geotiff import tmerc

FILE = Path(__file__).parent / "data" / "basemap.json"
REACH_KM = 160
TOWNS = 60

Points = list[tuple[float, float]]


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    return json.loads(FILE.read_text(encoding="utf-8"))


def _clip(points: Points, reach: float) -> Points:
    """The part of a polygon inside the square around home (Sutherland-Hodgman)."""
    for axis, sign in ((0, 1), (0, -1), (1, 1), (1, -1)):
        kept: Points = []
        for i, point in enumerate(points):
            before = points[i - 1]
            depth, depth_before = reach - sign * point[axis], reach - sign * before[axis]
            if (depth >= 0) != (depth_before >= 0):
                share = depth_before / (depth_before - depth)
                kept.append(
                    (
                        before[0] + share * (point[0] - before[0]),
                        before[1] + share * (point[1] - before[1]),
                    )
                )
            if depth >= 0:
                kept.append(point)
        points = kept
        if not points:
            break
    return points


def around(lat: float, lon: float) -> dict[str, Any]:
    """Every layer in km from home (east, north), clipped to the square the card can show."""
    home_x, home_y = (v / 100 for v in tmerc(lat, lon))
    data = _load()
    out: dict[str, Any] = {}
    for name in ("land", "provinces", "lakes", "rivers"):
        shapes = []
        for flat in data[name]:
            xs = [(x - home_x) / 10 for x in flat[::2]]
            ys = [(y - home_y) / 10 for y in flat[1::2]]
            if min(xs) > REACH_KM or max(xs) < -REACH_KM or min(ys) > REACH_KM or max(ys) < -REACH_KM:
                continue
            points = list(zip(xs, ys, strict=True))
            if name != "rivers":
                points = _clip(points, REACH_KM)
            if points:
                shapes.append([round(v, 1) for point in points for v in point])
        out[name] = shapes
    towns = [[n, round((x - home_x) / 10, 1), round((y - home_y) / 10, 1)] for n, x, y in data["towns"]]
    out["towns"] = [t for t in towns if abs(t[1]) <= REACH_KM and abs(t[2]) <= REACH_KM][:TOWNS]
    return out
