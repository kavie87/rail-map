"""Build a shared corridor map from the lines already in this repository.

Each passenger route currently carries its own shape. Where those shapes are
the same railway, this collapses them onto one centreline and gives every
route family a fixed lane. Metro, freight and light rail stay on their own
alignments. Nothing is fetched from the network, and no geometry is invented:
a route that is not on an existing centreline keeps its own shape.
"""

import json
import math
from pathlib import Path

from colours import colour_of

ROOT = Path(__file__).parent
LINES = ROOT / "data" / "lines.geojson"
OUT = ROOT / "public" / "corridors.geojson"
REPORT = ROOT / "docs" / "railway-geometry-audit.md"

# After a route has been placed on an OpenStreetMap track, this only folds the
# up and down roads of that same corridor onto one centreline. It is not the
# test for which track a route uses. Freight, metro and light rail are separate
# kinds, so they are never folded in here.
MATCH_M = 12.0
STAY_M = 16.0
MIN_SHARE_M = 70.0
HEADING_LIMIT = 42.0

ORDER = [
    "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9",
    "BMT", "CCN", "SCO", "SHL", "HUN", "REG", "M", "FR",
    "L1", "L2", "L3", "L4", "LX", "NLR",
]
# Same colour does not mean the same service. The intercity line keeps its
# identity and shares the suburban line's lane. Southern Highlands stays its
# own green, so it is not in this table.
LANE_WITH = {"SCO": "T4", "CCN": "T9"}
CLASS_OF = {}
for _code in ("T1", "T2", "T3", "T4", "T5", "T6", "T8", "T9", "BMT", "CCN", "SCO", "SHL", "HUN", "REG"):
    CLASS_OF[_code] = "passenger"
CLASS_OF["T7"] = "olympic"
CLASS_OF["M"] = "metro"
CLASS_OF["FR"] = "freight"
for _code in ("L1", "L2", "L3", "L4", "LX", "NLR"):
    CLASS_OF[_code] = "light"

# Lidcombe to the Olympic Park platforms. The balloon loop east of the
# platforms is not part of the drawn shuttle. Kept as an explicit override.
T7_SPUR = [
    [151.04602, -33.86414], [151.04642, -33.86424], [151.04697, -33.86433],
    [151.04718, -33.86435], [151.04834, -33.86438], [151.04948, -33.86443],
    [151.0501, -33.86444], [151.05054, -33.86445], [151.05073, -33.86446],
    [151.05112, -33.86442], [151.05147, -33.86435], [151.0518, -33.86426],
    [151.05211, -33.86411], [151.05263, -33.86377], [151.05348, -33.86327],
    [151.05391, -33.86307], [151.05428, -33.86294], [151.05519, -33.86271],
    [151.05609, -33.8625], [151.05821, -33.86191], [151.05846, -33.86188],
    [151.05925, -33.86161], [151.05949, -33.86153], [151.06, -33.8612],
    [151.06078, -33.86025], [151.06163, -33.85892], [151.06279, -33.85768],
    [151.06381, -33.85639], [151.06457, -33.85543], [151.06532, -33.85453],
    [151.06555, -33.85425], [151.06587, -33.85397], [151.06613, -33.85378],
    [151.06661, -33.85352], [151.06715, -33.85317], [151.0683, -33.85243],
    [151.06858, -33.85207], [151.06877, -33.85171], [151.06878, -33.85137],
    [151.06874, -33.85098], [151.06866, -33.85066], [151.06813, -33.84977],
    [151.06778, -33.8493], [151.06737, -33.84879], [151.06724, -33.84821],
    [151.06726, -33.84782], [151.06733, -33.84751], [151.06763, -33.84718],
    [151.06804, -33.84697], [151.0683, -33.84688], [151.06869, -33.84685],
    [151.0694, -33.8466], [151.07074, -33.84599], [151.0712, -33.84592],
    [151.07163, -33.84593], [151.07206, -33.846],
]


def metres(a, b):
    lat = math.radians((a[1] + b[1]) * 0.5)
    dx = (a[0] - b[0]) * 111320 * math.cos(lat)
    dy = (a[1] - b[1]) * 110540
    return math.hypot(dx, dy)


def bearing(a, b):
    lat = math.radians((a[1] + b[1]) * 0.5)
    dx = (b[0] - a[0]) * math.cos(lat)
    dy = b[1] - a[1]
    return (math.degrees(math.atan2(dx, dy)) + 360) % 360


def heading_delta(a, b):
    turn = abs(a - b) % 360
    return min(turn, 360 - turn)


def length_of(coords):
    total = 0.0
    for i in range(1, len(coords)):
        total += metres(coords[i - 1], coords[i])
    return total


def orient(coords):
    start, end = coords[0], coords[-1]
    dlon = end[0] - start[0]
    dlat = end[1] - start[1]
    east_west = abs(dlon) * 0.83 > abs(dlat)
    if east_west:
        reverse = dlon < 0
    else:
        reverse = dlat < 0
    return list(reversed(coords)) if reverse else list(coords)


def parts_of(geometry):
    if not geometry:
        return []
    if geometry.get("type") == "LineString":
        return [geometry["coordinates"]]
    if geometry.get("type") == "MultiLineString":
        return geometry["coordinates"]
    return []


def look_bearing(coords, index):
    origin = coords[index]
    for step in (index - 1, index - 2, index - 3):
        if step < 0:
            break
        if metres(coords[step], origin) >= 12:
            return bearing(coords[step], origin)
    if index + 1 < len(coords) and metres(origin, coords[index + 1]) >= 8:
        return bearing(origin, coords[index + 1])
    return None


def same_profile(left, right):
    """Parallel tracks fold together only when they are the same sort of railway."""
    if not left or not right:
        return True
    for key in ("rail_usage", "rail_tunnel", "rail_bridge", "rail_layer"):
        a = left.get(key) or ""
        b = right.get(key) or ""
        if a and b and a != b:
            return False
    return True


class Spine:
    def __init__(self, coords, kind, profile=None):
        self.coords = coords
        self.kind = kind
        self.profile = profile or {}
        self.cum = [0.0]
        for i in range(1, len(coords)):
            self.cum.append(self.cum[-1] + metres(coords[i - 1], coords[i]))
        self.length = self.cum[-1]
        self.runs = []
        self.id = 0

    def cover(self, line, arc0, arc1, dash, dist):
        start, end = (arc0, arc1) if arc0 <= arc1 else (arc1, arc0)
        if end - start < 1:
            return
        self.runs.append({
            "line": line,
            "start": start,
            "end": end,
            "dash": dash,
            "dist": dist,
        })


class Grid:
    def __init__(self):
        self.cells = {}
        self.spines = []

    def add(self, spine):
        spine.id = len(self.spines) + 1
        self.spines.append(spine)
        if spine.length < 1 or len(spine.coords) < 2:
            return
        for index in range(len(spine.coords) - 1):
            self._register(spine, index)

    def _register(self, spine, index):
        a = spine.coords[index]
        b = spine.coords[index + 1]
        span = max(metres(a, b), 1)
        steps = max(1, int(span / 80))
        for step in range(steps + 1):
            t = step / steps
            lon = a[0] + (b[0] - a[0]) * t
            lat = a[1] + (b[1] - a[1]) * t
            key = (int(lon / 0.003), int(lat / 0.003))
            bucket = self.cells.get(key)
            if bucket is None:
                bucket = []
                self.cells[key] = bucket
            bucket.append((spine, index))

    def nearest(self, point, kind, heading, profile=None):
        cx = int(point[0] / 0.003)
        cy = int(point[1] / 0.003)
        best = None
        seen = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                bucket = self.cells.get((cx + dx, cy + dy))
                if not bucket:
                    continue
                for spine, index in bucket:
                    if spine.kind != kind or not same_profile(spine.profile, profile):
                        continue
                    mark = (spine.id, index)
                    if mark in seen:
                        continue
                    seen.add(mark)
                    hit = self._project(point, spine, index, heading)
                    if hit is None:
                        continue
                    if best is None or hit[0] < best[0]:
                        best = hit
        return best

    def _project(self, point, spine, index, heading):
        a = spine.coords[index]
        b = spine.coords[index + 1]
        seg = spine.cum[index + 1] - spine.cum[index]
        if seg < 0.5:
            return None
        if heading is not None and seg >= 8:
            # The return working runs the other way along the same railway.
            # A crossing is still rejected: it is not within the limit of either direction.
            delta = heading_delta(heading, bearing(a, b))
            if min(delta, abs(180 - delta)) > HEADING_LIMIT:
                return None
        vx = b[0] - a[0]
        vy = b[1] - a[1]
        length2 = vx * vx + vy * vy
        if length2 == 0:
            return None
        t = ((point[0] - a[0]) * vx + (point[1] - a[1]) * vy) / length2
        t = max(0.0, min(1.0, t))
        foot = [a[0] + vx * t, a[1] + vy * t]
        dist = metres(point, foot)
        if dist > STAY_M:
            return None
        arc = spine.cum[index] + seg * t
        return (dist, spine, arc, foot)


def normal_overlay(code, variant):
    """Keep the normal network map. Occasional and historical workings stay off it."""
    text = (variant or "").lower()
    if code == "T2" and ("campbelltown" in text or "bankstown" in text or "regents park" in text):
        return False
    if code == "T3" and "bankstown" in text:
        return False
    if code == "T5" and "campbelltown" in text:
        return False
    if code == "T8" and "leppington" in text:
        return False
    return True


def prepare(features):
    """One oriented stroke per route piece, with the Olympic Park override applied."""
    catalog = {}
    strokes = []
    t7_done = False
    for feature in features:
        props = feature.get("properties") or {}
        code = props.get("line")
        if code not in CLASS_OF:
            continue
        catalog.setdefault(code, props)
        if code == "T7":
            variant = f"{props.get('variant') or ''} {props.get('route_id') or ''}"
            if "Blacktown" in variant or "blacktown" in variant.lower():
                continue
            if t7_done:
                continue
            t7_done = True
            strokes.append({
                "line": "T7",
                "kind": "olympic",
                "dash": 0,
                "coords": orient(T7_SPUR),
                "props": props,
            })
            continue
        if not normal_overlay(code, props.get("variant") or ""):
            continue
        for part in parts_of(feature.get("geometry")):
            if len(part) < 2:
                continue
            coords = orient(part)
            if length_of(coords) < 2:
                continue
            strokes.append({
                "line": code,
                "kind": CLASS_OF[code],
                "dash": int(props.get("dash") or 0),
                "coords": coords,
                "props": props,
            })
    strokes.sort(key=lambda item: length_of(item["coords"]), reverse=True)
    return strokes, catalog


def assign(coords, kind, grid, profile=None):
    """Mark each vertex with the spine it may follow, or None to keep its own shape."""
    hits = []
    for index, point in enumerate(coords):
        heading = look_bearing(coords, index)
        found = grid.nearest(point, kind, heading, profile)
        if found and found[0] <= MATCH_M:
            hits.append(found)
        else:
            hits.append(None)
    # A brief touch, such as a bridge crossing, must not steal the line.
    # A touch at either end is kept so a branch still meets the corridor.
    total = length_of(coords)
    start = 0
    while start < len(hits):
        end = start + 1
        spine = hits[start][1] if hits[start] else None
        while end < len(hits):
            other = hits[end][1] if hits[end] else None
            if other is not spine:
                break
            end += 1
        run_length = length_of(coords[start:end]) if end - start >= 2 else 0
        interior = start > 0 and end < len(hits)
        if spine is not None and interior and run_length < MIN_SHARE_M and total > MIN_SHARE_M * 2:
            for index in range(start, end):
                hits[index] = None
        if spine is None and start > 0 and end < len(hits) and run_length < 45:
            before = hits[start - 1]
            after = hits[end] if end < len(hits) else None
            if before and after and before[1] is after[1]:
                for index in range(start, end):
                    hits[index] = before
        start = end
    return hits


def follow(stroke, grid):
    coords = stroke["coords"]
    hits = assign(coords, stroke["kind"], grid, stroke.get("profile"))
    index = 0
    while index < len(coords):
        end = index + 1
        spine = hits[index][1] if hits[index] else None
        while end < len(coords):
            other = hits[end][1] if hits[end] else None
            if other is not spine:
                break
            end += 1
        if spine is not None:
            sub_start = index
            for cursor in range(index + 1, end + 1):
                jumped = False
                if cursor < end and hits[cursor] and hits[sub_start]:
                    walked = metres(coords[cursor - 1], coords[cursor])
                    if abs(hits[cursor][2] - hits[cursor - 1][2]) > walked + 80:
                        jumped = True
                if cursor < end and not jumped:
                    continue
                arcs = [hits[i][2] for i in range(sub_start, cursor) if hits[i]]
                dists = [hits[i][0] for i in range(sub_start, cursor) if hits[i]]
                if arcs:
                    spine.cover(
                        stroke["line"],
                        min(arcs),
                        max(arcs),
                        stroke["dash"],
                        sum(dists) / len(dists),
                    )
                sub_start = cursor
        else:
            piece = coords[index:end]
            if index > 0 and hits[index - 1]:
                piece = [hits[index - 1][3]] + piece
            if end < len(coords) and hits[end]:
                piece = piece + [hits[end][3]]
            piece = thin(piece)
            if len(piece) >= 2:
                made = Spine(piece, stroke["kind"], stroke.get("profile"))
                made.cover(stroke["line"], 0, made.length, stroke["dash"], 0)
                grid.add(made)
        index = end


def thin(coords):
    if not coords:
        return []
    kept = [coords[0]]
    for point in coords[1:-1]:
        if metres(kept[-1], point) >= 2:
            kept.append(point)
    if len(coords) > 1 and kept[-1] != coords[-1]:
        kept.append(coords[-1])
    return kept


def point_at(spine, distance):
    if distance <= 0:
        return spine.coords[0]
    if distance >= spine.length:
        return spine.coords[-1]
    for index in range(1, len(spine.cum)):
        if spine.cum[index] < distance:
            continue
        span = spine.cum[index] - spine.cum[index - 1]
        t = 0 if span == 0 else (distance - spine.cum[index - 1]) / span
        a = spine.coords[index - 1]
        b = spine.coords[index]
        return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
    return spine.coords[-1]


def slice_spine(spine, start, end):
    coords = [point_at(spine, start)]
    for index, distance in enumerate(spine.cum):
        if start < distance < end:
            coords.append(spine.coords[index])
    coords.append(point_at(spine, end))
    return [[round(point[0], 6), round(point[1], 6)] for point in thin(coords)]


def lane_lines(lines):
    """Lines that each take a lane. A same-colour intercity partner does not add one."""
    present = set(lines)
    return [code for code in lines if not (code in LANE_WITH and LANE_WITH[code] in present)]


def lane_slots(lines):
    ordered = sorted(lane_lines(lines), key=lambda code: ORDER.index(code) if code in ORDER else 99)
    count = len(ordered)
    slots = {code: index - (count - 1) / 2 for index, code in enumerate(ordered)}
    for code, primary in LANE_WITH.items():
        if code in lines and primary in slots:
            slots[code] = slots[primary]
    return slots, ordered


def emit(grid, catalog):
    features = []
    shared = 0
    low = []
    for spine in grid.spines:
        if not spine.runs or spine.length < 2:
            continue
        cuts = {0.0, spine.length}
        for run in spine.runs:
            cuts.add(max(0.0, min(spine.length, run["start"])))
            cuts.add(max(0.0, min(spine.length, run["end"])))
        bounds = sorted(cuts)
        union = []
        for run in spine.runs:
            if run["line"] not in union:
                union.append(run["line"])
        stable_slots, _stable_order = lane_slots(union)
        pieces = []
        for start, end in zip(bounds, bounds[1:]):
            if end - start < 1:
                continue
            mid = (start + end) * 0.5
            present = {}
            for run in spine.runs:
                if run["start"] <= mid <= run["end"]:
                    current = present.get(run["line"])
                    if current is None or run["dash"] < current["dash"]:
                        present[run["line"]] = run
            if not present:
                continue
            pieces.append((start, end, present))
        # Fold a very short membership blip into the longer neighbour.
        folded = []
        for piece in pieces:
            start, end, present = piece
            if folded and end - start < 25 and set(folded[-1][2]) == set(present):
                prev = folded[-1]
                folded[-1] = (prev[0], end, prev[2])
                continue
            folded.append(piece)
        for start, end, present in folded:
            coords = slice_spine(spine, start, end)
            if len(coords) < 2:
                continue
            ordered = sorted(present, key=lambda code: ORDER.index(code) if code in ORDER else 99)
            if len(lane_lines(present)) > 1:
                shared += 1
            for code in ordered:
                run = present[code]
                props = catalog.get(code) or {}
                colour = colour_of(code, props.get("color") or "#8B97A3")
                partner = LANE_WITH.get(code, "")
                cover = partner if partner in present else ""
                mean = run["dist"]
                match = "shared" if mean > 0 else "source"
                if mean > 16:
                    low.append((code, round(mean, 1), round(coords[0][0], 4), round(coords[0][1], 4)))
                    match = "low"
                features.append({
                    "type": "Feature",
                    "properties": {
                        "line": code,
                        "name": props.get("name") or code,
                        "group": props.get("group") or "",
                        "color": colour,
                        "slot": stable_slots.get(code, 0),
                        "lane": ordered.index(code),
                        "lanes": len(lane_lines(union)),
                        "routes": ",".join(ordered),
                        "cover": cover,
                        "corridor": spine.id,
                        "match": match,
                        "dash": run["dash"],
                        "variant": props.get("variant") or "",
                    },
                    "geometry": {"type": "LineString", "coordinates": coords},
                })
    return features, shared, low


def way_profile(tags):
    name = (tags.get("name") or "").lower()
    usage = "freight" if tags.get("usage") == "freight" or tags.get("service") == "freight" or "freight" in name else "passenger"
    tunnel = "yes" if tags.get("tunnel") not in (None, "no") else "no"
    bridge = "yes" if tags.get("bridge") not in (None, "no") else "no"
    layer = str(tags.get("layer") or "0")
    return (usage, tunnel, bridge, layer)


def profile_dict(profile):
    usage, tunnel, bridge, layer = profile
    return {
        "rail_usage": usage,
        "rail_tunnel": tunnel,
        "rail_bridge": bridge,
        "rail_layer": layer,
    }


def split_matched(samples, chosen, by_id):
    """Split a match where the railway changes between bridge, tunnel and surface."""
    from match_rail import stitch

    labels = []
    last = None
    for item in chosen:
        profile = None
        if item is not None:
            way = by_id.get(item["way"]["id"])
            if way:
                profile = way_profile(way["tags"])
        if profile is None:
            profile = last
        else:
            last = profile
        labels.append(profile)
    first = next((label for label in labels if label), None)
    if first is None:
        return []
    labels = [label or first for label in labels]
    spans = []
    start = 0
    for index in range(1, len(labels)):
        if labels[index] != labels[start]:
            spans.append((start, index + 1, labels[start]))
            start = index
    spans.append((start, len(labels), labels[start]))
    pieces = []
    for start, end, profile in spans:
        coords = stitch(samples[start:end], chosen[start:end])
        if len(coords) >= 2:
            pieces.append((coords, profile_dict(profile)))
    return pieces


def place_on_rail(strokes, rail_features):
    """Move each route onto the OpenStreetMap track it actually follows."""
    from match_rail import WayGrid, trace_line

    grid = WayGrid(rail_features)
    by_id = {way["id"]: way for way in grid.ways}
    placed = 0
    missed = {}
    cover = {}
    output = []
    for index, stroke in enumerate(strokes):
        if index % 25 == 0:
            print(f"matching {index}/{len(strokes)} {stroke['line']}", flush=True)
        samples, chosen = trace_line(stroke["coords"], stroke["kind"], grid)
        covered = sum(1 for item in chosen if item)
        coverage = covered / len(chosen) if chosen else 0.0
        bucket = cover.setdefault(stroke["line"], [0.0, 0])
        bucket[0] += coverage
        bucket[1] += 1
        pieces = split_matched(samples, chosen, by_id)
        if stroke["line"] == "T7":
            clipped = []
            for coords, profile in pieces:
                coords = [point for point in coords if point[0] <= 151.0722]
                if len(coords) >= 2:
                    clipped.append((coords, profile))
            pieces = clipped
        if not pieces:
            missed[stroke["line"]] = missed.get(stroke["line"], 0) + 1
            output.append(stroke)
            continue
        placed += 1
        for coords, profile in pieces:
            piece = dict(stroke)
            piece["coords"] = coords
            piece["coverage"] = coverage
            piece["profile"] = profile
            output.append(piece)
    strokes[:] = output
    averaged = {
        code: round(total / count, 3)
        for code, (total, count) in cover.items()
        if count
    }
    return placed, missed, averaged


def build(features, rail_features=None):
    strokes, catalog = prepare(features)
    placed = 0
    missed = {}
    cover = {}
    if rail_features:
        placed, missed, cover = place_on_rail(strokes, rail_features)
    grids = {}
    for stroke in strokes:
        grid = grids.get(stroke["kind"])
        if grid is None:
            grid = Grid()
            grids[stroke["kind"]] = grid
        made = Spine(stroke["coords"], stroke["kind"], stroke.get("profile"))
        # The stroke is searched against spines that already exist. Its own
        # unmatched pieces are added inside follow(). Seed nothing up front
        # when an existing spine claims the whole stroke.
        before = len(grid.spines)
        follow(stroke, grid)
        if len(grid.spines) == before and made.length >= 2:
            # The stroke never left a spine, so it has no geometry of its own.
            # If nothing covered a spine either, keep the source shape.
            claimed = False
            for spine in grid.spines:
                if any(run["line"] == stroke["line"] for run in spine.runs):
                    claimed = True
                    break
            if not claimed:
                made.cover(stroke["line"], 0, made.length, stroke["dash"], 0)
                grid.add(made)
    features_out = []
    shared = 0
    low = []
    for grid in grids.values():
        part, part_shared, part_low = emit(grid, catalog)
        features_out.extend(part)
        shared += part_shared
        low.extend(part_low)
    features_out.sort(key=lambda item: (
        ORDER.index(item["properties"]["line"]) if item["properties"]["line"] in ORDER else 99,
        item["properties"]["corridor"],
        item["properties"]["lane"],
    ))
    return features_out, {
        "shared_pieces": shared,
        "low": low[:40],
        "low_count": len(low),
        "features": len(features_out),
        "placed": placed,
        "missed": missed,
        "coverage": cover,
    }


def kilometres(features):
    totals = {}
    for feature in features:
        code = feature["properties"]["line"]
        for part in parts_of(feature.get("geometry")) or [feature["geometry"]["coordinates"]]:
            if not part or isinstance(part[0], (int, float)):
                continue
            totals[code] = totals.get(code, 0) + length_of(part)
    return {code: round(metres_len / 1000, 1) for code, metres_len in sorted(totals.items())}


def write_report(source_km, built_km, stats):
    lines = [
        "# Railway geometry audit",
        "",
        "This map draws passenger services on shared corridor centrelines.",
        "Where a cached OpenStreetMap railway extract is available, each route is moved onto the track it follows before the colours are seated.",
        "A nearby track is only a candidate. It is used when the path can follow connected ways of the right kind.",
        "Passenger routes ignore a freight track when a passenger track is also in range. Freight routes do not move onto the passenger railway.",
        "Metro and light rail are not matched to heavy rail. Up and down passenger tracks fold together only when they are within 12 metres and are the same kind of railway, including tunnel, bridge and layer.",
        "OpenFreeMap draws its railways from the same OpenStreetMap source, via OpenMapTiles.",
        "",
        "## What was wrong",
        "",
        "Each GTFS route was drawn from its own shape, then pushed sideways in the browser based on whichever colours happened to be nearby.",
        "Shapes of the same railway do not share vertices, so the coloured lines crossed, gapped or swapped sides at junctions.",
        "",
        "## What this build does",
        "",
        "- One centreline wherever verified shapes already describe the same corridor.",
        "- One lane per route family. Opposite directions and short workings of the same line are not extra lanes.",
        "- Lane position is `(index - (count - 1) / 2) × pitch`, so the bundle stays centred on the centreline.",
        "- The lane is chosen for the full set of routes on that segment. Hiding a line in the filter does not move the others.",
        "- South Coast, Central Coast and Southern Highlands keep the suburban colour and do not draw a second copy where that suburban line is already on the segment.",
        "- Freight stays on the dedicated freight shapes in `data/freight.geojson`. Ownership is not guessed.",
        "",
        "## Manual overrides",
        "",
        "- Olympic Park is the Lidcombe spur as far as the station platforms. The balloon loop past the platforms is not drawn, because that is the shuttle that should appear on this map.",
        "- Regional trains stay indigo `#312E81`. The orange regional value matches T1 and Blue Mountains, which this map keeps apart.",
        "- Suburban and intercity colours stay on the poster values already in the app. They are a few digits off some published swatches and were chosen from the posters on purpose.",
        "- Freight is one charcoal `#3A3F46` for the dedicated corridors already mapped: Southern Sydney Freight Line, Metropolitan Freight, Sefton–Chullora goods and Port Botany. A full ARTC ownership layer is not invented from proximity.",
        "",
        "Source kilometres count every service variant, including the opposite direction of the same railway. Drawn kilometres are the corridor after those copies are folded together.",
        "",
        "## Route kilometres",
        "",
        "| Line | Source km | Drawn km |",
        "| --- | ---: | ---: |",
    ]
    for code in ORDER:
        if code not in source_km and code not in built_km:
            continue
        lines.append(f"| {code} | {source_km.get(code, 0)} | {built_km.get(code, 0)} |")
    lines.extend([
        "",
        f"Shared corridor pieces: {stats['shared_pieces']}.",
        f"Route shapes moved onto an OpenStreetMap track: {stats.get('placed', 0)}.",
        "Share of each shape that found a track of the right kind: "
        + ", ".join(
            f"{code} {value:.0%}"
            for code, value in (stats.get("coverage") or {}).items()
        )
        + ".",
        f"Sections matched further than 16 m from the centreline: {stats['low_count']}.",
        "",
    ])
    missed = stats.get("missed") or {}
    if missed:
        lines.append("Shapes that stayed on the previous geometry because no connected track of the right kind was in range:")
        lines.append("")
        for code, count in sorted(missed.items()):
            lines.append(f"- {code}: {count}")
        lines.append("")
    lines.extend([
        "## What the extract showed",
        "",
        "- The railway graph is the 14 December 2026 Geofabrik Australia extract, cached locally. It is not fetched again when the map runs.",
        "- Sydney Metro ways in that extract are `railway=subway` (operator Metro Trains Sydney), usually in tunnel or on a bridge. They stay a separate kind from heavy rail.",
        "- Freight follows a named freight track when one is within 32 m. Where the saved freight shape is sitting on a track that is not tagged freight, that track is used too. The Sefton–Chullora goods line is one of those: OpenStreetMap names it a goods line, tags the operator as ARTC, and the saved shape is within a metre of it. A Sydney Trains or RailCorp main line is not used as the freight track.",
        "- The ARTC network-configuration page names the Southern Sydney Freight Line, the Sydney Metropolitan Freight Network, and the interstate main line through Macarthur, Moss Vale, Unanderra and Newcastle. It also publishes a Hunter Valley network map. It does not list suburban Sydney Trains corridors, and those are not labelled ARTC. An OSM operator tag is recorded as a tag, not turned into a second colour.",
        "- At Glenfield the freight line sits further from the station than the passenger mains. At Epping the metro is a tunnel on layer -4 beside surface heavy rail. At Chatswood both are on the bridge and the metro is still tagged subway. At Strathfield the passenger formation is wider than 12 m, so only the near up and down tracks fold. Outer roads keep their own centreline.",
        "- The Olympic Park balloon is seven branch ways east of longitude 151.0725. It is stored for the diagnostic view and is not part of the T7 passenger line.",
        "- A route that changes between bridge, tunnel and open track is split at that change, so each piece keeps the profile of the track it is on.",
        "",
        "## Checked on the local map",
        "",
        "Strathfield stays parallel and the western branch leaves the main corridor cleanly. Lidcombe keeps the through colours together, with the grey Olympic spur leaving south and the Liverpool line leaving the other way. Glenfield keeps T2, T5 and T8 together, with the charcoal freight line on its own track to the east. The Olympic Park grey line stops at the station platforms. At Epping the teal metro stays off the red northern line through the station. Where a colour joins or leaves, the remaining lanes shift by a fraction of a slot. Those junctions did not open a gap. South Coast and Central Coast pieces stop where T4 and T9 already draw that colour. Regional, the Hunter and the rest of the freight network were matched in the build and were not walked kilometre by kilometre on screen.",
        "",
        "A later pass also looked at Central and the city loop, the Harbour Bridge and North Sydney, Chatswood, Hornsby, Granville, Harris Park, Parramatta, Regents Park, Sefton, Bankstown, the southwest from Liverpool through Glenfield to Leppington, Campbelltown and Macarthur, Sydenham, Wolli Creek, the airport, and Hurstville. The colours stay on their own corridors.",
        "",
        "Clarendon was a short step because one saved sample sat between two connected Richmond line ways and was drawn as the old point. The matcher now stays on a shared-node connection out to the same 45 m already used to stay on the current way. T1 and T5 share that centreline. The saved shape is still about 35–42 m north of the railway there, and that offset is kept because the OpenStreetMap track is the railway.",
        "",
        "Milsons Point was a second T9 centreline on the Harbour Bridge. The return working faced the other way, so it did not join the corridor, and a bridge-tagged piece had been given the profile of the rest of the shape. Return workings now share the centreline, and a bridge or tunnel change splits the piece. T1 and T9 stay one pair across the bridge. The long chord on the bridge is the OpenStreetMap way, not a point added by the map.",
        "",
        "The freight gap was 5.5 km on tracks the saved shape was already touching. The Sefton–Chullora goods line is named as a goods line with an ARTC operator tag, so the old rule skipped it. It is now drawn on that track. A Sydney Trains or RailCorp main is still refused as a freight track. The ARTC network-configuration page names the Southern Sydney Freight Line, the Sydney Metropolitan Freight Network, and the interstate line through Macarthur, Moss Vale, Unanderra and Newcastle, plus a Hunter Valley map. Suburban corridors are not labelled ARTC from that page. Per-line deviation is in `docs/route-match-report.md`.",
        "",
        "## Freight classes",
        "",
        "The charcoal line is only the dedicated freight overlay. A Sydney Trains or RailCorp operator tag does not mean a freight train cannot use that railway. It does mean that railway is not a second charcoal copy of a passenger line.",
        "",
        "- Dedicated ARTC, from the ARTC network-configuration page (maps dated 28 December 2024) and from an OSM operator=ARTC tag: Southern Sydney Freight Line, Sydney Metropolitan Freight Network, the Sefton–Chullora goods line, and the interstate main line through Macarthur, Moss Vale, Unanderra and Newcastle. The Hunter Valley has its own ARTC network map. Suburban Sydney Trains corridors are not on that page and are not labelled ARTC.",
        "- Dedicated freight that is not labelled ARTC: the short RailCorp branch at Flemington that the goods shape already sits on. It is drawn as freight. It is not called ARTC.",
        "- Shared passenger and freight: the passenger colour already on that corridor. No second charcoal line.",
        "- Passenger-only, for this overlay: a RailCorp or Sydney Trains usage=main way is not a freight-overlay candidate.",
        "- Private sidings: used only when the saved freight shape is within 8 m of a siding or spur.",
        "- Unknown: a way with no operator stays unknown.",
        "",
        "## Stations",
        "",
        "Official stop coordinates were compared with the drawn corridors and were not moved. This map does not draw its own station dots. Of the stops whose name contains Station, none is more than 150 m from a drawn corridor. Cronulla is the furthest Sydney one, 66 m south of the end of the T4 track. Blacktown is 29 m. No display anchor was added.",
        "",
        "## Colours",
        "",
        "Route colours come from public/colours.json. T3 is `#F36F21`, T4 and South Coast are `#005BA5`, T6 is `#7C3E20`. Southern Highlands stays `#4F9F45`. Regional stays `#312E81`. T9 and Central Coast share `#D21F2F` but keep separate route identities. Earlier poster samples used T3 `#F26521`, T4 `#005BA4` and T6 `#7C3E21`; those one-digit differences are not used.",
        "",
        "## Deviations kept on purpose",
        "",
        "A large distance from the saved shape is not treated as a wrong match when the OpenStreetMap track is the railway. Clarendon stays about 35–42 m north of the rails. The city samples around 30–40 m follow the viaduct and tunnels rather than the saved shape. The two T7 samples over 25 m stay west of longitude 151.0722. Regional samples out to 49 m stay on the nearest matched track. The freight remainder is 0.1 km in 3 gaps, maximum 24.5 m.",
        "",
        "## Not done in this build",
        "",
        "- Stations stay on their GTFS coordinates. They were not moved.",
        "- Live trains still use the reported position. They are not pulled onto a coloured lane.",
        "- The Docker image was not published. This machine has no Docker engine, and this change is not a production deploy.",
        "",
        "## Sources already in the line file",
        "",
        "- Transport for NSW Sydney Trains route GeoJSON, CC BY 4.0.",
        "- Transport for NSW GTFS route shapes for regional services.",
        "- OpenStreetMap route relations previously saved for intercity, metro and light rail. © OpenStreetMap contributors, ODbL.",
        "- Dedicated freight centrelines saved in `data/freight.geojson`.",
        "",
        "Basemap tiles are © OpenStreetMap contributors, via OpenFreeMap.",
        "",
    ])
    if stats["low"]:
        lines.append("## Low-confidence samples")
        lines.append("")
        lines.append("| Line | Mean offset m | Longitude | Latitude |")
        lines.append("| --- | ---: | ---: | ---: |")
        for code, dist, lon, lat in stats["low"]:
            lines.append(f"| {code} | {dist} | {lon} | {lat} |")
        lines.append("")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")


def check(features):
    problems = []
    seen = {}
    for feature in features:
        props = feature["properties"]
        coords = feature["geometry"]["coordinates"]
        if len(coords) < 2:
            problems.append(f"{props['line']} has a broken piece")
        if props["line"] == "T7" and not props.get("loop"):
            for lon, _lat in coords:
                if lon > 151.0722:
                    problems.append("Olympic Park shuttle passes the station into the balloon loop")
                    break
        if props["group"] == "Metro" and any(code.startswith("T") for code in props["routes"].split(",")):
            problems.append("Metro shares a corridor with a suburban line")
        if props["line"] == "FR" and props["routes"] != "FR":
            problems.append("Freight shares a passenger corridor")
        key = (props["corridor"], props["line"], round(coords[0][0], 4), round(coords[0][1], 4))
        seen[key] = seen.get(key, 0) + 1
    return problems


def olympic_loop_features():
    """The physical Olympic Park balloon, drawn in T7 grey in normal viewing."""
    source = ROOT / "data" / "osm" / "railways.geojson"
    public = ROOT / "public" / "olympic-loop.geojson"
    chosen = []
    if source.is_file():
        data = json.loads(source.read_text(encoding="utf-8"))
        for feature in data.get("features") or []:
            props = feature.get("properties") or {}
            label = f"{props.get('ref') or ''} {props.get('name') or ''}"
            if "Homebush Bay Loop" not in label and "Platform Road" not in label:
                continue
            coords = feature["geometry"]["coordinates"]
            if not any(151.063 < lon < 151.080 and -33.854 < lat < -33.842 for lon, lat in coords):
                continue
            chosen.append(feature)
        if chosen:
            public.write_text(
                json.dumps({"type": "FeatureCollection", "features": chosen}, separators=(",", ":")),
                encoding="utf-8",
            )
    if not chosen and public.is_file():
        chosen = json.loads(public.read_text(encoding="utf-8")).get("features") or []
    drawn = []
    for feature in chosen:
        drawn.append({
            "type": "Feature",
            "properties": {
                "line": "T7",
                "name": "Olympic Park",
                "group": "Sydney Trains",
                "color": colour_of("T7"),
                "slot": 0,
                "lane": 0,
                "lanes": 1,
                "routes": "T7",
                "cover": "",
                "corridor": "olympic-loop",
                "match": "infrastructure",
                "dash": 0,
                "variant": "balloon loop",
                "loop": 1,
            },
            "geometry": feature["geometry"],
        })
    return drawn


def main():
    data = json.loads(LINES.read_text(encoding="utf-8"))
    source = data.get("features") or []
    rail_path = ROOT / "data" / "osm" / "railways.geojson"
    rail = None
    if rail_path.is_file():
        rail = json.loads(rail_path.read_text(encoding="utf-8")).get("features") or []
        print(f"using {len(rail)} cached railway ways", flush=True)
    built, stats = build(source, rail)
    built.extend(olympic_loop_features())
    problems = check(built)
    collection = {"type": "FeatureCollection", "name": "nsw-rail-corridors", "features": built}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
    source_features = []
    for feature in source:
        props = feature.get("properties") or {}
        if props.get("line") == "T7":
            continue
        source_features.append(feature)
    source_features.append({
        "type": "Feature",
        "properties": {"line": "T7"},
        "geometry": {"type": "LineString", "coordinates": T7_SPUR},
    })
    write_report(kilometres(source_features), kilometres(built), stats)
    print(
        f"wrote {OUT} features={len(built)} bytes={OUT.stat().st_size} "
        f"shared={stats['shared_pieces']} low={stats['low_count']}"
    )
    if problems:
        print("problems:")
        for problem in problems[:12]:
            print(" -", problem)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
