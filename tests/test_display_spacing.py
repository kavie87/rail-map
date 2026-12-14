import unittest
from build_service_corridors import build, pair_running_roads


def line(code, coords):
    return {"properties": {"line": code, "route_id": code}, "geometry": {
        "type": "LineString", "coordinates": coords}}


class DisplaySpacingTests(unittest.TestCase):
    def test_unused_lanes_do_not_space_the_two_remaining_colours(self):
        a, b, c, d = [(x, -34) for x in (151, 151.001, 151.002, 151.003)]
        features = build({"features": [line("T1", [a, b, c, d]),
                                     line("BMT", [a, b, c, d]),
                                     line("T2", [b, c]), line("T3", [b, c])]})["features"]
        for feature in features:
            self.assertIn(feature["properties"]["line"], {"T1", "BMT", "T2", "T3"})
        first = [f["properties"] for f in features if f["geometry"]["coordinates"][0] == a]
        self.assertEqual([p["color"] for p in first], ["#F99D1C"])
        self.assertEqual(set(first[0]["service_ids"]), {"T1", "BMT"})
        self.assertEqual(set(first[0]["route_ids"]), {"T1", "BMT"})
        self.assertEqual(sorted(p["display_slot"] for p in first), [0])
        middle = [f["properties"]["display_slot"] for f in features if f["geometry"]["coordinates"][0] == b]
        self.assertEqual(sorted(middle), [-1, 0, 1])

    def test_disjoint_grades_keep_separate_infrastructure(self):
        a, b = (151, -34), (151.002, -34)
        one = line("T1", [a, b])
        two = line("BMT", [a, b])
        one["properties"]["rail_layer"] = 0
        two["properties"]["rail_layer"] = -1
        features = build({"features": [one, two]})["features"]
        self.assertEqual({f["properties"]["rail_layer"] for f in features}, {"0", "-1"})


    def test_paired_roads_share_geometry_without_changing_service_ids(self):
        def way(ref, start, y, layer="0"):
            return {"properties": {"id": start, "ref": ref, "from": start, "to": start + 1,
                                   "operator": "RailCorp", "railway": "rail",
                                   "rail_usage": "main", "layer": layer},
                    "geometry": {"type": "LineString", "coordinates": [(151, y), (151.002, y)]}}

        def variants():
            return {"T2": [{"ways": [1], "route_id": "cyan", "use_surveyed_ways": True}],
                    "T3": [{"ways": [3], "route_id": "orange", "use_surveyed_ways": True}]}

        data = variants()
        ways = {1: way("Up Local", 1, -34), 3: way("Down Local", 3, -34.00005)}
        moves = pair_running_roads(data, ways, set())
        self.assertEqual(data["T2"][0]["ways"], [3])
        self.assertEqual(data["T2"][0]["route_id"], "cyan")
        self.assertEqual(set(moves), {1, 2})

        for mismatched in (way("Down Local", 3, -34.00005, "1"),
                           way("Down Main", 3, -34.00005)):
            data = variants()
            moves = pair_running_roads(data, {1: ways[1], 3: mismatched}, set())
            self.assertEqual(data["T2"][0]["ways"], [1])
            self.assertFalse(moves)


    def test_homebush_bundle_uses_one_alignment_with_three_display_colours(self):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "public/service-corridors.geojson"
        features = json.loads(path.read_bytes())["features"]
        expected = {"T1": "#F99D1C", "T2": "#0098CD", "T3": "#F36F21"}
        for longitude in (151.087, 151.089, 151.091):
            found = []
            for f in features:
                props = f["properties"]
                if props["line"] not in expected:
                    continue
                points = f["geometry"]["coordinates"]
                for (x1, y1), (x2, y2) in zip(points, points[1:]):
                    if min(x1, x2) <= longitude < max(x1, x2):
                        lat = y1 + (longitude - x1) * (y2 - y1) / (x2 - x1)
                        if -33.875 < lat < -33.86:
                            found.append((round(lat, 8), props))
            self.assertEqual(len({lat for lat, _ in found}), 1)
            self.assertEqual({p["line"]: p["color"] for _, p in found}, expected)
            self.assertEqual(sorted(p["display_slot"] for _, p in found), [-1, 0, 1])


    def test_shared_gold_preserves_solo_colours_and_membership(self):
        a, b, c, d = [(x, -34) for x in (151, 151.001, 151.002, 151.003)]
        features = build({"features": [line("T1", [a, b, c]), line("BMT", [b, c, d])]})["features"]
        by_membership = {tuple(f["properties"]["service_ids"]): f["properties"] for f in features}
        self.assertEqual(by_membership["T1",]["color"], "#F99D1C")
        self.assertEqual(by_membership["BMT",]["color"], "#F6A81B")
        self.assertEqual(by_membership["T1", "BMT"]["color"], "#F99D1C")
        self.assertTrue(by_membership["T1", "BMT"]["shared_gold"])
