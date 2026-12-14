"""Match a route shape onto cached OpenStreetMap railway ways.

Distance only produces candidates. A candidate is kept when it is the right
kind of railway and the path can follow connected ways. A freight track beside
a passenger track is not a passenger candidate when a passenger track is also
in range, and the reverse is true for the freight lines.
"""

import math

# How far we look. Being inside this radius does not mean the route uses the track.
CANDIDATE_M = 60.0
# A different way is only joined when the shape is still this close to it.
JOIN_M = 32.0
# Stay on the current way a little further than we will jump to a new one.
STAY_M = 45.0
HEADING_LIMIT = 48.0
SIDINGS = {"yard", "siding", "spur"}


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


def freightish(tags):
    usage = (tags.get("usage") or "").lower()
    service = (tags.get("service") or "").lower()
    name = (tags.get("name") or "").lower()
    return usage == "freight" or service == "freight" or "freight" in name


def siding(tags):
    return (tags.get("service") or "").lower() in SIDINGS


class WayGrid:
    def __init__(self, features):
        self.ways = []
        self.cells = {}
        for feature in features:
            props = feature["properties"]
            coords = feature["geometry"]["coordinates"]
            if len(coords) < 2:
                continue
            way = {
                "id": props.get("id"),
                "coords": coords,
                "tags": props,
                "cum": [0.0],
            }
            for index in range(1, len(coords)):
                way["cum"].append(way["cum"][-1] + metres(coords[index - 1], coords[index]))
            way["length"] = way["cum"][-1]
            if way["length"] < 1:
                continue
            way["index"] = len(self.ways)
            self.ways.append(way)
            self._index(way)

    def _index(self, way):
        for index in range(len(way["coords"]) - 1):
            a = way["coords"][index]
            b = way["coords"][index + 1]
            span = max(metres(a, b), 1)
            steps = max(1, int(span / 80))
            for step in range(steps + 1):
                t = step / steps
                lon = a[0] + (b[0] - a[0]) * t
                lat = a[1] + (b[1] - a[1]) * t
                key = (int(lon / 0.004), int(lat / 0.004))
                bucket = self.cells.get(key)
                if bucket is None:
                    bucket = []
                    self.cells[key] = bucket
                if not bucket or bucket[-1] != (way["index"], index):
                    bucket.append((way["index"], index))

    def candidates(self, point, heading, kind):
        return self._best(self._gather(point, heading), kind)

    def _gather(self, point, heading):
        cx = int(point[0] / 0.004)
        cy = int(point[1] / 0.004)
        found = []
        seen = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for way_index, seg in self.cells.get((cx + dx, cy + dy), ()):
                    mark = (way_index, seg)
                    if mark in seen:
                        continue
                    seen.add(mark)
                    hit = self._project(point, heading, self.ways[way_index], seg)
                    if hit is not None:
                        found.append(hit)
        return found

    def raw_candidates(self, point, heading):
        found = self._gather(point, heading)
        found.sort(key=lambda item: item["dist"])
        return found[:8]

    def _best(self, found, kind):
        found = compatible(found, kind)
        best = {}
        for item in found:
            current = best.get(item["way"]["id"])
            if current is None or item["dist"] < current["dist"]:
                best[item["way"]["id"]] = item
        found = list(best.values())
        found.sort(key=lambda item: item["dist"])
        return found[:6]

    def _project(self, point, heading, way, seg):
        a = way["coords"][seg]
        b = way["coords"][seg + 1]
        span = way["cum"][seg + 1] - way["cum"][seg]
        if span < 0.4:
            return None
        seg_heading = bearing(a, b)
        if heading is not None and span >= 8 and heading_delta(heading, seg_heading) > HEADING_LIMIT:
            if heading_delta(heading, (seg_heading + 180) % 360) > HEADING_LIMIT:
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
        if dist > CANDIDATE_M:
            return None
        arc = way["cum"][seg] + span * t
        return {"dist": dist, "way": way, "arc": arc, "foot": foot}


def passenger_main(tags):
    operator = (tags.get("operator") or "").lower()
    usage = (tags.get("usage") or "").lower()
    passenger = "railcorp" in operator or "sydney trains" in operator or "nsw train" in operator
    return passenger and usage == "main" and not freightish(tags)


def compatible(found, kind):
    if kind == "passenger":
        mains = [item for item in found if not freightish(item["way"]["tags"]) and not siding(item["way"]["tags"])]
        if mains:
            return [item for item in mains if item["way"]["tags"].get("railway") == "rail"]
        return []
    if kind == "metro":
        metros = [
            item for item in found
            if item["way"]["tags"].get("railway") in ("subway", "light_rail")
        ]
        return metros or []
    if kind == "freight":
        # This is the dedicated freight overlay. A Sydney Trains or RailCorp
        # main line is left off it, because those passenger lines are already
        # drawn. Shared freight access is that passenger line, not a second
        # charcoal copy, and the operator tag is not treated as ARTC ownership.
        rail = [item for item in found if item["way"]["tags"].get("railway") in ("rail", "narrow_gauge")]
        tagged = [item for item in rail if freightish(item["way"]["tags"]) and item["dist"] <= JOIN_M]
        aligned = []
        for item in rail:
            tags = item["way"]["tags"]
            if freightish(tags) or passenger_main(tags):
                continue
            if tagged and (tags.get("usage") or "").lower() == "main":
                continue
            service = (tags.get("service") or "").lower()
            limit = 8.0 if service in SIDINGS else 18.0
            if item["dist"] <= limit:
                aligned.append(item)
        if tagged and aligned and min(item["dist"] for item in aligned) + 8 < min(item["dist"] for item in tagged):
            return aligned
        return tagged or aligned
    if kind == "light":
        return [item for item in found if item["way"]["tags"].get("railway") in ("light_rail", "tram")]
    if kind == "olympic":
        return [
            item for item in found
            if item["way"]["tags"].get("railway") == "rail" and not freightish(item["way"]["tags"])
        ]
    return found


def densify(coords, step):
    if len(coords) < 2:
        return coords
    out = [coords[0]]
    for index in range(1, len(coords)):
        start = coords[index - 1]
        end = coords[index]
        span = metres(start, end)
        pieces = max(1, int(span / step))
        for piece in range(1, pieces):
            t = piece / pieces
            out.append([start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t])
        out.append(end)
    return out


def endpoint(tags, key):
    value = tags.get(key)
    if value is None or value == "":
        return None
    return value


def shares_node(left, right):
    """True only when both ways carry a node id and one end is the same node."""
    ends = []
    for tags in (left, right):
        ends.append([endpoint(tags, "from"), endpoint(tags, "to")])
    for node in ends[0]:
        if node is not None and node in ends[1]:
            return True
    return False


def transition(previous, current):
    if previous is None or current is None:
        return 35.0
    if previous["way"]["id"] == current["way"]["id"]:
        return 0.0 if current["dist"] <= STAY_M else 400.0
    shares = shares_node(previous["way"]["tags"], current["way"]["tags"])
    # A way that shares a node is the continuation of this track. Allow the
    # same distance already used to stay on the current way, so a short
    # connecting edge is not replaced by the old shape.
    if shares and current["dist"] <= STAY_M:
        return 6.0
    return 400.0


def trace_line(coords, kind, grid):
    """Return the samples and the track chosen at each sample, including gaps."""
    samples = densify(coords, 55)
    if len(samples) < 2:
        return coords, []
    choices = []
    for index, point in enumerate(samples):
        heading = None
        if index > 0 and metres(samples[index - 1], point) >= 8:
            heading = bearing(samples[index - 1], point)
        elif index + 1 < len(samples):
            heading = bearing(point, samples[index + 1])
        options = grid.candidates(point, heading, kind)
        options.append(None)
        choices.append(options)
    prev_cost = [40.0 if item is None else item.get("cost", item["dist"]) for item in choices[0]]
    back = []
    for index in range(1, len(choices)):
        current = choices[index]
        next_cost = []
        next_back = []
        for cursor, item in enumerate(current):
            best = None
            best_from = 0
            emission = 40.0 if item is None else item.get("cost", item["dist"])
            for earlier, previous in enumerate(choices[index - 1]):
                total = prev_cost[earlier] + transition(previous, item) + emission
                if best is None or total < best:
                    best = total
                    best_from = earlier
            next_cost.append(best)
            next_back.append(best_from)
        back.append(next_back)
        prev_cost = next_cost
    cursor = min(range(len(prev_cost)), key=lambda item: prev_cost[item])
    chosen = [None] * len(choices)
    chosen[-1] = choices[-1][cursor]
    for index in range(len(choices) - 2, -1, -1):
        cursor = back[index][cursor]
        chosen[index] = choices[index][cursor]
    return samples, chosen


def match_line(coords, kind, grid):
    """Return OSM-following coordinates, or the original shape where no track qualifies."""
    samples, chosen = trace_line(coords, kind, grid)
    if len(samples) < 2:
        return coords, [], 0.0
    covered = sum(1 for item in chosen if item)
    return stitch(samples, chosen), [item["way"]["id"] for item in chosen if item], covered / len(chosen)


def point_at(way, distance):
    coords = way["coords"]
    cum = way["cum"]
    if distance <= 0:
        return coords[0]
    if distance >= way["length"]:
        return coords[-1]
    for index in range(1, len(cum)):
        if cum[index] < distance:
            continue
        span = cum[index] - cum[index - 1]
        t = 0 if span == 0 else (distance - cum[index - 1]) / span
        a = coords[index - 1]
        b = coords[index]
        return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
    return coords[-1]


def way_slice(way, start, end):
    if end < start:
        start, end = end, start
        flipped = True
    else:
        flipped = False
    coords = [point_at(way, start)]
    for index, distance in enumerate(way["cum"]):
        if start < distance < end:
            coords.append(way["coords"][index])
    coords.append(point_at(way, end))
    if flipped:
        coords.reverse()
    return coords


def stitch(samples, chosen):
    out = []

    def add(point, force=False):
        rounded = [round(point[0], 6), round(point[1], 6)]
        if force or not out or metres(out[-1], rounded) >= 2:
            if out and metres(out[-1], rounded) < 0.05:
                out[-1] = rounded
            else:
                out.append(rounded)

    index = 0
    while index < len(chosen):
        item = chosen[index]
        if item is None:
            previous = chosen[index - 1] if index else None
            following = chosen[index + 1] if index + 1 < len(chosen) else None
            # A gap between two connected ways is the railway, not the old shape.
            if previous and following and shares_node(previous["way"]["tags"], following["way"]["tags"]):
                index += 1
                continue
            add(samples[index])
            index += 1
            continue
        end = index + 1
        while end < len(chosen) and chosen[end] and chosen[end]["way"]["id"] == item["way"]["id"]:
            end += 1
        arcs = [chosen[cursor]["arc"] for cursor in range(index, end)]
        piece = way_slice(item["way"], arcs[0], arcs[-1])
        # Draw the slice in the direction the shape is travelling.
        if metres(piece[0], samples[index]) > metres(piece[-1], samples[index]):
            piece.reverse()
        for cursor, point in enumerate(piece):
            add(point, force=cursor == len(piece) - 1)
        index = end
    if len(out) < 2:
        return [[round(point[0], 5), round(point[1], 5)] for point in samples]
    return out
