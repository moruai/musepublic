"""Inside bar monitor: H4 / daily / weekly, all watched symbols.

Inside bar = closed candle fully inside previous candle's range
(high <= prev high and low >= prev low). Also reports the breakout
direction when a later closed candle closes beyond the mother bar range.
State in ~/hooks/state/inside-bar.json, journal inside-bar-journal.csv.
"""
import json, os, urllib.request
from datetime import datetime, timezone, timedelta

SYMBOLS = ['XAUUSD', 'USTEC', 'US500', 'BTCUSDT', 'SOLUSDT']
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'inside-bar.json')
JOURNAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'inside-bar-journal.csv')


def fetch(sym, interval, limit):
    url = f'https://biquote.io/api/{sym}/ohlc?interval={interval}&limit={limit}'
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    bars = list(reversed(data['bars']))
    for b in bars:
        b['dt'] = datetime.fromisoformat(b['openTime'].replace('Z', '+00:00'))
    return bars


def weekly(bars):
    groups = {}
    for b in bars:
        d = b['dt'].date()
        groups.setdefault(d - timedelta(days=d.weekday()), []).append(b)
    out = []
    for key in sorted(groups):
        g = groups[key]
        out.append({'period': str(key), 'open': g[0]['open'],
                    'high': max(x['high'] for x in g),
                    'low': min(x['low'] for x in g),
                    'close': g[-1]['close'],
                    'isOpen': any(x.get('isOpen') for x in g)})
    return out


def candles(sym, tf):
    if tf == 'h4':
        bars = fetch(sym, '4h', 60)
        return [{'period': b['openTime'], 'open': b['open'], 'high': b['high'],
                 'low': b['low'], 'close': b['close'], 'isOpen': b.get('isOpen', False)}
                for b in bars]
    bars = fetch(sym, '1d', 400)
    if tf == 'daily':
        return [{'period': str(b['dt'].date()), 'open': b['open'], 'high': b['high'],
                 'low': b['low'], 'close': b['close'], 'isOpen': b.get('isOpen', False)}
                for b in bars]
    return weekly(bars)


def check(sym):
    events = []
    for tf in ('h4', 'daily', 'weekly'):
        cs = [c for c in candles(sym, tf) if not c['isOpen']]
        if len(cs) < 3:
            continue
        mother, inside, last = cs[-3], cs[-2], cs[-1]
        # last closed candle is an inside bar of its predecessor
        if last['high'] <= inside['high'] and last['low'] >= inside['low']:
            events.append({'symbol': sym, 'tf': tf, 'period': last['period'],
                           'type': 'inside_bar', 'mother_high': inside['high'],
                           'mother_low': inside['low'], 'high': last['high'],
                           'low': last['low'], 'close': last['close']})
        # breakout: previous closed was inside bar, last closes beyond mother range
        if inside['high'] <= mother['high'] and inside['low'] >= mother['low']:
            if last['close'] > mother['high']:
                events.append({'symbol': sym, 'tf': tf, 'period': last['period'],
                               'type': 'breakout_bull', 'mother_high': mother['high'],
                               'mother_low': mother['low'], 'high': last['high'],
                               'low': last['low'], 'close': last['close']})
            elif last['close'] < mother['low']:
                events.append({'symbol': sym, 'tf': tf, 'period': last['period'],
                               'type': 'breakout_bear', 'mother_high': mother['high'],
                               'mother_low': mother['low'], 'high': last['high'],
                               'low': last['low'], 'close': last['close']})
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
                key = f"{e['symbol']}|{e['tf']}|{e['period']}|{e['type']}"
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
                    f.write('time_utc,symbol,tf,period,type,mother_high,mother_low,high,low,close\n')
                now = datetime.now(timezone.utc).isoformat()
                for e in fresh:
                    f.write(f"{now},{e['symbol']},{e['tf']},{e['period']},{e['type']},"
                            f"{e['mother_high']},{e['mother_low']},{e['high']},{e['low']},{e['close']}\n")
    print(json.dumps(fresh))


if __name__ == '__main__':
    main()
