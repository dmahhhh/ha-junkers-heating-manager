"""Read the Cerasmarter MQTT discovery identifiers without relying on names."""
from math import isfinite

TEMPERATURES = {
    "feed": "heating_feed_current",
    "target": "heating_feed_setpoint",
    "maximum": "heating_feed_maximum",
    "outside": "heating_outside",
    "water": "water_current",
    "water_target": "water_setpoint",
}
FLAGS = {
    "flame": "general_gas_burner",
    "pump": "heating_pump",
    "operation": "heating_working",
    # "Now" is the immediate DHW request, not the cylinder loading state.
    "hot_water": "water_buffer",
    "water_request": "water_now",
}
SUFFIXES = {**TEMPERATURES, **FLAGS, "error": "general_error"}


def discover(entries):
    """Match exactly one MQTT device, even when entity IDs have changed."""
    devices = {}
    for item in entries:
        if item.platform != "mqtt" or not item.device_id or item.disabled_by:
            continue
        domain = item.entity_id.partition(".")[0]
        for key, suffix in SUFFIXES.items():
            expected = "binary_sensor" if key in FLAGS else "sensor"
            if domain == expected and item.unique_id.endswith("_" + suffix):
                prefix = item.unique_id.removesuffix("_" + suffix)
                devices.setdefault((item.device_id, prefix), {})[key] = item.entity_id
                break
    matches = [
        ids for ids in devices.values()
        if {"feed", "target", "flame"}.issubset(ids)
    ]
    return matches[0] if len(matches) == 1 else {}


def celsius(raw, unit):
    """Normalize Home Assistant display units. Never substitute zero."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not isfinite(value):
        return None
    if unit == "°F":
        return round((value - 32) / 1.8, 3)
    if unit == "°C":
        return value
    return None


def measure(readings):
    """Return a physical state, a snapshot and actual minus requested feed."""
    data = {}
    for key in SUFFIXES:
        raw, unit = readings.get(key, (None, None))
        if key in TEMPERATURES:
            data[key] = celsius(raw, unit)
        elif key in FLAGS:
            data[key] = raw if raw in ("on", "off") else None
        else:
            data[key] = None if raw in ("unknown", "unavailable", "") else raw
    data["missing"] = [key for key, value in data.items() if value is None]
    delta = None
    if data["feed"] is not None and data["target"] is not None:
        delta = round(data["feed"] - data["target"], 3)
    mode = None
    if data["hot_water"] == "on":
        mode = "water"
        delta = None
    elif data["flame"] == "on":
        mode = "flame"
    elif data["flame"] == "off":
        mode = {"on": "pump_only", "off": "idle"}.get(data["pump"])
    return mode, data, delta
