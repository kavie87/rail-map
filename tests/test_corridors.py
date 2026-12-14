import unittest

from build_corridors import CLASS_OF, T7_SPUR, build, lane_slots, metres


def feature(code, coords, group=None):
    return {
        "type": "Feature",
        "properties": {
            "line": code,
            "name": code,
            "group": group or ("Metro" if code == "M" else "Freight" if code == "FR" else "Sydney Trains"),
            "color": "#112233",
            "dash": 0,
            "variant": "",
        },
        "geometry": {"type": "LineString", "coordinates": coords},
    }


def column(lon, lat0, lat1, count=30):
    return [
        [lon, lat0 + (lat1 - lat0) * index / (count - 1)]
        for index in range(count)
    ]


class CorridorTests(unittest.TestCase):
    def test_parallel_routes_share_a_centreline_and_stay_centred(self):
        west = column(151.0, -33.90, -33.80)
        east = column(151.00012, -33.90, -33.80)
        built, _stats = build([feature("T1", west), feature("T2", east)])
        self.assertEqual({item["properties"]["line"] for item in built}, {"T1", "T2"})
        by_line = {}
        for item in built:
            by_line.setdefault(item["properties"]["line"], []).append(item)
        self.assertEqual(by_line["T1"][0]["geometry"]["coordinates"], by_line["T2"][0]["geometry"]["coordinates"])
        slots = {item["properties"]["line"]: item["properties"]["slot"] for item in built}
        self.assertEqual(slots["T1"], -0.5)
        self.assertEqual(slots["T2"], 0.5)

    def test_the_return_direction_stays_on_the_same_centreline(self):
        forward = column(151.0, -33.90, -33.80)
        reverse = list(reversed(forward))
        built, _stats = build([feature("T1", forward), feature("T9", reverse)])
        self.assertEqual(len(built), 2)
        geometries = {
            tuple(tuple(round(value, 6) for value in point) for point in item["geometry"]["coordinates"])
            for item in built
        }
        self.assertEqual(len(geometries), 1)
        slots = {item["properties"]["line"]: item["properties"]["slot"] for item in built}
        self.assertEqual(slots["T1"], -0.5)
        self.assertEqual(slots["T9"], 0.5)

    def test_a_crossing_line_is_not_replaced_by_the_line_it_crosses(self):
        north = column(151.0, -33.90, -33.80)
        east = [
            [150.99 + 0.02 * index / 29, -33.85]
            for index in range(30)
        ]
        built, _stats = build([feature("T1", north), feature("T2", east)])
        horizontal = [item for item in built if item["properties"]["line"] == "T2"]
        self.assertTrue(horizontal)
        lons = [point[0] for item in horizontal for point in item["geometry"]["coordinates"]]
        self.assertLess(min(lons), 150.995)
        self.assertGreater(max(lons), 151.005)

    def test_metro_does_not_join_a_suburban_corridor(self):
        suburban = column(151.0, -33.90, -33.80)
        metro = column(151.00008, -33.90, -33.80)
        built, _stats = build([
            feature("T9", suburban),
            feature("M", metro, "Metro"),
        ])
        for item in built:
            routes = set(item["properties"]["routes"].split(","))
            self.assertFalse("M" in routes and "T9" in routes)

    def test_freight_keeps_its_own_alignment(self):
        passenger = column(151.0, -33.90, -33.80)
        freight = column(151.0001, -33.90, -33.80)
        built, _stats = build([
            feature("T1", passenger),
            feature("FR", freight, "Freight"),
        ])
        freight_features = [item for item in built if item["properties"]["line"] == "FR"]
        self.assertTrue(freight_features)
        for item in freight_features:
            self.assertEqual(item["properties"]["routes"], "FR")
            self.assertNotEqual(item["geometry"]["coordinates"][0][0], 151.0)

    def test_a_tunnel_profile_does_not_fold_into_the_surface_track(self):
        surface = column(151.0, -33.90, -33.80)
        tunnel = column(151.0001, -33.90, -33.80)
        rails = [
            {
                "type": "Feature",
                "properties": {"id": 1, "from": 1, "to": 2, "railway": "rail", "usage": "main", "operator": "RailCorp"},
                "geometry": {"type": "LineString", "coordinates": surface},
            },
            {
                "type": "Feature",
                "properties": {"id": 2, "from": 3, "to": 4, "railway": "rail", "usage": "main", "operator": "RailCorp", "tunnel": "yes", "layer": "-1"},
                "geometry": {"type": "LineString", "coordinates": tunnel},
            },
        ]
        built, _stats = build([feature("T1", surface), feature("T8", tunnel)], rails)
        t1 = [item["geometry"]["coordinates"][0][0] for item in built if item["properties"]["line"] == "T1"]
        t8 = [item["geometry"]["coordinates"][0][0] for item in built if item["properties"]["line"] == "T8"]
        self.assertTrue(t1 and t8)
        self.assertNotEqual(round(t1[0], 5), round(t8[0], 5))

    def test_a_bridge_section_shares_one_corridor(self):
        surface = column(151.0, -33.90, -33.85)
        bridge = column(151.0, -33.85, -33.80)
        whole = column(151.0, -33.90, -33.80)
        rails = [
            {
                "type": "Feature",
                "properties": {"id": 1, "from": 1, "to": 2, "railway": "rail", "usage": "main"},
                "geometry": {"type": "LineString", "coordinates": surface},
            },
            {
                "type": "Feature",
                "properties": {"id": 2, "from": 2, "to": 3, "railway": "rail", "usage": "main", "bridge": "yes"},
                "geometry": {"type": "LineString", "coordinates": bridge},
            },
        ]
        built, _stats = build([feature("T1", whole), feature("T9", bridge)], rails)
        bridge_t9 = [
            item for item in built
            if item["properties"]["line"] == "T9" and item["geometry"]["coordinates"][0][1] > -33.86
        ]
        self.assertTrue(bridge_t9)
        for item in bridge_t9:
            self.assertIn("T1", item["properties"]["routes"].split(","))

    def test_lane_formula(self):
        slots, ordered = lane_slots(["T9", "T1", "T2"])
        self.assertEqual(ordered, ["T1", "T2", "T9"])
        self.assertEqual(slots["T1"], -1)
        self.assertEqual(slots["T2"], 0)
        self.assertEqual(slots["T9"], 1)

    def test_olympic_park_stops_at_the_station(self):
        balloon = column(151.07, -33.85, -33.84) + [[151.08, -33.85]]
        built, _stats = build([feature("T7", balloon, "Sydney Trains")])
        self.assertTrue(built)
        for item in built:
            for lon, _lat in item["geometry"]["coordinates"]:
                self.assertLessEqual(lon, 151.0722)
        self.assertEqual(CLASS_OF["T7"], "olympic")
        self.assertGreater(metres(T7_SPUR[0], T7_SPUR[-1]), 1000)


if __name__ == "__main__":
    unittest.main()
