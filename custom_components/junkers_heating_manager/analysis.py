"""Passive analysis of recorded edges and controller telemetry."""
from bisect import bisect_right
from statistics import mean, median


def avg(values):
    nums = [x for x in values if x is not None]
    return round(mean(nums), 2) if nums else None


def diff(x, y):
    return round(x - y, 2) if x is not None and y is not None else None


class Trace:
    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda x: x[0])
        self.times = [x[0] for x in self.rows]

    def at(self, t):
        i = bisect_right(self.times, t)
        return self.rows[i-1][1] if i else None

    def span(self, a, b):
        return [self.at(a)] + [v for _, v in self.rows[
            bisect_right(self.times, a):bisect_right(self.times, b)]]


def edges(trace):
    """Only explicit off→on→off transitions count. Break at missing data."""
    prev = start = stopped = None
    for t, value in trace.rows:
        if value == 'on' and prev == 'off':
            start = t
        if value == 'off' and prev == 'on':
            if start is not None and t > start:
                yield start, t, round((start-stopped)/60, 2) if stopped else None
            start, stopped = None, t
        if value not in ('on', 'off'):
            start = stopped = None
        prev = value


def filter_storage(rows, signals):
    """Recheck recorded samples, including those from releases before 0.8.1."""
    trace = Trace(signals)
    clean = []
    for row in rows:
        t = row.get('sample_at')
        if not isinstance(t, (int, float)):
            continue
        if set(trace.span(t-180, t)) != {'off'}:
            clean.append(dict(sample_at=t, reason='water'))
        else:
            clean.append(row)
    return clean


def analyze_runs(data, end, max_step):
    keys = 'flame hot_water operation zones priority outside feed target water water_target gas'
    traces = {k: Trace(data.get(k, [])) for k in keys.split()}
    f, w, gas = (traces[k] for k in ('feed', 'water', 'gas'))

    def volume(a, b):
        # Only count tightly bracketed, monotone meter reports.
        i, j = bisect_right(gas.times, a), bisect_right(gas.times, b)
        if not i or j <= i or a-gas.times[i-1] > 30 or b-gas.times[j-1] > 30:
            return None
        series = gas.span(a, b)
        if None in series or any(not 0 <= y-x <= max_step+1e-8
                                 for x, y in zip(series, series[1:])):
            return None
        return round(series[-1]-series[0], 4)

    runs = []
    for a, b, pause in edges(traces['flame']):
        if (set(traces['hot_water'].span(a, b)) != {'off'} or
                set(traces['operation'].span(a, b)) != {'on'}):
            continue
        temps = f.span(a, b)
        if None in temps or any(not 0 < t <= 100 for t in temps):
            continue
        values = {k: traces[k].at(a) for k in ('zones', 'priority', 'outside', 'target')}
        if values['target'] is None or values['target'] <= 10:
            continue
        after = f.span(b, b+120)
        valid = (end >= b+120 and None not in after and
                 all(0 < t <= 100 for t in after) and
                 all(set(traces[k].span(b, b+120)) == {'off'} for k in ('flame','hot_water')))
        runs.append(dict(values, start=int(a), seconds=round(b-a), pause_min=pause,
                         initial=temps[0], final=temps[-1], peak=max(temps),
                         over=diff(max(temps), values['target']),
                         after_peak=max(after) if valid else None,
                         slope=round((temps[-1]-temps[0])*60/(b-a), 2), gas=volume(a,b)))
    groups = {}
    for lo, hi in [(0,0),(1,2),(3,4),(5,6),(7,8),(9,999)]:
        group = [r for r in runs if r['zones'] is not None and lo <= r['zones'] <= hi]
        groups[str(lo)] = dict(n=len(group), **{
            k: avg(r[k] for r in group) for k in ('seconds','slope','over','gas')})
    loads = []
    targets = traces['water_target']
    for a,b,_ in edges(traces['hot_water']):
        readings = w.span(a,b)
        if any(x is None or not 0 < x <= 100 for x in readings):
            continue
        initial, final = readings[0], readings[-1]
        goal = targets.at(a)
        stable = goal is not None and 0 < goal <= 100 and set(targets.span(a,b)) == {goal}
        valid = stable and final > initial and 'on' in traces['flame'].span(a,b)
        loads.append(dict(start=int(a), stop=int(b), minutes=round((b-a)/60, 1),
                          seconds=round(b-a), initial=initial, final=final,
                          target=goal, gas=volume(a,b),
                          spread=diff(final,initial) if valid else None,
                          below_target=diff(goal,initial) if valid else None))
    comparable = [x for x in loads if x['spread'] is not None and x['target']==targets.at(end)]
    stats = {k:round(median(x[k] for x in comparable),2) if comparable else None
             for k in ('initial','final','spread','below_target')}
    return dict(count=len(runs), groups=groups, recent=runs[-10:],
                short=sum(r['seconds'] < 180 for r in runs),
                charges=len(loads), last_charge=loads[-1] if loads else None,
                hysteresis=stats['spread'], comparable=len(comparable), medians=stats,
                charge_history=loads[-5:],
                water_delta=diff(w.at(end), traces['water_target'].at(end)))


def diagnostics(runtime, config, minute):
    sys, cmd = runtime['System'], runtime['Command']
    start, stop = [config['failsafe-'+k] for k in ('start','stop')]
    scheduled = start <= minute < stop if start < stop else minute >= start or minute < stop
    match = (cmd['FeedBaseSetpoint'] == config['normal-basepoint'] and
             cmd['FeedCutOff'] == config['normal-endpoint'])
    status = ('failsafe' if sys['FailSafe'] else 'offline' if not sys['Mqtt'] else
              'can' if sys['CanErrors'] or runtime['General']['Error'] else
              'passive' if sys['CanReadOnly'] or not sys['OverrideControl'] else
              'override' if cmd['OverrideSetpoint'] or cmd['ValveScaling'] else
              'curve' if not match else 'ok')
    return dict(status=status, mqtt=sys['Mqtt'], can_errors=sys['CanErrors'],
                failsafe=sys['FailSafe'], curve_match=match,
                normal=[config['normal-basepoint'],config['normal-endpoint']],
                active=[cmd['FeedBaseSetpoint'],cmd['FeedCutOff']],
                fallback=[start,stop], timeout=config['failsafe-timeout'],
                offline_heat=scheduled if config['failsafe-enabled'] else None,
                unknown_clock_min=config['failsafe-minimum-feed'] if config['failsafe-unknown-time-heat'] else None,
                water_command=cmd['HotWaterSetpoint'], water_bus=runtime['HotWater']['Setpoint'],
                water_max=runtime['HotWater']['Maximum'], water_enabled=config['watervalues'])


def alternatives(sample, recent, maximum):
    if sample.get('sim_c') is None or maximum is None or maximum < 20:
        return {}
    base = sample['target_c']
    # Exploratory offsets only. No prediction of actual burner or room response.
    cut = -1 if len(recent) >= 3 and all(
        r['seconds'] < 180 and r['over'] >= 3 for r in recent[-3:]) else 0
    return {k: round(min(maximum, max(20, v)), 2) for k,v in {
        'minus2':base-2, 'minus4':base-4, 'room':sample['sim_c'],
        'cycle':base+cut, 'combined':sample['sim_c']+(cut if sample['delta_k'] <= 0 else 0)
    }.items()}
