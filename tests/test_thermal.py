import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from thermal import room_trends


def analyze(*samples):
    return room_trends(samples, 0, 72 * 3600)


class ThermalTest(unittest.TestCase):
    def test_signed_changes_and_window_length(self):
        result = analyze((0, 19, 20, "heating"), (900, 19.2, 20, "heating"),
                         (1800, 19.5, 20, "heating"), (2000, 20, 20, "idle"),
                         (2900, 19.9, 20, "idle"), (5600, 19.8, 20, "idle"))
        self.assertEqual(result["warming"], 1)
        self.assertEqual(result["idle"], -0.2)
        self.assertEqual(result["warming_hours"], 0.5)

    def test_missing_data_never_means_zero(self):
        for bad in [(900, None, 20, "heating"), (900, 19, 20, None),
                    (900, float("nan"), 20, "heating"), (900, 19, None, "heating")]:
            result = analyze((0, 19, 20, "heating"), bad,
                             (1200, 19, 20, "heating"), (2000, 19, 20, "heating"))
            self.assertIsNone(result["warming"])
        self.assertIsNone(analyze()["idle"])

    def test_do_not_mix_setpoints_actions_or_outages(self):
        for middle in [(900, 19, 21, "heating"), (900, 19, 20, "idle")]:
            self.assertIsNone(analyze((0, 19, 20, "heating"), middle,
                                      (1800, 19.5, 20, "heating"))["warming"])
        self.assertIsNone(analyze((0, 20, 20, "idle"), (900, 19, 20, "idle"),
                                  (4000, 19, 20, "idle"))["idle"])

    def test_skip_holding_and_two_point_windows(self):
        self.assertIsNone(analyze(*[(t, 19.8, 20, "heating") for t in (0, 900, 1800)])["warming"])
        self.assertIsNone(analyze((0, 20, 20, "idle"), (1800, 19, 20, "idle"))["idle"])

    def test_minimum_deficit_and_signed_loss_while_heating(self):
        result = analyze((0, 19.7, 20, "heating"), (900, 19.6, 20, "heating"),
                         (1800, 19.5, 20, "heating"))
        self.assertEqual(result["warming"], -0.4)

    def test_stable_and_passive_gain_count(self):
        result = analyze(*[(t, temp, 18, "idle") for t, temp in
                           [(0, 19), (900, 19), (1800, 19), (2700, 19.1), (3600, 19.2)]])
        self.assertEqual(result["idle_windows"], 2)
        self.assertEqual(result["idle"], 0.2)
        self.assertEqual(result["observed_hours"], 1)

    def test_boundaries_duplicates_and_order(self):
        result = analyze((1800, 18, None, "off"), (900, 18, None, "off"),
                         (-10, 4, None, "off"), (0, 18, None, "off"),
                         (900, 18, None, "off"), (300000, 30, None, "off"))
        self.assertEqual(result["samples"], 3)
        self.assertEqual(result["idle"], 0)
        self.assertEqual(result["minimum_c"], 18)
