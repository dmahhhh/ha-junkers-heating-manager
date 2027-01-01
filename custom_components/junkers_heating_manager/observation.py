"""Evaluate the latest reported HVAC actions."""


def summarize(actions):
    """Exclude missing or unsupported reports from the observed total."""
    heating = []
    missing = []
    for zone, action in actions.items():
        if action == "heating":
            heating.append(zone)
        elif action not in ("idle", "off", "cooling", "drying", "fan"):
            missing.append(zone)
    observed = len(actions) - len(missing)
    return len(heating) if observed else None, {
        "heating_zones": heating,
        "unavailable_zones": missing,
        "observed_count": observed,
    }
