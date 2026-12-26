"""Warmwasser-Wärme ohne Wärmezähler: aus Speichertemperatur und Strom.

In jeder Stunde, in der geheizt wird, steigt die Temperatur um einige °C je kWh Strom. Der Fühler sieht nur einen Teil
des Speichers, deshalb taugt der Wert nicht für eine absolute Arbeitszahl. Verglichen mit den Wochen davor zeigt er aber
verlässlich, ob die Bereitung besser oder schlechter läuft: Arbeitszahl = eingestellte × (diese Woche / üblich).
Der Median lässt Stunden, in denen gezapft wird, kaum ins Gewicht fallen.
"""
import datetime
import re

TAGE = 7
MIN_H, MIN_H_VORHER = 8, 30              # heating hours needed: last week, weeks before
MIN_KWH, RISE = 0.2, (0.5, 6.0)          # electricity and rise of an hour that counts; more is a layer passing the sensor
ENTRY = re.compile(rb'<S T="(\d{4}-\d\d-\d\d) (\d\d):(\d\d):\d\d" V="(-?[0-9.]+)"')


def parse(raw):
    """record of an analog value in Loxone (XML) -> {date: [24 °C at the full hour or None]}"""
    out = {}
    for d, h, m, v in ENTRY.findall(raw):
        try:
            hour, x = int(h), float(v)
        except ValueError:
            continue
        if hour < 24 and int(m) <= 10 and -20 < x < 120:
            row = out.setdefault(d.decode(), [None] * 24)
            if row[hour] is None:
                row[hour] = round(x, 2)
    return out


def gains(temp, strom):
    """{date: [24 °C]}, {date: [24 kWh]} -> {date: [°C per kWh of each heating hour]}"""
    out = {}
    for d, kwh in strom.items():
        row = temp.get(d)
        if not row:
            continue
        after = temp.get((datetime.date.fromisoformat(d) + datetime.timedelta(days=1)).isoformat()) or [None]
        line = list(row) + [after[0]]
        out[d] = [(line[h + 1] - line[h]) / kwh[h] for h in range(24)
                  if kwh[h] >= MIN_KWH and line[h] is not None and line[h + 1] is not None and RISE[0] <= line[h + 1] - line[h] <= RISE[1]]
    return out


def _median(x):
    x = sorted(x)
    return (x[(len(x) - 1) // 2] + x[len(x) // 2]) / 2


def per_degree(temp, strom, today):
    """electricity for 1 °C more in the tank without the heat lost meanwhile, kWh; median of the last 35 days, None while there is too little"""
    old, need, idle = (today - datetime.timedelta(days=35)).isoformat(), [], []
    rows = {d: r for d, r in (strom or {}).items() if old <= d < today.isoformat() and (temp or {}).get(d)}
    for d, kwh in rows.items():
        t = temp[d]
        idle += [t[h] - t[h + 1] for h in range(23) if kwh[h] < 0.02 and t[h] is not None and t[h + 1] is not None and -0.2 <= t[h] - t[h + 1] <= 3]
    if len(idle) < MIN_H_VORHER:
        return None
    lost = max(0.0, _median(idle))
    for g in gains(temp, rows).values():
        need += g
    if len(need) < MIN_H_VORHER:
        return None
    mean = sum(x for r in rows.values() for x in r if x >= MIN_KWH) / max(1, sum(x >= MIN_KWH for r in rows.values() for x in r))
    return 1.0 / (_median(need) + lost / mean)


def compare(temp, strom, today):
    """-> (°C per kWh of the last week, of the weeks before) or None while there is too little"""
    first, old = (today - datetime.timedelta(days=TAGE)).isoformat(), (today - datetime.timedelta(days=60)).isoformat()
    g = gains(temp or {}, strom or {})
    week = [x for d, r in g.items() if first <= d < today.isoformat() for x in r]
    before = [x for d, r in g.items() if old <= d < first for x in r]
    return (_median(week), _median(before)) if len(week) >= MIN_H and len(before) >= MIN_H_VORHER else None
