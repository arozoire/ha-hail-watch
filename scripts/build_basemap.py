"""Builds data/basemap.json: land, borders, provinces, lakes, rivers and towns, on the radar grid.

Usage: python scripts/build_basemap.py FOLDER, with these GeoJSON files in it:
- countries, lakes, lakes_eu, rivers: Natural Earth 1:10m (public domain)
- provinces: openpolis/geojson-italy, limits_IT_provinces (ISTAT, CC BY)
- towns: [name, people, lon, lat, country, kind] from GeoNames (CC BY)

Coordinates are integers, in units of 100 m from the centre of the radar projection.
"""

import importlib.util
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components/hail_watch"
spec = importlib.util.spec_from_file_location("geotiff", ROOT / "geotiff.py")
geotiff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(geotiff)

ITALIAN = {
    "Rome": "Roma",
    "Milan": "Milano",
    "Naples": "Napoli",
    "Turin": "Torino",
    "Genoa": "Genova",
    "Florence": "Firenze",
    "Venice": "Venezia",
    "Padua": "Padova",
    "Syracuse": "Siracusa",
    "Mantua": "Mantova",
    "Leghorn": "Livorno",
}
BOX = (-7500, -9000, 7500, 8000)


def simplify(ring, tolerance):
    if len(ring) < 3:
        return ring
    (ax, ay), (bx, by) = ring[0], ring[-1]
    length = math.hypot(bx - ax, by - ay)
    far, distance = 0, 0.0
    for i, (x, y) in enumerate(ring[1:-1], 1):
        off = (
            abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length
            if length
            else math.hypot(x - ax, y - ay)
        )
        if off > distance:
            far, distance = i, off
    if distance <= tolerance:
        return [ring[0], ring[-1]]
    return simplify(ring[: far + 1], tolerance)[:-1] + simplify(ring[far:], tolerance)


def rings(geometry):
    kind, parts = geometry["type"], geometry["coordinates"]
    if kind == "LineString":
        return [parts]
    return parts if kind in ("Polygon", "MultiLineString") else [r for p in parts for r in p]


def layer(folder, file, wanted, tolerance, smallest=0):
    out = []
    for feature in json.loads((folder / f"{file}.json").read_text())["features"]:
        if not feature["geometry"] or not wanted(feature["properties"]):
            continue
        for ring in rings(feature["geometry"]):
            points = [geotiff.tmerc(p[1], p[0]) for p in ring if -5 < p[0] < 30 and 33 < p[1] < 52]
            points = [(x / 100, y / 100) for x, y in points]
            inside = [p for p in points if BOX[0] < p[0] < BOX[2] and BOX[1] < p[1] < BOX[3]]
            if not inside:
                continue
            xs, ys = [p[0] for p in inside], [p[1] for p in inside]
            if max(max(xs) - min(xs), max(ys) - min(ys)) < smallest:
                continue
            half = len(points) // 2
            points = simplify(points[: half + 1], tolerance)[:-1] + simplify(points[half:], tolerance)
            out.append([round(v) for p in points for v in p])
    return out


def main(folder):
    towns = []
    for name, people, lon, lat, country, kind in json.loads((folder / "towns.json").read_text()):
        x, y = (v / 100 for v in geotiff.tmerc(lat, lon))
        if kind != "PPLX" and BOX[0] < x < BOX[2] and BOX[1] < y < BOX[3]:
            towns.append((people, ITALIAN.get(name, name) if country == "IT" else name, round(x), round(y)))
    data = {
        "land": layer(folder, "countries", lambda p: True, 5, 30),
        "provinces": layer(folder, "provinces", lambda p: True, 5, 30),
        "lakes": layer(folder, "lakes", lambda p: True, 2, 20)
        + layer(folder, "lakes_eu", lambda p: True, 2, 20),
        "rivers": layer(folder, "rivers", lambda p: True, 4, 100),
        "towns": [[n, x, y] for _, n, x, y in sorted(towns, reverse=True)],
    }
    out = ROOT / "data/basemap.json"
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print({k: len(v) for k, v in data.items()}, out.stat().st_size)


main(Path(sys.argv[1]))
