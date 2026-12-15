"""Generate the visual service network from route shapes and matched railways."""
import argparse
import json
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import combinations
from dataclasses import dataclass
from pathlib import Path

from build_corridors import (
    CLASS_OF, ORDER, bearing, heading_delta, length_of, metres, normal_overlay,
    parts_of, prepare, profile_dict, split_matched, way_profile,
)
from colours import colour_of
from match_rail import WayGrid, trace_line

ROOT = Path(__file__).resolve().parent
PROFILE_KEYS = ("rail_usage", "rail_tunnel", "rail_bridge", "rail_layer")


@dataclass(frozen=True, order=True)
class Service:
    code: str
    route_id: str
    variant: str
    name: str
    group: str
    dash: int

    @property
    def color(self):
        return colour_of(self.code)

    @classmethod
    def from_properties(cls, props):
        code = props["line"]
        return cls(code, props.get("route_id") or "", props.get("variant") or "",
                   props.get("name") or code, props.get("group") or "",
                   int(props.get("dash") == 1))


def canonical(coords):
    # Match the precision of the railway extract and remove zero-length edges.
    points = []
    for x, y, *_ in coords:
        point = (round(x, 6), round(y, 6))
        if not points or points[-1] != point:
            points.append(point)
    points = tuple(points)
    return min(points, points[::-1])


def network(feature):
    return CLASS_OF.get(feature["properties"]["line"], "metro")


def records(data):
    for feature in data["features"]:
        props = feature["properties"]
        code = props["line"]
        if code not in CLASS_OF and code != "M1":
            continue
        if not normal_overlay(code, props.get("variant")):
            continue
        service = Service.from_properties(props)
        profile = tuple(str(props[key]) if props.get(key) is not None else "" for key in PROFILE_KEYS)
        for part in parts_of(feature["geometry"]):
            points = canonical(part)
            if len(points) >= 2:
                yield (network(feature), profile, props.get("formation") or "",
                       bool(props.get("loop")), points, service)


def parallels(reference, candidate, max_metres=24):
    """Check ordered, bidirectional coverage across an already evidenced formation."""
    if reference[0] == reference[-1] or candidate[0] == candidate[-1]:
        return False
    if metres(reference[0], candidate[-1]) + metres(reference[-1], candidate[0]) < (
        metres(reference[0], candidate[0]) + metres(reference[-1], candidate[-1])
    ):
        candidate = candidate[::-1]
    if any(metres(a, b) > max_metres for a, b in ((reference[0], candidate[0]), (reference[-1], candidate[-1]))):
        return False
    first, second = length_of(reference), length_of(candidate)
    if min(first, second) < 45 or abs(first - second) > max(first, second) * 0.08:
        return False

    def samples(points, total, count):
        index = 1
        distance = 0
        span = metres(points[0], points[1])
        for sample in range(count + 1):
            target = min(total * sample / count, total)
            while index < len(points) - 1 and distance + span < target:
                distance += span
                index += 1
                span = metres(points[index - 1], points[index])
            a, b = points[index - 1:index + 1]
            t = min(1, (target - distance) / span)
            yield ((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), bearing(a, b))

    count = max(3, math.ceil(max(first, second) / 12))
    return all(metres(a, b) <= max_metres and heading_delta(ha, hb) <= 34
               for (a, ha), (b, hb) in zip(samples(reference, first, count),
                                          samples(candidate, second, count)))


def align(paths):
    """Consolidate parallel paths with a shared terminal pair or reviewed formation."""
    by_anchor = defaultdict(list)
    remapped = {}
    degrees = defaultdict(set)
    for points in paths:
        for a, b in zip(points, points[1:]):
            degrees[a].add(b)
            degrees[b].add(a)
    for points, formation in sorted(paths.items()):
        key = (points[0], points[-1])
        anchors = by_anchor[("formation", formation) if formation else ("terminal", key)]
        # Replacing a track through any external turnout would detach that
        # turnout. Keep the original until there is an explicit node mapping.
        own = set(points[1:-1])
        external = any(len(degrees[point]) > 2 for point in own)
        joins_elsewhere = any(len(degrees[point]) > 1 for point in key)
        for reference in anchors:
            if (not external and (key == (reference[0], reference[-1]) or not joins_elsewhere)
                    and parallels(reference, points)):
                remapped[points] = reference
                break
        else:
            anchors.append(points)
            remapped[points] = points
    return remapped


def trace_paths(edges, through=None):
    """Orient each maximal unbranched chain, including closed paths."""
    neighbours = defaultdict(set)
    for a, b in edges:
        neighbours[a].add(b)
        neighbours[b].add(a)
    remaining = set(edges)
    through = through or {}

    def continuation(previous, node):
        if len(neighbours[node]) == 2:
            return next(point for point in neighbours[node] if point != previous)
        return through.get((previous, node))

    def walk(start, next_point):
        points = [start]
        node = next_point
        while True:
            remaining.remove(tuple(sorted((points[-1], node))))
            points.append(node)
            next_node = continuation(points[-2], node)
            if next_node is None or tuple(sorted((node, next_node))) not in remaining:
                return points
            node = next_node

    for start in sorted(neighbours):
        for end in sorted(neighbours[start]):
            if continuation(end, start) is None and tuple(sorted((start, end))) in remaining:
                yield walk(start, end)
    while remaining:
        yield walk(*min(remaining))


def split_collinear(graph):
    """Insert vertices from overlapping edges on exactly the same surveyed line."""
    lines = defaultdict(list)
    for edge in graph:
        a, b = (tuple(round(axis * 1_000_000) for axis in point) for point in edge)
        dx, dy = b[0] - a[0], b[1] - a[1]
        divisor = math.gcd(dx, dy)
        dx, dy = dx // divisor, dy // divisor
        lines[dx, dy, dx * a[1] - dy * a[0]].append(edge)
    result = defaultdict(dict)
    for edges in lines.values():
        vertices = sorted({point for edge in edges for point in edge})
        for a, b in edges:
            subpath = vertices[bisect_left(vertices, a):bisect_right(vertices, b)]
            for start, end in zip(subpath, subpath[1:]):
                for profile, services in graph[a, b].items():
                    result[start, end].setdefault(profile, set()).update(services)
    return result


def bubble_profile(points, edges, graph):
    """Describe infrastructure transitions without changing railway grades."""
    cutovers = []
    distance = 0
    services = None
    for a, b, edge in zip(points, points[1:], edges):
        profiles = graph[edge]
        if len(profiles) != 1:
            return None
        (profile, members), = profiles.items()
        if services is not None and members != services:
            return None
        services = members
        if not cutovers or profile != cutovers[-1][0]:
            cutovers.append((profile, distance))
        distance += metres(a, b)
    return cutovers, services


def fold_bubbles(graph, max_metres=24):
    """Fold aligned track alternatives between the same surveyed nodes."""
    by_terminal = defaultdict(list)
    for path in trace_paths(graph):
        points = canonical(path)
        if points[0] == points[-1]:
            continue
        edges = [tuple(sorted(pair)) for pair in zip(points, points[1:])]
        description = bubble_profile(points, edges, graph)
        if description is None:
            continue
        cutovers, services = description
        signature = tuple(profile for profile, _ in cutovers)
        by_terminal[points[0], points[-1], signature].append((points, edges, cutovers, services))
    for alternatives in by_terminal.values():
        kept = []
        for points, edges, cutovers, services in sorted(alternatives):
            for reference, reference_edges, reference_cuts in kept:
                if any(abs(x - y) > 18 for (_, x), (_, y) in zip(cutovers, reference_cuts)):
                    continue
                if not parallels(reference, points, max_metres):
                    continue
                for edge in reference_edges:
                    for membership in graph[edge].values():
                        membership.update(services)
                for edge in edges:
                    del graph[edge]
                break
            else:
                kept.append((points, edges, cutovers))
    return graph


def consolidate_display_colours(graph):
    """Check each final colour independently of adjacent service membership."""
    colours = defaultdict(lambda: defaultdict(dict))
    protected_gold = set()
    for edge, profiles in graph.items():
        for profile, members in profiles.items():
            if {"T1", "BMT"} <= {service.code for service in members}:
                protected_gold.add(edge)
            for member in members:
                colours[member.color][edge].setdefault(profile, set()).add(member)
    combined = defaultdict(dict)
    for roads in colours.values():
        # Retain a previously confirmed shared T1/BMT centreline and keep
        # tight turnout alternatives out of any adjacent colour-only fold.
        for edge in protected_gold & roads.keys():
            for profile, members in roads.pop(edge).items():
                combined[edge].setdefault(profile, set()).update(members)
        for edge, profiles in fold_bubbles(roads, max_metres=9).items():
            for profile, members in profiles.items():
                combined[edge].setdefault(profile, set()).update(members)
    return combined


def edge_paths(data):
    partitions = defaultdict(lambda: defaultdict(set))
    formations = defaultdict(dict)
    for kind, profile, formation, loop, points, service in records(data):
        key = kind, profile, loop
        partitions[key][points].add(service)
        if formation:
            formations[key][points] = min(formation, formations[key].get(points, formation))
    graphs = defaultdict(lambda: defaultdict(dict))
    for key, paths in sorted(partitions.items()):
        kind, profile, loop = key
        aligned = align({points: formations[key].get(points, "") for points in paths}) if not loop else {}
        for original, services in sorted(paths.items()):
            points = aligned.get(original, original)
            for a, b in zip(points, points[1:]):
                edge = tuple(sorted((a, b)))
                graphs[kind, loop][edge].setdefault(profile, set()).update(services)
    return {key: consolidate_display_colours(fold_bubbles(split_collinear(graph))) if not key[1] else graph
            for key, graph in graphs.items()}


def color_key(code):
    return (ORDER.index(code) if code in ORDER else len(ORDER), code)


def granville_continuations(graph):
    """Keep the continuing same-route lanes through the reviewed Granville junction."""
    incident = defaultdict(dict)
    for (a, b), profiles in graph.items():
        routes = {service.route_id for services in profiles.values() for service in services
                  if service.route_id}
        for node, other in ((a, b), (b, a)):
            if 151.004 <= node[0] <= 151.017 and -33.837 <= node[1] <= -33.824:
                incident[node][other] = routes
    through = {}
    for node, roads in incident.items():
        if len(roads) < 3:
            continue
        options = []
        for a, b in combinations(sorted(roads), 2):
            shared = roads[a] & roads[b]
            turn = heading_delta(bearing(a, node), bearing(node, b))
            if shared and turn <= 27:
                options.append((-len(shared), turn, a, b))
        for _, _, a, b in sorted(options):
            if (a, node) not in through and (b, node) not in through:
                through[a, node] = b
                through[b, node] = a
    return through


def bundle_continuations(graph):
    """Carry a common direction through an unambiguous shared railway junction."""
    through = granville_continuations(graph)
    incident = defaultdict(dict)
    for (a, b), profiles in graph.items():
        for node, other in ((a, b), (b, a)):
            incident[node][other] = profiles
    for node, roads in incident.items():
        if len(roads) < 3:
            continue
        candidates = defaultdict(list)
        for a, b in combinations(sorted(roads), 2):
            if (a, node) in through or (b, node) in through:
                continue
            turn = heading_delta(bearing(a, node), bearing(node, b))
            if turn > 27:
                continue
            shared = set()
            route_count = 0
            profiles_a, profiles_b = roads[a], roads[b]
            pairs = [(profiles_a[profile], profiles_b[profile])
                     for profile in profiles_a.keys() & profiles_b.keys()]
            if not pairs and len(profiles_a) == len(profiles_b) == 1:
                # A surveyed route can continue across a layer boundary.
                # Keep the two edge profiles intact and carry only the direction.
                pairs = [(next(iter(profiles_a.values())), next(iter(profiles_b.values())))]
            for first, second in pairs:
                gold = all({"T1", "BMT"} <= {service.code for service in side}
                           for side in (first, second))
                shared.update(colour_of("T1") if gold and service.code == "BMT" else service.color
                              for service in first & second)
                route_count += len(first & second)
            if len(shared) >= 2:
                candidates[a].append((route_count, b))
                candidates[b].append((route_count, a))
        preferred = {}
        for a, options in candidates.items():
            score = max(count for count, _ in options)
            best = [b for count, b in options if count == score]
            if len(best) == 1:
                preferred[a] = best[0]
        for a, b in preferred.items():
            if preferred.get(b) == a:
                through[a, node] = b
    return through


def emit(graph, loop):
    for path in trace_paths(graph, {} if loop else bundle_continuations(graph)):
        path = canonical(path)
        edges = [graph[tuple(sorted((a, b)))] for a, b in zip(path, path[1:])]
        sections = []
        for edge in edges:
            current = defaultdict(set)
            for profile, services in edge.items():
                shared_gold = {"T1", "BMT"} <= {service.code for service in services}
                for service in services:
                    color = colour_of("T1") if shared_gold and service.code == "BMT" else service.color
                    current[profile, color].add(service)
            sections.append(current)
        drawable = {color for section in sections for _, color in section}
        shared_gold_on_path = any({"T1", "BMT"} <= {service.code for service in services}
                                  for section in sections for services in section.values())
        order = sorted(ORDER, key=color_key)
        if shared_gold_on_path or (colour_of("BMT") in drawable and colour_of("T9") in drawable):
            order.remove("BMT")
            order.insert(order.index("T1") + 1, "BMT")
        ranks = {}
        for code in order:
            color = colour_of(code)
            if color in drawable:
                ranks.setdefault(color, len(ranks))
        for color in sorted(drawable - ranks.keys()):
            ranks[color] = len(ranks)
        slots = {color: rank - (len(ranks) - 1) / 2 for color, rank in ranks.items()}
        active = {}
        for index, current in enumerate([*sections, {}]):
            present = sorted({color for _, color in current}, key=ranks.__getitem__)
            local = {color: order - (len(present) - 1) / 2
                     for order, color in enumerate(present)}
            for key, (start, services, display_slot) in list(active.items()):
                profile, color = key
                if services == current.get(key) and display_slot == local[color]:
                    continue
                ids = sorted({service.code for service in services}, key=color_key)
                primary = min(services, key=lambda service: (color_key(service.code), service))
                properties = {
                    "line": primary.code, "name": primary.name, "group": primary.group,
                    "variant": primary.variant, "color": color,
                    "service_ids": ids, "routes": ",".join(ids),
                    "route_ids": sorted({service.route_id for service in services if service.route_id}),
                    "slot": slots[color], "display_slot": display_slot,
                    "lane": ranks[color], "lanes": len(slots),
                    "dash": min(service.dash for service in services),
                    **dict(zip(PROFILE_KEYS, profile)),
                }
                if {"T1", "BMT"} <= set(ids):
                    properties["shared_gold"] = True
                if loop:
                    properties["loop"] = 1
                yield {"type": "Feature", "properties": properties,
                       "geometry": {"type": "LineString", "coordinates": path[start:index + 1]}}
                del active[key]
            for key, services in sorted(current.items()):
                active.setdefault(key, (index, services, local[key[1]]))


def build(data):
    features = [feature for (_, loop), graph in sorted(edge_paths(data).items())
                for feature in emit(graph, loop)]
    return {"type": "FeatureCollection", "features": features}


def connected_ways(ids, ways):
    return all(
        {ways[a]["properties"].get(key) for key in ("from", "to")}
        & {ways[b]["properties"].get(key) for key in ("from", "to")}
        - {None}
        for a, b in zip(ids, ids[1:])
    )


def apply_formation(variants, ways, rule):
    source = variants[rule["source"]]["ways"]
    reference = variants[rule["alignment"]]["ways"]
    first, last = rule["first_way"], rule["last_way"]
    first_alignment = rule.get("first_alignment_way", first)
    if first not in source or last not in source or first_alignment not in reference or last not in reference:
        raise ValueError(f"Lost a railway anchor: {rule['name']}")
    start, end = source.index(first), source.index(last)
    ref_start, ref_end = reference.index(first_alignment), reference.index(last)
    if start >= end or ref_start >= ref_end:
        raise ValueError(f"Unexpected anchor order: {rule['name']}")
    original = source[start:end + 1]
    chosen = reference[ref_start:ref_end + 1]
    if first_alignment != first:
        chosen = [first, *rule["connector_ways"], *chosen]
    if not (set(original + chosen) <= ways.keys()
            and connected_ways(original, ways) and connected_ways(chosen, ways)):
        raise ValueError(f"The railway formation is no longer connected: {rule['name']}")
    variants[rule["source"]]["ways"] = source[:start] + chosen + source[end + 1:]


def endpoint_coordinate(way, node):
    props = way["properties"]
    points = way["geometry"]["coordinates"]
    if props["from"] == node:
        return points[0]
    if props["to"] == node:
        return points[-1]
    raise ValueError(f"Node {node} is not an endpoint of way {props['id']}")


def apply_terminal_splice(variants, ways, rule):
    """Place two reviewed running roads on one visual alignment at a named join."""
    variant = variants[rule["source"]]
    boundary = variant["ways"].index(rule["keep_through"]) + 1
    prefix = variant["ways"][:boundary]
    if "replacement" in rule:
        suffix = rule["replacement"]
    else:
        reference = variants[rule["alignment"]]["ways"]
        start = reference.index(rule["alignment_from"])
        end = reference.index(rule["alignment_through"])
        suffix = reference[start:end + 1]
        if "resume_after" not in rule:
            suffix = suffix[::-1]
    resume = []
    if "resume_after" in rule:
        anchor = rule["resume_after"]
        if suffix[-1] != anchor:
            raise ValueError(f"Unexpected surveyed rejoin: {rule['name']}")
        resume = variant["ways"][variant["ways"].index(anchor, boundary) + 1:]
    source = ways[prefix[-1]]
    target = ways[suffix[0]]
    before = endpoint_coordinate(source, rule["source_node"])
    after = endpoint_coordinate(target, rule["replacement_node"])
    source_points = source["geometry"]["coordinates"]
    target_points = target["geometry"]["coordinates"]
    arrival = source_points[1] if source["properties"]["from"] == rule["source_node"] else source_points[-2]
    departure = target_points[1] if target["properties"]["from"] == rule["replacement_node"] else target_points[-2]
    turn = heading_delta(bearing(arrival, before), bearing(after, departure))
    if (turn > 35 or not connected_ways(prefix[-2:], ways) or not connected_ways(suffix + resume, ways)
            or metres(before, after) > rule["max_metres"]
            or way_profile(ways[variant["ways"][boundary]]["properties"]) != way_profile(target["properties"])):
        raise ValueError(f"Invalid surveyed splice: {rule['name']}")
    if resume and not preserves_bundle_order(before, after, arrival):
        print(f"{rule['name']}: retaining surveyed alignment at unsafe through splice {after}")
        return
    # Adjust the approach endpoint in this display variant only. The common
    # track and the original OSM and live routing inputs keep their vertices.
    variant["ways"] = prefix + suffix + resume
    variant["visual_endpoint"] = (prefix[-1], rule["source_node"], after)


def ordered_ways(ids, ways):
    """Return surveyed node order and coordinates for a connected way sequence."""
    def ends(i):
        props = ways[i]["properties"]
        return props["from"], props["to"]
    if len(ids) < 2:
        # Both orderings are considered when choosing a corresponding road.
        root = ends(ids[0])[0]
    else:
        shared = set(ends(ids[0])) & set(ends(ids[1]))
        if len(shared) != 1:
            return None
        root = next(node for node in ends(ids[0]) if node not in shared)
    nodes = [root]
    paths = []
    for i in ids:
        a, b = ends(i)
        coords = ways[i]["geometry"]["coordinates"]
        if nodes[-1] == a:
            paths.append(coords)
            nodes.append(b)
        elif nodes[-1] == b:
            paths.append(coords[::-1])
            nodes.append(a)
        else:
            return None
    return nodes, paths


def preserves_bundle_order(native, common, approach):
    """Reject joins that swing across the formation in a short approach."""
    if native == common:
        return True
    if approach == native or approach == common:
        return False
    return heading_delta(bearing(approach, native), bearing(approach, common)) <= 12


def apply_display_bundle(variants, ways, rule):
    """Use a documented common formation for display, retaining all services."""
    source = variants[rule["source"]]
    route = source["ways"]
    start = route.index(rule["first_way"])
    stop = route.index(rule["last_way"], start) + 1
    reference = variants[rule["alignment"]]["ways"]
    first = reference.index(rule["alignment_from"])
    last = reference.index(rule["alignment_through"], first) + 1
    chosen = reference[first:last]
    native = ordered_ways(route[start:stop], ways)
    shared = ordered_ways(chosen, ways)
    if not native or not shared or start == 0 or stop == len(route):
        raise ValueError(f"Invalid bundle boundaries: {rule['name']}")
    native_nodes, native_paths = native
    shared_nodes, shared_paths = shared

    def path_of(paths):
        return [point for path in paths for point in path[:-1]] + [paths[-1][-1]]

    original, common = path_of(native_paths), path_of(shared_paths)
    if metres(original[0], common[-1]) < metres(original[0], common[0]):
        chosen = chosen[::-1]
        common = common[::-1]
    layers = [way_profile(ways[i]["properties"]) for i in route[start:stop] + chosen]
    if (any(profile[1] == "yes" or profile[3] not in {"0", "1"} for profile in layers)
            or not parallels(common, original, rule["max_metres"])):
        raise ValueError(f"Reviewed bundle no longer follows the same formation: {rule['name']}")
    boundaries = ((route[start - 1], native_nodes[0], common[0]),
                  (route[stop], native_nodes[-1], common[-1]))
    for way_id, node, target in boundaries:
        way = ways[way_id]
        points = way["geometry"]["coordinates"]
        if way["properties"]["from"] != node:
            points = points[::-1]
        if not preserves_bundle_order(points[0], target, points[1]):
            print(f"{rule['name']} ({rule['source']}): retaining surveyed alignment "
                  f"at unsafe bundle approach {target}")
            return
    source["ways"] = route[:start] + chosen + route[stop:]
    source["bundle_endpoints"] = {(route[start-1], native_nodes[0]): common[0],
                                  (route[stop], native_nodes[-1]): common[-1]}


def pair_running_roads(relations, ways, direct_codes):
    """Use a common display road only for surveyed Up/Down counterparts.

    Identical operating references, operator, grade, continuous coverage,
    two corresponding ends, and no displayed intermediate turnout are all
    required. A near crossing is not evidence of a shared railway formation.
    """
    def tag(i):
        props = ways[i]["properties"]
        direction, _, name = (props.get("ref") or "").lower().partition(" ")
        if direction not in {"up", "down"} or not name or props.get("service"):
            return None
        return (direction, name, props.get("operator"), props.get("railway"), way_profile(props))

    def groups(ids):
        start = 0
        while start < len(ids):
            end = start + 1
            key = tag(ids[start])
            while end < len(ids) and tag(ids[end]) == key:
                end += 1
            yield start, end, key
            start = end

    eligible = [v for code, variants in relations.items() for v in variants
                if code not in {"T7", "FR"} and
                (code in direct_codes or v.get("use_surveyed_ways")) and
                not v.get("visual_endpoint") and not v.get("bundle_endpoints") and set(v["ways"]) <= ways.keys()]
    used = defaultdict(set)
    for variants in relations.values():
        for v in variants:
            for i in v["ways"]:
                if i in ways:
                    props = ways[i]["properties"]
                    used[props["from"]].add(i)
                    used[props["to"]].add(i)
    references = defaultdict(dict)
    for v in eligible:
        ids = v["ways"]
        for start, end, key in groups(ids):
            if key and key[0] == "down":
                route = tuple(ids[start:end])
                order = ordered_ways(route, ways)
                if order:
                    references[key[1:]][route] = order
    endpoint_moves = {}
    for v in eligible:
        ids = v["ways"]
        sections = []
        for start, end, key in groups(ids):
            if not key or key[0] != "up":
                sections.extend(ids[start:end])
                continue
            source = tuple(ids[start:end])
            order = ordered_ways(source, ways)
            if not order:
                sections.extend(source)
                continue
            src_nodes, src_paths = order
            # Do not replace a road through a connection to another visible
            # formation. Keep end-node changes shared by every visual caller.
            if any(used[node] - set(source) for node in src_nodes[1:-1]):
                sections.extend(source)
                continue
            src = [point for path in src_paths for point in path[:-1]] + [src_paths[-1][-1]]
            best = None
            for road, (nodes, paths) in references[key[1:]].items():
                coords = [path[0] for path in paths] + [paths[-1][-1]]
                starts = [i for i, p in enumerate(coords) if metres(src[0], p) <= 9]
                ends = [i for i, p in enumerate(coords) if metres(src[-1], p) <= 9]
                for left in starts:
                    for right in ends:
                        if left == right:
                            continue
                        lo, hi = sorted((left, right))
                        ref = [point for path in paths[lo:hi] for point in path[:-1]] + [paths[hi-1][-1]]
                        if left > right:
                            ref.reverse()
                        if not parallels(src, ref):
                            continue
                        moves = {src_nodes[0]: tuple(ref[0]), src_nodes[-1]: tuple(ref[-1])}
                        if any(node in endpoint_moves and endpoint_moves[node] != point
                               for node, point in moves.items()):
                            continue
                        distance = metres(src[0], ref[0]) + metres(src[-1], ref[-1])
                        matched = road[lo:hi] if left < right else road[lo:hi][::-1]
                        candidate = (distance, matched, moves)
                        if best is None or candidate[:2] < best[:2]:
                            best = candidate
            if best is None:
                sections.extend(source)
            else:
                sections.extend(best[1])
                endpoint_moves.update(best[2])
        v["ways"] = sections
    return endpoint_moves


def relation_features(lines, rail, relations, formations=()):
    by_id = {way["properties"]["id"]: way for way in rail}
    catalog = {feature["properties"]["line"]: feature["properties"] for feature in lines}
    relations = {code: [dict(variant) for variant in variants] for code, variants in relations.items()}
    variants = {variant["route_id"]: variant for paths in relations.values() for variant in paths}
    direct = {rule[key] for rule in formations for key in ("source", "alignment") if key in rule}
    direct_codes = {code for code, paths in relations.items()
                    if any(variant["route_id"] in direct for variant in paths)}
    for rule in formations:
        if rule.get("display_bundle"):
            apply_display_bundle(variants, by_id, rule)
        elif "keep_through" in rule:
            apply_terminal_splice(variants, by_id, rule)
        else:
            apply_formation(variants, by_id, rule)
    paired_nodes = pair_running_roads(relations, by_id, direct_codes)
    result = {}
    for code, variants in sorted(relations.items()):
        missing = {way_id for variant in variants for way_id in variant["ways"]} - by_id.keys()
        if missing:
            print(f"{code}: {len(missing)} reviewed relation ways missing; using committed service shapes")
            continue
        features = []
        for variant in variants:
            props = {**catalog.get(code, {}), "line": code, "route_id": variant["route_id"],
                     "variant": variant["variant"]}
            rematch = (CLASS_OF.get(code) == "passenger" and code not in direct_codes
                       and not variant.get("use_surveyed_ways"))
            if rematch:
                edges = set()
                for way_id in variant["ways"]:
                    points = canonical(by_id[way_id]["geometry"]["coordinates"])
                    edges.update(tuple(sorted((a, b))) for a, b in zip(points, points[1:]))
                for path in trace_paths(edges):
                    features.append({"type": "Feature", "properties": props,
                                     "geometry": {"type": "LineString", "coordinates": path}})
            else:
                for way_id in variant["ways"]:
                    way = by_id[way_id]
                    profile = profile_dict(way_profile(way["properties"]))
                    if code == "T7":
                        profile["loop"] = 1
                    endpoint = variant.get("visual_endpoint")
                    geometry = way["geometry"]
                    points = list(geometry["coordinates"])
                    for label, index in (("from", 0), ("to", -1)):
                        node = way["properties"][label]
                        if node in paired_nodes:
                            points[index] = paired_nodes[node]
                        bundle = variant.get("bundle_endpoints", {}).get((way_id, node))
                        if bundle:
                            points[index] = bundle
                        if endpoint and endpoint[:2] == (way_id, node):
                            points[index] = endpoint[2]
                    geometry = {**geometry, "coordinates": points}
                    features.append({**way, "geometry": geometry, "properties": {**props, **profile}})
        result[code] = features
    return result


PAIRED_TRACKS = {
    "airport", "cronulla", "eastern suburbs", "east hills", "east hills main",
    "east hills local", "illawarra", "illawarra local", "leppington", "main south",
    "richmond", "shore",
}


def down_track(ref, point):
    direction, _, track = ref.lower().partition(" ")
    if direction not in {"up", "down"} or track not in PAIRED_TRACKS:
        return "", False
    lon, lat = point
    if track == "illawarra local" and 151.088 <= lon <= 151.159 and -33.980 <= lat <= -33.927:
        return "illawarra", False
    return track, direction == "down"


class ServiceWayGrid(WayGrid):
    """Prefer one running road where railway references identify the formation."""

    def candidates(self, point, heading, kind):
        options = super().candidates(point, heading, kind)
        if kind != "passenger" or len(options) < 2:
            return options
        nearest = options[0]["way"]["tags"]
        formation, _ = down_track(nearest.get("ref") or "", point)
        if not formation:
            return options
        preferred = []
        for option in options:
            tags = option["way"]["tags"]
            group, down = down_track(tags.get("ref") or "", point)
            if down and group == formation and way_profile(tags) == way_profile(nearest) and option["dist"] <= 24:
                preferred.append({**option, "cost": option["dist"] - 25})
            else:
                preferred.append(option)
        return preferred


def match_strokes(strokes, rail):
    grid = ServiceWayGrid(rail)
    by_id = {way["id"]: way for way in grid.ways}
    for index, stroke in enumerate(strokes):
        if index % 100 == 0:
            print(f"Matching {index}/{len(strokes)} {stroke['line']}", flush=True)
        samples, chosen = trace_line(stroke["coords"], stroke["kind"], grid)
        parts = split_matched(samples, chosen, by_id)
        if not parts:
            yield stroke
        for coords, profile in parts:
            yield {**stroke, "coords": coords, "profile": profile}


def restore_freight_link(features, rail):
    """Replace the two obsolete Sefton freight approaches with the ARTC connection."""
    chain = [135625126, 476195881, 181657910, 181657915, 476195903, 476195871, 476195868]
    ways = {way["properties"]["id"]: way for way in rail}
    if not set(chain) <= ways.keys():
        return
    ordered = ordered_ways(chain, ways)
    if not ordered:
        raise ValueError("The surveyed Sefton freight connection is disconnected")
    _, paths = ordered
    for anchor, former_end in ((paths[0][0], (151.016865, -33.886085)),
                               (paths[-1][-1], (151.022875, -33.888654))):
        edges = {}
        adjacent = defaultdict(set)
        for i, feature in enumerate(features):
            if feature["properties"]["line"] != "FR":
                continue
            coords = canonical(feature["geometry"]["coordinates"])
            for a, b in zip(coords, coords[1:]):
                adjacent[a].add(b)
                adjacent[b].add(a)
                edges[tuple(sorted((a, b)))] = i
        if len(adjacent[former_end]) != 1:
            raise ValueError("The obsolete freight approach no longer has its surveyed dead end")
        point, previous = former_end, None
        discarded = set()
        while metres(point, anchor) > 1:
            following = adjacent[point] - {previous}
            if len(following) != 1:
                raise ValueError("The freight approach branches before its surveyed tie-in")
            onward, = following
            discarded.add(tuple(sorted((point, onward))))
            previous, point = point, onward
        tie_in = tuple(round(axis, 6) for axis in anchor)
        affected = {edges[edge] for edge in discarded} | {edges[tuple(sorted((point, other)))]
                                                            for other in adjacent[point]}
        for i in sorted(affected, reverse=True):
            feature = features.pop(i)
            coords = canonical(feature["geometry"]["coordinates"])
            remaining = {tuple(sorted(edge)) for edge in zip(coords, coords[1:])} - discarded
            for path in trace_paths(remaining):
                snapped = [tie_in if p == point else p for p in path]
                features.append({**feature, "geometry": {"type": "LineString", "coordinates": snapped}})
    freight = next(f["properties"] for f in features if f["properties"]["line"] == "FR")
    for way_id, path in zip(chain, paths):
        tags = ways[way_id]["properties"]
        profile = ("freight", *way_profile(tags)[1:])
        features.append({"type": "Feature", "properties": {**freight, **profile_dict(profile)},
                         "geometry": {"type": "LineString", "coordinates": path}})


def reconcile_regional_survey(regional, surveyed):
    """Resolve small coordinate differences in the legacy regional overlay."""
    grid = defaultdict(set)
    edges = defaultdict(set)
    for feature in surveyed:
        props = feature["properties"]
        if CLASS_OF.get(props["line"]) != "passenger" or "rail_usage" not in props:
            continue
        points = canonical(feature["geometry"]["coordinates"])
        profile = tuple(props.get(key, "") for key in PROFILE_KEYS)
        for point in points:
            grid[tuple(math.floor(axis * 100_000) for axis in point)].add(point)
        for a, b in zip(points, points[1:]):
            edges[tuple(sorted((a, b)))].add(profile)

    def nearby(point):
        x, y = (math.floor(axis * 100_000) for axis in point)
        return {other for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                for other in grid.get((x + dx, y + dy), ()) if metres(point, other) <= 0.65}

    legacy = []
    for feature in regional:
        props = feature["properties"]
        if props["line"] != "REG":
            continue
        if any(props.get(key) for key in PROFILE_KEYS):
            yield feature
        else:
            legacy.append((feature, canonical(feature["geometry"]["coordinates"])))
    nearby_points = {point: nearby(point) for point in {p for _, path in legacy for p in path}}
    legacy_graph = defaultdict(set)
    for feature, points in legacy:
        service = Service.from_properties(feature["properties"])
        for a, b in zip(points, points[1:]):
            legacy_graph[service].add(tuple(sorted((a, b))))
    matched = {}
    proposals = defaultdict(set)

    def match_edge(a, b):
        candidates = [(x, y, profile) for x in nearby_points[a] for y in nearby_points[b]
                      if x != y and heading_delta(bearing(a, b), bearing(x, y)) <= 15
                      for profile in edges.get(tuple(sorted((x, y))), ())]
        return candidates[0] if len(candidates) == 1 else None

    for service, graph in legacy_graph.items():
        for path in trace_paths(graph):
            anchors = [i for i, point in enumerate(path) if nearby_points[point]]
            for left, right in zip(anchors, anchors[1:]):
                a, b = path[left], path[right]
                match = match_edge(a, b)
                if not match:
                    continue
                x, y, profile = match
                # Bridge rounding differences across multiple legacy pieces only
                # when all of their vertices lie on this one surveyed edge.
                dx, dy = y[0] - x[0], y[1] - x[1]
                square = dx * dx + dy * dy
                last = 0
                for u, v in path[left + 1:right]:
                    t = ((u - x[0]) * dx + (v - x[1]) * dy) / square
                    if not last < t < 1 or metres((u, v), (x[0] + t * dx, x[1] + t * dy)) > 0.65:
                        break
                    last = t
                else:
                    span = [tuple(sorted(edge)) for edge in zip(path[left:right], path[left + 1:right + 1])]
                    matched[service, span[0]] = a, b, x, y, profile, span[1:]
                    proposals[a].add(x)
                    proposals[b].add(y)
    moves = {point: next(iter(options)) for point, options in proposals.items() if len(options) == 1}
    confirmed = {}
    suppressed = defaultdict(set)
    for (service, key), (start, end, x, y, profile, remainder) in matched.items():
        if moves.get(start) == x and moves.get(end) == y:
            confirmed[service, key] = x, y, profile
            suppressed[service].update(remainder)
    for feature, points in legacy:
        service = Service.from_properties(feature["properties"])
        paths = []
        for a, b in zip(points, points[1:]):
            key = tuple(sorted((a, b)))
            match = confirmed.get((service, key))
            if match:
                x, y, profile = match
            elif key in suppressed[service]:
                continue
            else:
                x, y, profile = moves.get(a, a), moves.get(b, b), ()
            if paths and paths[-1][0] == profile and paths[-1][1][-1] == x:
                paths[-1][1].append(y)
            else:
                paths.append((profile, [x, y]))
        for profile, path in paths:
            yield {**feature, "properties": {**feature["properties"], **dict(zip(PROFILE_KEYS, profile))},
                   "geometry": {"type": "LineString", "coordinates": path}}


def matched_source(data, rail, olympic, relations=None, regional=None, formations=()):
    reviewed = relation_features(data["features"], rail, relations or {}, formations)
    inputs = []
    for feature in data["features"]:
        props = feature["properties"]
        if props["line"] in reviewed or (props["line"] == "REG" and regional is not None):
            continue
        if props["line"] == "M1":
            feature = {**feature, "properties": {**props, "line": "M", "overlay_code": "M1"}}
        inputs.append(feature)
    # Direct OSM ways already carry a railway profile and keep their nodes.
    for paths in reviewed.values():
        inputs.extend(path for path in paths if "rail_usage" not in path["properties"])
    strokes, _ = prepare(inputs)
    for stroke in strokes:
        if stroke["line"] == "T7":
            stroke["props"] = {**stroke["props"], "name": "Olympic Park"}
    features = [
        {"type": "Feature", "properties": {**stroke["props"],
           "line": stroke["props"].get("overlay_code", stroke["line"]),
           **stroke.get("profile", {})},
         "geometry": {"type": "LineString", "coordinates": stroke["coords"]}}
        for stroke in match_strokes(strokes, rail)
    ]
    restore_freight_link(features, rail)
    for paths in reviewed.values():
        features.extend(path for path in paths if "rail_usage" in path["properties"])
    if regional is not None:
        features.extend(reconcile_regional_survey(regional, features))
    if "T7" in reviewed:
        return {"type": "FeatureCollection", "features": features}
    for feature in olympic:
        tags = feature["properties"]
        ref = tags.get("ref", "")
        # Both loop legs and the inner platform road form the continuous
        # balloon. The outer platform road is a second track over that section.
        if "Homebush Bay Loop" not in ref and ref != "Inner Platform Road":
            continue
        props = {"line": "T7", "group": "Sydney Trains", "name": "Olympic Park",
                 "variant": "Balloon loop", "loop": 1, **profile_dict(way_profile(tags))}
        features.append({**feature, "properties": props})
    return {"type": "FeatureCollection", "features": features}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lines", type=Path, default=ROOT / "data/lines.geojson")
    parser.add_argument("--railways", type=Path, default=ROOT / "data/osm/railways.geojson")
    parser.add_argument("--olympic", type=Path, default=ROOT / "public/olympic-loop.geojson")
    parser.add_argument("--relations", type=Path, default=ROOT / "data/visual-rail-relations.json")
    parser.add_argument("--formations", type=Path, default=ROOT / "data/visual-rail-formations.json")
    parser.add_argument("--regional-fallback", type=Path, help="reuse the comparison REG geometry when OSM coverage is regional")
    parser.add_argument("--output", type=Path, default=ROOT / "public/service-corridors.geojson")
    args = parser.parse_args()
    regional = read(args.regional_fallback)["features"] if args.regional_fallback else None
    source = matched_source(read(args.lines), read(args.railways)["features"],
                            read(args.olympic)["features"], read(args.relations), regional, read(args.formations))
    result = build(source)
    args.output.write_text(json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(result['features'])} service features to {args.output}")


if __name__ == "__main__":
    main()
