import json
import math
import random
import unittest
from pathlib import Path

from build_service_corridors import Service, apply_formation, build, consolidate_display_colours, matched_source
from colours import COLOURS
from match_rail import compatible
from server import LINES_PATH, decode_feed, decode_trips, gtfs_realtime_pb2

ROOT = Path(__file__).resolve().parents[1]


def rail(code, coords, **properties):
    return {"type": "Feature",
            "properties": {"line": code, "route_id": f"{code}-route", **properties},
            "geometry": {"type": "LineString", "coordinates": coords}}


def collection(*features):
    return {"type": "FeatureCollection", "features": list(features)}


def overlay(*features):
    return build(collection(*features))["features"]


def point(x, y=0):
    return [151 + x / 100000, -34 + y / 100000]


class ServiceOverlayTests(unittest.TestCase):
    def test_stanmore_and_inner_west_have_one_red_stroke_with_both_services(self):
        data = json.loads((ROOT / "public/service-corridors.geojson").read_bytes())
        for longitude, latitude in ((151.1642, -33.8943), (151.15, -33.8931),
                                    (151.125, -33.8873), (151.104, -33.877)):
            with self.subTest(longitude=longitude):
                hits = []
                for feature in data["features"]:
                    props = feature["properties"]
                    if props["color"] != "#D21F2F":
                        continue
                    coords = feature["geometry"]["coordinates"]
                    for (x, y), (xx, yy) in zip(coords, coords[1:]):
                        if min(x, xx) <= longitude < max(x, xx):
                            crossing = y + (longitude - x) * (yy - y) / (xx - x)
                            if abs(crossing - latitude) < 0.001:
                                hits.append(props)
                shared, = hits
                self.assertEqual(set(shared["service_ids"]), {"T9", "CCN"})
                self.assertEqual(set(shared["route_ids"]), {"osm-9697191", "osm-8014084"})

    def test_final_colour_fold_works_independently_of_companion_colours(self):
        a, b, c, d = map(tuple, (point(0), point(240), point(120), point(120, 4)))
        profile = ("passenger", "no", "no", "0")
        red = Service("T9", "north", "", "Northern", "", 0)
        coast = Service("CCN", "central", "", "Central Coast", "", 0)
        gold = Service("T1", "west", "", "Western", "", 0)
        west, east = map(tuple, (point(-50), point(290)))
        approaches = {(west, a): {profile: {red, coast}}, (b, east): {profile: {red, coast}}}
        graph = {(a, c): {profile: {red, gold}}, (c, b): {profile: {red}},
                 (a, d): {profile: {coast}}, (d, b): {profile: {coast}}, **approaches}
        folded = consolidate_display_colours(graph)
        self.assertEqual(folded, {(a, c): {profile: {red, coast, gold}}, (c, b): {profile: {red, coast}},
                                  **approaches})

    def test_regents_park_dedicated_freight_follows_surveyed_connection(self):
        data = json.loads((ROOT / "public/service-corridors.geojson").read_bytes())
        graph = {}
        for feature in data["features"]:
            if feature["properties"]["line"] != "FR":
                continue
            points = list(map(tuple, feature["geometry"]["coordinates"]))
            for a, b in zip(points, points[1:]):
                graph.setdefault(a, set()).add(b)
                graph.setdefault(b, set()).add(a)
        anchors = [(151.015806, -33.88593), (151.023296, -33.888793),
                   (151.035827, -33.88644), (151.036653, -33.886008)]
        seen, pending = set(), [anchors[0]]
        while pending:
            point = pending.pop()
            if point not in seen:
                seen.add(point)
                pending.extend(graph[point] - seen)
        self.assertTrue(set(anchors) <= seen)
        self.assertNotIn((151.022875, -33.888654), graph)

    def test_exact_and_reversed_geometry_preserve_route_ids(self):
        path = [point(0), point(100), point(200)]
        result, = overlay(rail("T4", path), rail("T4", path),
                          rail("SCO", path[::-1]), rail("T4", path, route_id="return"))
        self.assertEqual(result["properties"]["service_ids"], ["T4", "SCO"])
        self.assertEqual(result["properties"]["route_ids"], ["SCO-route", "T4-route", "return"])
        self.assertEqual(result["properties"]["color"], "#005BA5")

    def test_partial_overlap_and_real_branch(self):
        a, b, c, d = (point(i) for i in (0, 100, 200, 300))
        e = point(305, 12)
        result = overlay(rail("T9", [a, b, c, d]), rail("CCN", [b, c, e]))
        shared, = [f for f in result if len(f["properties"]["service_ids"]) == 2]
        self.assertEqual(shared["geometry"]["coordinates"], tuple(map(tuple, [b, c])))
        self.assertTrue(any(tuple(e) in f["geometry"]["coordinates"] for f in result))
        self.assertTrue(any(tuple(d) in f["geometry"]["coordinates"] for f in result))

    def test_partial_overlap_with_an_extra_vertex(self):
        a, b, c, d = (point(i) for i in (0, 100, 200, 300))
        result = overlay(rail("T4", [a, c, d]), rail("SCO", [b, c]))
        shared, = [f for f in result if len(f["properties"]["service_ids"]) == 2]
        self.assertEqual(shared["geometry"]["coordinates"], (tuple(b), tuple(c)))

    def test_curated_formation_needs_two_shared_connected_anchors(self):
        ways = {key: {"properties": {"from": a, "to": b}}
                for key, a, b in ((1, 10, 20), (2, 20, 30), (3, 20, 30), (4, 30, 40))}
        variants = {"source": {"ways": [1, 2, 4]}, "canonical": {"ways": [1, 3, 4]}}
        rule = {"name": "one corridor", "source": "source", "alignment": "canonical",
                "first_way": 1, "last_way": 4}
        apply_formation(variants, ways, rule)
        self.assertEqual(variants["source"]["ways"], [1, 3, 4])
        ways[3]["properties"]["from"] = 50
        with self.assertRaisesRegex(ValueError, "no longer connected"):
            apply_formation(variants, ways, rule)

    def test_same_colour_parallel_tracks_with_formation_evidence(self):
        a = [point(0), point(100), point(200)]
        b = [point(0, 8), point(100, 8), point(200, 8)]
        result, = overlay(rail("T8", a, formation="Airport railway"),
                          rail("T8", b[::-1], formation="Airport railway", route_id="other"))
        self.assertEqual(result["properties"]["route_ids"], ["T8-route", "other"])
        self.assertEqual(len(overlay(rail("T8", a), rail("T8", b))), 2)

    def test_parallel_paths_with_common_terminal_pair(self):
        a, b = point(0), point(200)
        primary = [a, point(34), point(166), b]
        parallel = [a, point(34, 4), point(166, 4), b]
        result = overlay(rail("T1", primary), rail("T5", parallel))
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["geometry"], result[1]["geometry"])
        self.assertEqual({f["properties"]["slot"] for f in result}, {-0.5, 0.5})

    def test_a_parallel_track_with_an_external_turnout_is_not_removed(self):
        a = [point(0), point(100), point(200)]
        b = [point(0, 8), point(100, 8), point(200, 8)]
        turnout = [b[1], point(180, 45)]
        result = overlay(rail("T8", a, formation="Airport railway"),
                         rail("T8", b, formation="Airport railway"), rail("T8", turnout))
        self.assertTrue(any(tuple(b[0]) in f["geometry"]["coordinates"] for f in result))
        self.assertTrue(any(tuple(turnout[-1]) in f["geometry"]["coordinates"] for f in result))

    def test_separate_bridges_tunnels_and_crossings(self):
        surface = [point(0), point(100), point(200)]
        tunnel = [point(100, -100), point(100, 100)]
        bridge = [point(0, 8), point(100, 8), point(200, 8)]
        result = overlay(rail("T8", surface, formation="A"),
                         rail("T8", tunnel, rail_tunnel="yes", rail_layer="-1"),
                         rail("T8", bridge, formation="A", rail_bridge="yes", rail_layer="1"))
        self.assertEqual(len(result), 3)
        self.assertEqual({f["properties"]["rail_layer"] for f in result}, {"", "-1", "1"})

    def test_connected_strokes_and_stable_lane_order(self):
        a, b, c, d = (point(i) for i in (0, 100, 200, 300))
        result = overlay(rail("T1", [a, b]), rail("T1", [d, c, b]),
                         rail("T5", [c, b]), rail("BMT", [b, a]))
        pieces = [f["geometry"]["coordinates"] for f in result if f["properties"]["line"] == "T1"]
        edges = [edge for piece in pieces for edge in zip(piece, piece[1:])]
        expected = tuple(map(tuple, [a, b, c, d]))
        self.assertEqual(edges, list(zip(expected, expected[1:])))
        self.assertEqual({f["properties"]["slot"] for f in result}, {-0.5, 0.5})

    def test_normal_service_exclusions_do_not_mutate_the_source(self):
        path = [point(0), point(100)]
        excluded = [rail(code, path, variant=branch)
                    for code, branches in (("T2", ["Campbelltown", "Bankstown", "Regents Park"]),
                                           ("T3", ["Bankstown"]), ("T5", ["Campbelltown"]),
                                           ("T8", ["Leppington"])) for branch in branches]
        data = collection(*excluded, rail("T5", path, variant="Leppington"))
        source = json.dumps(data)
        feature, = build(data)["features"]
        self.assertEqual(feature["properties"]["line"], "T5")
        self.assertEqual(json.dumps(data), source)

    def test_olympic_balloon_uses_both_legs_and_one_platform_road(self):
        ways = json.loads((ROOT / "public/olympic-loop.geojson").read_bytes())["features"]
        result = build(matched_source(collection(), [], ways))["features"]
        graph = {}
        for feature in result:
            self.assertEqual(feature["properties"]["color"], COLOURS["T7"])
            self.assertEqual(feature["properties"]["loop"], 1)
            points = feature["geometry"]["coordinates"]
            for a, b in zip(points, points[1:]):
                graph.setdefault(a, set()).add(b)
                graph.setdefault(b, set()).add(a)
        self.assertEqual(sum(len(adjacent) == 1 for adjacent in graph.values()), 2)
        self.assertLessEqual(max(map(len, graph.values())), 2)
        visited = set()
        pending = [next(iter(graph))]
        while pending:
            node = pending.pop()
            if node not in visited:
                visited.add(node)
                pending.extend(graph[node] - visited)
        self.assertEqual(visited, graph.keys())
        self.assertGreater(max(x for x, _ in graph), 151.072)

    def test_packaged_olympic_geometry_has_one_closed_balloon(self):
        asset = ROOT / "public/service-corridors.geojson"
        features = json.loads(asset.read_bytes())["features"]
        all_edges = set()
        graph = {}
        for feature in features:
            if not feature["properties"].get("loop"):
                continue
            coords = list(map(tuple, feature["geometry"]["coordinates"]))
            self.assertEqual(feature["properties"]["service_ids"], ["T7"])
            for a, b in zip(coords, coords[1:]):
                all_edges.add(tuple(sorted((a, b))))
                graph.setdefault(a, set()).add(b)
                graph.setdefault(b, set()).add(a)
        pending = [next(iter(graph))]
        seen = set()
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                pending.extend(graph[node] - seen)
        self.assertEqual(seen, graph.keys())
        self.assertEqual(len(all_edges) - len(graph) + 1, 1)

    def test_packaged_illawarra_overlay_has_single_blue_crossings(self):
        asset = ROOT / "public/service-corridors.geojson"
        features = json.loads(asset.read_bytes())["features"]
        for lon, lat in [(151.166, -33.915), (151.148, -33.9362),
                         (151.152, -33.9305), (151.103, -33.9678)]:
            crossings = []
            for feature in features:
                props = feature["properties"]
                if props["color"] != "#005BA5":
                    continue
                points = feature["geometry"]["coordinates"]
                for (x1, y1), (x2, y2) in zip(points, points[1:]):
                    if min(y1, y2) <= lat < max(y1, y2):
                        x = x1 + (lat - y1) / (y2 - y1) * (x2 - x1)
                        if abs(x - lon) < 0.002:
                            crossings.append(props["service_ids"])
            self.assertEqual(crossings, [["T4", "SCO"]])

    def test_packaged_leppington_has_stable_lanes_without_t8(self):
        features = json.loads((ROOT / "public/service-corridors.geojson").read_bytes())["features"]
        slots = {}
        for lon in (150.812, 150.821, 150.828):
            current = {}
            for feature in features:
                props = feature["properties"]
                points = feature["geometry"]["coordinates"]
                for (x1, y1), (x2, y2) in zip(points, points[1:]):
                    if min(x1, x2) <= lon < max(x1, x2):
                        lat = y1 + (lon - x1) * (y2 - y1) / (x2 - x1)
                        if -33.965 < lat < -33.945:
                            self.assertNotIn(props["line"], current)
                            current[props["line"]] = props["slot"]
            self.assertEqual(current.keys(), {"T2", "T5"})
            self.assertNotEqual(current["T2"], current["T5"])
            if slots:
                self.assertEqual(current, slots)
            slots = current

    def test_freight_does_not_attach_to_passenger_main_or_assume_ownership(self):
        passenger = {"dist": 2, "way": {"tags": {"railway": "rail", "usage": "main", "operator": "Sydney Trains"}}}
        freight = {"dist": 7, "way": {"tags": {"railway": "rail", "usage": "freight"}}}
        self.assertEqual(compatible([passenger, freight], "freight"), [freight])
        self.assertNotIn("owner", freight["way"]["tags"])
        result = overlay(rail("T8", [point(0), point(100)]),
                         rail("FR", [point(0, 4), point(100, 4)], rail_usage="freight"))
        self.assertEqual({f["properties"]["color"] for f in result}, {COLOURS["FR"], COLOURS["T8"]})

    def test_live_inputs_and_decoders_remain_independent(self):
        self.assertEqual(LINES_PATH, ROOT / "data/lines.geojson")
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.header.gtfs_realtime_version = "2.0"
        entity = feed.entity.add()
        entity.id = "example"
        entity.vehicle.position.latitude = -33.93
        entity.vehicle.position.longitude = 151.15
        entity.vehicle.trip.route_id = "020T8"
        entity.vehicle.trip.trip_id = "test-trip"
        result, = decode_feed(feed.SerializeToString())
        self.assertEqual(result["tripId"], "test-trip")
        self.assertEqual(result["routeId"], "020T8")
        self.assertEqual(result["lat"], -33.93)
        self.assertIsNone(result["bearing"])
        self.assertEqual(decode_trips(b""), {})

    def test_deterministic_and_valid_numeric_style_properties(self):
        paths = [rail(code, [point(0), point(100)], dash=None) for code in COLOURS]
        initial = overlay(*paths)
        random.Random(123).shuffle(paths)
        self.assertEqual(json.dumps(initial), json.dumps(overlay(*paths)))
        for feature in initial:
            props = feature["properties"]
            for field in ("slot", "lane", "lanes", "dash"):
                self.assertTrue(math.isfinite(props[field]))
            self.assertEqual(props["color"], COLOURS[props["line"]])


if __name__ == "__main__":
    unittest.main()
