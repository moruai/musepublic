"""Gold alert gate (Modestas 2026-12-21): no XAUUSD alerts before 12:00
Europe/Vilnius. London range = high/low of 09:00-12:00 Vilnius. After 12:00,
alerts resume as usual once price has exited that range at least once
(wick beyond either side). Until then, gold stays silent.
Exit code 0 = gate open (alerts allowed), 1 = closed.
With --status prints details.
"""
import json, sys, urllib.request
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Vilnius')


def status():
    now = datetime.now(TZ)
    if now.hour < 12:
        return False, f'before 12:00 ({now:%H:%M})'
    url = 'https://biquote.io/api/XAUUSD/ohlc?interval=5m&limit=288'
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    bars = []
    for b in reversed(data['bars']):
        t = datetime.fromisoformat(b['openTime'].replace('Z', '+00:00')).astimezone(TZ)
        if t.date() == now.date():
            bars.append((t, b))
    rng = [b for t, b in bars if 9 <= t.hour < 12]
    if not rng:
        return False, 'no London range bars today'
    hi = max(b['high'] for b in rng)
    lo = min(b['low'] for b in rng)
    after = [(t, b) for t, b in bars if t.hour >= 12]
    for t, b in after:
        if b['high'] > hi or b['low'] < lo:
            side = 'above' if b['high'] > hi else 'below'
            return True, f'range {lo:.2f}-{hi:.2f}, exited {side} at {t:%H:%M}'
    return False, f'range {lo:.2f}-{hi:.2f}, not exited yet'


if __name__ == '__main__':
    try:
        open_, why = status()
    except Exception as e:
        open_, why = True, f'gate check failed ({e}), fail-open'
    if '--status' in sys.argv:
        print(('OPEN ' if open_ else 'CLOSED ') + why)
    sys.exit(0 if open_ else 1)
