"""Daily flame metrics from timestamped, discrete recorder observations."""


def summarize_day(events, start, end):
    """Integrate observed intervals in epoch seconds, excluding missing time."""
    state = {"flame": None, "hot_water": None, "operation": None}
    seconds = {"heat": 0.0, "water": 0.0, "unclassified": 0.0}
    starts = 0
    observed = 0.0
    completed = []
    opened = None
    cursor = start

    def accumulate(stop):
        nonlocal observed
        elapsed = stop - cursor
        if state["flame"] in ("off", "on"):
            observed += elapsed
        if state["flame"] != "on":
            return
        if state["hot_water"] == "on":
            key = "water"
        elif state["hot_water"] == "off" and state["operation"] == "on":
            key = "heat"
        else:
            key = "unclassified"
        seconds[key] += elapsed

    for at, key, value in sorted(events, key=lambda event: event[0]):
        if at > end:
            break
        if at >= start:
            accumulate(at)
            cursor = at
            if key == "flame":
                if state[key] == "off" and value == "on":
                    starts += 1
                    opened = at
                elif value != "on":
                    if value == "off" and opened is not None:
                        completed.append(at - opened)
                    opened = None
        state[key] = value
    accumulate(end)
    known = observed > 0 or starts > 0
    return {
        "starts": starts if known else None,
        "runtime": round(sum(seconds.values()) / 60, 2) if known else None,
        "average": round(sum(completed) / len(completed) / 60, 2) if completed else None,
        "last_run": round(completed[-1] / 60, 2) if completed else None,
        "short_runs": sum(s < 180 for s in completed) if completed else None,
        "completed": len(completed) if known else None,
        "coverage": round(100 * observed / (end - start), 2) if end > start else None,
        **{key: round(value / 60, 2) if known else None for key, value in seconds.items()},
    }
