"""Report exact and sustained parallel same-colour overlaps in a service overlay.

Parallel pairs are review candidates. Geometry, elevation and service proximity
alone do not establish that two tracks belong to the same formation.
"""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

from build_service_corridors import PROFILE_KEYS, canonical, network
from build_corridors import parts_of

CELL = 32
MAX_GAP = 24
SAMPLE = 12
MIN_OVERLAP = 60
MIN_COSINE = math.cos(math.radians(15))


def metres_xy(point):
    # Fixed reference projection for the overlay's NSW coverage.
    return point[0] * 92_500, point[1] * 110_900


def cells(a, b, padding=0):
    bounds = [(math.floor((min(x, y) - padding) / CELL),
               math.floor((max(x, y) + padding) / CELL)) for x, y in zip(a, b)]
    for x in range(bounds[0][0], bounds[0][1] + 1):
        for y in range(bounds[1][0], bounds[1][1] + 1):
            yield x, y


def segment_samples(a, b):
    delta = b[0] - a[0], b[1] - a[1]
    length = math.hypot(*delta)
    if not length:
        return
    count = math.ceil(length / SAMPLE)
    for index in range(count):
        t = (index + 0.5) / count
        yield ((a[0] + delta[0] * t, a[1] + delta[1] * t),
               (delta[0] / length, delta[1] / length), length / count)


def parallel_distance(point, direction, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if not length or abs((dx * direction[0] + dy * direction[1]) / length) < MIN_COSINE:
        return math.inf
    along = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (length * length)
    if not 0 <= along <= 1:
        return math.inf
    return math.hypot(point[0] - a[0] - along * dx, point[1] - a[1] - along * dy)


def audit(data):
    grid = defaultdict(list)
    paths = []
    exact = defaultdict(set)
    for index, feature in enumerate(data["features"]):
        props = feature["properties"]
        profile = tuple(props.get(key, "") for key in PROFILE_KEYS)
        key = props["color"].upper(), network(feature)
        for part in parts_of(feature["geometry"]):
            points = canonical(part)
            segments = list(zip(points, points[1:]))
            projected = [(metres_xy(a), metres_xy(b)) for a, b in segments]
            paths.append((index, key, profile, projected))
            for (a, b), (p, q) in zip(segments, projected):
                exact[key, profile, tuple(sorted((a, b)))].add(index)
                for x, y in cells(p, q):
                    grid[key, x, y].append((index, profile, p, q))
    pairs = defaultdict(float)
    centres = {}
    for index, key, profile, segments in paths:
        for a, b in segments:
            for sample, direction, distance in segment_samples(a, b):
                nearby = {}
                for x, y in cells(sample, sample, MAX_GAP):
                    for other, other_profile, p, q in grid[key, x, y]:
                        if other <= index:
                            continue
                        gap = parallel_distance(sample, direction, p, q)
                        if gap <= MAX_GAP:
                            nearby[other, profile != other_profile] = gap
                for other, grade_or_usage_difference in nearby:
                    pair = index, other, grade_or_usage_difference
                    pairs[pair] += distance
                    centres.setdefault(pair, [round(sample[0] / 92_500, 6), round(sample[1] / 110_900, 6)])
    features = data["features"]
    return {
        "features_covered": len(features),
        "exact_same_profile_edges": sum(len(ids) > 1 for ids in exact.values()),
        "parallel_candidates": [
            {"features": [left, right], "colour": features[left]["properties"]["color"],
             "services": [features[i]["properties"]["routes"] for i in (left, right)],
             "different_profiles": different, "sampled_metres": round(distance),
             "first_sample": centres[left, right, different]}
            for (left, right, different), distance in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
            if distance >= MIN_OVERLAP
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(json.loads(args.overlay.read_bytes())), indent=2))
