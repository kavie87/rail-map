import unittest

from match_rail import WayGrid, match_line, shares_node


def way(way_id, coords, start, end, **tags):
    return {
        "type": "Feature",
        "properties": {"id": way_id, "from": start, "to": end, "railway": "rail", **tags},
        "geometry": {"type": "LineString", "coordinates": coords},
    }


def column(lon, lat0, lat1, count=12):
    return [[lon, lat0 + (lat1 - lat0) * index / (count - 1)] for index in range(count)]


class MatchTests(unittest.TestCase):
    def test_passenger_stays_off_a_nearer_freight_track(self):
        passenger = way(1, column(151.0, -33.90, -33.80), 1, 2, usage="main")
        freight = way(2, column(151.00012, -33.90, -33.80), 3, 4, usage="freight", name="Southern Sydney Freight Line")
        # The service shape has drifted onto the freight track.
        shape = column(151.00012, -33.90, -33.80)
        matched, ids, _coverage = match_line(shape, "passenger", WayGrid([passenger, freight]))
        self.assertIn(1, ids)
        self.assertNotIn(2, ids)
        self.assertLess(abs(matched[0][0] - 151.0), 0.00005)

    def test_freight_does_not_move_onto_the_passenger_track(self):
        passenger = way(1, column(151.0, -33.90, -33.80), 1, 2, usage="main")
        freight = way(2, column(151.0002, -33.90, -33.80), 3, 4, usage="freight")
        shape = column(151.00005, -33.90, -33.80)
        _matched, ids, _coverage = match_line(shape, "freight", WayGrid([passenger, freight]))
        self.assertIn(2, ids)
        self.assertNotIn(1, ids)

    def test_a_crossing_is_not_followed(self):
        north = way(1, column(151.0, -33.90, -33.80), 1, 2)
        east = way(2, [[150.99 + 0.02 * index / 11, -33.85] for index in range(12)], 3, 4)
        shape = column(151.0, -33.90, -33.80)
        matched, ids, _coverage = match_line(shape, "passenger", WayGrid([north, east]))
        self.assertNotIn(2, ids)
        lats = [point[1] for point in matched]
        self.assertLess(min(lats), -33.89)
        self.assertGreater(max(lats), -33.81)

    def test_a_connected_branch_is_followed(self):
        main = way(1, column(151.0, -33.90, -33.85), 1, 2)
        branch = way(2, [[151.0 + 0.01 * index / 8, -33.85] for index in range(9)], 2, 5)
        shape = column(151.0, -33.90, -33.85) + [[151.0 + 0.01 * index / 8, -33.85] for index in range(1, 9)]
        _matched, ids, _coverage = match_line(shape, "passenger", WayGrid([main, branch]))
        self.assertIn(1, ids)
        self.assertIn(2, ids)

    def test_a_goods_line_without_a_freight_tag_is_the_track_under_the_shape(self):
        passenger = way(1, column(151.0, -33.90, -33.80), 1, 2, usage="main", operator="RailCorp")
        goods = way(
            2, column(151.00015, -33.90, -33.80), 3, 4,
            usage="branch", operator="ARTC", name="Sefton - Chullora Goods Line",
        )
        shape = column(151.00015, -33.90, -33.80)
        _matched, ids, coverage = match_line(shape, "freight", WayGrid([passenger, goods]))
        self.assertIn(2, ids)
        self.assertNotIn(1, ids)
        self.assertGreater(coverage, 0.9)

    def test_freight_beside_a_passenger_main_is_not_pulled_onto_it(self):
        passenger = way(1, column(151.0, -33.90, -33.80), 1, 2, usage="main", operator="RailCorp")
        shape = column(151.0002, -33.90, -33.80)
        _matched, ids, coverage = match_line(shape, "freight", WayGrid([passenger]))
        self.assertEqual(ids, [])
        self.assertEqual(coverage, 0.0)

    def test_a_short_connection_is_kept_when_the_shape_sits_off_the_rails(self):
        west = way(1, column(151.0, -33.90, -33.852), 1, 2)
        link = way(2, [[151.0, -33.852], [151.0, -33.848]], 2, 3)
        east = way(3, column(151.0, -33.848, -33.80), 3, 4)
        shape = column(151.00035, -33.90, -33.80)
        matched, ids, _coverage = match_line(shape, "passenger", WayGrid([west, link, east]))
        self.assertIn(1, ids)
        self.assertIn(2, ids)
        self.assertIn(3, ids)
        self.assertTrue(all(abs(point[0] - 151.0) < 0.00008 for point in matched))

    def test_missing_node_ids_are_not_a_connection(self):
        self.assertFalse(shares_node({}, {}))
        self.assertFalse(shares_node({"from": None, "to": None}, {"from": None, "to": None}))
        self.assertTrue(shares_node({"from": 5, "to": 6}, {"from": 6, "to": 7}))

    def test_metro_does_not_use_a_heavy_rail_track(self):
        rail = way(1, column(151.0, -33.90, -33.80), 1, 2, railway="rail")
        subway = way(2, column(151.00008, -33.90, -33.80), 3, 4, railway="subway")
        shape = column(151.0, -33.90, -33.80)
        _matched, ids, _coverage = match_line(shape, "metro", WayGrid([rail, subway]))
        self.assertIn(2, ids)
        self.assertNotIn(1, ids)


if __name__ == "__main__":
    unittest.main()
