"""Check reviewed service endpoints against the committed TfNSW station reference."""
import argparse
import json
from pathlib import Path

from audit_service_corridors import metres_xy

ALIASES = {"Central": "Central", "Sydney Central": "Central",
           "Newcastle": "Newcastle Interchange", "Olympic Park balloon loop and approach": "Olympic Park"}


def point_segment_distance(point, a, b):
    x, y = metres_xy(point)
    ax, ay = metres_xy(a)
    bx, by = metres_xy(b)
    dx, dy = bx - ax, by - ay
    magnitude = dx * dx + dy * dy
    t = min(1, max(0, ((x - ax) * dx + (y - ay) * dy) / magnitude)) if magnitude else 0
    return ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5


def check_terminals(overlay, stops, relations):
    stations = {station["name"].removesuffix(" Station"): (station["lon"], station["lat"])
                for station in stops["stations"]}
    report = []
    for service, variants in sorted(relations.items()):
        for variant in variants:
            labels = variant["variant"].split(" via ", 1)[0].split(" to ")
            for end in labels:
                if end == "City Circle":
                    continue
                name = ALIASES.get(end, end)
                code = variant["route_id"]
                matches = [
                    f for f in overlay["features"] if code in f["properties"].get("route_ids", [])
                ]
                if name in stations and matches:
                    point = stations[name]
                    distance = min(point_segment_distance(point, a, b) for f in matches
                                   for a, b in zip(f["geometry"]["coordinates"], f["geometry"]["coordinates"][1:]))
                else:
                    distance = None
                report.append({"service": service, "route_id": code, "terminal": name,
                               "distance_metres": round(distance, 1) if distance is not None else None})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    print(json.dumps(check_terminals(json.loads(args.overlay.read_bytes()),
          json.loads((root / "data/stops.json").read_bytes()),
          json.loads((root / "data/visual-rail-relations.json").read_bytes())), indent=2))
