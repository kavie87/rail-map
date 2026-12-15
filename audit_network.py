"""Inspect every service edge and surveyed terminal in the generated overlay."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations, pairwise
import json
import math
from pathlib import Path

from audit_service_corridors import audit, metres_xy
from audit_service_terminals import check_terminals
from build_corridors import bearing, heading_delta, parts_of
from build_service_corridors import PROFILE_KEYS, split_collinear

ROOT = Path(__file__).resolve().parent


def service_ids(props):
    return props.get("service_ids") or [props["line"]]


def positions(part):
    for point in part:
        yield tuple(round(value, 6) for value in point[:2])


def components(graph):
    remaining = set(graph)
    while remaining:
        start = min(remaining)
        remaining.remove(start)
        found = {start}
        pending = [start]
        while pending:
            node = pending.pop()
            for candidate in graph[node] & remaining:
                remaining.remove(candidate)
                found.add(candidate)
                pending.append(candidate)
        yield found


def finding(kind, point, services, **evidence):
    return {"kind": kind, "coordinates": point, "services": sorted(services), **evidence}


def inspect(data, terminals=()):
    features = data["features"]
    graphs = defaultdict(lambda: defaultdict(set))
    lengths = Counter()
    coverage = Counter()
    grade_edges = defaultdict(lambda: defaultdict(set))
    ends = defaultdict(list)
    issues = []
    for i, feature in enumerate(features):
        props = feature["properties"]
        codes = service_ids(props)
        profile = tuple(props.get(k, "") for k in PROFILE_KEYS)
        slot = props.get("display_slot", props.get("slot", 0))
        coverage.update(codes)
        for part in parts_of(feature["geometry"]):
            points = list(positions(part))
            if len(points) < 2:
                issues.append(finding("degenerate-path", points[0] if points else None, codes, features=[i]))
                continue
            if not isinstance(slot, (int, float)) or not math.isfinite(slot):
                issues.append(finding("invalid-slot", points[0], codes, features=[i]))
                slot = 0
            for origin, onward, outward in ((points[0], points[1], slot), (points[-1], points[-2], -slot)):
                if onward != origin:
                    for code in codes:
                        ends[code, origin].append((onward, outward, i))
            for a, b in pairwise(points):
                if a == b:
                    continue
                key = tuple(sorted((a, b)))
                grade_edges[key][profile].add((i, 1 if a < b else -1))
                pa, pb = metres_xy(a), metres_xy(b)
                for code in codes:
                    graphs[code][a].add(b)
                    graphs[code][b].add(a)
                    lengths[code] += math.dist(pa, pb)

    # Split collinear intervals before counting overlap. This detects reversed
    # and partially overlapping features with different segmentation.
    atomic = split_collinear(grade_edges)
    for (a, b), profiles in atomic.items():
        for incidences in profiles.values():
            ids = {i for i, _ in incidences}
            seen = defaultdict(list)
            for i in sorted(ids):
                seen[features[i]["properties"]["color"].upper()].append(i)
            for same_colour in seen.values():
                if len(same_colour) > 1:
                    codes = {code for i in same_colour for code in service_ids(features[i]["properties"])}
                    issues.append(finding("coincident-same-colour", a, codes, end=b, features=same_colour))
            lanes = defaultdict(list)
            for i, sign in sorted(incidences):
                p = features[i]["properties"]
                slot = p.get("display_slot", p.get("slot", 0))
                if isinstance(slot, (int, float)) and math.isfinite(slot):
                    lanes[round(slot * sign, 5)].append(i)
            for ids_in_lane in lanes.values():
                if len({features[i]["properties"]["color"] for i in ids_in_lane}) > 1:
                    codes = {code for i in ids_in_lane for code in service_ids(features[i]["properties"])}
                    issues.append(finding("shared-edge-lane-collision", a, codes, end=b, features=ids_in_lane))

    # Look across feature boundaries as well as within a feature. A short
    # diagonal followed by an opposite turn is a candidate lateral jump.
    for code, graph in sorted(graphs.items()):
        for a, neighbours in sorted(graph.items()):
            if len(neighbours) != 2:
                continue
            for b in sorted(neighbours):
                if a >= b or len(graph[b]) != 2:
                    continue
                distance = math.dist(metres_xy(a), metres_xy(b))
                if not 1 < distance <= 60:
                    continue
                before, = neighbours - {b}
                after, = graph[b] - {a}
                entry, diagonal, exit = bearing(before, a), bearing(a, b), bearing(b, after)
                first = (diagonal - entry + 180) % 360 - 180
                last = (exit - diagonal + 180) % 360 - 180
                if min(abs(first), abs(last)) >= 25 and first * last < 0 and heading_delta(entry, exit) <= 20:
                    issues.append(finding("short-lateral-jump-candidate", a, [code], end=b,
                                          length_metres=round(distance, 2),
                                          turns_degrees=[round(first, 1), round(last, 1)]))

    continuing = defaultdict(list)
    for (code, node), entries in sorted(ends.items()):
        for (a, slot_a, left), (b, slot_b, right) in combinations(entries, 2):
            if left == right or heading_delta(bearing(a, node), bearing(node, b)) > 25:
                continue
            direction = bearing(node, b)
            first, last = -slot_a, slot_b
            if direction >= 180:
                first, last = -last, -first
                incoming, outgoing = b, a
            else:
                incoming, outgoing = a, b
            continuing[node].append((code, first, last, left, right, incoming, outgoing))
            shift = abs(slot_a + slot_b)
            if shift >= 0.49:
                issues.append(finding("through-lane-step", node, [code], slot_step=round(shift, 3),
                                      pixels_z16=round(shift * 4.4, 2), features=[left, right]))

    for node, entries in continuing.items():
        for a, b in combinations(entries, 2):
            code_a, entry_a, exit_a, left_a, right_a, incoming_a, outgoing_a = a
            code_b, entry_b, exit_b, left_b, right_b, incoming_b, outgoing_b = b
            if code_a == code_b or (incoming_a, outgoing_a) != (incoming_b, outgoing_b):
                continue
            if (entry_a - entry_b) * (exit_a - exit_b) < 0:
                issues.append(finding("lane-order-reversal", node, [code_a, code_b],
                                      features=sorted({left_a, right_a, left_b, right_b})))

    services = {}
    for code, graph in sorted(graphs.items()):
        groups = list(components(graph))
        endpoints = sorted(node for node, adjacent in graph.items() if len(adjacent) == 1)
        services[code] = {"features": coverage[code], "service_km": round(lengths[code] / 1000, 2),
                          "components": len(groups), "endpoints": endpoints}
        if len(groups) > 1:
            for group in sorted(groups, key=lambda g: (-len(g), min(g)))[1:]:
                issues.append(finding("separate-service-component", min(group), [code], vertices=len(group),
                                      component_endpoints=[p for p in endpoints if p in group]))
    for row in terminals:
        gap = row["distance_metres"]
        if gap is None or gap > 60:
            issues.append(finding("terminal-reference-review", row.get("reference"), [row["service"]],
                                  terminal=row["terminal"], distance_metres=gap, route_id=row["route_id"]))

    legacy = audit(data)
    for row in legacy["parallel_candidates"]:
        ids = row["features"]
        codes = {code for i in ids for code in service_ids(features[i]["properties"])}
        issues.append(finding("parallel-candidate", row["first_sample"], codes,
                              **{k: v for k, v in row.items() if k != "services"}))
    for code, stats in services.items():
        stats["findings"] = dict(sorted(Counter(row["kind"] for row in issues if code in row["services"]).items()))
    return {"features": len(features), "services": services, "findings": issues,
            "terminals": terminals, "thresholds": {"parallel_distance_metres": 24,
            "minimum_parallel_length_metres": 60, "terminal_review_metres": 60}}


def read(path):
    return json.loads(path.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    args = parser.parse_args()
    data = read(args.overlay)
    terminals = check_terminals(data, read(ROOT / "data/stops.json"), read(ROOT / "data/visual-rail-relations.json"))
    print(json.dumps(inspect(data, terminals), indent=2, allow_nan=False))
