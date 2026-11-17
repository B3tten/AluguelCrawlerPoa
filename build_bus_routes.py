"""Build the bus-route dataset used by the dashboard filter.

Reads the EPTC (Porto Alegre) GTFS feed, finds the stops around the
Cristovao Colombo, 1249 bus stop and writes the shapes of every line that
serves it to ``data/bus_routes.json``.

Usage:
    python build_bus_routes.py                 # uses/creates the GTFS cache
    python build_bus_routes.py --gtfs path.zip # use a local GTFS zip
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import tempfile
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
GTFS_URL = (
    "https://dadosabertos.poa.br/dataset/1fe9c2c1-9fbe-48ea-841b-61e30597ecd6/"
    "resource/b3bce61f-78ee-49eb-be57-6236d82bd5e0/download/outputfiles.zip"
)
CACHE_DIR = Path(tempfile.gettempdir()) / "opencode" / "rentcrawler-rt" / "gtfs"

STOP_LAT = -30.02066
STOP_LNG = -51.20718
STOP_RADIUS_M = 120.0
STOP_LABEL = "Av. Cristóvão Colombo, 1249"
SIMPLIFY_M = 7.0


def haversine(lat1, lng1, lat2, lng2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def project(lat, lng):
    """Local equirectangular projection in metres around the target stop."""
    x = math.radians(lng - STOP_LNG) * math.cos(math.radians(STOP_LAT)) * 6371000.0
    y = math.radians(lat - STOP_LAT) * 6371000.0
    return x, y


def point_segment_distance(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(points, tolerance=SIMPLIFY_M):
    """Douglas-Peucker on projected coordinates, returns original lat/lng points."""
    if len(points) <= 2:
        return points
    projected = [project(lat, lng) for lat, lng in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        a, b = projected[start], projected[end]
        max_dist, index = -1.0, None
        for i in range(start + 1, end):
            dist = point_segment_distance(projected[i], a, b)
            if dist > max_dist:
                max_dist, index = dist, i
        if index is not None and max_dist > tolerance:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [point for point, flagged in zip(points, keep) if flagged]


def read_csv(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        yield from csv.DictReader(text)


def load_gtfs(path: Path) -> zipfile.ZipFile:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading GTFS -> {path}")
        urllib.request.urlretrieve(GTFS_URL, path)
    return zipfile.ZipFile(path)


def build(gtfs_path: Path, out_path: Path) -> dict:
    zf = load_gtfs(gtfs_path)

    # 1. stops around the requested point
    stops = []
    for row in read_csv(zf, "stops.txt"):
        try:
            lat, lng = float(row["stop_lat"]), float(row["stop_lon"])
        except (KeyError, ValueError):
            continue
        dist = haversine(STOP_LAT, STOP_LNG, lat, lng)
        if dist <= STOP_RADIUS_M:
            stops.append(
                {
                    "id": row["stop_id"],
                    "name": (row.get("stop_name") or "").strip(),
                    "code": (row.get("stop_code") or "").strip(),
                    "lat": lat,
                    "lng": lng,
                    "distance_m": round(dist),
                }
            )
    stops.sort(key=lambda s: s["distance_m"])
    if not stops:
        raise SystemExit("no GTFS stops found around the requested coordinates")

    stop_ids = {s["id"] for s in stops}
    print("stops:", ", ".join(f"{s['name']} ({s['distance_m']} m)" for s in stops))

    # 2. trips that call at those stops
    trip_ids = set()
    for row in read_csv(zf, "stop_times.txt"):
        if row["stop_id"] in stop_ids:
            trip_ids.add(row["trip_id"])

    trips = {}
    for row in read_csv(zf, "trips.txt"):
        if row["trip_id"] in trip_ids:
            trips[row["trip_id"]] = row

    # 3. routes served there
    route_ids = {t["route_id"] for t in trips.values()}
    routes = {}
    for row in read_csv(zf, "routes.txt"):
        if row["route_id"] in route_ids:
            routes[row["route_id"]] = row

    # 4. most common shape/headsign per route + direction
    per_direction = defaultdict(Counter)
    headsigns = defaultdict(Counter)
    for trip in trips.values():
        key = (trip["route_id"], trip.get("direction_id") or "0")
        if trip.get("shape_id"):
            per_direction[key][trip["shape_id"]] += 1
        headsigns[key][trip.get("trip_headsign") or ""] += 1

    wanted_shapes = {}
    for key, counter in per_direction.items():
        wanted_shapes[key] = counter.most_common(1)[0][0]

    shapes = defaultdict(list)
    for row in read_csv(zf, "shapes.txt"):
        shape_id = row["shape_id"]
        if shape_id in wanted_shapes.values():
            try:
                seq = int(row["shape_pt_sequence"])
                lat = float(row["shape_pt_lat"])
                lng = float(row["shape_pt_lon"])
            except (KeyError, ValueError):
                continue
            shapes[shape_id].append((seq, lat, lng))

    # 5. assemble payload
    payload_routes = []
    for route_id in sorted(route_ids, key=lambda r: routes[r].get("route_short_name", r)):
        route = routes[route_id]
        directions = []
        for (rid, direction), shape_id in sorted(wanted_shapes.items()):
            if rid != route_id:
                continue
            raw_points = shapes.get(shape_id, [])
            if len(raw_points) < 2:
                continue
            points = [(lat, lng) for _, lat, lng in sorted(raw_points, key=lambda p: p[0])]
            simplified = simplify(points)
            directions.append(
                {
                    "direction": direction,
                    "headsign": headsigns[(rid, direction)].most_common(1)[0][0],
                    "shape_id": shape_id,
                    "points": [[round(lat, 6), round(lng, 6)] for lat, lng in simplified],
                }
            )
        if not directions:
            continue
        payload_routes.append(
            {
                "id": route_id,
                "short": (route.get("route_short_name") or route_id).strip(),
                "long": (route.get("route_long_name") or "").strip(),
                "color": (route.get("route_color") or "").strip(),
                "directions": directions,
            }
        )

    payload = {
        "stop": {
            "name": stops[0]["name"],
            "address": STOP_LABEL,
            "lat": STOP_LAT,
            "lng": STOP_LNG,
            "stops": stops,
        },
        "source": {
            "name": "EPTC / Dados Abertos POA (GTFS)",
            "url": GTFS_URL,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "simplify_m": SIMPLIFY_M,
        },
        "routes": payload_routes,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    points = sum(len(d["points"]) for r in payload_routes for d in r["directions"])
    print(f"routes: {len(payload_routes)} | points: {points} | wrote {out_path}")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gtfs", type=Path, default=CACHE_DIR / "gtfs.zip")
    parser.add_argument("--out", type=Path, default=BASE_DIR / "data" / "bus_routes.json")
    args = parser.parse_args()
    build(args.gtfs, args.out)


if __name__ == "__main__":
    main()
