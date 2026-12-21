"""CRT (Candle Range Theory) monitor: daily / weekly / monthly ranges.

Rule (observation test, no trades): previous closed period candle defines the
range. In the current period, a sweep beyond one side of that range followed
by price returning inside = CRT reversal signal toward the opposite side.
Weekly/monthly candles are aggregated from daily bars (biquote has no 1w/1M).
Alerts fire once per period/side; state in ~/hooks/state/crt.json.
"""
import json, os, urllib.request
from datetime import datetime, timezone, timedelta

SYMBOLS = ['XAUUSD', 'USTEC', 'US500', 'BTCUSDT', 'SOLUSDT']
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'crt.json')
JOURNAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'crt-journal.csv')


def fetch_daily(sym, limit=400):
    url = f'https://biquote.io/api/{sym}/ohlc?interval=1d&limit={limit}'
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    bars = list(reversed(data['bars']))
    for b in bars:
        b['date'] = datetime.fromisoformat(b['openTime'].replace('Z', '+00:00')).date()
    return bars


def aggregate(bars, keyfn):
    groups = {}
    for b in bars:
        groups.setdefault(keyfn(b['date']), []).append(b)
    out = []
    for key in sorted(groups):
        g = groups[key]
        out.append({'period': str(key), 'open': g[0]['open'],
                    'high': max(x['high'] for x in g),
                    'low': min(x['low'] for x in g),
                    'close': g[-1]['close'],
                    'isOpen': any(x.get('isOpen') for x in g)})
    return out


def periods(bars):
    daily = [{'period': str(b['date']), 'open': b['open'], 'high': b['high'],
              'low': b['low'], 'close': b['close'], 'isOpen': b.get('isOpen', False)}
             for b in bars]
    weekly = aggregate(bars, lambda d: d - timedelta(days=d.weekday()))
    monthly = aggregate(bars, lambda d: d.replace(day=1))
    return {'daily': daily, 'weekly': weekly, 'monthly': monthly}


def check(sym):
    bars = fetch_daily(sym)
    events = []
    for tf, candles in periods(bars).items():
        if len(candles) < 2:
            continue
        prev, cur = candles[-2], candles[-1]
        # current period candle must be the forming one; if prev is still open
        # (weekend stale), skip to avoid false ranges
        if prev['isOpen']:
            continue
        price = cur['close']
        swept_high = cur['high'] > prev['high']
        swept_low = cur['low'] < prev['low']
        inside = prev['low'] <= price <= prev['high']
        if swept_high and inside and not swept_low:
            events.append({'symbol': sym, 'tf': tf, 'period': cur['period'],
                           'side': 'high_sweep', 'direction': 'bear',
                           'range_high': prev['high'], 'range_low': prev['low'],
                           'sweep_extreme': cur['high'], 'price': price})
        elif swept_low and inside and not swept_high:
            events.append({'symbol': sym, 'tf': tf, 'period': cur['period'],
                           'side': 'low_sweep', 'direction': 'bull',
                           'range_high': prev['high'], 'range_low': prev['low'],
                           'sweep_extreme': cur['low'], 'price': price})
    return events


def main():
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    try:
        seen = set(json.load(open(STATE)))
    except Exception:
        seen = set()
    fresh = []
    for sym in SYMBOLS:
        try:
            for e in check(sym):
                key = f"{e['symbol']}|{e['tf']}|{e['period']}|{e['side']}"
                if key not in seen:
                    seen.add(key)
                    fresh.append(e)
        except Exception as exc:
            print(f"{sym} error: {exc}")
    if os.environ.get('HATCH_HOOK_DRY_RUN') != '1':
        json.dump(sorted(seen), open(STATE, 'w'))
        if fresh:
            new = not os.path.exists(JOURNAL)
            with open(JOURNAL, 'a') as f:
                if new:
                    f.write('time_utc,symbol,tf,period,side,direction,range_high,range_low,sweep_extreme,price\n')
                now = datetime.now(timezone.utc).isoformat()
                for e in fresh:
                    f.write(f"{now},{e['symbol']},{e['tf']},{e['period']},{e['side']},{e['direction']},"
                            f"{e['range_high']},{e['range_low']},{e['sweep_extreme']},{e['price']}\n")
    print(json.dumps(fresh))


if __name__ == '__main__':
    main()
