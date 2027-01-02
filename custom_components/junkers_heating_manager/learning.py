"""Learn bounded corrections from observed room responses, never simulated outcomes."""
from math import floor, isfinite
from statistics import median

MIN_WINDOWS = 3


def point(snapshot, zones, selected, maximum):
    """Keep actual room data separate from shadow proposals."""
    if snapshot.get('target_c') is None or snapshot.get('light') in ('west', 'possible'):
        return None
    rooms = {}
    for key in sorted(selected):
        if not zones.get(key):
            return None
        actual, target, action = zones[key]
        if action not in ('idle','heating') or actual is None or target is None:
            return None
        rooms[key] = [actual, target, action == 'heating']
    if not rooms:
        return None
    return {'rooms': rooms, 'limit': maximum}


def band(t):
    return floor((t+1.25)/2.5)*2.5


def _vote(block, drivers=None):
    """Use the most underserved priority room. Don't penalize ongoing recovery."""
    gaps = []
    increase = 0
    for key in block[0]['observed']['rooms']:
        readings = [r['observed']['rooms'][key] for r in block]
        start, goal, _ = readings[0]
        end = readings[-1][0]
        gap = round(goal-end, 2)
        calling = sum(x[2] for x in readings)
        if gap >= .3 and calling >= 5 and round(end-start, 2) <= .1:
            increase = max(increase, 1 if gap >= .6 else .5)
            if drivers is not None:
                drivers.append(key)
        elif gap >= .8 and calling >= 6 and round(end-start,2) <= .2 and gap > 4*(end-start):
            # At the measured half-hour pace, recovery would exceed two hours.
            increase = max(increase, .5)
            if drivers is not None:
                drivers.append(key)
        gaps.append((gap, calling, round(end-start, 2)))
    if increase:
        return increase
    if (not any(x.get('incomplete') for x in block) and
            all(g <= .1 and n <= 2 and gain >= -.1 for g,n,gain in gaps)):
        return -.5
    return 0


def learn(rows, now, selected):
    """Disjoint 30-minute periods (shared boundary) per outdoor band over 72h."""
    by_time = {r['sample_at']:r for r in rows if isinstance(r.get('sample_at'), (int,float))
               and now-72*3600 < r['sample_at'] <= now}
    blocks, block, previous = {}, [], None
    points = skipped = 0
    current_curve = rows[-1].get('curve', 'legacy')
    drivers = []
    for t, row in sorted(by_time.items()):
        obs = row.get('observed') or {}
        rooms = obs.get('rooms') or {}
        if current_curve is None or row.get('curve','legacy') != current_curve:
            skipped += int(bool(rooms))
            block, previous = [], None
            continue
        if (not rooms or set(rooms) != set(selected) or
                not all(isinstance(v,(int,float)) and isfinite(v) for v in
                        (row.get('outside_c'),row.get('target_c'),obs.get('limit')))):
            block, previous = [], None
            continue
        points += 1
        bucket = band(row['outside_c'])
        signature = (bucket, {k:v[1] for k,v in rooms.items()}, set(row.get('local_used', [])) & set(selected))
        if block and (signature != previous or t-block[-1]['sample_at'] > 420 or
                      abs(obs['limit']-block[0]['observed']['limit']) > 1 or
                      abs(row['target_c']-block[0]['target_c']) > 1.5):
            block = []
        previous = signature
        if block and t-block[-1]['sample_at'] < 210:
            continue
        block.append(row)
        if t-block[0]['sample_at'] >= 1770 and len(block) >= 7:
            if t-block[0]['sample_at'] <= 2160:
                blocks.setdefault(bucket, []).append((_vote(block, drivers), median(x['target_c'] for x in block)))
            block = [row]

    bins = {}
    for bucket, values in sorted(blocks.items()):
        votes, targets = zip(*values)
        n = len(votes)
        # Require a two-thirds majority for a directional shift.
        up = sum(v > 0 for v in votes)
        down = sum(v < 0 for v in votes)
        shift = median(votes) if max(up,down)*3 >= 2*n else 0
        bins[str(bucket)] = dict(n=n, base=median(targets), up=up, down=down,
                                 delta=round(shift*2)/2 if n >= MIN_WINDOWS else None)
    current = rows[-1]
    obs = current.get('observed')
    bucket = band(current['outside_c']) if obs else None
    active = bins.get(str(bucket), {})
    result = dict(points=points, windows=sum(b['n'] for b in bins.values()), bins=bins,
                  curve=None if current_curve == 'legacy' else current_curve, excluded=skipped,
                  drivers={key: drivers.count(key) for key in selected},
                  band=bucket, count=active.get('n',0), required=MIN_WINDOWS,
                  minutes=int((block[-1]['sample_at']-block[0]['sample_at'])/60) if block else 0,
                  state='collecting' if obs else 'paused', delta=None, recommendation=None)
    if current_curve is None:
        result['state'] = 'baseline'
    if obs and active.get('delta') is not None:
        base = current['target_c']
        if abs(active['base']-base) > 1.5:
            result['state'] = 'baseline'
            return result
        shift = active['delta']
        if shift < 0 and any(goal-temp > .2 for temp,goal,_ in obs['rooms'].values()):
            shift = 0
        value = min(obs['limit'], max(20, base+shift))
        result.update(state='ready', delta=round(value-base,2), recommendation=value)
    return result
