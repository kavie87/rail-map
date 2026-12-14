import unittest

from audit_network import inspect


def feature(points, code="T1", slot=0, layer="0"):
    return {"properties": {"line": code, "routes": code, "slot": slot,
                           "color": "#F99D1C" if code == "T1" else "#F6A81B", "rail_layer": layer},
            "geometry": {"type": "LineString", "coordinates": points}}


class NetworkAuditTests(unittest.TestCase):
    def test_reversed_partial_overlap(self):
        y = -34
        a, b, c = (151, y), (151.001, y), (151.002, y)
        report = inspect({"features": [feature([a, c]), feature([c, b])]})
        self.assertEqual([(x["coordinates"], x["end"]) for x in report["findings"]
                          if x["kind"] == "coincident-same-colour"], [(b, c)])

    def test_opposing_coordinate_orders_do_not_create_false_lane_collision(self):
        a, b = (151, -34), (151.002, -34)
        report = inspect({"features": [feature([a, b], slot=0.5),
                                       feature([b, a], "BMT", slot=0.5)]})
        self.assertFalse(any(x["kind"] == "shared-edge-lane-collision" for x in report["findings"]))

    def test_lane_steps_report_pixels_and_disconnected_paths(self):
        a, b, c = (151, -34), (151.001, -34), (151.002, -34)
        report = inspect({"features": [feature([a, b]), feature([b, c], slot=1),
                                       feature([(152, -34), (152.002, -34)])]})
        self.assertEqual(report["services"]["T1"]["components"], 2)
        step, = [x for x in report["findings"] if x["kind"] == "through-lane-step"]
        self.assertEqual((step["coordinates"], step["pixels_z16"]), (b, 4.4))

    def test_coincident_tracks_at_different_grades_are_not_duplicates(self):
        a, b = (151, -34), (151.002, -34)
        report = inspect({"features": [feature([a, b]), feature([a, b], layer="-1")]})
        self.assertFalse(any(x["kind"] == "coincident-same-colour" for x in report["findings"]))
