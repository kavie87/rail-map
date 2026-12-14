import json
import unittest
from pathlib import Path

from audit_service_corridors import audit
from audit_service_terminals import point_segment_distance
from build_service_corridors import granville_continuations, Service

ROOT = Path(__file__).resolve().parents[1]


def crossings(features, longitude, low, high):
    result = []
    for feature in features:
        points = feature["geometry"]["coordinates"]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if min(x1, x2) <= longitude < max(x1, x2):
                y = y1 + (longitude - x1) * (y2 - y1) / (x2 - x1)
                if low < y < high:
                    result.append((y, feature["properties"]))
    return result


class RC4GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "public/service-corridors.geojson").read_bytes())
        cls.features = cls.data["features"]

    def test_cronulla_uses_the_full_passenger_platform_approach(self):
        route = [f for f in self.features if "osm-9802352" in f["properties"]["route_ids"]]
        edges = [(a, b) for f in route for a, b in zip(f["geometry"]["coordinates"], f["geometry"]["coordinates"][1:])]
        self.assertIn([151.151792, -34.057941], [vertex for edge in edges for vertex in edge])
        self.assertLess(min(point_segment_distance((151.15154, -34.05625), a, b) for a, b in edges), 7)
        last = crossings(route, 151.15167, -34.0582, -34.055)
        self.assertEqual(len(last), 1)
        self.assertEqual(last[0][1]["color"], "#005BA5")

    def test_two_greens_share_one_alignment_and_only_shl_continues(self):
        for longitude in (150.805, 150.800):
            rows = crossings(self.features, longitude, -34.073, -34.065)
            greens = {props["line"]: (y, props) for y, props in rows if props["line"] in {"SHL", "T8"}}
            self.assertEqual(sum(props["line"] in {"SHL", "T8"} for _, props in rows), 2)
            self.assertEqual(greens["SHL"][0], greens["T8"][0])
            self.assertEqual(greens["SHL"][1]["color"], "#4F9F45")
            self.assertEqual(greens["T8"][1]["color"], "#00964C")
            self.assertNotEqual(greens["SHL"][1]["slot"], greens["T8"][1]["slot"])
            self.assertTrue(any(props["line"] == "FR" for _, props in rows))
        south = crossings(self.features, 150.794, -34.076, -34.068)
        self.assertIn("SHL", {props["line"] for _, props in south})
        self.assertNotIn("T8", {props["line"] for _, props in south})

    def test_homebush_west_approach_is_one_stroke(self):
        for x in (151.054, 151.059, 151.062):
            rows = crossings(self.features, x, -33.865, -33.857)
            self.assertEqual(sum(props["line"] == "T7" for _, props in rows), 1)

    def test_through_service_keeps_its_lane_at_a_verified_junction(self):
        origin = (151.009, -33.831)
        west = (151.008, -33.830)
        east = (151.010, -33.832)
        branch = (151.008, -33.832)
        through = Service("T2", "through", "", "", "", 0)
        diverging = Service("T2", "spur", "", "", "", 0)
        graph = {tuple(sorted((origin, west))): {(): {through}},
                 tuple(sorted((origin, east))): {(): {through, diverging}},
                 tuple(sorted((origin, branch))): {(): {diverging}}}
        slots = granville_continuations(graph)
        self.assertEqual(slots[west, origin], east)
        self.assertNotIn((branch, origin), slots)

    def test_network_audit_detects_reverse_and_close_parallel_candidates(self):
        line = [(151, -34), (151.002, -34)]
        parallel = [(151, -34.00008), (151.002, -34.00008)]
        def feature(points, layer):
            return {"properties": {"line": "T8", "routes": "T8", "color": "#00964C",
                                    "rail_layer": layer},
                    "geometry": {"type": "LineString", "coordinates": points}}
        report = audit({"features": [feature(line, "0"), feature(line[::-1], "0"), feature(parallel, "-1")]})
        self.assertEqual(report["exact_same_profile_edges"], 1)
        self.assertTrue(any(candidate["different_profiles"] for candidate in report["parallel_candidates"]))


if __name__ == "__main__":
    unittest.main()
