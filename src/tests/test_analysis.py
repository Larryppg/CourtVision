import json
import unittest
from pathlib import Path

from src.packages.analytics.replay import analytics, reachability
from src.packages.geometry.court import project

FIXTURES = Path(__file__).parent / "fixtures"


class AnalysisTest(unittest.TestCase):
    def test_reference_geometry(self):
        for case in json.loads((FIXTURES / "geometry_cases.json").read_text()):
            actual = project(case["H"], case["pixel"])
            expected = case["expected_m"]
            if expected is None:
                self.assertIsNone(actual)
            else:
                for a, b in zip(actual, expected):
                    self.assertAlmostEqual(a, b)

    def test_area_and_missing_positions(self):
        self.assertIsNone(reachability([], 5, 5, "near"))
        entire = reachability([(3, 3), (3, 3)], 8, 5, "near")
        self.assertEqual(entire, dict(union=1, overlap=1, gap=0))
        partial = reachability([(.125, .125), (.125, .125)], 0, 1, "near")
        self.assertAlmostEqual(partial["union"], .0625 / (6.1 * 6.7))
        self.assertEqual(partial["union"], partial["overlap"])
        separated = reachability([(.125, .125), (5.125, 5.125)], 0, 1, "near")
        self.assertEqual(separated["overlap"], 0)
        self.assertAlmostEqual(separated["union"] + separated["gap"], 1)

    def test_direct_and_interpolated_distance_are_independently_labeled(self):
        points = [dict(player_id="a", t_ms=t, xy_m=[x, 1], state=status, calibration_id="h")
                  for t, x, status in [(0, 1, "observed"), (100, 1.2, "interpolated"),
                                       (200, 1.4, "observed"), (900, 2, "observed")]]
        totals = analytics(points, [dict(id="a", team="A"), dict(id="b", team="A")], 0, 900)
        player, missing = totals["players"]
        self.assertEqual(totals["coverage"], dict(measured=3, estimated=1, missing=16, expected=20))
        self.assertAlmostEqual(player["distance_m"], .4)
        self.assertAlmostEqual(player["estimated_distance_m"], .4)
        self.assertIsNone(missing["distance_m"])
        self.assertEqual(totals["partner_spacing"], [])
