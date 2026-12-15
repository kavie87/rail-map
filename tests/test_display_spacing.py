import unittest
from audit_network import inspect
from build_service_corridors import build, pair_running_roads, preserves_bundle_order, reconcile_regional_survey


def line(code, coords):
    return {"properties": {"line": code, "route_id": code}, "geometry": {
        "type": "LineString", "coordinates": coords}}


class DisplaySpacingTests(unittest.TestCase):
    def test_regional_rounding_reconciles_only_a_uniquely_surveyed_edge(self):
        a, b, c = (151, -34), (151.002, -34.001), (151.0015, -34.002)
        fallback = line("REG", [c, (151.002001, -34.001), a])
        surface = line("BMT", [a, b, c])
        surface["properties"].update(rail_usage="main", rail_layer="0")
        result, = reconcile_regional_survey([fallback], [surface])
        self.assertEqual(result["geometry"]["coordinates"], [a, b, c])
        self.assertEqual(result["properties"]["rail_layer"], "0")
        tunnel = line("BMT", [a, b, c])
        tunnel["properties"].update(rail_usage="main", rail_layer="-1", rail_tunnel="yes")
        result, = reconcile_regional_survey([fallback], [surface, tunnel])
        self.assertEqual(result["geometry"]["coordinates"], [a, (151.002001, -34.001), c])
        self.assertNotIn("rail_layer", result["properties"])

    def test_regional_shared_edge_can_have_different_segmentation(self):
        a, b = (151, -34), (151.002, -34)
        inside = (151.001, -34.000002)
        survey = line("BMT", [a, b])
        survey["properties"].update(rail_usage="main", rail_layer="1")
        legacy = [line("REG", [inside, a]), line("REG", [b, inside])]
        shared, = reconcile_regional_survey(legacy, [survey])
        self.assertEqual(shared["geometry"]["coordinates"], [a, b])
        self.assertEqual(shared["properties"]["rail_layer"], "1")
        legacy.append(line("REG", [inside, (151.001, -34.001)]))
        separate = list(reconcile_regional_survey(legacy, [survey]))
        self.assertEqual(len(separate), 3)
        self.assertTrue(all("rail_layer" not in f["properties"] for f in separate))

    def test_shared_lanes_keep_their_direction_through_a_junction(self):
        a, b, c, spur = (151.0012, -34.002), (151.001, -34), (151.0013, -33.998), (151.002, -34)
        corridor = [line("L2", [a, b, c]), line("L3", [c, b, a]), line("L1", [b, spur])]
        overlay = build({"features": corridor})
        self.assertEqual(len(overlay["features"]), 3)
        self.assertFalse(any(row["kind"] == "lane-order-reversal" for row in inspect(overlay)["findings"]))
        continuing = [f for f in overlay["features"] if f["properties"]["line"] in {"L2", "L3"}]
        self.assertEqual([f["geometry"]["coordinates"] for f in continuing], [(a, b, c)] * 2)
        self.assertEqual(sorted(f["properties"]["display_slot"] for f in continuing), [-0.5, 0.5])

    def test_bmt_keeps_its_side_when_leaving_gold_at_a_layer_boundary(self):
        a, b, c, spur = (151.0012, -34.002), (151.001, -34), (151.0013, -33.998), (151.002, -34)
        incoming = [line(code, [a, b]) for code in ("BMT", "CCN", "T1")]
        outgoing = [line(code, [b, c]) for code in ("BMT", "CCN")]
        for feature in outgoing:
            feature["properties"]["rail_layer"] = "-1"
        overlay = build({"features": [*incoming, *outgoing, line("T1", [b, spur])]})
        self.assertFalse(any(row["kind"] == "lane-order-reversal" for row in inspect(overlay)["findings"]))
        bmt, = [f["properties"] for f in overlay["features"] if f["properties"]["line"] == "BMT"]
        shared, = [f["properties"] for f in overlay["features"] if f["properties"].get("shared_gold")]
        self.assertEqual(bmt["display_slot"], shared["display_slot"])
        self.assertEqual((shared["rail_layer"], bmt["rail_layer"]), ("", "-1"))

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


    def test_acute_bundle_join_keeps_native_approach(self):
        native = (151, -34)
        self.assertFalse(preserves_bundle_order(native, (151, -33.9997), (151.0002, -34)))
        self.assertTrue(preserves_bundle_order(native, (151, -33.9997), (151.002, -34)))
        self.assertTrue(preserves_bundle_order(native, native, (151.0002, -34)))

    def test_homebush_and_burwood_preserve_surveyed_lane_order(self):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "public/service-corridors.geojson"
        features = json.loads(path.read_bytes())["features"]
        expected = {"T1": "#F99D1C", "T2": "#0098CD", "T3": "#F36F21"}
        for longitude in (151.087, 151.089, 151.091, 151.10355, 151.1037, 151.104):
            found = []
            for f in features:
                props = f["properties"]
                if props["line"] not in {*expected, "T9"}:
                    continue
                points = f["geometry"]["coordinates"]
                for (x1, y1), (x2, y2) in zip(points, points[1:]):
                    if min(x1, x2) <= longitude < max(x1, x2):
                        lat = y1 + (longitude - x1) * (y2 - y1) / (x2 - x1)
                        if -33.88 < lat < -33.86:
                            found.append((round(lat, 8), props))
            main = [(lat, p) for lat, p in found if p["line"] in expected]
            self.assertEqual(len(main), 3)
            self.assertEqual({p["line"]: p["color"] for _, p in main}, expected)
            by_line = {p["line"]: (lat, p) for lat, p in main}
            gold, cyan, orange = (by_line[code] for code in ("T1", "T2", "T3"))
            self.assertIn("BMT", gold[1]["service_ids"])
            self.assertEqual(cyan[0], orange[0])
            self.assertEqual((cyan[1]["display_slot"], orange[1]["display_slot"]), (-0.5, 0.5))
            self.assertGreater(gold[0], cyan[0])
            if longitude > 151.103:
                red = [lat for lat, p in found if p["line"] == "T9"]
                self.assertEqual(len(red), 1)
                self.assertGreater(gold[0], red[0])
                self.assertGreater(red[0], cyan[0])


    def test_shared_gold_preserves_solo_colours_and_membership(self):
        a, b, c, d = [(x, -34) for x in (151, 151.001, 151.002, 151.003)]
        features = build({"features": [line("T1", [a, b, c]), line("BMT", [b, c, d])]})["features"]
        by_membership = {tuple(f["properties"]["service_ids"]): f["properties"] for f in features}
        self.assertEqual(by_membership["T1",]["color"], "#F99D1C")
        self.assertEqual(by_membership["BMT",]["color"], "#F6A81B")
        self.assertEqual(by_membership["T1", "BMT"]["color"], "#F99D1C")
        self.assertTrue(by_membership["T1", "BMT"]["shared_gold"])
