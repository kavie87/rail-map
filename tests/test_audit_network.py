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

    def test_lane_reversal_requires_same_approach_and_departure(self):
        a, b, c, branch = (151, -34), (151.001, -34), (151.002, -34), (151.002, -34.0001)
        trunk = [feature([a, b], slot=-0.5), feature([b, c], slot=0.5),
                 feature([a, b], "BMT", slot=0.5)]
        for target, count in ((c, 1), (branch, 0)):
            report = inspect({"features": [*trunk, feature([b, target], "BMT", slot=-0.5)]})
            self.assertEqual(sum(x["kind"] == "lane-order-reversal" for x in report["findings"]), count)

    def test_short_diagonal_is_detected_across_feature_boundaries(self):
        a, b, c, d = [(151, -34), (151.001, -34), (151.0013, -34.0003),
                      (151.0023, -34.0003)]
        report = inspect({"features": [feature([a, b]), feature([b, c]), feature([c, d])]})
        jump, = [x for x in report["findings"] if x["kind"] == "short-lateral-jump-candidate"]
        self.assertEqual((jump["coordinates"], jump["end"]), (b, c))

    def test_coincident_tracks_at_different_grades_are_not_duplicates(self):
        a, b = (151, -34), (151.002, -34)
        report = inspect({"features": [feature([a, b]), feature([a, b], layer="-1")]})
        self.assertFalse(any(x["kind"] == "coincident-same-colour" for x in report["findings"]))
