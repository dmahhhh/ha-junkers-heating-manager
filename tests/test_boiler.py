import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from boiler import discover, measure


def device(name):
    return [
        SimpleNamespace(platform="mqtt", disabled_by=None, device_id=name,
                        unique_id=f"{name}_{suffix}", entity_id=f"{domain}.renamed_{i}")
        for i, (domain, suffix) in enumerate([
            ("sensor", "heating_feed_current"),
            ("sensor", "heating_feed_setpoint"),
            ("binary_sensor", "general_gas_burner"),
        ])
    ]


class TestBoiler(unittest.TestCase):
    def test_exactly_one(self):
        self.assertEqual(discover(device("a"))["feed"], "sensor.renamed_0")
        self.assertFalse(discover(device("a") + device("b")))
        self.assertFalse(discover(device("a")[:2] + device("b")[2:]))

    def test_partial(self):
        mode, attrs, delta = measure({"flame": ("on", None), "water": ("unknown", "°C"),
                                      "feed": ("32", "°F"), "target": ("2", "°C")})
        self.assertEqual(mode, "flame")
        self.assertIn("water", attrs["missing"])
        self.assertIsNone(attrs["hot_water"])
        self.assertEqual(delta, -2)

    def test_missing(self):
        for bad in ["unknown", "unavailable", "nan", "inf", None]:
            mode, _, delta = measure({"flame": (bad, None), "feed": (bad, "°C"),
                                      "target": ("40", "°C")})
            self.assertIsNone(mode)
            self.assertIsNone(delta)

    def test_no_flame(self):
        for pump, expected in [("off", "idle"), ("on", "pump_only"), ("unknown", None)]:
            mode, _, _ = measure({"flame": ("off", None), "pump": (pump, None)})
            self.assertEqual(mode, expected)
